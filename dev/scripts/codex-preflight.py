#!/usr/bin/env python3
"""Preflight before every Codex call of /dev: a bounded `codex --version`.

  codex-preflight.py [--bin codex]

Exit 0: Codex answered (any exit code: other faults are named by the later steps); stdout = the first line of
its version output (may be empty). Exit 3: one line `fallback: <reason>` on stdout, also on stderr as a warning:
  - `codex not found (<bin>)`
  - `codex-hang - ...`: no answer within DEV_CODEX_PREFLIGHT_TIMEOUT_SEC (default 15) s; the process group is
    killed. On macOS (or with DEV_CODEX_XATTR) the resolved binary is checked for com.apple.quarantine: then the
    line names it (Gatekeeper's first-launch check waits for a confirmation nobody can give headless, as from
    06.12 to 09.12.2026 after `brew upgrade --cask codex`) and ends with the fix, to run after verifying the
    signature: xattr -d com.apple.quarantine "$(readlink -f "$(command -v codex)")"
    The attribute is never removed here: that is the owner's decision.
Used by codex-config.py, codex-review.sh, codex-build.sh (so codex-task.sh) and build-chain.py; codex-failures.py
counts `codex-hang` as its own class. A pass is cached for DEV_CODEX_PREFLIGHT_TTL_SEC (default 600; 0 = off)
per resolved binary path, size and mtime (a file in $TMPDIR, owned by this user); a hang never is.
DEV_CODEX_BIN is the default --bin; DEV_CODEX_XATTR names the xattr tool (tests).
"""
import argparse
import glob
import hashlib
import os
import platform
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ATTR = "com.apple.quarantine"


def _int_env(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _cache_file(real):
    st = os.stat(real)
    key = f"{real}\0{st.st_size}\0{st.st_mtime_ns}\0{st.st_ino}".encode()
    return os.path.join(tempfile.gettempdir(), "dev-codex-preflight-" + hashlib.sha256(key).hexdigest()[:16])


def _cached(path, ttl):
    try:
        st = os.lstat(path)
        if not (os.path.isfile(path) and not os.path.islink(path) and st.st_uid == os.getuid()
                and not st.st_mode & 0o022 and 0 <= time.time() - st.st_mtime < ttl):
            return None
        with open(path, encoding="utf-8") as fh:
            return fh.read().rstrip("\n")
    except OSError:
        return None


def _store(path, version):
    for old in glob.glob(os.path.join(os.path.dirname(path), "dev-codex-preflight-*")):
        try:
            if time.time() - os.lstat(old).st_mtime > 86400:          # stale entries of old binaries
                os.unlink(old)
        except OSError:
            pass
    try:
        tmp = f"{path}.{os.getpid()}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(version + "\n")
        os.replace(tmp, path)
    except OSError:
        pass


def quarantined(real):
    """True when the binary carries com.apple.quarantine (macOS, or a test xattr); never changes it."""
    tool = os.environ.get("DEV_CODEX_XATTR")
    if not tool:
        if platform.system() != "Darwin":
            return False
        tool = "/usr/bin/xattr"
    try:
        r = subprocess.run([tool, "-p", ATTR, real], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def hang_reason(binary, real, timeout):
    cmd = os.path.basename(binary) if os.sep not in binary else binary
    head = f"codex-hang - `{cmd} --version` gave no answer in {timeout} s ({real})"
    if quarantined(real):
        name = os.path.basename(binary)
        found = shutil.which(name)
        target = (f'"$(command -v {shlex.quote(name)})"' if found and os.path.realpath(found) == real
                  else shlex.quote(binary))
        fix = f'xattr -d {ATTR} "$(readlink -f {target})"'
        return (f"{head}: the binary carries {ATTR}, so macOS Gatekeeper waits for a first-launch confirmation "
                f"nobody can give headless (the attribute returns after every `brew upgrade --cask codex`); verify the signature "
                f"(codesign --verify --strict -v {shlex.quote(real)}), then run: {fix}")
    return (f"{head}: cause unknown (no {ATTR} on it); run `{cmd} --version` by hand "
            f"(slow start? DEV_CODEX_PREFLIGHT_TIMEOUT_SEC)")


def check(binary=None):
    """(True, version line) or (False, `fallback: <reason>`); never raises, never an empty reason."""
    try:
        return _check(binary)
    except Exception as exc:
        return False, f"fallback: codex preflight failed ({type(exc).__name__})"


def _check(binary):
    binary = binary or os.environ.get("DEV_CODEX_BIN") or "codex"
    path = shutil.which(binary)
    if not path:
        return False, f"fallback: codex not found ({binary})"
    real = os.path.realpath(path)
    ttl = _int_env("DEV_CODEX_PREFLIGHT_TTL_SEC", 600)
    timeout = max(1, _int_env("DEV_CODEX_PREFLIGHT_TIMEOUT_SEC", 15))
    try:
        cache = _cache_file(real)
    except OSError:
        cache = None
    if cache and ttl > 0:
        hit = _cached(cache, ttl)
        if hit is not None:
            return True, hit
    # stdout to a file, not a pipe: a child that keeps the pipe open must not turn a quick answer into a hang
    with tempfile.TemporaryFile() as buf:
        try:
            p = subprocess.Popen([path, "--version"], stdin=subprocess.DEVNULL, stdout=buf,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            return False, f"fallback: codex not startable ({binary}: {exc.strerror or type(exc).__name__})"
        try:
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            return False, "fallback: " + hang_reason(binary, real, timeout)
        buf.seek(0)
        out = buf.read(65536).decode("utf-8", errors="replace")
    version = next((l.strip() for l in out.splitlines() if l.strip()), "")
    if cache and ttl > 0:
        _store(cache, version)
    return True, version


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bin", default=None)
    a = ap.parse_args(argv)
    ok, line = check(a.bin)
    print(line)
    if ok:
        return 0
    print(f"codex-preflight.py: WARNING {line[len('fallback: '):]}", file=sys.stderr)
    return 3


if __name__ == "__main__":
    sys.exit(main())

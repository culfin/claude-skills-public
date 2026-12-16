#!/usr/bin/env python3
"""opencode-task.py — hands one implementation or fix task to Kimi (Hy4 as reserve) through OpenCode Go.

  opencode-task.py run --brief <file> --head <sha> --out <file> [--models kimi,hy4] [--timeout-min 60]
  opencode-task.py quota [--json] [--no-log]
  opencode-task.py usage [--days 30] [--json]

When to use (`runtime.md`, "Kimi (OpenCode Go)"): for the Implementer and the Fix agent, at a Claude usage limit or
when `quota` says free and the task is off the critical path. Never for reviews, gate verdicts or the Security
review. The caller reviews the result like any other implementation (Diff review by Claude, the gate); nothing
here is merged unreviewed.

quota: reads the Go usage endpoint (GET `<base>/inference/go/v1/usage`, Bearer key; the three meters `rolling`
(5 hours), `weekly`, `monthly`, each `status` and `percent`) and prints one line starting with `free`, `tight`,
`exhausted` or `unknown (<reason>)`; exit 0 only for `free`. `tight`: a meter at or above its safety margin (rolling
80, weekly 90, monthly 90 percent; DEV_OPENCODE_MAX_ROLLING/_WEEKLY/_MONTHLY or `max_rolling` ... in the config
file). `exhausted`: a meter rate-limited or at 100, or a fresh Kimi limit marker. `unknown`: no key, endpoint down or
unreadable: never treated as free. Each reading is appended to `quota.jsonl` in the state dir (`--no-log` skips it);
`run` takes one after every model call and keeps it in the usage line (`quota`). DEV_OPENCODE_USAGE_URL points the
endpoint elsewhere (tests).

run: from inside a clean git worktree at --head (never the main checkout). --brief is the task (spec,
acceptance criteria, files, commands); the script wraps it in the fixed rules every run needs: no extras beyond
the request, state your assumptions at the end, no commit/push/branch/git config, run only the tests your change
reaches. --out is a file outside the worktree.
  Exit 0 = done: the changes are left uncommitted in the worktree; --out holds `worker: opencode-task`, `model:`,
         `tried:`, `files:`, `review-attention:` (paths the reviewer must read twice: auth, sessions, secrets,
         crypto, permissions, migrations, payments, `.env*`, hooks, CI workflows, package.json), `minutes:`,
         `tokens:` and the model's final message (its `Assumptions:` line stays in it).
  Exit 3 = unusable, one line `fallback: <reason>` on stdout; --out says what happened. The worktree is reset to
         --head (new ignored paths removed, existing ones stay), except after a changed git config or branch (left
         as it is: inspect or discard the worktree). Reasons: `limit (kimi, hy4)` (every model reported its Go
         limit or has a marker: wait for Claude), `timeout`, `crash (<model>: <message>)`, `no changes`,
         `no OpenCode key ...`, `opencode not found`, `git config changed` (`branch.*` lines are ignored),
         `branch changed`, `interrupted` (SIGTERM/SIGHUP/SIGINT: the child is killed, the worktree reset) and
         `crash (script: <error>)` (any unexpected failure of this script, never a traceback and exit 1).
  Exit 2 = usage error: bad arguments, not a git worktree, worktree dirty or not at --head, --out inside it.
Order: Kimi first; Hy4 only when Kimi reported its Go limit (or its marker is fresh) and the meters are not
exhausted (one allowance for all Go models: Hy4 is then skipped, `tried:` says `skipped: Go quota exhausted`). A
crash, timeout or empty result does not move to Hy4: the caller does the task with Claude then. A finished run
whose output held error events gets an `errors:` line in --out. The key is replaced by `***` in --out and stdout.

Limit detection: only the tool's own error counts. With `--format json` opencode prints each failure as one
`{"type": "error", "error": {...}}` event and exits non-zero; a limit is such an event with status 429 or with
`usage limit`, `rate limit`, `quota`, `too many requests`, `limit reached/exceeded` in its type or message, plus
a non-zero exit (or no changes). Without JSON events, an `Error: ...` line on stderr counts the same way. The
model's own text, its tool output and the files it wrote are never searched (a diff with `rate_limit` in it is no
limit; the nested SDK shape `{"name", "data": {"message", "statusCode"}}` counts too). A limit writes the marker `limit-<alias>.off` (the Go quota belongs to the account, not the repository);
for the next hour that model is skipped at once.

Usage log: one JSON line per opencode call in `$DEV_OPENCODE_STATE/usage.jsonl` (default
`${XDG_STATE_HOME:-~/.local/state}/dev-opencode/`), never trimmed, never a failure for the caller: `t` (epoch),
`iso` (UTC), `repo` (git common dir), `model`, `minutes`, `exit` (opencode's exit code, null after a timeout),
`result` (done, limit, timeout, crash, no changes, unsafe), `quota` (the three percents after the call, or null), `tokens` (input, output, reasoning, cache_read,
cache_write, summed over the run's steps) and `cost` (what opencode reports). `usage` sums the last --days days
per model and, from `quota.jsonl`, per UTC day: runs, minutes, the day's peak 5-hour and weekly percent and the last
monthly percent (is the flat-rate quota actually used?).

Machine-specific settings, none in the repository:
  key       OPENCODE_API_KEY in the environment, else the file named by DEV_OPENCODE_KEY_FILE, else `key_file` in
            `$DEV_OPENCODE_CONFIG` (default `${XDG_CONFIG_HOME:-~/.config}/dev/opencode.json`). The file holds the
            bare key or a line `OPENCODE_API_KEY=<key>` (also `export ...`, with quotes); a script that exports
            it works if the key is literal in it (a `$(...)` substitution is no key). The key goes only into the child's environment: never into --out, the usage
            log or any output.
  binary    DEV_OPENCODE_BIN, else `bin` in the config file, else `opencode` on PATH, else the newest version
            under `~/Library/Application Support/OpenBot/provider-runtimes/opencode/*/*/bin/opencode`.
  timeout   --timeout-min (default 60); DEV_OPENCODE_TIMEOUT_SEC overrides it (tests).
  child env only PATH, HOME, USER, LANG, TMPDIR, TERM, SHELL, XDG_*, OPENCODE_*, proxy and certificate variables,
            plus the names in DEV_OPENCODE_PASS_ENV (comma separated): the model does not see other secrets.
Trust boundary: the model runs with `--auto`. On macOS the call runs under `sandbox-exec` with a profile built per
run (`sandbox_profile`): no reads of ~/.ssh, ~/.codex, ~/.aws, ~/.gnupg, ~/.config/gh, ~/.netrc, ~/.docker,
~/.kube, ~/Library/Keychains, ~/Library/Application Support/OpenBot (except the opencode runtime the binary lives
in), ~/.claude.json, ~/.claude/.credentials.json, ~/.git-credentials, ~/.npmrc, ~/.pypirc, ~/.cargo/credentials,
opencode's own auth.json and mcp-auth.json, the config file, the key file, and `.env`/`.env.*` files outside the
worktree (each also by its resolved path, for symlinked dotfiles); no Keychain lookups through securityd. Any
other file stays readable: the list, not the home dir, is the boundary. Writes only into the worktree, a private
temp dir (the child's TMPDIR), opencode's data, state and cache dirs (`${XDG_DATA_HOME:-~/.local/share}/opencode`
and the same under state and cache; its config dir stays read-only), the load brake's dir (DEV_MACHINE_HOME,
default ~/.claude/dev-machine), /dev and the paths in DEV_OPENCODE_ALLOW_WRITE (os.pathsep separated). Package
caches (~/.npm, ~/.cargo, ~/Library/Caches) and the git dir of a linked worktree lie outside: installs and
commits fail there. The key reaches opencode only through its
environment. Before the first call a canary check proves the profile denies a read; if `sandbox-exec` is missing
(Linux), fails that check, or DEV_OPENCODE_SANDBOX=off, the run goes on unsandboxed and --out and stderr say
`sandbox: OFF - <reason>; the model ran with your full rights`. Otherwise --out says `sandbox: on`.
DEV_OPENCODE_SANDBOX_EXEC names another sandbox-exec (tests). The sandbox does not filter the network.
The result is always reviewed, and the script checks afterwards that HEAD, the branch and the git config are as
before (a model commit is undone, its changes stay uncommitted). The brief and the files the model reads go to the
OpenCode provider.
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ALIASES = {"kimi": "opencode-go/kimi-k3.1-pro", "hy4": "opencode-go/hy4"}
DEFAULT_MODELS = ["kimi", "hy4"]
MARKER_MIN = 60
USAGE_URL = "https://opencode.ai/inference/go/v1/usage"
# Safety margins in percent of each Go window (the 5-hour window is 20% of the monthly allowance, the week 50%):
# at or above one of them the quota is `tight`. DEV_OPENCODE_MAX_<NAME> or `max_<name>` in the config file.
MARGINS = {"rolling": 80, "weekly": 90, "monthly": 90}
MAX_BRIEF = 100_000
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
LIMIT_TEXT = re.compile(r"usage limit|rate[ _-]?limit|quota|too many requests|limit (?:reached|exceeded)|"
                        r"exceeded[^.]{0,40}limit", re.I)
STDERR_ERROR = re.compile(r"^\s*error:\s*(.*)$", re.I)
ATTENTION = re.compile(r"auth|session|secret|credential|crypto|permission|migration|seed|payment|\.env|\.sql$|"
                       r"(?:^|/)package\.json$|(?:^|/)\.github/|(?:^|/)\.?husky/|(?:^|/)\.?githooks/|"
                       r"(?:^|/)hooks/", re.I)
NOISE = ("__pycache__", ".pytest_cache")
PASS_ENV = re.compile(r"(PATH|HOME|USER|LOGNAME|LANG|LC_\w+|TMPDIR|TERM|SHELL|XDG_\w+|OPENCODE_\w+|"
                      r"(?:HTTPS?|ALL|NO)_PROXY|(?:https?|all|no)_proxy|SSL_CERT_\w+|NODE_EXTRA_CA_CERTS)")

PREAMBLE = """You are implementing one task in the current git worktree. Rules for this run:
- No extras beyond the request: implement exactly what the brief asks. No additional features, refactors, files,
  dependencies, renames or formatting changes, and no "improvements" the brief did not name.
- State your assumptions: end your final message with a line `Assumptions:` followed by every assumption you made
  where the brief was silent or ambiguous (`Assumptions: none` if there were none).
- Run only the tests your change reaches (new and changed test files, tests of changed modules), not the full suite.
  A command that needs more than a minute (build, E2E, full suite) runs as
  `python3 {machine} heavy run <repo> --holder {holder} --wait-min 60 -- <command>` (a machine-wide CPU brake).
  Locally, Playwright `--workers=4`, Vitest `--maxWorkers=4`, unless the config sets fewer.
- Do not commit, push, create or switch branches, or change git configuration. Do not touch files outside this
  directory.

Brief:
"""


class Interrupted(Exception):
    """SIGTERM/SIGHUP/SIGINT: the caller cancelled the task; the model must not go on writing into the worktree."""


def _interrupt(signum, frame):
    raise Interrupted(signum)


def say(msg):
    print(msg, flush=True)


def bad(msg):
    print(f"opencode-task.py: {msg}", file=sys.stderr)
    return 2


def git(top, *args, check=False, text=True):
    """git with no hooks and no fsmonitor, so nothing the model wrote runs here."""
    r = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=", "-C", top, *args],
                       capture_output=True, text=text, stdin=subprocess.DEVNULL)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed")
    return r


class GitPathError(Exception):
    pass


def git_path(top, option, label):
    r = git(top, "rev-parse", option, text=False)
    path = os.fsdecode(r.stdout.removesuffix(b"\n"))
    if r.returncode or not path:
        raise GitPathError("not a git worktree" if option == "--show-toplevel" else f"cannot read {label} path")
    resolved = os.path.realpath(os.path.join(top, path))
    if any(break_char in value for value in (path, resolved) for break_char in "\n\r"):
        raise GitPathError(f"{label} path contains a line break")
    return resolved


# ---- machine-specific settings -----------------------------------------------------------------------------------

def config_path():
    return os.environ.get("DEV_OPENCODE_CONFIG") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "dev", "opencode.json")


def config():
    path = config_path()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def read_key_file(path):
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return None
    for line in text.splitlines():
        m = re.match(r"^\s*(?:export\s+)?OPENCODE_API_KEY=(.*)$", line)
        if m:
            val = m.group(1).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            val = val.split()[0] if val and not val[0] in "\"'" else val
            return val if val and not re.search(r"[$`()]", val) else None
    bare = text.strip()
    return bare if bare and not re.search(r"\s|=", bare) else None


def load_key(cfg):
    if os.environ.get("OPENCODE_API_KEY", "").strip():
        return os.environ["OPENCODE_API_KEY"].strip()
    path = os.environ.get("DEV_OPENCODE_KEY_FILE") or cfg.get("key_file")
    return read_key_file(path) if path else None


def version_key(p):
    parts = re.split(r"[.\-]", os.path.basename(os.path.dirname(os.path.dirname(p))))
    return tuple(int(x) if x.isdigit() else 0 for x in parts)


def find_bin(cfg):
    for cand in (os.environ.get("DEV_OPENCODE_BIN"), cfg.get("bin")):
        if cand:
            cand = os.path.expanduser(cand)
            return cand if os.access(cand, os.X_OK) else None
    found = shutil.which("opencode")
    if found:
        return found
    pat = os.path.expanduser("~/Library/Application Support/OpenBot/provider-runtimes/opencode/*/*/bin/opencode")
    runtimes = [p for p in glob.glob(pat) if os.access(p, os.X_OK)]
    return max(runtimes, key=version_key) if runtimes else None


def state_dir():
    return os.environ.get("DEV_OPENCODE_STATE") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "dev-opencode")


def child_env(key):
    env = {k: v for k, v in os.environ.items() if PASS_ENV.fullmatch(k)}
    for name in filter(None, (os.environ.get("DEV_OPENCODE_PASS_ENV") or "").split(",")):
        if name.strip() in os.environ:
            env[name.strip()] = os.environ[name.strip()]
    env["OPENCODE_API_KEY"] = key
    env["NO_COLOR"] = "1"
    return env


# ---- the sandbox (macOS sandbox-exec) -----------------------------------------------------------------------------

SECRET_DIRS = (".ssh", ".codex", ".aws", ".gnupg", ".config/gh", ".netrc", ".docker", ".kube", "Library/Keychains",
               "Library/Application Support/OpenBot", ".claude.json", ".claude/.credentials.json", ".git-credentials",
               ".npmrc", ".pypirc", ".cargo/credentials", ".cargo/credentials.toml")
# opencode's own provider and MCP logins, in its data dir (the Go key reaches it by environment)
OPENCODE_LOGINS = ("auth.json", "mcp-auth.json")
# the Keychain is also reachable through securityd, not only as files
KEYCHAIN_SERVICES = ("com.apple.SecurityServer", "com.apple.securityd", "com.apple.securityd.xpc",
                     "com.apple.security.agent")


def sb_str(path):
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def real(path):
    return os.path.realpath(os.path.expanduser(path))


def opencode_dirs():
    out = []
    for var, default in (("XDG_DATA_HOME", "~/.local/share"), ("XDG_STATE_HOME", "~/.local/state"),
                         ("XDG_CACHE_HOME", "~/.cache"), ("XDG_CONFIG_HOME", "~/.config")):
        out.append(os.path.join(os.environ.get(var) or os.path.expanduser(default), "opencode"))
    return out


def sandbox_profile(top, scratch, home, key_file, config_file, binary, writable, canary=None, extra_denied=()):
    """The SBPL profile for one call. In SBPL the last matching rule wins, so the order below matters."""
    denied = [os.path.join(home, d) for d in SECRET_DIRS] + [config_file] + ([key_file] if key_file else [])
    denied += list(extra_denied)
    # Seatbelt matches resolved paths: a secret dir that is a symlink (dotfiles) is denied as link and target
    denied = [p for p in dict.fromkeys(q for d in denied if d for q in (d, real(d))) if p]
    rules = ["(version 1)", "(allow default)", "(deny file-write*)",
             "(allow file-write* " + " ".join(f"(subpath {sb_str(p)})" for p in [top, scratch, "/dev", *writable])
             + ")",
             r'(deny file-read* (regex #"/\.env(\.[^/]*)?$"))',
             f"(allow file-read* (subpath {sb_str(top)}))"]
    for p in denied:
        rules.append(f"(deny file-read* file-write* (subpath {sb_str(p)}))")
    rules.append("(deny mach-lookup " + " ".join(f"(global-name {sb_str(n)})" for n in KEYCHAIN_SERVICES) + ")")
    if canary:
        rules.append(f"(deny file-read* (literal {sb_str(canary)}))")
    # the binary may live in a runtime dir inside a denied dir: let it read its own version root, unless that root
    # is the home dir or holds a denied path itself
    root = os.path.dirname(os.path.dirname(binary)) if binary else ""
    if root and root != home and not any((p + os.sep).startswith(root.rstrip(os.sep) + os.sep) for p in denied):
        rules.append(f"(allow file-read* (subpath {sb_str(root)}))")
    return "\n".join(rules) + "\n"


def sandbox_check():
    """Returns (sandbox-exec path, None) when a canary read is denied under a profile, else (None, reason)."""
    if (os.environ.get("DEV_OPENCODE_SANDBOX") or "").lower() in ("off", "0", "no"):
        return None, "DEV_OPENCODE_SANDBOX=off"
    exe = os.environ.get("DEV_OPENCODE_SANDBOX_EXEC") or "/usr/bin/sandbox-exec"
    if not os.access(exe, os.X_OK):
        return None, f"sandbox-exec not found ({sys.platform})"
    d = real(tempfile.mkdtemp(prefix="opencode-sb-"))
    try:
        canary = os.path.join(d, "canary")
        with open(canary, "w") as fh:
            fh.write("canary\n")
        prof = os.path.join(d, "check.sb")
        with open(prof, "w") as fh:
            fh.write(sandbox_profile(d, d, real("~"), None, os.path.join(d, "none"), None, [], canary=canary))
        run = lambda *c: subprocess.run([exe, "-f", prof, *c], capture_output=True, stdin=subprocess.DEVNULL,
                                        timeout=30).returncode
        if run("/usr/bin/true") != 0:
            return None, "sandbox-exec does not run here"
        if run("/bin/cat", canary) == 0:
            return None, "sandbox-exec does not deny reads here"
        return exe, None
    except (OSError, subprocess.SubprocessError) as exc:
        return None, one_line(f"sandbox-exec failed: {exc}", 80)
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---- markers and usage log ----------------------------------------------------------------------------------------

def marker(alias):
    return os.path.join(state_dir(), "limit-" + alias.replace("/", "_") + ".off")


def marker_age_min(alias):
    try:
        return (time.time() - os.path.getmtime(marker(alias))) / 60
    except OSError:
        return None


def set_marker(alias, note):
    try:
        os.makedirs(state_dir(), mode=0o700, exist_ok=True)
        with open(marker(alias), "w", encoding="utf-8") as fh:
            fh.write(note[:200] + "\n")
    except OSError:
        pass


def record(repo, model, minutes, rc, result, tokens, cost, quota=None):
    now = time.time()
    rec = {"t": round(now, 3), "iso": datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"), "repo": repo, "model": model, "minutes": round(minutes, 2), "exit": rc,
        "result": result, "tokens": tokens, "cost": cost, "quota": quota}
    append_line("usage.jsonl", rec)


def append_line(name, rec):
    try:
        os.makedirs(state_dir(), mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(state_dir(), name), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (json.dumps(rec) + "\n").encode())
        finally:
            os.close(fd)
    except OSError:
        pass


# ---- the Go quota ---------------------------------------------------------------------------------------------------

def margin(name, cfg):
    raw = os.environ.get(f"DEV_OPENCODE_MAX_{name.upper()}", cfg.get(f"max_{name}"))
    try:
        return float(raw) if raw is not None else MARGINS[name]
    except (TypeError, ValueError):
        return MARGINS[name]


def fetch_quota(key):
    """The Go usage endpoint: {rolling, weekly, monthly: {status, percent, resetsAt}} or (None, reason)."""
    req = urllib.request.Request(os.environ.get("DEV_OPENCODE_USAGE_URL") or USAGE_URL,
                                 headers={"Authorization": f"Bearer {key}", "Accept": "application/json",
                                          "User-Agent": "dev-opencode-task"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read(100_000).decode("utf-8", "replace"))
        meters = data["usage"]
        for name in MARGINS:
            if not isinstance(meters[name]["percent"], (int, float)):
                raise ValueError(name)
        return {n: meters[n] for n in MARGINS}, None
    except urllib.error.HTTPError as exc:
        return None, f"usage endpoint answered HTTP {exc.code}"
    except (OSError, ValueError, KeyError, TypeError):
        return None, "usage endpoint unreachable or unreadable"


def classify(meters, cfg):
    """free | tight | exhausted from the three meters; a fresh Kimi limit marker counts as exhausted."""
    age = marker_age_min("kimi")
    if age is not None and age < MARKER_MIN:
        return "exhausted"
    if any(m.get("status") != "ok" or m["percent"] >= 100 for m in meters.values()):
        return "exhausted"
    if any(meters[n]["percent"] >= margin(n, cfg) for n in MARGINS):
        return "tight"
    return "free"


def snapshot(key, cfg, log=True):
    """Reads the meters; appends one line to quota.jsonl (the utilisation report reads it). None when unknown."""
    meters, why = fetch_quota(key)
    if meters is None:
        return None, why
    snap = {"t": round(time.time(), 3), "status": classify(meters, cfg),
            **{n: int(meters[n]["percent"]) for n in MARGINS}}
    snap["resets"] = {n: meters[n].get("resetsAt") for n in MARGINS}
    if log:
        append_line("quota.jsonl", snap)
    return snap, None


def cmd_quota(a):
    cfg = config()
    key = load_key(cfg)
    if not key:
        snap, why = None, "no OpenCode key (set OPENCODE_API_KEY or DEV_OPENCODE_KEY_FILE)"
    else:
        snap, why = snapshot(key, cfg, log=not a.no_log)
    if snap is None:
        if a.json:
            print(json.dumps({"status": "unknown", "reason": why}))
        else:
            say(f"unknown ({why})")
        return 1
    if a.json:
        print(json.dumps(snap))
    else:
        parts = " ".join(f"{n} {snap[n]}% (resets {snap['resets'][n]})" for n in MARGINS)
        say(f"{snap['status']} {parts}")
    return 0 if snap["status"] == "free" else 1


# ---- reading opencode's output -------------------------------------------------------------------------------------

def parse_events(text):
    events = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if isinstance(ev, dict):
                events.append(ev)
    return events


def flat_error(err):
    """One error object, flat: `{message, status, type}`, also from the SDK's nested `{name, data: {...}}`."""
    if not isinstance(err, dict):
        return {"message": str(err)}
    data = err.get("data") if isinstance(err.get("data"), dict) else {}
    out = dict(err)
    out["message"] = err.get("message") or data.get("message") or ""
    out["status"] = err.get("status") if err.get("status") is not None else data.get("statusCode", data.get("status"))
    if isinstance(out["status"], str) and out["status"].isdigit():
        out["status"] = int(out["status"])
    return out


def error_events(events):
    return [flat_error(e.get("error", "")) for e in events if e.get("type") == "error"]


def err_text(err):
    return " ".join(str(err.get(k, "")) for k in ("type", "name", "message"))


def stderr_errors(stderr):
    out = []
    for line in ANSI.sub("", stderr).splitlines():
        m = STDERR_ERROR.match(line)
        if m:
            out.append({"message": m.group(1).strip()})
    return out


def is_limit(err):
    return err.get("status") == 429 or bool(LIMIT_TEXT.search(err_text(err)))


def usage_of(events):
    tok = {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0}
    cost = 0.0
    for e in events:
        if e.get("type") != "step_finish":
            continue
        part = e.get("part") if isinstance(e.get("part"), dict) else {}
        t = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
        cache = t.get("cache") if isinstance(t.get("cache"), dict) else {}
        for k, v in (("input", t.get("input")), ("output", t.get("output")), ("reasoning", t.get("reasoning")),
                     ("cache_read", cache.get("read")), ("cache_write", cache.get("write"))):
            if isinstance(v, (int, float)):
                tok[k] += int(v)
        if isinstance(part.get("cost"), (int, float)):
            cost += part["cost"]
    return tok, round(cost, 6)


def final_text(events):
    """The model's last message: its text events after the last step_start (else the last text event)."""
    texts = []
    for e in events:
        if e.get("type") == "step_start":
            texts = []
        elif e.get("type") == "text":
            part = e.get("part") if isinstance(e.get("part"), dict) else {}
            if isinstance(part.get("text"), str):
                texts.append(part["text"])
    return "\n".join(texts).strip()


def one_line(s, n=120):
    return " ".join(ANSI.sub("", str(s)).split())[:n]


# ---- the worktree --------------------------------------------------------------------------------------------------

def changed_files(top):
    r = git(top, "status", "--porcelain=v1", "-uall", "-z")
    parts = r.stdout.split("\0") if r.returncode == 0 else []
    files, i = [], 0
    while i < len(parts):
        ent = parts[i]
        i += 1
        if len(ent) < 4:
            continue
        xy, path = ent[:2], ent[3:]
        if "R" in xy or "C" in xy:
            i += 1                          # the old name follows
        if not any(n in path.split("/") for n in NOISE):
            files.append(path)
    return files


def ignored_now(top):
    r = git(top, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z")
    return set(p for p in r.stdout.split("\0") if p) if r.returncode == 0 else None


def remove_new_ignored(top, before):
    after = ignored_now(top)
    if after is None or before is None:
        return
    for rel in sorted(after - before):
        p = os.path.join(top, rel.rstrip("/"))
        real = os.path.realpath(os.path.dirname(p))
        if not (real + os.sep).startswith(os.path.realpath(top) + os.sep):
            continue
        try:
            if os.path.islink(p) or os.path.isfile(p):
                os.unlink(p)
            elif os.path.isdir(p):
                shutil.rmtree(p)
        except OSError:
            pass


def reset(top, head, ignored_before):
    git(top, "reset", "-q", "--hard", head)
    git(top, "clean", "-qffd")
    remove_new_ignored(top, ignored_before)


def fingerprint(top):
    """Verify the worktree root and fingerprint the git directories, config and hooks."""
    try:
        if git_path(top, "--show-toplevel", "worktree") != top:
            return "unreadable: worktree root changed"
        gitdir = git_path(top, "--absolute-git-dir", "git dir")
        common = git_path(top, "--git-common-dir", "git common dir")
    except GitPathError as exc:
        return f"unreadable: {exc}"
    # Git rejects `--worktree` in linked worktrees unless this extension is enabled.
    extension = git(top, "config", "--local", "--type=bool", "--default=false", "--get", "extensions.worktreeConfig")
    if extension.returncode:
        return "unreadable: worktree config extension"
    configs = []
    scopes = ("local", "worktree") if extension.stdout == "true\n" else ("local",)
    for scope in scopes:
        if scope == "worktree":
            try:
                # Only a missing file is empty. A dangling symlink must still reach Git.
                os.lstat(os.path.join(gitdir, "config.worktree"))
            except FileNotFoundError:
                configs.append([b""])
                continue
            except OSError:
                return "unreadable: worktree git config"
        result = git(top, "config", f"--{scope}", "--list", "--null", "--includes", text=False)
        if result.returncode:
            return f"unreadable: {scope} git config"
        # A sibling task or the lead can update branch tracking with `git push -u`.
        configs.append([entry for entry in result.stdout.split(b"\0") if not entry.lower().startswith(b"branch.")])
    hooks = []
    hdir = os.path.join(common, "hooks")
    if os.path.isdir(hdir):
        for n in sorted(os.listdir(hdir)):
            try:
                st = os.stat(os.path.join(hdir, n))
                hooks.append((n, st.st_size, int(st.st_mtime)))
            except OSError:
                pass
    return hashlib.sha256(repr((gitdir, common, configs, hooks)).encode()).hexdigest()


def git_layout_change(top, before_branch, before_fp):
    try:
        branch = git(top, "symbolic-ref", "-q", "HEAD")
        # A detached HEAD returns 1; other failures leave the layout unverified.
        if branch.returncode not in (0, 1) or before_branch.returncode not in (0, 1):
            return "cannot read git branch"
        if branch.stdout.strip() != before_branch.stdout.strip():
            return "branch changed"
        current_fp = fingerprint(top)
    except (OSError, UnicodeError):
        return "cannot read git layout"
    if current_fp != before_fp or current_fp.startswith("unreadable:"):
        return "git config changed"
    return None


def kill_group(pgid):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except (ProcessLookupError, PermissionError):
            return
        time.sleep(0.3)


# ---- one opencode call ---------------------------------------------------------------------------------------------

def run_model(ctx, alias, before_branch, before_fp):
    """Runs one model once; returns the attempt dict {alias, model, result, detail, ...}."""
    model = ALIASES.get(alias, alias)
    top, head = ctx["top"], ctx["head"]
    prompt = (PREAMBLE.replace("{machine}", os.path.join(os.path.dirname(os.path.abspath(__file__)), "machine.py"))
              .replace("<repo>", ctx["repo_name"]).replace("{holder}", f"kimi-{os.getpid()}") + ctx["brief"])
    cmd = [ctx["bin"], "run", "--standalone", "--auto", "--archived", "--format", "json", "-m", model, prompt]
    work = real(tempfile.mkdtemp(prefix="opencode-task-"))
    env = ctx["env"]
    if ctx.get("sandbox"):
        scratch = os.path.join(work, "tmp")
        os.mkdir(scratch, 0o700)
        data, state, cache, _config = opencode_dirs()        # its config dir stays read-only: no persistence
        brake = os.environ.get("DEV_MACHINE_HOME") or os.path.join(real("~"), ".claude", "dev-machine")
        writable = [real(p) for p in [data, state, cache, brake] + (os.environ.get("DEV_OPENCODE_ALLOW_WRITE")
                                                                     or "").split(os.pathsep) if p]
        key_file = os.environ.get("DEV_OPENCODE_KEY_FILE") or ctx["cfg"].get("key_file")
        prof = os.path.join(work, "profile.sb")
        with open(prof, "w") as fh:
            fh.write(sandbox_profile(top, scratch, real("~"), real(key_file) if key_file else None,
                                     real(config_path()), real(ctx["bin"]), writable,
                                     extra_denied=[os.path.join(real(data), n) for n in OPENCODE_LOGINS]))
        cmd = [ctx["sandbox"], "-f", prof, *cmd]
        env = dict(env, TMPDIR=scratch + os.sep)
    t0 = time.time()
    rc, timed_out = None, False
    try:
        with open(os.path.join(work, "stdout"), "w") as so, open(os.path.join(work, "stderr"), "w") as se:
            try:
                p = subprocess.Popen(cmd, cwd=top, env=env, stdin=subprocess.DEVNULL, stdout=so, stderr=se,
                                     start_new_session=True)
            except OSError as exc:
                return {"alias": alias, "model": model, "result": "crash", "detail": one_line(f"cannot start: {exc}"),
                        "minutes": 0.0, "rc": None, "tokens": usage_of([])[0], "cost": 0.0, "files": [], "text": ""}
            try:
                rc = p.wait(timeout=ctx["limit_sec"])
            except subprocess.TimeoutExpired:
                timed_out = True
                kill_group(p.pid)
                p.wait()
            except BaseException:               # Interrupted, Ctrl-C: nothing of the model may outlive the script
                kill_group(p.pid)
                raise
            else:
                kill_group(p.pid)           # leftovers of a finished run (private server, tool children)
        minutes = (time.time() - t0) / 60
        with open(os.path.join(work, "stdout"), errors="replace") as fh:
            events = parse_events(fh.read())
        with open(os.path.join(work, "stderr"), errors="replace") as fh:
            stderr = fh.read()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    tokens, cost = usage_of(events)
    att = {"alias": alias, "model": model, "minutes": minutes, "rc": None if timed_out else rc, "tokens": tokens,
           "cost": cost, "detail": "", "files": [], "text": final_text(events)[-6000:]}
    errs = error_events(events) or stderr_errors(stderr)
    att["error_text"] = one_line(errs[-1].get("message") or err_text(errs[-1])) if errs else ""
    # git first: whatever the outcome, the model must not have moved HEAD, the branch or the git config
    change = git_layout_change(top, before_branch, before_fp)
    if change:
        att.update(result="unsafe", detail=change)
        return att
    new_head = git(top, "rev-parse", "HEAD").stdout.strip()
    if new_head != head:
        if git(top, "merge-base", "--is-ancestor", head, new_head).returncode != 0:
            att.update(result="unsafe", detail="branch changed")
            return att
        n = git(top, "rev-list", "--count", f"{head}..{new_head}").stdout.strip()
        git(top, "reset", "--soft", head)
        att["undone"] = int(n or 0)
    att["files"] = changed_files(top)
    if timed_out:
        att.update(result="timeout")
    elif any(is_limit(e) for e in errs) and (rc != 0 or not att["files"]):
        att.update(result="limit", detail=one_line(next(err_text(e) for e in errs if is_limit(e))))
    elif rc != 0:
        msg = errs[-1].get("message") if errs else ""
        att.update(result="crash", detail=one_line(msg or f"exit {rc}", 80))
    elif not att["files"]:
        att.update(result="no changes")
    else:
        att.update(result="done")
    return att


# ---- run -----------------------------------------------------------------------------------------------------------

def resolve_models(spec):
    out = []
    for item in [s.strip() for s in spec.split(",") if s.strip()]:
        if item in ALIASES:
            out.append(item)
        elif re.fullmatch(r"opencode-go/[A-Za-z0-9][A-Za-z0-9._:-]{0,60}", item):
            out.append(item)
        else:
            return None
    return out or None


def cmd_run(a):
    models = resolve_models(a.models)
    if models is None:
        return bad("--models takes aliases (kimi, hy4) or opencode-go/<model> ids")
    for label, path in (("--brief", a.brief), ("--out", a.out)):
        if "\n" in path or "\r" in path:
            return bad(f"{label} path contains a line break")
    if not os.path.isfile(a.brief):
        return bad("no such --brief file")
    if os.path.getsize(a.brief) > MAX_BRIEF:
        return bad(f"--brief above {MAX_BRIEF} bytes")
    out_dir = os.path.dirname(a.out) or "."
    if not os.path.isdir(out_dir):
        return bad("no directory for --out")
    # Resolve symlinks before interpreting any subsequent `..`.
    out_dir = os.path.realpath(out_dir)
    if "\n" in out_dir or "\r" in out_dir:
        return bad("--out path contains a line break")
    out = os.path.join(out_dir, os.path.basename(a.out))
    top = git_path(".", "--show-toplevel", "worktree")
    gitdir = git_path(top, "--absolute-git-dir", "git dir")
    repo = git_path(top, "--git-common-dir", "git common dir")
    if any(os.path.commonpath((os.path.normpath(out), path)) == path for path in (gitdir, repo)):
        return bad("--out inside git metadata")
    commit = git(top, "rev-parse", "--verify", "--quiet", f"{a.head}^{{commit}}").stdout.strip()
    if not commit:
        return bad("unknown --head")
    if git(top, "rev-parse", "HEAD").stdout.strip() != commit:
        return bad("worktree is not at --head")
    if git(top, "status", "--porcelain", "-uall").stdout.strip():
        return bad("worktree has uncommitted changes")
    if (out + os.sep).startswith(top + os.sep):
        return bad("--out inside the worktree")
    limit_sec = int(os.environ.get("DEV_OPENCODE_TIMEOUT_SEC") or a.timeout_min * 60)
    with open(a.brief, encoding="utf-8", errors="replace") as fh:
        brief = fh.read()

    lines = []                                  # what goes into --out besides the result
    key = None                                  # set below; kept out of everything written or printed

    def scrub(text):
        return text.replace(key, "***") if key else text

    def finish(code, reason=None, att=None, tried=()):
        head_lines = ["worker: opencode-task"]
        if att:
            head_lines.append(f"model: {att['model']}")
        if tried:
            head_lines.append("tried: " + ", ".join(tried))
        head_lines += lines
        if reason:
            head_lines.append(f"fallback: {reason}")
        if att and code == 0:
            files = att["files"]
            head_lines.append("files: " + ", ".join(files))
            attn = [f for f in files if ATTENTION.search(f)]
            if attn:
                head_lines.append("review-attention: " + ", ".join(attn))
            head_lines.append(f"minutes: {att['minutes']:.1f}")
            head_lines.append("tokens: " + " ".join(f"{k} {v}" for k, v in att["tokens"].items()))
            if att.get("error_text"):
                head_lines.append(f"errors: {att['error_text']} (the session reported it; the result may be partial)")
            if att.get("undone"):
                head_lines.append(f"commits-undone: {att['undone']}")
            head_lines += ["", "--- the model's final message ---", att["text"] or "(none)"]
        elif att and att["text"]:
            head_lines += ["", "--- the model's last message ---", att["text"][-1500:]]
        try:
            with open(out, "w", encoding="utf-8") as fh:
                fh.write(scrub("\n".join(head_lines)) + "\n")
        except OSError as exc:
            print(f"opencode-task.py: cannot write --out: {exc}", file=sys.stderr)
        if reason:
            say(scrub(f"fallback: {reason}"))
        else:
            say(f"ok: {att['model']}, {len(att['files'])} files, out {out}")
        return code

    cfg = config()
    key = load_key(cfg)
    if not key:
        return finish(3, "no OpenCode key (set OPENCODE_API_KEY or DEV_OPENCODE_KEY_FILE)")
    binary = find_bin(cfg)
    if not binary:
        return finish(3, "opencode not found")
    lines.append(f"bin: {binary}")
    sandbox, why = sandbox_check()
    if sandbox:
        lines.append("sandbox: on (the listed secrets unreadable; writes only to the worktree, temp, the opencode "
                     "data dirs and the load brake)")
    else:
        lines.append(f"sandbox: OFF - {why}; the model ran with your full rights")
        print(f"opencode-task.py: warning: sandbox: OFF - {why}; the model runs with your full rights",
              file=sys.stderr)
    ignored = ignored_now(top)
    ctx = {"top": top, "head": commit, "brief": brief, "bin": binary, "env": child_env(key), "sandbox": sandbox,
           "cfg": cfg, "repo_name":
           os.path.basename(os.path.dirname(repo) if os.path.basename(repo) == ".git" else repo),
           "limit_sec": limit_sec}
    tried, limited = [], []
    for alias in models:
        if alias in limited:                       # skipped below: the quota meters are used up
            continue
        age = marker_age_min(alias)
        if age is not None and age < MARKER_MIN:
            stamp = datetime.datetime.fromtimestamp(os.path.getmtime(marker(alias)), datetime.timezone.utc)
            tried.append(f"{alias} (skipped: limit reported {stamp:%H:%M} UTC, no call for an hour)")
            limited.append(alias)
            continue
        before = None
        try:
            before = git(top, "symbolic-ref", "-q", "HEAD"), fingerprint(top)
            if before[1].startswith("unreadable:"):
                return bad(before[1])
            att = run_model(ctx, alias, *before)
        except (Interrupted, KeyboardInterrupt):
            change = git_layout_change(top, *before) if before else "cannot verify git layout"
            if change:
                return finish(3, f"interrupted, unsafe: {change} - worktree left as it is", None, tried)
            reset(top, commit, ignored)
            return finish(3, "interrupted", None, tried)
        snap, _ = snapshot(key, cfg)
        record(repo, att["model"], att["minutes"], att["rc"], att["result"], att["tokens"], att["cost"],
               {n: snap[n] for n in MARGINS} if snap else None)
        label = att["result"] + (f": {att['detail']}" if att["result"] in ("limit", "unsafe") and att["detail"] else "")
        tried.append(f"{alias} ({att['result']})")
        if att["result"] == "done":
            return finish(0, None, att, tried)
        if att["result"] == "limit":
            set_marker(alias, att["detail"] or "limit")
            limited.append(alias)
            lines.append(f"{alias}: {label}")
            reset(top, commit, ignored)
            if snap and snap["status"] == "exhausted":     # one allowance for every Go model: the next one fails too
                rest = [m for m in models if m not in limited and m != alias]
                tried += [f"{m} (skipped: Go quota exhausted)" for m in rest]
                limited += rest
            continue
        lines.append(f"{alias}: {label}")
        if att["result"] == "unsafe":              # left as it is: the caller inspects or discards the worktree
            return finish(3, att["detail"], att, tried)
        reset(top, commit, ignored)
        reason = f"crash ({alias}: {att['detail']})" if att["result"] == "crash" else att["result"]
        return finish(3, reason, att, tried)
    return finish(3, f"limit ({', '.join(limited)})", None, tried)


# ---- usage ---------------------------------------------------------------------------------------------------------

def read_jsonl(name):
    try:
        with open(os.path.join(state_dir(), name), encoding="utf-8") as fh:
            rows = fh.read().splitlines()
    except OSError:
        return
    for row in rows:
        try:
            r = json.loads(row)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("t"), (int, float)):
            yield r


def day_of(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d")


def cmd_usage(a):
    cutoff = time.time() - a.days * 86400
    per, days = {}, {}
    for r in read_jsonl("usage.jsonl"):
        if r["t"] < cutoff:
            continue
        d = per.setdefault(str(r.get("model")), {"runs": 0, "minutes": 0.0, "results": {}, "cost": 0.0,
                                                 "tokens": {"input": 0, "output": 0, "reasoning": 0,
                                                            "cache_read": 0, "cache_write": 0}})
        dd = days.setdefault(day_of(r["t"]), {"runs": 0, "minutes": 0.0, "output_tokens": 0, "peak_rolling": None,
                                              "peak_weekly": None, "monthly": None})
        d["runs"] += 1
        dd["runs"] += 1
        d["minutes"] = round(d["minutes"] + float(r.get("minutes") or 0), 2)
        dd["minutes"] = round(dd["minutes"] + float(r.get("minutes") or 0), 2)
        d["results"][str(r.get("result"))] = d["results"].get(str(r.get("result")), 0) + 1
        d["cost"] = round(d["cost"] + float(r.get("cost") or 0), 6)
        for k in d["tokens"]:
            v = (r.get("tokens") or {}).get(k)
            d["tokens"][k] += int(v) if isinstance(v, (int, float)) else 0
        out = (r.get("tokens") or {}).get("output")
        dd["output_tokens"] += int(out) if isinstance(out, (int, float)) else 0
    for r in read_jsonl("quota.jsonl"):
        if r["t"] < cutoff:
            continue
        dd = days.setdefault(day_of(r["t"]), {"runs": 0, "minutes": 0.0, "output_tokens": 0, "peak_rolling": None,
                                              "peak_weekly": None, "monthly": None})
        for key, field in (("peak_rolling", "rolling"), ("peak_weekly", "weekly")):
            if isinstance(r.get(field), (int, float)):
                dd[key] = max(dd[key] if dd[key] is not None else 0, int(r[field]))
        if isinstance(r.get("monthly"), (int, float)):
            dd["monthly"] = int(r["monthly"])           # the day's last snapshot
    if a.json:
        print(json.dumps({"models": per, "days": dict(sorted(days.items()))}, indent=1))
    elif not per and not days:
        say(f"no runs in the last {a.days} days")
    else:
        for m, d in sorted(per.items()):
            res = ", ".join(f"{k} {v}" for k, v in sorted(d["results"].items()))
            tk = d["tokens"]
            say(f"{m}: {d['runs']} runs ({res}), {d['minutes']} min, tokens in {tk['input']} out {tk['output']} "
                f"reasoning {tk['reasoning']} cache {tk['cache_read']}/{tk['cache_write']}, cost {d['cost']}")
        pct = lambda v: "-" if v is None else f"{v}%"
        for day, d in sorted(days.items()):
            say(f"{day}: {d['runs']} runs, {d['minutes']} min, 5h peak {pct(d['peak_rolling'])}, "
                f"week peak {pct(d['peak_weekly'])}, month {pct(d['monthly'])}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--brief", required=True)
    r.add_argument("--head", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--models", default=",".join(DEFAULT_MODELS))
    r.add_argument("--timeout-min", type=int, default=60)
    u = sub.add_parser("usage")
    u.add_argument("--days", type=int, default=30)
    u.add_argument("--json", action="store_true")
    q = sub.add_parser("quota")
    q.add_argument("--json", action="store_true")
    q.add_argument("--no-log", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd != "run":
        return {"usage": cmd_usage, "quota": cmd_quota}[a.cmd](a)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, _interrupt)
    try:
        return cmd_run(a)
    except GitPathError as exc:
        return bad(str(exc))
    except Exception as exc:                       # the caller reads exit 3 as "do it with Claude"; never a traceback
        say(f"fallback: crash (script: {one_line(f'{type(exc).__name__}: {exc}')})")
        return 3


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""A command that takes longer than ~4 minutes, for a subagent: start it once, wait for it in stretches.

  python3 long-run.py [--max-min 120] -- <command> [args]   one argument alone is a shell line (bash -c)
  python3 long-run.py wait <run>                            the next stretch, as often as it says "still running"
  python3 long-run.py stop <run>                            end it and everything it started

Why: a subagent's prompt cache lives 5 minutes. One Bash call that waits longer makes the next request write the whole
context again (12 times the price of reading it); a call every 3.5 minutes keeps it. A main session's cache lives an
hour: it needs none of this.

Each call returns after 210 s at the latest (Bash `timeout` 300000) with one of
  still running … : go on with `… wait <run>`            exit 75
  exit <code> after <time>                               that exit code (a signal: 128 + its number)
and the end of the output; the whole output stays in the named log. Exit 2: usage or unknown run; 124: stopped at
--max-min, or nobody asked for 30 min (its agent is gone); 143: `stop`; 70: the run died without an exit code.

The command runs in its own process group under a small supervisor that outlives this call and ends with the command;
what the command leaves behind in its group ends with it. `machine.py heavy run …` goes in as the command: it keeps its
slot over all stretches and frees it at the end, also at `stop`.
"""
import fcntl
import math
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RUNNING, DIED, EXPIRED, STOPPED = 75, 70, 124, 143
TAIL, TAIL_BYTES = 100, 16_000  # lines, bytes of output shown at the end


def setting(name, default):
    return float(os.environ.get(f"DEV_LONG_RUN_{name}") or default)


def base():
    return Path(tempfile.gettempdir())


def write(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def span(seconds):
    return f"{int(seconds) // 60} min {int(seconds) % 60} s"


def end_group(pid, sig):
    try:
        os.killpg(pid, sig)
        return True
    except (ProcessLookupError, PermissionError):  # nobody left in it (macOS: EPERM for a group of zombies)
        return False


def started_at(pid):
    """When the process began: a number used again has another time."""
    r = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    return r.stdout.strip()


def end_orphan(d):
    """The supervisor was killed: end the command it left behind, if that number is still the same process."""
    try:
        pid, began = (d / "child").read_text().split(" ", 1)
    except (OSError, ValueError):
        return
    if began and started_at(int(pid)) == began:
        end_group(int(pid), signal.SIGTERM)
        time.sleep(min(2, setting("GRACE", 10)))
        end_group(int(pid), signal.SIGKILL)


def supervise(d, max_min, cmd):
    """Run the command, end it when asked, overdue or forgotten, and write `<code> <seconds> <why>`."""
    start, why = time.time(), ""
    asked = []
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, lambda *_: asked.append(1))
    try:
        child = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        print(f"{cmd[0]}: {e.strerror}", flush=True)
        write(d / "exit", f"{127 if isinstance(e, FileNotFoundError) else 126} 0 ")
        return
    code = None
    try:
        write(d / "child", f"{child.pid} {started_at(child.pid)}")
        while code is None:
            try:
                code = child.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                if asked or (d / "stop").exists():
                    code, why = STOPPED, "stopped"
                elif time.time() - start > max_min * 60:
                    code, why = EXPIRED, f"stopped at its time limit of {max_min:g} min"
                elif time.time() - (d / "seen").stat().st_mtime > setting("LEASE", 1800):
                    code, why = EXPIRED, "stopped: nobody asked for it any more"
    finally:  # also when its own files fail: the command never outlives its supervisor
        end_group(child.pid, signal.SIGTERM)
        grace = time.time() + setting("GRACE", 10)
        while time.time() < grace and (child.poll() is None or end_group(child.pid, 0)):
            time.sleep(0.1)
        if child.poll() is None or end_group(child.pid, 0):
            end_group(child.pid, signal.SIGKILL)
        child.wait()
    write(d / "exit", f"{code if code >= 0 else 128 - code} {time.time() - start:.0f} {why}")


def supervised(d):
    with open(d / "lock") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def tail(d, n):
    with open(d / "log", "rb") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - TAIL_BYTES))
        lines = f.read(TAIL_BYTES).decode(errors="replace").splitlines()
    cut = ["[more in the log]"] if size > TAIL_BYTES or len(lines) > n else []
    return "\n".join(cut + lines[-n:])


def wait(d):
    began, end = float((d / "started").read_text()), time.monotonic() + setting("STRETCH", 210)
    while True:
        (d / "seen").touch()
        watched = supervised(d)  # before the look at `exit`: the supervisor writes it last
        if (d / "exit").exists():
            code, seconds, why = (d / "exit").read_text().split(" ", 2)
            print(tail(d, TAIL))
            print(f"exit {code} after {span(float(seconds))}" + (f" ({why})" if why else "") + f"; log: {d / 'log'}")
            return int(code)
        if not watched:
            end_orphan(d)
            print(tail(d, TAIL))
            print(f"exit {DIED}: the run died without an exit code, no result; log: {d / 'log'}")
            return DIED
        if time.monotonic() >= end:
            print(tail(d, 1)[-500:])
            print(f"still running after {span(time.time() - began)}: go on with "
                  f"python3 {shlex.quote(os.path.abspath(__file__))} wait {d.name}")
            return RUNNING
        time.sleep(0.2)


def main(argv):
    if len(argv) == 2 and argv[0] in ("wait", "stop"):
        d = base() / argv[1]
        if not re.fullmatch(r"long-run-\w+", argv[1]) or not (d / "started").exists():
            print(f"unknown run {argv[1]}", file=sys.stderr)
            return 2
        if argv[0] == "stop":
            (d / "stop").touch()
        return wait(d)
    max_min = 120.0
    if argv[:1] == ["--max-min"]:
        try:
            max_min = float(argv[1])
        except (IndexError, ValueError):
            argv = []
        argv = argv[2:]
    if argv[:1] != ["--"] or len(argv) < 2 or not (math.isfinite(max_min) and max_min > 0):
        print(__doc__, file=sys.stderr)
        return 2
    cmd = argv[1:] if len(argv) > 2 else ["bash", "-c", argv[1]]
    d = Path(tempfile.mkdtemp(prefix="long-run-", dir=base()))
    (d / "seen").touch()
    write(d / "started", str(time.time()))
    with open(d / "lock", "w") as lk, open(d / "log", "w") as log:
        fcntl.flock(lk, fcntl.LOCK_EX)  # the supervisor inherits it and holds it until its end
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "_supervise", str(d), str(lk.fileno()), str(max_min), *cmd],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                         pass_fds=(lk.fileno(),))
    print(f"run {d.name}", flush=True)
    return wait(d)


if __name__ == "__main__":
    if sys.argv[1:2] == ["_supervise"]:
        os.set_inheritable(int(sys.argv[3]), False)  # the command must not keep the lock
        supervise(Path(sys.argv[2]), float(sys.argv[4]), sys.argv[5:])
    else:
        sys.exit(main(sys.argv[1:]))

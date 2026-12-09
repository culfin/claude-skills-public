#!/usr/bin/env python3
"""Ports and heavy runs on a machine that several sessions share (parallel phases, other projects).

  python3 machine.py port take <project> --holder <name> [--from 3000] [--to 3199]   prints the port
  python3 machine.py port take <project> --holder <name> --keep <port>   that port again (your server on it)
  python3 machine.py port free <port> --holder <name>
  python3 machine.py heavy run <project> --holder <name> [--wait-min 0] -- <command> [args...]
  python3 machine.py heavy lock <project> --holder <name> [--wait-min 0]
  python3 machine.py heavy unlock <project> --holder <name>
  python3 machine.py heavy status          the heavy locks only
  python3 machine.py status                ports and heavy locks

A heavy run is a full test suite, a release build, a container build, a base run. The brake: at most one per
project and heavy_max per machine (default 2), and none starts while the 1-minute load average is above
heavy_load (default 2.5 x cores). Both come from $DEV_HEAVY_MAX / $DEV_HEAVY_LOAD, else from
$DEV_MACHINE_HOME/config.json ({"heavy_max": 2, "heavy_load": 25}), else the defaults. The same file holds
`phase_max` ($DEV_PHASE_MAX, default 8): phase tasks working at once across all projects, which
lead-register.py `slots` checks (it keeps no entry here: the register already knows each task's state).
`heavy run` takes the slot, runs the command, frees the slot when it ends (also on SIGTERM/SIGHUP/SIGINT, passed
on to the command) and exits with the command's code (killed by signal N: 128+N; not found: 127).
`heavy lock` takes the slot until `heavy unlock`. Both exit 5 when they did not get the slot ("not started" for
run); with --wait-min they wait up to that many minutes and name the reason once ("waiting: ..."; run them in
the background, their end wakes you). The holder that already has its project's slot never waits, not for the
load it makes itself either: a second `heavy run` of the same holder joins (Step D's suite and build at once),
and the slot stays until the last of them has ended.
A port is free when no entry holds it and nothing listens on it. Entries expire (ports after 12 h, heavy locks
after 3 h), so a crashed session blocks nobody for long; a `heavy run` entry goes as soon as its process is gone
and stays while it lives, at most 12 h. Renew by taking again with the same holder. A server that outlives its entry (a
prototype the owner still opens) keeps its port with --keep <port>: taken even though it listens, exit 4 when
another holder has it.
State: $DEV_MACHINE_HOME/state.json (default ~/.claude/dev-machine), guarded by a file lock.
Exit codes: 0 ok, 2 usage (an unknown command lists the valid ones), 3 no free port, 4 not the holder, 5 heavy
limit reached or load too high (not started), 6 state.json or config.json unreadable (kept as it is);
`heavy run` otherwise exits with the command's code.
"""
import argparse
import contextlib
import errno
import fcntl
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

PORT_TTL, HEAVY_TTL, RUN_TTL = 12 * 3600, 3 * 3600, 12 * 3600


class Broken(Exception):
    """state.json or config.json exists but cannot be read."""


def home() -> Path:
    return Path(os.environ.get("DEV_MACHINE_HOME") or Path.home() / ".claude" / "dev-machine")


def alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # another user's process: it lives
        return True
    except (ValueError, TypeError, OverflowError):
        return False
    return True


def heavy_alive(e, now) -> bool:
    """Keep a heavy entry while a `heavy run` of it lives; else a `heavy lock` until its TTL, a run-only entry not."""
    if not isinstance(e, dict):
        return False
    if "pids" in e:
        e["pids"] = [p for p in e["pids"] if alive(p)]
        if e["pids"]:  # a hung command or a reused pid holds no slot past RUN_TTL
            return now - e.get("at", 0) < RUN_TTL
        if not e.get("lock"):
            return False
    return now - e.get("at", 0) < HEAVY_TTL


@contextlib.contextmanager
def state():
    """The state dict, locked for the whole block and saved after it; expired entries dropped."""
    home().mkdir(parents=True, exist_ok=True)
    with open(home() / "state.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = home() / "state.json"
        try:
            st = json.loads(path.read_text()) if path.exists() else {}
            if not isinstance(st, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as exc:  # never wipe what other sessions hold
            raise Broken(f"{path} unreadable ({exc}); fix or remove it by hand")
        now = time.time()
        st = {"ports": {p: e for p, e in st.get("ports", {}).items() if now - e.get("at", 0) < PORT_TTL},
              "heavy": {k: e for k, e in st.get("heavy", {}).items() if heavy_alive(e, now)}}
        yield st
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
        tmp.replace(path)


def config() -> dict:
    path = home() / "config.json"
    if not path.exists():
        return {}
    try:
        c = json.loads(path.read_text())
        if not isinstance(c, dict):
            raise ValueError("not an object")
        return c
    except (OSError, ValueError) as exc:
        raise Broken(f"{path} unreadable ({exc}); fix or remove it by hand")


def limits():
    """(heavy_max, heavy_load): environment, else config.json, else 2 and 2.5 x cores."""
    c = config()
    try:
        hmax = int(os.environ.get("DEV_HEAVY_MAX") or c.get("heavy_max", 2))
        hload = float(os.environ.get("DEV_HEAVY_LOAD") or c.get("heavy_load", 2.5 * (os.cpu_count() or 1)))
    except (TypeError, ValueError) as exc:
        raise Broken(f"heavy_max/heavy_load invalid ({exc}); fix DEV_HEAVY_MAX, DEV_HEAVY_LOAD or config.json")
    return hmax, hload


def phase_max() -> int:
    """Phase tasks running at once on the machine (`lead-register.py slots`): $DEV_PHASE_MAX, else config.json, else 8."""
    try:
        return int(os.environ.get("DEV_PHASE_MAX") or config().get("phase_max", 8))
    except (TypeError, ValueError) as exc:
        raise Broken(f"phase_max invalid ({exc}); fix DEV_PHASE_MAX or config.json")


def load1() -> float:
    """1-minute load average; DEV_LOAD replaces the measurement (tests)."""
    return float(os.environ.get("DEV_LOAD") or os.getloadavg()[0])


def listening(port: int) -> bool:
    """Something answers on loopback (Vite binds ::1 only) or the port cannot be bound on any address."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        with socket.socket(family) as s:
            s.settimeout(0.3)
            try:
                if s.connect_ex((host, port)) == 0:
                    return True
            except OSError:
                pass
    for family, host in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):
        with socket.socket(family) as s:
            try:
                s.bind((host, port))
            except OSError as exc:
                if family == socket.AF_INET or exc.errno not in (errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL):  # no IPv6 here
                    return True
    return False


def port_take(a) -> int:
    with state() as st:
        if a.keep is not None:
            e = st["ports"].get(str(a.keep))
            if e and e["holder"] != a.holder:
                print(f"port {a.keep} is held by {e['holder']} ({e['project']})", file=sys.stderr)
                return 4
            st["ports"][str(a.keep)] = {"project": a.project, "holder": a.holder, "at": time.time()}
            print(a.keep)
            return 0
        for p, e in sorted(st["ports"].items()):
            if e["project"] == a.project and e["holder"] == a.holder:
                e["at"] = time.time()
                print(p)
                return 0
        for port in range(a.lo, a.hi + 1):
            if str(port) not in st["ports"] and not listening(port):
                st["ports"][str(port)] = {"project": a.project, "holder": a.holder, "at": time.time()}
                print(port)
                return 0
    print(f"no free port in {a.lo}-{a.hi}", file=sys.stderr)
    return 3


def port_free(a) -> int:
    with state() as st:
        e = st["ports"].get(str(a.port))
        if e and e["holder"] != a.holder:
            print(f"port {a.port} is held by {e['holder']} ({e['project']})", file=sys.stderr)
            return 4
        st["ports"].pop(str(a.port), None)
    return 0


def acquire(project, holder, wait_min, pid=None):
    """Take or join the project's heavy slot: (0, None), or (5, why it was not taken). pid None = `heavy lock`."""
    limit, max_load = limits()
    deadline = time.monotonic() + wait_min * 60
    poll = float(os.environ.get("DEV_HEAVY_POLL") or 30)
    told = None
    while True:
        with state() as st:
            mine = st["heavy"].get(project)
            if mine and mine["holder"] == holder:  # its own slot: never waits, not for its own load either
                mine["at"] = time.time()
                if pid is None or "pids" not in mine:  # an entry without runs is a lock (also an older one)
                    mine["lock"] = True
                if pid is not None:
                    mine.setdefault("pids", []).append(pid)
                return 0, None
            load = load1()
            if mine:
                why = f"{project} already runs one ({mine['holder']})"
            elif len(st["heavy"]) >= limit:
                why = f"the machine runs {len(st['heavy'])} of {limit}"
            elif load > max_load:
                why = f"load {load:g} > {max_load:g} (1-minute load average; DEV_HEAVY_LOAD or config.json heavy_load)"
            else:
                st["heavy"][project] = ({"holder": holder, "at": time.time(), "lock": True} if pid is None
                                        else {"holder": holder, "at": time.time(), "pids": [pid]})
                return 0, None
        if time.monotonic() >= deadline:
            return 5, why + (f", gave up after {wait_min:g} min" if wait_min else "")
        reason = "load" if why.startswith("load ") else why  # a changing load value is the same reason
        if reason != told:
            told = reason
            print(f"waiting: {why}", file=sys.stderr, flush=True)
        time.sleep(min(poll, max(0.1, deadline - time.monotonic())))


def heavy_lock(a) -> int:
    rc, why = acquire(a.project, a.holder, a.wait_min)
    if rc:
        print(f"{'load too high' if why.startswith('load ') else 'heavy limit reached'}: {why}", file=sys.stderr)
    return rc


class Interrupted(Exception):
    pass


def release(project, holder, pid):
    """Drop this run's pid; the slot goes with the last run unless `heavy lock` holds it."""
    with state() as st:
        e = st["heavy"].get(project)
        if not e or e["holder"] != holder:
            return
        e["pids"] = [p for p in e.get("pids", []) if p != pid]
        if not e["pids"] and not e.get("lock"):
            st["heavy"].pop(project, None)


def heavy_run(a) -> int:
    cmd = a.cmd
    if not cmd:
        print("heavy run needs a command: heavy run <project> --holder <name> -- <command> [args...]", file=sys.stderr)
        return 2
    run = {"phase": "waiting", "child": None, "pending": []}

    def on_signal(signum, _frame):
        child = run["child"]
        if run["phase"] == "running" and child is not None:
            if child.poll() is None:
                child.send_signal(signum)  # the command ends, then the slot is freed below
        elif run["phase"] == "starting":
            run["pending"].append(signum)  # Popen may already have forked: passed on once it returns
        else:
            raise Interrupted(signum)

    sigs = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)
    for sig in sigs:
        signal.signal(sig, on_signal)
    pid = os.getpid()
    try:
        rc, why = acquire(a.project, a.holder, a.wait_min, pid)
        if rc:
            print(f"heavy run not started: {why}", file=sys.stderr)
            return rc
        run["phase"] = "starting"
        try:
            run["child"] = subprocess.Popen(cmd)
        except OSError as exc:
            print(f"heavy run: {cmd[0]}: {exc.strerror or exc}", file=sys.stderr)
            return 127
        run["phase"] = "running"
        for signum in run["pending"]:
            on_signal(signum, None)
        code = run["child"].wait()
        return 128 - code if code < 0 else code
    except Interrupted as exc:
        return 128 + exc.args[0]
    finally:
        for sig in sigs:
            signal.signal(sig, signal.SIG_IGN)
        release(a.project, a.holder, pid)


def heavy_unlock(a) -> int:
    with state() as st:
        e = st["heavy"].get(a.project)
        if e and e["holder"] != a.holder:
            print(f"heavy lock of {a.project} is held by {e['holder']}", file=sys.stderr)
            return 4
        if e and e.get("pids"):  # a `heavy run` of this holder still runs: it frees the slot at its end
            e.pop("lock", None)
        else:
            st["heavy"].pop(a.project, None)
    return 0


def _heavy_lines(st, now):
    for k, e in sorted(st["heavy"].items()):
        runs = f", {len(e['pids'])} run" if e.get("pids") else ""
        yield f"heavy {k}: {e['holder']} ({int((now - e['at']) / 60)} min{runs})"


def heavy_status(_a) -> int:
    with state() as st:
        now = time.time()
        for line in _heavy_lines(st, now):
            print(line)
        if not st["heavy"]:
            print("no heavy run")
    return 0


def status(_a) -> int:
    with state() as st:
        now = time.time()
        for p, e in sorted(st["ports"].items()):
            print(f"port {p}: {e['project']} {e['holder']} ({int((now - e['at']) / 60)} min)")
        for line in _heavy_lines(st, now):
            print(line)
        if not st["ports"] and not st["heavy"]:
            print("nothing held")
    return 0


COMMANDS = "port take, port free, heavy run, heavy lock, heavy unlock, heavy status, status"


class Parser(argparse.ArgumentParser):
    def error(self, message):
        if "invalid choice" in message:
            message += f" — machine.py commands: {COMMANDS}"
        super().error(message)


def main(argv=None) -> int:
    ap = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="kind", required=True)
    port = sub.add_parser("port").add_subparsers(dest="op", required=True)
    take = port.add_parser("take")
    take.add_argument("project")
    take.add_argument("--holder", required=True)
    take.add_argument("--from", dest="lo", type=int, default=3000)
    take.add_argument("--to", dest="hi", type=int, default=3199)
    take.add_argument("--keep", type=int)
    take.set_defaults(fn=port_take)
    free = port.add_parser("free")
    free.add_argument("port", type=int)
    free.add_argument("--holder", required=True)
    free.set_defaults(fn=port_free)
    heavy = sub.add_parser("heavy").add_subparsers(dest="op", required=True)
    run = heavy.add_parser("run")
    run.add_argument("project")
    run.add_argument("--holder", required=True)
    run.add_argument("--wait-min", type=float, default=0)
    run.set_defaults(fn=heavy_run)
    lock = heavy.add_parser("lock")
    lock.add_argument("project")
    lock.add_argument("--holder", required=True)
    lock.add_argument("--wait-min", type=float, default=0)
    lock.set_defaults(fn=heavy_lock)
    unlock = heavy.add_parser("unlock")
    unlock.add_argument("project")
    unlock.add_argument("--holder", required=True)
    unlock.set_defaults(fn=heavy_unlock)
    heavy.add_parser("status").set_defaults(fn=heavy_status)
    sub.add_parser("status").set_defaults(fn=status)
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[argv.index("--") + 1:] if "--" in argv else []  # heavy run's command, kept apart from its options
    a = ap.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    a.cmd = cmd
    try:
        return a.fn(a)
    except Broken as exc:
        print(str(exc), file=sys.stderr)
        return 6


if __name__ == "__main__":
    sys.exit(main())

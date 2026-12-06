#!/usr/bin/env python3
"""Ports and heavy runs on a machine that several sessions share (parallel phases, other projects).

  python3 machine.py port take <project> --holder <name> [--from 3000] [--to 3199]   prints the port
  python3 machine.py port take <project> --holder <name> --keep <port>   that port again (your server on it)
  python3 machine.py port free <port> --holder <name>
  python3 machine.py heavy lock <project> --holder <name> [--wait-min 0]
  python3 machine.py heavy unlock <project> --holder <name>
  python3 machine.py heavy status          the heavy locks only
  python3 machine.py status                ports and heavy locks

A heavy run is a full test suite, a release build, a container build. At most one per project and
$DEV_HEAVY_MAX per machine (default 2). `heavy lock` exits 5 while that limit is reached; with --wait-min
it waits up to that many minutes (run it in the background, its end wakes you). A port is free when no
entry holds it and nothing listens on it. Entries expire (ports after 12 h, heavy locks after 3 h), so a
crashed session blocks nobody for long; renew by taking again with the same holder. A server that outlives
its entry (a prototype the owner still opens) keeps its port with --keep <port>: taken even though it
listens, exit 4 when another holder has it.
State: $DEV_MACHINE_HOME/state.json (default ~/.claude/dev-machine), guarded by a file lock.
Exit codes: 0 ok, 2 usage (an unknown command lists the valid ones), 3 no free port, 4 not the holder, 5 heavy limit reached, 6 state.json unreadable
(kept as it is).
"""
import argparse
import contextlib
import errno
import fcntl
import json
import os
import socket
import sys
import time
from pathlib import Path

PORT_TTL, HEAVY_TTL = 12 * 3600, 3 * 3600


class Broken(Exception):
    """state.json exists but cannot be read."""


def home() -> Path:
    return Path(os.environ.get("DEV_MACHINE_HOME") or Path.home() / ".claude" / "dev-machine")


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
              "heavy": {k: e for k, e in st.get("heavy", {}).items() if now - e.get("at", 0) < HEAVY_TTL}}
        yield st
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
        tmp.replace(path)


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


def heavy_lock(a) -> int:
    limit = int(os.environ.get("DEV_HEAVY_MAX", "2"))
    deadline = time.monotonic() + a.wait_min * 60
    while True:
        with state() as st:
            mine = st["heavy"].get(a.project)
            if mine and mine["holder"] == a.holder:
                mine["at"] = time.time()
                return 0
            if not mine and len(st["heavy"]) < limit:
                st["heavy"][a.project] = {"holder": a.holder, "at": time.time()}
                return 0
            why = (f"{a.project} already runs one ({mine['holder']})" if mine
                   else f"the machine runs {len(st['heavy'])} of {limit}")
        if time.monotonic() >= deadline:
            print(f"heavy limit reached: {why}", file=sys.stderr)
            return 5
        time.sleep(min(30, max(1, deadline - time.monotonic())))


def heavy_unlock(a) -> int:
    with state() as st:
        e = st["heavy"].get(a.project)
        if e and e["holder"] != a.holder:
            print(f"heavy lock of {a.project} is held by {e['holder']}", file=sys.stderr)
            return 4
        st["heavy"].pop(a.project, None)
    return 0


def heavy_status(_a) -> int:
    with state() as st:
        now = time.time()
        for k, e in sorted(st["heavy"].items()):
            print(f"heavy {k}: {e['holder']} ({int((now - e['at']) / 60)} min)")
        if not st["heavy"]:
            print("no heavy run")
    return 0


def status(_a) -> int:
    with state() as st:
        now = time.time()
        for p, e in sorted(st["ports"].items()):
            print(f"port {p}: {e['project']} {e['holder']} ({int((now - e['at']) / 60)} min)")
        for k, e in sorted(st["heavy"].items()):
            print(f"heavy {k}: {e['holder']} ({int((now - e['at']) / 60)} min)")
        if not st["ports"] and not st["heavy"]:
            print("nothing held")
    return 0


COMMANDS = "port take, port free, heavy lock, heavy unlock, heavy status, status"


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
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except Broken as exc:
        print(str(exc), file=sys.stderr)
        return 6


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Ports and heavy runs on a machine that several sessions share (parallel phases, other projects).

  python3 machine.py port take <project> --holder <name> [--from 3000] [--to 3199]   prints the port
  python3 machine.py port take <project> --holder <name> --keep <port>   that port again (your server on it)
  python3 machine.py port take <project> --holder <name> --link   a second port: the server behind a Prototype:/URL: link
  python3 machine.py port free <port> --holder <name> [--stop]   --stop first kills what listens on it and below
  python3 machine.py port check --holder <name>   servers still listening on its ports (a link port is left alone)
  python3 machine.py heavy run <project> --holder <name> [--wait-min 0] -- <command> [args...]
  python3 machine.py heavy lock <project> --holder <name> [--wait-min 0]
  python3 machine.py heavy unlock <project> --holder <name>
  python3 machine.py heavy status          the heavy locks only
  python3 machine.py status                ports and heavy locks
  python3 machine.py heavy broker <project> --holder <name> --want <file> --reply <dir> --parent <pid>   codex-build.sh only

A heavy run is a full test suite, a release build, a container build, a base run. The brake: at most one per
project and heavy_max per machine (default 2), and none starts while the CPU use of all cores, averaged over
about a minute, is above heavy_cpu percent (default 80; see cpu_percent). A heavy_load set (older configs: the
1-minute load average) brakes as well; unset, the load average decides nothing. All come from $DEV_HEAVY_MAX /
$DEV_HEAVY_CPU / $DEV_HEAVY_LOAD, else from $DEV_MACHINE_HOME/config.json ({"heavy_max": 2, "heavy_cpu": 80}),
else the defaults. The same file holds
`phase_max` ($DEV_PHASE_MAX, default 6): phase, debug and ui tasks working at once across all projects, and
`phase_reserve` ($DEV_PHASE_RESERVE, `{"<repo>": 1}` or `repo=1,other=2`): machine slots kept free for that repo,
which lead-register.py `slots` checks (it keeps no entry here: the register already knows each task's state).
`heavy run` takes the slot, runs the command, frees the slot when it ends (also on SIGTERM/SIGHUP/SIGINT, passed
on to the command) and exits with the command's code (killed by signal N: 128+N; not found: 127).
`heavy lock` takes the slot until `heavy unlock`. Both exit 5 when they did not get the slot ("not started" for
run); with --wait-min they wait up to that many minutes and name the reason once ("waiting: ..."; run them in
the background, their end wakes you). The holder that already has its project's slot never waits, not for the
load it makes itself either: a second `heavy run` of the same holder joins (Step D's suite and build at once),
and the slot stays until the last of them has ended.
A port is free when no entry holds it and nothing listens on it. Entries expire (ports after 12 h, heavy locks
after 3 h), so a crashed session blocks nobody for long; a `heavy run` entry goes as soon as its process is gone
and stays while it lives, at most 12 h. Renew by taking again with the same holder. A link port (`port take --link`, the server behind a Prototype:/URL: link) keeps its entry while its
server listens, past 12 h (--keep <port> renews one): taken even though it listens, exit 4 when another holder has it.
State: $DEV_MACHINE_HOME/state.json (default ~/.claude/dev-machine), guarded by a file lock; temp files a killed
writer left (.state-*.tmp, over 10 min old) go on the next pass.
Codex sandbox ($DEV_MACHINE_SANDBOX, a private state copy; codex-build.sh): with $DEV_MACHINE_BROKER (a dir the host
writes, Codex only reads) a heavy slot is asked of the host's `heavy broker`, which holds a real one in the shared state
while the sandbox holds any (`<--want file>` exists), so heavy_max counts Codex's runs too; it frees it when the want
file goes, on SIGTERM or when --parent ends. `port free --stop` is off there; `port take` says so where binding a port
is not permitted (network off).
Exit codes: 0 ok, 2 usage (an unknown command lists the valid ones), 3 no free port, 4 not the holder (`--stop` of a
port nobody took kills nothing), 7 `port check` found a server still up or `--stop` could not end it or the listener
is a container runtime/system service (never stopped), 5 heavy
limit reached or machine too busy (not started), 6 state.json or config.json unreadable (kept as it is);
`heavy run` otherwise exits with the command's code.
"""
import argparse
import contextlib
import errno
import fcntl
import json
import math
import os
import re
import secrets
import signal
import socket
import stat
import subprocess
import sys
import tempfile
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


def read_plain(path):
    """The text of a regular file, never through a symlink (another writer may plant one); None if missing."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        return None
    with os.fdopen(fd) as fh:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        return fh.read()


def valid(e, port=False) -> bool:
    """An entry machine.py could have written: a dict with a finite numeric `at`, a string `holder` (ports also a
    string `project`) and integer `pids`; others are ignored, not fatal (an endless `at` would outlive every TTL)."""
    if not isinstance(e, dict):
        return False
    at, pids = e.get("at"), e.get("pids", [])
    return (isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at)
            and isinstance(e.get("holder"), str) and (not port or isinstance(e.get("project"), str))
            and isinstance(pids, list) and all(isinstance(p, int) and not isinstance(p, bool) for p in pids))


TEMP_TTL = 600


def sweep_temps():
    """Remove .state-*.tmp a killed writer left (older than TEMP_TTL, judged by lstat): the file or link itself,
    never a link's target, never a dir or another name. Runs under the lock, so no writer is between its steps."""
    now = time.time()
    with contextlib.suppress(OSError), os.scandir(home()) as it:
        for e in it:
            if not (e.name.startswith(".state-") and e.name.endswith(".tmp")):
                continue
            with contextlib.suppress(OSError):
                st = e.stat(follow_symlinks=False)
                if (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)) and now - st.st_mtime > TEMP_TTL:
                    os.unlink(e.path)


@contextlib.contextmanager
def state():
    """The state dict, locked for the whole block and saved after it; expired and invalid entries dropped.
    Lock and state never follow a symlink; the new state goes through a fresh temp file (O_EXCL)."""
    home().mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(home() / "state.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        raise Broken(f"{home() / 'state.lock'} unusable ({exc}); remove it by hand")
    with os.fdopen(fd, "r+") as lock:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Broken(f"{home() / 'state.lock'} is not a regular file; remove it by hand")
        fcntl.flock(lock, fcntl.LOCK_EX)
        sweep_temps()
        path = home() / "state.json"
        try:
            text = read_plain(path)
            st = json.loads(text) if text is not None else {}
            if not isinstance(st, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as exc:  # never wipe what other sessions hold
            raise Broken(f"{path} unreadable ({exc}); fix or remove it by hand")
        now = time.time()
        raw_waiting = st.get("waiting")
        for k in ("ports", "heavy"):
            if not isinstance(st.get(k, {}), dict):
                raise Broken(f"{path}: {k} is no object; fix or remove it by hand")
        # An `at` in the future (clock skew aside) never expires: as invalid as a missing one.
        part = lambda k: {n: e for n, e in st.get(k, {}).items() if valid(e, k == "ports") and e["at"] <= now + 300}
        st = {"ports": {p: e for p, e in part("ports").items()
                        if now - e.get("at", 0) < PORT_TTL or (e.get("link") and p.isdigit() and listening(int(p)))},
              "heavy": {k: e for k, e in part("heavy").items() if heavy_alive(e, now)}}
        if isinstance(raw_waiting, dict) and raw_waiting:   # sandbox runs waiting for the broker: pid -> since
            st["waiting"] = {p: t for p, t in raw_waiting.items() if p.isdigit() and isinstance(t, (int, float))
                             and not isinstance(t, bool) and now - HEAVY_TTL < t <= now + 300 and alive(p)}
        yield st
        tfd, tmp = tempfile.mkstemp(dir=home(), prefix=".state-", suffix=".tmp")
        try:
            with os.fdopen(tfd, "w") as fh:
                fh.write(json.dumps(st, indent=1, sort_keys=True))
            os.replace(tmp, path)       # replaces a planted symlink itself, never its target
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise


def config() -> dict:
    path = home() / "config.json"
    try:
        text = read_plain(path)
        if text is None:
            return {}
        c = json.loads(text)
        if not isinstance(c, dict):
            raise ValueError("not an object")
        return c
    except (OSError, ValueError) as exc:
        raise Broken(f"{path} unreadable ({exc}); fix or remove it by hand")


def limits():
    """(heavy_max, heavy_cpu, heavy_load or None): environment, else config.json, else 2, 80 % and no load limit."""
    c = config()
    try:
        hmax = int(os.environ.get("DEV_HEAVY_MAX") or c.get("heavy_max", 2))
        raw = os.environ.get("DEV_HEAVY_LOAD") or c.get("heavy_load")
        hload = None if raw is None else float(raw)
    except (TypeError, ValueError) as exc:
        raise Broken(f"heavy_max/heavy_load invalid ({exc}); fix DEV_HEAVY_MAX, DEV_HEAVY_LOAD or config.json")
    try:
        raw = os.environ.get("DEV_HEAVY_CPU") or c.get("heavy_cpu", 80)
        if isinstance(raw, bool) or not 0 < float(raw) <= 100:
            raise ValueError(f"{raw!r}, wanted a percentage above 0, at most 100")
        hcpu = float(raw)
    except (TypeError, ValueError) as exc:
        raise Broken(f"heavy_cpu invalid ({exc}); fix DEV_HEAVY_CPU or config.json")
    return hmax, hcpu, hload


def phase_max() -> int:
    """Phase, debug and ui tasks running at once on the machine (`lead-register.py slots`): $DEV_PHASE_MAX, else config.json, else 6."""
    try:
        return int(os.environ.get("DEV_PHASE_MAX") or config().get("phase_max", 6))
    except (TypeError, ValueError) as exc:
        raise Broken(f"phase_max invalid ({exc}); fix DEV_PHASE_MAX or config.json")


def phase_reserve() -> dict:
    """{repo name, lower case: machine slots kept free for it}: $DEV_PHASE_RESERVE ("repo=1,other=2"), else the
    `phase_reserve` object of config.json, else none."""
    try:
        env = os.environ.get("DEV_PHASE_RESERVE")
        if env:
            raw = dict(item.rsplit("=", 1) for item in env.split(",") if item.strip())
        else:
            raw = config().get("phase_reserve", {})
        if not isinstance(raw, dict):
            raise ValueError("not an object")
        out = {}
        for name, n in raw.items():
            if isinstance(n, (bool, float)) or int(n) < 0 or not str(name).strip():
                raise ValueError(f"{name}: {n}")
            out[str(name).strip().casefold()] = int(n)
        return out
    except (TypeError, ValueError) as exc:
        raise Broken(f"phase_reserve invalid ({exc}); fix DEV_PHASE_RESERVE (repo=1,other=2) or config.json")


def load1() -> float:
    """1-minute load average; DEV_LOAD replaces the measurement (tests)."""
    return float(os.environ.get("DEV_LOAD") or os.getloadavg()[0])


def cpu_percent() -> float:
    """CPU use of all cores in percent (0-100), averaged over about a minute, measured in well under a second;
    DEV_CPU replaces the measurement (tests). Linux: /proc/stat counters against a sample of about a minute ago
    (proc_stat_percent); elsewhere (macOS, BSD) the sum of ps's %cpu, which the kernel keeps as a decaying average
    over up to a minute. Linux's ps %cpu is a lifetime average, so it is not used there. Without either (no ps,
    no /proc) the 1-minute load average per core stands in: it overstates, so it never brakes too little."""
    if os.environ.get("DEV_CPU"):
        return float(os.environ["DEV_CPU"])
    cores = os.cpu_count() or 1
    try:
        pct = proc_stat_percent() if sys.platform.startswith("linux") else ps_percent(cores)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pct = os.getloadavg()[0] / cores * 100
    return max(0.0, min(100.0, pct))


def ps_percent(cores: int) -> float:
    """The sum of every process's %cpu over the cores (LC_ALL=C: a German locale would print "1,5")."""
    out = subprocess.run(["ps", "-A", "-o", "%cpu="], capture_output=True, text=True, timeout=15, check=True,
                         env={**os.environ, "LC_ALL": "C"}).stdout
    vals = [float(x) for x in out.split()]
    if not vals:
        raise ValueError("ps listed no process")
    return sum(vals) / cores


CPU_SAMPLES, CPU_WINDOW, CPU_KEEP = "cpu-samples.json", 60, 300


def proc_stat_percent(path="/proc/stat", before_second=None) -> float:
    """Busy share of all cores since the youngest kept sample at least CPU_WINDOW s old, else the oldest one (at
    least 1 s); with none (first call, or none in CPU_KEEP s) it compares one second. Samples [time, busy, total]
    stay in $DEV_MACHINE_HOME/cpu-samples.json, one per 10 s, CPU_KEEP s long; losing one to a parallel writer
    only shortens a window. `before_second`: a test hook before the second reading."""
    def sample():
        f = Path(path).read_text().splitlines()[0].split()
        if f[0] != "cpu":
            raise ValueError(f"{path}: no cpu line")
        v = [int(x) for x in f[1:9]]             # user nice system idle iowait irq softirq steal (guest is in user)
        total = sum(v)
        return [time.time(), total - v[3] - (v[4] if len(v) > 4 else 0), total]
    store = home() / CPU_SAMPLES
    now = sample()
    try:
        old = json.loads(read_plain(store) or "[]")
        old = [s for s in old if isinstance(s, list) and len(s) == 3
               and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in s)]
    except (OSError, ValueError):
        old = []
    old = sorted(s for s in old if 1 <= now[0] - s[0] <= CPU_KEEP and s[1] <= now[1] and s[2] <= now[2])  # not before a reboot
    aged = [s for s in old if now[0] - s[0] >= CPU_WINDOW]
    ref = aged[-1] if aged else (old[0] if old else None)
    if ref is None:
        time.sleep(1.0)
        if before_second:
            before_second()
        ref, now = now, sample()
    keep = old + ([now] if not old or now[0] - old[-1][0] >= 10 else [])
    with contextlib.suppress(OSError):
        home().mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=home(), prefix=".cpu-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(json.dumps(keep))
            os.replace(tmp, store)
        except OSError:
            os.unlink(tmp)
            raise
    if now[2] <= ref[2]:
        raise ValueError(f"{path}: counters did not move")
    return (now[1] - ref[1]) / (now[2] - ref[2]) * 100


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


def bind_denied() -> bool:
    """Binding any local port is refused (EPERM/EACCES: the Codex sandbox with network off), so listening() would
    call every port taken."""
    with socket.socket(socket.AF_INET) as s:
        try:
            s.bind(("127.0.0.1", 0))
        except PermissionError:
            return True
        except OSError:
            return False
    return False


def lsof_pids(port: int):
    """Pids of this user's processes listening on the port, or None where lsof is missing."""
    try:
        r = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return sorted({int(x) for x in r.stdout.split() if x.isdigit()})


def is_up(port: int) -> bool:
    pids = lsof_pids(port)
    return listening(port) if pids is None else bool(pids)


def process_table() -> dict:
    """{pid: parent pid} of every process."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return {int(a): int(b) for a, b in (ln.split() for ln in out.splitlines() if len(ln.split()) == 2)}


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    try:  # a killed child of a live parent stays a zombie until reaped
        return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=15).stdout.strip() in ("", "Z")
    except (OSError, subprocess.TimeoutExpired):
        return False


def stop_port(port: int) -> bool:
    """Stop what listens on the port and every process below it (never this process or one above it): SIGTERM, after
    5 s SIGKILL. True when nothing listens on it any more."""
    table = process_table()
    kids = {}
    for pid, ppid in table.items():
        kids.setdefault(ppid, []).append(pid)
    spare, p = set(), os.getpid()
    while p and p not in spare:
        spare.add(p)
        p = table.get(p, 0)
    targets, todo = set(), list(lsof_pids(port) or [])
    while todo:
        pid = todo.pop()
        if pid not in targets and pid not in spare:
            targets.add(pid)
            todo += kids.get(pid, [])
    for sig, wait in ((signal.SIGTERM, 5.0), (signal.SIGKILL, 2.0)):
        for pid in targets:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, sig)
        end = time.time() + wait
        while time.time() < end and not (all(gone(x) for x in targets) and not is_up(port)):
            time.sleep(0.1)
        if all(gone(x) for x in targets) and not is_up(port):
            break
    return not is_up(port) and all(gone(x) for x in targets)


SHARED = ("docker", "orbstack", "colima", "vpnkit", "limactl", "launchd")  # listeners that carry other tasks' containers


def shared_listener(port: int) -> str:
    """The name of a container runtime or system service listening on the port, else ''."""
    for pid in lsof_pids(port) or []:
        name = (cmdline(pid).split() or [""])[0]  # the program, not its arguments
        if any(x in name.casefold() for x in SHARED):
            return name
    return ""


def cmdline(pid: int) -> str:
    try:
        cmd = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=15).stdout.split()
        return " ".join([os.path.basename(cmd[0])] + [os.path.basename(x) for x in cmd[1:4]])[:50] if cmd else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def port_take(a) -> int:
    if bind_denied():
        print("port take: binding a port is not permitted here (Codex sandbox, network off): no server can run; "
              "name what needs one under open:", file=sys.stderr)
        return 3
    with state() as st:
        if a.keep is not None:
            e = st["ports"].get(str(a.keep))
            if e and e["holder"] != a.holder:
                print(f"port {a.keep} is held by {e['holder']} ({e['project']})", file=sys.stderr)
                return 4
            st["ports"][str(a.keep)] = {"project": a.project, "holder": a.holder, "at": time.time(), "link": True}  # only a prototype outlives its entry
            print(a.keep)
            return 0
        for p, e in sorted(st["ports"].items()):
            if e["project"] == a.project and e["holder"] == a.holder and bool(e.get("link")) == a.link:
                e["at"] = time.time()
                print(p)
                return 0
        for port in range(a.lo, a.hi + 1):
            if str(port) not in st["ports"] and not listening(port):
                st["ports"][str(port)] = {"project": a.project, "holder": a.holder, "at": time.time(), **({"link": True} if a.link else {})}
                print(port)
                return 0
    print(f"no free port in {a.lo}-{a.hi}", file=sys.stderr)
    return 3


def port_free(a) -> int:
    if a.stop and os.environ.get("DEV_MACHINE_SANDBOX"):  # a private copy of the state: its holders are not checked
        print(f"port {a.port}: --stop is off in the Codex sandbox; stop your own server directly", file=sys.stderr)
        return 4
    with state() as st:
        e = st["ports"].get(str(a.port))
        if e and e["holder"] != a.holder:
            print(f"port {a.port} is held by {e['holder']} ({e['project']})", file=sys.stderr)
            return 4
        if not a.stop:
            st["ports"].pop(str(a.port), None)
            return 0
        if not e and is_up(a.port):  # its server is somebody else's
            print(f"port {a.port} is not held by {a.holder}: nothing stopped", file=sys.stderr)
            return 4
    if (name := shared_listener(a.port)):
        print(f"port {a.port} is served by {name}, which other tasks' containers run on: nothing stopped; use the project's documented stop", file=sys.stderr)
        return 7
    if not stop_port(a.port):
        print(f"port {a.port} still listening after the stop (pid {' '.join(map(str, lsof_pids(a.port) or []))}); entry kept", file=sys.stderr)
        return 7
    with state() as st:
        st["ports"].pop(str(a.port), None)
    return 0


def port_check(a) -> int:
    """Servers still listening on the ports the holder took (a link port, the prototype's server, is left alone)."""
    with state() as st:
        mine = {p: e for p, e in sorted(st["ports"].items()) if e["holder"] == a.holder}
    left = 0
    for p, e in mine.items():
        pids = lsof_pids(int(p))
        if not (listening(int(p)) if pids is None else pids):
            continue
        what = ", ".join(f"pid {x} {cmdline(x)}" for x in pids or [])
        if e.get("link"):
            print(f"port {p}: link server up, kept ({what})")
        else:
            left += 1
            print(f"port {p}: still listening ({what}); stop it: port free {p} --holder {a.holder} --stop")
    if not left:
        print(f"no server of {a.holder} left listening")
    return 7 if left else 0


WANT = "host-slot.want"


def broker_dir():
    """The host broker's reply dir, only in the Codex sandbox; None elsewhere."""
    d = os.environ.get("DEV_MACHINE_BROKER")
    return Path(d) if d and os.environ.get("DEV_MACHINE_SANDBOX") else None


def read_small(path, limit=200, dir_fd=None):
    """At most `limit` bytes of a regular file of this user with one link, never through a symlink; None if
    missing or unusable (a hard link could point anywhere)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), dir_fd=dir_fd)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid():
            return None
        return os.read(fd, limit).decode("utf-8", "replace")
    except OSError:
        return None
    finally:
        os.close(fd)


def token_of(path, dir_fd=None):
    """The token of a want file: 32 hex digits, else None (junk or a planted link counts as no request)."""
    t = (read_small(path, 65, dir_fd) or "").strip()
    return t if re.fullmatch(r"[0-9a-f]{32}", t) else None


def want_token():
    """The sandbox's request for a host slot (created when missing); the caller holds the state lock."""
    path = home() / WANT
    tok = token_of(path)
    if tok:
        return tok
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)                         # junk or a link: replaced, never followed
    tok = secrets.token_hex(16)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(tok + "\n")
    return tok


def drop_want(st, waiter=None):
    """No slot of this sandbox left and no run waiting for one: withdraw the request, so the host frees its slot.
    `waiter`: the pid that stops waiting now."""
    waiting = st.get("waiting", {})
    waiting.pop(str(waiter), None)
    if not waiting:
        st.pop("waiting", None)
    if broker_dir() is not None and not waiting and not any(e.get("sbx") for e in st["heavy"].values()):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(home() / WANT)


def acquire(project, holder, wait_min, pid=None):
    """Take or join the project's heavy slot: (0, None), or (5, why it was not taken). pid None = `heavy lock`.
    In the Codex sandbox with a broker the host decides (its slot counts in the shared state); the private copy
    only tracks this sandbox's own runs."""
    brk = broker_dir()
    limit, max_cpu, max_load = limits() if brk is None else (0, 100.0, None)
    deadline = time.monotonic() + (wait_min * 60 if brk is None else max(wait_min * 60, 5))  # the host polls each second
    poll = float(os.environ.get("DEV_HEAVY_POLL") or (30 if brk is None else 0.5))  # the broker's answer is a file
    told, waiter = None, pid or os.getpid()
    while True:
        # measured outside the state lock: on Linux the first reading takes a second
        cpu = cpu_percent() if brk is None else 0.0
        load = load1() if brk is None and max_load is not None else 0.0
        with state() as st:
            mine = st["heavy"].get(project)
            if brk is not None and mine and not mine.get("sbx"):
                mine = None                        # copied from the host: stale here, the broker decides
            if mine and mine["holder"] == holder:  # its own slot: never waits, not for its own load either
                mine["at"] = time.time()
                if pid is None or "pids" not in mine:  # an entry without runs is a lock (also an older one)
                    mine["lock"] = True
                if pid is not None and pid not in mine.setdefault("pids", []):
                    mine["pids"].append(pid)
                if brk is not None:
                    drop_want(st, waiter)          # joined while it waited: no longer waiting
                return 0, None
            if brk is not None:
                tok = want_token()
                st.setdefault("waiting", {})[str(waiter)] = time.time()
                if mine:
                    why = f"{project} already runs one ({mine['holder']})"
                elif read_small(brk / "granted", 65) == tok + "\n":
                    st["heavy"][project] = ({"holder": holder, "at": time.time(), "lock": True, "sbx": True}
                                           if pid is None else
                                           {"holder": holder, "at": time.time(), "pids": [pid], "sbx": True})
                    drop_want(st, waiter)                  # no longer waiting; its slot keeps the request
                    return 0, None
                else:
                    why = ((read_small(brk / "wait") or "").strip().splitlines() or [""])[0]
                if time.monotonic() >= deadline:
                    drop_want(st, waiter)
            else:
                if mine:
                    why = f"{project} already runs one ({mine['holder']})"
                elif len(st["heavy"]) >= limit:
                    why = f"the machine runs {len(st['heavy'])} of {limit}"
                elif cpu > max_cpu:
                    why = (f"CPU {round(cpu, 1):g}% > {max_cpu:g}% of all cores (about a 1-minute average; DEV_HEAVY_CPU "
                           "or config.json heavy_cpu)")
                elif max_load is not None and load > max_load:
                    why = f"load {load:g} > {max_load:g} (1-minute load average; DEV_HEAVY_LOAD or config.json heavy_load)"
                else:
                    st["heavy"][project] = ({"holder": holder, "at": time.time(), "lock": True} if pid is None
                                            else {"holder": holder, "at": time.time(), "pids": [pid]})
                    return 0, None
        if time.monotonic() >= deadline:
            return 5, (why or "the host's load brake did not answer") + (f", gave up after {wait_min:g} min" if wait_min else "")
        reason = busy(why) or why  # a changing CPU or load value is the same reason
        if reason and reason != told:
            told = reason
            print(f"waiting: {why}", file=sys.stderr, flush=True)
        time.sleep(min(poll, max(0.1 if brk is None else 0.02, deadline - time.monotonic())))


def busy(why) -> str:
    """"cpu" or "load" when `why` is the CPU or load brake, else ''."""
    return "cpu" if why.startswith("CPU ") else "load" if why.startswith("load ") else ""


def heavy_lock(a) -> int:
    rc, why = acquire(a.project, a.holder, a.wait_min)
    if rc:
        print(f"{'machine too busy' if busy(why) else 'heavy limit reached'}: {why}", file=sys.stderr)
    return rc


class Interrupted(Exception):
    pass


def release(project, holder, pid):
    """Drop this run's pid; the slot goes with the last run unless `heavy lock` holds it."""
    with state() as st:
        e = st["heavy"].get(project)
        if not e or e["holder"] != holder or (broker_dir() is not None and not e.get("sbx")):
            drop_want(st, pid)                   # stopped while waiting: its request goes, unless another waits
            return
        e["pids"] = [p for p in e.get("pids", []) if p != pid]
        if not e["pids"] and not e.get("lock"):
            st["heavy"].pop(project, None)
        drop_want(st, pid)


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
        if e and broker_dir() is not None and not e.get("sbx"):
            e = None                             # copied from the host: not the sandbox's to keep
        if e and e["holder"] != a.holder:
            print(f"heavy lock of {a.project} is held by {e['holder']}", file=sys.stderr)
            return 4
        if e and e.get("pids"):  # a `heavy run` of this holder still runs: it frees the slot at its end
            e.pop("lock", None)
        else:
            st["heavy"].pop(a.project, None)
            drop_want(st)
    return 0


def put(path, text):
    """Write a reply file of the broker atomically (its dir is the host's; Codex only reads it)."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".reply-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def heavy_broker(a) -> int:
    """codex-build.sh: while the sandbox's want file holds a token, hold a heavy slot for it in the shared state
    (a run of the broker's own pid, so it goes with the broker; renewed each minute, taken again if lost) and
    answer `granted` with that token, else `wait` with the reason. The want file is Codex's: read in the dir
    opened at the start (a link put there later is never followed), only a plain file of one link, at most
    65 bytes, only a 32-hex token counts. A failing pass withdraws the grant and the broker goes on; a slot it
    may still hold is freed once the request is gone."""
    poll = float(os.environ.get("DEV_BROKER_POLL") or 1)
    renew = float(os.environ.get("DEV_BROKER_RENEW") or 60)
    reply, want = Path(a.reply), Path(a.want)
    try:
        wdir = os.open(want.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as exc:
        print(f"heavy broker: {want.parent}: {exc.strerror or exc}", file=sys.stderr)
        return 2
    stop = []
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda signum, _f: stop.append(signum))
    me = os.getpid()
    # have: the grant is vouched for; held: an entry of this broker may be in the shared state
    have, held, granted, renewed, said, failed = False, False, None, 0.0, None, None

    def parent_alive():
        try:
            os.kill(a.parent, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    def withdraw():
        nonlocal granted
        with contextlib.suppress(FileNotFoundError):
            os.unlink(reply / "granted")
        granted = None

    def still_mine():
        with state() as st:
            e = st["heavy"].get(a.project)
            if e and e["holder"] == a.holder and me in e.get("pids", []):
                e["at"] = time.time()
                return True
        return False

    try:
        while not stop and parent_alive():
            try:
                tok = token_of(want.name, wdir)
                if tok:
                    if have and time.time() - renewed > renew:
                        have = still_mine()
                        renewed = time.time()
                    if not have:
                        withdraw()
                        rc, why = acquire(a.project, a.holder, 0, me)
                        if rc == 0:
                            have, held, renewed = True, True, time.time()
                        elif why != said:
                            put(reply / "wait", why + "\n")
                            said = why
                    if have and granted != tok:
                        put(reply / "granted", tok + "\n")
                        granted = tok
                elif held:
                    withdraw()
                    have = False
                    unlock(a.project, a.holder)
                    held = False
                failed = None
            except (Broken, OSError) as exc:     # e.g. a state file another session broke: no grant meanwhile
                withdraw()
                have = False
                if str(exc) != failed:
                    failed = str(exc)
                    print(f"heavy broker: {exc}", file=sys.stderr, flush=True)
            time.sleep(poll)
    finally:
        withdraw()
        if held:
            with contextlib.suppress(Broken, OSError):
                unlock(a.project, a.holder)
        os.close(wdir)
    return 0


def unlock(project, holder):
    with state() as st:
        e = st["heavy"].get(project)
        if e and e["holder"] == holder:
            st["heavy"].pop(project, None)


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
            print(f"port {p}: {e['project']} {e['holder']} ({int((now - e['at']) / 60)} min){' link' if e.get('link') else ''}")
        for line in _heavy_lines(st, now):
            print(line)
        if not st["ports"] and not st["heavy"]:
            print("nothing held")
    return 0


COMMANDS = "port take, port free, port check, heavy run, heavy lock, heavy unlock, heavy status, status"  # + heavy broker (codex-build.sh)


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
    take.add_argument("--link", action="store_true")
    take.set_defaults(fn=port_take)
    free = port.add_parser("free")
    free.add_argument("port", type=int)
    free.add_argument("--holder", required=True)
    free.add_argument("--stop", action="store_true")
    free.set_defaults(fn=port_free)
    check = port.add_parser("check")
    check.add_argument("--holder", required=True)
    check.set_defaults(fn=port_check)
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
    broker = heavy.add_parser("broker")
    broker.add_argument("project")
    broker.add_argument("--holder", required=True)
    broker.add_argument("--want", required=True)
    broker.add_argument("--reply", required=True)
    broker.add_argument("--parent", type=int, required=True)
    broker.set_defaults(fn=heavy_broker)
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

import errno
import fcntl
import json
import os
import re
import socket
import stat
import subprocess
import sys
import time
from contextlib import ExitStack, suppress
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "machine.py"
_PORT_SLICE_COUNT = 40
_PORT_SLICE_SIZE = 250
_port_slice = None
_port_offset = 0


def m(tmp_path, *args, **env):
    # DEV_CPU and DEV_LOAD fix the measurements: a busy test machine must not decide a test.
    e = {**os.environ, "DEV_MACHINE_HOME": str(tmp_path), "DEV_CPU": "0", "DEV_LOAD": "0", **env}
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=e, timeout=30)


def _claim_port_slice():
    uid = os.getuid()
    lock_dir = Path("/tmp") / f"dev-tests-port-slices-{uid}"
    try:
        lock_dir.mkdir(mode=0o700, exist_ok=True)
    except FileExistsError:
        pass  # lstat below diagnoses an existing non-directory
    directory = os.lstat(lock_dir)
    if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != uid:
        raise RuntimeError(f"Test port slice lock directory {lock_dir} must be a real directory owned by uid {uid}")
    for n in range(_PORT_SLICE_COUNT):
        path = lock_dir / f"{n}.lock"
        try:
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise RuntimeError(f"Test port slice lock {path} is a symlink") from exc
            raise
        try:
            lock = os.fstat(fd)
            if not stat.S_ISREG(lock.st_mode) or lock.st_uid != uid:
                raise RuntimeError(f"Test port slice lock {path} must be a regular file owned by uid {uid}")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            continue
        except BaseException:
            os.close(fd)
            raise
        return 20000 + n * _PORT_SLICE_SIZE, fd
    raise RuntimeError(f"All {_PORT_SLICE_COUNT} test port slices are held by other test processes")


def free_range():
    """Give each parallel test process its own ports because port free --stop acts host-wide.

    Ports 20000-29999 lie below the default ephemeral ranges (macOS 49152+, Linux 32768+),
    so the kernel does not assign them to bind(0). A host configured otherwise breaks this assumption.
    """
    global _port_slice, _port_offset
    if _port_slice is None:
        _port_slice = _claim_port_slice()
    slice_start, _ = _port_slice
    start_count = _PORT_SLICE_SIZE - 50
    for step in range(start_count):
        offset = (_port_offset + step) % start_count
        port = slice_start + offset
        with socket.socket() as s:
            try:
                s.bind(("0.0.0.0", port))
            except OSError:
                continue
        _port_offset = (offset + 51) % start_count
        return port
    raise RuntimeError(f"No bindable start port in test port slice {slice_start}–{slice_start + _PORT_SLICE_SIZE - 1}")


def test_port_take_is_unique_and_stable_per_holder(tmp_path):
    lo = free_range()
    a = m(tmp_path, "port", "take", "p1", "--holder", "a", "--from", str(lo), "--to", str(lo + 50))
    b = m(tmp_path, "port", "take", "p1", "--holder", "b", "--from", str(lo), "--to", str(lo + 50))
    again = m(tmp_path, "port", "take", "p1", "--holder", "a", "--from", str(lo), "--to", str(lo + 50))
    assert a.returncode == b.returncode == 0
    assert a.stdout != b.stdout and again.stdout == a.stdout


def test_port_take_skips_a_listening_port(tmp_path):
    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))
        s.listen()
        busy = s.getsockname()[1]
        r = m(tmp_path, "port", "take", "p", "--holder", "a", "--from", str(busy), "--to", str(busy))
        assert r.returncode == 3


def test_port_free_only_by_holder(tmp_path):
    lo = free_range()
    port = m(tmp_path, "port", "take", "p", "--holder", "a", "--from", str(lo), "--to", str(lo + 5)).stdout.strip()
    assert m(tmp_path, "port", "free", port, "--holder", "b").returncode == 4
    assert m(tmp_path, "port", "free", port, "--holder", "a").returncode == 0
    assert "nothing held" in m(tmp_path, "status").stdout


def test_heavy_one_per_project_two_per_machine(tmp_path):
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a").returncode == 0
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a").returncode == 0  # renew
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "b").returncode == 5
    assert m(tmp_path, "heavy", "lock", "p2", "--holder", "c").returncode == 0
    r = m(tmp_path, "heavy", "lock", "p3", "--holder", "d")
    assert r.returncode == 5 and "runs 2 of 2" in r.stderr
    assert m(tmp_path, "heavy", "unlock", "p1", "--holder", "b").returncode == 4
    assert m(tmp_path, "heavy", "unlock", "p1", "--holder", "a").returncode == 0
    assert m(tmp_path, "heavy", "lock", "p3", "--holder", "d").returncode == 0


def test_heavy_limit_from_env_and_wait(tmp_path):
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_HEAVY_MAX="1").returncode == 0
    t = time.monotonic()
    r = m(tmp_path, "heavy", "lock", "p2", "--holder", "b", "--wait-min", "0.02", DEV_HEAVY_MAX="1")
    assert r.returncode == 5 and time.monotonic() - t >= 1


def test_expired_entries_are_dropped(tmp_path):
    (tmp_path / "state.json").write_text(json.dumps({"heavy": {"p1": {"holder": "old", "at": 0}},
                                                     "ports": {"3000": {"project": "p", "holder": "old", "at": 0}}}))
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "new").returncode == 0
    assert "3000" not in m(tmp_path, "status").stdout


def _listen(family, host):
    s = socket.socket(family)
    s.bind((host, 0))
    s.listen()
    return s


def test_port_take_skips_loopback_listeners(tmp_path):
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            s = _listen(family, host)
        except OSError:
            continue
        with s:
            busy = s.getsockname()[1]
            r = m(tmp_path, "port", "take", "p", "--holder", host, "--from", str(busy), "--to", str(busy))
            assert r.returncode == 3, (host, r.stdout)


def test_corrupt_state_is_an_error_and_kept(tmp_path):
    (tmp_path / "state.json").write_text("{broken")
    r = m(tmp_path, "heavy", "lock", "p", "--holder", "a")
    assert r.returncode == 6 and "state.json" in r.stderr
    assert (tmp_path / "state.json").read_text() == "{broken"


def test_port_take_keep_renews_a_prototype_port_after_expiry(tmp_path):
    # A prototype server outlives the session; after 12 h its entry expires while it still listens.
    # `--keep <port>` takes that port again instead of a new one, unless another holder has it.
    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))
        s.listen()
        port = s.getsockname()[1]
        (tmp_path / "state.json").write_text(json.dumps(
            {"ports": {str(port): {"project": "p", "holder": "proto-7", "at": time.time() - 13 * 3600}}, "heavy": {}}))
        r = m(tmp_path, "port", "take", "p", "--holder", "proto-7", "--keep", str(port))
        assert r.returncode == 0 and r.stdout.strip() == str(port)
        st = json.loads((tmp_path / "state.json").read_text())
        assert st["ports"][str(port)]["holder"] == "proto-7"
        other = m(tmp_path, "port", "take", "p", "--holder", "someone-else", "--keep", str(port))
        assert other.returncode == 4 and "proto-7" in other.stderr


def test_an_unknown_command_names_every_valid_one(tmp_path):
    # Report 06.12.2026: tasks guessed `claim` and `heavy status`.
    for args in (("claim", "p"), ("port", "claim", "p"), ("heavy", "check", "p")):
        r = m(tmp_path, *args)
        assert r.returncode == 2, args
        for cmd in ("port take", "port free", "heavy lock", "heavy unlock", "heavy status", "status"):
            assert cmd in r.stderr, (args, cmd)


def test_heavy_status_shows_the_heavy_locks_only(tmp_path):
    lo = free_range()
    assert m(tmp_path, "port", "take", "p", "--holder", "a", "--from", str(lo), "--to", str(lo + 5)).returncode == 0
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a").returncode == 0
    out = m(tmp_path, "heavy", "status").stdout
    assert "heavy p1: a" in out and "port" not in out


# --- The brake (owner 2026-12-08, shared machine overloaded): heavy local runs wait while the machine is loaded,
# `heavy run` wraps a command so its slot is released at its end, and a crashed holder blocks nobody.

def _dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_heavy_lock_waits_while_the_load_is_high(tmp_path):
    r = m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="31.4", DEV_HEAVY_LOAD="25")
    assert r.returncode == 5 and "load 31.4 > 25" in r.stderr, r.stderr
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="24", DEV_HEAVY_LOAD="25").returncode == 0


def test_heavy_lock_waits_while_the_cpu_is_busy(tmp_path):
    # Owner 2026-12-16: the brake is the CPU use of all cores over a minute, 80 % by default; the load average
    # overstated it (busy cores 38 % on average, a third of the load stops under 60 %).
    r = m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_CPU="85")
    assert r.returncode == 5 and "CPU 85% > 80%" in r.stderr and "too busy" in r.stderr, r.stderr
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_CPU="80").returncode == 0


def test_the_load_average_brakes_only_when_set(tmp_path):
    # Without heavy_load the load average decides nothing; a set one (env or config) still brakes as well.
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="99", DEV_CPU="10").returncode == 0
    (tmp_path / "config.json").write_text(json.dumps({"heavy_load": 25}))
    r = m(tmp_path, "heavy", "lock", "p2", "--holder", "b", DEV_LOAD="30", DEV_CPU="10")
    assert r.returncode == 5 and "load 30 > 25" in r.stderr, r.stderr
    r = m(tmp_path, "heavy", "lock", "p2", "--holder", "b", DEV_LOAD="1", DEV_CPU="90")
    assert r.returncode == 5 and "CPU 90% > 80%" in r.stderr, r.stderr


def test_cpu_limit_from_config_file_env_wins(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"heavy_cpu": 50}))
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_CPU="60").returncode == 5
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_CPU="60", DEV_HEAVY_CPU="70").returncode == 0


def test_invalid_cpu_limit_is_an_error(tmp_path):
    for bad in ("0", "101", "abc"):
        r = m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_HEAVY_CPU=bad)
        assert r.returncode == 6 and "heavy_cpu" in r.stderr, (bad, r.stderr)
    (tmp_path / "config.json").write_text(json.dumps({"heavy_cpu": True}))
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a").returncode == 6


def test_heavy_lock_wait_names_the_cpu_once(tmp_path):
    r = m(tmp_path, "heavy", "lock", "p1", "--holder", "a", "--wait-min", "0.05", DEV_CPU="90", DEV_HEAVY_POLL="1")
    assert r.returncode == 5 and r.stderr.count("waiting: CPU 90% > 80%") == 1, r.stderr


def _module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("machine_cpu", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cpu_measurement_is_a_quick_share_of_all_cores(monkeypatch, tmp_path):
    # The real measurement of this machine (ps on macOS, /proc/stat on Linux): a share, and quick.
    monkeypatch.setenv("DEV_MACHINE_HOME", str(tmp_path))
    monkeypatch.delenv("DEV_CPU", raising=False)
    mod = _module()
    t = time.monotonic()
    pct = mod.cpu_percent()
    assert 0 <= pct <= 100 and time.monotonic() - t < 3, pct


def test_ps_sum_counts_all_cores_and_ignores_the_locale(monkeypatch):
    mod = _module()
    seen = {}

    def fake_run(cmd, **kw):
        seen.update(cmd=cmd, env=kw.get("env"))
        return subprocess.CompletedProcess(cmd, 0, " 150.0\n  50.5\n 0.0\n", "")
    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    assert abs(mod.ps_percent(4) - 50.125) < 1e-9
    assert seen["cmd"][:3] == ["ps", "-A", "-o"] and seen["env"]["LC_ALL"] == "C"   # "1,5" would not parse


def test_proc_stat_compares_with_a_sample_of_about_a_minute_ago(monkeypatch, tmp_path):
    monkeypatch.setenv("DEV_MACHINE_HOME", str(tmp_path))
    mod = _module()
    stat_file = tmp_path / "stat"
    clock = [1000.0]
    monkeypatch.setattr(mod.time, "time", lambda: clock[0])
    slept = []
    monkeypatch.setattr(mod.time, "sleep", lambda s: (slept.append(s), clock.__setitem__(0, clock[0] + s)))

    def counters(busy, idle):  # user nice system idle iowait irq softirq steal
        stat_file.write_text(f"cpu  {busy} 0 0 {idle} 0 0 0 0 0 0\ncpu0 1 2 3 4\n")
    counters(100, 900)            # first call: no sample yet, so it compares one second
    first = mod.proc_stat_percent(str(stat_file), before_second=lambda: counters(150, 950))
    assert slept == [1.0] and abs(first - 50) < 1e-9
    clock[0] += 30
    counters(300, 1000)          # 30 s later: compared with the oldest sample (1001 s)
    assert abs(mod.proc_stat_percent(str(stat_file)) - 75) < 1e-9 and slept == [1.0]
    clock[0] += 40
    counters(400, 1300)          # 70 s after the first: the youngest sample at least a minute old wins
    assert abs(mod.proc_stat_percent(str(stat_file)) - 250 / 600 * 100) < 1e-9


def test_without_a_measurement_the_load_per_core_stands_in(monkeypatch, tmp_path):
    monkeypatch.setenv("DEV_MACHINE_HOME", str(tmp_path))
    monkeypatch.delenv("DEV_CPU", raising=False)
    mod = _module()

    def broken(*_a, **_k):
        raise OSError("no ps")
    monkeypatch.setattr(mod, "ps_percent", broken)
    monkeypatch.setattr(mod, "proc_stat_percent", broken)
    monkeypatch.setattr(mod.os, "getloadavg", lambda: (mod.os.cpu_count() * 0.9, 0, 0))
    assert abs(mod.cpu_percent() - 90) < 1e-6
    monkeypatch.setattr(mod.os, "getloadavg", lambda: (mod.os.cpu_count() * 3.0, 0, 0))
    assert mod.cpu_percent() == 100


def test_limits_from_config_file_env_wins(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"heavy_load": 5, "heavy_max": 1}))
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="6").returncode == 5
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="6", DEV_HEAVY_LOAD="7").returncode == 0
    r = m(tmp_path, "heavy", "lock", "p2", "--holder", "b", DEV_LOAD="1")
    assert r.returncode == 5 and "runs 1 of 1" in r.stderr
    assert m(tmp_path, "heavy", "lock", "p2", "--holder", "b", DEV_LOAD="1", DEV_HEAVY_MAX="2").returncode == 0


def test_broken_config_is_an_error(tmp_path):
    (tmp_path / "config.json").write_text("{broken")
    r = m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="1")
    assert r.returncode == 6 and "config.json" in r.stderr


def test_the_holder_never_locks_itself_out_by_its_own_load(tmp_path):
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="1").returncode == 0
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="99", DEV_CPU="99").returncode == 0  # renew under its own load
    r = m(tmp_path, "heavy", "run", "p1", "--holder", "a", "--", sys.executable, "-c", "pass", DEV_LOAD="99",
          DEV_CPU="99")
    assert r.returncode == 0, r.stderr


def test_heavy_lock_wait_names_the_reason_once_and_gives_up_at_the_limit(tmp_path):
    t = time.monotonic()
    r = m(tmp_path, "heavy", "lock", "p1", "--holder", "a", "--wait-min", "0.05", DEV_LOAD="40", DEV_HEAVY_LOAD="25",
          DEV_HEAVY_POLL="1")
    assert r.returncode == 5 and time.monotonic() - t >= 2
    assert r.stderr.count("waiting: load 40 > 25") == 1, r.stderr
    assert "after 0.05 min" in r.stderr


def test_heavy_run_runs_the_command_and_frees_the_slot(tmp_path):
    marker = tmp_path / "ran"
    code = f"import pathlib,sys; pathlib.Path({str(marker)!r}).write_text('x'); print('out'); sys.exit(3)"
    r = m(tmp_path, "heavy", "run", "p1", "--holder", "a", "--", sys.executable, "-c", code, DEV_LOAD="1")
    assert r.returncode == 3 and marker.exists() and "out" in r.stdout  # the command's exit code, unchanged
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout


def test_heavy_run_does_not_start_while_loaded(tmp_path):
    marker = tmp_path / "ran"
    code = f"import pathlib; pathlib.Path({str(marker)!r}).write_text('x')"
    r = m(tmp_path, "heavy", "run", "p1", "--holder", "a", "--", sys.executable, "-c", code,
          DEV_LOAD="30", DEV_HEAVY_LOAD="25")
    assert r.returncode == 5 and not marker.exists()
    assert "not started" in r.stderr and "load 30 > 25" in r.stderr


def test_heavy_run_waits_for_a_slot_then_starts(tmp_path):
    assert m(tmp_path, "heavy", "lock", "other", "--holder", "x", DEV_LOAD="1").returncode == 0
    e = {**os.environ, "DEV_MACHINE_HOME": str(tmp_path), "DEV_CPU": "0", "DEV_LOAD": "1", "DEV_HEAVY_MAX": "1", "DEV_HEAVY_POLL": "1"}
    p = subprocess.Popen([sys.executable, str(SCRIPT), "heavy", "run", "p1", "--holder", "a", "--wait-min", "1", "--",
                          sys.executable, "-c", "pass"], env=e, stderr=subprocess.PIPE, text=True)
    time.sleep(1.5)
    assert p.poll() is None
    assert m(tmp_path, "heavy", "unlock", "other", "--holder", "x").returncode == 0
    assert p.wait(timeout=20) == 0
    assert "waiting: the machine runs 1 of 1" in p.stderr.read()


def test_heavy_run_without_command_is_a_usage_error(tmp_path):
    assert m(tmp_path, "heavy", "run", "p1", "--holder", "a", DEV_LOAD="1").returncode == 2


def test_heavy_run_missing_command_exits_127_and_frees_the_slot(tmp_path):
    r = m(tmp_path, "heavy", "run", "p1", "--holder", "a", "--", str(tmp_path / "no-such-tool"), DEV_LOAD="1")
    assert r.returncode == 127 and "no-such-tool" in r.stderr
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout


def test_parallel_runs_of_one_holder_share_the_slot(tmp_path):
    # Step D runs suite and build at once: the second joins (also under its own load) and the slot stays
    # until both have ended.
    e = {**os.environ, "DEV_MACHINE_HOME": str(tmp_path), "DEV_CPU": "0", "DEV_LOAD": "1"}
    flag = tmp_path / "go"
    long = subprocess.Popen([sys.executable, str(SCRIPT), "heavy", "run", "p1", "--holder", "a", "--", sys.executable,
                             "-c", f"import os,time\nwhile not os.path.exists({str(flag)!r}): time.sleep(0.1)"], env=e)
    deadline = time.monotonic() + 10
    while "heavy p1" not in m(tmp_path, "heavy", "status").stdout and time.monotonic() < deadline:
        time.sleep(0.1)
    assert m(tmp_path, "heavy", "run", "p1", "--holder", "a", "--", sys.executable, "-c", "pass",
             DEV_LOAD="99", DEV_CPU="99").returncode == 0
    assert "heavy p1: a" in m(tmp_path, "heavy", "status").stdout
    flag.write_text("x")
    assert long.wait(timeout=20) == 0
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout


def test_heavy_run_inside_a_held_lock_keeps_the_lock(tmp_path):
    assert m(tmp_path, "heavy", "lock", "p1", "--holder", "a", DEV_LOAD="1").returncode == 0
    assert m(tmp_path, "heavy", "run", "p1", "--holder", "a", "--", sys.executable, "-c", "pass").returncode == 0
    assert "heavy p1: a" in m(tmp_path, "heavy", "status").stdout


def test_a_crashed_run_frees_its_slot(tmp_path):
    (tmp_path / "state.json").write_text(json.dumps(
        {"heavy": {"p1": {"holder": "gone", "at": time.time(), "pids": [_dead_pid()]}}, "ports": {}}))
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout
    assert m(tmp_path, "heavy", "lock", "p2", "--holder", "b", DEV_LOAD="1", DEV_HEAVY_MAX="1").returncode == 0


def test_a_live_run_outlasts_the_lock_ttl(tmp_path):
    (tmp_path / "state.json").write_text(json.dumps(
        {"heavy": {"p1": {"holder": "long", "at": time.time() - 4 * 3600, "pids": [os.getpid()]}}, "ports": {}}))
    assert "heavy p1: long" in m(tmp_path, "heavy", "status").stdout


def test_heavy_run_frees_its_slot_when_terminated(tmp_path):
    import signal
    e = {**os.environ, "DEV_MACHINE_HOME": str(tmp_path), "DEV_CPU": "0", "DEV_LOAD": "1"}
    p = subprocess.Popen([sys.executable, str(SCRIPT), "heavy", "run", "p1", "--holder", "a", "--", sys.executable,
                          "-c", "import time; time.sleep(30)"], env=e)
    deadline = time.monotonic() + 10
    while "heavy p1" not in m(tmp_path, "heavy", "status").stdout and time.monotonic() < deadline:
        time.sleep(0.1)
    time.sleep(0.3)
    p.send_signal(signal.SIGTERM)
    assert p.wait(timeout=20) == 128 + signal.SIGTERM
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout


def test_heavy_run_is_a_listed_command(tmp_path):
    r = m(tmp_path, "heavy", "check", "p")
    assert "heavy run" in r.stderr


def test_heavy_run_keeps_a_lock_taken_by_an_older_machine_py(tmp_path):
    # Entries written before `heavy run` existed carry neither `lock` nor `pids`: they are locks.
    (tmp_path / "state.json").write_text(json.dumps({"heavy": {"p1": {"holder": "a", "at": time.time()}}, "ports": {}}))
    assert m(tmp_path, "heavy", "run", "p1", "--holder", "a", "--", sys.executable, "-c", "pass").returncode == 0
    assert "heavy p1: a" in m(tmp_path, "heavy", "status").stdout


def test_a_run_entry_expires_after_twelve_hours_even_if_its_pid_lives(tmp_path):
    # a hung command or a reused pid must not hold a slot for ever
    (tmp_path / "state.json").write_text(json.dumps(
        {"heavy": {"p1": {"holder": "long", "at": time.time() - 13 * 3600, "pids": [os.getpid()]}}, "ports": {}}))
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout


def test_a_signal_while_the_command_starts_reaches_the_command(tmp_path, monkeypatch):
    # SIGTERM between fork and Popen's return: the command must get it, not run on without a slot.
    import importlib.util
    import signal
    spec = importlib.util.spec_from_file_location("machine_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("DEV_MACHINE_HOME", str(tmp_path))
    monkeypatch.setenv("DEV_LOAD", "0")
    monkeypatch.setenv("DEV_CPU", "0")

    class Child:
        signals = []

        def poll(self):
            return None if not self.signals else -signal.SIGTERM

        def send_signal(self, sig):
            self.signals.append(sig)

        def wait(self):
            return -signal.SIGTERM if self.signals else 0

    def popen(cmd):
        os.kill(os.getpid(), signal.SIGTERM)  # arrives while Popen still runs
        return Child()

    monkeypatch.setattr(mod.subprocess, "Popen", popen)
    old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    try:
        rc = mod.main(["heavy", "run", "p1", "--holder", "a", "--", "x"])
    finally:
        for s, h in old.items():
            signal.signal(s, h)
        monkeypatch.undo()  # the real Popen again for m()
    assert Child.signals == [signal.SIGTERM] and rc == 128 + signal.SIGTERM
    assert "no heavy run" in m(tmp_path, "heavy", "status").stdout


# --- servers a task started: `port take --link`, `port free --stop`, `port check` -------------------------------

SERVER = """
import os, socket, subprocess, sys, time
stubborn = len(sys.argv) > 3  # a worker that ignores SIGTERM
child = subprocess.Popen(["sh", "-c", "trap '' TERM; sleep 300"] if stubborn else ["sleep", "300"])  # a worker, listening on nothing
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("0.0.0.0", int(sys.argv[1])))
s.listen()
with open(sys.argv[2] + ".tmp", "w") as pidfile:
    pidfile.write(str(child.pid))
os.replace(sys.argv[2] + ".tmp", sys.argv[2])
time.sleep(300)
"""


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:  # a killed child of a dead parent stays a zombie until init reaps it
        return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip() not in ("", "Z")
    except OSError:
        return True


def _real_interpreter():
    """The binary that runs this interpreter. A macOS framework build (Homebrew, python.org) starts from a stub in
    bin/ that re-executes Python.app and drops an argv[0] set by `exec -a`; the binary itself keeps it."""
    with suppress(OSError):
        return os.readlink("/proc/self/exe")  # Linux
    comm = subprocess.run(["ps", "-o", "comm=", "-p", str(os.getpid())], capture_output=True, text=True).stdout.strip()
    return comm if os.path.isabs(comm) and os.access(comm, os.X_OK) else sys.executable


class Server:
    """A server process with a worker child, listening on `port`."""

    def __init__(self, tmp_path, port, *extra, name=None):
        self.port, self.pidfile = port, tmp_path / f"worker-{port}"
        script = tmp_path / f"server-{port}.py"
        script.write_text(SERVER)
        argv = [sys.executable, str(script), str(port), str(self.pidfile), *extra]
        if name:  # the server shows up in `ps` under this name
            argv = ["bash", "-c", 'exec -a "$0" "$@"', name, _real_interpreter(), *argv[1:]]
        self.proc = subprocess.Popen(argv, start_new_session=True)
        try:
            for _ in range(100):
                if self.pidfile.exists():
                    break
                if self.proc.poll() is not None:
                    raise AssertionError(f"Test server exited before listening on port {port}")
                time.sleep(0.1)
            else:
                raise AssertionError(f"Test server did not start listening on port {port}")
            self.worker = int(self.pidfile.read_text())
            if name:
                shown = subprocess.run(["ps", "-o", "command=", "-p", str(self.proc.pid)], capture_output=True,
                                       text=True).stdout.split()
                assert shown and shown[0] == name, f"Test server shows up in ps as {shown[:1]}, not as {name!r}"
        except BaseException:
            try:
                with suppress(ProcessLookupError):
                    os.killpg(self.proc.pid, 9)
                # Preserve the startup failure if the worker PID is unavailable.
                with suppress(OSError, ValueError):
                    os.kill(int(self.pidfile.read_text()), 9)
            finally:
                self.proc.wait()
            raise

    def alive(self):
        return pid_alive(self.proc.pid) and self.proc.poll() is None

    def close(self):
        for pid in (self.proc.pid, self.worker):
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
        self.proc.wait()


def take(tmp_path, holder, lo, *extra):
    r = m(tmp_path, "port", "take", "p", "--holder", holder, "--from", str(lo), "--to", str(lo + 50), *extra)
    assert r.returncode == 0, r.stderr
    return int(r.stdout)


def test_port_free_stop_kills_the_server_and_its_workers(tmp_path):
    lo = free_range()
    port = take(tmp_path, "a", lo)
    srv = Server(tmp_path, port)
    try:
        assert m(tmp_path, "port", "free", str(port), "--holder", "b", "--stop").returncode == 4  # not its port
        assert srv.alive()
        r = m(tmp_path, "port", "free", str(port), "--holder", "a", "--stop")
        assert r.returncode == 0, r.stderr
        assert not srv.alive() and not pid_alive(srv.worker)
        assert "nothing held" in m(tmp_path, "status").stdout
    finally:
        srv.close()


def test_port_free_stop_kills_a_worker_that_ignores_sigterm(tmp_path):
    port = take(tmp_path, "a", free_range())
    srv = Server(tmp_path, port, "stubborn")
    try:
        r = m(tmp_path, "port", "free", str(port), "--holder", "a", "--stop")
        assert r.returncode == 0, r.stderr
        assert not srv.alive() and not pid_alive(srv.worker)
    finally:
        srv.close()


def test_port_free_stop_still_stops_a_link_server_whose_entry_expired(tmp_path):
    port = take(tmp_path, "a", free_range(), "--link")
    srv = Server(tmp_path, port)
    try:
        state = tmp_path / "state.json"
        data = json.loads(state.read_text())
        data["ports"][str(port)]["at"] -= 3 * 24 * 3600  # the owner looks at the prototype days later
        state.write_text(json.dumps(data))
        r = m(tmp_path, "port", "free", str(port), "--holder", "a", "--stop")
        assert r.returncode == 0, r.stderr
        assert not srv.alive()
    finally:
        srv.close()


def test_port_free_stop_leaves_a_container_runtime_alone(tmp_path):
    port = take(tmp_path, "a", free_range())
    srv = Server(tmp_path, port, name="com.docker.backend")  # one listener for every container on the machine
    try:
        r = m(tmp_path, "port", "free", str(port), "--holder", "a", "--stop")
        assert r.returncode == 7 and "docker" in r.stderr
        assert srv.alive()
    finally:
        srv.close()


def test_port_free_stop_leaves_a_port_nobody_took(tmp_path):
    port = free_range()
    srv = Server(tmp_path, port)  # not in the state file: a process of someone else
    try:
        r = m(tmp_path, "port", "free", str(port), "--holder", "a", "--stop")
        assert r.returncode == 4 and "not held" in r.stderr
        assert srv.alive()
    finally:
        srv.close()


def test_port_free_stop_of_a_port_nothing_listens_on_just_frees_it(tmp_path):
    port = take(tmp_path, "a", free_range())
    assert m(tmp_path, "port", "free", str(port), "--holder", "a", "--stop").returncode == 0
    assert "nothing held" in m(tmp_path, "status").stdout


def test_port_check_reports_servers_still_listening_on_the_holders_ports(tmp_path):
    lo = free_range()
    mine, other = take(tmp_path, "a", lo), take(tmp_path, "b", lo)
    ok = m(tmp_path, "port", "check", "--holder", "a")
    assert ok.returncode == 0 and "no server" in ok.stdout
    with ExitStack() as stack:
        s1 = Server(tmp_path, mine)
        stack.callback(s1.close)
        s2 = Server(tmp_path, other)
        stack.callback(s2.close)
        r = m(tmp_path, "port", "check", "--holder", "a")
        assert r.returncode == 7
        lines = [line for line in r.stdout.splitlines() if line.startswith(f"port {mine}:")]
        assert len(lines) == 1
        assert str(s1.proc.pid) in re.findall(r"\bpid (\d+)", lines[0])
        assert f"port {other}:" not in r.stdout  # the other holder's server is none of its business
        assert m(tmp_path, "port", "check", "--holder", "c").returncode == 0
        m(tmp_path, "port", "free", str(mine), "--holder", "a", "--stop")
        assert m(tmp_path, "port", "check", "--holder", "a").returncode == 0


def test_a_link_port_is_the_prototype_server_and_port_check_leaves_it(tmp_path):
    lo = free_range()
    test_port = take(tmp_path, "a", lo)
    link = take(tmp_path, "a", lo, "--link")  # a second port for the same holder
    assert link != test_port
    assert take(tmp_path, "a", lo, "--link") == link and take(tmp_path, "a", lo) == test_port  # both stable
    with ExitStack() as stack:
        s_test = Server(tmp_path, test_port)
        stack.callback(s_test.close)
        s_link = Server(tmp_path, link)
        stack.callback(s_link.close)
        r = m(tmp_path, "port", "check", "--holder", "a")
        assert r.returncode == 7 and f"port {link}: still" not in r.stdout
        assert any(line.startswith(f"port {test_port}:") for line in r.stdout.splitlines())
        m(tmp_path, "port", "free", str(test_port), "--holder", "a", "--stop")
        r = m(tmp_path, "port", "check", "--holder", "a")
        assert r.returncode == 0 and f"port {link}: link" in r.stdout and s_link.alive()
        # `--keep` renews the entry as a link port, also after it expired
        assert m(tmp_path, "port", "take", "p", "--holder", "a", "--keep", str(link)).returncode == 0
        assert m(tmp_path, "port", "check", "--holder", "a").returncode == 0
        # the lead releases it by name
        assert m(tmp_path, "port", "free", str(link), "--holder", "a", "--stop").returncode == 0
        assert not s_link.alive()


def test_port_check_and_stop_are_listed_commands(tmp_path):
    r = m(tmp_path, "nonsense")
    assert r.returncode == 2 and "port check" in r.stderr


def test_planted_symlinks_are_never_followed(tmp_path):
    # Security review: a writer of the state dir must not make machine.py write through a link.
    target = tmp_path / "victim.txt"
    target.write_text("keep\n")
    home = tmp_path / "mh"
    home.mkdir()
    (home / "state.json").symlink_to(target)
    r = m(home, "heavy", "status")
    assert r.returncode == 6 and "unreadable" in r.stderr
    assert target.read_text() == "keep\n"
    (home / "state.json").unlink()
    (home / "state.lock").unlink()
    (home / "state.lock").symlink_to(target)
    r = m(home, "heavy", "status")
    assert r.returncode == 6 and "state.lock" in r.stderr
    assert target.read_text() == "keep\n"
    (home / "state.lock").unlink()
    (home / "state.tmp").symlink_to(target)          # the old fixed temp name: no longer used
    (home / "config.json").symlink_to(tmp_path / "evil.json")
    (tmp_path / "evil.json").write_text('{"heavy_max": 99}')
    r = m(home, "heavy", "lock", "p", "--holder", "a")
    assert r.returncode == 6 and "config.json" in r.stderr
    (home / "config.json").unlink()
    assert m(home, "heavy", "lock", "p", "--holder", "a").returncode == 0
    assert target.read_text() == "keep\n"
    assert not list(home.glob(".state-*.tmp"))


def test_invalid_entries_are_ignored_not_fatal(tmp_path):
    now = time.time()
    (tmp_path / "state.json").write_text(json.dumps({
        "ports": {"5000": "junk", "5001": {"at": "soon"}, "5002": {"project": "p", "holder": "ok", "at": now},
                  "5003": {"holder": "ok", "at": now}},
        "heavy": {"x": 7, "y": {"at": now, "pids": 3}, "z": {"holder": "z", "at": now, "lock": True},
                  "w": {"holder": "w", "at": now, "pids": ["1"]}, "v": {"at": now, "lock": True}}}))
    r = m(tmp_path, "heavy", "status")
    assert r.returncode == 0, r.stderr
    st = json.loads((tmp_path / "state.json").read_text())
    assert list(st["ports"]) == ["5002"] and list(st["heavy"]) == ["z"]


def test_an_endless_at_never_outlives_the_ttl(tmp_path):
    # json.dumps writes Infinity; json.loads reads it back. Such an entry would never expire and had no holder.
    (tmp_path / "state.json").write_text('{"heavy": {"x": {"at": Infinity, "lock": true}, '
                                         '"y": {"holder": "h", "at": 1e300, "lock": true}, '
                                         '"z": {"holder": "h", "at": -Infinity, "lock": true}}}')
    r = m(tmp_path, "heavy", "status")
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / "state.json").read_text())["heavy"] == {}


def test_a_section_that_is_no_object_is_broken_not_wiped(tmp_path):
    for bad in ({"ports": [], "heavy": {}}, {"ports": {}, "heavy": "x"}):
        (tmp_path / "state.json").write_text(json.dumps(bad))
        r = m(tmp_path, "heavy", "status")
        assert r.returncode != 0 and "by hand" in r.stderr
        assert json.loads((tmp_path / "state.json").read_text()) == bad


def test_stop_is_off_in_the_codex_sandbox(tmp_path):
    # Codex gets a private copy of the state, so its holder names prove nothing: --stop never kills there.
    r = m(tmp_path, "port", "free", "5999", "--holder", "a", "--stop", DEV_MACHINE_SANDBOX="1")
    assert r.returncode == 4 and "sandbox" in r.stderr
    assert not (tmp_path / "state.json").exists()


def test_stale_state_temp_files_are_removed_on_the_next_lock(tmp_path):
    # A writer killed between mkstemp and os.replace leaves .state-*.tmp behind: the next locked pass removes
    # those older than 10 min, never another name, a fresh one (a writer may still use it) or a link's target.
    old = time.time() - 11 * 60
    victim = tmp_path / "victim.txt"
    victim.write_text("keep\n")
    home = tmp_path / "mh"
    home.mkdir()
    for name in (".state-old.tmp", ".state-new.tmp", "other.tmp", ".state-old.json"):
        (home / name).write_text("{}")
    (home / ".state-link.tmp").symlink_to(victim)
    (home / ".state-dir.tmp").mkdir()
    for name in (".state-old.tmp", "other.tmp", ".state-old.json", ".state-dir.tmp"):
        os.utime(home / name, (old, old))
    os.utime(home / ".state-link.tmp", (old, old), follow_symlinks=False)
    assert m(home, "status").returncode == 0
    left = sorted(p.name for p in home.iterdir())
    assert ".state-old.tmp" not in left and ".state-link.tmp" not in left
    assert {".state-new.tmp", "other.tmp", ".state-old.json", ".state-dir.tmp"} <= set(left)
    assert victim.read_text() == "keep\n"


def _broker(host, reply, want, parent, holder="codex-build:t", project="repo", **extra):
    e = {**os.environ, "DEV_MACHINE_HOME": str(host), "DEV_CPU": "0", "DEV_LOAD": "0", "DEV_BROKER_POLL": "0.05", **extra}
    return subprocess.Popen([sys.executable, str(SCRIPT), "heavy", "broker", project, "--holder", holder,
                             "--want", str(want), "--reply", str(reply), "--parent", str(parent)],
                            env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def _until(cond, secs=5.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def _host_heavy(host):
    try:
        return json.loads((host / "state.json").read_text()).get("heavy", {})
    except FileNotFoundError:
        return {}


def _waiting(home):
    # state.json is written atomically after the want file is created.
    try:
        return json.loads((home / "state.json").read_text()).get("waiting", {})
    except FileNotFoundError:
        return {}


def _layout(tmp_path):
    host, sbx, reply = tmp_path / "host", tmp_path / "sbx", tmp_path / "reply"
    for d in (host, sbx, reply):
        d.mkdir()
    return host, sbx, reply


def _sandbox(sbx, reply, *args):
    return m(sbx, *args, DEV_MACHINE_SANDBOX="1", DEV_MACHINE_BROKER=str(reply), DEV_HEAVY_POLL="0.05")


def test_a_codex_heavy_run_holds_a_slot_in_the_shared_state_while_it_runs(tmp_path):
    # Codex's heavy runs counted only in its private copy; the host's broker now holds a real slot for them.
    host, sbx, reply = _layout(tmp_path)
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid())
    try:
        probe = ("import json,sys; h=json.load(open(sys.argv[1]))['heavy'];"
                 "sys.exit(0 if h.get('repo',{}).get('holder')=='codex-build:t' else 9)")
        r = _sandbox(sbx, reply, "heavy", "run", "/wt", "--holder", "codex-build", "--wait-min", "0.2", "--",
                     sys.executable, "-c", probe, str(host / "state.json"))
        assert r.returncode == 0, r.stderr
        assert _until(lambda: "repo" not in _host_heavy(host)), _host_heavy(host)
        assert not (sbx / "host-slot.want").exists()
    finally:
        b.terminate()
        b.wait(5)


def test_a_codex_heavy_run_waits_for_heavy_max_across_sessions(tmp_path):
    host, sbx, reply = _layout(tmp_path)
    (host / "config.json").write_text('{"heavy_max": 1}')
    assert m(host, "heavy", "lock", "other", "--holder", "x").returncode == 0
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid())
    try:
        r = _sandbox(sbx, reply, "heavy", "run", "/wt", "--holder", "codex-build", "--wait-min", "0.01", "--",
                     sys.executable, "-c", "pass")
        assert r.returncode == 5 and "runs 1 of 1" in r.stderr, r.stderr
        assert "codex-build" not in json.dumps(_host_heavy(host))
        assert _until(lambda: not (sbx / "host-slot.want").exists())
        assert m(host, "heavy", "unlock", "other", "--holder", "x").returncode == 0
        r = _sandbox(sbx, reply, "heavy", "run", "/wt", "--holder", "codex-build", "--wait-min", "0.2", "--",
                     sys.executable, "-c", "pass")
        assert r.returncode == 0, r.stderr
    finally:
        b.terminate()
        b.wait(5)


def test_the_broker_frees_its_slot_when_its_parent_is_gone_or_it_is_stopped(tmp_path):
    host, sbx, reply = _layout(tmp_path)
    parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    b = _broker(host, reply, sbx / "host-slot.want", parent.pid)
    try:
        assert _sandbox(sbx, reply, "heavy", "lock", "/wt", "--holder", "codex-build", "--wait-min", "0.2").returncode == 0
        assert _until(lambda: "repo" in _host_heavy(host))
        parent.kill()
        parent.wait()
        assert b.wait(5) == 0
        assert "repo" not in _host_heavy(host)
    finally:
        parent.kill()
        b.kill()
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid())
    assert _until(lambda: "repo" in _host_heavy(host))      # the sandbox's lock is still there
    b.terminate()
    assert b.wait(5) == 0 and "repo" not in _host_heavy(host)


def test_the_broker_ignores_a_planted_want_link_or_junk(tmp_path):
    host, sbx, reply = _layout(tmp_path)
    secret = tmp_path / "secret"
    secret.write_text("abcdef0123456789\n")
    (sbx / "host-slot.want").symlink_to(secret)
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid())
    try:
        time.sleep(0.5)
        assert "repo" not in _host_heavy(host)
        (sbx / "host-slot.want").unlink()
        (sbx / "host-slot.want").write_text("not a token; rm -rf /\n" * 100)
        time.sleep(0.5)
        assert "repo" not in _host_heavy(host)
        assert not (reply / "granted").exists()
    finally:
        b.terminate()
        b.wait(5)


def test_port_take_says_so_where_binding_is_not_permitted(tmp_path, monkeypatch, capsys):
    # Probe 10.12.2026 in the real Codex sandbox (network off): bind and loopback connect fail with EPERM, lsof
    # works. Every port looked taken and `port take` said "no free port"; now it names the cause.
    import errno
    import importlib.util
    spec = importlib.util.spec_from_file_location("machine_mod2", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("DEV_MACHINE_HOME", str(tmp_path))

    class Sock:
        def __init__(self, *a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def settimeout(self, t):
            pass

        def connect_ex(self, addr):
            return errno.EPERM

        def bind(self, addr):
            raise PermissionError(errno.EPERM, "Operation not permitted")

        def close(self):
            pass

    monkeypatch.setattr(mod.socket, "socket", Sock)
    rc = mod.main(["port", "take", "p", "--holder", "a", "--from", "3000", "--to", "3001"])
    assert rc == 3
    assert "not permitted here" in capsys.readouterr().err


def test_a_sandbox_run_stopped_while_waiting_withdraws_its_request(tmp_path):
    # Its request stayed when it was stopped before it got a slot: the host kept a slot for a command never run.
    host, sbx, reply = _layout(tmp_path)
    r = subprocess.Popen([sys.executable, str(SCRIPT), "heavy", "run", "/wt", "--holder", "codex-build",
                          "--wait-min", "1", "--", sys.executable, "-c", "pass"],
                         env={**os.environ, "DEV_MACHINE_HOME": str(sbx), "DEV_MACHINE_SANDBOX": "1",
                              "DEV_MACHINE_BROKER": str(reply), "DEV_HEAVY_POLL": "0.05"},
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert _until(lambda: (sbx / "host-slot.want").exists())
        r.terminate()
        assert r.wait(5) != 0
        assert not (sbx / "host-slot.want").exists()
    finally:
        r.kill()


def test_a_copied_host_lock_neither_blocks_nor_admits_a_sandbox_run(tmp_path):
    # The sandbox's state is a copy: a host lock in it is stale. Only the broker decides about host capacity.
    host, sbx, reply = _layout(tmp_path)
    copied = {"ports": {}, "heavy": {"/wt": {"holder": "codex-build", "at": time.time(), "lock": True}}}
    (sbx / "state.json").write_text(json.dumps(copied))
    r = _sandbox(sbx, reply, "heavy", "run", "/wt", "--holder", "codex-build", "--wait-min", "0.01", "--",
                 sys.executable, "-c", "pass")
    assert r.returncode == 5, r.stderr                       # no broker answered: not run
    copied["heavy"]["/wt"]["holder"] = "someone-else"
    (sbx / "state.json").write_text(json.dumps(copied))
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid())
    try:
        r = _sandbox(sbx, reply, "heavy", "run", "/wt", "--holder", "codex-build", "--wait-min", "0.2", "--",
                     sys.executable, "-c", "pass")
        assert r.returncode == 0, r.stderr
    finally:
        b.terminate()
        b.wait(5)


def test_a_stopped_waiter_keeps_the_request_of_another_waiting_one(tmp_path):
    # Stopping one of two waiting runs removed their shared request: a grant for the other one was lost.
    host, sbx, reply = _layout(tmp_path)
    env = {**os.environ, "DEV_MACHINE_HOME": str(sbx), "DEV_MACHINE_SANDBOX": "1", "DEV_MACHINE_BROKER": str(reply),
           "DEV_HEAVY_POLL": "0.05"}
    runs = [subprocess.Popen([sys.executable, str(SCRIPT), "heavy", "run", "/wt", "--holder", "codex-build",
                              "--wait-min", "1", "--", sys.executable, "-c", "pass"],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
    try:
        assert _until(lambda: (sbx / "host-slot.want").exists())
        assert _until(lambda: len(_waiting(sbx)) == 2)
        request = sbx / "host-slot.want"
        token = request.read_text().strip()
        runs[0].terminate()
        assert runs[0].wait(5) != 0
        assert request.read_text().strip() == token          # the other one still asks
        runs[1].terminate()
        assert runs[1].wait(5) != 0
        assert not (sbx / "host-slot.want").exists()         # nobody waits any more
    finally:
        for r in runs:
            r.kill()


def test_the_broker_reads_only_its_own_want_dir_and_file(tmp_path):
    # The sandbox may swap its dir for a link, or hard-link the want file to a file of its choice.
    host, sbx, reply = _layout(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    (other / "host-slot.want").write_text("0123456789abcdef0123456789abcdef\n")
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid())
    try:
        time.sleep(0.3)
        os.link(other / "host-slot.want", sbx / "host-slot.want")
        time.sleep(0.5)
        assert "repo" not in _host_heavy(host)                  # a hard link counts as no request
        (sbx / "host-slot.want").unlink()
        sbx.rename(tmp_path / "sbx-old")
        sbx.symlink_to(other)
        time.sleep(0.5)
        assert "repo" not in _host_heavy(host)                  # the dir it opened at start, not the link
    finally:
        b.terminate()
        b.wait(5)


def test_a_killed_broker_leaves_no_slot_behind(tmp_path):
    host, sbx, reply = _layout(tmp_path)
    (sbx / "host-slot.want").write_text("0123456789abcdef0123456789abcdef\n")
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid())
    assert _until(lambda: "repo" in _host_heavy(host))
    b.kill()
    b.wait(5)
    assert m(host, "heavy", "lock", "repo", "--holder", "next").returncode == 0


def test_the_broker_takes_its_slot_again_when_it_lost_it_and_survives_a_bad_pass(tmp_path):
    host, sbx, reply = _layout(tmp_path)
    tok = "0123456789abcdef0123456789abcdef"
    (sbx / "host-slot.want").write_text(tok + "\n")
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid(), DEV_BROKER_RENEW="0.1")
    try:
        assert _until(lambda: "repo" in _host_heavy(host) and (reply / "granted").exists())
        (host / "state.json").write_text("{broken")             # a pass that fails: the broker goes on
        time.sleep(0.4)
        assert b.poll() is None
        assert not (reply / "granted").exists()                 # no slot it can vouch for
        (host / "state.json").write_text(json.dumps({"ports": {}, "heavy": {}}))
        assert _until(lambda: "repo" in _host_heavy(host) and (reply / "granted").exists())
    finally:
        b.terminate()
        b.wait(5)


def test_a_run_that_joins_its_slot_while_waiting_leaves_no_request_behind(tmp_path):
    # Two runs of one holder waited; the first got the grant, the second joined its slot and kept its waiting
    # entry: when it ended last, the request stayed and the host held a slot for nothing.
    host, sbx, reply = _layout(tmp_path)
    go = tmp_path / "go"
    env = {**os.environ, "DEV_MACHINE_HOME": str(sbx), "DEV_MACHINE_SANDBOX": "1", "DEV_MACHINE_BROKER": str(reply),
           "DEV_HEAVY_POLL": "0.05"}
    hold = f"import os, time\nwhile not os.path.exists({str(go)!r}): time.sleep(0.05)"
    runs = [subprocess.Popen([sys.executable, str(SCRIPT), "heavy", "run", "/wt", "--holder", "codex-build",
                              "--wait-min", "1", "--", sys.executable, "-c", hold],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
    b = None

    def sbx_state():
        try:
            return json.loads((sbx / "state.json").read_text())
        except (FileNotFoundError, ValueError):
            return {}
    try:
        assert _until(lambda: len(sbx_state().get("waiting", {})) == 2)
        b = _broker(host, reply, sbx / "host-slot.want", os.getpid())
        assert _until(lambda: len(sbx_state().get("heavy", {}).get("/wt", {}).get("pids", [])) == 2), sbx_state()
        assert not sbx_state().get("waiting"), sbx_state()     # both run: neither still waits
        go.touch()
        for r in runs:
            assert r.wait(10) == 0, r.stderr.read()
        assert not (sbx / "host-slot.want").exists()
        assert _until(lambda: "repo" not in _host_heavy(host)), _host_heavy(host)
    finally:
        go.touch()
        for r in runs:
            r.kill()
        if b:
            b.terminate()
            b.wait(5)


def test_the_broker_frees_a_slot_it_still_holds_after_a_failed_pass(tmp_path):
    # A failed pass dropped the grant and forgot the slot: once the request was gone and the state repaired,
    # the broker's entry stayed for as long as the broker lived.
    host, sbx, reply = _layout(tmp_path)
    (sbx / "host-slot.want").write_text("0123456789abcdef0123456789abcdef\n")
    b = _broker(host, reply, sbx / "host-slot.want", os.getpid(), DEV_BROKER_RENEW="0.1")
    try:
        assert _until(lambda: "repo" in _host_heavy(host) and (reply / "granted").exists())
        good = (host / "state.json").read_text()
        (host / "state.json").write_text("{broken")
        assert _until(lambda: not (reply / "granted").exists())
        (sbx / "host-slot.want").unlink()                       # the sandbox no longer asks
        time.sleep(0.3)
        (host / "state.json").write_text(good)                  # repaired with the broker's entry in it
        assert _until(lambda: "repo" not in _host_heavy(host)), _host_heavy(host)
        assert b.poll() is None
    finally:
        b.terminate()
        b.wait(5)

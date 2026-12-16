"""long-run.py: a subagent's long command in stretches short enough for its 5-minute prompt cache (v4.84.0)."""
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SCRIPT = SCRIPTS / "long-run.py"
PY = sys.executable


def lr(tmp_path, *args, stretch="1", **env):
    e = {**os.environ, "TMPDIR": str(tmp_path), "DEV_LONG_RUN_STRETCH": stretch, **env}
    return subprocess.run([PY, str(SCRIPT), *args], capture_output=True, text=True, env=e, timeout=60)


def run_id(r):
    m = re.search(r"^still running .*long-run\.py wait (\S+)$", r.stdout, re.M)
    assert m, r.stdout + r.stderr
    return m.group(1)


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def until(cond, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def pid_in(f):
    assert until(lambda: f.exists() and f.read_text().strip())
    return int(f.read_text())


@pytest.mark.parametrize("code", [0, 1, 75])
def test_a_short_command_ends_in_the_first_call_with_its_exit_code(tmp_path, code):
    r = lr(tmp_path, "--", "bash", "-c", f"echo out; echo err >&2; exit {code}", stretch="20")
    assert r.returncode == code, r.stdout + r.stderr
    assert "out\nerr\n" in r.stdout and re.search(rf"^exit {code} after ", r.stdout, re.M)
    assert "still running" not in r.stdout


def test_one_argument_is_a_shell_line_in_the_callers_folder(tmp_path):
    r = lr(tmp_path, "--", f"cd {tmp_path} && pwd -P | tr a-z A-Z && false", stretch="20")
    assert r.returncode == 1 and str(tmp_path.resolve()).upper() in r.stdout


def test_a_long_command_returns_still_running_and_goes_on(tmp_path):
    r = lr(tmp_path, "--", "echo first; sleep 3; echo last; exit 3")
    assert r.returncode == 75 and "last" not in r.stdout.splitlines()  # a line, not a path that contains it
    i, codes = run_id(r), []
    for _ in range(10):
        r = lr(tmp_path, "wait", i)
        codes.append(r.returncode)
        if r.returncode != 75:
            break
    assert codes[-1] == 3 and codes[0] == 75, codes
    assert "first\nlast\n" in r.stdout  # all output, also from before the first stretch
    assert lr(tmp_path, "wait", i).returncode == 3  # asking again gives the same answer


def test_the_run_is_named_before_the_wait(tmp_path):
    # A Bash timeout shorter than the stretch ends this script, not the run: its id must be out by then.
    p = subprocess.Popen([PY, str(SCRIPT), "--", "sleep 3; exit 4"], stdout=subprocess.PIPE, text=True,
                         env={**os.environ, "TMPDIR": str(tmp_path), "DEV_LONG_RUN_STRETCH": "30"})
    i = re.fullmatch(r"run (\S+)\n", p.stdout.readline()).group(1)
    p.kill()
    p.wait()
    assert lr(tmp_path, "wait", i, stretch="20").returncode == 4


def test_long_output_is_cut_to_its_end_and_the_log_is_named(tmp_path):
    r = lr(tmp_path, "--", "seq 1 5000", stretch="20")
    assert r.returncode == 0 and "\n5000\n" in r.stdout and "\n17\n" not in r.stdout
    log = Path(re.search(r"log: (\S+)", r.stdout).group(1))
    assert log.read_text().startswith("1\n2\n")


def test_stop_ends_the_whole_process_group(tmp_path):
    f = tmp_path / "pid"
    i = run_id(lr(tmp_path, "--", f"sleep 300 & echo $! > {f}; wait"))
    pid = pid_in(f)
    r = lr(tmp_path, "stop", i, stretch="20")
    assert r.returncode == 143 and "stopped" in r.stdout, r.stdout + r.stderr
    assert until(lambda: not alive(pid))


def test_a_command_deaf_to_term_is_killed(tmp_path):
    f = tmp_path / "pid"
    i = run_id(lr(tmp_path, "--", f"trap '' TERM; echo $$ > {f}; while :; do sleep 1; done", DEV_LONG_RUN_GRACE="1"))
    r = lr(tmp_path, "stop", i, stretch="20")
    assert r.returncode == 143 and until(lambda: not alive(pid_in(f)))


def test_a_run_nobody_waits_for_is_stopped(tmp_path):
    f = tmp_path / "pid"
    i = run_id(lr(tmp_path, "--", f"echo $$ > {f}; exec sleep 300", DEV_LONG_RUN_LEASE="2"))
    pid = pid_in(f)
    assert until(lambda: not alive(pid))
    r = lr(tmp_path, "wait", i)
    assert r.returncode == 124 and "nobody asked" in r.stdout


def test_waiting_keeps_a_run_alive_past_the_lease(tmp_path):
    r = lr(tmp_path, "--", "sleep 5; exit 6", stretch="8", DEV_LONG_RUN_LEASE="2")
    assert r.returncode == 6, r.stdout


def test_the_time_limit_stops_the_run(tmp_path):
    r = lr(tmp_path, "--max-min", "0.03", "--", "sleep 300", stretch="20")
    assert r.returncode == 124 and "time limit" in r.stdout


def test_what_a_finished_command_leaves_behind_ends_with_it(tmp_path):
    f = tmp_path / "pid"
    r = lr(tmp_path, "--", f"sleep 300 & echo $! > {f}; exit 0", stretch="20")
    assert r.returncode == 0 and until(lambda: not alive(int(f.read_text())))


def test_a_killed_supervisor_is_no_endless_wait(tmp_path):
    f = tmp_path / "pid"
    i = run_id(lr(tmp_path, "--", f"echo $$ $PPID > {f}; exec sleep 300"))
    pid, boss = map(int, f.read_text().split())
    os.kill(boss, signal.SIGKILL)
    try:
        t0 = time.monotonic()
        r = lr(tmp_path, "wait", i, stretch="30")
        assert time.monotonic() - t0 < 15
        assert r.returncode == 70 and "exit 70" in r.stdout and "died" in r.stdout  # `exit` ends the helper's waiting
        assert until(lambda: not alive(pid)), "the command outlives its run"
    finally:
        if alive(pid):
            os.killpg(pid, signal.SIGKILL)


def test_a_dead_runs_number_given_to_another_process_is_left_alone(tmp_path):
    f = tmp_path / "pid"
    i = run_id(lr(tmp_path, "--", f"echo $$ $PPID > {f}; exec sleep 300"))
    pid, boss = map(int, f.read_text().split())
    os.kill(boss, signal.SIGKILL)
    os.killpg(pid, signal.SIGKILL)
    other = subprocess.Popen(["sleep", "300"], start_new_session=True)
    try:
        started = (tmp_path / i / "child").read_text().split(" ", 1)[1]
        (tmp_path / i / "child").write_text(f"{other.pid} {started}x")  # same number, another start
        assert lr(tmp_path, "wait", i).returncode == 70
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()


def test_a_broken_run_folder_ends_the_command(tmp_path):
    # The supervisor fails at its own files: it must not leave the command behind.
    f = tmp_path / "pid"
    i = run_id(lr(tmp_path, "--", f"echo $$ $PPID > {f}; exec sleep 300"))
    pid = int(f.read_text().split()[0])
    (tmp_path / i / "seen").unlink()
    try:
        assert until(lambda: not alive(pid))
    finally:
        if alive(pid):
            os.killpg(pid, signal.SIGKILL)


def test_a_huge_line_does_not_flood_the_answer(tmp_path):
    r = lr(tmp_path, "--", f"{PY} -c \"print('x' * 3_000_000); print('the end')\"; exit 2", stretch="20")
    assert r.returncode == 2 and "the end" in r.stdout and len(r.stdout) < 40_000


def test_the_tail_of_a_log_that_grows_meanwhile_is_bounded(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("long_run", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    log = tmp_path / "log"
    log.write_bytes(b"x" * 100)

    real_open = open

    def grown(path, mode="r"):
        f = real_open(path, mode)
        seek = f.seek

        class F:
            def __enter__(self): return self
            def __exit__(self, *_): f.close()
            def read(self, n=-1): return f.read(n)
            def seek(self, *a):
                at = seek(*a)
                with real_open(log, "ab") as g:
                    g.write(b"y" * 1_000_000)
                return at
        return F()

    monkeypatch.setattr(m, "open", grown, raising=False)
    assert len(m.tail(tmp_path, 100)) < 2 * m.TAIL_BYTES


def test_a_signal_to_the_supervisor_ends_the_command(tmp_path):
    f = tmp_path / "pid"
    i = run_id(lr(tmp_path, "--", f"echo $$ $PPID > {f}; exec sleep 300"))
    pid, boss = map(int, f.read_text().split())
    os.kill(boss, signal.SIGTERM)
    assert until(lambda: not alive(pid))
    assert lr(tmp_path, "wait", i).returncode == 143


def test_an_unknown_run_or_command_is_an_error(tmp_path):
    assert lr(tmp_path, "wait", "nope").returncode == 2
    assert lr(tmp_path, "wait", "../x").returncode == 2
    assert lr(tmp_path).returncode == 2
    assert lr(tmp_path, "--").returncode == 2
    for limit in ("nan", "inf", "0", "-1", "x"):
        assert lr(tmp_path, "--max-min", limit, "--", "true").returncode == 2, limit
    r = lr(tmp_path, "--", "no-such-command-x", "arg", stretch="20")
    assert r.returncode == 127 and "no-such-command-x" in r.stdout


def test_the_heavy_slot_is_held_over_the_stretches_and_freed_at_stop(tmp_path):
    home = tmp_path / "mh"
    home.mkdir()
    (home / "config.json").write_text(json.dumps({"heavy_load": 9999}))
    env = {"DEV_MACHINE_HOME": str(home)}
    heavy = [PY, str(SCRIPTS / "machine.py"), "heavy", "run", "shop", "--holder"]

    def second():
        return subprocess.run([*heavy, "b", "--wait-min", "0", "--", "true"], capture_output=True, text=True,
                              env={**os.environ, **env}, timeout=60).returncode

    f = tmp_path / "pid"
    i = run_id(lr(tmp_path, "--", *heavy, "a", "--", "bash", "-c", f"echo $$ > {f}; exec sleep 300", stretch="3", **env))
    pid = pid_in(f)
    assert second() != 0  # one heavy run per project: the slot is held though the first call returned
    assert lr(tmp_path, "stop", i, stretch="30", **env).returncode == 143
    assert until(lambda: not alive(pid))
    assert until(lambda: second() == 0)

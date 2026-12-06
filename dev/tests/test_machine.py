import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "machine.py"


def m(tmp_path, *args, **env):
    e = {**os.environ, "DEV_MACHINE_HOME": str(tmp_path), **env}
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=e, timeout=30)


def free_range():
    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]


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

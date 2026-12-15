import json
import os
import subprocess
import sys
from pathlib import Path

from pytest_support import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "ci_capacity.py"
CI_CONFIG = {"queueVar": "CI_QUEUE", "runnerPrefix": "pool-runner-", "instancesVar": "CI_POOL_SIZE"}


def run(tmp_path, *, mode="rerun", config=None, target=("--org", "org"), state=None, extra=(), **env_overrides):
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"variable": "8", "busy_seq": [3], **(state or {})}))
    log = tmp_path / "gh.log"
    env = {**os.environ, "HOME": str(tmp_path), "DEV_CI_CONFIG": "",
           "DEV_GH_BIN": str(HERE / "fake_gh.py"), "FAKE_GH_STATE": str(state_file), "FAKE_GH_LOG": str(log),
           **env_overrides}
    cmd = [sys.executable, str(SCRIPT), mode, *target, "--gap", "0", "--poll", "0", *extra]
    if config is not None:
        cfg = tmp_path / "ci.json"
        cfg.write_text(json.dumps(config))
        cmd += ["--ci-config", str(cfg)]
    return subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=10)


def fake_gh(tmp_path, source):
    script = tmp_path / "gh"
    script.write_text(f"#!{sys.executable}\n{source}")
    script.chmod(0o755)
    return str(script)


@pytest.mark.parametrize(("pressure", "busy", "code", "final"), [
    ("0.82", 3, 5, "not free: pressure 0.82 >= 0.5"),
    ("0.31", 3, 0, "free: pressure 0.31 < 0.5, busy 3 of 8"),
    ("0.31", 4, 0, "free: pressure 0.31 < 0.5, busy 4 of 8"),
    ("0.31", 5, 5, "busy 5 of 8"),
    ("0.5", 3, 5, "not free: pressure 0.5 >= 0.5"),
])
def test_rerun_with_pressure(tmp_path, pressure, busy, code, final):
    p = run(tmp_path, config={**CI_CONFIG, "pressureVar": "CI_PRESSURE"},
            state={"pressure_seq": [pressure], "busy_seq": [busy]})
    assert p.returncode == code, p.stdout + p.stderr
    reads = p.stdout.splitlines()
    assert len(reads) == 3
    assert final in reads[-1]


@pytest.mark.parametrize("state", [
    {"pressure_seq": ["0.31"], "pressure_age": 601},
    {},
    {"pressure_seq": ["invalid"]},
    {"pressure_seq": ["nan"]},
    {"pressure_seq": ["1.01"]},
    {"pressure_seq": ["0.31"], "variable": None},
    {"pressure_seq": ["0.31"], "busy_seq": [None]},
    {"pressure_seq": ["0.31"], "busy_seq": [-1]},
], ids=["stale", "missing", "malformed", "nan", "out-of-range", "pool-size", "runner-list", "empty-pool"])
def test_rerun_unreadable(tmp_path, state):
    p = run(tmp_path, config={**CI_CONFIG, "pressureVar": "CI_PRESSURE"}, state=state)
    assert p.returncode == 7, p.stdout + p.stderr
    assert "unreadable" in p.stdout.splitlines()[-1]


def test_rerun_with_only_offline_pool_runners_is_unreadable(tmp_path):
    gh = fake_gh(tmp_path, """\
import json
import sys

if "/actions/runners?" in sys.argv[2]:
    print(json.dumps({"runners": [
        {"name": "pool-runner-1", "status": "offline", "busy": False},
        {"name": "pool-runner-2", "status": "offline", "busy": False},
        {"name": "other-runner", "status": "online", "busy": False},
    ]}))
else:
    print(json.dumps({"value": "8"}))
""")
    p = run(tmp_path, config=CI_CONFIG, DEV_GH_BIN=gh)
    assert p.returncode == 7, p.stdout + p.stderr
    assert p.stdout.splitlines()[-1] == "unreadable: CI_POOL_SIZE or runner list unreadable"


def test_rerun_treats_a_gh_timeout_as_unreadable(tmp_path):
    gh = fake_gh(tmp_path, """\
import json
import sys
import time

if "/actions/runners?" in sys.argv[2]:
    time.sleep(1.5)
    print(json.dumps({"runners": [{"name": "pool-runner-1", "status": "online", "busy": False}]}))
else:
    print(json.dumps({"value": "8"}))
""")
    p = run(tmp_path, config=CI_CONFIG, DEV_GH_BIN=gh, DEV_CI_GH_TIMEOUT="1")
    assert p.returncode == 7, p.stdout + p.stderr
    assert p.stdout.splitlines()[-1] == "unreadable: CI_POOL_SIZE or runner list unreadable"


@pytest.mark.parametrize(("busy", "code"), [(4, 5), (3, 0)])
def test_rerun_without_pressure(tmp_path, busy, code):
    p = run(tmp_path, config=CI_CONFIG, state={"busy_seq": [busy]})
    assert p.returncode == code, p.stdout + p.stderr
    assert f"busy {busy} of 8" in p.stdout.splitlines()[-1]
    assert "CI_PRESSURE" not in (tmp_path / "gh.log").read_text()


@pytest.mark.parametrize(("pressures", "code"), [(["0.31", "0.82"], 5), (["0.82", "0.31"], 5),
                                                (["0.31", None], 7)])
def test_rerun_requires_two_free_reads(tmp_path, pressures, code):
    p = run(tmp_path, config={**CI_CONFIG, "pressureVar": "CI_PRESSURE"},
            state={"pressure_seq": pressures})
    assert p.returncode == code, p.stdout + p.stderr
    assert len(p.stdout.splitlines()) == 3


def test_no_pool(tmp_path):
    p = run(tmp_path)
    assert p.returncode == 0, p.stdout + p.stderr
    assert p.stdout.strip() == "no pool: GitHub-hosted runners"
    assert not (tmp_path / "gh.log").exists()


def test_unusable_config(tmp_path):
    p = run(tmp_path, config={**CI_CONFIG, "pressureVar": ""})
    assert p.returncode == 2, p.stdout + p.stderr
    assert "capacity config" in p.stdout + p.stderr
    assert not (tmp_path / "gh.log").exists()


def test_wait_polls_until_two_free_reads(tmp_path):
    p = run(tmp_path, config={**CI_CONFIG, "pressureVar": "CI_PRESSURE"},
            state={"pressure_seq": ["0.82", "0.82", "0.31"]}, extra=("--wait-min", "1"))
    assert p.returncode == 0, p.stdout + p.stderr
    reads = p.stdout.splitlines()
    assert len(reads) == 5
    assert reads[-1] == "free: pressure 0.31 < 0.5, busy 3 of 8"


@pytest.mark.parametrize(("state", "code"), [
    ({"queue": "0", "variable": None}, 0),
    ({"queue": "3"}, 5),
    ({"queue": "3", "queue_age": 601, "busy_seq": [6]}, 0),
    ({"queue": "0", "queue_age": 601, "busy_seq": [7]}, 5),
], ids=["queue-free", "queue-waiting", "fallback-free", "fallback-busy"])
def test_merge_rule(tmp_path, state, code):
    p = run(tmp_path, mode="merge", config={**CI_CONFIG, "pressureVar": "CI_PRESSURE"}, state=state)
    assert p.returncode == code, p.stdout + p.stderr
    assert "CI_PRESSURE" not in (tmp_path / "gh.log").read_text()


def test_repo_uses_origin_owner(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", "./org/repo.git"], check=True)
    p = run(tmp_path, mode="merge", config=CI_CONFIG, state={"queue": "0"},
            target=("--repo", str(tmp_path)))
    assert p.returncode == 0, p.stdout + p.stderr
    assert (tmp_path / "gh.log").read_text().count("orgs/org/actions/variables/CI_QUEUE") == 2


def run_repo(tmp_path, *, listed=False, mode="merge", state=None):
    owner = "org" if listed else "someone"
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", f"./{owner}/repo.git"], check=True)
    cfg = {**CI_CONFIG, "owners": ["org" if listed else "pool-org"], "pressureVar": "CI_PRESSURE"}
    p = run(tmp_path, mode=mode, config=cfg, target=("--repo", str(tmp_path)), state=state)
    return p, (tmp_path / "gh.log").read_text()


def test_listed_owner_uses_organization_pool(tmp_path):
    p, log = run_repo(tmp_path, listed=True, state={"queue": "0"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert log.count("orgs/org/actions/variables/CI_QUEUE") == 2
    assert "users/" not in log and "repos/" not in log


def test_listed_owner_matches_case_insensitively(tmp_path):
    p = run(tmp_path, mode="merge", config={**CI_CONFIG, "owners": ["ORG"]}, state={"queue": "0"})
    assert p.returncode == 0, p.stdout + p.stderr
    log = (tmp_path / "gh.log").read_text()
    assert log.count("orgs/org/actions/variables/CI_QUEUE") == 2
    assert "users/" not in log


def test_unlisted_user_without_runners_is_hosted(tmp_path):
    p, log = run_repo(tmp_path, state={"owner_type": "User", "repo_busy_seq": [-1], "other": "offline"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert p.stdout.strip() == 'no pool: someone/repo has no self-hosted runners (someone not in "owners")'
    assert log.count("users/someone") == log.count("repos/someone/repo/actions/runners") == 1
    assert "orgs/" not in log and "actions/variables" not in log


@pytest.mark.parametrize(("busy", "code"), [(6, 0), (7, 5)])
def test_unlisted_user_merge_uses_repository_pool(tmp_path, busy, code):
    p, log = run_repo(tmp_path, state={"owner_type": "User", "queue": "0", "queue_age": 601,
                                      "repo_busy_seq": [busy]})
    assert p.returncode == code, p.stdout + p.stderr
    assert f"busy {busy}" in p.stdout
    assert log.count("users/someone") == 1
    assert log.count("repos/someone/repo/actions/runners") == 3
    assert log.count("repos/someone/repo/actions/variables/CI_QUEUE") == 2
    assert log.count("repos/someone/repo/actions/variables/CI_POOL_SIZE") == 2
    assert "orgs/" not in log


def test_unlisted_user_rerun_uses_repository_pressure(tmp_path):
    p, log = run_repo(tmp_path, mode="rerun",
                      state={"owner_type": "User", "repo_busy_seq": [3], "pressure_seq": ["0.31", "0.82"]})
    assert p.returncode == 5, p.stdout + p.stderr
    assert p.stdout.splitlines()[-1] == "not free: pressure 0.82 >= 0.5, busy 3 of 8"
    assert log.count("repos/someone/repo/actions/variables/CI_PRESSURE") == 2
    assert log.count("repos/someone/repo/actions/runners") == 3
    assert "orgs/" not in log


@pytest.mark.parametrize(("mode", "state", "variable"), [
    ("merge", {}, "CI_QUEUE"),
    ("merge", {"queue": "0", "queue_age": 601, "variable": None}, "CI_POOL_SIZE"),
    ("rerun", {}, "CI_PRESSURE"),
])
def test_missing_repository_variable_is_unreadable(tmp_path, mode, state, variable):
    p, _ = run_repo(tmp_path, mode=mode, state={"owner_type": "User", "repo_busy_seq": [3], **state})
    assert p.returncode == 7, p.stdout + p.stderr
    assert "unreadable" in p.stdout and f"repository variable {variable}" in p.stdout


@pytest.mark.parametrize("queue", [False, 0.9, "-1", "1_0"], ids=["boolean", "float", "negative", "underscore"])
def test_invalid_organization_queue_is_unreadable(tmp_path, queue):
    p = run(tmp_path, mode="merge", config=CI_CONFIG, state={"queue": queue})
    assert p.returncode == 7, p.stdout + p.stderr
    assert p.stdout.splitlines()[-1] == "unreadable: CI_QUEUE unreadable"


@pytest.mark.parametrize("queue", [False, 0.9], ids=["boolean", "float"])
def test_non_string_repository_queue_is_unreadable(tmp_path, queue):
    p, _ = run_repo(tmp_path, state={"owner_type": "User", "queue": queue})
    assert p.returncode == 7, p.stdout + p.stderr
    assert p.stdout.splitlines()[-1] == "unreadable: repository variable CI_QUEUE unreadable"


@pytest.mark.parametrize("pressure", [False, 0.25], ids=["boolean", "float"])
def test_non_string_pressure_is_unreadable(tmp_path, pressure):
    p = run(tmp_path, config={**CI_CONFIG, "pressureVar": "CI_PRESSURE"},
            state={"pressure_seq": [pressure]})
    assert p.returncode == 7, p.stdout + p.stderr
    assert "pressure unreadable or stale (CI_PRESSURE)" in p.stdout.splitlines()[-1]


@pytest.mark.parametrize(("state", "endpoint"), [
    ({}, "users/someone"),
    ({"owner_type": "User", "repo_busy_seq": [None]}, "repos/someone/repo/actions/runners"),
    ({"owner_type": "Organization", "busy_seq": [None]}, "orgs/someone/actions/runners"),
])
def test_unreadable_scope_is_unreadable(tmp_path, state, endpoint):
    p, log = run_repo(tmp_path, state=state)
    assert p.returncode == 7, p.stdout + p.stderr
    assert p.stdout.startswith("unreadable:") and endpoint in log
    assert "actions/variables" not in log


@pytest.mark.parametrize("total", [None, 1, False], ids=["missing", "mismatch", "boolean"])
def test_empty_organization_runner_list_requires_zero_count(tmp_path, total):
    p, log = run_repo(tmp_path, state={"owner_type": "Organization", "busy_seq": [-1],
                                      "other": "offline", "runner_total": total})
    assert p.returncode == 7, p.stdout + p.stderr
    assert p.stdout.strip() == "unreadable: organization runner list for someone"
    assert "repos/" not in log


@pytest.mark.parametrize("total", [None, 1, False], ids=["missing", "mismatch", "boolean"])
def test_empty_repository_runner_list_requires_zero_count(tmp_path, total):
    p, _ = run_repo(tmp_path, state={"owner_type": "User", "repo_busy_seq": [-1],
                                    "other": "offline", "runner_total": total})
    assert p.returncode == 7, p.stdout + p.stderr
    assert p.stdout.strip() == "unreadable: repository runner list for someone/repo"


def test_unlisted_organization_with_runners_is_unreadable(tmp_path):
    p, log = run_repo(tmp_path, state={"owner_type": "Organization", "busy_seq": [-1]})
    assert p.returncode == 7, p.stdout + p.stderr
    assert 'someone has organization runners' in p.stdout and 'not in "owners"' in p.stdout
    assert "orgs/someone/actions/runners" in log and "repos/" not in log


def test_unlisted_organization_checks_repository_after_empty_org(tmp_path):
    p, log = run_repo(tmp_path, state={"owner_type": "Organization", "busy_seq": [-1],
                                      "repo_busy_seq": [0], "other": "offline", "queue": "0"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert log.count("orgs/someone/actions/runners") == 1
    assert log.count("repos/someone/repo/actions/variables/CI_QUEUE") == 2


def test_unlisted_org_target_without_runners_is_hosted(tmp_path):
    p = run(tmp_path, config={**CI_CONFIG, "owners": ["pool-org"]},
            state={"owner_type": "Organization", "busy_seq": [-1], "other": "offline"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert p.stdout.strip() == 'no pool: org has no organization runners (org not in "owners")'


def test_unlisted_personal_org_target_requires_repo(tmp_path):
    p = run(tmp_path, config={**CI_CONFIG, "owners": ["pool-org"]}, target=("--org", "someone"),
            state={"owner_type": "User"})
    assert p.returncode == 7, p.stdout + p.stderr
    assert p.stdout.strip() == "unreadable: someone is a personal account; use --repo"
    assert (tmp_path / "gh.log").read_text().splitlines() == ["api users/someone"]


@pytest.mark.parametrize("owners", ["org", [], [""], [1]])
def test_malformed_owners_is_unusable_config(tmp_path, owners):
    p = run(tmp_path, config={**CI_CONFIG, "owners": owners})
    assert p.returncode == 2, p.stdout + p.stderr
    assert "capacity config" in p.stderr
    assert not (tmp_path / "gh.log").exists()


def test_merge_helper_reports_missing_module(tmp_path):
    script = tmp_path / "merge-when-green.py"
    script.write_bytes(SCRIPT.with_name(script.name).read_bytes())
    p = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": ""}, timeout=10)
    assert p.returncode == 2, p.stdout + p.stderr
    assert "ci_capacity.py" in p.stdout + p.stderr

import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "lead-register.py"


def reg(tmp_path, *args, **env):
    e = {k: v for k, v in os.environ.items() if k not in ("DEV_PHASE_MAX", "DEV_PHASE_RESERVE")}
    e.update({"DEV_LEAD_HOME": str(tmp_path), "DEV_MACHINE_HOME": str(tmp_path / "machine-home"), **env})
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=e, timeout=30)


def data(tmp_path, repo="shop"):
    return json.loads((tmp_path / f"{repo}.json").read_text())


def test_set_creates_and_updates_only_given_fields(tmp_path):
    r = reg(tmp_path, "set", "shop", "14", "--title", "phase-14-export", "--task", "t-1", "--branch", "phase-14-export",
            "--worktree", "/w/shop-14", "--status", "running")
    assert r.returncode == 0, r.stderr
    reg(tmp_path, "set", "shop", "14", "--pr", "https://example.test/pr/91", "--status", "done")
    d = data(tmp_path)
    assert d["version"] == 1 and d["repo"] == "shop" and d["updated"]
    (t,) = d["tasks"]
    assert t["phase"] == "14" and t["kind"] == "phase" and t["taskId"] == "t-1" and t["worktree"] == "/w/shop-14"
    assert t["pr"] == "https://example.test/pr/91" and t["status"] == "done" and t["updated"]
    assert t["question"] is None


def test_question_is_kept_until_cleared(tmp_path):
    reg(tmp_path, "set", "shop", "14", "--status", "question", "--question", "14-1: CSV or XLSX?")
    assert data(tmp_path)["tasks"][0]["question"] == "14-1: CSV or XLSX?"
    reg(tmp_path, "set", "shop", "14", "--status", "running", "--no-question")
    assert data(tmp_path)["tasks"][0]["question"] is None


def test_unknown_status_or_kind_is_a_usage_error(tmp_path):
    assert reg(tmp_path, "set", "shop", "14", "--status", "almost").returncode == 2
    assert reg(tmp_path, "set", "shop", "14", "--kind", "chore").returncode == 2
    assert not (tmp_path / "shop.json").exists()


def test_slots_count_only_working_phase_tasks(tmp_path):
    for n, st in (("1", "running"), ("2", "question"), ("3", "done"), ("4", "merging")):
        reg(tmp_path, "set", "shop", n, "--status", st)
    reg(tmp_path, "set", "shop", "milestone-2", "--kind", "milestone-end", "--status", "running")
    r = reg(tmp_path, "slots", "shop")
    assert r.returncode == 0 and "2 of 3" in r.stdout
    reg(tmp_path, "set", "shop", "5", "--status", "wait")
    r = reg(tmp_path, "slots", "shop")
    assert r.returncode == 5 and "3 of 3" in r.stdout
    assert reg(tmp_path, "slots", "other").returncode == 0  # no file yet: all free


def running(tmp_path, repo, n, status="running"):
    for i in range(n):
        reg(tmp_path, "set", repo, str(i + 1), "--status", status)


def age(tmp_path, repo, hours):
    """Make every task of the repo look untouched for that many hours."""
    f = tmp_path / f"{repo}.json"
    d = json.loads(f.read_text())
    old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)).isoformat()
    for t in d["tasks"]:
        t["updated"] = old
    f.write_text(json.dumps(d))


def test_machine_cap_defaults_to_six_across_projects(tmp_path):
    for repo in ("a", "b"):
        running(tmp_path, repo, 2)
    r = reg(tmp_path, "slots", "d")  # 4 of 6 elsewhere, none of its own
    assert r.returncode == 0 and "0 of 3" in r.stdout and "4 of 6" in r.stdout
    running(tmp_path, "e", 2)
    r = reg(tmp_path, "slots", "d")
    assert r.returncode == 5 and "6 of 6" in r.stdout and "machine" in r.stdout


def test_machine_cap_counts_the_own_project_too(tmp_path):
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 1)
    running(tmp_path, "c", 1)
    assert reg(tmp_path, "slots", "c").returncode == 0  # 5 of 6
    reg(tmp_path, "set", "c", "2", "--status", "repair")
    r = reg(tmp_path, "slots", "c")
    assert r.returncode == 5 and "6 of 6" in r.stdout


def test_the_per_project_cap_still_applies_below_the_machine_cap(tmp_path):
    running(tmp_path, "a", 3)
    r = reg(tmp_path, "slots", "a")
    assert r.returncode == 5 and "3 of 3" in r.stdout and "project cap" in r.stdout
    assert reg(tmp_path, "slots", "b").returncode == 0
    assert reg(tmp_path, "slots", "a", "--max", "4").returncode == 0


def test_machine_cap_from_env_config_and_env_wins(tmp_path):
    running(tmp_path, "a", 2)
    running(tmp_path, "b", 1)
    assert reg(tmp_path, "slots", "c", DEV_PHASE_MAX="3").returncode == 5
    (tmp_path / "machine-home").mkdir()
    (tmp_path / "machine-home" / "config.json").write_text(json.dumps({"phase_max": 3, "heavy_max": 1}))
    r = reg(tmp_path, "slots", "c")
    assert r.returncode == 5 and "3 of 3" in r.stdout
    assert reg(tmp_path, "slots", "c", DEV_PHASE_MAX="4").returncode == 0  # the environment wins


def reserve(tmp_path, spec):
    (tmp_path / "machine-home").mkdir(exist_ok=True)
    (tmp_path / "machine-home" / "config.json").write_text(json.dumps({"phase_reserve": spec}))


def test_a_reserved_slot_is_kept_free_for_its_repo(tmp_path):
    reserve(tmp_path, {"vip": 1})
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 2)  # 5 of 6 working, vip has none
    r = reg(tmp_path, "slots", "c")
    assert r.returncode == 5 and "5 of 6" in r.stdout and "machine" in r.stdout and "vip" in r.stdout
    r = reg(tmp_path, "slots", "vip")
    assert r.returncode == 0, r.stdout  # the reserved repo may use it
    running(tmp_path, "vip", 1)
    r = reg(tmp_path, "slots", "c")  # 6 of 6 now: full for everybody
    assert r.returncode == 5 and "6 of 6" in r.stdout
    r = reg(tmp_path, "slots", "vip")
    assert r.returncode == 5 and "6 of 6" in r.stdout


def test_a_used_reserve_is_no_longer_held_back(tmp_path):
    reserve(tmp_path, {"vip": 1})
    running(tmp_path, "vip", 1)
    running(tmp_path, "a", 3)
    r = reg(tmp_path, "slots", "c")  # 4 of 6, the reserve is in use: 2 left for everybody
    assert r.returncode == 0 and "4 of 6" in r.stdout
    running(tmp_path, "b", 1)
    assert reg(tmp_path, "slots", "c").returncode == 0  # 5 of 6
    reg(tmp_path, "set", "b", "2", "--status", "running")
    assert reg(tmp_path, "slots", "c").returncode == 5  # 6 of 6


def test_a_reserve_of_two_and_a_name_in_any_case(tmp_path):
    reserve(tmp_path, {"VIP": 2})
    running(tmp_path, "a", 3)  # 3 of 6, 2 held for vip: 1 left
    assert reg(tmp_path, "slots", "b").returncode == 0
    running(tmp_path, "b", 1)  # 4 of 6
    assert reg(tmp_path, "slots", "c").returncode == 5
    assert reg(tmp_path, "slots", "vip").returncode == 0
    running(tmp_path, "vip", 1)  # 5 of 6, one reserve unused
    assert reg(tmp_path, "slots", "c").returncode == 5
    assert reg(tmp_path, "slots", "vip").returncode == 0


def test_the_reserve_never_lifts_the_per_project_cap(tmp_path):
    reserve(tmp_path, {"vip": 1})
    running(tmp_path, "vip", 3)
    r = reg(tmp_path, "slots", "vip")
    assert r.returncode == 5 and "project" in r.stdout
    assert reg(tmp_path, "slots", "vip", "--max", "4").returncode == 0


def test_the_reserve_from_the_environment_wins_and_a_broken_one_is_an_error(tmp_path):
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 2)
    assert reg(tmp_path, "slots", "c").returncode == 0  # no reserve: 5 of 6
    assert reg(tmp_path, "slots", "c", DEV_PHASE_RESERVE="vip=1").returncode == 5
    assert reg(tmp_path, "slots", "vip", DEV_PHASE_RESERVE="vip=1,other=0").returncode == 0
    reserve(tmp_path, {"vip": 1})
    assert reg(tmp_path, "slots", "c").returncode == 5
    assert reg(tmp_path, "slots", "c", DEV_PHASE_RESERVE="vip=0").returncode == 0
    for bad in ("vip", "vip=many", "vip=-1"):
        r = reg(tmp_path, "slots", "c", DEV_PHASE_RESERVE=bad)
        assert r.returncode == 6 and "phase_reserve" in r.stderr, bad
    for bad in ([1], {"vip": "x"}, {"vip": -1}, {"vip": True}, {"vip": 1.5}):
        reserve(tmp_path, bad)
        r = reg(tmp_path, "slots", "c")
        assert r.returncode == 6 and "phase_reserve" in r.stderr, bad


def test_a_broken_machine_config_or_cap_is_an_error(tmp_path):
    running(tmp_path, "a", 1)
    r = reg(tmp_path, "slots", "a", DEV_PHASE_MAX="many")
    assert r.returncode == 6 and "phase_max" in r.stderr
    (tmp_path / "machine-home").mkdir()
    (tmp_path / "machine-home" / "config.json").write_text("{broken")
    r = reg(tmp_path, "slots", "a")
    assert r.returncode == 6 and "config.json" in r.stderr


def test_a_task_that_died_without_a_report_frees_the_machine_slot(tmp_path):
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 2)
    running(tmp_path, "c", 1)
    assert reg(tmp_path, "slots", "d").returncode == 5
    age(tmp_path, "a", 13)  # untouched for 13 h: expired
    r = reg(tmp_path, "slots", "d")
    assert r.returncode == 0 and "3 of 6" in r.stdout
    age(tmp_path, "b", 11)  # still within 12 h: counts
    assert "3 of 6" in reg(tmp_path, "slots", "d").stdout


def test_an_expired_task_still_counts_for_its_own_project_cap(tmp_path):
    running(tmp_path, "a", 3)
    age(tmp_path, "a", 20)
    assert reg(tmp_path, "slots", "a").returncode == 5  # the per-project cap is the lead's own books
    assert reg(tmp_path, "slots", "b").returncode == 0


def test_a_question_wait_frees_the_machine_slot_not_the_project_slot(tmp_path):
    running(tmp_path, "a", 3, status="question")
    running(tmp_path, "b", 2)
    running(tmp_path, "c", 2)
    r = reg(tmp_path, "slots", "d")
    assert r.returncode == 0 and "4 of 6" in r.stdout  # 3 waiting on the owner do not count
    assert reg(tmp_path, "slots", "a").returncode == 5  # but they keep the project's slots


def test_finished_other_kinds_and_unreadable_files_are_not_counted(tmp_path):
    running(tmp_path, "a", 2, status="merging")
    running(tmp_path, "a2", 2, status="queued")
    reg(tmp_path, "set", "b", "x", "--kind", "debug", "--status", "running")
    (tmp_path / "broken.json").write_text("{nope")
    (tmp_path / "list.json").write_text("[]")
    r = reg(tmp_path, "slots", "c")
    assert r.returncode == 0 and "0 of 6" in r.stdout


def test_a_phase_that_starts_after_a_machine_wide_free_up(tmp_path):
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 3)
    assert reg(tmp_path, "slots", "c").returncode == 5
    reg(tmp_path, "set", "b", "1", "--status", "merged")  # another project's phase is done
    assert reg(tmp_path, "slots", "c").returncode == 0


def test_list_open_hides_finished(tmp_path):
    reg(tmp_path, "set", "shop", "1", "--status", "closed")
    reg(tmp_path, "set", "shop", "2", "--status", "repair", "--pr", "https://example.test/pr/2")
    out = reg(tmp_path, "list", "shop", "--open").stdout
    assert "2" in out and "repair" in out and "closed" not in out
    full = reg(tmp_path, "list", "shop").stdout
    assert "closed" in full


def test_repo_name_must_be_a_plain_name(tmp_path):
    assert reg(tmp_path, "set", "../x", "1", "--status", "running").returncode == 2


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


def repo_with_worktrees(tmp_path):
    origin, main = tmp_path / "origin.git", tmp_path / "shop"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(main)], check=True, capture_output=True)
    for k, v in (("user.name", "t"), ("user.email", "t@example.test"), ("commit.gpgsign", "false")):
        git(main, "config", k, v)
    (main / "a").write_text("a")
    git(main, "add", "a"); git(main, "commit", "-qm", "a"); git(main, "push", "-q", "origin", "HEAD:main")
    for name in ("merged", "dirty", "unpushed", "busy", "gone"):
        git(main, "worktree", "add", "-q", str(tmp_path / f"shop-{name}"), "-b", f"phase-{name}")
    # merged: its commit reached main (fast-forward)
    (tmp_path / "shop-merged" / "m").write_text("m")
    git(tmp_path / "shop-merged", "add", "m"); git(tmp_path / "shop-merged", "commit", "-qm", "m")
    git(tmp_path / "shop-merged", "push", "-q", "origin", "HEAD:main")
    (tmp_path / "shop-dirty" / "d").write_text("d")
    (tmp_path / "shop-unpushed" / "u").write_text("u")
    git(tmp_path / "shop-unpushed", "add", "u"); git(tmp_path / "shop-unpushed", "commit", "-qm", "u")
    git(tmp_path / "shop-busy", "push", "-q", "origin", "HEAD:refs/heads/phase-busy")
    # gone: pushed, then its remote branch deleted without a merge -> not pushed (review 04.12.2026)
    (tmp_path / "shop-gone" / "g").write_text("g")
    git(tmp_path / "shop-gone", "add", "g"); git(tmp_path / "shop-gone", "commit", "-qm", "g")
    git(tmp_path / "shop-gone", "push", "-q", "origin", "HEAD:refs/heads/phase-gone")
    git(main, "push", "-q", "origin", ":refs/heads/phase-gone")
    git(main, "fetch", "-q", "--prune")
    return main


def test_worktrees_names_candidates_and_why_others_stay(tmp_path):
    main = repo_with_worktrees(tmp_path)
    home = tmp_path / "reg"
    home.mkdir()
    reg(home, "set", "shop", "busy", "--worktree", str(tmp_path / "shop-busy"), "--status", "running")
    e = {**os.environ, "DEV_LEAD_HOME": str(home), "PATH": "/usr/bin:/bin"}  # no gh: PR state unknown
    r = subprocess.run([sys.executable, str(SCRIPT), "worktrees", "shop", "--path", str(main), "--main", "main"],
                       capture_output=True, text=True, env=e, timeout=60)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert f"candidate: phase-merged {tmp_path / 'shop-merged'}" in lines
    assert "not removable: phase-dirty (uncommitted)" in lines
    assert "not removable: phase-unpushed (unpushed)" in lines
    assert "not removable: phase-busy (task running)" in lines
    assert "not removable: phase-gone (unpushed)" in lines
    assert not any(str(main) + " " in l or l.endswith(str(main)) for l in lines)  # never the main checkout


def test_a_malformed_task_entry_in_another_register_does_not_hide_the_valid_ones(tmp_path):
    running(tmp_path, "a", 1)
    f = tmp_path / "a.json"
    d = json.loads(f.read_text())
    d["tasks"].insert(0, "x")
    f.write_text(json.dumps(d))
    assert "1 of 6" in reg(tmp_path, "slots", "b").stdout


def test_a_task_without_a_valid_update_time_is_not_counted_on_the_machine(tmp_path):
    running(tmp_path, "a", 2)
    f = tmp_path / "a.json"
    d = json.loads(f.read_text())
    d["tasks"][0]["updated"] = "yesterday"
    d["tasks"][1]["updated"] = "2026-12-09T10:00:00"  # no time zone
    f.write_text(json.dumps(d))
    r = reg(tmp_path, "slots", "b")
    assert r.returncode == 0 and "0 of 6" in r.stdout


def test_the_own_register_is_counted_once(tmp_path):
    running(tmp_path, "Shop.app", 2)
    assert "2 of 6" in reg(tmp_path, "slots", "Shop.app").stdout

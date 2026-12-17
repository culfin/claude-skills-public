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


def test_slots_count_the_tasks_that_work(tmp_path):
    for n, st in (("1", "running"), ("2", "question"), ("3", "done"), ("4", "merging")):
        reg(tmp_path, "set", "shop", n, "--status", st)
    reg(tmp_path, "set", "shop", "milestone-2", "--kind", "milestone-end", "--status", "running")
    r = reg(tmp_path, "slots", "shop")
    assert r.returncode == 0 and "1 of 3" in r.stdout
    reg(tmp_path, "set", "shop", "5", "--status", "wait")
    reg(tmp_path, "set", "shop", "6", "--status", "repair")
    r = reg(tmp_path, "slots", "shop")
    assert r.returncode == 5 and "3 of 3" in r.stdout
    r = reg(tmp_path, "slots", "other")
    assert r.returncode == 0 and "3 of 6" in r.stdout  # no file yet: all free; `wait` counts on the machine too


def test_debug_and_ui_tasks_take_a_slot_like_a_phase(tmp_path):
    # Owner 2026-12-14: 11 tasks ran at once on 2026-12-11 because debug and UI work was not counted.
    reg(tmp_path, "set", "a", "1", "--status", "running")
    reg(tmp_path, "set", "a", "debug-login", "--kind", "debug", "--status", "running")
    r = reg(tmp_path, "set", "a", "ui-nav", "--kind", "ui", "--status", "running")
    assert r.returncode == 0, r.stderr
    r = reg(tmp_path, "slots", "a")
    assert r.returncode == 5 and "3 of 3" in r.stdout
    r = reg(tmp_path, "slots", "b")
    assert r.returncode == 0 and "3 of 6" in r.stdout
    reg(tmp_path, "set", "a", "ui-nav", "--status", "question")
    assert reg(tmp_path, "slots", "a").returncode == 0


def test_kind_of_a_new_branch_entry_comes_from_its_name(tmp_path):
    # Branches are `<kind>-<slug>`; a forgotten --kind must not book a check as a phase.
    for key, kind in (("14", "phase"), ("ui-nav", "ui"), ("debug-login", "debug"), ("check-login", "check"),
                      ("milestone-end-2", "milestone-end"), ("uiux", "phase")):
        reg(tmp_path, "set", "shop", key, "--status", "queued")
        assert data(tmp_path)["tasks"][-1]["kind"] == kind, key
    reg(tmp_path, "set", "shop", "check-2", "--kind", "debug")
    assert data(tmp_path)["tasks"][-1]["kind"] == "debug"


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


def test_a_question_wait_frees_the_machine_slot_and_the_project_slot(tmp_path):
    running(tmp_path, "a", 3, status="question")
    running(tmp_path, "b", 2)
    running(tmp_path, "c", 2)
    r = reg(tmp_path, "slots", "d")
    assert r.returncode == 0 and "4 of 6" in r.stdout  # 3 waiting on the owner do not count
    r = reg(tmp_path, "slots", "a")
    assert r.returncode == 0 and "0 of 3" in r.stdout  # nor in their own project


def test_finished_other_kinds_and_unreadable_files_are_not_counted(tmp_path):
    running(tmp_path, "a", 2, status="merging")
    running(tmp_path, "a2", 2, status="queued")
    for kind in ("roadmap", "milestone-end", "check", "other"):
        reg(tmp_path, "set", "b", kind, "--kind", kind, "--status", "running")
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


GOOD = ("QUESTION q22-1: Termine — Absagefrist: Kunden sollen online absagen. Nichts legt fest, bis wann. Wie soll es sein?; "
        "options bis 24 Stunden (recommended): schützt vor Leerlauf | jederzeit: bequem, Lücken bleiben leer; "
        "owner: product, Kunden merken die Frist")


def report(tmp_path, text, phase="22", repo="shop"):
    e = {**os.environ, "DEV_LEAD_HOME": str(tmp_path), "DEV_MACHINE_HOME": str(tmp_path / "machine-home")}
    return subprocess.run([sys.executable, str(SCRIPT), "report", repo, phase], input=text, capture_output=True,
                          text=True, env=e, timeout=30)


def started(tmp_path, phase="22"):
    reg(tmp_path, "set", "shop", phase, "--task", "t-9", "--branch", f"phase-{phase}-x", "--worktree", "/w/x",
        "--status", "running")


def test_report_complete_question_goes_to_the_owner(tmp_path):
    started(tmp_path)
    r = report(tmp_path, GOOD + "\n")
    assert r.returncode == 0, r.stderr
    assert "ask the owner: q22-1" in r.stdout and "send back" not in r.stdout
    t = data(tmp_path)["tasks"][0]
    assert t["status"] == "question" and t["question"] == GOOD


def test_report_question_without_owner_reason_is_sent_back_not_asked(tmp_path):
    started(tmp_path)
    r = report(tmp_path, GOOD.split("; owner:")[0])
    assert "ask the owner" not in r.stdout
    assert 'openbot.message_task' in r.stdout and "t-9" in r.stdout
    assert "take your recommended option" in r.stdout and "own call" in r.stdout
    t = data(tmp_path)["tasks"][0]
    assert t["status"] == "running" and t["question"] is None


def test_report_unknown_owner_reason_is_no_reason(tmp_path):
    started(tmp_path)
    r = report(tmp_path, GOOD.replace("owner: product,", "owner: technical,"))
    assert "send back" in r.stdout and "product | rule | beyond dev | access" in r.stdout


def test_report_names_every_missing_part(tmp_path):
    started(tmp_path)
    for text, part in (
            (GOOD.replace("Termine — Absagefrist: ", ""), "phase name — area"),
            (GOOD.replace("Kunden sollen online absagen. Nichts legt fest, bis wann. ", ""), "background"),
            (GOOD.replace("jederzeit: bequem, Lücken bleiben leer", "jederzeit"), "effect"),
            (GOOD.replace(" | jederzeit: bequem, Lücken bleiben leer", ""), "two options"),
            (GOOD.replace(" (recommended)", ""), "recommended")):
        started(tmp_path, "30")
        r = report(tmp_path, text, "30")
        assert "send back" in r.stdout and part in r.stdout, (text, r.stdout)
        reg(tmp_path, "set", "shop", "30", "--status", "running", "--no-question")


def test_report_second_incomplete_question_is_asked_as_it_is(tmp_path):
    started(tmp_path)
    bad = GOOD.replace(" (recommended)", "")
    assert "send back" in report(tmp_path, bad).stdout
    r = report(tmp_path, bad)
    assert "ask the owner" in r.stdout and "incomplete" in r.stdout and "send back" not in r.stdout
    assert data(tmp_path)["tasks"][0]["status"] == "question"
    assert "send back" in report(tmp_path, bad.replace("q22-1", "q22-2")).stdout  # another question: once for itself
    reg(tmp_path, "set", "shop", "22", "--status", "running", "--no-question")  # answered: the count starts again
    assert "send back" in report(tmp_path, bad).stdout


def test_report_several_questions_are_kept_together(tmp_path):
    started(tmp_path)
    two = GOOD + "\n" + GOOD.replace("q22-1", "q22-2")
    r = report(tmp_path, two)
    assert "q22-1" in r.stdout and "q22-2" in r.stdout
    assert data(tmp_path)["tasks"][0]["question"] == two.replace("\n", " || ")


def test_report_markdown_and_hyphen_are_read(tmp_path):
    started(tmp_path)
    assert "ask the owner: q22-1" in report(tmp_path, "`" + GOOD.replace(" — ", " - ") + "`").stdout
    assert "ask the owner: q22-1" in report(tmp_path, "\n**" + GOOD + "**\n").stdout


def test_report_wait(tmp_path):
    started(tmp_path)
    r = report(tmp_path, "WAIT heavy run")
    assert "no message" in r.stdout and data(tmp_path)["tasks"][0]["status"] == "wait"
    assert "set shop 22 --status paused" in r.stdout  # v4.84.0: not for days on a slot


def test_report_done_with_pr_names_the_merge(tmp_path):
    started(tmp_path)
    r = report(tmp_path, "DONE from phase-22: built; PR https://github.com/o/shop/pull/91; CI abc pending; "
                         "live no; rollback none; open none; "
                         "own calls count query: the criterion needs page buttons\nWarning: disk almost full")
    assert "merge-when-green.py" in r.stdout and "--pr 91" in r.stdout and "--follow-deploy" in r.stdout
    assert "Warning: disk almost full" in r.stdout
    assert "own calls: count query: the criterion needs page buttons" in r.stdout
    t = data(tmp_path)["tasks"][0]
    assert t["status"] == "merging" and t["pr"].endswith("/pull/91")
    assert [c["text"] for c in t["ownCalls"]] == ["count query: the criterion needs page buttons"]


def test_report_done_context_full_continues_in_a_new_task(tmp_path):
    started(tmp_path)
    r = report(tmp_path, "DONE from phase-22: context full; PR none; CI none pending; open task 4; own calls none")
    assert "new task" in r.stdout and "/dev next 22 on phase-22-x" in r.stdout and "/w/x" in r.stdout
    assert "merge-when-green" not in r.stdout and "ownCalls" not in data(tmp_path)["tasks"][0]


def test_report_done_without_pr(tmp_path):
    started(tmp_path)
    r = report(tmp_path, "DONE from phase-22: nothing to change; PR none; CI none pending; open none")
    assert "no PR" in r.stdout and data(tmp_path)["tasks"][0]["status"] == "done"


def test_report_anything_else_is_sent_back(tmp_path):
    started(tmp_path)
    r = report(tmp_path, "I am nearly finished with the tests.")
    assert "finish with `DONE` or `QUESTION`" in r.stdout and data(tmp_path)["tasks"][0]["status"] == "running"
    assert report(tmp_path, "  \n").returncode == 2


def test_report_warning_or_link_above_the_result_does_not_hide_it(tmp_path):
    started(tmp_path)
    r = report(tmp_path, "Warning: disk almost full\nURL: http://host:3001/x\n"
                         "DONE from phase-22: built; PR https://github.com/o/shop/pull/91; CI abc pending; "
                         "live no; rollback none; open none; own calls none")
    assert "--pr 91" in r.stdout and "tell the owner, verbatim: Warning: disk almost full" in r.stdout
    assert "link http://host:3001/x: name it at each mention" in r.stdout
    t = data(tmp_path)["tasks"][0]
    assert t["status"] == "merging" and t["note"] == "URL: http://host:3001/x"


def test_report_warning_is_never_lost(tmp_path):
    started(tmp_path)
    done = "DONE from phase-22: ok; PR none; CI none pending; open none; Own calls sqlite: simpler"
    for line in ("**Warning:** disk full", "**Warning**: disk full", "- Warning: disk full", "warning: disk full"):
        assert f"tell the owner, verbatim: {line}" in report(tmp_path, done + "\n" + line).stdout, line
    assert "tell the owner, verbatim: Warning: disk full" in report(tmp_path, done + "; Warning: disk full").stdout
    assert "tell the owner, verbatim: Warning: disk full" in report(tmp_path, GOOD + "; Warning: disk full").stdout
    assert data(tmp_path)["tasks"][0]["question"] == GOOD
    report(tmp_path, done)  # the same report again: its own call counts once, its question is over
    t = data(tmp_path)["tasks"][0]
    assert [c["text"] for c in t["ownCalls"]] == ["sqlite: simpler"] and t["question"] is None
    inside = GOOD.replace("Kunden sollen online absagen.", "Die Seite zeigt Warning: zu spät.")
    assert "verbatim" not in report(tmp_path, inside).stdout and data(tmp_path)["tasks"][0]["question"] == inside


def test_report_complete_questions_in_other_spellings(tmp_path):
    started(tmp_path)
    for q in (GOOD.replace("; owner: product", "; Owner: Product"), GOOD.replace("Termine —", "Phase 4: Termine —"),
              GOOD.replace("?", "")):
        r = report(tmp_path, q)
        assert "send back, the" not in r.stdout and "still incomplete" not in r.stdout, (q, r.stdout)
        assert "set <repo> 22 --status running --no-question" in r.stdout  # the lead's way to judge it away


def test_report_unknown_phase_is_an_error(tmp_path):
    r = report(tmp_path, GOOD, "99")
    assert r.returncode == 2 and "99" in r.stderr


def merged(tmp_path, code, *extra):
    return reg(tmp_path, "merge-end", "shop", "22", "--exit", str(code), *extra)


def test_merge_end_names_the_next_steps_and_sets_the_status(tmp_path):
    started(tmp_path)
    reg(tmp_path, "set", "shop", "22", "--pr", "https://github.com/o/shop/pull/91")
    for code, extra, status, parts in (
            (3, (), "repair", ("openbot.message_task to t-9", "conflict with main", "ci.md, step 1")),
            (4, (), "repair", ("openbot.message_task to t-9", "repair per ci.md")),
            (6, (), "repair", ("openbot.message_task to t-9", "evidence lines verbatim")),
            (8, (), "deploy-red", ("openbot.close_task t-9", "/dev debug <run url>")),
            (9, (), "merging", ("ci-watch.sh", "DEV_CI_BRANCH=main", "as exit 8")),
            (1, (), "merging", ("to the owner",)), (10, (), "merging", ("to the owner",)),
            (143, (), "merging", ("check the PR", "start the same helper again")),
            (0, ("--on-main", "no"), "merging", ("to the owner",)),
            (0, ("--on-main", "yes"), "closed", ("openbot.close_task t-9", "port free <port> --holder phase-22-x --stop",
                                                 "worktrees", "queued", "Milestone End pending"))):
        reg(tmp_path, "set", "shop", "22", "--status", "merging")
        r = merged(tmp_path, code, *extra)
        assert r.returncode == 0, r.stderr
        assert data(tmp_path)["tasks"][0]["status"] == status, code
        for part in parts:
            assert part in r.stdout, (code, part, r.stdout)


def test_merge_end_exit_5_twice_goes_to_the_owner(tmp_path):
    started(tmp_path)
    assert "again" in merged(tmp_path, 5).stdout
    assert "tell the owner what blocks" in merged(tmp_path, 5).stdout
    merged(tmp_path, 4)  # something else in between: the count starts again
    assert "tell the owner" not in merged(tmp_path, 5).stdout


def test_merge_end_without_a_verdict_does_not_close(tmp_path):
    started(tmp_path)
    r = merged(tmp_path, 0)
    assert r.returncode == 2 and "--on-main" in r.stderr and data(tmp_path)["tasks"][0]["status"] == "running"


def test_merge_end_names_another_main_branch(tmp_path):
    started(tmp_path)
    assert "conflict with trunk" in merged(tmp_path, 3, "--main", "trunk").stdout


# v4.84.0: a paused task holds no slot, a silent one is named, and a free slot can be reserved.

def test_a_paused_task_holds_no_slot(tmp_path):
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 3)
    r = reg(tmp_path, "set", "a", "3", "--status", "paused")
    assert r.returncode == 0, r.stderr
    r = reg(tmp_path, "slots", "a")
    assert r.returncode == 0 and "2 of 3" in r.stdout and "5 of 6" in r.stdout
    assert "3 | phase | paused" in reg(tmp_path, "list", "a", "--open").stdout  # still open work


def test_list_and_slots_name_a_task_silent_for_twelve_hours(tmp_path):
    running(tmp_path, "a", 1)
    reg(tmp_path, "set", "a", "2", "--status", "wait")
    reg(tmp_path, "set", "a", "3", "--status", "paused")
    reg(tmp_path, "set", "a", "4", "--status", "question")
    reg(tmp_path, "set", "a", "milestone-1", "--kind", "milestone-end", "--status", "running")
    age(tmp_path, "a", 11)
    assert "silent" not in reg(tmp_path, "slots", "a").stdout + reg(tmp_path, "list", "a").stdout
    age(tmp_path, "a", 30)
    for cmd in (("slots", "a"), ("list", "a", "--open")):
        out = reg(tmp_path, *cmd).stdout
        lines = [ln for ln in out.splitlines() if ln.startswith("silent")]
        assert len(lines) == 2 and lines[0].startswith("silent for 30 h: 1 (running)"), out
        assert lines[1].startswith("silent for 30 h: 2 (wait)") and "--status paused" in lines[1]


def test_a_task_without_an_update_time_is_silent_too(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps({"version": 1, "repo": "a", "updated": None, "tasks": [
        {"phase": "1", "kind": "phase", "status": "running"}]}))
    assert "silent: 1 (running)" in reg(tmp_path, "slots", "a").stdout


def test_worktrees_keep_the_worktree_of_a_paused_task(tmp_path):
    main = repo_with_worktrees(tmp_path)  # merged: without its entry a candidate for removal
    home = tmp_path / "reg"
    reg(home, "set", "shop", "merged", "--worktree", str(tmp_path / "shop-merged"), "--status", "paused")
    r = reg(home, "worktrees", "shop", "--path", str(main), PATH="/usr/bin:/bin")
    assert "not removable: phase-merged (task paused)" in r.stdout, r.stdout + r.stderr


def take(tmp_path, repo, key, *args, **env):
    return reg(tmp_path, "slots", repo, "--take", key, *args, **env)


def test_take_reserves_the_last_slot_for_one_lead(tmp_path):
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 2)
    r = take(tmp_path, "c", "7")
    assert r.returncode == 0 and "reserved" in r.stdout, r.stdout + r.stderr
    (t,) = data(tmp_path, "c")["tasks"]
    assert t["phase"] == "7" and t["status"] == "queued" and t["reserved"]
    r = take(tmp_path, "d", "9")
    assert r.returncode == 5 and "6 of 6" in r.stdout
    assert not (tmp_path / "d.json").exists()  # nothing taken, nothing written
    assert reg(tmp_path, "slots", "b").returncode == 5  # the plain check sees the reservation too


def test_take_at_the_same_time_gives_the_last_slot_once(tmp_path):
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 2)
    e = {**os.environ, "DEV_LEAD_HOME": str(tmp_path), "DEV_MACHINE_HOME": str(tmp_path / "machine-home")}
    for k in ("DEV_PHASE_MAX", "DEV_PHASE_RESERVE"):
        e.pop(k, None)
    ps = [subprocess.Popen([sys.executable, str(SCRIPT), "slots", f"r{i}", "--take", "1"], env=e,
                           stdout=subprocess.DEVNULL) for i in range(8)]
    assert sorted(p.wait(timeout=60) for p in ps) == [0] + [5] * 7


def test_starting_the_task_turns_the_reservation_into_its_slot(tmp_path):
    take(tmp_path, "a", "7")
    reg(tmp_path, "set", "a", "7", "--task", "t-7")  # no status yet: still reserved
    assert "1 of 3" in reg(tmp_path, "slots", "a").stdout
    reg(tmp_path, "set", "a", "7", "--status", "running")
    assert "reserved" not in data(tmp_path, "a")["tasks"][0]
    assert "1 of 3" in reg(tmp_path, "slots", "a").stdout
    reg(tmp_path, "set", "a", "7", "--status", "queued")
    assert "0 of 3" in reg(tmp_path, "slots", "a").stdout


def test_a_reservation_never_used_expires(tmp_path):
    take(tmp_path, "a", "7")
    f = tmp_path / "a.json"
    d = json.loads(f.read_text())
    at = datetime.datetime.now(datetime.timezone.utc)
    for minutes, count in ((14, "1 of 3"), (16, "0 of 3"), (-60, "0 of 3")):  # a time ahead never expires: none
        d["tasks"][0]["reserved"] = (at - datetime.timedelta(minutes=minutes)).isoformat()
        f.write_text(json.dumps(d))
        assert count in reg(tmp_path, "slots", "a").stdout, minutes
    assert data(tmp_path, "a")["tasks"][0]["status"] == "queued"  # back in the queue by itself


def test_take_resumes_a_paused_task_only_with_a_free_slot(tmp_path):
    running(tmp_path, "a", 3)
    reg(tmp_path, "set", "a", "9", "--status", "paused")
    assert take(tmp_path, "a", "9").returncode == 5
    reg(tmp_path, "set", "a", "1", "--status", "done")
    assert take(tmp_path, "a", "9").returncode == 0
    assert data(tmp_path, "a")["tasks"][3]["status"] == "paused"  # until the lead resumes it
    assert take(tmp_path, "a", "10").returncode == 5


def test_take_again_is_the_same_slot(tmp_path):
    running(tmp_path, "a", 2)
    assert take(tmp_path, "a", "7").returncode == 0
    r = take(tmp_path, "a", "7")
    assert r.returncode == 0 and "3 of 3" in r.stdout  # not counted twice, not refused by its own reservation
    assert "already reserved" in r.stdout  # a second start of the same task would show itself here
    assert "start the task, then" not in r.stdout  # never both: start it and start nothing
    r = take(tmp_path, "a", "1")  # works already
    assert r.returncode == 0 and "already" in r.stdout and "reserved" not in data(tmp_path, "a")["tasks"][0]


def test_take_needs_no_slot_for_other_kinds_and_no_finished_entry(tmp_path):
    running(tmp_path, "a", 3)
    r = take(tmp_path, "a", "check-login")
    assert r.returncode == 0 and "no slot needed" in r.stdout
    r = take(tmp_path, "a", "ui-nav")
    assert r.returncode == 5
    reg(tmp_path, "set", "a", "1", "--status", "merged")
    r = take(tmp_path, "a", "1")
    assert r.returncode == 2 and "merged" in r.stderr


def test_take_respects_another_repos_reserve_and_its_own(tmp_path):
    reserve(tmp_path, {"vip": 1})
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 2)
    assert take(tmp_path, "c", "1").returncode == 5
    assert take(tmp_path, "vip", "1").returncode == 0


def test_take_of_a_silent_task_says_so(tmp_path):
    # It holds its slot by its status alone; after 12 h other projects no longer count it.
    running(tmp_path, "a", 1)
    age(tmp_path, "a", 30)
    r = take(tmp_path, "a", "1")
    assert r.returncode == 0 and "silent for 30 h: 1 (running)" in r.stdout


def test_a_late_wait_leaves_a_paused_task_paused(tmp_path):
    started(tmp_path)
    reg(tmp_path, "set", "shop", "22", "--status", "paused")
    r = report(tmp_path, "WAIT the rates of 22 December")
    assert "stays paused" in r.stdout and data(tmp_path)["tasks"][0]["status"] == "paused"


def test_a_late_wait_keeps_the_slot_reserved_for_the_resume(tmp_path):
    started(tmp_path)
    reg(tmp_path, "set", "shop", "22", "--status", "paused")
    assert take(tmp_path, "shop", "22").returncode == 0
    report(tmp_path, "WAIT the rates of 22 December")
    assert data(tmp_path)["tasks"][0].get("reserved") and "1 of 3" in reg(tmp_path, "slots", "shop").stdout


# v4.88.0: the owner's decisions are kept in the register; a question they settle is not asked again, an approval
# covers the work's later commits and fix rounds, and a merged phase goes live through its task without a card.

ROUNDING = ("QUESTION Q1: Rechnungen als PDF — Rundung der Summen: Rechnungen zeigen Netto, Steuer und Brutto. Bei der "
            "Steuer entstehen Bruchteile von Cent. Wie soll gerundet werden?; options a (recommended): kaufmännisch auf "
            "2 Stellen je Betrag: wie bei den Rabatten | b: abrunden: Kunde zahlt nie zu viel; owner: rule, Rundung ist "
            "eine Fachregel")
NEW_SHA = ("QUESTION Q4: Online-Terminbuchung — Freigabe: Nach der Fix-Runde ist der Stand 9f8e7d6 statt a1b2c3d. Die "
           "Freigabe nannte a1b2c3d. Soll ich weitermachen?; options a (recommended): neue Freigabe einholen: dann live "
           "| b: warten: nichts passiert; owner: beyond dev, production deploy of another sha")


def test_decided_is_kept_with_its_entry_and_listed(tmp_path):
    started(tmp_path, "21")
    reg(tmp_path, "set", "shop", "21", "--status", "running", "--no-question",
        "--decided", "Geldbeträge immer kaufmännisch auf zwei Stellen runden, überall (Inhaber, 2026-12-11)")
    reg(tmp_path, "set", "shop", "21", "--status", "merged")
    (t,) = data(tmp_path)["tasks"]
    assert [d["text"] for d in t["decisions"]] == ["Geldbeträge immer kaufmännisch auf zwei Stellen runden, überall "
                                                   "(Inhaber, 2026-12-11)"] and t["decisions"][0]["at"]
    out = reg(tmp_path, "list", "shop", "--open").stdout  # a finished phase's decisions still count
    assert "decided (21): Geldbeträge immer kaufmännisch" in out


def test_report_names_a_decision_that_settles_the_question_before_asking(tmp_path):
    started(tmp_path, "21")
    reg(tmp_path, "set", "shop", "21", "--status", "merged",
        "--decided", "Geldbeträge immer kaufmännisch auf zwei Stellen runden, überall (Inhaber, 2026-12-11)")
    reg(tmp_path, "set", "shop", "25", "--task", "t-25", "--status", "running")
    out = report(tmp_path, ROUNDING, "25").stdout
    assert "decided already" in out and "(21) Geldbeträge immer kaufmännisch" in out
    assert out.index("decided already") < out.index("ask the owner")
    assert "openbot.message_task to t-25" in out and "no card" in out


def test_report_does_not_name_an_unrelated_decision(tmp_path):
    started(tmp_path, "21")
    reg(tmp_path, "set", "shop", "21", "--decided", "Absagen bis 24 Stunden vorher erlaubt (Inhaber, 2026-12-01)")
    reg(tmp_path, "set", "shop", "25", "--task", "t-25", "--status", "running")
    out = report(tmp_path, ROUNDING, "25").stdout
    assert "decided already" not in out and "ask the owner: Q1" in out


MIGRATION = ("QUESTION Q4: Online-Terminbuchung — Freigabe der Migration: Nach der Fix-Runde ist der Stand 9f8e7d6 "
             "statt a1b2c3d. Die Migration der Live-Datenbank ist dieselbe. Soll ich die Migration ausführen?; options a "
             "(recommended): neue Freigabe einholen: dann live | b: warten: nichts passiert; owner: beyond dev, "
             "Migration der Live-Datenbank für einen anderen sha")


def test_report_an_approval_covers_the_later_commits_of_its_work(tmp_path):
    started(tmp_path)
    reg(tmp_path, "set", "shop", "22", "--decided",
        "approved: Migration der Live-Datenbank für Phase 22; scope: Tabelle termine (Inhaber, 2026-12-12)")
    out = report(tmp_path, MIGRATION).stdout
    assert "decided already" in out and "Q4 <- (22) approved: Migration der Live-Datenbank" in out
    assert "later commits and fix rounds" in out and "no card" in out and "other data, target" in out
    assert "a live deploy: all of `ci.md` \"Live deploy\", rollback plan, checks, red → roll back" in out


def test_report_names_candidates_per_question_of_a_mixed_batch(tmp_path):
    started(tmp_path, "21")
    reg(tmp_path, "set", "shop", "21", "--status", "merged",
        "--decided", "Geldbeträge immer kaufmännisch auf zwei Stellen runden, überall (Inhaber, 2026-12-11)")
    reg(tmp_path, "set", "shop", "25", "--task", "t-25", "--status", "running")
    other = MIGRATION.replace("Q4", "Q5")
    out = report(tmp_path, ROUNDING + "\n" + other, "25").stdout
    assert "Q1 <- (21) Geldbeträge" in out and "Q5 <-" not in out
    assert "`--question` with the rest" in out and "ask the owner: Q1, Q5" in out


def test_related_decisions_in_english_and_german(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("lr", SCRIPT)
    lr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lr)
    assert lr.related("VAT totals round half up (owner, 2026-12-10)", "Should we round the VAT to two decimals?")
    assert lr.related("Rechnungsnummern jährlich zurücksetzen (Inhaber, 2026-12-09)",
                      "Soll die Rechnungsnummer jedes Jahr neu beginnen?")
    assert not lr.related("Bitte immer diese Lösung für Kündigungen nutzen (Inhaber, 2026-12-02)",
                          "Sollen wir diese Lösung für den Passwort-Reset nehmen?")
    assert not lr.related("Absagen bis 24 Stunden vorher erlaubt (Inhaber, 2026-12-01)", ROUNDING)


def live_merge(tmp_path, *extra):
    started(tmp_path)
    reg(tmp_path, "set", "shop", "22", "--status", "merging", "--pr", "https://github.com/o/shop/pull/91")
    return merged(tmp_path, 0, "--on-main", "yes", "--live", "yes", "--sha", "c0ffee1", *extra)


def test_merge_end_live_sends_the_task_live_and_does_not_close(tmp_path):
    out = live_merge(tmp_path).stdout
    (t,) = data(tmp_path)["tasks"]
    assert t["status"] == "live" and t["merged"] == "c0ffee1"
    assert "merged as c0ffee1 on main" in out and "ci.md, \"Live deploy\"" in out and "no card" in out
    assert "openbot.close_task" not in out
    assert "0 of 3" in reg(tmp_path, "slots", "shop").stdout


def test_merge_end_without_live_closes_as_before(tmp_path):
    started(tmp_path)
    out = merged(tmp_path, 0, "--on-main", "yes").stdout
    assert data(tmp_path)["tasks"][0]["status"] == "closed" and "openbot.close_task t-9" in out and "Live deploy" not in out


def test_a_live_task_closes_at_its_done_also_after_a_wait_or_question(tmp_path):
    live_merge(tmp_path, "--main", "trunk")
    report(tmp_path, "WAIT live checks, ~10 min")
    assert data(tmp_path)["tasks"][0]["status"] == "wait"
    report(tmp_path, MIGRATION)
    reg(tmp_path, "set", "shop", "22", "--status", "running", "--no-question")
    r = report(tmp_path, "DONE from phase-22: live c0ffee1 checked; PR none; CI none pending; open none; own calls none")
    assert data(tmp_path)["tasks"][0]["status"] == "closed"
    assert "openbot.close_task t-9" in r.stdout and "tell the owner" in r.stdout and "nothing to merge" not in r.stdout
    assert "origin/trunk" in r.stdout
    assert "0 of 3" in reg(tmp_path, "slots", "shop").stdout
    assert reg(tmp_path, "told", "shop", "22").returncode == 0
    again = report(tmp_path, "DONE from phase-22: live c0ffee1 checked; PR none; CI none pending; open none; own calls none")
    assert "closed already" in again.stdout and data(tmp_path)["tasks"][0]["status"] == "closed"


def test_a_red_deploy_of_a_live_merge_goes_to_its_task_for_the_rollback(tmp_path):
    started(tmp_path)
    out = merged(tmp_path, 8, "--live", "yes").stdout
    assert data(tmp_path)["tasks"][0]["status"] == "live" and "roll back" in out and "/dev debug" in out
    assert "openbot.close_task" not in out


def test_set_status_live_marks_the_entry_live(tmp_path):
    started(tmp_path)
    reg(tmp_path, "set", "shop", "22", "--status", "live")
    r = report(tmp_path, "DONE from phase-22: live c0ffee1 checked; PR none; CI none pending; open none; own calls none")
    assert data(tmp_path)["tasks"][0]["status"] == "closed" and "openbot.close_task t-9" in r.stdout


def register_entry(tmp_path, phase="22"):
    return next(t for t in data(tmp_path)["tasks"] if t["phase"] == phase)


STEP = MIGRATION.replace("; owner:", "; step: live-db   migration 0042  ; owner:")
DECISION = "Migration der Live-Datenbank approved (2026-12-12)"


def decide(tmp_path, phase="22", action="live-db", scope="  migration   0042  "):
    return reg(tmp_path, "set", "shop", phase, "--decided", DECISION, "--action", action, "--scope", scope)


def seed_decision(tmp_path, action, scope):
    register = data(tmp_path)
    register["tasks"][0].setdefault("decisions", []).append({
        "at": "2026-12-12T08:00:00Z", "text": DECISION, "action": action, "scope": scope,
    })
    (tmp_path / "shop.json").write_text(json.dumps(register))


def test_set_requires_action_and_scope_together_with_decided(tmp_path):
    for flags in (("--decided", DECISION, "--action", "live-db"), ("--decided", DECISION, "--scope", "x"),
                  ("--action", "live-db", "--scope", "x"),
                  ("--decided", DECISION, "--action", "unknown", "--scope", "x")):
        r = reg(tmp_path, "set", "shop", "22", *flags)
        assert r.returncode == 2 and not (tmp_path / "shop.json").exists(), r.stderr
    r = decide(tmp_path)
    assert r.returncode == 0, r.stderr


def test_report_settles_exact_action_and_normalized_scope(tmp_path):
    started(tmp_path)
    r = decide(tmp_path)
    assert r.returncode == 0, r.stderr
    (decision,) = register_entry(tmp_path)["decisions"]
    date = decision["at"][:10]
    assert decision == {"at": decision["at"], "text": DECISION, "action": "live-db", "scope": "migration 0042"}
    out = report(tmp_path, STEP).stdout
    assert (f'settled Q4 by (22) {DECISION}: openbot.message_task to t-9 '
            f'"Q4: decided {date}: {DECISION}; take it, go on" '
            '(a live deploy: all of `ci.md` "Live deploy", rollback plan, checks, red → roll back)') in out
    assert "ask the owner" not in out
    t = register_entry(tmp_path)
    assert t["status"] == "running" and t["question"] is None


def test_report_preserves_the_case_of_branch_scopes(tmp_path):
    started(tmp_path)
    decide(tmp_path, action="branch-delete", scope="release/Foo")
    question = MIGRATION + "; step: branch-delete release/foo"
    out = report(tmp_path, question).stdout
    assert "ask the owner: Q4" in out and "settled Q4" not in out
    assert register_entry(tmp_path)["question"] == question
    assert register_entry(tmp_path)["decisions"][0]["scope"] == "release/Foo"


def test_report_settles_from_another_entry_of_the_register(tmp_path):
    started(tmp_path)
    reg(tmp_path, "set", "shop", "21", "--status", "closed", "--decided", "Approved", "--action", "live-db",
        "--scope", "migration 0042")
    out = report(tmp_path, MIGRATION + "; step: live-db migration 0042").stdout
    assert "settled Q4 by (21) Approved:" in out and "ask the owner" not in out


def test_report_two_exact_decisions_are_no_unique_match(tmp_path):
    # Only one exact match settles: an approval and a later withdrawal of the same step go to the lead to read.
    started(tmp_path)
    reg(tmp_path, "set", "shop", "21", "--status", "closed", "--decided", "Approved", "--action", "live-db",
        "--scope", "migration 0042")
    reg(tmp_path, "set", "shop", "22", "--status", "closed", "--decided", "Withdrawn: not live", "--action",
        "live-db", "--scope", "migration  0042")
    out = report(tmp_path, MIGRATION + "; step: live-db migration 0042").stdout
    assert "settled Q4" not in out and "ask the owner: Q4" in out
    assert "Q4 <- (21) Approved" in out and "Q4 <- (22) Withdrawn: not live" in out


def test_report_asks_changed_scope_or_action_without_offering_either_as_candidate(tmp_path):
    started(tmp_path)
    seed_decision(tmp_path, "live-db", "migration 0041")
    seed_decision(tmp_path, "rule", "migration 0042")
    out = report(tmp_path, STEP).stdout
    assert "ask the owner: Q4" in out and "send back" not in out
    assert "settled Q4" not in out and "Q4 <-" not in out
    assert register_entry(tmp_path)["question"] == STEP


def test_report_keeps_legacy_decisions_as_candidates_for_a_structured_question(tmp_path):
    started(tmp_path)
    seed_decision(tmp_path, "live-db", "migration 0042")
    reg(tmp_path, "set", "shop", "22", "--decided", "Legacy migration advice")
    out = report(tmp_path, STEP.replace("0042", "0043")).stdout
    assert "Q4 <- (22) Legacy migration advice" in out and "ask the owner: Q4" in out
    assert "settled Q4" not in out and DECISION not in out


def test_report_keeps_a_structured_decision_as_a_candidate_for_a_question_without_step(tmp_path):
    started(tmp_path)
    decide(tmp_path)
    out = report(tmp_path, MIGRATION).stdout
    assert f"Q4 <- (22) {DECISION}" in out and "ask the owner: Q4" in out
    assert "settled Q4" not in out


def test_report_treats_an_unknown_action_as_no_step(tmp_path):
    started(tmp_path)
    decide(tmp_path)
    q = STEP.replace("live-db", "unknown")
    out = report(tmp_path, q).stdout
    assert f"Q4 <- (22) {DECISION}" in out and "ask the owner: Q4" in out
    assert "settled Q4" not in out and "send back" not in out
    assert register_entry(tmp_path)["question"] == q


def test_report_treats_multiple_step_fields_as_no_step(tmp_path):
    started(tmp_path)
    decide(tmp_path)
    question = STEP + "; STEP: live-db migration 0043"
    out = report(tmp_path, question).stdout
    assert f"Q4 <- (22) {DECISION}" in out and "ask the owner: Q4" in out
    assert "settled Q4" not in out and "send back" not in out
    assert register_entry(tmp_path)["question"] == question


def test_report_keeps_and_asks_only_the_unsettled_questions(tmp_path):
    started(tmp_path)
    decide(tmp_path)
    out = report(tmp_path, STEP + "\n" + GOOD).stdout
    assert "settled Q4" in out and "ask the owner: q22-1\n" in out
    assert "Q4 <-" not in out
    t = register_entry(tmp_path)
    assert t["status"] == "question" and t["question"] == GOOD


def answer(tmp_path, text, question_id="Q4"):
    cmd = [sys.executable, str(SCRIPT), "answer", "shop", "22"]
    if question_id is not None:
        cmd += ["--id", question_id]
    return subprocess.run(cmd, input=text, capture_output=True,
                          text=True, env={**os.environ, "DEV_LEAD_HOME": str(tmp_path)}, timeout=30)


def test_answer_stores_a_single_step_and_later_report_settles_it(tmp_path):
    started(tmp_path)
    report(tmp_path, STEP.split("; owner:", 1)[0])  # sent back once for the missing owner
    report(tmp_path, STEP)
    owner = "  Approved (2026-12-12).\nUse the original plan.\n"
    r = answer(tmp_path, owner)
    assert r.returncode == 0, r.stderr
    assert r.stdout == f'relay verbatim: openbot.message_task to t-9 "{owner}"\n'
    t = register_entry(tmp_path)
    (decision,) = t["decisions"]
    assert decision["at"] and decision["text"] == owner
    assert (decision["action"], decision["scope"]) == ("live-db", "migration 0042")
    assert t["status"] == "running" and t["question"] is None and "sentBack" not in t
    out = report(tmp_path, STEP).stdout
    assert "settled Q4" in out and "ask the owner" not in out
    line, next_step = out.splitlines()
    assert next_step.startswith("start next free phases: run `lead-register.py next shop --root ")
    assert r"\nUse the original plan.\n" in line


def test_answer_uses_only_the_selected_open_question(tmp_path):
    started(tmp_path)
    q1 = STEP.replace("Q4:", "Q1:").replace("migration 0042", "scope A")
    q2 = q1.replace("Q1:", "Q2:").replace("scope A", "scope B")
    report(tmp_path, q2 + "\n" + q1)
    owner = "Approved scope A (2026-12-12)"
    r = answer(tmp_path, owner, "Q1")
    assert r.returncode == 0, r.stderr
    t = register_entry(tmp_path)
    (decision,) = t["decisions"]
    assert (decision["text"], decision["action"], decision["scope"]) == (owner, "live-db", "scope A")
    assert t["status"] == "question" and t["question"] == q2
    out = report(tmp_path, q2).stdout
    assert "ask the owner: Q2" in out and "settled Q2" not in out


def test_answer_requires_id(tmp_path):
    started(tmp_path)
    report(tmp_path, STEP)
    path = tmp_path / "shop.json"
    before = path.read_bytes()
    r = answer(tmp_path, "Approved", None)
    assert r.returncode == 2 and "--id" in r.stderr
    assert path.read_bytes() == before


def test_answer_rejects_an_id_that_is_not_open(tmp_path):
    started(tmp_path)
    report(tmp_path, STEP)
    path = tmp_path / "shop.json"
    before = path.read_bytes()
    r = answer(tmp_path, "Approved", "Q1")
    assert r.returncode == 2 and "no open question with id Q1" in r.stderr
    assert path.read_bytes() == before


def test_answer_rejects_empty_or_whitespace_only_input(tmp_path):
    started(tmp_path)
    report(tmp_path, STEP)
    path = tmp_path / "shop.json"
    before = path.read_bytes()
    for owner in ("", " \t\r\n"):
        r = answer(tmp_path, owner)
        assert r.returncode == 2 and path.read_bytes() == before


def test_answer_requires_an_open_question(tmp_path):
    started(tmp_path)
    before = register_entry(tmp_path)
    r = answer(tmp_path, "Approved (2026-12-12)")
    assert r.returncode == 2 and "no open question" in r.stderr
    assert register_entry(tmp_path) == before


def pr_done(*fields, result="built"):
    return "; ".join((f"DONE from phase-22: {result}", "PR https://github.com/o/shop/pull/91", "CI abc pending",
                      *fields, "open none", "own calls none"))


ROLLBACK = "failed health check, restore the previous release, 3 min"


def test_report_pr_without_live_field_sends_back_without_merging(tmp_path):
    started(tmp_path)
    out = report(tmp_path, pr_done(result="live c0ffee1 checked")).stdout
    assert ('send back, no merge yet: openbot.message_task to t-9 "add to DONE: live <no | after merge | by merge>; '
            'rollback <trigger, steps, time to restore | none> (ci.md, "Live deploy")"') in out
    assert "\nmerge:" not in out and register_entry(tmp_path)["status"] == "running"


def test_report_live_pr_without_rollback_sends_back_without_merging(tmp_path):
    started(tmp_path)
    for fields in (("live after merge",), ("live by merge", "rollback none")):
        out = report(tmp_path, pr_done(*fields)).stdout
        assert "send back, no merge yet: openbot.message_task to t-9" in out
        assert "a merge that goes live needs its rollback first:" in out
        assert "\nmerge:" not in out and register_entry(tmp_path)["status"] == "running"


def test_report_live_pr_treats_rollback_placeholders_as_missing(tmp_path):
    started(tmp_path)
    placeholders = ("TBD", "todo", "N/A", "-", "?", "None", "…", "...", "<fill in rollback>")
    for mode in ("after merge", "by merge"):
        expected = report(tmp_path, pr_done(f"live {mode}")).stdout
        assert "a merge that goes live needs its rollback first:" in expected
        for placeholder in placeholders:
            r = report(tmp_path, pr_done(f"live {mode}", f"rollback {placeholder}"))
            assert r.returncode == 0 and r.stdout == expected, placeholder
            assert register_entry(tmp_path)["status"] == "running"


def test_merge_end_derives_live_after_merge_and_relays_rollback(tmp_path):
    started(tmp_path)
    assert "merge:" in report(tmp_path, pr_done("live after merge", f"rollback {ROLLBACK}")).stdout
    t = register_entry(tmp_path)
    assert (t["status"], t["liveDeploy"], t["rollback"]) == ("merging", "after merge", ROLLBACK)
    out = merged(tmp_path, 0, "--on-main", "yes", "--sha", "c0ffee1").stdout
    assert "live deploy of that commit and its checks" in out and ROLLBACK in out
    assert register_entry(tmp_path)["status"] == "live" and "openbot.close_task" not in out


def test_merge_end_window_deploys_one_commit_once(tmp_path):
    # One merge window, two live tasks, one merge commit: the first task deploys it, the second only checks.
    for phase, task in (("22", "t-9"), ("23", "t-10")):
        reg(tmp_path, "set", "shop", phase, "--task", task, "--branch", f"phase-{phase}-x", "--worktree", "/w/x",
            "--status", "running")
        report(tmp_path, pr_done("live after merge", f"rollback {ROLLBACK}").replace("phase-22", f"phase-{phase}"),
               phase=phase)
    first = reg(tmp_path, "merge-end", "shop", "22", "--exit", "0", "--on-main", "yes", "--sha", "c0ffee1").stdout
    assert "live deploy of that commit" in first
    second = reg(tmp_path, "merge-end", "shop", "23", "--exit", "0", "--on-main", "yes", "--sha", "c0ffee1").stdout
    assert "live deploy of that commit" not in second, second
    assert 'phase 22\'s task deploys it: check live (ci.md, "Live deploy" steps 3-4)' in second
    assert register_entry(tmp_path, "23")["status"] == "live"


def test_merge_end_derives_live_by_merge_and_only_requests_checks(tmp_path):
    started(tmp_path)
    assert "merge:" in report(tmp_path, pr_done("live by merge", f"rollback {ROLLBACK}")).stdout
    t = register_entry(tmp_path)
    assert (t["status"], t["liveDeploy"], t["rollback"]) == ("merging", "by merge", ROLLBACK)
    out = merged(tmp_path, 0, "--on-main", "yes").stdout
    assert "the merge already deploys" in out
    assert f'check live (ci.md, "Live deploy" steps 3-4), red → roll back by your rollback: {ROLLBACK}, then DONE' in out
    assert register_entry(tmp_path)["status"] == "live" and "openbot.close_task" not in out


def test_merge_end_explicit_no_overrides_a_stored_live_deploy(tmp_path):
    started(tmp_path)
    report(tmp_path, pr_done("live by merge", f"rollback {ROLLBACK}"))
    assert register_entry(tmp_path)["liveDeploy"] == "by merge"
    out = merged(tmp_path, 0, "--on-main", "yes", "--live", "no").stdout
    assert "openbot.close_task t-9" in out and register_entry(tmp_path)["status"] == "closed"


def test_report_live_no_clears_the_previous_live_deploy_and_merge_end_closes(tmp_path):
    started(tmp_path)
    report(tmp_path, pr_done("live after merge", f"rollback {ROLLBACK}"))
    assert register_entry(tmp_path)["liveDeploy"] == "after merge"
    assert "merge:" in report(tmp_path, pr_done("live no", "rollback none")).stdout
    t = register_entry(tmp_path)
    assert t["status"] == "merging" and "liveDeploy" not in t and t["rollback"] == "none"
    out = merged(tmp_path, 0, "--on-main", "yes").stdout
    assert "openbot.close_task t-9" in out and register_entry(tmp_path)["status"] == "closed"


def test_merge_end_exit_8_derives_live_and_leaves_the_task_open(tmp_path):
    started(tmp_path)
    report(tmp_path, pr_done("live by merge", f"rollback {ROLLBACK}"))
    out = merged(tmp_path, 8).stdout
    assert register_entry(tmp_path)["status"] == "live" and "roll back" in out and "/dev debug" in out
    assert "openbot.close_task" not in out


def test_slots_excludes_live_tasks_from_project_and_machine_counts(tmp_path):
    running(tmp_path, "a", 3)
    running(tmp_path, "b", 3)
    reg(tmp_path, "set", "a", "3", "--status", "live")
    r = reg(tmp_path, "slots", "a")
    assert r.returncode == 0 and "2 of 3 in a, 5 of 6 on the machine" in r.stdout
    r = reg(tmp_path, "slots", "b")
    assert r.returncode == 5 and "3 of 3 in b, 5 of 6 on the machine" in r.stdout
    assert "no free slot: project cap reached" in r.stdout


def test_slots_take_skips_live_and_question_tasks(tmp_path):
    running(tmp_path, "shop", 1)
    for phase, status in (("2", "live"), ("3", "question")):
        reg(tmp_path, "set", "shop", phase, "--status", status)
        path = tmp_path / "shop.json"
        before = path.read_bytes()
        for cap in ("1", "3"):
            r = take(tmp_path, "shop", phase, "--max", cap)
            assert r.returncode == 0 and f"no slot needed: {phase} is {status}" in r.stdout
            assert path.read_bytes() == before


def test_slots_ignores_an_old_live_reservation_in_both_counts(tmp_path):
    reg(tmp_path, "set", "shop", "1", "--status", "live")
    register = data(tmp_path)
    (task,) = register["tasks"]
    task["reserved"] = task["updated"]
    (tmp_path / "shop.json").write_text(json.dumps(register))
    for repo in ("shop", "other"):
        r = reg(tmp_path, "slots", repo)
        assert r.returncode == 0 and f"0 of 3 in {repo}, 0 of 6 on the machine" in r.stdout


LIVE_DONE = "DONE from phase-22: live c0ffee1 checked; PR none; CI none pending; open none; own calls none"


def test_a_live_done_keeps_the_owner_notice_open_until_told(tmp_path):
    # v4.93.0: the lead may stop between `report` (entry closed) and its line to the owner; the line must survive.
    live_merge(tmp_path)
    out = report(tmp_path, LIVE_DONE).stdout
    (t,) = data(tmp_path)["tasks"]
    assert t["status"] == "closed" and t["notice"]["text"] == LIVE_DONE and t["notice"]["at"]
    assert f"tell the owner in one line, no question: {LIVE_DONE}" in out
    assert "lead-register.py told shop 22" in out
    # told last: a stop anywhere before it repeats the line (and close_task), never loses it
    assert out.index("tell the owner") < out.index("openbot.close_task t-9") < out.index("lead-register.py told")
    for args in (("list", "shop", "--open"), ("list", "shop")):
        listed = reg(tmp_path, *args).stdout
        assert f"tell the owner (22): {LIVE_DONE}" in listed and "lead-register.py told shop 22" in listed


def test_a_repeated_live_done_before_told_shows_the_notice_again_once(tmp_path):
    live_merge(tmp_path)
    report(tmp_path, LIVE_DONE)
    again = report(tmp_path, LIVE_DONE).stdout
    assert "closed already" not in again
    assert f"tell the owner in one line, no question: {LIVE_DONE}" in again and "openbot.close_task t-9" in again
    assert again.count("tell the owner") == 1
    before = (tmp_path / "shop.json").read_text()
    report(tmp_path, "DONE from phase-22: live c0ffee1 checked, other words")
    assert (tmp_path / "shop.json").read_text() == before  # a replay writes nothing and keeps the first notice


def test_told_clears_the_notice_and_twice_changes_nothing(tmp_path):
    live_merge(tmp_path)
    report(tmp_path, LIVE_DONE)
    first = reg(tmp_path, "told", "shop", "22")
    assert first.returncode == 0 and "notice" not in data(tmp_path)["tasks"][0]
    assert data(tmp_path)["tasks"][0]["told"][0]["text"] == LIVE_DONE
    second = reg(tmp_path, "told", "shop", "22")
    assert second.returncode == 0 and "nothing to tell" in second.stdout
    assert len(data(tmp_path)["tasks"][0]["told"]) == 1
    assert "tell the owner" not in reg(tmp_path, "list", "shop").stdout
    assert "closed already" in report(tmp_path, LIVE_DONE).stdout


def test_told_without_an_entry_is_a_usage_error(tmp_path):
    r = reg(tmp_path, "told", "shop", "99")
    assert r.returncode == 2 and "no entry 99" in r.stderr


def test_a_rolled_back_live_done_also_keeps_its_notice(tmp_path):
    started(tmp_path)
    merged(tmp_path, 8, "--live", "yes")
    done = ("DONE from phase-22: live red, rolled back to beef042, checks green; PR none; CI none pending; "
            "open debug task; own calls none")
    out = report(tmp_path, done).stdout
    assert f"tell the owner in one line, no question: {done}" in out
    assert data(tmp_path)["tasks"][0]["notice"]["text"] == done
    assert f"tell the owner (22): {done}" in reg(tmp_path, "list", "shop", "--open").stdout


def test_a_second_live_done_after_a_reopen_keeps_the_unsent_first_notice(tmp_path):
    live_merge(tmp_path)
    report(tmp_path, LIVE_DONE)
    reg(tmp_path, "set", "shop", "22", "--status", "running", "--task", "t-10")
    second = "DONE from phase-22: live d00d123 checked; PR none; CI none pending; open none; own calls none"
    out = report(tmp_path, second).stdout
    text = data(tmp_path)["tasks"][0]["notice"]["text"]
    assert LIVE_DONE in text and second in text
    assert LIVE_DONE in out and second in out


def test_a_non_live_close_names_the_pending_notice_before_close_task(tmp_path):
    live_merge(tmp_path)
    report(tmp_path, LIVE_DONE)
    reg(tmp_path, "set", "shop", "22", "--status", "merging")
    out = merged(tmp_path, 0, "--on-main", "yes", "--live", "no").stdout
    assert f"tell the owner in one line, no question: {LIVE_DONE}" in out
    assert out.index("tell the owner") < out.index("openbot.close_task") < out.index("lead-register.py told shop 22")


def test_a_replayed_live_merge_end_after_told_changes_nothing(tmp_path):
    live_merge(tmp_path)
    report(tmp_path, LIVE_DONE)
    reg(tmp_path, "told", "shop", "22")
    again = merged(tmp_path, 0, "--on-main", "yes", "--live", "yes", "--sha", "c0ffee1")
    assert "closed already" in again.stdout and "message_task" not in again.stdout
    assert data(tmp_path)["tasks"][0]["status"] == "closed"
    assert "closed already" in report(tmp_path, LIVE_DONE).stdout


def test_a_late_live_done_after_told_still_relays_its_warning_but_no_notice(tmp_path):
    # a warning may be new (a correction after the close); repeating one beats losing one
    live_merge(tmp_path)
    report(tmp_path, LIVE_DONE)
    reg(tmp_path, "told", "shop", "22")
    again = report(tmp_path, LIVE_DONE + "\nWarning: rollback target gone").stdout
    assert "closed already" in again and "tell the owner, verbatim: Warning: rollback target gone" in again
    assert "tell the owner in one line" not in again and "close_task" not in again


def test_a_green_merge_end_after_a_red_one_with_the_same_sha_still_goes_live(tmp_path):
    started(tmp_path)
    merged(tmp_path, 8, "--on-main", "yes", "--live", "yes", "--sha", "c0ffee1")
    report(tmp_path, "DONE from phase-22: live red, rolled back to beef042, checks green; PR none; CI none pending; "
                     "open debug task; own calls none")
    reg(tmp_path, "told", "shop", "22")
    out = merged(tmp_path, 0, "--on-main", "yes", "--live", "yes", "--sha", "c0ffee1").stdout
    assert "closed already" not in out and "merged as c0ffee1" in out
    assert data(tmp_path)["tasks"][0]["status"] == "live"


# v4.99.0: the lead fills free slots on its own; `next` names only the phases it may start without a question.
ROADMAP = """---
defaults:
  flow: lean
---
# Roadmap

## Milestone 1: Portal
Goal: patients book online.

- [x] **Phase 1: Login** @spec:docs/specs/phase-1.md
- [ ] **Phase 2: Invoices** @spec:docs/specs/phase-2.md
- [ ] **Phase 3: Export** @spec:docs/specs/phase-3.md
  Goal: exports the invoices of Phase 2 as CSV.
- [ ] **Phase 4: Reviews** @spec:docs/specs/phase-4.md
- [ ] **Phase 5: English UI** @spec:docs/specs/phase-5.md

## Milestone 2: App

- [ ] **Phase 6: iOS app** @spec:docs/specs/phase-6.md
"""


def project(tmp_path, roadmap=ROADMAP, state="# State\n"):
    """A main checkout `shop` with ROADMAP.md and STATE.md pushed to origin/main."""
    origin, main = tmp_path / "origin.git", tmp_path / "shop"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(main)], check=True, capture_output=True)
    for k, v in (("user.name", "t"), ("user.email", "t@example.test"), ("commit.gpgsign", "false")):
        git(main, "config", k, v)
    (main / "ROADMAP.md").write_text(roadmap)
    (main / "STATE.md").write_text(state)
    git(main, "add", "-A"); git(main, "commit", "-qm", "init"); git(main, "push", "-q", "origin", "HEAD:main")
    return main


def claim_on_branch(main, phase, branch, date):
    """Push `branch` to origin with Phase <phase> as `[~]` and its claim; the local branch is removed again."""
    git(main, "switch", "-q", "-c", branch)
    text = (main / "ROADMAP.md").read_text().replace(f"- [ ] **Phase {phase}:", f"- [~] **Phase {phase}:")
    lines = [ln + f" @claim:{branch}@{date}" if f"**Phase {phase}:" in ln else ln for ln in text.splitlines()]
    (main / "ROADMAP.md").write_text("\n".join(lines) + "\n")
    git(main, "commit", "-qam", f"roadmap: claim {phase}"); git(main, "push", "-q", "origin", branch)
    git(main, "switch", "-q", "main"); git(main, "branch", "-q", "-D", branch)


def days_ago(n):
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


def nxt(tmp_path, *extra):
    return reg(tmp_path, "next", "shop", "--root", str(tmp_path / "shop"), *extra)


def free_line(out):
    lines = [ln for ln in out.splitlines() if ln.startswith("start next free phase(s):")]
    return lines[0] if lines else ""


def test_next_names_free_phases_in_order_and_skips_a_dependent_one(tmp_path):
    project(tmp_path)
    r = nxt(tmp_path)
    assert r.returncode == 0, r.stderr
    assert "start next free phase(s): 2, 4, 5" in r.stdout and "no question" in free_line(r.stdout)
    assert "skip Phase 3: builds on Phase 2 (not [x])" in r.stdout
    assert "6" not in free_line(r.stdout)  # the next milestone waits for this one
    assert "state-check.py check" in r.stdout  # quality:/cause: phases still come first


def test_next_fills_only_the_free_slots(tmp_path):
    project(tmp_path)
    reg(tmp_path, "set", "shop", "debug-login", "--kind", "debug", "--status", "running")
    reg(tmp_path, "set", "shop", "2", "--task", "t-2", "--status", "running")
    r = nxt(tmp_path)
    assert free_line(r.stdout).startswith("start next free phase(s): 4 ") or free_line(r.stdout).endswith(": 4"), r.stdout
    assert "5" not in free_line(r.stdout)
    assert "skip Phase 3: builds on Phase 2 (not [x])" in r.stdout


def test_no_free_slot_suggests_nothing(tmp_path):
    project(tmp_path)
    for key in ("2", "4", "5"):
        reg(tmp_path, "set", "shop", key, "--status", "running")
    r = nxt(tmp_path)
    assert r.returncode == 0 and "no free slot" in r.stdout and not free_line(r.stdout)


def test_queued_tasks_come_before_new_phases(tmp_path):
    project(tmp_path)
    reg(tmp_path, "set", "shop", "debug-login", "--kind", "debug", "--status", "queued")
    reg(tmp_path, "set", "shop", "2", "--status", "running")
    r = nxt(tmp_path)
    out = r.stdout
    assert "start queued: debug-login" in out and out.index("start queued") < out.index("start next free phase(s)")
    assert free_line(out).rstrip().split(":", 1)[1].split()[0].rstrip(",") == "4" and "5" not in free_line(out)


def test_a_recent_claim_is_skipped_and_a_stale_one_is_asked(tmp_path):
    main = project(tmp_path)
    claim_on_branch(main, "2", "phase-2-invoices", days_ago(1))
    claim_on_branch(main, "4", "phase-4-reviews", days_ago(12))
    r = nxt(tmp_path)
    assert "skip Phase 2: claimed on" in r.stdout and "phase-2-invoices" in r.stdout
    assert "ask the owner first: Phase 4 stale claim by phase-4-reviews" in r.stdout
    assert free_line(r.stdout).split(":", 1)[1].split()[0].rstrip(",") == "5", r.stdout
    assert "Phase 3: builds on Phase 2" in r.stdout


def test_an_active_phase_on_main_whose_branch_is_gone_is_asked(tmp_path):
    text = ROADMAP.replace("- [ ] **Phase 2: Invoices** @spec:docs/specs/phase-2.md",
                           f"- [~] **Phase 2: Invoices** @spec:docs/specs/phase-2.md @claim:phase-2-gone@{days_ago(2)}")
    project(tmp_path, text)
    r = nxt(tmp_path)
    assert "ask the owner first: Phase 2 stale claim by phase-2-gone" in r.stdout
    assert "2" not in free_line(r.stdout).split(":", 1)[1]


def test_a_hold_or_a_paused_project_starts_nothing(tmp_path):
    project(tmp_path)
    r = subprocess.run([sys.executable, str(SCRIPT), "hold", "shop"], input="/dev pause, keine neuen Phasen (15.12.2026)",
                       capture_output=True, text=True, timeout=30,
                       env={**os.environ, "DEV_LEAD_HOME": str(tmp_path), "DEV_MACHINE_HOME": str(tmp_path / "mh")})
    assert r.returncode == 0, r.stderr
    r = nxt(tmp_path)
    assert "on hold" in r.stdout and "keine neuen Phasen" in r.stdout and not free_line(r.stdout)
    assert reg(tmp_path, "hold", "shop", "--off").returncode == 0
    assert free_line(nxt(tmp_path).stdout)


def test_a_pause_marker_in_state_holds_too(tmp_path):
    project(tmp_path, state="# State\n\n**Status:** pausiert seit 14.12.2026\n")
    r = nxt(tmp_path)
    assert "on hold" in r.stdout and not free_line(r.stdout)
    assert "do not ask to resume" in r.stdout  # eval: leads asked "say go on" in their reply


def test_the_start_line_spells_the_take_key_per_phase(tmp_path):
    # eval: leads took slots under the branch name and left a second, queued row for the same phase
    project(tmp_path)
    line = free_line(nxt(tmp_path).stdout)
    for n in ("2", "4", "5"):
        assert f"`slots --take {n}`" in line and f"`/dev next {n}`" in line, line


def test_milestone_end_pending_comes_before_any_phase(tmp_path):
    project(tmp_path, state="# State\n\nMilestone End pending: Milestone 0\n")
    r = nxt(tmp_path)
    assert "milestone-end" in r.stdout and not free_line(r.stdout)


def test_open_or_dropped_entries_are_not_suggested_again(tmp_path):
    project(tmp_path)
    reg(tmp_path, "set", "shop", "2", "--status", "question")
    reg(tmp_path, "set", "shop", "4", "--status", "dropped")
    r = nxt(tmp_path)
    assert free_line(r.stdout).split(":", 1)[1].split()[0].rstrip(",") == "5", r.stdout
    assert "Phase 3: builds on Phase 2" in r.stdout


def test_merge_end_and_report_name_the_next_phases_from_the_stored_root(tmp_path):
    project(tmp_path)
    reg(tmp_path, "set", "shop", "1", "--task", "t-1", "--branch", "phase-1-login", "--status", "merging")
    nxt(tmp_path)  # stores the root
    r = reg(tmp_path, "merge-end", "shop", "1", "--exit", "0", "--on-main", "yes")
    assert r.returncode == 0, r.stderr
    assert "start next free phase(s): 2, 4, 5" in r.stdout
    reg(tmp_path, "set", "shop", "2", "--task", "t-2", "--branch", "phase-2-x", "--status", "running")
    r = report(tmp_path, "DONE from phase-2: built; PR https://github.com/o/shop/pull/92; CI abc pending; "
                         "live no; rollback none; open none; own calls none", phase="2")
    assert "--pr 92" in r.stdout and "start next free phase(s): 4, 5" in r.stdout


def test_without_a_known_root_merge_end_says_how_to_get_the_phases(tmp_path):
    started(tmp_path)
    r = merged(tmp_path, 0, "--on-main", "yes")
    assert "lead-register.py next shop --root" in r.stdout


def test_the_root_given_to_merge_end_is_kept(tmp_path):
    project(tmp_path)
    started(tmp_path)
    r = merged(tmp_path, 0, "--on-main", "yes", "--root", str(tmp_path / "shop"))
    assert "start next free phase(s):" in r.stdout
    assert data(tmp_path)["root"] == str(tmp_path / "shop")


def test_an_old_claim_of_a_task_still_running_is_not_asked(tmp_path):
    main = project(tmp_path)
    claim_on_branch(main, "2", "phase-2-invoices", days_ago(12))
    reg(tmp_path, "set", "shop", "2", "--task", "t-2", "--status", "running")
    r = nxt(tmp_path)
    assert "skip Phase 2: task running in the register" in r.stdout and "ask the owner" not in r.stdout


# Codex review of v4.99.0
def test_a_phase_named_below_it_that_is_not_done_blocks_too(tmp_path):
    # After /dev reorder a phase can stand above the one it builds on.
    text = ROADMAP.replace("- [ ] **Phase 4: Reviews** @spec:docs/specs/phase-4.md",
                           "- [ ] **Phase 4: Reviews** @spec:docs/specs/phase-4.md\n  Goal: uses the texts of Phase 5.")
    project(tmp_path, text)
    r = nxt(tmp_path)
    assert "skip Phase 4: builds on Phase 5 (not [x])" in r.stdout and "4" not in free_line(r.stdout).split(":", 1)[1]


def test_a_claim_on_a_branch_untouched_for_weeks_is_still_asked(tmp_path):
    main = project(tmp_path)
    old = (datetime.datetime.now() - datetime.timedelta(days=30)).strftime("%Y-%m-%dT12:00:00")
    e = {**os.environ, "GIT_COMMITTER_DATE": old, "GIT_AUTHOR_DATE": old}
    subprocess.run(["git", "-C", str(main), "switch", "-q", "-c", "phase-2-old"], check=True, env=e)
    text = (main / "ROADMAP.md").read_text().replace(
        "- [ ] **Phase 2: Invoices** @spec:docs/specs/phase-2.md",
        f"- [~] **Phase 2: Invoices** @spec:docs/specs/phase-2.md @claim:phase-2-old@{days_ago(30)}")
    (main / "ROADMAP.md").write_text(text)
    subprocess.run(["git", "-C", str(main), "commit", "-qam", "claim"], check=True, env=e, capture_output=True)
    git(main, "push", "-q", "origin", "phase-2-old"); git(main, "switch", "-q", "main"); git(main, "branch", "-q", "-D", "phase-2-old")
    r = nxt(tmp_path)
    assert "ask the owner first: Phase 2 stale claim by phase-2-old" in r.stdout


def test_an_unreadable_origin_main_starts_no_phase(tmp_path):
    main = project(tmp_path)
    git(main, "update-ref", "-d", "refs/remotes/origin/main")
    git(main, "remote", "set-url", "origin", str(tmp_path / "gone.git"))  # fetch fails too
    r = nxt(tmp_path)
    assert r.returncode == 0 and not free_line(r.stdout) and "origin/main" in r.stdout


def test_a_full_project_does_not_fetch(tmp_path):
    main = project(tmp_path)
    for key in ("2", "4", "5"):
        reg(tmp_path, "set", "shop", key, "--status", "running")
    git(main, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    r = nxt(tmp_path)
    assert r.stdout.strip() == "no free slot: start nothing", r.stdout


def test_the_last_phase_of_a_milestone_merged_means_milestone_end_first(tmp_path):
    text = ROADMAP.replace("- [ ] **Phase 2", "- [x] **Phase 2").replace("- [ ] **Phase 3", "- [x] **Phase 3") \
                  .replace("- [ ] **Phase 4", "- [x] **Phase 4").replace("- [ ] **Phase 5", "- [x] **Phase 5")
    project(tmp_path, text)
    reg(tmp_path, "set", "shop", "5", "--task", "t-5", "--branch", "phase-5-en", "--status", "merging")
    nxt(tmp_path)
    r = reg(tmp_path, "merge-end", "shop", "5", "--exit", "0", "--on-main", "yes")
    assert "milestone-end" in r.stdout and not free_line(r.stdout), r.stdout
    reg(tmp_path, "set", "shop", "milestone-end-1", "--kind", "milestone-end", "--status", "running")
    r = nxt(tmp_path)
    assert "milestone-end" in r.stdout and not free_line(r.stdout), r.stdout


def test_a_milestone_end_task_that_went_live_is_no_longer_due(tmp_path):
    # field report: after the milestone-end task went live, `next` kept saying "Milestone End due"
    project(tmp_path)
    reg(tmp_path, "set", "shop", "milestone-end-1", "--kind", "milestone-end", "--task", "t-m",
        "--branch", "milestone-end-1", "--status", "merging")
    nxt(tmp_path)
    r = reg(tmp_path, "merge-end", "shop", "milestone-end-1", "--exit", "0", "--on-main", "yes", "--live", "yes")
    assert r.returncode == 0, r.stderr
    assert data(tmp_path)["tasks"][0]["status"] == "live"
    r = nxt(tmp_path)
    assert "Milestone End due" not in r.stdout and free_line(r.stdout), r.stdout
    reg(tmp_path, "set", "shop", "milestone-end-1", "--status", "deploy-red")  # a red deploy is still its work
    assert "Milestone End due" in nxt(tmp_path).stdout


def test_a_live_merge_and_a_red_deploy_also_print_the_start_lines(tmp_path):
    project(tmp_path)
    reg(tmp_path, "set", "shop", "1", "--task", "t-1", "--branch", "phase-1-login", "--status", "merging")
    nxt(tmp_path)
    r = reg(tmp_path, "merge-end", "shop", "1", "--exit", "0", "--on-main", "yes", "--live", "yes")
    assert free_line(r.stdout), r.stdout
    reg(tmp_path, "set", "shop", "9", "--task", "t-9", "--branch", "phase-9-x", "--status", "merging")
    r = reg(tmp_path, "merge-end", "shop", "9", "--exit", "8")
    assert free_line(r.stdout), r.stdout


def test_closing_a_task_by_hand_prints_the_start_lines(tmp_path):
    project(tmp_path)
    reg(tmp_path, "set", "shop", "ui-nav", "--kind", "ui", "--status", "running")
    nxt(tmp_path)
    r = reg(tmp_path, "set", "shop", "ui-nav", "--status", "closed")
    assert r.returncode == 0 and free_line(r.stdout), r.stdout
    assert reg(tmp_path, "set", "shop", "ui-nav", "--note", "x").stdout == ""  # other edits stay silent


def test_take_refuses_while_the_project_is_on_hold(tmp_path):
    subprocess.run([sys.executable, str(SCRIPT), "hold", "shop"], input="Pause (15.12.2026)", capture_output=True,
                   text=True, timeout=30, env={**os.environ, "DEV_LEAD_HOME": str(tmp_path),
                                               "DEV_MACHINE_HOME": str(tmp_path / "machine-home")})
    r = reg(tmp_path, "slots", "shop", "--take", "2")
    assert r.returncode == 5 and "on hold" in r.stdout


def test_a_malformed_hold_or_task_does_not_crash(tmp_path):
    project(tmp_path)
    (tmp_path / "shop.json").write_text(json.dumps({"version": 1, "repo": "shop", "hold": None,
                                                    "root": str(tmp_path / "shop"),
                                                    "tasks": [{"phase": "2", "kind": "phase"}]}))
    r = reg(tmp_path, "next", "shop")
    assert r.returncode in (0, 6) and "Traceback" not in r.stderr


def test_a_duplicate_phase_id_is_suggested_once(tmp_path):
    text = ROADMAP.replace("- [ ] **Phase 4: Reviews**", "- [ ] **Phase 2: Import**")
    project(tmp_path, text)
    r = nxt(tmp_path)
    ids = [x.strip() for x in free_line(r.stdout).split(":", 1)[1].split("—")[0].split(",")]
    assert len(ids) == len(set(ids)), r.stdout


def test_a_broken_machine_config_after_a_saved_report_keeps_exit_0(tmp_path):
    project(tmp_path)
    started(tmp_path)
    nxt(tmp_path)
    r = report(tmp_path, "WAIT until CI", phase="22")
    (tmp_path / "machine-home").mkdir(exist_ok=True)
    (tmp_path / "machine-home" / "config.json").write_text('{"phase_reserve": "x"}')
    r = report(tmp_path, "DONE from phase-22: built; PR https://github.com/o/shop/pull/91; CI abc pending; "
                         "live no; rollback none; open none; own calls none")
    assert r.returncode == 0 and "--pr 91" in r.stdout and "start lines unavailable" in r.stdout, (r.stdout, r.stderr)


# v4.102.0: a phase PR whose phase file has no gate checklist goes back before the merge helper refuses it (exit 6).
def phase_branch(tmp_path, body):
    """Main checkout `shop` (stored root) and branch phase-22-x on origin with `.dev/phase-22.md` = body (None: no file)."""
    main = project(tmp_path)
    nxt(tmp_path)  # stores the root
    git(main, "switch", "-q", "-c", "phase-22-x")
    if body is not None:
        (main / ".dev").mkdir()
        (main / ".dev" / "phase-22.md").write_text(body)
        git(main, "add", ".dev")
    git(main, "commit", "-q", "--allow-empty", "-m", "phase 22"); git(main, "push", "-q", "origin", "phase-22-x")
    git(main, "switch", "-q", "main"); git(main, "branch", "-q", "-D", "phase-22-x")
    started(tmp_path)


PR_DONE = ("DONE from phase-22: built; PR https://github.com/o/shop/pull/91; CI abc pending; "
           "live no; rollback none; open none; own calls none")


def test_report_sends_a_phase_pr_back_whose_phase_file_has_no_gate_checklist(tmp_path):
    phase_branch(tmp_path, "# Phase 22\n\n## Tasks\n- [x] build\n")
    r = report(tmp_path, PR_DONE)
    assert r.returncode == 0, r.stderr
    assert "merge-when-green" not in r.stdout
    assert "send back, no merge yet: openbot.message_task to t-9" in r.stdout
    assert ".dev/phase-22.md" in r.stdout and "## Quality Gate" in r.stdout and "check-evidence.py check" in r.stdout
    assert data(tmp_path)["tasks"][0]["status"] == "running"


def test_report_merges_a_phase_pr_with_a_gate_checklist_or_a_completed_phase(tmp_path):
    for body in ("# Phase 22\n\n## Quality Gate — Phase 22: X\n- [x] Tests — 3 passed\n", None):
        phase_branch(tmp_path, body)
        r = report(tmp_path, PR_DONE)
        assert "--pr 91" in r.stdout and "send back" not in r.stdout, (body, r.stdout)
        for p in (tmp_path / "shop", tmp_path / "origin.git", tmp_path / "shop.json"):
            subprocess.run(["rm", "-rf", str(p)], check=True)


def test_report_without_a_readable_branch_leaves_the_check_to_the_merge_helper(tmp_path):
    started(tmp_path)  # no stored root: nothing to read
    assert "--pr 91" in report(tmp_path, PR_DONE).stdout


def test_merge_end_exit_6_sends_the_task_back_and_asks_nobody(tmp_path):
    started(tmp_path)
    r = merged(tmp_path, 6)
    assert "openbot.message_task to t-9" in r.stdout and "check-evidence.py check" in r.stdout
    assert "not the owner" in r.stdout and "next DONE starts the merge again" in r.stdout

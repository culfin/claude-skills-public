import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "morning-report.py"
NOW = "2026-01-10T07:30:00+01:00"


def run(tmp_path, state, *extra):
    (tmp_path / "state.json").write_text(json.dumps(state))
    log = tmp_path / "gh.log"
    log.write_text("")
    env = {**os.environ, "DEV_GH_BIN": str(HERE / "fake_gh.py"), "FAKE_GH_STATE": str(tmp_path / "state.json"),
           "FAKE_GH_LOG": str(log), "DEV_CODEX_FAILLOG": str(tmp_path / "failures.jsonl"),
           "DEV_LEAD_HOME": str(tmp_path / "lead")}
    return subprocess.run([sys.executable, str(SCRIPT), "--repo", str(tmp_path), "--now", NOW, *extra],
                          capture_output=True, text=True, env=env, timeout=30)


def pr(n, state, merged=None, red=False):
    checks = [{"conclusion": "FAILURE" if red else "SUCCESS"}]
    return {"number": n, "title": f"Phase {n}", "state": state, "mergedAt": merged, "statusCheckRollup": checks}


def section(out, title):
    return out.split(f"## {title}\n", 1)[1].split("\n\n", 1)[0]


def test_sections(tmp_path):
    state = {"pr_list": [pr(1, "MERGED", "2026-01-09T18:30:00Z"), pr(2, "MERGED", "2026-01-09T08:00:00Z"),
                         pr(3, "OPEN"), pr(4, "OPEN", red=True)],
             "run_list": [
                 {"workflowName": "deploy", "status": "completed", "conclusion": "failure", "createdAt": "2026-01-09T10:00:00Z", "url": "u1"},
                 {"workflowName": "deploy", "status": "completed", "conclusion": "success", "createdAt": "2026-01-09T20:00:00Z", "url": "u2"},
                 {"workflowName": "e2e", "status": "completed", "conclusion": "failure", "createdAt": "2026-01-09T21:00:00Z", "url": "u3"},
                 {"workflowName": "e2e", "status": "in_progress", "conclusion": None, "createdAt": "2026-01-09T22:00:00Z", "url": "u4"}]}
    r = run(tmp_path, state)
    assert r.returncode == 0, r.stderr
    assert "#1 Phase 1" in section(r.stdout, "Merged") and "#2" not in section(r.stdout, "Merged")
    assert section(r.stdout, "Open") == "- #3 Phase 3"
    assert section(r.stdout, "Red") == "- #4 Phase 4"
    assert section(r.stdout, "Main").strip() == "- e2e red: u3"
    assert "since 2026-01-09 18:00" in r.stdout


def test_empty_sections_say_none(tmp_path):
    r = run(tmp_path, {"pr_list": [], "run_list": []})
    assert r.returncode == 0 and r.stdout.count("- none") == 7  # v4.93.0: Owner not told yet


def test_gh_failure_is_one_line_exit_7(tmp_path):
    r = run(tmp_path, {"pr_list_fail": True})
    assert r.returncode == 7 and "morning report FAILED" in r.stdout
    r = run(tmp_path, {"pr_list": [], "run_list_fail": True})
    assert r.returncode == 7


def test_bad_since_exits_2(tmp_path):
    r = run(tmp_path, {}, "--since", "late")
    assert r.returncode == 2


def test_red_workflow_found_by_id_not_name(tmp_path):
    # two workflows with the same display name: the red one must not be hidden by the other's later green run
    runs = [{"workflowName": "CI", "workflowDatabaseId": 1, "status": "completed", "conclusion": "failure",
             "createdAt": "2026-01-09T20:00:00Z", "url": "red"},
            {"workflowName": "CI", "workflowDatabaseId": 2, "status": "completed", "conclusion": "success",
             "createdAt": "2026-01-09T21:00:00Z", "url": "green"}]
    r = run(tmp_path, {"pr_list": [], "run_list": runs})
    assert section(r.stdout, "Main").strip() == "- CI red: red"
    log = (tmp_path / "gh.log").read_text()
    run_call = next(l for l in log.splitlines() if l.startswith("run list"))
    assert "--branch main" in run_call and "workflowDatabaseId" in run_call
    assert int(run_call.split("--limit ")[1].split()[0]) >= 200


def git_repo(path):
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return os.path.realpath(subprocess.run(["git", "-C", str(path), "rev-parse", "--path-format=absolute",
                                            "--git-common-dir"], capture_output=True, text=True).stdout.strip())


def test_codex_failures_of_the_last_24_hours(tmp_path):
    common = git_repo(tmp_path)
    other = git_repo(tmp_path / "other")
    now = 1768026600            # NOW as epoch
    recs = [(now - 3600, common, "review", "diff", "quota"), (now - 7200, common, "review", "fix", "quota"),
            (now - 600, common, "review", "fix", "timeout after 900 s"),
            (now - 1800, common, "build", "", "unknown codex model gpt-x (not in codex debug models)"),
            (now - 90000, common, "review", "diff", "quota"),          # older than 24 h
            (now - 60, other, "review", "diff", "quota")]              # another repository
    (tmp_path / "failures.jsonl").write_text("".join(
        json.dumps({"t": t, "repo": r, "kind": k, "role": role, "reason": why}) + "\n" for t, r, k, role, why in recs)
        + "not json\n")
    r = run(tmp_path, {"pr_list": [], "run_list": []})
    assert r.returncode == 0, r.stderr
    assert section(r.stdout, "Codex failures (24 h)").strip().splitlines() == [
        "- 2× quota (diff 1, fix 1)", "- 1× model (build 1)", "- 1× timeout (fix 1)"]


def test_codex_failures_none(tmp_path):
    git_repo(tmp_path)
    r = run(tmp_path, {"pr_list": [], "run_list": []})
    assert section(r.stdout, "Codex failures (24 h)").strip() == "- none"


def test_own_calls_of_the_period_from_the_lead_register(tmp_path):
    (tmp_path / "lead").mkdir()
    reg = {"tasks": [{"phase": "22", "title": "phase-22-cancel", "ownCalls": [
        {"at": "2026-01-09T20:00:00Z", "text": "count query: page buttons"},
        {"at": "2026-01-08T20:00:00Z", "text": "older"}, {"at": "broken", "text": "x"}]}, {"phase": "23"}]}
    (tmp_path / "lead" / f"{tmp_path.name}.json").write_text(json.dumps(reg))
    r = run(tmp_path, {"pr_list": [], "run_list": []})
    assert r.returncode == 0, r.stderr
    assert section(r.stdout, "Own calls (24 h)").strip() == "- phase-22-cancel: count query: page buttons"
    (tmp_path / "lead" / f"{tmp_path.name}.json").write_text("{broken")
    r = run(tmp_path, {"pr_list": [], "run_list": []})
    assert r.returncode == 0 and "register unreadable" in section(r.stdout, "Own calls (24 h)")


def test_notices_the_owner_was_not_told_yet_from_the_lead_register(tmp_path):
    # v4.93.0: a live DONE whose line to the owner never went out (the lead stopped after `report`).
    (tmp_path / "lead").mkdir()
    reg = {"tasks": [{"phase": "23", "title": "phase-23-reminders", "status": "closed",
                      "notice": {"at": "2026-01-09T20:00:00Z", "text": "DONE from phase-23: live c0ffee1 checked"}},
                     {"phase": "24", "status": "closed", "told": [{"at": "2026-01-09T21:00:00Z", "text": "x"}]}]}
    (tmp_path / "lead" / f"{tmp_path.name}.json").write_text(json.dumps(reg))
    r = run(tmp_path, {"pr_list": [], "run_list": []})
    assert r.returncode == 0, r.stderr
    assert section(r.stdout, "Owner not told yet").strip() == (
        "- phase-23-reminders: DONE from phase-23: live c0ffee1 checked (lead: `lead-register.py told <repo> 23`)"
        .replace("<repo>", tmp_path.name))
    (tmp_path / "lead" / f"{tmp_path.name}.json").write_text(json.dumps({"tasks": [{"phase": "1"}]}))
    assert section(run(tmp_path, {"pr_list": [], "run_list": []}).stdout, "Owner not told yet").strip() == "- none"


def test_owner_notices_still_show_when_github_fails(tmp_path):
    (tmp_path / "lead").mkdir()
    reg = {"tasks": [{"phase": "23", "status": "closed", "notice": {"at": "2026-01-09T20:00:00Z", "text": "DONE live x"}}]}
    (tmp_path / "lead" / f"{tmp_path.name}.json").write_text(json.dumps(reg))
    r = run(tmp_path, {"pr_list_fail": True})
    assert r.returncode == 7 and "morning report FAILED" in r.stdout
    assert "- 23: DONE live x" in section(r.stdout, "Owner not told yet")

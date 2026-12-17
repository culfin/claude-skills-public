"""merge-when-green.py with several --pr (a merge window) and --bisect: merged one after another, CI and the
deploy once for the window's last state, a red deploy traced to its PR by probe PRs."""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pytest_support import pytest  # noqa: E402,F401
import git_isolation  # noqa: E402,F401

SCRIPT = HERE.parent / "scripts" / "merge-when-green.py"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
CI_CONFIG = {"queueVar": "CI_QUEUE", "runnerPrefix": "pool-runner-", "instancesVar": "CI_POOL_SIZE"}
CI_YML = "on:\n  push:\n    branches: [main]\n"
GREEN = [[{"event": "push", "status": "completed", "conclusion": "success", "name": "ci", "workflow_id": 1,
           "head_branch": "main", "run_number": 3}]]
RED = [[{"event": "push", "status": "completed", "conclusion": "failure", "name": "deploy", "workflow_id": 2,
         "head_branch": "main", "run_number": 3}]]


def git(repo, *a):
    return subprocess.run([*GIT, "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, files, msg):
    for name, content in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(content)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def make_window(tmp_path, prs, base_files=None):
    """origin with main = base; each PR n one commit on base, pushed as refs/pull/<n>/head."""
    repo, bare = tmp_path / "repo", tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "remote", "add", "origin", str(bare))
    base = commit(repo, base_files or {"README": "base\n"}, "base")
    git(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
    heads = {}
    for n, files in prs.items():
        git(repo, "checkout", "-q", "-B", f"pr{n}", base)
        heads[n] = commit(repo, files, f"phase {n}")
        git(repo, "push", "-q", "origin", f"HEAD:refs/pull/{n}/head")
    git(repo, "checkout", "-q", "main")
    return repo, heads, base


def run_window(tmp_path, prs, *extra, state=None, base_files=None, pr_state=None):
    repo, heads, base = make_window(tmp_path, prs, base_files)
    st = {"variable": "16", "busy_seq": [0], "other": "free", "checks_seq": ["SUCCESS"],
          "workflows": {"ci.yml": CI_YML},
          "prs": {str(n): {"head": h, "merge_sha": format(n, "040x"),
                           "commits": [f"phase {n}\n\nCo-authored-by: Bot <bot@example.invalid>"],
                           **((pr_state or {}).get(n, {}))} for n, h in heads.items()},
          **((state(heads) if callable(state) else state) or {})}
    path = tmp_path / "state.json"
    path.write_text(json.dumps(st))
    log = tmp_path / "gh.log"
    log.write_text("")
    cfg = tmp_path / "ci.json"
    cfg.write_text(json.dumps(CI_CONFIG))
    ev = tmp_path / "ev.py"
    ev.write_text("import sys\nsys.exit(0)")
    env = {**os.environ, "FAKE_GH_STATE": str(path), "FAKE_GH_LOG": str(log), "DEV_CI_CONFIG": str(cfg),
           "DEV_GH_BIN": str(HERE / "fake_gh.py"), "FAKE_GH_ORIGIN": str(tmp_path / "origin.git")}
    cmd = [sys.executable, str(SCRIPT), "--repo", str(repo), "--poll", "0.05", "--gap", "0.05",
           "--deploy-settle", "0.05", "--evidence-script", str(ev)]
    for n in prs:
        cmd += ["--pr", str(n)]
    r = subprocess.run(cmd + list(extra), capture_output=True, text=True, env=env, timeout=60)
    return r, log.read_text(), heads, base


def msgs(log):
    return {int(line.split()[1][1:]): json.loads(line.split(" ", 2)[2]) for line in log.splitlines()
            if line.startswith("MSG #")}


def test_window_merges_in_order_and_skips_ci_on_all_but_the_last(tmp_path):
    r, log, heads, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}, 9: {"c.txt": "c"}},
                                  "--follow-deploy", state={"runs_seq": GREEN})
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    order = [line for line in log.splitlines() if line.startswith("MERGED ")]
    assert order == [f"MERGED {heads[7]} #7", f"MERGED {heads[8]} #8", f"MERGED {heads[9]} #9"]
    m = msgs(log)
    assert set(m) == {7, 8}, log  # the last merge carries its default message: its push runs CI and the deploy
    for n in (7, 8):
        assert m[n].startswith("[skip ci]\n\n") and m[n].endswith(f"Co-authored-by: Bot <bot@example.invalid>")
    assert f"head_sha={format(9, '040x')}" in log and f"head_sha={format(7, '040x')}" not in log
    for n in (7, 8, 9):  # every merged PR names main's last state: CI, the deploy and the live check ran for it
        assert f"summary: #{n} exit 0 sha {format(9, '040x')}\n" in r.stdout
    assert "PRs #7, #8, #9" in r.stdout and "deploy green" in r.stdout


def test_window_with_a_path_filter_merges_without_skip(tmp_path):
    wf = {"deploy.yml": "on:\n  push:\n    branches: [main]\n    paths: ['src/**']\n"}
    r, log, _, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}}, state={"workflows": wf})
    assert r.returncode == 0, r.stdout + r.stderr
    assert log.count("MERGED ") == 2 and not msgs(log)
    assert "path filter" in r.stdout


def test_window_sees_a_flow_style_path_filter(tmp_path):
    wf = {"deploy.yml": "on: {push: {branches: [main], paths: ['src/**']}}\n"}
    r, log, _, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}}, state={"workflows": wf})
    assert r.returncode == 0, r.stdout + r.stderr
    assert log.count("MERGED ") == 2 and not msgs(log)
    assert "path filter" in r.stdout


def test_window_merges_only_the_heads_it_simulated(tmp_path):
    moved = {8: {"moved_head": "f" * 40, "moved_after": 7}}  # #8 gets a push while the window merges #7
    r, log, heads, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}, 9: {"c.txt": "c"}}, pr_state=moved)
    assert "#8" not in "".join(line for line in log.splitlines() if line.startswith("MERGED")), log
    assert "summary: #8 exit 1" in r.stdout, r.stdout + r.stderr
    assert f"MERGED {heads[7]} #7" in log and f"MERGED {heads[9]} #9" in log


def test_window_with_rebase_only_merges_without_skip(tmp_path):
    repo = {"allow_squash_merge": False, "allow_merge_commit": False, "allow_rebase_merge": True}
    r, log, _, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}}, state={"repo": repo})
    assert r.returncode == 0, r.stdout + r.stderr
    assert log.count("MERGED ") == 2 and not msgs(log)


def test_window_merge_commits_keep_the_pr_title_as_body(tmp_path):
    repo = {"allow_squash_merge": False, "allow_merge_commit": True, "allow_rebase_merge": False}
    r, log, _, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}}, state={"repo": repo},
                              pr_state={7: {"title": "Phase 7: Export"}})
    assert r.returncode == 0, r.stdout + r.stderr
    assert msgs(log) == {7: "[skip ci]\n\nPhase 7: Export"}


def test_window_drops_a_red_pr_and_merges_the_rest(tmp_path):
    r, log, heads, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}},
                                  state=lambda heads: {"checks_by_sha": {heads[8]: "FAILURE"}})
    assert r.returncode == 4, r.stdout + r.stderr
    assert "summary: #7 exit 0" in r.stdout and "summary: #8 exit 4" in r.stdout
    assert "#8" not in "".join(line for line in log.splitlines() if line.startswith("MERGED"))
    assert not msgs(log)  # #7 is the window's last merge


def test_window_drops_a_pr_that_conflicts_with_an_earlier_one(tmp_path):
    r, log, _, _ = run_window(tmp_path, {7: {"a.txt": "x\n"}, 8: {"a.txt": "y\n"}})
    assert r.returncode == 3, r.stdout + r.stderr
    assert "summary: #7 exit 0" in r.stdout and "summary: #8 exit 3" in r.stdout
    assert "conflicts with #7" in r.stdout
    assert log.count("MERGED ") == 1 and not msgs(log)


def test_window_ending_on_a_skipped_merge_runs_ci_by_a_final_pr(tmp_path):
    r, log, _, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}},
                              pr_state={8: {"merge_status": 405, "merge_msg": "Pull Request is not mergeable"}})
    out = r.stdout + r.stderr
    assert "summary: #7 exit 0" in r.stdout and "summary: #8 exit 1" in r.stdout, out
    assert msgs(log).get(7, "").startswith("[skip ci]")
    assert "OPENED #901 mwg-window-" in log and "#901" in "".join(l for l in log.splitlines() if l.startswith("MERGED"))
    assert 901 not in msgs(log)
    left = subprocess.run(["git", "-C", str(tmp_path / "origin.git"), "for-each-ref", "refs/heads/mwg-window-"],
                          capture_output=True, text=True).stdout
    assert not left  # its own branch is removed again


def test_window_with_a_red_deploy_prints_the_bisect_line(tmp_path):
    r, log, _, base = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}}, "--follow-deploy",
                                 state={"runs_seq": RED})
    assert r.returncode == 8, r.stdout + r.stderr
    assert "summary:" not in r.stdout
    line = next(l for l in r.stdout.splitlines() if l.startswith("bisect: "))
    assert f"--bisect {base}" in line and "--pr 7 --pr 8" in line


def test_window_refuses_head_or_phase_file(tmp_path):
    r, log, heads, _ = run_window(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}}, "--head", "a" * 40)
    assert r.returncode == 2 and "MERGED" not in log


def make_main(tmp_path, steps, base_files=None):
    """origin main: base, then one commit per merged PR (its files); returns repo, base and merge commits."""
    repo, _, base = make_window(tmp_path, {}, base_files)
    shas = {}
    for n, files in steps.items():
        shas[n] = commit(repo, files, f"merge {n}")
    git(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
    return repo, base, shas


def run_bisect(tmp_path, steps, *extra, base_files=None):
    repo, base, shas = make_main(tmp_path, steps, base_files)
    st = {"variable": "16", "busy_seq": [0], "other": "free", "checks_seq": ["SUCCESS"], "checks_bad_file": "bad.txt",
          "workflows": {"ci.yml": CI_YML},
          "prs": {str(n): {"head": s, "merged": True, "merge_commit_sha": s} for n, s in shas.items()}}
    path = tmp_path / "state.json"
    path.write_text(json.dumps(st))
    log = tmp_path / "gh.log"
    log.write_text("")
    cfg = tmp_path / "ci.json"
    cfg.write_text(json.dumps(CI_CONFIG))
    env = {**os.environ, "FAKE_GH_STATE": str(path), "FAKE_GH_LOG": str(log), "DEV_CI_CONFIG": str(cfg),
           "DEV_GH_BIN": str(HERE / "fake_gh.py"), "FAKE_GH_ORIGIN": str(tmp_path / "origin.git")}
    cmd = [sys.executable, str(SCRIPT), "--repo", str(repo), "--poll", "0.05", "--gap", "0.05", "--bisect", base]
    for n in steps:
        cmd += ["--pr", str(n)]
    r = subprocess.run(cmd + list(extra), capture_output=True, text=True, env=env, timeout=60)
    return r, log.read_text()


def probes_left(tmp_path):
    return subprocess.run(["git", "-C", str(tmp_path / "origin.git"), "for-each-ref", "refs/heads/mwg-probe-"],
                          capture_output=True, text=True).stdout


def test_bisect_names_the_pr_that_turned_main_red(tmp_path):
    r, log = run_bisect(tmp_path, {7: {"a.txt": "a"}, 8: {"bad.txt": "x"}, 9: {"c.txt": "c"}})
    assert r.returncode == 8, r.stdout + r.stderr
    assert "culprit: #8" in r.stdout
    for n, code in ((7, 0), (8, 8), (9, 0)):
        assert f"summary: #{n} exit {code}" in r.stdout
    assert log.count("OPENED #") == 3 and log.count("CLOSED #") == 3  # the full state, then 1 and 2 of 3
    assert not probes_left(tmp_path) and "MERGED" not in log


def test_bisect_confirms_the_first_pr_against_the_base(tmp_path):
    r, log = run_bisect(tmp_path, {7: {"bad.txt": "x"}, 8: {"b.txt": "b"}})
    assert "culprit: #7" in r.stdout, r.stdout + r.stderr
    assert "summary: #7 exit 8" in r.stdout and "summary: #8 exit 0" in r.stdout


def test_bisect_red_before_the_window_blames_no_pr(tmp_path):
    r, log = run_bisect(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}}, base_files={"bad.txt": "x"})
    assert r.returncode == 8 and "red before the window" in r.stdout, r.stdout + r.stderr
    assert "summary: #8 exit 8" in r.stdout and "summary: #7 exit 0" in r.stdout


def test_bisect_not_reproducible_by_pr_ci(tmp_path):
    r, log = run_bisect(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}})
    assert r.returncode == 8 and "not reproducible" in r.stdout, r.stdout + r.stderr
    assert log.count("OPENED #") == 1 and not probes_left(tmp_path)
    assert "summary: #8 exit 8" in r.stdout and "summary: #7 exit 0" in r.stdout


def test_bisect_needs_pr_ci(tmp_path):
    r, log = run_bisect(tmp_path, {7: {"a.txt": "a"}, 8: {"b.txt": "b"}}, "--no-pr-ci")
    assert r.returncode == 2 and "OPENED" not in log

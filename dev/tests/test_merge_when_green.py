import json
import re
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pytest_support import pytest  # noqa: E402  (a stand-in under unittest, which never runs this module's functions)
os.environ["DEV_GH_BIN"] = str(HERE / "fake_gh.py")  # never the installed gh
CI_CONFIG = {"queueVar": "CI_QUEUE", "runnerPrefix": "pool-runner-", "instancesVar": "CI_POOL_SIZE"}
SCRIPT = HERE.parent / "scripts" / "merge-when-green.py"
FAKE_PASS = "import sys\nsys.exit(0)"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]


def make_repo(tmp_path, pr_phase=None, local_phase=None, pull_ref=True, pr_files=None, base_files=None,
              pr_changes=None, push_base=True, main_advance=None, merge_main=False):
    """A clone whose LOCAL checkout differs from origin's refs/pull/7/head.

    pr_phase / local_phase: content of .dev/phase-1.md on the PR head / the local checkout.
    base_files: files already on origin's main when the PR branches off; pr_changes: files the PR
    adds or changes (a None value deletes the file); push_base=False leaves origin without main.
    main_advance: files committed to origin's main AFTER the PR branched; merge_main: the PR merges that in.
    """
    repo, bare = tmp_path / "repo", tmp_path / "origin.git"
    if repo.exists():
        return repo
    g = lambda *a, cwd=repo: subprocess.run([*GIT, *a], cwd=cwd, check=True, capture_output=True)
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    repo.mkdir()
    g("init", "-q")
    g("commit", "-q", "--allow-empty", "-m", "base")
    g("remote", "add", "origin", str(bare))
    if base_files:
        for name, content in base_files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(content)
        g("add", ".")
        g("commit", "-q", "-m", "base files")
    if push_base:
        g("push", "-q", "origin", "HEAD:refs/heads/main")
    base_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    g("checkout", "-q", "-b", "prbranch")
    has_pr_commit = pr_phase is not None or bool(pr_changes)
    if has_pr_commit:
        changes = dict(pr_changes or {})
        if pr_phase is not None:
            changes[".dev/phase-1.md"] = pr_phase
        changes.update(pr_files or {})
        for name, content in changes.items():
            if content is None:
                (repo / name).unlink()
                continue
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(content)
        g("add", "-A")
        g("commit", "-q", "-m", "phase")
    if main_advance:
        g("checkout", "-q", "-B", "advance", base_sha)
        for name, content in main_advance.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(content)
        g("add", "-A")
        g("commit", "-q", "-m", "main advances")
        g("push", "-q", "origin", "HEAD:refs/heads/main")
        g("checkout", "-q", "prbranch")
        if merge_main:
            g("merge", "-q", "--no-edit", "advance")
    if pull_ref:
        g("push", "-q", "origin", "HEAD:refs/pull/7/head")
    g("checkout", "-q", "-B", "main", base_sha)
    if local_phase is not None:
        (repo / ".dev").mkdir(exist_ok=True)
        (repo / ".dev" / "phase-1.md").write_text(local_phase)
        g("add", ".")
        g("commit", "-q", "-m", "local phase")
    return repo


def pr_sha(tmp_path):
    r = subprocess.run(["git", "-C", str(tmp_path / "origin.git"), "rev-parse", "refs/pull/7/head"],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else "0" * 40


def run(tmp_path, *extra, variable="16", busy=(0,), other="free", checks=("SUCCESS",), heads=None,
        ev_script=False, pr_phase=None, local_phase=None, pull_ref=True, pr_files=None, ev_arg=None, cwd=None, base_files=None, pr_changes=None, push_base=True,
        main_advance=None, merge_main=False, base_seq=None, extra_state=None, extra_env=None, self_in_repo=False,
        spawn=False, wrapper=None, preexec=None, config=CI_CONFIG):
    repo = make_repo(tmp_path, pr_phase, local_phase, pull_ref, pr_files, base_files, pr_changes, push_base,
                     main_advance, merge_main)
    sha = pr_sha(tmp_path)
    extra = tuple(sha if e == "{sha}" else e for e in extra)  # "{sha}": the PR head this run creates
    state = tmp_path / "state.json"
    extra_state = {"workflows": {"ci.yml": "on:\n  push:\n    branches: [main]\n"}, **(extra_state or {})}
    state.write_text(json.dumps({"variable": variable, "busy_seq": list(busy) if busy is not None else [None],
                                 "other": other, "checks_seq": list(checks),
                                 "base_seq": base_seq or ["main"],
                                 "head_seq": [sha if h == "PR" else h for h in (heads or ["PR"])],
                                 **(extra_state or {})}))
    log = tmp_path / "gh.log"
    log.write_text("")
    cfg = tmp_path / "ci.json"
    cfg.write_text(json.dumps(config))
    env = {**os.environ, "FAKE_GH_STATE": str(state), "FAKE_GH_LOG": str(log), "DEV_CI_CONFIG": str(cfg),
           **(extra_env or {})}
    script = SCRIPT
    if self_in_repo:  # the helper runs from the checkout it merges for (a skill repo): its own folder lies in --repo
        script = repo / "dev" / "scripts" / "merge-when-green.py"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(SCRIPT.read_text())
        (script.parent / "ci_capacity.py").write_bytes(SCRIPT.with_name("ci_capacity.py").read_bytes())
        (script.parent / "check-evidence.py").write_text(FAKE_PASS)  # the working folder's copy: never to be used
    cmd = [sys.executable, str(script), "--repo", str(repo), "--pr", "7", "--poll", "0.05", "--gap", "0.05"]
    if wrapper:  # (patch file, trigger): the helper sends itself SIGTERM at the first command holding the trigger words
        env["MWG_REAL"] = str(script)
        cmd[1:2] = [str(wrapper[0]), wrapper[1]]
    if self_in_repo and ev_arg is None:
        pass
    elif ev_arg is not None:
        cmd += ["--evidence-script", ev_arg]
    else:
        ev = tmp_path / "ev.py"
        # fails on content "bad"; must run inside the temporary PR-head worktree
        if ev_script:
            ev.write_text("import os, sys\nsys.exit(1 if 'bad' in open(sys.argv[2]).read() or 'mwg-' not in os.getcwd() else 0)")
        else:
            ev.write_text("import sys\nsys.exit(0)")
        cmd += ["--evidence-script", str(ev)]
    if spawn:  # the caller signals the running helper
        def start():
            # A suite run in the background (nohup, `&`, a detached runner) passes SIGINT/SIGHUP on as ignored, and
            # the helper rightly keeps an inherited ignored signal ignored: a signal test would then wait 20 s and
            # fail. Each spawned helper starts with the default handling; a test's own preexec comes after it.
            import signal
            for s in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
                signal.signal(s, signal.SIG_DFL)
            if preexec:
                preexec()
        return subprocess.Popen(cmd + list(extra), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
                                cwd=cwd, preexec_fn=start), log, sha
    r = subprocess.run(cmd + list(extra), capture_output=True, text=True, env=env, timeout=30, cwd=cwd)
    return r, log.read_text(), sha


def merged(log):
    return "MERGED " in log


def test_merges_when_ci_green_and_capacity_ok_twice(tmp_path):
    r, log, sha = run(tmp_path, busy=(12, 12))
    assert r.returncode == 0, r.stderr
    assert merged(log) and "--delete-branch" not in log
    assert f"-f merge_method=squash -f sha={sha}" in log
    assert f"MERGED {sha}" in log and "graphql" not in log and "pr view" not in log
    assert log.count("actions/runners") == 2


def test_unlisted_hosted_repo_merges_without_capacity_check(tmp_path):
    r, log, _ = run(tmp_path, config={**CI_CONFIG, "owners": ["pool-org"]}, other="offline",
                    extra_state={"owner_type": "User", "repo_busy_seq": [-1]})
    assert r.returncode == 0 and merged(log), r.stdout + r.stderr
    owner = tmp_path.name
    assert f'no pool: {owner}/origin has no self-hosted runners ({owner} not in "owners")' in r.stdout
    assert log.count(f"users/{owner}") == 1
    assert log.count(f"repos/{owner}/origin/actions/runners") == 1
    assert "actions/variables" not in log and "capacity ok twice" not in r.stdout


def test_unreadable_scope_exits_7_without_merge(tmp_path):
    r, log, _ = run(tmp_path, config={**CI_CONFIG, "owners": ["pool-org"]})
    assert r.returncode == 7 and not merged(log), r.stdout + r.stderr
    assert "unreadable" in r.stdout and f"users/{tmp_path.name}" in log
    assert "actions/variables" not in log


def test_waits_while_ci_pending(tmp_path):
    r, log, _ = run(tmp_path, checks=("PENDING", "PENDING", "SUCCESS"))
    assert r.returncode == 0, r.stderr
    assert log.count("check-runs") == 4 and merged(log)  # 3 while waiting + 1 re-check before merge


def test_red_ci_exits_4(tmp_path):
    r, log, _ = run(tmp_path, checks=("FAILURE",))
    assert r.returncode == 4 and not merged(log)


def test_capacity_unreadable_exits_7_without_merge(tmp_path):
    r, log, _ = run(tmp_path, busy=None)
    assert r.returncode == 7 and not merged(log)
    r, log, _ = run(tmp_path, variable=None)
    assert r.returncode == 7 and not merged(log)


def test_unreadable_on_second_check_exits_7(tmp_path):
    r, log, _ = run(tmp_path, busy=(0, None))
    assert r.returncode == 7 and not merged(log)


def test_no_pool_runners_or_nameless_runner_is_unreadable(tmp_path):
    r, log, _ = run(tmp_path, busy=(-1,))
    assert r.returncode == 7 and not merged(log)
    r, log, _ = run(tmp_path, busy=(-2,))
    assert r.returncode == 7 and not merged(log)


def test_floor_threshold_and_boundary(tmp_path):
    r, log, _ = run(tmp_path, variable="15", busy=(11,))  # floor(0.75 * 15) = 11
    assert r.returncode == 0 and merged(log)
    r, log, _ = run(tmp_path, "--max-min", "0.01", variable="15", busy=(12,))
    assert r.returncode == 5 and not merged(log)


def test_second_check_fails_then_recovers(tmp_path):
    r, log, _ = run(tmp_path, busy=(0, 16, 0, 0))
    assert r.returncode == 0 and merged(log)
    assert log.count("actions/runners") == 4


def test_queue_rule_merges_at_full_pool_when_nothing_waits(tmp_path):
    # gate on waiting jobs (the queue variable), not on busy runners.
    r, log, _ = run(tmp_path, busy=(16, 16), extra_state={"queue": "0"})
    assert r.returncode == 0 and merged(log), r.stdout
    assert log.count("actions/runners") == 0 and log.count("CI_QUEUE") == 2


def test_queue_rule_waits_while_jobs_wait(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.01", busy=(0,), extra_state={"queue": "3"})
    assert r.returncode == 5 and not merged(log)
    assert "3 job(s) waiting for a runner" in r.stdout


def test_stale_or_missing_queue_falls_back_to_the_75_percent_limit(tmp_path):
    r, log, _ = run(tmp_path, busy=(12, 12), extra_state={"queue": "0", "queue_age": 900})
    assert r.returncode == 0 and merged(log) and log.count("actions/runners") == 2
    d = tmp_path / "busy"
    d.mkdir()
    r, log, _ = run(d, "--max-min", "0.01", busy=(13,), extra_state={"queue": "0", "queue_age": 900})
    assert r.returncode == 5 and not merged(log)



def test_evidence_uses_pr_head_not_local_checkout(tmp_path):
    # phase file only on the pull ref, and it fails: a local-checkout implementation would skip
    r, log, _ = run(tmp_path, ev_script=True, pr_phase="bad")
    assert r.returncode == 6 and not merged(log)


def test_evidence_pr_head_fails_although_local_passes(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, pr_phase="bad", local_phase="good")
    assert r.returncode == 6 and not merged(log)


def test_evidence_passes_on_pr_head(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, pr_phase="good", local_phase="bad")
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log)


def test_unfetchable_pr_head_exits_6(tmp_path):
    r, log, _ = run(tmp_path, pull_ref=False)
    assert r.returncode == 6 and not merged(log)


def test_absolute_phase_file_rejected(tmp_path):
    r, log, _ = run(tmp_path, "--phase-file", str(tmp_path / "phase-1.md"), pr_phase="good")
    assert r.returncode == 2 and not merged(log)


def test_relative_phase_file_resolved_in_pr_head(tmp_path):
    r, log, _ = run(tmp_path, "--phase-file", ".dev/phase-1.md", ev_script=True, pr_phase="bad", local_phase="good")
    assert r.returncode == 6 and not merged(log)


def test_moved_head_is_never_merged_unchecked(tmp_path):
    # head seen green is the PR ref; right before the merge it has moved
    r, log, _ = run(tmp_path, "--max-min", "0.02", heads=["PR", "f" * 40])
    assert r.returncode == 5 and not merged(log)
    assert "sha=" + "f" * 40 not in log


REAL_CHECK = "import sys\nsys.exit(1 if 'bad' in open(sys.argv[2]).read() else 0)"


def test_relative_evidence_script_resolved_against_caller_cwd_not_pr_head(tmp_path):
    caller = tmp_path / "caller"
    caller.mkdir()
    (caller / "check.py").write_text(REAL_CHECK)
    # the PR head ships its own always-passing "check.py"; it must not be used
    r, log, _ = run(tmp_path, ev_arg="check.py", cwd=caller, pr_phase="bad", pr_files={"check.py": FAKE_PASS})
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_evidence_script_inside_repo_refused(tmp_path):
    repo = make_repo(tmp_path, pr_phase="good")
    (repo / "check.py").write_text(FAKE_PASS)
    r, log, _ = run(tmp_path, ev_arg=str(repo / "check.py"), pr_phase="good")
    assert r.returncode == 2 and not merged(log)


def test_evidence_script_symlink_into_repo_refused(tmp_path):
    repo = make_repo(tmp_path, pr_phase="good")
    (repo / "check.py").write_text(FAKE_PASS)
    link = tmp_path / "link.py"
    link.symlink_to(repo / "check.py")
    r, log, _ = run(tmp_path, ev_arg=str(link), pr_phase="good")
    assert r.returncode == 2 and not merged(log)


def test_missing_or_non_file_evidence_script_exits_2(tmp_path):
    r, log, _ = run(tmp_path, ev_arg=str(tmp_path / "nope.py"), pr_phase="good")
    assert r.returncode == 2 and not merged(log)
    r, log, _ = run(tmp_path, ev_arg=str(tmp_path), pr_phase="good")
    assert r.returncode == 2 and not merged(log)


def test_docs_only_pr_ignores_unrelated_failing_phase_on_base(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, base_files={".dev/phase-63.md": "bad"},
                    pr_changes={"docs/x.md": "hello"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log) and "skipped" in r.stdout


def test_pr_changing_own_phase_file_with_bad_evidence_exits_6(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, base_files={".dev/phase-1.md": "good"},
                    pr_changes={".dev/phase-1.md": "bad"})
    assert r.returncode == 6 and not merged(log)


def test_only_changed_phase_file_is_checked(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, base_files={".dev/phase-1.md": "bad"},
                    pr_changes={".dev/phase-2.md": "good"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log) and "phase-2.md" in r.stdout and "phase-1.md" not in r.stdout


def test_deleted_phase_file_is_skipped(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, base_files={".dev/phase-1.md": "bad"},
                    pr_changes={".dev/phase-1.md": None, "docs/x.md": "y"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log)


def test_unfetchable_base_exits_6(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, push_base=False, pr_changes={"docs/x.md": "hello"})
    assert r.returncode == 6 and not merged(log)


def test_main_advancing_after_branch_off_is_not_the_prs_change(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, pr_changes={"docs/x.md": "hello"},
                    main_advance={".dev/phase-63.md": "bad"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log) and "skipped" in r.stdout


def test_pr_that_merged_main_in_is_not_blamed_for_main_phase_files(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, pr_changes={"docs/x.md": "hello"},
                    main_advance={".dev/phase-63.md": "bad"}, merge_main=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log) and "skipped" in r.stdout


def test_retargeted_base_before_merge_is_never_merged(tmp_path):
    r, log, _ = run(tmp_path, ev_script=True, pr_changes={"docs/x.md": "hello"}, base_seq=["main", "other"])
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def rl(kind="plain", match="check-runs", times=1, skip=0):
    return {"rl": {"match": match, "times": times, "kind": kind, "skip": skip}}


def test_rate_limit_on_ci_read_then_success_merges(tmp_path):
    r, log, sha = run(tmp_path, "--rl-backoff", "0.05", extra_state=rl(times=2))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "rate limit" in r.stdout and f"MERGED {sha}" in log


def test_rate_limit_variants_are_waited_out_not_red_or_unreadable(tmp_path):
    for kind, match in (("secondary", "check-runs"), ("429", "pulls/7"), ("plain", "variables"),
                        ("plain", "actions/runners"), ("plain", "/status")):
        sub = tmp_path / f"{kind}-{match.strip('/').replace('/', '_')}"
        sub.mkdir()
        r, log, _ = run(sub, "--rl-backoff", "0.05", extra_state=rl(kind, match))
        assert r.returncode == 0, (kind, match, r.stdout + r.stderr)
        assert merged(log)


def test_rate_limit_headers_retry_after_and_reset_are_used(tmp_path):
    for kind in ("retry-after", "reset"):
        sub = tmp_path / kind
        sub.mkdir()
        r, log, _ = run(sub, "--rl-backoff", "0.05", extra_state=rl(kind))
        assert r.returncode == 0, (kind, r.stdout + r.stderr)
        assert merged(log)
        waited = float(re.search(r"waiting ([0-9.]+)s", r.stdout).group(1))
        assert waited >= 1.0, (kind, r.stdout)  # the header, not the 0.05 s base


def test_rate_wait_floor_is_base_backoff_even_for_zero_or_past_headers():
    m = _slug_module()
    m.RL_BASE = 60.0
    for hdrs in ({"retry-after": "0"}, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1"}):
        assert m.rate_wait(m.Resp(1, 403, hdrs, "", ""), 0) >= 60.0
    assert m.rate_wait(m.Resp(1, 403, {}, "", ""), 2) >= 240.0


def test_405_mentioning_rate_limit_is_a_merge_failure_not_a_wait(tmp_path):
    r, log, _ = run(tmp_path, "--rl-backoff", "0.05", extra_state=rl("405", "/merge", times=-1))
    assert r.returncode == 1 and not merged(log) and "waiting" not in r.stdout


def test_permission_403_is_unreadable_not_rate_limited(tmp_path):
    for match in ("actions/runners", "pulls/7"):
        sub = tmp_path / match.replace("/", "_")
        sub.mkdir()
        r, log, _ = run(sub, "--rl-backoff", "0.05", extra_state={"err403": match})
        assert r.returncode == 7 and not merged(log), match
        assert "rate limit" not in r.stdout.lower() and "waiting" not in r.stdout


def test_rate_limit_on_merge_rechecks_capacity_before_retry(tmp_path):
    r, log, sha = run(tmp_path, "--rl-backoff", "0.05", extra_state=rl(match="/merge"))
    lines = log.splitlines()
    first_merge = next(i for i, l in enumerate(lines) if "pulls/7/merge" in l)
    assert r.returncode == 0 and f"MERGED {sha}" in log
    assert sum("actions/runners" in l for l in lines[first_merge:]) >= 2  # read again after the wait
    assert sum("actions/runners" in l for l in lines) == 4


def test_merge_retry_resolves_new_repository_runner_pool(tmp_path):
    r, log, _ = run(tmp_path, "--rl-backoff", "0.05", config={**CI_CONFIG, "owners": ["pool-org"]},
                    other="offline", extra_state={**rl(match="/merge"), "owner_type": "User",
                                                 "repo_busy_seq": [-1, 0]})
    assert r.returncode == 7 and not merged(log), r.stdout + r.stderr
    assert "repository variable CI_QUEUE unreadable" in r.stdout
    assert log.count(f"repos/{tmp_path.name}/origin/actions/runners") == 2


def test_rate_limit_on_pin_recheck_goes_back_to_capacity(tmp_path):
    # pulls/7 call 1 = initial read, call 2 = the pin re-check (rate limited here)
    r, log, _ = run(tmp_path, "--rl-backoff", "0.05", extra_state=rl(match="pulls/7", times=1, skip=1))
    lines = log.splitlines()
    assert r.returncode == 0 and merged(log) and "waiting" in r.stdout
    assert sum("actions/runners" in l for l in lines) == 4  # the pair was read again


def test_rate_limit_inside_second_capacity_read_repeats_the_pair(tmp_path):
    r, log, _ = run(tmp_path, "--rl-backoff", "0.05", extra_state=rl(match="actions/runners", times=1, skip=1))
    lines = log.splitlines()
    first_merge = next(i for i, l in enumerate(lines) if "pulls/7/merge" in l)
    assert r.returncode == 0 and merged(log)
    # 1st read, limited 2nd read, its retry, then the whole pair again
    assert sum("actions/runners" in l for l in lines[:first_merge]) == 5


def test_pending_check_suite_is_not_green(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", extra_state={"suites": ["completed", "queued"]})
    assert r.returncode == 5 and not merged(log) and "check-suites" in log
    r, log, _ = run(tmp_path / "ok", extra_state={"suites": ["completed", "completed"]})
    assert r.returncode == 0 and merged(log)


def _suite(status, slug, runs, age_min=30):
    import datetime
    created = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=age_min)
    return {"status": status, "app": {"slug": slug}, "latest_check_runs_count": runs,
            "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ")}


def test_queued_third_party_suite_without_runs_is_ignored(tmp_path):
    suites = [_suite("completed", "github-actions", 1), _suite("queued", "claude", 0), _suite("queued", "sentry", 0)]
    r, log, _ = run(tmp_path, extra_state={"suites": suites})
    assert r.returncode == 0 and merged(log)


def test_young_empty_third_party_suite_is_pending(tmp_path):
    suites = [_suite("completed", "github-actions", 1), _suite("queued", "claude", 0, age_min=2)]
    r, log, _ = run(tmp_path, "--max-min", "0.02", extra_state={"suites": suites})
    assert r.returncode == 5 and not merged(log)


def test_old_empty_third_party_suite_is_ignored(tmp_path):
    suites = [_suite("completed", "github-actions", 1), _suite("queued", "claude", 0, age_min=30)]
    r, log, _ = run(tmp_path, extra_state={"suites": suites})
    assert r.returncode == 0 and merged(log)


def test_suite_without_run_count_or_created_at_is_pending(tmp_path):
    for i, drop in enumerate(("latest_check_runs_count", "created_at")):
        s = _suite("queued", "claude", 0)
        del s[drop]
        r, log, _ = run(tmp_path / str(i), "--max-min", "0.02", extra_state={"suites": [s]})
        assert r.returncode == 5 and not merged(log)
    s = _suite("queued", "claude", 0)
    s["created_at"] = "garbage"
    r, log, _ = run(tmp_path / "g", "--max-min", "0.02", extra_state={"suites": [s]})
    assert r.returncode == 5 and not merged(log)


def test_grace_option_is_honoured(tmp_path):
    suites = [_suite("completed", "github-actions", 1), _suite("queued", "claude", 0, age_min=2)]
    r, log, _ = run(tmp_path, "--empty-suite-grace-min", "1", extra_state={"suites": suites})
    assert r.returncode == 0 and merged(log)


def test_old_empty_actions_suite_is_still_pending(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", extra_state={"suites": [_suite("queued", "github-actions", 0, age_min=999)]})
    assert r.returncode == 5 and not merged(log)


def test_queued_actions_suite_without_runs_is_pending(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", extra_state={"suites": [_suite("queued", "github-actions", 0)]})
    assert r.returncode == 5 and not merged(log)


def test_third_party_suite_with_pending_run_is_pending(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", extra_state={"suites": [_suite("in_progress", "cursor", 1)]})
    assert r.returncode == 5 and not merged(log)


def test_red_with_moved_head_starts_over_before_reporting_red(tmp_path):
    # red was read for head a...; the re-read shows head b... -> start over; red again for b -> 4
    r, log, _ = run(tmp_path, checks=("FAILURE",), heads=["a" * 40, "b" * 40])
    assert r.stdout.index("starting over") < r.stdout.index("CI red")
    assert r.returncode == 4 and not merged(log)


def test_merge_405_base_modified_starts_over(tmp_path):
    r, log, sha = run(tmp_path, "--max-min", "0.02", extra_state={"merge_status": 405, "merge_msg": "Base branch was modified. Review and try the merge again."})
    assert r.returncode == 5 and "starting over" in r.stdout and not merged(log)


def test_zero_check_runs_is_not_green(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", checks=("NONE",))
    assert r.returncode == 5 and not merged(log)


def test_stale_conclusion_is_not_green(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", checks=("STALE",))
    assert r.returncode == 5 and not merged(log)


def test_pending_run_only_on_page_two_is_found(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", checks=("PENDPAGE2",))
    assert r.returncode == 5 and not merged(log) and "page=2" in log


def test_total_count_mismatch_is_pending(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", checks=("MISMATCH",))
    assert r.returncode == 5 and not merged(log)


def test_check_runs_read_asks_for_latest(tmp_path):
    r, log, _ = run(tmp_path)
    assert "check-runs?filter=latest&per_page=100" in log


def test_rate_limit_beyond_max_min_exits_5_rate_limited(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", "--rl-backoff", "0.05", extra_state=rl(times=-1))
    assert r.returncode == 5 and "rate limited" in r.stdout and not merged(log)
    r, log, _ = run(tmp_path / "b", "--max-min", "0.02", extra_state=rl(times=-1))  # default 60 s backoff capped
    assert r.returncode == 5 and "rate limited" in r.stdout and not merged(log)


def test_rate_limit_on_merge_is_retried(tmp_path):
    r, log, sha = run(tmp_path, "--rl-backoff", "0.05", extra_state=rl(match="/merge"))
    assert r.returncode == 0 and f"MERGED {sha}" in log


def test_rate_limit_on_capacity_is_not_exit_7(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.02", "--rl-backoff", "0.05", extra_state=rl(match="actions/", times=-1))
    assert r.returncode == 5 and not merged(log)


def test_one_failed_check_run_exits_4(tmp_path):
    for s in ("FAILURE", "ACTION_REQUIRED", "TIMED_OUT", "CANCELLED"):
        sub = tmp_path / s
        sub.mkdir()
        r, log, _ = run(sub, checks=(s,))
        assert r.returncode == 4 and not merged(log), s


def test_success_neutral_skipped_is_green(tmp_path):
    r, log, _ = run(tmp_path, checks=("OKMIX",))
    assert r.returncode == 0 and merged(log)


def test_failure_on_second_check_run_page_is_found(tmp_path):
    r, log, _ = run(tmp_path, checks=("BIGPAGE",))
    assert r.returncode == 4 and not merged(log) and "page=2" in log


def test_combined_legacy_status_counts(tmp_path):
    st = lambda state: {"status": {"state": state, "total_count": 1, "statuses": []}}
    r, log, _ = run(tmp_path, extra_state=st("failure"))
    assert r.returncode == 4 and not merged(log)
    sub = tmp_path / "p"
    sub.mkdir()
    r, log, _ = run(sub, "--max-min", "0.01", extra_state=st("pending"))
    assert r.returncode == 5 and not merged(log)
    sub = tmp_path / "s"
    sub.mkdir()
    r, log, _ = run(sub, extra_state=st("success"))
    assert r.returncode == 0 and merged(log)


def test_rest_merge_409_starts_over_and_pins_checked_head(tmp_path):
    r, log, sha = run(tmp_path, extra_state={"merge_409": 1})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "starting over" in r.stdout and log.count("pulls/7/merge") == 2
    assert [l for l in log.splitlines() if l.startswith("MERGED")] == [f"MERGED {sha}"]
    r, log, sha = run(tmp_path / "b", "--max-min", "0.02", extra_state={"merge_409": -1})
    assert r.returncode == 5 and not merged(log)
    assert all(f"sha={sha}" in l for l in log.splitlines() if "pulls/7/merge" in l)


def test_merge_method_follows_the_repository_settings(tmp_path):
    # A repo that allows only merge commits: the squash merge was refused, and the helper must not report success.
    r, log, sha = run(tmp_path, extra_state={"repo": {"allow_squash_merge": False, "allow_merge_commit": True,
                                                      "allow_rebase_merge": False}})
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"MERGED {sha}" in log and "merge_method=squash" not in log and f"merge_method=merge -f sha={sha}" in log
    r, log, sha = run(tmp_path / "rebase", extra_state={"repo": {"allow_squash_merge": False,
                                                                 "allow_merge_commit": False, "allow_rebase_merge": True}})
    assert r.returncode == 0 and f"MERGED {sha}" in log and "merge_method=rebase" in log


def test_method_option_uses_only_that_method(tmp_path):
    # /deps merges a promote PR with a merge commit although squash is allowed, and a project rule may name the method.
    r, log, sha = run(tmp_path, "--method", "merge")
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"MERGED {sha}" in log and "merge_method=squash" not in log and f"merge_method=merge -f sha={sha}" in log


def test_method_option_refused_is_no_fallback(tmp_path):
    # The named method is not allowed: no other method is tried, nothing merges, exit 1.
    r, log, sha = run(tmp_path, "--method", "rebase", extra_state={"repo": {"allow_squash_merge": True,
                                                                          "allow_merge_commit": True,
                                                                          "allow_rebase_merge": False},
                                                                 "repo_hidden": True})
    assert r.returncode == 1, r.stdout + r.stderr
    assert not merged(log) and "merge_method=squash" not in log and "merge_method=merge " not in log
    assert "--method rebase" in r.stdout


def test_head_option_merges_only_that_head(tmp_path):
    # /deps checked (and the owner may have approved) one promote head: a PR now at another head does not merge.
    r, log, sha = run(tmp_path, "--head", "f" * 40)
    assert r.returncode == 1, r.stdout + r.stderr
    assert not merged(log) and "--head" in r.stdout
    r, log, sha = run(tmp_path / "b", "--head", "{sha}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"MERGED {sha}" in log


def test_unreadable_settings_fall_back_through_the_methods(tmp_path):
    # Settings unreadable (or the fields missing): try squash, then the next method GitHub does not refuse.
    r, log, sha = run(tmp_path, extra_state={"repo": None})
    assert r.returncode == 0 and f"MERGED {sha}" in log and "merge_method=squash" in log
    r, log, sha = run(tmp_path / "b", extra_state={"repo": {"allow_squash_merge": False}, "repo_hidden": True})
    assert r.returncode == 0, r.stdout
    assert f"MERGED {sha}" in log and log.index("merge_method=squash") < log.index("merge_method=merge")
    assert "not allowed here -> merge" in r.stdout


def test_merge_answered_without_merging_is_a_failure(tmp_path):
    r, log, _ = run(tmp_path, extra_state={"merge_noop": True})
    assert r.returncode == 1 and not merged(log)
    assert "not merged" in r.stdout


def test_behind_branch_is_updated_then_merged(tmp_path):
    # Branch protection "require branches to be up to date": mergeable_state behind never turns clean by waiting.
    r, log, sha = run(tmp_path, extra_state={"mergeable_seq": ["behind", "clean"]})
    assert r.returncode == 0, r.stdout + r.stderr
    assert log.count(f"UPDATED {sha}") == 1 and merged(log)
    assert log.index("UPDATED") < log.index("MERGED")
    assert "updating the branch" in r.stdout


def test_behind_in_dry_run_does_not_update(tmp_path):
    r, log, _ = run(tmp_path, "--dry-run", extra_state={"mergeable_seq": ["behind"]})
    assert r.returncode == 0 and "UPDATED" not in log and not merged(log)
    assert "would update the branch" in r.stdout


def test_failed_branch_update_exits_1(tmp_path):
    r, log, _ = run(tmp_path, extra_state={"mergeable_seq": ["behind"], "update_status": 403,
                                           "update_msg": "Resource not accessible by integration"})
    assert r.returncode == 1 and not merged(log)


def test_a_conflict_with_the_base_exits_3_before_waiting_for_ci(tmp_path):
    # Report 06.12.2026: after each merge into main the next parallel phase PR was often dirty; the merge
    # answered 405 and the helper ended with exit 1, so the lead could not tell a conflict from a failure.
    # A dirty PR gets no pull_request CI run: waiting for CI would only run into --max-min.
    r, log, _ = run(tmp_path, checks=("PENDING",), extra_state={"mergeable_seq": ["dirty"]})
    assert r.returncode == 3, r.stdout + r.stderr
    assert not merged(log) and "conflict" in r.stdout


def test_a_merge_refused_for_a_conflict_exits_3(tmp_path):
    r, log, _ = run(tmp_path, extra_state={"merge_status": 405, "mergeable_seq": ["clean", "clean", "dirty"]})
    assert r.returncode == 3, r.stdout + r.stderr
    assert not merged(log) and "conflict" in r.stdout


def test_rest_merge_other_failure_exits_1(tmp_path):
    r, log, _ = run(tmp_path, extra_state={"merge_status": 405})
    assert r.returncode == 1 and not merged(log)


def _slug_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mwg", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_owner_repo_from_remote_url_https_and_ssh(tmp_path):
    m = _slug_module()
    for i, url in enumerate(("https://github.com/example-org/my.repo.git", "https://github.com/example-org/my.repo",
                             "git@github.com:example-org/my.repo.git", "ssh://git@github.com/example-org/my.repo.git",
                             "https://x-access-token:abc@github.com/example-org/my.repo.git/")):
        d = tmp_path / str(i)
        d.mkdir()
        subprocess.run(["git", "init", "-q", str(d)], check=True)
        subprocess.run(["git", "-C", str(d), "remote", "add", "origin", url], check=True)
        assert m.repo_slug(str(d)) == "example-org/my.repo", url
    e = tmp_path / "none"
    e.mkdir()
    subprocess.run(["git", "init", "-q", str(e)], check=True)
    assert m.repo_slug(str(e)) is None


def test_api_paths_use_owner_repo_from_origin(tmp_path):
    r, log, _ = run(tmp_path)
    slug = f"{tmp_path.name}/origin"  # remote is the bare path .../<tmp>/origin.git
    assert f"repos/{slug}/pulls/7" in log


# --- --no-pr-ci (repos whose workflows never run on pull requests) ---
NO_PR = {"ci.yml": "name: CI\non:\n  push:\n    branches: [main]\n  workflow_dispatch:\njobs: {}\n",
         "cron.yaml": "name: cron\n'on':\n  schedule:\n    - cron: '0 3 * * *'\n"}


def nopr(tmp_path, workflows, *extra, **kw):
    state = {"workflows": workflows} if workflows is not None else {}
    state.update(kw.pop("extra_state", {}))
    return run(tmp_path, "--no-pr-ci", *extra, checks=kw.pop("checks", ("NONE",)), extra_state=state, **kw)


def test_no_pr_ci_merges_without_runs_and_pr_trigger(tmp_path):
    r, log, sha = nopr(tmp_path, NO_PR)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"MERGED {sha}" in log and f"contents/.github/workflows?ref={sha}" in log


def test_no_pr_ci_missing_workflow_dir_merges(tmp_path):
    r, log, _ = nopr(tmp_path, None)
    assert r.returncode == 0 and merged(log)


def test_no_pr_ci_refuses_pr_trigger_in_every_yaml_form(tmp_path):
    forms = ["on: pull_request\njobs: {}\n", "on: [push, pull_request]\n", "on:\n  push:\n  pull_request:\n",
             "on: push\n# pull_request later\n", "on: {push: {}, pull_request: *a}\n", "x: &a pull_request\non: [*a]\n"]
    for i, form in enumerate(forms):
        d = tmp_path / f"f{i}"
        d.mkdir()
        r, log, _ = nopr(d, {**NO_PR, "pr.yml": form}, "--max-min", "0.05")
        assert r.returncode == 7 and not merged(log), (form, r.stdout)
        assert "pr.yml" in r.stdout and "pull_request" in r.stdout


def test_no_pr_ci_non_whitelisted_trigger_form_exits_7(tmp_path):
    for i, form in enumerate(("on: {push: {branches: ['release/*']}}\n", "on: [push, *a]\n", "on:\n  - push\n")):
        d = tmp_path / f"f{i}"
        d.mkdir()
        r, log, _ = nopr(d, {**NO_PR, "odd.yml": form}, "--max-min", "0.05")
        assert r.returncode == 7 and not merged(log), (form, r.stdout)
        assert "cannot verify" in r.stdout and "odd.yml" in r.stdout


# --- the trigger whitelist itself (check_triggers): accept a small subset, refuse any pull_request, else None ---
ACCEPT = {
    "on: workflow_dispatch\n": {"workflow_dispatch"},
    "on: [schedule, workflow_dispatch]\njobs: {}\n": {"schedule", "workflow_dispatch"},
    ("name: deploy\non:\n  workflow_dispatch:\n    inputs:\n      host:\n        description: 'Target host'\n"
     "        required: true\n        default: main\n        type: choice\n        options:\n          - main\n"
     "          - edge-2\n"): {"workflow_dispatch"},
    "on:\n  schedule:\n    - cron: '0 6 * * *'\n    - cron: \"*/15 1-5 * * 1,3\"\n": {"schedule"},
    ("on:\n  push:\n    branches: [main]\n    paths:\n      - 'scripts/**'\n      - \"docs/*.md\"\n      - lib/aide.sh\n"
     "  workflow_dispatch:\njobs:\n  a:\n    runs-on: [self-hosted, pool-runner]\n"): {"push", "workflow_dispatch"},
    '"on":\n  schedule:\n  - cron: "0 6 * * *"\n': {"schedule"},
    "'on': workflow_dispatch\n": {"workflow_dispatch"},
    "true:\n  workflow_dispatch:\n": {"workflow_dispatch"},
    ("# top comment\n---\nname: x # trailing\non: # the trigger\n  # indented comment\n\n  push: # on push\n"
     "    branches: [main] # main only\n    tags:\n      - v1 # tag\n# column-0 comment\n  workflow_dispatch:\n"
     "concurrency:\n  group: ci-${{ github.head_ref || github.ref_name }}\n"): {"push", "workflow_dispatch"},
    "on:\r\n  workflow_dispatch:\r\n": {"workflow_dispatch"},
    # push only on the base branch (inline, block or compact list) or only on tags
    "on:\n  push:\n    branches:\n      - main\n    paths:\n      - 'scripts/**'\n": {"push"},
    'on:\n  push:\n    branches:\n    - "main"\n    - \'main\'\n  workflow_dispatch:\n': {"push", "workflow_dispatch"},
    "on:\n  push:\n    tags:\n      - 'v*'\n": {"push"},
    "on:\n  push:\n    tags-ignore: [beta]\n    paths: [src]\n": {"push"},
    "on:\n  push:\n    branches: [main]\n    tags: [v1]\n": {"push"},
    "on:\n  schedule:\n  - cron: '0 6 * * *'\n  - cron: '0 7 * * *'\n  workflow_dispatch:\n": {"schedule", "workflow_dispatch"},
    # a workflow_dispatch/workflow_call body is opaque: those events never run on a PR or push
    "on:\n  workflow_dispatch:\n    inputs:\n      a:\n        description: 'all * hosts'\n": {"workflow_dispatch"},
    "on:\n  workflow_dispatch:\n    inputs:\n      a:\n        options: [dev, prod] # c\n": {"workflow_dispatch"},
    ("on:\n  workflow_dispatch:\n    inputs:\n      filter:\n        description: 'Name filter: \"oc-\" for one app, \"mk-\" "
     "for another. Leave empty only together with all'\n        required: false\n        default: 'oc-'\n      all:\n"
     "        description: 'All templates (filter must be empty). An empty filter alone never means all'\n"
     "        type: boolean\n        default: false\n      mode:\n        description: 'update = bestehende ueberschreiben "
     "(Normalfall) | create = neu anlegen'\n        type: choice\n        options:\n          - update\n          - create\n"
     "        default: update\n      confirm_create:\n        description: 'Nur bei mode=create noetig: zur Bestaetigung "
     "ANLEGEN eintippen'\n        required: false\n        default: ''\n\n# Two concurrent runs would overwrite.\n"
     "concurrency:\n  group: brevo\n"): {"workflow_dispatch"},
    ("on:\n  workflow_call:\n    inputs:\n      env:\n        type: string\n        default: \"dev & * \\\" [x\" # c\n"
     "        note: it's a {plain} value\n    secrets:\n      TOKEN:\n        required: true\n  workflow_dispatch:\n"):
        {"workflow_call", "workflow_dispatch"},
}
# push that may run on a PR branch (or an odd shape around it): None, base branch "main"
PUSH_NONE = [
    "on: push\n", "on: [push, workflow_dispatch]\n", "'on': push\n", "on:\n  push:\n", "on:\n  push: main\n",
    "on:\n  push:\n    paths: [src]\n", "on:\n  push:\n    branches: [main, dev]\n", "on:\n  push:\n    branches: ['main*']\n",
    "on:\n  push:\n    branches:\n      - main\n      - '*'\n", "on:\n  push:\n    branches-ignore: [dev]\n",
    "on:\n  push:\n    branches: [main]\n    branches-ignore: [dev]\n", "on:\n  push:\n    tags: [v1]\n    branches-ignore: [x]\n",
    "on:\n  push:\n    branches: main\n", "on:\n  push:\n    branches:\n    paths: [x]\n", "on:\n  push:\n    foo: bar\n    branches: [main]\n",
    "on:\n  push:\n    - main\n", "on:\n  push:\n  - main\n", "on:\n  push:\n    branches: [mainx]\n",
    "on:\n  push:\n    branches:\n      - main\n        - x\n", "on:\n  push:\n    branches:\n      - main\n     - main\n",
    "on:\n  push:\n    branches: [main]\n  push:\n", "on:\n  workflow_dispatch: x\n  - y\n", "on:\n  - cron: '0 6 * * *'\n",
    "on:\n  schedule:\n  - cron: '0 6 * * *'\n  push:\n  - main\n",
]
NONE_FORMS = [
    "on: [*a]\n", "on: [schedule, *a]\n", "on: &a [x]\n", "on: !!seq [x]\n", "on: >-\n  schedule\n", "on: |\n  schedule\n",
    "on: [schedule,\n  schedule]\n", "on: {schedule: {}}\n", "on:\n  <<: *a\n  schedule:\n", "on: schedule\non: schedule\n",
    "on: [schedule, don't, *a, can't]\n", "on: [schedule, don 't, *a, x']\n", "on: {schedule: don 't, <<: *a, x: y'}\n",
    "on: [schedule, a:'b, *a, c']\n", 'on: [schedule, a "b, *a, c"]\n', "on: [schedule, ' #', x]\nenv: {A: ']'}\n",
    'on:\n  "schedule":\n', "{on: schedule}\n", "<<: *base\non: schedule\n", "on:\n\tschedule:\n", "on: schedule\n---\nname: x\n",
    "on: schedule\n...\n", "---\n---\non: schedule\n", "  x: y\n---\non: schedule\n", "  name: x\non: schedule\n", "---\n  name: x\non: schedule\n",
    '  name: "a\non:\n  schedule:\nx: y"\n  "o\\x6e": [x]\n',  # indented root: a column-0 `on:` inside a quoted scalar
    "%YAML 1.2\n---\non: schedule\n",
    "name: x\n", "", "on:\n", "on: schedule\ntrue: schedule\n", "on: schedule\nON: schedule\n", "on: schedule\nyes: schedule\n",
    'on: schedule\n"o\\x6e": [x]\n', "on: schedule\n? x\n", "on: schedule\n&a x: y\n", "on: schedule\n!!str y: z\n", "on: schedule\n*a : y\n",
    "on: schedule\n[a, b]: y\n", "on:\n  - schedule\n", "on: schedule\n  schedule:\n", "on:\n  schedule: &a x\n", "on:\n  schedule: *a\n",
    "on:\n  schedule:\n    branches: ['a' ,*x]\n", "on:\n  schedule:\n    branches: [ma*in]\n", "on:\n  x: 'a' # c\n",
    "on:\n  x: 'a\\b'\n", "on:\n  x: \"a\\x41\"\n", "on:\n  x: 'a\n  b'\n", "on:\n  x: \"a\n", "on:\n  - cron: '0 6 * * *' # c\n",
    "on:\n  schedule:\n    paths:\n      - '!x'\n", "on:\n  schedule: !!map {}\n", "on:\n  schedule:#x\n", "on: schedule#x\n",
    "\ufeffon: schedule\n", "on: schedule\rname: x\n", "on: schedule\u2028name: x\n", "on: schedule\x85x: y\n", " on: schedule\n",
    "on : schedule\n", "on: [schedule]x\n", "on: [schedule,]\n", "on: []\n",
    # an opaque dispatch body ends at its event's indent; that line and later events stay strict
    "on:\n  workflow_dispatch:\n    inputs: {a: [\n  push: x]}\n", "on:\n  workflow_dispatch:\n    inputs:\n      a: 'x\n  y'\n",
    "on:\n  workflow_dispatch:\n    inputs:\n      a: b\n  schedule: *a\n", "on:\n  workflow_dispatch: &a\n    inputs:\n",
    "on:\n  schedule:\n    inputs:\n      a: 'all * hosts'\n",
    # a scalar or flow collection opened in the body would reach past a column-0 line
    "on:\n  workflow_dispatch:\n    inputs:\n      a:\n        description: 'x\nname: y'\n  push:\njobs:\n  b:\n    runs-on: x\n",
    "on:\n  workflow_dispatch:\n    inputs: [a,\nname: y]\n  push:\njobs:\n  b:\n    runs-on: x\n",
    'on:\n  workflow_call:\n    inputs:\n      a:\n        description: "x\nname: y"\n  "pull\\x5frequest":\njobs: {}\n',
    "on:\n  workflow_dispatch:\n    inputs:\n      a: |\n        x\n", "on:\n  workflow_dispatch:\n    inputs: &x\n      a: b\n",
    "on:\n  workflow_dispatch:\n    <<: *x\n", "on:\n  workflow_dispatch:\n    inputs: {a: b}\n", "on:\n  workflow_dispatch:\n    inputs:\n      a: [x, 'y]\n",
    "on:\n  workflow_dispatch:\n    inputs:\n      a: 'x' y\n", "on:\n  workflow_dispatch:\n    inputs:\n      a: \"x\\\n",
    "on:\n  workflow_dispatch:\n    ? a\n", "on:\n  workflow_dispatch:\n    'a': b\n",
]
REFUSE_FORMS = ["on: pull_request\n", "on: [push, PULL_REQUEST_TARGET]\n", "on: push\n# pull_request is not used\n",
                'on:\n  "pull_request":\n', "name: Pull_Request\non: push\n", "on:\n  pull_request_target:\n"]


# v4.46.1 RED: quoted items in a flow list (`tags: ["v*"]`, `branches: ['main']`, `paths: ["src/**"]`) failed the
# line shapes, so a tag-only release workflow exited 7 although the same list in block form passed.
FLOW_QUOTED = {
    'on:\n  push:\n    tags: ["v*"]\n  workflow_dispatch:\n': {"push", "workflow_dispatch"},
    "on:\n  push:\n    tags: ['v*', 'release-*']\n": {"push"},
    'on:\n  push:\n    tags:\n      - "v*"\n  workflow_dispatch:\n': {"push", "workflow_dispatch"},
    "on:\n  push:\n    tags: [v1, \"v2.*\"]\n    paths: ['src/**', \"docs/*.md\", lib]\n": {"push"},
    'on:\n  push:\n    branches: ["main"]\n': {"push"},
    "on:\n  push:\n    branches: ['main', \"main\"]\n    paths-ignore: ['**.md']\n": {"push"},
    'on:\n  push:\n    branches:\n      - "main"\n    tags: ["v*"]\n': {"push"},
    "on:\n  schedule:\n    - cron: '0 6 * * *'\n  push:\n    tags-ignore: [\"*-rc*\"]\n": {"schedule", "push"},
}
FLOW_QUOTED_NONE = [
    'on:\n  push:\n    branches: ["main", "dev"]\n', "on:\n  push:\n    branches: ['main*']\n",
    'on:\n  push:\n    branches: ["*"]\n', 'on:\n  push:\n    paths: ["src/**"]\n',
    'on:\n  push:\n    tags: ["v*]\n', "on:\n  push:\n    tags: ['v*\"]\n", 'on:\n  push:\n    tags: ["v*" ,*a]\n',
    'on:\n  push:\n    tags: ["v #1"]\n', "on: push\n", "on: [push, workflow_dispatch]\n",
]


def test_check_triggers_reads_quoted_items_in_flow_lists():
    m = _slug_module()
    for text, want in FLOW_QUOTED.items():
        assert m.check_triggers(text, "main") == want, text
    for text in FLOW_QUOTED_NONE:
        assert m.check_triggers(text, "main") is None, text
    for text in ("on: [push, pull_request]\n", "on: pull_request\n", 'on:\n  pull_request:\n    branches: ["main"]\n'):
        assert m.check_triggers(text, "main") == m.PR_TRIGGER, text


def test_check_triggers_accepts_the_simple_forms():
    m = _slug_module()
    for text, want in ACCEPT.items():
        got = m.check_triggers(text, "main")
        assert got == want and got != m.PR_TRIGGER, (text, got)


def test_check_triggers_fails_closed_on_every_other_form():
    m = _slug_module()
    for text in NONE_FORMS + PUSH_NONE:
        assert m.check_triggers(text, "main") is None, text


def test_check_triggers_push_must_name_exactly_the_base_branch():
    m = _slug_module()
    wf = "on:\n  push:\n    branches: [develop]\n"
    assert m.check_triggers(wf, "develop") == {"push"}
    for base in ("main", "", None, "develop2"):
        assert m.check_triggers(wf, base) is None, base


def test_check_triggers_refuses_any_pull_request_mention():
    m = _slug_module()
    for text in REFUSE_FORMS:
        assert m.check_triggers(text, "main") == m.PR_TRIGGER, text


def test_no_pr_ci_push_on_other_branch_than_base_exits_7(tmp_path):
    r, log, _ = nopr(tmp_path, NO_PR, "--max-min", "0.05", base_seq=["develop"])
    assert r.returncode == 7 and not merged(log) and "cannot verify" in r.stdout and "ci.yml" in r.stdout


def test_no_pr_ci_odd_workflow_entries(tmp_path):
    cases = [([{"type": "symlink", "name": "ci.yml"}], "cannot verify"), ([{"type": "dir", "name": "x.YAML"}], "cannot verify"),
             ([{"type": "submodule", "name": "a.yaml"}], "cannot verify"), ([{"type": "file", "name": "CI.YML"}], "pull_request")]
    for i, (entries, why) in enumerate(cases):
        d = tmp_path / f"e{i}"
        d.mkdir()
        wfs = {**NO_PR, "CI.YML": "on: pull_request\n"}
        r, log, _ = nopr(d, wfs, "--max-min", "0.05", extra_state={"workflow_dir": entries})
        assert r.returncode == 7 and not merged(log) and why in r.stdout, (entries, r.stdout)
    d = tmp_path / "ok"
    d.mkdir()
    r, log, _ = nopr(d, NO_PR, extra_state={"workflow_dir": [{"type": "file", "name": "README.md"},
                                                           {"type": "dir", "name": "scripts"}, {"type": "file", "name": "ci.yml"}]})
    assert r.returncode == 0 and merged(log), r.stdout


def test_no_pr_ci_restarts_when_base_sha_moves_before_merge(tmp_path):
    r, log, _ = nopr(tmp_path, NO_PR, extra_state={"base_sha_seq": ["b" * 40, "c" * 40]})
    assert r.returncode == 0 and merged(log), r.stdout
    assert f"?ref={'c' * 40}" in log


def test_no_pr_ci_also_reads_workflows_at_the_base_sha(tmp_path):
    bad = {"base_workflows": {**NO_PR, "evil.yml": "on: pull_request_target\n"}}
    r, log, _ = nopr(tmp_path, NO_PR, "--max-min", "0.05", extra_state=bad)
    assert r.returncode == 7 and not merged(log) and "evil.yml" in r.stdout and "base" in r.stdout
    assert f"?ref={'b' * 40}" in log


def test_no_pr_ci_base_without_workflows_or_clean_merges(tmp_path):
    for i, base in enumerate((None, NO_PR)):
        d = tmp_path / f"b{i}"
        d.mkdir()
        r, log, _ = nopr(d, NO_PR, extra_state={"base_workflows": base})
        assert r.returncode == 0 and merged(log), r.stdout
        assert f"?ref={'b' * 40}" in log


def test_no_pr_ci_unreadable_base_workflow_exits_7(tmp_path):
    r, log, _ = nopr(tmp_path, NO_PR, "--max-min", "0.05", extra_state={"base_workflows": {**NO_PR, "broken.yml": None}})
    assert r.returncode == 7 and not merged(log) and "broken.yml" in r.stdout


def test_no_pr_ci_pull_request_only_in_nested_key_still_refuses(tmp_path):
    wf = {"a.yml": "on:\n  push:\n    branches: [pull_request]\n"}
    r, log, _ = nopr(tmp_path, wf, "--max-min", "0.05")
    assert r.returncode == 7 and not merged(log) and "pull_request" in r.stdout


def test_no_pr_ci_unreadable_workflow_file_exits_7(tmp_path):
    r, log, _ = nopr(tmp_path, {**NO_PR, "broken.yml": None})
    assert r.returncode == 7 and not merged(log) and "broken.yml" in r.stdout


def test_no_pr_ci_unparseable_workflow_exits_7(tmp_path):
    r, log, _ = nopr(tmp_path, {"x.yml": "jobs: {}\n"})
    assert r.returncode == 7 and not merged(log) and "cannot verify" in r.stdout


def test_no_pr_ci_existing_red_run_stays_red(tmp_path):
    r, log, _ = nopr(tmp_path, NO_PR, checks=("FAILURE",))
    assert r.returncode == 4 and not merged(log)


def test_no_pr_ci_existing_pending_run_stays_pending(tmp_path):
    r, log, _ = nopr(tmp_path, NO_PR, "--max-min", "0.05", checks=("PENDING",))
    assert r.returncode == 5 and not merged(log)


def test_no_pr_ci_existing_green_run_merges_without_reading_workflows(tmp_path):
    r, log, sha = nopr(tmp_path, {"pr.yml": "on: pull_request\n"}, checks=("SUCCESS",))
    # the PR-trigger check reads the PR head; only the capacity rule's trigger check reads the base
    assert r.returncode == 0 and merged(log) and f"contents/.github/workflows?ref={sha}" not in log


def test_no_pr_ci_nonzero_suite_or_legacy_status_blocks(tmp_path):
    r, log, _ = nopr(tmp_path, NO_PR, "--max-min", "0.05", extra_state={"workflows": NO_PR, "suites": ["queued"]})
    assert r.returncode == 5 and not merged(log)
    d = tmp_path / "s"
    d.mkdir()
    st = {"state": "pending", "total_count": 1, "statuses": [{"state": "pending"}]}
    r, log, _ = run(d, "--no-pr-ci", "--max-min", "0.05", checks=("NONE",), extra_state={"workflows": NO_PR, "status": st})
    assert r.returncode == 5 and not merged(log)


def test_without_flag_no_runs_stays_pending(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.05", checks=("NONE",), extra_state={"workflows": NO_PR})
    assert r.returncode == 5 and not merged(log) and "contents/.github" not in log


def test_merge_that_triggers_no_workflow_skips_the_capacity_check(tmp_path):
    # a merge into a repo whose workflows are all workflow_dispatch waited ~40 min on the 75 % gate; the
    # capacity rule only covers merges that trigger CI or a deploy.
    r, log, sha = run(tmp_path, busy=(16, 16), extra_state={"workflows": {
        "deploy.yml": "on:\n  workflow_dispatch:\n", "check.yml": "on:\n  workflow_dispatch:\n  schedule:\n    - cron: '0 6 * * *'\n"}})
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log) and log.count("actions/runners") == 0
    assert "triggers no workflow" in r.stdout


def test_push_or_unreadable_trigger_keeps_the_capacity_check(tmp_path):
    for wf in ({"ci.yml": "on:\n  push:\n    branches: [main]\n"}, {"x.yml": "on: [push, pull_request]\n"},
               {"e2e.yml": "on:\n  workflow_run:\n    workflows: [deploy]\n"}):
        d = tmp_path / str(len(list(tmp_path.iterdir())))
        d.mkdir()
        r, log, _ = run(d, busy=(12, 12), extra_state={"workflows": wf})
        assert r.returncode == 0, r.stdout + r.stderr
        assert log.count("actions/runners") == 2, wf


def test_pr_head_adding_a_push_workflow_keeps_the_capacity_check(tmp_path):
    # security review 22.11.: the PR head may add a push workflow that runs on the merge; and an allowlist,
    # not a denylist, decides (an unknown event like `release` keeps the gate).
    base_only = {"deploy.yml": "on:\n  workflow_dispatch:\n"}
    r, log, _ = run(tmp_path, busy=(12, 12), extra_state={
        "base_workflows": base_only, "workflows": {**base_only, "ci.yml": "on:\n  push:\n    branches: [main]\n"}})
    assert r.returncode == 0 and log.count("actions/runners") == 2, r.stdout
    d = tmp_path / "rel"
    d.mkdir()
    r, log, _ = run(d, busy=(12, 12), extra_state={"workflows": {"rel.yml": "on:\n  release:\n"}})
    assert r.returncode == 0 and log.count("actions/runners") == 2, r.stdout


# --- finished phases: the gate evidence is bound to the head (the phase file is gone by then) ---

FAKE_EV = """import os, sys
cwd = os.getcwd()
if 'mwg-' not in cwd:
    sys.exit(3)
if sys.argv[1] == 'id':
    print(open(os.path.join(cwd, 'src', 'code')).read().strip()); sys.exit(0)
code = open(os.path.join(cwd, 'src', 'code')).read().strip()
text = open(sys.argv[2]).read()
sys.exit(1 if 'bad' in text or '@' + code not in text else 0)
"""


def history_repo(tmp_path, commits, prefix="", main_after=None, merge_main_at=None, initial=None):
    """origin main = src/code 'v0'; the PR branch applies `commits` [(message, {path: content|None})]
    in order, paths relative to `prefix`. main_after: files main gets after the branch-off;
    merge_main_at: index after which the PR merges main in."""
    repo, bare = tmp_path / "repo", tmp_path / "origin.git"
    g = lambda *a: subprocess.run([*GIT, *a], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    repo.mkdir()
    g("init", "-q")
    g("remote", "add", "origin", str(bare))

    def put(files):
        for name, content in files.items():
            p = repo / prefix / name
            if content is None:
                p.unlink()
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        g("add", "-A")

    put({"src/code": "v0", "lib/other": "o0", **(initial or {})})
    g("commit", "-q", "-m", "base")
    g("push", "-q", "origin", "HEAD:refs/heads/main")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    if main_after:
        g("checkout", "-q", "-b", "adv")
        put(main_after)
        g("commit", "-q", "-m", "main advances")
        g("push", "-q", "origin", "HEAD:refs/heads/main")
    g("checkout", "-q", "-B", "prbranch", base)
    for i, (msg, files) in enumerate(commits):
        put(files)
        g("commit", "-q", "--allow-empty", "-m", msg)
        if merge_main_at == i:
            g("merge", "-q", "--no-edit", "adv")
    g("push", "-q", "origin", "HEAD:refs/pull/7/head")
    g("checkout", "-q", "main")
    return repo


def run_hist(tmp_path, commits, **kw):
    history_repo(tmp_path, commits, **kw)
    ev = tmp_path / "ev.py"
    ev.write_text(FAKE_EV)
    return run(tmp_path, ev_arg=str(ev))


GATE = ("feat: phase 1", {"src/code": "v1", ".dev/phase-1.md": "- [x] Tests — 3 passed @v1"})
DONE = ("roadmap: complete Phase 1", {".dev/phase-1.md": None, "ROADMAP.md": "- [x] 1",
                                      "docs/gates/phase-1.md": "gate summary"})


def test_finished_phase_with_current_evidence_merges(tmp_path):
    r, log, _ = run_hist(tmp_path, [GATE, DONE])
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log) and "evidence ok" in r.stdout


def test_finished_phase_with_bad_gate_checklist_exits_6(tmp_path):
    bad = ("feat: phase 1", {"src/code": "v1", ".dev/phase-1.md": "- [ ] Tests — bad @v1"})
    r, log, _ = run_hist(tmp_path, [bad, DONE])
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_code_changed_after_finished_gate_exits_6(tmp_path):
    fix = ("fix: review finding", {"src/code": "v2"})
    r, log, _ = run_hist(tmp_path, [GATE, DONE, fix])
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr
    assert "src/code" in r.stdout


def test_change_after_gate_covered_by_dev_check_merges(tmp_path):
    fix = ("fix: review finding", {"src/code": "v2"})
    chk = ("chore: dev check [gate-pass]", {"docs/gates/check-2026-11-26-prbranch.md": "- Diff review: pass @v2"})
    r, log, _ = run_hist(tmp_path, [GATE, DONE, fix, chk])
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log)


def test_stale_dev_check_exits_6(tmp_path):
    fix = ("fix: review finding", {"src/code": "v2"})
    chk = ("chore: dev check [gate-pass]", {"docs/gates/check-2026-11-26-prbranch.md": "- Diff review: pass @v1"})
    r, log, _ = run_hist(tmp_path, [GATE, DONE, fix, chk])
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_main_merged_in_after_finished_gate_is_not_a_change(tmp_path):
    r, log, _ = run_hist(tmp_path, [GATE, DONE], main_after={"lib/other": "o1"}, merge_main_at=1)
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log)


def test_milestone_end_line_in_state_md_is_bookkeeping(tmp_path):
    done = (DONE[0], {**DONE[1], "STATE.md": "Milestone End pending: M1\n"})
    r, log, _ = run_hist(tmp_path, [GATE, done])
    assert r.returncode == 0, r.stdout + r.stderr


# A project may keep a progress table in STATE.md that a test of its own checks against ROADMAP.md: the
# completion commit moves its counters and phase marks after the gate. Only those tokens in table rows.
STATE_ROW = "| 7. Upkeep | 36/39 | Phase 7a [~] · notes |\n"


STATE_HEAD = "# State\n| Milestone | Done | Notes |\n|---|---|---|\n"


def state_after_gate(tmp_path, row, extra="", before=None, after=None):
    gate = (GATE[0], {**GATE[1], "STATE.md": before if before is not None
                      else STATE_HEAD + STATE_ROW + "Constraint: 5/10 slots\n"})
    done = (DONE[0], {**DONE[1], "STATE.md": after if after is not None else STATE_HEAD + row + extra})
    return run_hist(tmp_path, [gate, done])


def test_neighbouring_progress_rows_after_gate_merge(tmp_path):
    rows = lambda a, b: f"{STATE_HEAD}| A | {a}/5 | |\n| A | {b}/5 | |\n"
    r, log, _ = state_after_gate(tmp_path, "", before=rows(1, 2), after=rows(2, 3))
    assert r.returncode == 0, r.stdout + r.stderr


def test_progress_row_in_a_code_fence_after_gate_exits_6(tmp_path):
    fenced = lambda n: f"# State\n```\n| Sync | {n}/5 |\n```\n"
    r, log, _ = state_after_gate(tmp_path, "", before=fenced(1), after=fenced(2))
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_link_path_in_a_progress_row_after_gate_exits_6(tmp_path):
    link = lambda p: f"{STATE_HEAD}| A | 1/5 | [Read](docs/1/{p}.md) |\n"
    r, log, _ = state_after_gate(tmp_path, "", before=link(2), after=link(3))
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_state_md_deleted_after_gate_exits_6(tmp_path):
    gate = (GATE[0], {**GATE[1], "STATE.md": "Milestone End pending: M1\n"})
    done = (DONE[0], {**DONE[1], "STATE.md": None})
    r, log, _ = run_hist(tmp_path, [gate, done])
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_state_md_line_endings_changed_after_gate_exits_6(tmp_path):
    text = STATE_HEAD + STATE_ROW
    r, log, _ = state_after_gate(tmp_path, "", before=text, after=text.replace("\n", "\r\n"))
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_progress_counter_in_state_md_table_after_gate_merges(tmp_path):
    r, log, _ = state_after_gate(tmp_path, "| 7. Upkeep | 37/39 | Phase 7a [x] · notes |\n",
                                 "Constraint: 5/10 slots\nMilestone End pending: M1\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log)


def test_milestone_line_without_final_newline_after_gate_merges(tmp_path):
    r, log, _ = state_after_gate(tmp_path, STATE_ROW, "Constraint: 5/10 slots\nMilestone End pending: M1")
    assert r.returncode == 0, r.stdout + r.stderr


def test_progress_row_with_other_text_changed_after_gate_exits_6(tmp_path):
    r, log, _ = state_after_gate(tmp_path, "| 7. Upkeep | 37/39 | Phase 7a [x] · new claim |\n",
                                 "Constraint: 5/10 slots\n")
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr
    assert "STATE.md" in r.stdout


def test_new_state_md_table_row_after_gate_exits_6(tmp_path):
    r, log, _ = state_after_gate(tmp_path, STATE_ROW + "| 8. New | 0/1 | |\n", "Constraint: 5/10 slots\n")
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_counter_outside_a_state_md_table_after_gate_exits_6(tmp_path):
    r, log, _ = state_after_gate(tmp_path, STATE_ROW, "Constraint: 6/10 slots\n")
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_quality_register_after_gate_is_bookkeeping(tmp_path):
    # Milestone End or a later triage writes docs/quality/ after the phase's gate: no code change.
    reg = ("roadmap: milestone end", {"docs/quality/register.jsonl": '{"id": "1-1"}\n',
                                      "docs/quality/.gitattributes": "register.jsonl merge=union\n"})
    r, log, _ = run_hist(tmp_path, [GATE, DONE, reg])
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log)


def test_finished_phase_under_roadmap_prefix_is_checked(tmp_path):
    fix = ("fix: review finding", {"src/code": "v2"})
    r, log, _ = run_hist(tmp_path, [GATE, DONE, fix], prefix="apps/web")
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_change_after_gate_covered_by_ci_repair_checklist_merges(tmp_path):
    rep = ("fix: ci repair", {"src/code": "v2", "docs/gates/phase-1.md":
                              "gate summary\n## Quality Gate — Phase 1: X (CI repair)\n- [x] Fix review — ok @v2"})
    r, log, _ = run_hist(tmp_path, [GATE, DONE, rep])
    assert r.returncode == 0, r.stdout + r.stderr


def test_bad_ci_repair_checklist_exits_6(tmp_path):
    rep = ("fix: ci repair", {"src/code": "v2", "docs/gates/phase-1.md":
                              "gate summary\n## Quality Gate — Phase 1: X (CI repair)\n- [x] Fix review — ok @v1"})
    r, log, _ = run_hist(tmp_path, [GATE, DONE, rep])
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


# Findings from a downstream project: renamed phase files, rules newer than the gate, all failures shown.
def test_renamed_phase_stub_is_not_a_gate_point(tmp_path):
    stub = ("roadmap: claim phase 1", {".dev/phase-1.md": "Position: phase 1, step 4a\n"})
    split = ("roadmap: split phase 1", {".dev/phase-1.md": None, ".dev/phase-1.1.md": "Position: phase 1.1, step 4a\n"})
    gate = ("feat: phase 1.1", {"src/code": "v1", ".dev/phase-1.1.md": "- [x] Tests — 3 passed @v1"})
    done = ("roadmap: complete Phase 1.1", {".dev/phase-1.1.md": None, "docs/gates/phase-1.1.md": "gate summary"})
    r, log, _ = run_hist(tmp_path, [stub, split, gate, done])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "without a gate checklist" in r.stdout and merged(log)


AS_OF_EV = FAKE_EV.replace("sys.exit(1 if 'bad' in text", "import re\nok = '--as-of' in sys.argv and re.fullmatch(r'\\d{4}-\\d{2}-\\d{2}', sys.argv[sys.argv.index('--as-of') + 1])\nsys.exit(1 if not ok or 'bad' in text")


def test_gate_point_is_checked_with_the_rules_of_its_date(tmp_path):
    history_repo(tmp_path, [GATE, DONE])
    ev = tmp_path / "ev.py"
    ev.write_text(AS_OF_EV)
    r, log, _ = run(tmp_path, ev_arg=str(ev))
    assert r.returncode == 0, r.stdout + r.stderr
    assert merged(log)


def test_every_failing_evidence_point_is_reported(tmp_path):
    bad1 = ("feat: phase 1", {"src/code": "v1", ".dev/phase-1.md": "- [ ] Tests — bad @v1"})
    done1 = ("roadmap: complete Phase 1", {".dev/phase-1.md": None, "docs/gates/phase-1.md": "s"})
    bad2 = ("feat: phase 2", {".dev/phase-2.md": "- [ ] Tests — bad @v1"})
    done2 = ("roadmap: complete Phase 2", {".dev/phase-2.md": None, "docs/gates/phase-2.md": "s"})
    r, log, _ = run_hist(tmp_path, [bad1, done1, bad2, done2])
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr
    assert "phase-1.md" in r.stdout and "phase-2.md" in r.stdout and "2 of 2 evidence points failed" in r.stdout


def test_no_capacity_config_skips_the_capacity_check(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    r, log, _ = run(tmp_path, busy=(16,), extra_state={"queue": "5"}, extra_env={"DEV_CI_CONFIG": "", "HOME": str(home)})
    assert r.returncode == 0 and merged(log), r.stdout
    assert "no capacity config" in r.stdout and "actions/runners" not in log and "CI_QUEUE" not in log


def test_incomplete_capacity_config_refuses(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"queueVar": "CI_QUEUE"}')
    r, log, _ = run(tmp_path, "--ci-config", str(bad))
    assert r.returncode == 2 and not merged(log)


GREEN_RUN = {"name": "deploy-dev", "event": "push", "status": "completed", "conclusion": "success"}


def test_follow_deploy_green(tmp_path):
    runs = [[], [{**GREEN_RUN, "status": "in_progress", "conclusion": None}], [GREEN_RUN]]
    r, log, sha = run(tmp_path, "--follow-deploy", "--deploy-settle", "0.1", extra_state={"runs_seq": runs})
    assert r.returncode == 0 and merged(log), r.stdout
    assert f"actions/runs?head_sha={sha}" in log and "deploy green" in r.stdout


def test_follow_deploy_red_exits_8(tmp_path):
    red = [GREEN_RUN, {"name": "e2e-dev", "event": "workflow_run", "status": "completed", "conclusion": "failure"}]
    r, log, _ = run(tmp_path, "--follow-deploy", "--deploy-settle", "0.1", extra_state={"runs_seq": [red]})
    assert r.returncode == 8 and merged(log) and "e2e-dev" in r.stdout


def test_follow_deploy_a_run_cancelled_for_a_newer_one_is_superseded_not_red(tmp_path):
    # main's concurrency group keeps one pending run: a newer push replaces it (cancelled), its run covers this merge
    cancelled = [{"event": "push", "status": "completed", "conclusion": "cancelled", "name": "ci", "workflow_id": 1,
                  "head_branch": "main", "run_number": 5}]
    newer = [{"event": "push", "head_branch": "main", "run_number": 6, "head_sha": "c" * 40, "status": "in_progress"}]
    green = [{"event": "push", "status": "completed", "conclusion": "success", "name": "ci", "workflow_id": 1,
              "head_branch": "main", "run_number": 6}]
    r, log, _ = run(tmp_path, "--follow-deploy", "--deploy-settle", "0.05",
                    extra_state={"runs_seq": [cancelled, green], "wf_runs": newer})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "superseded" in r.stdout and "actions/workflows/1/runs" in log
    assert f"head_sha={'c' * 40}" in log  # it follows the newer run, which holds this merge too
    r, log, _ = run(tmp_path, "--follow-deploy", "--deploy-settle", "0.05",
                    extra_state={"runs_seq": [cancelled], "wf_runs": []})
    assert r.returncode == 8, r.stdout + r.stderr


def test_follow_deploy_ignores_manual_runs_and_reports_no_deploy(tmp_path):
    manual = [{"name": "dry-run", "event": "workflow_dispatch", "status": "completed", "conclusion": "failure"}]
    r, log, _ = run(tmp_path, "--follow-deploy", "--deploy-settle", "0.05", extra_state={"runs_seq": [manual]})
    assert r.returncode == 0 and "no deploy run" in r.stdout


def test_follow_deploy_all_skipped_says_nothing_deployed(tmp_path):
    # Review 2026-12-08: every deploy run skipped (its job's `if:` false) deployed nothing; exit 0 as before, but
    # never reported as "deploy green".
    skipped = [{**GREEN_RUN, "conclusion": "skipped"}]
    r, log, _ = run(tmp_path, "--follow-deploy", "--deploy-settle", "0.05", extra_state={"runs_seq": [skipped]})
    assert r.returncode == 0 and merged(log), r.stdout
    assert "every deploy run skipped" in r.stdout and "deploy green" not in r.stdout, r.stdout


def test_follow_deploy_timeout_exits_9(tmp_path):
    open_run = [{**GREEN_RUN, "status": "in_progress", "conclusion": None}]
    r, log, _ = run(tmp_path, "--follow-deploy", "--deploy-max-min", "0.005", extra_state={"runs_seq": [open_run]})
    assert r.returncode == 9 and merged(log)


def test_follow_deploy_waits_for_a_chained_run(tmp_path):
    chained = {"name": "e2e-dev", "event": "workflow_run", "status": "completed", "conclusion": "failure"}
    r, log, _ = run(tmp_path, "--follow-deploy", "--deploy-settle", "0.3",
                    extra_state={"runs_seq": [[GREEN_RUN], [GREEN_RUN], [GREEN_RUN, chained]]})
    assert r.returncode == 8, r.stdout


# Review of the /dev integration: a main merge's first parent is the PR side; the deleting commit's own code.
def test_code_changed_after_gate_then_main_merged_in_exits_6(tmp_path):
    fix = ("fix: after the gate", {"src/code": "v2"})
    r, log, _ = run_hist(tmp_path, [GATE, DONE, fix], main_after={"lib/other": "o1"}, merge_main_at=2)
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr
    assert "src/code" in r.stdout


def test_code_in_the_commit_deleting_the_phase_file_exits_6(tmp_path):
    done = (DONE[0], {**DONE[1], "src/code": "v2"})
    r, log, _ = run_hist(tmp_path, [GATE, done])
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr
    assert "src/code" in r.stdout


def test_explicit_missing_ci_config_refuses(tmp_path):
    r, log, _ = run(tmp_path, "--ci-config", str(tmp_path / "missing.json"))
    assert r.returncode == 2 and not merged(log), r.stdout
    d = tmp_path / "env"
    d.mkdir()
    r, log, _ = run(d, extra_env={"DEV_CI_CONFIG": str(d / "missing.json")})
    assert r.returncode == 2 and not merged(log), r.stdout


def _parser_defaults():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mwg_defaults", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build_parser().parse_args(["--repo", ".", "--pr", "1", "--follow-deploy"])


def test_default_limits_fit_one_background_run():
    # OpenBot 2026-12-06: a background Bash run ends after at most 2 h; the old defaults (120 + 90 min) did not
    # fit, so a lead's merge watcher was killed before the deploy ended.
    a = _parser_defaults()
    assert a.max_min + a.deploy_max_min + a.poll / 60 <= 115


def test_pending_ci_says_what_it_waits_for(tmp_path):
    # A lead saw no line for ~15 min while the helper waited; every wait names its reason.
    r, log, _ = run(tmp_path, checks=("PENDING", "PENDING", "SUCCESS"))
    assert r.returncode == 0, r.stderr
    assert "waiting: CI pending on" in r.stdout
    assert r.stdout.count("waiting: CI pending on") == 1  # once per reason, not every poll


def test_repo_slug_gets_a_clear_message(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT), "--repo", "acme/shop", "--pr", "7"], capture_output=True,
                       text=True, timeout=30, cwd=tmp_path)
    assert r.returncode == 2
    assert "local checkout path" in r.stdout + r.stderr and "acme/shop" in r.stdout + r.stderr


# --- required checks (branch protection / rulesets): only they block --------------------------------

ACTIONS = 15368


def _run(name, status="completed", conclusion="success", app=ACTIONS):
    return {"name": name, "status": status, "conclusion": conclusion if status == "completed" else None,
            "app": {"id": app, "slug": "github-actions" if app == ACTIONS else "other"}}


def _protection(*checks, contexts=None):
    """Classic branch protection as GET repos/O/R/branches/<b> shows it; checks: (context, app_id)."""
    return {"name": "main", "protected": True, "protection": {"enabled": True, "required_status_checks": {
        "enforcement_level": "non_admins", "contexts": contexts if contexts is not None else [c for c, _ in checks],
        "checks": [{"context": c, "app_id": a} for c, a in checks]}}}


# The PR of the real case: three required checks green, an optional job on a self-hosted runner that never
# starts (queued for ever), and three empty app suites.
REQUIRED = _protection(("rust-tests", ACTIONS), ("frontend-check", None), ("changes", ACTIONS))
GREEN_REQUIRED = [_run("changes"), _run("frontend-check"), _run("rust-tests"),
                  _run("webview2-e2e (generic)"), _run("webview2-e2e (myopia-kids)")]
APP_SUITES = [_suite("completed", "github-actions", 5), _suite("queued", "github-actions", 1),
              _suite("queued", "claude", 0, age_min=1), _suite("queued", "sentry", 0, age_min=1),
              _suite("queued", "cursor", 0, age_min=1)]


def test_required_green_merges_while_an_optional_check_stays_queued(tmp_path):
    checks = (GREEN_REQUIRED + [_run("rust-tests-windows", status="queued")],)
    r, log, sha = run(tmp_path, checks=checks, extra_state={"branch": REQUIRED, "rules": [], "suites": APP_SUITES})
    assert r.returncode == 0, r.stdout
    assert f"MERGED {sha}" in log
    assert "required checks on main (branch protection): changes, frontend-check, rust-tests" in r.stdout
    assert "optional checks not finished (not waited for): rust-tests-windows (queued)" in r.stdout


def test_failed_optional_check_is_reported_but_does_not_block(tmp_path):
    checks = (GREEN_REQUIRED + [_run("rust-tests-windows", conclusion="cancelled"),
                                _run("lint-extra", conclusion="failure")],)
    r, log, _ = run(tmp_path, checks=checks, extra_state={"branch": REQUIRED, "rules": []})
    assert r.returncode == 0 and merged(log), r.stdout
    assert "optional checks failed (not required, do not block): lint-extra (failure), rust-tests-windows (cancelled)" in r.stdout


def test_failed_required_check_exits_4_and_names_it(tmp_path):
    checks = ([_run("changes"), _run("frontend-check"), _run("rust-tests", conclusion="failure"),
               _run("rust-tests-windows", status="queued")],)
    r, log, _ = run(tmp_path, checks=checks, extra_state={"branch": REQUIRED, "rules": []})
    assert r.returncode == 4 and not merged(log)
    assert "required check failed: rust-tests (failure)" in r.stdout


def test_required_check_not_reported_yet_or_running_is_pending(tmp_path):
    for i, runs in enumerate(([_run("changes"), _run("frontend-check")],  # rust-tests has no run yet
                              [_run("changes"), _run("frontend-check"), _run("rust-tests", status="in_progress")],
                              [_run("changes"), _run("frontend-check"), _run("rust-tests", conclusion="stale")])):
        r, log, _ = run(tmp_path / str(i), "--max-min", "0.02", checks=(runs,),
                        extra_state={"branch": REQUIRED, "rules": []})
        assert r.returncode == 5 and not merged(log), (i, r.stdout)
        assert "waiting: CI pending" in r.stdout and "rust-tests" in r.stdout


def test_required_check_from_another_app_does_not_count(tmp_path):
    # rust-tests must come from GitHub Actions (app_id); the same name from another app is no proof
    runs = [_run("changes"), _run("frontend-check"), _run("rust-tests", app=999)]
    r, log, _ = run(tmp_path, "--max-min", "0.02", checks=(runs,), extra_state={"branch": REQUIRED, "rules": []})
    assert r.returncode == 5 and not merged(log)
    # frontend-check has no app (any source): a legacy status with that context satisfies it
    runs = [_run("changes"), _run("rust-tests")]
    status = {"state": "success", "total_count": 1, "statuses": [{"context": "frontend-check", "state": "success"}]}
    r, log, _ = run(tmp_path / "s", checks=(runs,), extra_state={"branch": REQUIRED, "rules": [], "status": status})
    assert r.returncode == 0 and merged(log), r.stdout


def test_every_run_of_a_required_name_must_pass(tmp_path):
    runs = GREEN_REQUIRED + [_run("rust-tests", conclusion="failure")]
    r, log, _ = run(tmp_path, checks=(runs,), extra_state={"branch": REQUIRED, "rules": []})
    assert r.returncode == 4 and not merged(log)


def test_optional_legacy_status_failure_does_not_block(tmp_path):
    status = {"state": "failure", "total_count": 1, "statuses": [{"context": "vercel", "state": "failure"}]}
    r, log, _ = run(tmp_path, checks=(GREEN_REQUIRED,), extra_state={"branch": REQUIRED, "rules": [], "status": status})
    assert r.returncode == 0 and merged(log), r.stdout
    assert "vercel (failure)" in r.stdout


def test_ruleset_required_checks_count_too(tmp_path):
    rules = [{"type": "pull_request", "parameters": {}},
             {"type": "required_status_checks", "ruleset_id": 1, "parameters": {
                 "strict_required_status_checks_policy": False,
                 "required_status_checks": [{"context": "e2e", "integration_id": ACTIONS}]}}]
    unprotected = {"name": "main", "protected": False, "protection": {"enabled": False, "required_status_checks": {
        "enforcement_level": "off", "contexts": [], "checks": []}}}
    r, log, _ = run(tmp_path, "--max-min", "0.02", checks=([_run("e2e", status="queued"), _run("lint")],),
                    extra_state={"branch": unprotected, "rules": rules})
    assert r.returncode == 5 and not merged(log)
    assert "required checks on main (ruleset): e2e" in r.stdout
    r, log, _ = run(tmp_path / "g", checks=([_run("e2e"), _run("lint", status="queued")],),
                    extra_state={"branch": unprotected, "rules": rules})
    assert r.returncode == 0 and merged(log), r.stdout
    # both sources together
    r, log, _ = run(tmp_path / "b", "--max-min", "0.02", checks=(GREEN_REQUIRED,),
                    extra_state={"branch": REQUIRED, "rules": rules})
    assert r.returncode == 5 and not merged(log)


def test_unknown_or_no_required_checks_wait_for_every_check(tmp_path):
    optional_queued = (GREEN_REQUIRED + [_run("rust-tests-windows", status="queued")],)
    no_checks = {"name": "main", "protected": True, "protection": {"enabled": True, "required_status_checks": {
        "enforcement_level": "off", "contexts": [], "checks": []}}}
    hidden = {"name": "main", "protected": True}  # a token without the right to see the protection details
    cases = {"no-branch-read": {"rules": []}, "branch-500": {"branch": None, "rules": []},
             "rules-404": {"branch": REQUIRED}, "rules-500": {"branch": REQUIRED, "rules": None},
             "branch-403": {"branch": REQUIRED, "rules": [], "err403": "/branches/"},
             "hidden": {"branch": hidden, "rules": []}, "none-required": {"branch": no_checks, "rules": []}}
    for name, state in cases.items():
        r, log, _ = run(tmp_path / name, "--max-min", "0.02", checks=optional_queued, extra_state=state)
        assert r.returncode == 5 and not merged(log), (name, r.stdout)
        assert "-> every check counts" in r.stdout, (name, r.stdout)
    # and a failed optional check stays red there, as before
    r, log, _ = run(tmp_path / "red", checks=(GREEN_REQUIRED + [_run("rust-tests-windows", conclusion="cancelled")],),
                    extra_state={"branch": no_checks, "rules": []})
    assert r.returncode == 4 and not merged(log)


def test_required_checks_are_read_for_the_prs_base_branch(tmp_path):
    r, log, _ = run(tmp_path, checks=(GREEN_REQUIRED,), base_seq=["development"],
                    extra_state={"branch": REQUIRED, "rules": []})
    # (the fixture has no development branch to fetch for the evidence check; CI is what counts here)
    assert "required checks on development (branch protection)" in r.stdout and "CI green" in r.stdout, r.stdout
    assert "/branches/development" in log and "/rules/branches/development" in log


def test_docs_only_pr_with_skipped_required_jobs_merges_without_the_suite_grace(tmp_path):
    # The second real case: `changes` green, the path-filtered jobs skipped (GitHub counts a skipped job as
    # success for a required check), three empty app suites one minute old. Without required checks the
    # helper waited the 10-minute grace for those suites; with them the suites do not matter.
    runs = [_run("changes"), _run("rust-tests", conclusion="skipped"), _run("frontend-check", conclusion="skipped"),
            _run("rust-tests-windows", conclusion="skipped")]
    r, log, _ = run(tmp_path, "--max-min", "0.05", checks=(runs,),
                    extra_state={"branch": REQUIRED, "rules": [], "suites": APP_SUITES})
    assert r.returncode == 0 and merged(log), r.stdout
    assert "check-suites" not in log
    # without required checks the young empty suites still hold it, as before
    r, log, _ = run(tmp_path / "old", "--max-min", "0.02", checks=(runs,), extra_state={"suites": APP_SUITES})
    assert r.returncode == 5 and not merged(log)


def test_every_check_skipped_merges_but_says_so(tmp_path):
    # Review 2026-12-08: without required checks, a head whose every check run was skipped merges as GitHub lets it
    # (a path-filtered docs-only PR), but never silently: ci-watch calls such a SHA `none`, never green.
    runs = [_run("rust-tests", conclusion="skipped"), _run("frontend-check", conclusion="skipped")]
    r, log, _ = run(tmp_path, checks=(runs,))
    assert r.returncode == 0 and merged(log), r.stdout
    assert "every check run skipped: nothing tested the head" in r.stdout, r.stdout


def test_same_context_required_by_protection_and_ruleset(tmp_path):
    # classic protection binds rust-tests to Actions, a ruleset names it without an app: both are required
    rules = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "rust-tests"}]}}]
    r, log, _ = run(tmp_path, checks=(GREEN_REQUIRED,), extra_state={"branch": REQUIRED, "rules": rules})
    assert r.returncode == 0 and merged(log), r.stdout
    assert "(branch protection + ruleset)" in r.stdout


def test_rules_that_block_on_more_than_status_checks_count_every_check(tmp_path):
    for kind in ("workflows", "code_scanning", "required_deployments", "merge_queue", "something_new"):
        rules = [{"type": kind, "parameters": {}},
                 {"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "changes"}]}}]
        r, log, _ = run(tmp_path / kind, "--max-min", "0.02",
                        checks=(GREEN_REQUIRED + [_run("rust-tests-windows", status="queued")],),
                        extra_state={"branch": REQUIRED, "rules": rules})
        assert r.returncode == 5 and not merged(log), (kind, r.stdout)
        assert f"ruleset rule {kind} may block on more than status checks -> every check counts" in r.stdout
    bad = [{"type": "required_status_checks"}]  # no parameters
    r, log, _ = run(tmp_path / "bad", "--max-min", "0.02", checks=(GREEN_REQUIRED + [_run("x", status="queued")],),
                    extra_state={"branch": REQUIRED, "rules": bad})
    assert r.returncode == 5 and not merged(log) and "every check counts" in r.stdout


def test_contexts_only_protection_and_app_id_minus_one(tmp_path):
    prot = _protection(("changes", -1), contexts=["changes", "frontend-check"])
    r, log, _ = run(tmp_path, checks=([_run("changes", app=999), _run("frontend-check"), _run("x", status="queued")],),
                    extra_state={"branch": prot, "rules": []})
    assert r.returncode == 0 and merged(log), r.stdout
    assert "required checks on main (branch protection): changes, frontend-check" in r.stdout


def test_required_check_bound_to_an_app_but_reported_as_status_counts_every_check(tmp_path):
    prot = _protection(("vercel", 8761))
    ok = {"state": "success", "total_count": 1, "statuses": [{"context": "vercel", "state": "success"}]}
    r, log, _ = run(tmp_path, checks=([_run("build")],), extra_state={"branch": prot, "rules": [], "status": ok})
    assert r.returncode == 0 and merged(log), r.stdout
    assert "reported only as a legacy status -> every check counts" in r.stdout
    r, log, _ = run(tmp_path / "q", "--max-min", "0.02", checks=([_run("build", status="queued")],),
                    extra_state={"branch": prot, "rules": [], "status": ok})
    assert r.returncode == 5 and not merged(log)


def test_required_legacy_status_red_exits_4(tmp_path):
    prot = _protection(("ci/legacy", None))
    red = {"state": "failure", "total_count": 1, "statuses": [{"context": "ci/legacy", "state": "failure"}]}
    r, log, _ = run(tmp_path, checks=([_run("other", status="queued")],), extra_state={"branch": prot, "rules": [], "status": red})
    assert r.returncode == 4 and not merged(log)
    assert "required check failed: ci/legacy (failure)" in r.stdout


def test_merge_refused_for_a_status_check_falls_back_to_every_check(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.1",
                    checks=(GREEN_REQUIRED + [_run("rust-tests-windows", status="queued")],),
                    extra_state={"branch": REQUIRED, "rules": [], "merge_status": 405,
                                 "merge_msg": 'Required status check "e2e" is expected.'})
    assert r.returncode == 5 and not merged(log), r.stdout
    assert "merge refused for a status check" in r.stdout
    assert "a merge was refused for a status check the rules did not show -> every check counts" in r.stdout
    assert log.count("pulls/7/merge") == 1


def test_red_required_check_at_the_pin_recheck_is_not_merged(tmp_path):
    red = [_run("changes"), _run("frontend-check"), _run("rust-tests", conclusion="failure")]
    r, log, _ = run(tmp_path, "--max-min", "0.2", checks=(GREEN_REQUIRED, red),
                    extra_state={"branch": REQUIRED, "rules": []})
    assert r.returncode == 4 and not merged(log), r.stdout


def test_status_is_read_with_100_per_page_in_required_mode(tmp_path):
    r, log, _ = run(tmp_path, checks=(GREEN_REQUIRED,), extra_state={"branch": REQUIRED, "rules": []})
    assert r.returncode == 0 and "/status?per_page=100" in log


# --- a merge refused again for a status check after the fallback to every check ----------------------
# v4.47.2 fell back to "every check counts" after the first refusal; a second refusal ended in exit 1
# ("merge failed"). Every check counts only for checks that were reported: a check GitHub requires but nobody
# reported yet (a workflow started later, an app that reports late) was invisible to it.

def test_second_refusal_waits_for_the_check_github_named_then_merges(tmp_path):
    late = GREEN_REQUIRED + [_run("e2e")]
    r, log, sha = run(tmp_path, "--max-min", "0.2", checks=(GREEN_REQUIRED,) * 4 + (late,),
                      extra_state={"branch": REQUIRED, "rules": [], "merge_requires": ["e2e"]})
    assert r.returncode == 0 and f"MERGED {sha}" in log, r.stdout
    assert log.count("pulls/7/merge") == 2  # the refused one, then the merge once e2e was reported
    assert "merge refused for a status check" in r.stdout
    assert "GitHub requires e2e (named when it refused the merge): not reported yet" in r.stdout


def test_refused_again_while_every_named_check_is_green_exits_10(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.2", checks=(GREEN_REQUIRED + [_run("e2e")],),
                    extra_state={"branch": REQUIRED, "rules": [], "merge_status": 405,
                                 "merge_msg": 'Required status check "e2e" is expected.'})
    assert r.returncode == 10 and not merged(log), r.stdout
    assert log.count("pulls/7/merge") == 3  # the first refusal, one more poll for GitHub to catch up, the last
    assert "one more try after a poll" in r.stdout
    assert 'merge refused again for a status check (Required status check "e2e" is expected.)' in r.stdout
    assert "nothing forced" in r.stdout
    assert "admin" not in log and "bypass" not in log


def test_refused_again_without_a_check_name_exits_10(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.2", checks=(GREEN_REQUIRED,),
                    extra_state={"branch": REQUIRED, "rules": [], "merge_status": 405,
                                 "merge_msg": "2 of 3 required status checks are expected."})
    assert r.returncode == 10 and not merged(log), r.stdout
    assert log.count("pulls/7/merge") == 3


def test_refusal_while_github_catches_up_is_tried_once_more(tmp_path):
    # e2e is reported green, GitHub's view of it lags: refused twice for it, then merged
    msg = 'Required status check "e2e" is expected.'
    r, log, sha = run(tmp_path, "--max-min", "0.2", checks=(GREEN_REQUIRED + [_run("e2e")],),
                      extra_state={"branch": REQUIRED, "rules": [], "merge_refuse_seq": [msg, msg]})
    assert r.returncode == 0 and f"MERGED {sha}" in log, r.stdout
    assert log.count("pulls/7/merge") == 3


def test_second_refusal_naming_a_new_check_waits_for_it(tmp_path):
    r, log, _ = run(tmp_path, "--max-min", "0.08", checks=(GREEN_REQUIRED + [_run("e2e")],),
                    extra_state={"branch": REQUIRED, "rules": [], "merge_refuse_seq": [
                        'Required status check "e2e" is expected.', 'Required status check "lint-x" is expected.']})
    assert r.returncode == 5 and not merged(log), r.stdout
    assert log.count("pulls/7/merge") == 2
    assert "including lint-x" in r.stdout
    assert "GitHub requires lint-x (named when it refused the merge): not reported yet" in r.stdout


def test_check_github_named_must_pass_in_every_check_mode(tmp_path):
    # the named check, once reported, counts like any other: red -> exit 4
    red = GREEN_REQUIRED + [_run("e2e", conclusion="failure")]
    r, log, _ = run(tmp_path, "--max-min", "0.2", checks=(GREEN_REQUIRED, GREEN_REQUIRED, red),
                    extra_state={"branch": REQUIRED, "rules": [], "merge_requires": ["e2e"]})
    assert r.returncode == 4 and not merged(log), r.stdout
    assert log.count("pulls/7/merge") == 1


# --- the helper runs from the checkout it merges for: the default evidence script comes from the base branch ---

BASE_CHECK = {"dev/scripts/check-evidence.py": "import sys\nsys.exit(1 if 'bad' in open(sys.argv[2]).read() else 0)"}
FROM_BASE = "evidence script: from origin/main (default lies inside --repo)"


def test_default_script_inside_repo_is_read_from_the_base_branch(tmp_path):
    r, log, _ = run(tmp_path, self_in_repo=True, base_files=BASE_CHECK, pr_phase="good")
    assert r.returncode == 0, r.stdout + r.stderr
    assert FROM_BASE in r.stdout and merged(log)


def test_base_script_judges_not_the_working_folder_or_the_pr_head(tmp_path):
    # the working folder's copy and the PR head's copy both pass everything; the base's refuses "bad"
    r, log, _ = run(tmp_path, self_in_repo=True, base_files=BASE_CHECK, pr_phase="bad",
                    pr_files={"dev/scripts/check-evidence.py": FAKE_PASS})
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr
    assert FROM_BASE in r.stdout


def test_base_without_the_script_exits_2_with_a_message(tmp_path):
    r, log, _ = run(tmp_path, self_in_repo=True, pr_phase="good")
    assert r.returncode == 2 and not merged(log)
    assert "dev/scripts/check-evidence.py" in r.stdout + r.stderr and "origin/main" in r.stdout + r.stderr


def test_explicit_script_inside_repo_still_refused_when_a_base_copy_exists(tmp_path):
    repo = make_repo(tmp_path, pr_phase="good", base_files=BASE_CHECK)
    r, log, _ = run(tmp_path, self_in_repo=True, ev_arg=str(repo / "dev" / "scripts" / "check-evidence.py"), pr_phase="good",
                    base_files=BASE_CHECK)
    assert r.returncode == 2 and not merged(log)
    assert "must not lie inside --repo" in r.stdout + r.stderr and "from origin" not in r.stdout


def test_sibling_quality_register_comes_from_the_base_too(tmp_path):
    # check-evidence.py loads quality-register.py from its own folder
    files = {"dev/scripts/check-evidence.py": "import sys\nfrom pathlib import Path\n"
             "sys.exit(0 if Path(__file__).with_name('quality-register.py').read_text() == 'REG' else 1)",
             "dev/scripts/quality-register.py": "REG"}
    r, log, _ = run(tmp_path, self_in_repo=True, base_files=files, pr_phase="good")
    assert r.returncode == 0, r.stdout + r.stderr


def test_base_copy_is_removed_afterwards(tmp_path):
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    r, log, _ = run(tmp_path, self_in_repo=True, base_files=BASE_CHECK, pr_phase="good", extra_env={"TMPDIR": str(tmp)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert FROM_BASE in r.stdout and list(tmp.iterdir()) == []


def test_default_script_outside_repo_needs_no_base_copy(tmp_path):
    r, log, _ = run(tmp_path, pr_phase="good")
    assert r.returncode == 0 and "evidence script:" not in r.stdout


# --- A full run left to CI (gate.md, "Local or CI", 2026-12-08): the job the evidence names (`full: CI <job>`)
# must have passed on the head — also when it is not a required check, and a skipped or missing run is no proof.

CI_PHASE = ("## Quality Gate — Phase 1: x\n- [x] Typecheck + lint + tests — 17 passed; full: CI test @abc\n"
            "- [x] Production Build — full: CI Production build @abc\n")
ONLY_LINT = _protection(("lint", ACTIONS))


def test_named_ci_job_red_but_not_required_exits_4(tmp_path):
    checks = ([_run("lint"), _run("test", conclusion="failure"), _run("Production build")],)
    r, log, _ = run(tmp_path, checks=checks, pr_phase=CI_PHASE, extra_state={"branch": ONLY_LINT, "rules": []})
    assert r.returncode == 4 and not merged(log), r.stdout
    assert "full: CI test" in r.stdout and "failure" in r.stdout


def test_named_ci_job_skipped_or_missing_exits_6(tmp_path):
    for i, runs in enumerate(([_run("lint"), _run("test", conclusion="skipped"), _run("Production build")],
                              [_run("lint"), _run("Production build")])):
        d = tmp_path / str(i)
        d.mkdir()
        r, log, _ = run(d, checks=(runs,), pr_phase=CI_PHASE, extra_state={"branch": ONLY_LINT, "rules": []})
        assert r.returncode == 6 and not merged(log), (i, r.stdout)
        assert "full: CI test" in r.stdout, r.stdout


def test_named_ci_job_pending_is_waited_for(tmp_path):
    pending = [_run("lint"), _run("test", status="in_progress"), _run("Production build")]
    done = [_run("lint"), _run("test (ubuntu, 20)"), _run("test (macos, 20)"), _run("Production build")]
    r, log, sha = run(tmp_path, checks=(pending, pending, done), pr_phase=CI_PHASE,
                      extra_state={"branch": ONLY_LINT, "rules": []})
    assert r.returncode == 0 and f"MERGED {sha}" in log, r.stdout


def test_named_ci_job_of_a_finished_phase_counts_too(tmp_path):
    # the completion commit deletes the phase file: its evidence is read on the gate point
    gate = ("feat: phase 1", {"src/code": "v1", ".dev/phase-1.md": CI_PHASE.replace("@abc", "@v1")})
    history_repo(tmp_path, [gate, DONE])
    ev = tmp_path / "ev.py"
    ev.write_text(FAKE_EV)
    r, log, _ = run(tmp_path, ev_arg=str(ev), checks=([_run("lint"), _run("Production build")],),
                    extra_state={"branch": ONLY_LINT, "rules": []})
    assert r.returncode == 6 and not merged(log), r.stdout
    assert "full: CI test" in r.stdout


def test_named_ci_job_not_reported_yet_is_waited_for_once(tmp_path):
    # a job with `needs:` or a run queued on a concurrency group has no check run yet: one miss is no verdict
    early = [_run("lint"), _run("Production build")]
    later = [_run("lint"), _run("test"), _run("Production build")]
    r, log, sha = run(tmp_path, checks=(early, early, later), pr_phase=CI_PHASE,
                      extra_state={"branch": ONLY_LINT, "rules": []})
    assert r.returncode == 0 and f"MERGED {sha}" in log, r.stdout


def test_named_ci_job_of_a_reusable_workflow_matches_its_inner_runs(tmp_path):
    runs = [_run("lint"), _run("test / unit"), _run("test / e2e"), _run("Production build")]
    r, log, sha = run(tmp_path, checks=(runs,), pr_phase=CI_PHASE, extra_state={"branch": ONLY_LINT, "rules": []})
    assert r.returncode == 0 and f"MERGED {sha}" in log, r.stdout


def test_every_named_ci_job_of_a_line_is_collected(tmp_path):
    # review of v4.53.3: the pattern anchored at the line start took only the first `full: CI` of an item
    m = _slug_module()
    f = tmp_path / "phase.md"
    f.write_text("- [x] Typecheck + lint + tests — unit 3 passed; full: CI test; e2e 2 passed; full: CI build @abc\n"
                 "- [x] Production Build — full: CI Production build, 0 warnings @abc\n"
                 "- [x] E2E Tests — 4 passed; full: CI e2e @ merge\n"
                 "- [ ] Other — full: CI open\n- [x] Old — 3 passed; full: CI 1a2b3c4\n")
    m.CI_JOBS.clear()
    m.collect_ci_jobs(str(f))
    assert m.CI_JOBS == {"test", "build", "Production build", "e2e"}


def test_second_named_ci_job_of_a_line_is_waited_for(tmp_path):
    phase = ("## Quality Gate — Phase 1: x\n- [x] Typecheck + lint + tests — unit 3 passed; full: CI test; e2e 2 passed; "
             "full: CI e2e @abc\n")
    runs = [_run("lint"), _run("test")]
    r, log, _ = run(tmp_path, checks=(runs,), pr_phase=phase, extra_state={"branch": ONLY_LINT, "rules": []})
    assert r.returncode == 6 and not merged(log), r.stdout
    assert "full: CI e2e" in r.stdout


# --- a signal (the lead's task stops, a timeout) removes the temporary files and ends with 128 + its number ---

def wait_for(cond, secs=20):
    import time
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.mark.parametrize("sig", ["SIGTERM", "SIGHUP", "SIGINT"])
def test_signal_while_waiting_removes_the_base_copy(tmp_path, sig):
    import signal
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    p, log, _ = run(tmp_path, "--max-min", "5", self_in_repo=True, base_files=BASE_CHECK, pr_phase="good",
                    checks=("PENDING",), extra_env={"TMPDIR": str(tmp)}, spawn=True)
    try:
        assert wait_for(lambda: any(tmp.iterdir()) and "pulls/7" in log.read_text()), "helper did not start waiting"
        p.send_signal(getattr(signal, sig))
        out, err = p.communicate(timeout=20)
    finally:
        p.kill()
    num = getattr(signal, sig).value
    assert p.returncode == 128 + num, (p.returncode, out, err)
    assert list(tmp.iterdir()) == [], list(tmp.iterdir())
    assert f"terminated by {sig}" in out and "Traceback" not in err, out + err
    assert not merged(log.read_text())


def test_sigterm_during_the_evidence_check_removes_worktree_ref_and_temp(tmp_path):
    import signal
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    started = tmp_path / "checker-started"
    ev = tmp_path / "slow-ev.py"
    ev.write_text(f"import time\nopen({str(started)!r}, 'w').close()\ntime.sleep(60)\n")
    p, log, _ = run(tmp_path, "--max-min", "5", ev_arg=str(ev), pr_phase="good", extra_env={"TMPDIR": str(tmp)},
                    spawn=True)
    try:
        assert wait_for(started.exists), "the evidence check did not start"
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=20)
    finally:
        p.kill()
    assert p.returncode == 143, (p.returncode, out, err)
    assert list(tmp.iterdir()) == [], list(tmp.iterdir())
    repo = tmp_path / "repo"
    wts = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True).stdout
    assert wts.count("worktree ") == 1, wts
    refs = subprocess.run(["git", "-C", str(repo), "for-each-ref", "refs/mwg"], capture_output=True, text=True).stdout
    assert refs == "", refs
    assert not merged(log.read_text())


SELF_SIGNAL = """import importlib.util, json, os, signal, subprocess, sys
spec = importlib.util.spec_from_file_location("mwg", os.environ["MWG_REAL"])
m = importlib.util.module_from_spec(spec)
# Every command starts through subprocess.Popen (subprocess.run uses it too). Trigger: "<words>" signals as the first
# command holding them starts; "<words> >> json" at the next json.loads after it, "<words> >> block" at the next
# signal block after it; "<words> !lock" runs that command, locks the worktree it added (an interrupted
# `git worktree add`), then signals; "<words> !slow" starts it in a background subshell 0.5 s late and signals: a
# helper that stops only its direct child leaves that subshell running the command after the helper is gone
spec_ = sys.argv[1]
words, after = (spec_.split(" >> ") + [None])[:2]
lock, slow = words.endswith(" !lock"), words.endswith(" !slow")
words = words.removesuffix(" !lock").removesuffix(" !slow").split()
RealPopen, real_loads, real_mask, armed = subprocess.Popen, json.loads, signal.pthread_sigmask, [False]
quiet = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
class Popen(RealPopen):
    def __init__(self, cmd, *a, **k):
        hit = isinstance(cmd, list) and all(w in " ".join(map(str, cmd)) for w in words) and not armed[0]
        if hit and after:
            armed[0] = True
        elif hit and lock:
            RealPopen(cmd, **quiet).wait()
            RealPopen(["git", "-C", cmd[2], "worktree", "lock", "--reason", "initializing", cmd[-2]], **quiet).wait()
            super().__init__(["true"], *a, **k)
            os.kill(os.getpid(), signal.SIGTERM)
            return
        elif hit and slow:
            cmd = ["sh", "-c", '( sleep 0.5; "$@" >/dev/null 2>&1 ) & wait', "sh", *map(str, cmd)]
            super().__init__(cmd, *a, **k)
            os.kill(os.getpid(), signal.SIGTERM)
            return
        elif hit:
            self._child_created = False  # the signal raises before the child exists
            os.kill(os.getpid(), signal.SIGTERM)
        super().__init__(cmd, *a, **k)
def loads(*a, **k):
    if armed[0] and after == "json":
        armed[0] = None
        os.kill(os.getpid(), signal.SIGTERM)
    return real_loads(*a, **k)
def mask(how, sigs):
    if armed[0] and after == "block" and how == signal.SIG_BLOCK:
        armed[0] = None
        os.kill(os.getpid(), signal.SIGTERM)
    return real_mask(how, sigs)
subprocess.Popen, json.loads, signal.pthread_sigmask = Popen, loads, mask
spec.loader.exec_module(m)
sys.argv = [os.environ["MWG_REAL"]] + sys.argv[2:]
sys.exit(m.main())
"""


def self_signal(tmp_path, at):
    w = tmp_path / "self-signal.py"
    w.write_text(SELF_SIGNAL)
    return w, at


def no_leftovers(tmp_path, tmp):
    assert list(tmp.iterdir()) == [], list(tmp.iterdir())
    repo = tmp_path / "repo"
    refs = subprocess.run(["git", "-C", str(repo), "for-each-ref", "refs/mwg"], capture_output=True, text=True).stdout
    assert refs == "", refs
    wts = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True).stdout
    assert wts.count("worktree ") == 1, wts


def test_sigterm_during_the_evidence_cleanup_still_removes_everything(tmp_path):
    # review of v4.53.2: a signal inside a `finally` cut the rest of that cleanup short
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    r, log, _ = run(tmp_path, ev_script=True, pr_phase="good", extra_env={"TMPDIR": str(tmp)},
                    wrapper=self_signal(tmp_path, "worktree remove"))
    assert r.returncode == 143, r.stdout + r.stderr
    no_leftovers(tmp_path, tmp)
    assert not merged(log)


def test_sigterm_during_the_merge_request_says_to_check_the_pr(tmp_path):
    r, log, _ = run(tmp_path, pr_phase="good", wrapper=self_signal(tmp_path, "PUT pulls/7/merge"))
    assert r.returncode == 143, r.stdout + r.stderr
    assert "merge request was sent" in r.stdout and "check the PR" in r.stdout, r.stdout
    assert "nothing merged" not in r.stdout


def test_an_inherited_ignored_signal_stays_ignored(tmp_path):
    import signal
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    p, log, _ = run(tmp_path, "--max-min", "5", self_in_repo=True, base_files=BASE_CHECK, pr_phase="good",
                    checks=("PENDING",), extra_env={"TMPDIR": str(tmp)}, spawn=True,
                    preexec=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))  # like nohup
    try:
        assert wait_for(lambda: any(tmp.iterdir()) and "pulls/7" in log.read_text())
        p.send_signal(signal.SIGHUP)
        assert not wait_for(lambda: p.poll() is not None, secs=1.5), (p.returncode, p.communicate())
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=20)
    finally:
        p.kill()
    assert p.returncode == 143, (p.returncode, out, err)
    assert list(tmp.iterdir()) == []


def test_sigterm_while_following_the_deploy_says_the_pr_is_merged(tmp_path):
    runs = [[{**GREEN_RUN, "status": "in_progress", "conclusion": None}]]
    r, log, _ = run(tmp_path, "--follow-deploy", "--deploy-settle", "0.1", extra_state={"runs_seq": runs},
                    wrapper=self_signal(tmp_path, "actions/runs?head_sha="))
    assert r.returncode == 143 and merged(log), r.stdout + r.stderr
    assert "the PR is merged (above), only following the deploy stopped" in r.stdout, r.stdout


# --- second review of v4.53.2 ---

def test_sigterm_right_after_the_merge_answer_does_not_say_nothing_merged(tmp_path):
    r, log, _ = run(tmp_path, pr_phase="good", wrapper=self_signal(tmp_path, "PUT pulls/7/merge >> json"))
    assert r.returncode == 143, r.stdout + r.stderr
    assert "nothing merged" not in r.stdout and "check the PR" in r.stdout, r.stdout


def test_sigterm_after_an_interrupted_worktree_add_removes_the_locked_worktree(tmp_path):
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    r, log, _ = run(tmp_path, ev_script=True, pr_phase="good", extra_env={"TMPDIR": str(tmp)},
                    wrapper=self_signal(tmp_path, "worktree add !lock"))
    assert r.returncode == 143, r.stdout + r.stderr
    no_leftovers(tmp_path, tmp)


def test_sigterm_while_reading_the_base_script_removes_its_ref(tmp_path):
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    r, log, _ = run(tmp_path, self_in_repo=True, base_files=BASE_CHECK, pr_phase="good", extra_env={"TMPDIR": str(tmp)},
                    wrapper=self_signal(tmp_path, "show mwg/base"))
    assert r.returncode == 143, r.stdout + r.stderr
    no_leftovers(tmp_path, tmp)


def test_base_script_missing_leaves_no_ref(tmp_path):
    r, log, _ = run(tmp_path, self_in_repo=True, pr_phase="good")
    assert r.returncode == 2
    refs = subprocess.run(["git", "-C", str(tmp_path / "repo"), "for-each-ref", "refs/mwg"], capture_output=True,
                          text=True).stdout
    assert refs == "", refs


def test_closed_stdout_still_exits_with_the_signal_code(tmp_path):
    import signal
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    p, log, _ = run(tmp_path, "--max-min", "5", self_in_repo=True, base_files=BASE_CHECK, pr_phase="good",
                    checks=("PENDING",), extra_env={"TMPDIR": str(tmp)}, spawn=True)
    try:
        assert wait_for(lambda: any(tmp.iterdir()) and "pulls/7" in log.read_text())
        p.stdout.close()
        p.send_signal(signal.SIGHUP)
        p.wait(timeout=20)
    finally:
        p.kill()
    assert p.returncode == 129, (p.returncode, p.stderr.read())
    assert list(tmp.iterdir()) == []


# --- review of the second-review fixes ---

def test_sigterm_during_a_running_worktree_add_leaves_nothing(tmp_path):
    # git checks out in a child of its own: a signal must not leave it writing into the removed temp folder
    import time
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    r, log, _ = run(tmp_path, ev_script=True, pr_phase="good", extra_env={"TMPDIR": str(tmp)},
                    wrapper=self_signal(tmp_path, "worktree add !slow"))
    time.sleep(1.5)  # a command left running would have finished by now
    assert r.returncode == 143, r.stdout + r.stderr
    no_leftovers(tmp_path, tmp)
    assert not merged(log)


def test_sigterm_during_a_running_gate_point_worktree_add_leaves_nothing(tmp_path):
    import time
    history_repo(tmp_path, [GATE, DONE])
    ev = tmp_path / "ev.py"
    ev.write_text(FAKE_EV)
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    r, log, _ = run(tmp_path, ev_arg=str(ev), extra_env={"TMPDIR": str(tmp)},
                    wrapper=self_signal(tmp_path, "worktree add at- !slow"))
    time.sleep(1.5)
    assert r.returncode == 143, r.stdout + r.stderr
    no_leftovers(tmp_path, tmp)
    assert not merged(log)


@pytest.mark.parametrize("at", ["ev.py check >> block", "show mwg/base >> block", "PUT pulls/7/merge >> block"])
def test_sigterm_as_a_cleanup_starts_still_removes_everything(tmp_path, at):
    # the signal lands in a `finally` before its cleanup blocks the stop signals
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    self_in_repo = "ev.py" not in at
    r, log, _ = run(tmp_path, self_in_repo=self_in_repo, base_files=BASE_CHECK if self_in_repo else None,
                    ev_script=not self_in_repo, pr_phase="good", extra_env={"TMPDIR": str(tmp)},
                    wrapper=self_signal(tmp_path, at))
    assert r.returncode == 143, r.stdout + r.stderr
    no_leftovers(tmp_path, tmp)


def test_sigterm_during_the_checker_stops_its_children_and_removes_its_temp(tmp_path):
    # the real checker makes a temp dir and runs git: neither may outlive a stopped helper
    import signal
    import time
    tmp = tmp_path / "tmpdir"
    tmp.mkdir()
    started, late = tmp_path / "checker-started", tmp_path / "late-write"
    ev = tmp_path / "temp-ev.py"
    ev.write_text("import subprocess, tempfile, time\n"
                  "tempfile.mkdtemp()\n"
                  f"subprocess.Popen(['sh', '-c', 'sleep 1.5; touch {late}'])\n"
                  f"open({str(started)!r}, 'w').close()\n"
                  "time.sleep(60)\n")
    p, log, _ = run(tmp_path, "--max-min", "5", ev_arg=str(ev), pr_phase="good", extra_env={"TMPDIR": str(tmp)},
                    spawn=True)
    try:
        assert wait_for(started.exists), "the checker did not start"
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=20)
    finally:
        p.kill()
    time.sleep(2.5)  # the checker's child would have written by now
    assert p.returncode == 143, out + err
    assert not late.exists()
    no_leftovers(tmp_path, tmp)


def test_the_worktree_checkout_does_not_inherit_blocked_stop_signals(tmp_path):
    # a hook or filter of a long checkout must stay stoppable: a stopper may escalate to SIGKILL
    repo = make_repo(tmp_path, pr_phase="good")
    seen = tmp_path / "hook-mask"
    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(f"#!{sys.executable}\nimport signal\n"
                    f"open({str(seen)!r}, 'a').write(str(signal.SIGTERM in signal.pthread_sigmask(signal.SIG_BLOCK, [])))\n")
    hook.chmod(0o755)
    r, log, _ = run(tmp_path, ev_script=True, pr_phase="good")
    assert r.returncode == 0, r.stdout + r.stderr
    assert seen.read_text() == "False", seen.read_text()


def test_unrelated_fraction_in_progress_notes_exits_6(tmp_path):
    text = STATE_HEAD + "| A | 1/5 | Limit 2/3 |\n"
    r, log, _ = state_after_gate(tmp_path, "", before=text, after=text.replace("2/3", "1/3"))
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_unrelated_table_after_gate_exits_6(tmp_path):
    text = "| Policy | Quota |\n|---|---|\n| A | 1/5 |\n"
    r, log, _ = state_after_gate(tmp_path, "", before=text, after=text.replace("1/5", "2/5"))
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr


def test_progress_in_localized_table_after_gate_merges(tmp_path):
    text = "| Milestone | Fortschritt | Status |\n|---|---|---|\n| A | 36/39 | **17a [x]** |\n"
    r, log, _ = state_after_gate(tmp_path, "", before=text, after=text.replace("36/39", "37/39"))
    assert r.returncode == 0 and merged(log), r.stdout + r.stderr


@pytest.mark.parametrize("text,allowed", [
    (STATE_HEAD + "| A | 1/5 | 3.13.1 [!] Python |\n", False),
    (STATE_HEAD + "| A | 1/5 | Phase 7a [!] · see `build` |\n", True),
    (STATE_HEAD + "A | 1/5 |\n", True),
    ("~~~\n    ~~~\nMilestone End pending: [!]\n~~~\n", False),
    ("- ~~~\n  Milestone End pending: [!]\n  ~~~\n", False),
    ("~~~\nexample\n~~~\t\nMilestone End pending: [!]\n", True),
    (STATE_HEAD + "| A | 1/5 | Python 3.13 [!] |\n", False),
    (STATE_HEAD + "| A | 1/5 | `Phase 7a [!]` |\n", False),
    (STATE_HEAD.replace("Notes", "Phase") + "| A | 1/5 | Phase 7a [!] |\n", False),
    ("\n    Milestone End pending: [!]\n", False),
    ("~~~\nMilestone End pending: [!]", False),
    ("Milestone | Done | Notes\n---|---|---\nA | 1/5 | ok\n", True),
    (STATE_HEAD + "| A | 1/5 ||\n", True),
    ((STATE_HEAD + STATE_ROW).replace("\n", "\r\n"), True),
])
def test_state_review_cases(tmp_path, text, allowed):
    after = text.replace("[!]", "[x]").replace("1/5", "2/5").replace("36/39", "37/39")
    r, log, _ = state_after_gate(tmp_path, "", before=text, after=after)
    assert r.returncode == (0 if allowed else 6) and bool(merged(log)) == allowed, r.stdout + r.stderr


def test_state_mode_change_requires_evidence(tmp_path):
    import runpy
    check = runpy.run_path(str(SCRIPT))["state_bookkeeping"]

    def git(*args, text=True):
        return subprocess.run([*GIT, *args], cwd=tmp_path, check=True, capture_output=True, text=text)

    git("init", "-q")
    (tmp_path / "STATE.md").write_text(STATE_HEAD)
    git("add", "--chmod=-x", "STATE.md")
    git("commit", "-qm", "gate")
    git("update-index", "--chmod=+x", "STATE.md")
    git("commit", "-qm", "mode")
    assert not check(git, "HEAD^", "HEAD", "STATE.md")
    unchecked = runpy.run_path(str(SCRIPT))["unchecked_changes"]
    assert unchecked(git, "HEAD^", "HEAD", "HEAD^") == ["STATE.md"]


def test_state_deletion_inherited_from_main(tmp_path):
    r, log, _ = run_hist(tmp_path, [GATE, DONE], initial={"STATE.md": "old"},
                         main_after={"STATE.md": None}, merge_main_at=1)
    assert r.returncode == 0 and merged(log), r.stdout + r.stderr


def merged_gate_repo(tmp_path, *, completed=False, conflict=False):
    """The phase and the base touch separate ends of one document."""
    doc = "title\n" + "middle\n" * 10 + "footer\n"
    gate = ("phase", {"guide.md": doc.replace("title", "phase"), ".dev/phase-1.md": "pending"})
    repo = history_repo(tmp_path, [gate], initial={"guide.md": doc},
                        main_after={"guide.md": doc.replace("footer", "base"), "STATE.md": "base notes"})
    def g(*args):
        return subprocess.run([*GIT, *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    g("checkout", "-q", "prbranch")
    (repo / ".dev/.gitkeep").touch()
    checker = SCRIPT.with_name("check-evidence.py")
    tag = subprocess.check_output([sys.executable, str(checker), "id"], cwd=repo, text=True).strip()
    phase = repo / ".dev/phase-1.md"
    phase.write_text(f"## Quality Gate\n- [x] Tests — 3 passed @{tag}\n")
    g("add", "-A")
    g("commit", "-qm", "gate")
    if completed:
        phase.unlink()
        g("commit", "-qam", "complete")
    old = g("rev-parse", "HEAD")
    g("merge", "-q", "--no-edit", "adv")
    if conflict:
        (repo / "guide.md").write_text("own resolution\n")
        g("commit", "-qam", "merge with edits", "--amend")
    g("push", "-q", "origin", "HEAD:refs/pull/7/head")
    g("checkout", "-q", "main")
    return old, str(checker)


def test_update_branch_preserves_gate_on_new_ci_head(tmp_path):
    old, checker = merged_gate_repo(tmp_path)
    r, log, sha = run(tmp_path, ev_arg=checker, heads=[old, "PR"], extra_state={"mergeable_seq": ["behind", "clean"]})
    assert r.returncode == 0 and f"UPDATED {old}" in log and f"MERGED {sha}" in log, r.stdout + r.stderr


def test_manual_base_merge_combines_disjoint_lines_after_gate(tmp_path):
    _, checker = merged_gate_repo(tmp_path, completed=True)
    r, log, _ = run(tmp_path, ev_arg=checker)
    assert r.returncode == 0 and merged(log), r.stdout + r.stderr


@pytest.mark.parametrize("completed", [True, False])
def test_edited_merge_reports_only_own_paths(tmp_path, completed):
    _, checker = merged_gate_repo(tmp_path, completed=completed, conflict=True)
    r, log, _ = run(tmp_path, ev_arg=checker)
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr
    assert "guide.md" in r.stdout and "STATE.md" not in r.stdout and "/dev check" in r.stdout, r.stdout


def test_standalone_base_merge_does_not_cover_local_edits_or_other_branches(tmp_path):
    _, checker = merged_gate_repo(tmp_path)
    repo = tmp_path / "repo"
    def g(*args):
        return subprocess.run([*GIT, *args], cwd=repo, check=True, capture_output=True, text=True)
    def check():
        return subprocess.run([sys.executable, checker, "check", ".dev/phase-1.md"], cwd=repo,
                              text=True, capture_output=True)
    g("checkout", "-q", "prbranch")
    g("update-ref", "refs/remotes/origin/main", "adv")
    result = check()
    assert result.returncode == 0, result.stdout + result.stderr
    (repo / "extra.txt").write_text("own edit")
    assert check().returncode != 0
    (repo / "extra.txt").unlink()
    g("update-ref", "refs/remotes/origin/main", "main")
    assert check().returncode != 0


def test_conflicting_base_change_needs_focused_check_even_when_resolved_to_base(tmp_path):
    repo = history_repo(tmp_path, [GATE, DONE], main_after={"src/code": "base edit"})
    def g(*args, check=True):
        return subprocess.run([*GIT, *args], cwd=repo, check=check, capture_output=True, text=True)
    g("checkout", "-q", "prbranch")
    assert g("merge", "--no-edit", "adv", check=False).returncode == 1
    (repo / "src/code").write_text("base edit")
    g("commit", "-qam", "resolve")
    g("push", "-q", "origin", "HEAD:refs/pull/7/head")
    g("checkout", "-q", "main")
    r, log, _ = run(tmp_path)
    assert r.returncode == 6 and not merged(log), r.stdout + r.stderr
    assert "src/code" in r.stdout and "/dev check" in r.stdout


def test_bookkeeping_only_conflict_does_not_invalidate_gate(tmp_path):
    # Both sides touch the register. Git needs a manual resolution there, but no code changed.
    register = "docs/quality/register.jsonl"
    gate = (GATE[0], {**GATE[1], register: "phase\n"})
    repo = history_repo(tmp_path, [gate, DONE], main_after={register: "base\n", "guide.md": "base"})
    def g(*args, check=True):
        return subprocess.run([*GIT, *args], cwd=repo, check=check, capture_output=True, text=True)
    g("checkout", "-q", "prbranch")
    assert g("merge", "--no-edit", "adv", check=False).returncode == 1
    (repo / register).write_text("phase\nbase\n")
    g("commit", "-qam", "combine register")
    g("push", "-q", "origin", "HEAD:refs/pull/7/head")
    g("checkout", "-q", "main")
    r, log, _ = run(tmp_path)
    assert r.returncode == 0 and merged(log), r.stdout + r.stderr


def test_explicit_phase_file_keeps_base_ref(tmp_path):
    r, log, _ = run(tmp_path, "--phase-file", ".dev/phase-1.md", ev_script=True, pr_phase="good")
    assert r.returncode == 0 and merged(log), r.stdout + r.stderr


@pytest.mark.parametrize("completed", [True, False])
@pytest.mark.parametrize("conflict", [True, False])
def test_successive_base_updates(tmp_path, completed, conflict):
    repo = history_repo(tmp_path, [GATE], main_after={"src/code": "different" if conflict else "v1",
                                                      "guide.md": "from base"})
    def g(*args, check=True):
        return subprocess.run([*GIT, *args], cwd=repo, check=check, capture_output=True, text=True)
    checker = SCRIPT.with_name("check-evidence.py")
    g("checkout", "-q", "prbranch")
    tag = subprocess.check_output([sys.executable, str(checker), "id"], cwd=repo, text=True).strip()
    phase = repo / ".dev/phase-1.md"
    phase.write_text(f"## Quality Gate\n- [x] Tests — 3 passed @{tag}\n")
    g("commit", "-qam", "gate")
    if completed:
        phase.unlink()
        g("commit", "-qam", "done")
        g("checkout", "-qb", "topic")
    for n in range(2):
        if n:
            g("checkout", "-q", "adv")
            (repo / "src/code").write_text("v0" if conflict else "later")
            g("commit", "-qam", "advance again")
            g("push", "-q", "origin", "HEAD:refs/heads/main")
            g("checkout", "-q", "topic" if completed else "prbranch")
        assert g("merge", "--no-edit", "adv", check=False).returncode == int(conflict)
        if conflict:
            (repo / "src/code").write_text("v1")
            g("commit", "-qam", "resolve")
    if completed:
        g("checkout", "-q", "prbranch")
        g("merge", "--no-ff", "--no-edit", "topic")
    g("push", "-q", "origin", "HEAD:refs/pull/7/head")
    g("checkout", "-q", "main")
    r, log, _ = run(tmp_path, ev_arg=str(checker))
    assert r.returncode == (6 if conflict else 0) and bool(merged(log)) != conflict, r.stdout + r.stderr
    if conflict:
        assert "src/code" in r.stdout


def test_gate_diff_includes_ignored_dependency_updates(tmp_path):
    import runpy
    repo = history_repo(tmp_path, [GATE])
    def git(*args):
        return subprocess.run([*GIT, *args], cwd=repo, check=True, capture_output=True, text=True)
    (repo / ".gitmodules").write_text('[submodule "vendor"]\n path = vendor\n ignore = all\n')
    git("add", ".gitmodules")
    for rev in ("main", "prbranch"):
        oid = git("rev-parse", rev).stdout.strip()
        git("update-index", "--add", "--cacheinfo", f"160000,{oid},vendor")
        git("commit", "-qm", "dependency")
    diff = runpy.run_path(str(SCRIPT))["diff_names"]
    assert diff(git, "HEAD^", "HEAD", "ACDMRT") == ["vendor"]


def test_standalone_gate_and_merge_helper_replay_the_same_base_updates():
    import ast
    def replay(script):
        return [ast.dump(node) for node in ast.parse(script.read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name in {"merge_projection", "replay_base"}]
    helper = replay(SCRIPT)
    assert len(helper) == 2 and helper == replay(SCRIPT.with_name("check-evidence.py"))

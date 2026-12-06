import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "lead-register.py"


def reg(tmp_path, *args):
    e = {**os.environ, "DEV_LEAD_HOME": str(tmp_path)}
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

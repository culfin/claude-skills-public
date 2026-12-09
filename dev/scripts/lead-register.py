#!/usr/bin/env python3
"""The OpenBot lead's task register: which task works on which phase, branch, worktree and PR.

  python3 lead-register.py set <repo> <phase> [--kind phase] [--title T] [--task ID] [--branch B]
      [--worktree PATH] [--pr URL] [--status S] [--question TEXT | --no-question] [--note TEXT]
  python3 lead-register.py list <repo> [--open]
  python3 lead-register.py slots <repo> [--max 3]       the per-project cap and the machine-wide cap
  python3 lead-register.py worktrees <repo> --path <main checkout> [--main main]

The lead writes nothing to the repo, so its own state lives here, one JSON file per repo:
$DEV_LEAD_HOME/<repo>.json (default ~/.claude/dev-lead). <repo> is the main checkout's directory name.
It lets a new lead chat find its tasks again and a dashboard read them without a model:

  {"version": 1, "repo": "<repo>", "updated": "<ISO 8601 UTC>",
   "tasks": [{"phase": "14", "kind": "phase", "title": "phase-14-…", "taskId": "<openbot task id>",
              "branch": "…", "worktree": "<absolute path>", "pr": "<url>", "status": "running",
              "question": "<open QUESTION line or null>", "note": "<text or null>", "updated": "<ISO>"}]}

kind: phase | roadmap (add, skip, reorder, init, archive) | milestone-end | debug | check | other.
status: queued | running | question | wait | done (DONE, merge pending) | merging | repair | merged |
deploy-red | closed | dropped. `slots` counts phase tasks in running, question, wait or repair; exit 5 when
--max (default 3) of them work at once in <repo>, or when phase_max (machine.py: $DEV_PHASE_MAX, else
$DEV_MACHINE_HOME/config.json, default 6) of them work at once in all registers together, or when that count has reached phase_max minus the slots still
unused of other repos' `phase_reserve` (machine.py: that repo keeps them free; its own lead may use them). The machine count skips
`question` (the session waits for the owner and costs no CPU or tokens) and a task untouched for 12 h or without a
valid `updated` (it died without a report: the lead updates the register at every report, so a live one is younger);
both still count for the project cap. An unreadable register of another project is skipped. `worktrees` prints per
worktree beside the main checkout
`candidate: <branch> <path>` (PR merged, nothing uncommitted, commits pushed, no open task in it) or
`not removable: <branch> (task running|uncommitted|unpushed|PR not merged)`; it removes nothing. Exit codes: 0 ok, 2 usage, 5 no free slot, 6 register or machine config.json unreadable.
"""
import argparse
import contextlib
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import machine  # noqa: E402  (phase_max and its config.json, shared with the heavy limits)

KINDS = ("phase", "roadmap", "milestone-end", "debug", "check", "other")
STATUSES = ("queued", "running", "question", "wait", "done", "merging", "repair", "merged", "deploy-red",
            "closed", "dropped")
WORKING = ("running", "question", "wait", "repair")
FINISHED = ("merged", "closed", "dropped")
PHASE_TTL = 12 * 3600
FIELDS = (("title", "title"), ("task", "taskId"), ("branch", "branch"), ("worktree", "worktree"), ("pr", "pr"),
          ("status", "status"), ("note", "note"), ("kind", "kind"))


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def home():
    return Path(os.environ.get("DEV_LEAD_HOME") or Path.home() / ".claude" / "dev-lead")


@contextlib.contextmanager
def locked(repo):
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    with open(h / f".{repo}.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield h / f"{repo}.json"


def load(path, repo):
    if not path.exists():
        return {"version": 1, "repo": repo, "updated": None, "tasks": []}
    return json.loads(path.read_text())


def save(path, d):
    d["updated"] = now()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def machine_working(own_path, own_tasks):
    """(all, {repo name in lower case: its own}) phase tasks that run now in every register: working, not waiting for
    the owner, touched within PHASE_TTL (a task without a time-zone-aware `updated` is not counted)."""
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=PHASE_TTL)

    def live(t):
        if not isinstance(t, dict):
            return False
        if t.get("kind") != "phase" or t.get("status") not in WORKING or t.get("status") == "question":
            return False
        try:
            at = datetime.datetime.fromisoformat(str(t.get("updated")).replace("Z", "+00:00"))
        except ValueError:
            return False
        return at.tzinfo is not None and at >= cutoff

    per = {own_path.stem.casefold(): sum(1 for t in own_tasks if live(t))}
    for f in home().glob("*.json"):
        if own_path.exists() and os.path.samefile(f, own_path):
            continue  # the own register (also on a case-insensitive disk): counted from the locked data
        try:
            per[f.stem.casefold()] = per.get(f.stem.casefold(), 0) + sum(1 for t in json.loads(f.read_text())["tasks"] if live(t))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # another project's broken register blocks nobody
    return sum(per.values()), per


def run(*cmd, cwd=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired):
        return None


def ok(*cmd, cwd=None):
    r = run(*cmd, cwd=cwd)
    return r is not None and r.returncode == 0


def worktree_lines(tasks, top, main):
    r = run("git", "-C", top, "worktree", "list", "--porcelain")
    if r is None or r.returncode:
        raise OSError(f"git worktree list failed in {top}")
    busy = {os.path.realpath(t["worktree"]) for t in tasks if t.get("worktree") and t.get("status") not in FINISHED}
    out, wt = [], {}
    for line in r.stdout.splitlines() + [""]:
        if line:
            k, _, v = line.partition(" ")
            wt[k] = v
            continue
        path, branch = wt.get("worktree"), wt.get("branch", "").removeprefix("refs/heads/")
        wt = {}
        if not path or os.path.realpath(path) == os.path.realpath(top):
            continue
        branch = branch or "(detached)"
        g = ("git", "-C", path)
        st = run(*g, "status", "--porcelain")
        on_main = ok(*g, "merge-base", "--is-ancestor", "HEAD", f"origin/{main}")
        pushed = on_main or (ok(*g, "rev-parse", "--verify", "-q", f"origin/{branch}")
                             and (run(*g, "log", "--oneline", f"origin/{branch}..HEAD") or st).stdout.strip() == "")
        merged = on_main or ok("gh", "pr", "list", "--head", branch, "--state", "merged", "--json", "number",
                               "--jq", "if length > 0 then 0 else error end", cwd=top)
        why = ("task running" if os.path.realpath(path) in busy else
               "uncommitted" if st is None or st.returncode or st.stdout.strip() else
               "unpushed" if not pushed else "PR not merged" if not merged else None)
        out.append(f"not removable: {branch} ({why})" if why else f"candidate: {branch} {path}")
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set")
    s.add_argument("repo")
    s.add_argument("phase")
    s.add_argument("--kind", choices=KINDS)
    s.add_argument("--title")
    s.add_argument("--task")
    s.add_argument("--branch")
    s.add_argument("--worktree")
    s.add_argument("--pr")
    s.add_argument("--status", choices=STATUSES)
    q = s.add_mutually_exclusive_group()
    q.add_argument("--question")
    q.add_argument("--no-question", action="store_true")
    s.add_argument("--note")
    ls = sub.add_parser("list")
    ls.add_argument("repo")
    ls.add_argument("--open", action="store_true")
    sl = sub.add_parser("slots")
    sl.add_argument("repo")
    sl.add_argument("--max", type=int, default=3)
    wt = sub.add_parser("worktrees")
    wt.add_argument("repo")
    wt.add_argument("--path", required=True)
    wt.add_argument("--main", default="main")
    a = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", a.repo):
        print("repo: a plain directory name", file=sys.stderr)
        return 2
    try:
        with locked(a.repo) as path:
            d = load(path, a.repo)
            if a.cmd == "set":
                t = next((x for x in d["tasks"] if x["phase"] == a.phase), None)
                if t is None:
                    t = {"phase": a.phase, "kind": "phase", "title": None, "taskId": None, "branch": None,
                         "worktree": None, "pr": None, "status": "queued", "question": None, "note": None}
                    d["tasks"].append(t)
                for arg, key in FIELDS:
                    v = getattr(a, arg)
                    if v is not None:
                        t[key] = v
                if a.question is not None:
                    t["question"] = a.question
                if a.no_question:
                    t["question"] = None
                t["updated"] = now()
                save(path, d)
                return 0
            tasks = d["tasks"]
            if a.cmd == "worktrees":
                print("\n".join(worktree_lines(tasks, a.path, a.main)))
                return 0
            if a.cmd == "slots":
                n = sum(1 for t in tasks if t.get("kind") == "phase" and t.get("status") in WORKING)
                (total, per), cap = machine_working(path, tasks), machine.phase_max()
                # Unused slots reserved for other repos: this repo may not take them (its own reserve is free to it).
                held = {r: k - per.get(r, 0) for r, k in machine.phase_reserve().items() if r != a.repo.casefold() and k > per.get(r, 0)}
                kept = f", {sum(held.values())} kept free for {', '.join(sorted(held))}" if held else ""
                print(f"phase tasks working: {n} of {a.max} in {a.repo}, {total} of {cap} on the machine{kept}")
                if n >= a.max or total >= cap - sum(held.values()):
                    print("no free slot: " + ("project" if n >= a.max else "machine") + " cap reached")
                    return 5
                return 0
            for t in tasks:
                if a.open and t.get("status") in FINISHED:
                    continue
                print(" | ".join(str(t.get(k) or "-") for k in
                                 ("phase", "kind", "status", "title", "taskId", "branch", "pr", "question")))
            return 0
    except machine.Broken as e:
        print(str(e), file=sys.stderr)
        return 6
    except (ValueError, OSError) as e:
        print(f"register unreadable: {e}", file=sys.stderr)
        return 6


if __name__ == "__main__":
    sys.exit(main())

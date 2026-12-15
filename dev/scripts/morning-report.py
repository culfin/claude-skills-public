#!/usr/bin/env python3
"""Morning report of a repo from `gh` (no model), for a daily routine of whoever leads the project.

  python3 morning-report.py --repo DIR [--since 18:00] [--now ISO|EPOCH] [--branch main]

Sections: Merged (PRs merged since --since), Open, Red (open PRs whose CI has a failure), Main (the latest
run of each workflow on --branch, default the repo's default branch, when it ended red) and Codex (fallbacks of
the Codex scripts in this repository's worktrees in the 24 hours before --now, by reason: codex-hang, quota, timeout,
model, sandbox, other; from codex-failures.py), Own calls (what the project's tasks decided themselves in those 24
hours) and Owner not told yet (pending notices from live DONEs of any age). Both come from the lead register
in $DEV_LEAD_HOME/<repo>.json. --since is HH:MM
(the latest such time in the past, so 18:00 at 07:30 means yesterday evening) or an ISO date-time; --now
replaces the wall clock. If gh fails, the report prints the failure line and the Owner not told yet section,
then exits 7.
Exit codes: 0 ok, 2 bad input, 7 gh failed.
"""
import argparse
import importlib.util
import datetime
import json
import os
import re
import subprocess
import sys

GH = os.environ.get("DEV_GH_BIN", "gh")
LIMIT = 200
FAILED = {"FAILURE", "ERROR", "TIMED_OUT", "STARTUP_FAILURE", "failure", "timed_out", "startup_failure"}


def parse_now(value):
    try:
        return datetime.datetime.fromtimestamp(float(value)).astimezone()
    except ValueError:
        pass
    t = datetime.datetime.fromisoformat(value)
    return t if t.tzinfo else t.astimezone()


def parse_since(value, now):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", value)
    if m:
        t = now.replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)
        return t if t <= now else t - datetime.timedelta(days=1)
    t = datetime.datetime.fromisoformat(value)
    return t if t.tzinfo else t.astimezone()


def parse_time(text):
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone()
    except (ValueError, AttributeError):
        return None


def gh_json(repo, *args):
    try:
        r = subprocess.run([GH, *args], capture_output=True, text=True, cwd=repo)
    except OSError as exc:
        raise RuntimeError(f"gh not runnable: {exc}")
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or f"gh {args[0]} {args[1]} failed")
    return json.loads(r.stdout or "[]")


def codex_failures(repo, now):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "codex-failures.py")
    spec = importlib.util.spec_from_file_location("codex_failures", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.summary_lines(repo, 24, now.timestamp())


def register_lines(name, render):
    path = os.path.join(os.environ.get("DEV_LEAD_HOME") or os.path.expanduser("~/.claude/dev-lead"), f"{name}.json")
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            tasks = json.load(f)["tasks"]
        return render(tasks)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return [f"- register unreadable: {type(exc).__name__}"]


def own_calls(tasks, now):
    day = now - datetime.timedelta(hours=24)
    return [f"- {t.get('title') or t.get('phase')}: {c['text']}" for t in tasks for c in t.get("ownCalls") or []
            if (at := parse_time(c.get("at"))) and at >= day]


def owner_notices(tasks, name):
    return [f"- {t.get('title') or t['phase']}: {t['notice']['text']} (lead: `lead-register.py told {name} {t['phase']}`)"
            for t in tasks if isinstance(t.get("notice"), dict)]


def red(pr):
    return any((c.get("conclusion") or c.get("state")) in FAILED for c in pr.get("statusCheckRollup") or [])


def collect(repo, since, branch):
    fields = ["--limit", str(LIMIT), "--json", "number,title,state,mergedAt,statusCheckRollup"]
    day = (since - datetime.timedelta(days=1)).strftime("%Y-%m-%d")  # day granularity; filtered exactly below
    prs = (gh_json(repo, "pr", "list", "--state", "open", *fields) +
           gh_json(repo, "pr", "list", "--state", "merged", "--search", f"merged:>={day}", *fields))
    merged = [p for p in prs if p.get("state") == "MERGED" and (t := parse_time(p.get("mergedAt"))) and t >= since]
    opened = [p for p in prs if p.get("state") == "OPEN"]
    args = ["run", "list", "--branch", branch, "--limit", str(LIMIT), "--json",
            "workflowDatabaseId,workflowName,status,conclusion,createdAt,url"]
    runs = gh_json(repo, *args)
    latest = {}  # per workflow id: two workflows may share a display name
    for run in sorted(runs, key=lambda r: r.get("createdAt") or ""):
        if run.get("status") == "completed":
            latest[run.get("workflowDatabaseId") or run.get("workflowName")] = run
    main_red = [r for r in latest.values() if r.get("conclusion") in FAILED]
    return merged, [p for p in opened if not red(p)], [p for p in opened if red(p)], main_red


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--since", default="18:00")
    ap.add_argument("--now")
    ap.add_argument("--branch", help="default: the repo's default branch")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.repo):
        print("--repo is not a directory", file=sys.stderr)
        return 2
    try:
        now = parse_now(a.now) if a.now else datetime.datetime.now().astimezone()
        since = parse_since(a.since, now)
    except (ValueError, OverflowError, OSError):
        print("bad --now or --since", file=sys.stderr)
        return 2
    name = os.path.basename(os.path.abspath(a.repo))
    try:
        branch = a.branch or gh_json(a.repo, "repo", "view", "--json", "defaultBranchRef")["defaultBranchRef"]["name"]
        merged, rest, reds, main_red = collect(a.repo, since, branch)
    except (RuntimeError, ValueError, KeyError, TypeError) as exc:
        print(f"# {name} morning report FAILED: {' '.join(str(exc).split())[:120]}")
        code, sections = 7, ()
    else:
        fmt = lambda p: f"- #{p['number']} {p['title']}"
        print(f"# {name} morning report (since {since.strftime('%Y-%m-%d %H:%M')})")
        code = 0
        sections = (("Merged", [fmt(p) for p in merged]), ("Open", [fmt(p) for p in rest]),
                    ("Red", [fmt(p) for p in reds]),
                    ("Main", [f"- {r.get('workflowName')} red: {r.get('url')}" for r in main_red]),
                    ("Codex failures (24 h)", codex_failures(a.repo, now)),
                    ("Own calls (24 h)", register_lines(name, lambda tasks: own_calls(tasks, now))))
    for title, items in (*sections, ("Owner not told yet", register_lines(name, lambda tasks: owner_notices(tasks, name)))):
        print(f"\n## {title}")
        print("\n".join(items) if items else "- none")
    return code


if __name__ == "__main__":
    sys.exit(main())

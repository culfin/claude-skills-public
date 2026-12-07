#!/usr/bin/env python3
"""Log of Codex fallbacks (exit 3 of codex-review.sh, codex-build.sh, codex-task.sh), for the morning report.

  codex-failures.py record --repo <git common dir> --kind <review|build|task> [--role R] --reason <text>
  codex-failures.py summary --repo <checkout> [--hours 24] [--now ISO|EPOCH]

record appends one JSON line (time, repo = the repository's git common dir, so every worktree of a
repository counts for it, kind, role, reason) and drops lines older than 8 days; it never fails
its caller (exit 0 even when the log is unwritable). summary prints one line per reason class of
the last --hours for that repository, most frequent first — `- 3× quota (diff 2, fix 1)` — or
nothing; exit 0. Reason classes: quota (usage or rate limit), timeout, model (unknown model or
effort, model check), sandbox (permission profile or deny check), other (the first words).
The log: $DEV_CODEX_FAILLOG, else ${XDG_STATE_HOME:-~/.local/state}/dev-codex/failures.jsonl.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time

KEEP_DAYS = 8


def log_path():
    if os.environ.get("DEV_CODEX_FAILLOG"):
        return os.environ["DEV_CODEX_FAILLOG"]
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(state, "dev-codex", "failures.jsonl")


def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and isinstance(rec.get("t"), (int, float)):
            out.append(rec)
    return out


def record(a):
    path = log_path()
    now = time.time()
    rec = {"t": now, "repo": a.repo, "kind": a.kind, "role": a.role or "", "reason": " ".join(a.reason.split())[:200]}
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        keep = [r for r in read(path) if r["t"] >= now - KEEP_DAYS * 86400]
        tmp = f"{path}.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(r) + "\n" for r in keep + [rec]))
        os.replace(tmp, path)
    except OSError:
        pass
    return 0


def reason_class(reason):
    r = reason.lower()
    if re.search(r"quota|usage limit|rate limit|too many requests|\b429\b", r):
        return "quota"
    if "timeout" in r or "timed out" in r:
        return "timeout"
    if re.search(r"model|effort", r):
        return "model"
    if re.search(r"deny|permission|profile|sandbox|unsafe-codex-location", r):
        return "sandbox"
    return "other: " + " ".join(re.sub(r"[0-9a-f]{7,40}|\d+", "N", reason).split()[:4])


def common_dir(repo):
    r = subprocess.run(["git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       capture_output=True, text=True)
    return os.path.realpath(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def parse_now(value):
    if not value:
        return time.time()
    try:
        return float(value)
    except ValueError:
        t = datetime.datetime.fromisoformat(value)
        return (t if t.tzinfo else t.astimezone()).timestamp()


def summary_lines(repo, hours=24, now=None):
    """Lines for the morning report: one per reason class, most frequent first."""
    common = common_dir(repo)
    if not common:
        return []
    now = time.time() if now is None else now
    groups = {}
    for r in read(log_path()):
        if r.get("repo") and os.path.realpath(r["repo"]) == common and now - hours * 3600 <= r["t"] <= now:
            g = groups.setdefault(reason_class(str(r.get("reason", ""))), {})
            who = r.get("role") or r.get("kind") or "?"
            g[who] = g.get(who, 0) + 1
    rows = sorted(groups.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    return [f"- {sum(c.values())}× {cls} ({', '.join(f'{k} {v}' for k, v in sorted(c.items()))})" for cls, c in rows]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("record")
    rp.add_argument("--repo", required=True)
    rp.add_argument("--kind", required=True)
    rp.add_argument("--role")
    rp.add_argument("--reason", required=True)
    sp = sub.add_parser("summary")
    sp.add_argument("--repo", required=True)
    sp.add_argument("--hours", type=float, default=24)
    sp.add_argument("--now")
    a = ap.parse_args(argv)
    if a.cmd == "record":
        return record(a)
    for line in summary_lines(a.repo, a.hours, parse_now(a.now)):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())

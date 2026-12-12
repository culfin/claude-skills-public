#!/usr/bin/env python3
"""This run's merges and own commits: record them, find the one a bad commit belongs to, revert exactly that one.

  ledger.py start                     empty the ledger
  ledger.py pr N LABEL --method M     after `gh pr merge N --M` and `git pull`: record what landed
  ledger.py commit SHA LABEL          record an own commit pushed without a PR
  ledger.py find SHA                  print the entry SHA belongs to; exit 1: not from this run
  ledger.py revert SHA                `git revert` that whole entry on the current branch (no push)

A merge commit is reverted with `-m 1` and owns every commit it brought in; a rebase merge is recorded with all
its commits. SHA may be a short one. The ledger lies inside .git, so it is never committed.
"""
import argparse
import datetime
import json
from pathlib import Path
import subprocess
import sys


def git(*args, check=True):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise ValueError(f"git {args[0]}: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip() if not r.returncode else ""


def ledger():
    return Path(git("rev-parse", "--absolute-git-dir")) / "deps-merged-this-run.txt"


def entries():
    path = ledger()
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def full(sha):
    return git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{sha}^{{commit}}") or \
        sys.exit(f"ledger: unknown commit {sha} (pull first)")


def parents(sha):
    return git("rev-list", "--parents", "-n", "1", sha).split()[1:]


def record(label, shas):
    with ledger().open("a") as f:
        f.write(json.dumps({"label": label, "shas": shas}) + "\n")
    print(f"recorded {label}: {' '.join(s[:10] for s in shas)}")


def same(sha, theirs):
    """Is SHA this PR commit, rebased? A rebase keeps subject and author date; GitHub shortens long subjects."""
    date, subject = git("log", "-1", "--format=%at %s", sha).split(" ", 1)
    want = theirs["messageHeadline"]
    fits = subject.startswith(want[:-1]) if want.endswith("…") else subject == want
    return fits and int(date) == datetime.datetime.fromisoformat(theirs["authoredDate"].replace("Z", "+00:00")).timestamp()


def record_pr(number, label, method=None):
    r = subprocess.run(["gh", "pr", "view", str(number), "--json", "state,mergeCommit,commits"],
                       capture_output=True, text=True)
    if r.returncode:
        raise ValueError(f"PR {number}: {r.stderr.strip()}")
    pr = json.loads(r.stdout)
    if pr["state"] != "MERGED" or not pr.get("mergeCommit"):
        raise ValueError(f"PR {number} is {pr['state']}, not merged")
    tip = full(pr["mergeCommit"]["oid"])
    shas = [tip]
    if len(parents(tip)) == 1 and len(pr["commits"]) > 1:
        if not method:
            raise ValueError(f"PR {number} has several commits: give --method squash or --method rebase")
        if method == "rebase":  # the PR's commits again, newest first
            shas = git("rev-list", "-n", str(len(pr["commits"])), tip).split()
            if len(pr["commits"]) >= 100 or len(shas) != len(pr["commits"]) or \
                    not all(map(same, shas, reversed(pr["commits"]))):  # gh lists 100 commits at most
                raise ValueError(f"PR {number}: its commits are not the last ones up to {tip[:10]}; find and revert them by hand")
    record(f"#{number} {label}", shas)


def find(sha):
    sha = full(sha)
    for e in entries():
        if sha in e["shas"]:
            return e
    for e in entries():
        tip = e["shas"][0]
        if len(parents(tip)) > 1 and sha in git("rev-list", f"{tip}^1..{tip}").split():
            return e
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start")
    c = sub.add_parser("pr")
    c.add_argument("number", type=int)
    c.add_argument("label")
    c.add_argument("--method", choices=("squash", "merge", "rebase"), help="how it was merged")
    c = sub.add_parser("commit")
    c.add_argument("sha")
    c.add_argument("label")
    for name in ("find", "revert"):
        sub.add_parser(name).add_argument("sha")
    a = p.parse_args(argv)
    try:
        if a.cmd == "start":
            ledger().write_text("")
        elif a.cmd == "pr":
            record_pr(a.number, a.label, a.method)
        elif a.cmd == "commit":
            record(a.label, [full(a.sha)])
        else:
            entry = find(a.sha)
            if not entry:
                print(f"Not from this run: {a.sha} — do not revert it, report it", file=sys.stderr)
                return 1
            print(f"{entry['label']}: {' '.join(entry['shas'])}")
            if a.cmd == "revert":
                mainline = ["-m", "1"] if len(parents(entry["shas"][0])) > 1 else []
                git("revert", "--no-edit", *mainline, *entry["shas"])
                print(f"reverted as {git('rev-parse', '--short', 'HEAD')}, not pushed")
    except (ValueError, KeyError, OSError) as exc:
        print(f"ledger: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""How this repo lets changes onto one branch; read-only.

  repo_rules.py method --repo O/R --base BRANCH [--prefer merge]   -> squash | merge | rebase
  repo_rules.py push   --repo O/R --base BRANCH                    -> direct | pr

method: the first allowed of squash, merge, rebase; --prefer (a written project rule) goes first and fails
when GitHub does not allow it. Allowed = repo settings minus what the branch's rules exclude.
push: `pr` when the branch takes changes only by pull request or after required checks. Read from the rules,
never from a push: GitHub lets an admin's direct push through. Rules that exist but are not readable -> `pr`.
Reasons and notes go to stderr. Exit 1: not readable, or nothing is allowed.
"""
import argparse
import json
import re
import subprocess
import sys
from urllib.parse import quote

METHODS = (("squash", "squashMergeAllowed"), ("merge", "mergeCommitAllowed"), ("rebase", "rebaseMergeAllowed"))
SETTINGS = ("query($o:String!,$n:String!,$b:String!){repository(owner:$o,name:$n){squashMergeAllowed mergeCommitAllowed "
            "rebaseMergeAllowed mergeQueue(branch:$b){configuration{mergeMethod}}}}")  # REST: only with push access
PR_RULES = {"pull_request", "required_status_checks", "merge_queue", "workflows", "required_deployments",
            "code_scanning", "code_quality", "update"}


class Unreadable(Exception):
    """GitHub gave no usable answer."""


def note(text):
    print(text, file=sys.stderr)


def api(run, *args):
    """(parsed answer, None) or (None, error text)."""
    try:
        r = run(["gh", "api", *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Unreadable(f"gh: {exc}") from exc
    if r.returncode:
        return None, f"{r.stderr} {r.stdout}".strip() or "gh failed"
    try:
        return json.loads(r.stdout), None
    except ValueError:
        raise Unreadable("gh: answer is not JSON") from None


def branch_rules(repo, base, run):
    """(active ruleset rules, classic protection). Rules: list, or None = not readable.
    Classic: None = there is none, {} = exists but is not readable, else its settings."""
    ref = quote(base, safe="")
    pages, err = api(run, f"repos/{repo}/rules/branches/{ref}", "--paginate", "--slurp")
    if err is None:
        rules = [rule for page in pages for rule in page]
    else:  # a plan without rulesets cannot have any
        rules = [] if "Upgrade to GitHub" in err else None
    branch, err = api(run, f"repos/{repo}/branches/{ref}")
    if err is not None:
        raise Unreadable(f"branch {base}: {err}")
    seen = branch.get("protection") or {}
    if not seen.get("enabled", branch.get("protected")):  # no summary, but protected: look it up
        return rules, None
    full, err = api(run, f"repos/{repo}/branches/{ref}/protection")  # admins only
    if err is None:
        return rules, full
    if "Branch not protected" in err:
        return rules, None
    contexts = (seen.get("required_status_checks") or {}).get("contexts")
    return rules, {"required_status_checks": {"contexts": contexts}} if contexts else {}


def enabled(classic, key):
    value = (classic or {}).get(key)
    return bool(value.get("enabled")) if isinstance(value, dict) else bool(value)


def method(repo, base, prefer=None, run=subprocess.run):
    owner, name = repo.split("/")
    data, err = api(run, "graphql", "-f", f"query={SETTINGS}", "-f", f"o={owner}", "-f", f"n={name}", "-f", f"b={base}")
    settings = ((data or {}).get("data") or {}).get("repository")
    if err is not None or not settings:
        raise Unreadable(f"merge settings: {err or 'empty answer'}")
    allowed = [m for m, flag in METHODS if settings.get(flag)]
    rules, classic = branch_rules(repo, base, run)
    if rules is None:
        note("rulesets not readable: the method follows the repo settings only")
    if classic == {}:
        note("branch protection not readable: the method ignores it. GitHub refuses a merge -> stop and report")
    linear = enabled(classic, "required_linear_history")
    queue = settings.get("mergeQueue")  # a queue from classic protection shows only here
    queue_method = ((queue or {}).get("configuration") or {}).get("mergeMethod")
    for rule in rules or []:
        if rule.get("type") == "required_linear_history":
            linear = True
        if rule.get("type") == "pull_request":
            only = (rule.get("parameters") or {}).get("allowed_merge_methods")
            if only:
                allowed = [m for m in allowed if m in only]
        if rule.get("type") == "merge_queue":
            queue = True
            queue_method = queue_method or (rule.get("parameters") or {}).get("merge_method")
    if linear:
        allowed = [m for m in allowed if m != "merge"]
    if queue:
        note(f"merge queue on {base}: the queue sets the method. Run `gh pr merge <N> --match-head-commit <sha>` without a "
             "method flag and without --delete-branch, then wait until the PR's state is MERGED")
        if not queue_method:
            note("the queue's method is not readable: leave --method out in ledger.py, it stops where it would have to guess")
    if queue_method:
        if prefer and prefer != queue_method.lower():
            raise Unreadable(f"the project rule wants `{prefer}`, the merge queue on {base} uses {queue_method.lower()}")
        return queue_method.lower()
    if not allowed:
        raise Unreadable(f"no merge method is allowed on {base}: repo settings and branch rules exclude each other")
    if prefer and prefer not in allowed:
        raise Unreadable(f"the project rule wants `{prefer}`, GitHub allows on {base}: {', '.join(allowed)}")
    return prefer or allowed[0]


def check_origin(repo, run):
    """The rules are those of REPO, `git push origin` goes elsewhere in a fork checkout: stop there."""
    try:
        r = run(["git", "remote", "get-url", "--push", "--all", "origin"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return
    for url in [] if r.returncode else r.stdout.split():  # a push goes to every one of them
        # https://host/o/r, ssh://host/o/r or host:o/r; a local path names no GitHub repo
        m = re.match(r"(?:\w+://[^/]+/|[^/:]+:)([^/:]+/[^/:]+?)(?:\.git)?/*$", url)
        if not m or m.group(1).lower() == repo.lower():
            continue
        data, _ = api(run, f"repos/{m.group(1)}")  # a renamed repo answers with its new name
        if ((data or {}).get("full_name") or m.group(1)).lower() != repo.lower():
            raise Unreadable(f"origin is {m.group(1)}, not {repo}: a fork or another repo; run /deps in a checkout of {repo}")


def push(repo, base, run=subprocess.run):
    check_origin(repo, run)
    rules, classic = branch_rules(repo, base, run)
    if rules is None:
        return "pr", "rulesets not readable"
    hits = sorted({r.get("type") for r in rules} & PR_RULES)
    if hits:
        return "pr", "ruleset: " + ", ".join(hits)
    if classic is None:
        return "direct", "no rule asks for a pull request or checks"
    if not classic:
        return "pr", "branch protection exists, its rules are not readable"
    hits = [k for k in ("required_pull_request_reviews", "required_status_checks", "restrictions") if classic.get(k)]
    if enabled(classic, "lock_branch"):
        hits.append("lock_branch")
    return ("pr", "branch protection: " + ", ".join(hits)) if hits else ("direct", "protection asks for neither")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("field", choices=("method", "push"))
    p.add_argument("--repo", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--prefer", choices=[m for m, _ in METHODS], help="method a written project rule asks for")
    a = p.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", a.repo) or not a.base:
        p.error("a valid owner/repo and a branch are required")
    try:
        if a.field == "method":
            print(method(a.repo, a.base, a.prefer))
        else:
            answer, why = push(a.repo, a.base)
            note(why)
            print(answer)
    except Unreadable as exc:
        note(f"repo rules: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

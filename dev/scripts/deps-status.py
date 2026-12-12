#!/usr/bin/env python3
"""One read-only line on open security alerts and overdue dependency updates, for `/dev status` and Milestone End.

  deps-status.py [--root .] [--days N]

  Dependencies: alerts: 1 critical, 2 high — details: /deps check; updates: 4 PRs open, 1 older than 30 days (#12 48d) — /deps

An update is overdue when its Dependabot PR is older than N days: --days, else `deps-overdue-days: N` in
ROADMAP.md's frontmatter, else 30. What cannot be read is `not checked: <reason>`, never "none". Always exit 0: a
missing /deps, gh or right blocks nothing. It merges and changes nothing; /deps does.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

DAYS, TIMEOUT, SHOWN, LIMIT = 30, 20, 3, 500
SEVERITIES = ("critical", "high", "medium", "low")
REASONS = (("alerts are disabled", "alerts are off in this repo"), ("not authorized", "no access to the alerts"),
           ("not accessible", "no access to the alerts"), ("http 403", "no access to the alerts"),
           ("http 404", "no access to the alerts"))


class NotChecked(Exception):
    """Why a part could not be read."""


def deps_installed():
    home = Path.home()
    places = (Path(__file__).resolve().parents[2], home / ".claude/skills", home / ".agents/skills")
    return any((p / "deps" / "SKILL.md").is_file() for p in places)


def gh(run, root, *args):
    try:
        r = run(["gh", *args], capture_output=True, text=True, errors="replace", timeout=TIMEOUT, cwd=root)
    except FileNotFoundError:
        raise NotChecked("gh is not installed") from None
    except subprocess.TimeoutExpired:
        raise NotChecked("GitHub did not answer in time") from None
    except OSError as exc:
        raise NotChecked(f"gh: {exc.strerror or exc}") from None
    if r.returncode:
        raise NotChecked(((r.stderr or r.stdout).strip().splitlines() or ["gh failed"])[0][:120])
    return r.stdout


def repo_name(run, root):
    try:
        return gh(run, root, "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()
    except NotChecked as exc:
        text = str(exc).lower()
        if "auth login" in text:
            raise NotChecked("gh is not signed in") from None
        if "remote" in text or "not a git repository" in text:
            raise NotChecked("no GitHub repo here") from None
        raise


def alerts(run, root, repo):
    try:
        pages = json.loads(gh(run, root, "api", "--paginate", "--slurp",
                              f"repos/{repo}/dependabot/alerts?state=open&per_page=100"))
        if not pages or not all(isinstance(page, list) for page in pages):
            raise ValueError("not a list of pages")
        n = Counter(a["security_advisory"]["severity"] for page in pages for a in page)
    except NotChecked as exc:
        raise NotChecked(next((why for sign, why in REASONS if sign in str(exc).lower()), str(exc))) from None
    if not n:
        return "none open"
    order = [s for s in SEVERITIES if n[s]] + sorted(set(n) - set(SEVERITIES))
    return ", ".join(f"{n[s]} {s}" for s in order) + " — details: /deps check"


def configured(run, root):
    try:
        r = run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=TIMEOUT)
        top = Path(r.stdout.strip() or root)
    except (OSError, subprocess.SubprocessError):
        top = Path(root)
    return any((top / ".github" / f"dependabot.{x}").is_file() for x in ("yml", "yaml"))


def updates(run, root, repo, days, now):
    prs = json.loads(gh(run, root, "pr", "list", "--repo", repo, "--app", "dependabot", "--state", "open",
                        "--limit", str(LIMIT), "--json", "number,createdAt"))
    if not isinstance(prs, list):
        raise ValueError("not a list")
    if len(prs) >= LIMIT:  # older ones may be missing
        raise NotChecked(f"{LIMIT} or more update PRs open")
    if not prs:
        if not configured(run, root):
            raise NotChecked("no .github/dependabot.yml, so no update PRs (/deps setup)")
        return "no Dependabot PR open"
    aged = sorted((((now - datetime.datetime.fromisoformat(p["createdAt"].replace("Z", "+00:00"))), p["number"])
                   for p in prs), reverse=True)
    old = [(age.days, n) for age, n in aged if age > datetime.timedelta(days=days)]
    head = f"{len(prs)} PR{'s' if len(prs) > 1 else ''} open, "
    if not old:
        return head + f"none older than {days} days"
    more = f", +{len(old) - SHOWN}" if len(old) > SHOWN else ""
    return head + f"{len(old)} older than {days} days ({', '.join(f'#{n} {age}d' for age, n in old[:SHOWN])}{more}) — /deps"


def project_days(root):
    try:
        m = re.match(r"---\n(.*?)\n---", (Path(root) / "ROADMAP.md").read_text(encoding="utf-8"), re.S)
    except (OSError, ValueError):
        return None
    hit = m and re.search(r"^\s+deps-overdue-days:\s*(\d+)\s*(?:#.*)?$", m.group(1), re.M)
    return int(hit.group(1)) if hit else None


def main(argv=None, run=subprocess.run, now=None, installed=deps_installed):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", default=".", help="folder of ROADMAP.md")
    p.add_argument("--days", type=int, help="an update PR older than this is overdue")
    a = p.parse_args(argv)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    days = next(d for d in (a.days, project_days(a.root), DAYS) if d is not None)

    def part(read, *args):
        try:
            return read(run, a.root, *args)
        except NotChecked as exc:
            return f"not checked: {exc}"
        except (ValueError, KeyError, TypeError, AttributeError):
            return "not checked: GitHub's answer is not readable"
    try:
        if not installed():
            raise NotChecked("the /deps skill is not installed")
        repo = repo_name(run, a.root)
    except (NotChecked, ValueError) as exc:
        print(f"Dependencies: not checked: {exc}")
        return 0
    print(f"Dependencies: alerts: {part(alerts, repo)}; updates: {part(updates, repo, days, now)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

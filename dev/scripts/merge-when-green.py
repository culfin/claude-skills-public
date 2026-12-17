#!/usr/bin/env python3
"""Wait until a PR is green and CI capacity is free, then merge it (engineering decides the merge;
this script only waits, so nobody polls by hand).

  python3 merge-when-green.py --repo DIR --pr N [--poll 60] [--max-min 70] [--gap 30] [--ci-config FILE]
      [--no-pr-ci] [--phase-file REL_PATH] [--evidence-script PATH] [--method squash|merge|rebase] [--head SHA] [--dry-run]
      [--rl-backoff 60]
      [--follow-deploy [--deploy-max-min 40] [--deploy-settle 300]]
  python3 merge-when-green.py --repo DIR --pr A --pr B ... [same options]     (a merge window)
  python3 merge-when-green.py --repo DIR --bisect BASE_SHA --pr A --pr B ...  (after a window's red deploy)

--repo is a local checkout path (a directory), not `owner/name`; owner/name comes from its `origin` URL.
The default limits (70 + 40 min, polls included) fit one background run of a host whose runs end after 2 h; a wait
says its reason once (`waiting: …`) and again when it changes.
All GitHub traffic is REST (`gh api`, never GraphQL: its 5000/h quota is shared by every session on the
machine): PR head/base/mergeable_state from pulls/N, CI from commits/SHA/check-runs (paginated) plus
commits/SHA/status, merge via `PUT pulls/N/merge` with the first method the repo allows (repos/O/R:
squash, else merge commit, else rebase; settings unreadable: squash, then the next method on a 405 "<method>
are not allowed"; --method M: only M, a refusal exits 1; --head SHA: only at that head, another one exits 1);
exit 0 only when the answer says merged and pulls/N then
reports merged.
A PR whose mergeable_state is `behind` (protection "require branches to be up to date") is brought up to
date once CI is green (`PUT pulls/N/update-branch` with expected_head_sha; --dry-run only says so), then the
new head's CI is awaited again; a merge refused as out of date does the same. A rate limit (403/429 "rate limit", RATE_LIMITED, secondary)
is waited out (at least 60 s with jitter, longer per retry-after / x-ratelimit-reset or exponential backoff)
and the same call retried; a wait that exceeds the remaining --max-min exits 5 at once; a wait after the capacity
check sends the script back to re-check capacity, head, base and CI before the merge; it is never CI red nor unreadable capacity.

CI green: with required status checks on the PR's base branch (classic branch protection from
repos/O/R/branches/<base>, plus every active ruleset from rules/branches/<base>) only they count — each must be
reported (by its app, when one is set; a legacy status only without an app) and every run of its name pass
(success, neutral, skipped: GitHub counts a skipped job as passed; when every check counts and every run was
skipped, the head merges as GitHub allows, named "nothing tested the head"); other checks never block (a job queued for
ever on a runner it may not use), a failed one is named; check suites are not read then; both sources are read
again on every CI read. Without required checks, or when either source is unreadable (no right, error, protection
hidden from the token), a ruleset holds a rule that may block on more (workflows, code_scanning, required_deployments,
merge_queue, any unknown type), a check bound to an app is reported only as a legacy status, or a merge was refused
for a status check (from then on, for that base), every check counts as before, and empty third-party suites wait out --empty-suite-grace-min (an app such as Cursor Bugbot
or Claude can still add a run to its suite, so this stays). Every check counts only for checks that were reported, so the
check names a refused merge gives (`Required status check "e2e" is expected.`) are kept for that base and must be
reported and pass too (until then: pending). A merge refused for a status check again, with nothing new to wait for
(every check it names reported and green, or none named), and once more after a poll for the same head
(GitHub's view may lag behind a check that just finished) -> exit 10: GitHub requires a check this helper cannot see
come (a workflow its path filter or trigger skips, a check bound to another app, a rule the token cannot read).
Order: CI checks green -> evidence check (the [<dir>/].dev/phase-<N>.md files the PR itself adds or changes vs. its
merge base, on the head; a finished phase whose file the PR deletes, a docs/gates/check-*.md record or a '(CI repair)'
checklist, on the commit it was written for, and no code change after the newest of them unless it comes unchanged
from the base branch; none of these -> skipped; --phase-file checks just that file) -> every CI job a checked item
of that evidence names as the full run (`full: CI <job>`, gate.md "Local or CI"; a SHA there names none) passed on
the head, required check or not: each run of that name (a matrix job `<job> (…)`, a reusable workflow `<job> / …`)
completed with success; one red -> exit 4, none or only skipped on two polls while the head's runs and suites are
done -> exit 6, else wait -> capacity checked
twice --gap seconds apart; skipped when the merge starts no workflow -> merge -> with --follow-deploy, the dev deploy.

Capacity (self-hosted runner pools only) comes from a JSON file: --ci-config, else $DEV_CI_CONFIG, else
~/.config/dev/ci.json (a named file that is missing exits 2). Keys: "queueVar" (variable holding the number of jobs waiting for a runner, kept
current by the pool's own monitor), "runnerPrefix" (name prefix of the pool's runners, followed by a digit) and
"instancesVar" (variable with the pool size). Each pass resolves the pool scope and requires queueVar == 0,
or busy pool runners <= floor(0.75 * instancesVar) when the queue is stale (over 10 min) or missing at organization level.
No file -> no capacity check (GitHub-hosted runners).
The optional "pressureVar" names a variable holding the pool load (0 to 1), updated by the pool's
monitor. Use `ci_capacity.py rerun` with the same config to check for capacity before rerunning CI.
The optional "owners" lists organizations whose pools are read at organization level. For other owners,
repositories with their own runners use repository variables, hosted repositories skip the check, and
unlisted organization pools stop the merge.
--follow-deploy: after the merge, follow the workflow runs of the merge commit (events push and workflow_run, so a
deploy and the E2E run it chains); all completed and nothing new for --deploy-settle seconds -> done; a red run exits
8, runs still open after --deploy-max-min exit 9, no run at all within 4 x --deploy-settle means nothing deploys it.
--no-pr-ci (only for a repo whose PRs run no CI): a PR head with zero check runs counts
as green when also no check suite counts (suite_counts), no legacy status exists and no workflow file at the PR head
(contents/.github/workflows?ref=<sha>, each file read) triggers on `pull_request` or `pull_request_target`; the same
check runs on the PR's base SHA (`pull_request_target` runs the base's workflows); a missing directory (404) means
no workflows (the token already needs contents access to read the PR, so a 404 is not a hidden repo); a file that
mentions `pull_request` anywhere, is unreadable or not a regular file (any-case .yml/.yaml entry), whose `on:` is not
in the simple whitelisted forms (check_triggers), or whose `push` may run on a PR branch (allowed: `branches:` naming
exactly the base branch, or only `tags:`/`tags-ignore:`) exits 7. Any existing check run is judged as
without the flag (red stays red, pending pending). The branch is kept (no --delete-branch). --dry-run does all but the merge.

Exit codes: 0 merged (or dry-run ok; with --follow-deploy: deploy green or none), 1 the REST merge itself failed, 2 usage
(also an explicit --evidence-script inside --repo, or a base branch without a readable check-evidence.py when the default lies in --repo),
3 merge conflict with the base branch (mergeable_state dirty, checked first and after a refused merge), 4 CI red (also a job the evidence names), 5 CI or capacity not ready within
--max-min or GitHub rate limited until then ("rate limited"), 6 evidence check failed (also a named CI job with no passed run) or PR head/base not fetchable, 7 variable, runner list, PR head or (--no-pr-ci) a workflow file unreadable (never merges blind), 8 a deploy run of
the merge commit red, 9 deploy runs not finished within --deploy-max-min, 10 GitHub refused the merge for a status check
again although every check it names and every reported check passed (above; a person fixes the rule or the workflow;
the helper never forces a merge, no admin override); 128+N stopped by signal N (SIGHUP 129, SIGINT 130, SIGTERM 143: a
task stopped or timed out) — its temporary directories, PR worktree and refs/mwg/ refs are removed first; a merge it
already printed as `merged` stands; after `the merge request was sent` check the PR first, else start it again.
--evidence-script: default check-evidence.py beside this script. When that lies inside --repo (the helper runs from the
checkout it merges for, e.g. the skill repo itself) and the option is not given, the helper fetches origin's base branch
of the PR and writes check-evidence.py (plus the quality-register.py it loads, when the base has it) from there into a
private temporary directory (removed at the end), prints `evidence script: from origin/<base> (default lies inside
--repo)`, and runs that copy: never the PR head's or the working folder's. An explicit path inside --repo exits 2, and
so does a base that cannot be fetched or has no readable script there. This helper imports ci_capacity.py from its
own folder. The trust is the base branch's: for a PR stacked on another feature branch that is the stacked
branch's copy, as for the rest of the base-branch evidence rules.
Merge window (--pr more than once; not with --head or --phase-file): every PR is checked as with --dry-run
(capacity left out), in the given order; one that fails leaves the window with its own exit code. The ready ones
are merged on a scratch tree first (git merge-tree, base branch then each PR head): a PR that conflicts with an
earlier one leaves with exit 3 and names it. Then they are merged one after another; every merge but the last
carries `[skip ci]` in its message (REST commit_message: a first line `[skip ci]`, then the body GitHub writes by
default, co-author trailers last), so only the last push runs CI and the deploy, for the window's final state, and
only that merge waits for capacity. GitHub honours skip instructions only for push and pull_request, and only for
the commit that holds them; a push workflow's `paths`/`paths-ignore` filter compares just that push's own commits,
so it would miss the skipped merges' changes: with any such filter in a workflow at the base or a PR head (or one
unreadable), or with rebase merges (no merge message), no merge skips and main's concurrency group keeps only the
newest pending run. When a later merge fails after a skipped one, a PR with an empty commit on the base branch's
tip (branch mwg-window-<ms>, removed afterwards) runs CI and the deploy for the merged state. --follow-deploy
follows the last merge commit only. Output: one line `summary: #<n> exit <code>` per PR (the code as if that PR
had been merged alone: 0, or why it was left out; the merged ones carry the deploy's code and ` sha <last merge>`,
the state CI and the deploy ran for), in --pr order; the
exit code is the first non-zero of them, else 0. A red deploy (8) prints no summary for the merged PRs but one
line `bisect: <command>` instead, to be run like the window.
--bisect BASE_SHA (the window's base, from that line; needs PR CI, so not with --no-pr-ci): for k merges of the
--pr list (in merge order, each merged) a probe PR (draft, branch mwg-probe-<ms>, closed and removed after its CI)
holds main's tree after those k merges as one commit on main's tip; its PR CI tells green or red. First the full
state (red = reproduced), then a binary search, then the base when the first PR is in question. Prints
`culprit: #<n>` and one `summary:` line per PR: the culprit exit 8, the others 0. Not reproducible by PR CI (the
deploy or its environment), or red already at the base: the last PR carries exit 8 (one debugging task). Exit 8
with a verdict, 5 when the probes' CI does not end within --max-min, 7 unreadable. Capacity is checked before each
probe.
--follow-deploy treats a cancelled run as replaced when a newer run of the same workflow on the same branch exists
for a newer commit (a concurrency group keeps one pending run: a newer push cancels it): it follows that one.
The merge is pinned: the head SHA seen green is the one evidence-checked and the one passed
as `sha=` to the REST merge (like --match-head-commit); if the head moves, or the merge answers 409
"Head branch was modified", everything starts over.
"""
import argparse
import base64
import datetime
import json
import os
import random
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if not os.path.isfile(os.path.join(SCRIPT_DIR, "ci_capacity.py")):
    print("merge-when-green: ci_capacity.py missing beside this script", file=sys.stderr)
    sys.exit(2)
sys.path.insert(0, SCRIPT_DIR)
import ci_capacity
from ci_capacity import repo_slug

GH = os.environ.get("DEV_GH_BIN", "gh")
CFG = {}  # --ci-config: queueVar, runnerPrefix, instancesVar, optional pressureVar and owners
RL_RE = re.compile(r"rate[ _]limit", re.I)
RED_CONCLUSIONS = {"failure", "cancelled", "timed_out", "action_required", "startup_failure"}
OK_CONCLUSIONS = {"success", "neutral", "skipped"}
DEADLINE = float("inf")  # monotonic time at which --max-min runs out
RL_BASE = 60.0  # minimum / first backoff (s) on a rate limit
RL_COUNT = 0  # rate-limit waits so far: a wait makes earlier capacity readings stale


class RateLimited(Exception):
    """GitHub kept rate limiting us until --max-min ran out."""


class Resp:
    def __init__(self, rc, status, headers, body, err):
        self.rc, self.status, self.headers, self.body, self.err = rc, status, headers, body, err
        self.limited = False  # api(once=True): rate limited, waited, not retried


def parse_resp(p):
    out = p.stdout
    status, headers, body = 0, {}, out
    m = re.match(r"HTTP/\S+ (\d+)", out)
    if m:  # `gh api -i`: status line, headers, blank line, body
        status = int(m.group(1))
        parts = re.split(r"\r?\n\r?\n", out, maxsplit=1)
        head, body = parts[0], (parts[1] if len(parts) > 1 else "")
        for line in head.splitlines()[1:]:
            k, _, v = line.partition(":")
            headers[k.strip().lower()] = v.strip()
    return Resp(p.returncode, status, headers, body, p.stderr)


def is_rate_limit(r):
    """Only 403/429 count: with the message, or x-ratelimit-remaining 0 (429 always)."""
    if not r.rc or r.status not in (403, 429):
        return False
    return (r.status == 429 or r.headers.get("x-ratelimit-remaining") == "0"
            or bool(RL_RE.search(r.body) or RL_RE.search(r.err)))


def rate_wait(r, attempt):
    """Seconds to wait: at least the base backoff (with jitter), longer if the headers say so."""
    jitter = random.uniform(1.0, 1.25)
    ra = r.headers.get("retry-after", "")
    reset = r.headers.get("x-ratelimit-reset", "")
    if ra.isdigit():
        hdr = float(ra)
    elif reset.isdigit() and r.headers.get("x-ratelimit-remaining") == "0":
        hdr = max(0.0, float(reset) - time.time()) + 1
    else:
        return RL_BASE * 2 ** attempt * jitter
    return max(hdr, RL_BASE * jitter)


def api(*args, once=False):
    """`gh api -i ARGS`; a rate limit is waited out (reset header, else exponential backoff) and the
    same call retried until DEADLINE; a wait longer than the remaining time raises RateLimited at
    once. once=True: wait but do not retry (Resp.limited), so the caller can re-check first.
    Never returned as an ordinary error."""
    global RL_COUNT
    attempt = 0
    while True:
        r = parse_resp(gh("api", "-i", *args))
        if not is_rate_limit(r):
            return r
        wait = rate_wait(r, attempt)
        if wait >= DEADLINE - time.monotonic():
            raise RateLimited()
        say(f"GitHub rate limit, waiting {wait:.1f}s")
        time.sleep(wait)
        RL_COUNT += 1
        if once:
            r.limited = True
            return r
        attempt += 1


def gh(*args, cwd=None):
    return subprocess.run([GH, *args], capture_output=True, text=True, cwd=cwd)


def say(msg):
    print(f"merge-when-green: {msg}", flush=True)


def pages(path, key):
    """(all items of a paginated REST list, its total_count or None), None when unreadable."""
    items, total = [], None
    for page in range(1, 51):
        r = api(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        try:
            if r.rc:
                return None
            obj = json.loads(r.body)
            data = obj[key]
        except (ValueError, KeyError, TypeError):
            return None
        if not isinstance(data, list):
            return None
        total = obj.get("total_count", total)
        items += data
        if len(data) < 100:
            return items, total
    return None


def capacity_variable(path):
    response = api(path)
    return None if response.rc else ci_capacity.json_object(response.body)


def capacity_ok(scope, *, second=False):
    free, detail = ci_capacity.merge(scope, CFG, capacity_variable, pages)
    if free is False:
        waiting(f"capacity — {detail}")
    elif free is None:
        if second and scope.label == "organization":
            detail = "runner list unreadable on second check"
        say(f"{detail} -> no merge")
    return free


DEPLOY_EVENTS = {"push", "workflow_run"}  # runs a merge starts or chains; manual, scheduled and PR runs are not its deploy


def follow_deploy(slug, sha, a):
    """Follow the workflow runs of the merge commit until they end (exit code as in the docstring)."""
    global DEADLINE
    start, quiet_since, seen = time.monotonic(), None, 0
    DEADLINE = start + a.deploy_max_min * 60  # a rate-limit wait may use the deploy budget, not the merge's
    while True:
        got = pages(f"repos/{slug}/actions/runs?head_sha={sha}", "workflow_runs")
        if got is None:
            say("workflow runs of the merge commit unreadable")
            return 7
        runs = [r for r in got[0] if r.get("event") in DEPLOY_EVENTS]
        waited = time.monotonic() - start
        if not runs and waited >= 4 * a.deploy_settle:
            say(f"no deploy run for {sha} -> nothing deploys this merge")
            return 0
        if runs and all(r.get("status") == "completed" for r in runs):
            bad = [r for r in runs if r.get("conclusion") not in OK_CONCLUSIONS]
            newer = [superseded(slug, sha, r) for r in bad] if bad else []
            if bad and all(newer):  # main's concurrency group replaced them: the newer run holds this merge too
                nxt = max(newer, key=lambda r: r.get("run_number", 0))
                say(f"deploy run(s) of {sha[:7]} cancelled, superseded by run {nxt.get('run_number')} of "
                    f"{nxt['head_sha'][:7]} on {nxt.get('head_branch')} -> following that")
                sha, quiet_since, seen = nxt["head_sha"], None, 0
                time.sleep(a.poll)
                continue
            red = [r.get("name", "?") for r in bad]
            if red:
                say(f"deploy red for {sha}: {', '.join(red)}")
                return 8
            if quiet_since is None or len(runs) != seen:
                quiet_since, seen = time.monotonic(), len(runs)
            if time.monotonic() - quiet_since >= a.deploy_settle:
                if all(r.get("conclusion") == "skipped" for r in runs):  # jobs' `if:` false: nothing deployed
                    say(f"every deploy run skipped for {sha} ({len(runs)} run(s)) -> nothing deploys this merge")
                else:
                    say(f"deploy green for {sha} ({len(runs)} run(s))")
                return 0
        else:
            quiet_since = None
        if waited >= a.deploy_max_min * 60:
            say(f"deploy runs of {sha} not finished within --deploy-max-min")
            return 9
        time.sleep(a.poll)


def superseded(slug, sha, wr):
    """The newer run of the same workflow on the same branch that replaced a cancelled run `wr` (a concurrency group
    keeps one pending run: a newer push cancels it), or None."""
    wid, branch, num = wr.get("workflow_id"), wr.get("head_branch"), wr.get("run_number")
    if wr.get("conclusion") != "cancelled" or wid is None or not branch or not isinstance(num, int):
        return None
    r = api(f"repos/{slug}/actions/workflows/{wid}/runs?branch={branch}&event={wr.get('event', 'push')}&per_page=30")
    try:
        later = [x for x in json.loads(r.body)["workflow_runs"] if not r.rc
                 and isinstance(x.get("run_number"), int) and x["run_number"] > num
                 and x.get("head_sha") and x["head_sha"] != sha and x.get("head_branch") == branch]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return max(later, key=lambda x: x["run_number"]) if later else None


EMPTY_SUITE_GRACE_MIN = 10  # set from --empty-suite-grace-min


def suite_counts(suite):
    """A non-completed suite blocks unless it is a third-party app's empty suite that is older than the grace
    period (claude, sentry, cursor leave empty queued suites forever). Fail closed: GitHub Actions suites
    always count (they exist before their runs); a missing or non-int run count, or a missing or unparsable
    created_at, blocks; so does a young empty suite (a CI app may still add its runs)."""
    if (suite.get("app") or {}).get("slug") == "github-actions":
        return True
    n = suite.get("latest_check_runs_count")
    if type(n) is not int or n != 0:
        return True
    try:
        created = datetime.datetime.fromisoformat(str(suite["created_at"]).replace("Z", "+00:00"))
        if created.tzinfo is None:
            return True
        age = (datetime.datetime.now(datetime.timezone.utc) - created).total_seconds()
    except (KeyError, ValueError, TypeError):
        return True
    return age < EMPTY_SUITE_GRACE_MIN * 60


PR_TRIGGER = "pull_request"  # check_triggers() verdict: the file mentions a pull request trigger
_ID, _PLAIN, _GLOB = r"[A-Za-z_][A-Za-z0-9_-]*", r"[A-Za-z0-9_./-]+", r"[A-Za-z0-9_./*-]+"
_CRON, _TEXT, _NUM = r"[0-9*/,\- ]+", r"[A-Za-z0-9 _./:,()-]*", r"-?[0-9]+(?:\.[0-9]+)?"
_ROOT_KEY = re.compile(rf"""({_ID}|"on"|'on'):(?: .*)?""")  # every column-0 content line of the file
_INLINE = re.compile(rf"(?P<one>{_ID})|\[ *(?P<list>{_ID}(?: *, *{_ID})*) *\]")  # shapes a, b
_EVENT = re.compile(rf"(?P<ind> +)(?P<key>{_ID}):(?: +(?:{_ID}|{_NUM}))?")  # shapes c, d
_ITEM = re.compile(rf"""( +)- +(?:(?P<v>{_PLAIN})|'(?P<sq>{_GLOB})'|"(?P<dq>{_GLOB})"|cron: +'{_CRON}'|cron: +"{_CRON}")""")  # f-h
# One flow-list item: plain, or a glob in single or double quotes (`tags: ["v*"]`, the quoted form of `- "v*"`).
_FLOW_ITEM = rf"""(?:{_PLAIN}|'{_GLOB}'|"{_GLOB}")"""
_NESTED = re.compile(" +(?:" + "|".join((  # shapes e and i (no re.X: its spaces are significant here)
    rf"{_ID}: +\[ *{_FLOW_ITEM}(?: *, *{_FLOW_ITEM})* *\]", rf"{_ID}: +'{_TEXT}'", rf'{_ID}: +"{_TEXT}"')) + ")")
_BARE = re.compile(rf" +{_ID}:")
_FLOW_LIST = re.compile(rf"\[ *({_FLOW_ITEM}(?: *, *{_FLOW_ITEM})*) *\]")
_OPAQUE_EVENTS = {"workflow_dispatch", "workflow_call"}  # bodies: any content, but each line closed (_OPAQUE)
# One body line: optional `- `, optional `key:`, then nothing, a quoted scalar closed on this line, a plain scalar not
# starting with an indicator and without `: ` or `#`, or a one-line `[a, b]` of plain items; never another flow
# collection, block scalar, anchor, alias, tag, `?` or `<<`: each could open a node that reaches past the event's
# indent, even past a column-0 line.
_SCALAR = rf"""(?:'(?:[^']|'')*'|"(?:[^"\\]|\\.)*"|(?:[^\s'"\[\]{{}}|>&*!%@`#,?:-]|[-?](?=\S))(?:[^:#]|:(?=\S))*?)"""
_OPAQUE = re.compile(rf" +(?:- +)?(?:{_ID}:(?: +(?:{_SCALAR}|{_FLOW_LIST.pattern}))?|{_SCALAR})?(?: +#.*)?")
_PUSH_KEYS = {"branches", "tags", "tags-ignore", "paths", "paths-ignore"}
_BAD_CHARS = re.compile("[\x00-\x09\x0b-\x1f\x7f\x85\u2028\u2029\ufeff]")  # tabs, CR, other line breaks, BOM


def _strip_comment(s):
    """Drop a trailing ` # comment`, but only when no quote precedes it (else the `#` stays and fails the shape)."""
    m = re.search(r" #", s)
    return (s[:m.start()] if m and not re.search(r"""['"]""", s[:m.start()]) else s).rstrip(" ")


def check_triggers(text, base_ref):
    """Trigger verdict of one workflow file by a strict whitelist, not a YAML parser: PR_TRIGGER if the text mentions
    `pull_request` anywhere (any case, comments too); else the event names if it is one block-style document with a
    single column-0 `on:`/`"on":`/`'on':`/`true:` whose value uses only simple line shapes (see _INLINE, _EVENT,
    _NESTED, _ITEM; a bare `workflow_dispatch:`/`workflow_call:` body is skipped) and whose `push`, if any, is limited to base_ref or to tags (_push_only_on); anything else (bare
    push, flow maps, anchors, aliases, tags, block scalars, escapes, tabs) is None: cannot verify."""
    if PR_TRIGGER in text.lower():
        return PR_TRIGGER
    text = text.replace("\r\n", "\n")
    if _BAD_CHARS.search(text):
        return None
    lines, started, root, keys = text.split("\n"), False, False, []
    for i, line in enumerate(lines):
        if not line.strip(" ") or line.lstrip(" ").startswith("#"):
            continue
        if line.startswith(" "):
            if not root:
                return None  # indented root: a column-0 line could sit inside one of its quoted scalars
            continue
        if line.rstrip(" ") == "---" and not started:
            started = True  # explicit start of the only document (a second `---` fails _ROOT_KEY below)
            continue
        started = root = True
        m = _ROOT_KEY.fullmatch(line)
        if not m:
            return None  # flow root, `?`, `<<`, alias, anchor, tag, directive, `...`, second document, quoted key
        if m.group(1).strip("'\"").lower() in ("on", "true", "yes", "y"):
            keys.append(i)
    if len(keys) != 1 or not re.match(r"""(on|"on"|'on'|true):""", lines[keys[0]]):
        return None  # no trigger key, a duplicate (which one wins is parser-specific) or a YAML 1.1 spelling
    first = keys[0]
    inline = _strip_comment(lines[first].split(":", 1)[1]).strip(" ")
    region = []
    for line in lines[first + 1:]:
        if line.strip(" ") and not line.startswith(" ") and not line.startswith("#"):
            break
        if line.strip(" ") and not line.lstrip(" ").startswith("#"):
            region.append(_strip_comment(line))
    if inline:
        m = _INLINE.fullmatch(inline)
        if region or not m:
            return None
        events = {m.group("one")} if m.group("one") else set(re.split(r" *, *", m.group("list")))
        return None if "push" in events else events  # a bare push runs on every branch, PR branches too
    if not region:
        return None
    events, top, prev, push, opaque = set(), min(_indent(r) for r in region), None, None, False
    for n, r in enumerate(region):
        e = _EVENT.fullmatch(r)
        if opaque and _indent(r) > top:
            if not _OPAQUE.fullmatch(r):
                return None
            continue  # a workflow_dispatch/workflow_call body (inputs, secrets): it never runs on a PR or push
        opaque = False
        if _indent(r) == top:
            if _ITEM.fullmatch(r) and prev in ("bare", "item"):
                prev = "item"  # compact list at its key's indent (`schedule:` / `- cron: ...`)
                continue
            if not e or e.group("key") in events:
                return None  # an event is `name:` or `name: value` at the first nesting level, each once
            events.add(e.group("key"))
            prev = "bare" if _BARE.fullmatch(r) else "value"
            opaque = prev == "bare" and e.group("key") in _OPAQUE_EVENTS
            if e.group("key") == "push":
                push = n
        elif not (e or _ITEM.fullmatch(r) or _NESTED.fullmatch(r)):
            return None
    if any(e.lower().startswith(PR_TRIGGER) for e in events):
        return PR_TRIGGER
    if push is not None and not _push_only_on(region, push, top, base_ref):
        return None
    return events


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _push_only_on(region, at, top, base_ref):
    """True when the `push:` block at region[at] can only run on base_ref or on tags: `branches:` (flow, block or
    compact list) naming exactly base_ref, or no branch filter but `tags:`/`tags-ignore:`. Anything else: False."""
    if not base_ref or not _BARE.fullmatch(region[at]):
        return False
    block = []
    for r in region[at + 1:]:
        if _indent(r) <= top:
            break
        block.append(r)
    if not block:
        return False
    child, keys = min(_indent(r) for r in block), {}
    for r in block:
        if _indent(r) == child and not _ITEM.fullmatch(r):
            m = re.fullmatch(rf" +({_ID}):(?: +(.*))?", r)
            if not m or m.group(1) in keys or m.group(1) not in _PUSH_KEYS:
                return False  # branches-ignore, an unknown filter, a duplicate or a list as the push value
            key = m.group(1)
            keys[key] = (m.group(2), [])
        elif not keys:
            return False
        else:
            keys[key][1].append(r)
    if "branches" in keys:
        value, rows = keys["branches"]
        if value:
            m = _FLOW_LIST.fullmatch(value)
            if rows or not m:
                return False
            items = [i.strip("'\"") for i in re.split(r" *, *", m.group(1))]
        else:
            if not rows or len({_indent(r) for r in rows}) != 1:
                return False
            items = []
            for r in rows:
                m = _ITEM.fullmatch(r)
                item = m and (m.group("v") or m.group("sq") or m.group("dq"))
                if not item:
                    return False
                items.append(item)
        return all(i == base_ref for i in items)
    return "tags" in keys or "tags-ignore" in keys


def pr_trigger_workflow(slug, sha, base_ref, where=""):
    """None when no workflow file at sha triggers on a pull request, else a message (a file name with the
    trigger, or why a file could not be read or parsed: the caller must not merge)."""
    d = api(f"repos/{slug}/contents/.github/workflows?ref={sha}")
    if d.status == 404:
        return None
    try:
        entries = json.loads(d.body)
        if d.rc or not isinstance(entries, list):
            raise ValueError
        files = [e for e in entries if e["name"].lower().endswith((".yml", ".yaml"))]
    except (ValueError, KeyError, TypeError, AttributeError):
        return f"cannot read {where}.github/workflows"
    odd = [e["name"] for e in files if e.get("type") != "file"]
    if odd:
        return f"cannot verify {where}workflow entry {odd[0]} (not a regular file)"
    files = [e["name"] for e in files]
    for name in files:
        f = api(f"repos/{slug}/contents/.github/workflows/{name}?ref={sha}")
        try:
            if f.rc:
                raise ValueError
            obj = json.loads(f.body)
            text = base64.b64decode(obj["content"]).decode("utf-8") if obj.get("encoding") == "base64" else None
        except (ValueError, KeyError, TypeError, AttributeError):
            text = None
        if text is None:
            return f"cannot read {where}workflow file {name}"
        ev = check_triggers(text, base_ref)
        if ev == PR_TRIGGER:
            return f"{where}workflow file {name} mentions pull_request (counted as a PR trigger)"
        if ev is None:
            return (f"cannot verify the `on:` trigger of {where}workflow file {name} "
                    "(only the simple trigger forms, push only on the base branch or on tags)")
    return None


SAFE_EVENTS = frozenset({"workflow_dispatch", "schedule", "repository_dispatch", "workflow_call"})


def merge_triggers_ci(slug, ref, base_ref):
    """False only when the merge can start no workflow: no `.github/workflows` at ref, or every file's `on:` is
    verified (check_triggers) and names only SAFE_EVENTS (an allowlist). Anything unreadable or unverifiable: True.
    The capacity rule covers only a merge that triggers CI or a deploy."""
    d = api(f"repos/{slug}/contents/.github/workflows?ref={ref}")
    if d.status == 404:
        return False
    try:
        entries = json.loads(d.body)
        if d.rc or not isinstance(entries, list):
            return True
    except (ValueError, TypeError):
        return True
    for e in entries:
        if not str(e.get("name", "")).lower().endswith((".yml", ".yaml")):
            continue
        if e.get("type") != "file":
            return True
        f = api(f"repos/{slug}/contents/.github/workflows/{e['name']}?ref={ref}")
        try:
            obj = json.loads(f.body)
            text = base64.b64decode(obj["content"]).decode("utf-8") if not f.rc and obj.get("encoding") == "base64" else None
        except (ValueError, KeyError, TypeError, AttributeError):
            text = None
        ev = check_triggers(text, base_ref) if text is not None else None
        if not isinstance(ev, (set, frozenset, list)) or not set(ev) <= SAFE_EVENTS:
            return True
    return False


# Ruleset rule types that add no check of their own; any other (workflows, code_scanning, required_deployments,
# merge_queue, one GitHub adds later) may block a merge on something that is no required status check -> every
# check counts.
PLAIN_RULES = {"pull_request", "required_status_checks", "non_fast_forward", "deletion", "creation", "update",
               "required_linear_history", "required_signatures", "commit_message_pattern",
               "commit_author_email_pattern", "committer_email_pattern", "branch_name_pattern", "tag_name_pattern",
               "copilot_code_review", "file_path_restriction", "file_extension_restriction", "max_file_size",
               "max_file_path_length"}
DISTRUST = set()  # base refs whose required checks proved incomplete (a merge refused for a status check)
NAMED = {}  # base ref -> check names GitHub gave when it refused a merge for a status check (must be reported)
STALE_REFUSAL = {}  # base ref -> (head sha, names) of a refusal that gave nothing new to wait for
SAID = set()  # messages said once per run (tell)
CI_WHY = ""  # what a pending ci_state() waits for
# Jobs the evidence names as the full run (`full: CI <job>`, gate.md "Local or CI"), collected by evidence():
# each must have passed on the head, required check or not. A SHA there (older gates) names no job.
CI_JOBS = set()
CI_JOBS_MISSED = {}  # head sha -> polls on which a named job had no passed run (one miss is no verdict)
CI_ITEM_RX = re.compile(r"(?m)^\s*- \[[xX]\] (.*)$")  # a ticked checklist item
CI_JOB_RX = re.compile(r"\bfull: CI\s+([^;,@\n]+?)\s*(?=[;,@]|$)")  # every one of an item, not only the first


def collect_ci_jobs(path):
    try:
        text = open(path, encoding="utf-8").read()
    except OSError:
        return
    CI_JOBS.update(j for item in CI_ITEM_RX.findall(text) for j in CI_JOB_RX.findall(item)
                   if not re.fullmatch(r"[0-9a-f]{7,40}", j))


def ci_jobs_state(slug, sha):
    """green / pending / red <why> / missing <why> for the jobs in CI_JOBS on the head: every run of the job's
    name (a matrix job: `<job> (…)`) completed with success; red, or none or only skipped once all are done -> no."""
    got = pages(f"repos/{slug}/commits/{sha}/check-runs?filter=latest", "check_runs")
    if got is None:
        return "pending"
    runs = got[0]
    bad, open_, missing = [], [], []
    for job in sorted(CI_JOBS):
        j = job.casefold()
        rs = [r for r in runs if (r.get("name") or "").casefold() == j  # a matrix job; a reusable workflow's jobs
              or (r.get("name") or "").casefold().startswith((j + " (", j + " / "))]
        if any(r.get("status") != "completed" for r in rs):
            open_.append(job)
        elif any(r.get("conclusion") in RED_CONCLUSIONS for r in rs):
            bad.append(f"full: CI {job} ({', '.join(sorted({r.get('conclusion') for r in rs} - {'success'}))})")
        elif not rs or any(r.get("conclusion") != "success" for r in rs):
            missing.append(f"full: CI {job} ({'no run' if not rs else 'skipped' if all(r.get('conclusion') == 'skipped' for r in rs) else 'not passed'})")
    if bad:
        return "red " + "; ".join(bad)
    if open_:
        return "pending"
    if missing:
        # its run may still come: with the rest, after a `needs:` job, from a run queued on a concurrency group
        suites = pages(f"repos/{slug}/commits/{sha}/check-suites", "check_suites")
        CI_JOBS_MISSED[sha] = CI_JOBS_MISSED.get(sha, 0) + 1
        if (suites is None or any(r.get("status") != "completed" for r in runs) or CI_JOBS_MISSED[sha] < 2
                or any(x.get("status") != "completed" and suite_counts(x) for x in suites[0])):
            return "pending"
        return "missing " + "; ".join(missing)
    return "green"


def tell(msg):
    if msg not in SAID:
        SAID.add(msg)
        say(msg)


def required_checks(slug, base_ref):
    """([(context, app id or None)], source) of the base branch's required status checks: classic branch
    protection (repos/O/R/branches/<b>, contexts and checks) plus every active ruleset (rules/branches/<b>,
    type required_status_checks). ([], why) when there are none, (None, why) when either source is unreadable
    (no right, error, a protected branch whose protection the token may not see, a rule type that is not a plain
    one, more than 2000 rules). Only a non-empty list is used; with ([] or None) every check counts, as before.
    Read on every call (a retargeted PR, a rule changed during the wait), never cached."""
    if base_ref in DISTRUST:
        return None, "a merge was refused for a status check the rules did not show"
    ref = urllib.parse.quote(base_ref, safe="")
    found, sources = {}, []
    r = api(f"repos/{slug}/branches/{ref}")
    try:
        if r.rc:
            raise ValueError(f"branch protection unreadable (HTTP {r.status or '?'})")
        d = json.loads(r.body)
        if d.get("protected"):
            rsc = (d.get("protection") or {}).get("required_status_checks")
            if not isinstance(rsc, dict):
                raise ValueError("branch protected, its required checks not visible to this token")
            for c in rsc.get("checks") or []:
                found.setdefault((c["context"], c.get("app_id")), "branch protection")
            for c in rsc.get("contexts") or []:
                if not any(k[0] == c for k in found):
                    found.setdefault((c, None), "branch protection")
        rules, page = [], 1
        while True:
            r = api(f"repos/{slug}/rules/branches/{ref}?per_page=100&page={page}")
            if r.rc:
                raise ValueError(f"rulesets unreadable (HTTP {r.status or '?'})")
            chunk = json.loads(r.body)
            if not isinstance(chunk, list):
                raise ValueError("rulesets unreadable")
            rules += chunk
            if len(chunk) < 100:
                break
            if page >= 20:
                raise ValueError("rulesets unreadable (more than 2000 rules)")
            page += 1
        for rule in rules:
            if rule.get("type") not in PLAIN_RULES:
                raise ValueError(f"ruleset rule {rule.get('type')} may block on more than status checks")
            if rule.get("type") == "required_status_checks":
                for c in rule["parameters"]["required_status_checks"]:
                    found.setdefault((c["context"], c.get("integration_id")), "ruleset")
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        return None, (str(e) if isinstance(e, ValueError) and str(e) else "required checks unreadable")
    checks = sorted({(c, a if type(a) is int and a > 0 else None) for c, a in found}, key=lambda k: (str(k[0]), k[1] or 0))
    if any(type(c) is not str or not c for c, _ in checks):
        return None, "required checks unreadable"
    return checks, (" + ".join(sorted(set(found.values()))) if checks else "none set")


def refusal(r):
    """(message, check names) of a merge answer: the JSON message (gh prints the body; quotes escaped there),
    the names quoted after "status check" (`Required status check "e2e" is expected.`)."""
    try:
        msg = json.loads(r.body).get("message") or ""
    except (ValueError, AttributeError):
        msg = r.body or ""
    msg = str(msg).strip() or (r.err or "").strip()
    return msg, set(re.findall(r'status checks?\s+\\?"([^"\\]+)\\?"', msg, re.I))


def _named_missing(runs, statuses, base_ref):
    """The check names GitHub gave for base_ref (NAMED) that no check run or legacy status reports yet."""
    seen = {x.get("name") for x in runs} | {x.get("context") for x in statuses}
    return sorted(n for n in NAMED.get(base_ref, ()) if n not in seen)


def _run_state(r):
    """red / pending / ok for one check run."""
    if r.get("status") != "completed":
        return "pending"
    c = r.get("conclusion")
    return "red" if c in RED_CONCLUSIONS else "ok" if c in OK_CONCLUSIONS else "pending"


def _required_state(runs, statuses, required):
    """green / red / pending judged only on the required checks; optional ones are named, never block.
    A required check counts when every run of its name (from its app, if one is set) and every legacy status
    of its context (only when no app is set) passed; none reported yet -> pending. None: a check bound to an app
    is reported only as a legacy status (whose app is not shown) -> the caller counts every check."""
    global CI_WHY
    red, pending, matched = [], [], set()
    for ctx, app in required:
        rs = [r for r in runs if r.get("name") == ctx and (app is None or (r.get("app") or {}).get("id") == app)]
        if app is not None and not rs and any(x.get("context") == ctx for x in statuses):
            return None  # a legacy status bound to an app: its source is not visible here -> every check counts
        ss = [x for x in statuses if x.get("context") == ctx] if app is None else []
        matched.update(id(x) for x in rs + ss)
        states = [(_run_state(r), r.get("conclusion") or r.get("status")) for r in rs]
        states += [("red" if x.get("state") in ("failure", "error") else "ok" if x.get("state") == "success"
                    else "pending", x.get("state")) for x in ss]
        if any(s == "red" for s, _ in states):
            red.append(f"{ctx} ({', '.join(sorted({w for s, w in states if s == 'red'}))})")
        elif not states:
            pending.append(f"{ctx} not reported yet")
        elif any(s == "pending" for s, _ in states):
            pending.append(f"{ctx} ({', '.join(sorted({str(w) for s, w in states if s == 'pending'}))})")
    opt_red, opt_open = set(), set()
    for x in runs:
        if id(x) not in matched:
            st = _run_state(x)
            if st == "red":
                opt_red.add(f"{x.get('name')} ({x.get('conclusion')})")
            elif st == "pending":
                opt_open.add(f"{x.get('name')} ({x.get('conclusion') or x.get('status')})")
    for x in statuses:
        if id(x) not in matched and x.get("state") in ("failure", "error"):
            opt_red.add(f"{x.get('context')} ({x.get('state')})")
    if opt_red:
        tell(f"optional checks failed (not required, do not block): {', '.join(sorted(opt_red))}")
    if red:
        say(f"required check failed: {'; '.join(red)}")
        return "red"
    if pending:
        CI_WHY = f"required: {'; '.join(pending)}"
        return "pending"
    if opt_open:
        tell(f"optional checks not finished (not waited for): {', '.join(sorted(opt_open))}")
    return "green"


def ci_state(slug, sha, no_pr_ci=False, base_sha=None, base_ref=None):
    """green / red / pending from check runs, check suites (all pages) and the combined legacy status.
    With required status checks on the base branch (required_checks: branch protection, rulesets) only they
    count: each must be reported and pass; other checks never block, a failed one is named. Check suites
    are then not read: a required check's run is waited for by name, whichever suite it comes in.
    Without them (none set, or unreadable) every check counts:
    pending whenever a list is unreadable, incomplete (count != total_count) or empty. no_pr_ci: zero runs
    (with nothing else pending) is green if no workflow can trigger on a pull request, "unsafe" if one can or
    a workflow file cannot be read."""
    global CI_WHY
    CI_WHY = ""
    base = f"repos/{slug}/commits/{sha}"
    required, source = required_checks(slug, base_ref) if base_ref else (None, "base branch unknown")
    if required:
        tell(f"required checks on {base_ref} ({source}): {', '.join(c for c, _ in required)}")
        runs = pages(f"{base}/check-runs?filter=latest", "check_runs")
        st = api(f"{base}/status?per_page=100")
        try:
            if runs is None or st.rc:
                return "pending"
            runs, rtotal = runs
            status = json.loads(st.body)
            statuses = status.get("statuses") or []
            if (rtotal is not None and rtotal != len(runs)) or (status.get("total_count") or 0) > len(statuses):
                CI_WHY = "check list incomplete"
                return "pending"
            verdict = _required_state(runs, statuses, required)
        except (ValueError, KeyError, TypeError, AttributeError):
            return "pending"
        if verdict:
            return verdict
        source = "a required check bound to an app is reported only as a legacy status"
    tell(f"required checks of {base_ref or 'the base branch'}: {source} -> every check counts")
    runs = pages(f"{base}/check-runs?filter=latest", "check_runs")
    suites = pages(f"{base}/check-suites", "check_suites")
    st = api(f"{base}/status?per_page=100")
    try:
        if runs is None or suites is None or st.rc:
            return "pending"
        status = json.loads(st.body)
        legacy = status["state"] if status.get("total_count") else None  # no statuses: ignore
        runs, rtotal = runs
        suites, stotal = suites
        done = [r.get("conclusion") for r in runs if r.get("status") == "completed"]
        if any(c in RED_CONCLUSIONS for c in done) or legacy in ("failure", "error"):
            return "red"
        if ((not runs and not no_pr_ci) or len(done) < len(runs) or any(c not in OK_CONCLUSIONS for c in done)
                or legacy not in (None, "success")
                or any(x.get("status") != "completed" and suite_counts(x) for x in suites)
                or (rtotal is not None and rtotal != len(runs)) or (stotal is not None and stotal != len(suites))):
            return "pending"
        missing = _named_missing(runs, status.get("statuses") or [], base_ref)
        if missing:  # every check counts, but only reported ones: wait for those GitHub said it requires
            CI_WHY = (f"GitHub requires {', '.join(missing)} (named when it refused the merge): not reported yet"
                      + ("; status list incomplete" if (status.get("total_count") or 0) > len(status.get("statuses") or []) else ""))
            return "pending"
        if runs and all(c == "skipped" for c in done) and legacy is None:
            # GitHub merges it (a skipped job counts as passed: a path-filtered docs-only PR), so does this helper —
            # never silently: nothing tested the head (ci-watch.sh calls such a SHA `none`, never green)
            tell("every check run skipped: nothing tested the head (merging as GitHub allows)")
        if not runs and no_pr_ci:
            # the base too: a pull_request_target workflow runs from the base branch, not from the PR head
            why = (pr_trigger_workflow(slug, sha, base_ref)
                   or (pr_trigger_workflow(slug, base_sha, base_ref, "base ") if base_sha else None))
            if why:
                say(f"--no-pr-ci: {why} -> no merge")
                return "unsafe"
        return "green"
    except (ValueError, KeyError, TypeError, AttributeError):
        return "pending"


def pr_info(slug, pr):
    """(head sha, base ref, mergeable_state, base sha) of the PR or None when unreadable."""
    r = api(f"repos/{slug}/pulls/{pr}")
    try:
        d = json.loads(r.body)
        return (d["head"]["sha"], d["base"]["ref"], d.get("mergeable_state"), d["base"]["sha"]) if not r.rc else None
    except (ValueError, KeyError, TypeError):
        return None


def pr_merged(slug, pr):
    """True when GitHub reports the PR merged, False when not, None when unreadable."""
    r = api(f"repos/{slug}/pulls/{pr}")
    try:
        return bool(json.loads(r.body)["merged"]) if not r.rc else None
    except (ValueError, KeyError, TypeError):
        return None


METHODS = (("squash", "allow_squash_merge"), ("merge", "allow_merge_commit"), ("rebase", "allow_rebase_merge"))
REFUSED_METHOD = re.compile(r"(squash merges|merge commits|rebase merges) are not allowed", re.I)


def merge_methods(slug):
    """The repo's allowed merge methods, squash first; all three when the settings are unreadable."""
    r = api(f"repos/{slug}")
    try:
        d = json.loads(r.body) if not r.rc else {}
    except ValueError:
        d = {}
    allowed = [m for m, flag in METHODS if d.get(flag) is not False] if isinstance(d, dict) else []
    return allowed or [m for m, _ in METHODS]


def update_branch(slug, pr, sha):
    """Bring a `behind` PR up to date with its base. True when GitHub accepted it (or the head moved)."""
    r = api("-X", "PUT", f"repos/{slug}/pulls/{pr}/update-branch", "-f", f"expected_head_sha={sha}")
    if not r.rc or r.status == 422:  # 422: the head moved meanwhile; start over either way
        return True
    say(f"cannot update the branch (HTTP {r.status}): {(r.err or r.body).strip()}")
    return False


def inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


PHASE_RX = re.compile(r"(?:(.+)/)?\.dev/phase-[^/]+\.md")
CHECK_RX = re.compile(r"(?:(.+)/)?docs/gates/check-[^/]+\.md")
GATE_RX = re.compile(r"(?:(.+)/)?docs/gates/phase-[^/]+\.md")
BOOK_RX = re.compile(r"(?:.+/)?(?:ROADMAP\.md|\.dev/phase-[^/]+\.md|\.dev/\.gitkeep|docs/gates/.+|docs/quality/.+)")
STATE_STATUS_RX = re.compile(r"^ {0,3}Milestone End pending:")
STATE_PROGRESS = {"done", "progress", "fortschritt", "erledigt"}
STATE_COUNTER_RX = re.compile(r"(\s*)[0-9]+/[0-9]+(\s*)")
STATE_MARK_RX = re.compile(r"(^ *(?:\*\*)?Phase +[0-9][a-zA-Z0-9.]* +)\[[ ~!xX—]\](?![\[(])")


def merge_base(git, pr, sha, base_ref):
    """(merge base, fetched base ref) or None when the base cannot be fetched or the merge base not computed."""
    if not base_ref:
        say("evidence: cannot read the PR base branch -> no merge")
        return None
    bref = f"refs/mwg/base-{pr}"
    if git("fetch", "-q", "origin", f"+refs/heads/{base_ref}:{bref}").returncode:
        say(f"evidence: cannot fetch the base branch {base_ref} -> no merge")
        return None
    mb = git("merge-base", bref, sha)
    if mb.returncode or not mb.stdout.strip():
        say("evidence: cannot compute the merge base -> no merge")
        return None
    return mb.stdout.strip(), bref


def diff_names(git, a, b, flt):
    d = git("diff", "--name-only", "-z", "--no-renames", "--ignore-submodules=none", f"--diff-filter={flt}", a, b)
    return None if d.returncode else [f for f in d.stdout.split("\0") if f]


def run_own(cmd, sig, **kw):
    """subprocess.run in a process group of its own. On a stop signal the whole group gets `sig`, its leader is
    waited for (10 s, then SIGKILL) and what outlived it is killed before any cleanup runs, so no child of it (git's checkout, a hook, the checker's own
    git) goes on writing into the folders being removed. The child runs with the stop signals unblocked."""
    p = None
    try:
        with held():  # p is known before a stop signal can arrive
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 start_new_session=True, preexec_fn=unblock, **kw)
        out, err = p.communicate()
    except BaseException:
        if p:
            for s, wait in ((sig, 10), (signal.SIGKILL, None)):  # the second sweeps what outlived the leader
                try:
                    os.killpg(p.pid, s)
                except OSError:
                    pass
                try:
                    p.wait(timeout=wait)
                except subprocess.TimeoutExpired:
                    pass
        raise
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def run_checker(script, wt, prefix, bref, *args):
    cwd = os.path.join(wt, prefix) if prefix else wt
    tdir = os.path.join(os.path.dirname(wt), "tmp")  # inside the evidence folder: removed with it
    os.makedirs(tdir, exist_ok=True)
    env = {**os.environ, "TMPDIR": tdir, "DEV_EVIDENCE_BASE_REF": bref}
    return run_own([sys.executable, script, *args], signal.SIGKILL, cwd=cwd, env=env)


def add_worktree(repo, wt, rev):
    """`git worktree add`, stopped by SIGTERM on a stop signal: git then removes its half-made worktree itself."""
    return not run_own(["git", "-C", repo, "worktree", "add", "--detach", wt, rev], signal.SIGTERM).returncode


CHECKLIST_RX = re.compile(r"(?m)^\s*- \[[ x!]\]")


def evidence_points(git, mb, sha, deleted, changed):
    """Commits of the PR that carry gate evidence, newest first: [(commit, kind, path)].
    kind gate: the commit before the one that deleted a finished phase file (its last checklist);
    check: a `/dev check` record; repair: a '(CI repair)' checklist in docs/gates/phase-<N>.md."""
    pts = []
    for f in deleted:
        c = git("log", "-1", "--format=%H", "--diff-filter=D", f"{mb}..{sha}", "--", f).stdout.strip()
        # only a phase file the PR itself wrote before deleting it (an orphan from main is no evidence)
        if c and git("log", "-1", "--format=%H", "--diff-filter=AM", f"{mb}..{c}^", "--", f).stdout.strip():
            # a phase file without any checklist item was never gated (a renamed position stub, a split)
            if not CHECKLIST_RX.search(git("show", f"{c}^:{f}").stdout):
                say(f"evidence: {f} was deleted without a gate checklist (rename or stub) -> not a gate point")
                continue
            pts.append((c, "gate", f))
    for f in changed:
        kind = "check" if CHECK_RX.fullmatch(f) else "repair" if GATE_RX.fullmatch(f) else None
        if not kind:
            continue
        c = git("log", "-1", "--format=%H", f"{mb}..{sha}", "--", f).stdout.strip()
        if c and (kind == "check" or "(CI repair)" in git("show", f"{c}:{f}").stdout):
            pts.append((c, kind, f))
    order = git("rev-list", "--topo-order", f"{mb}..{sha}").stdout.split()
    return sorted(pts, key=lambda p: order.index(p[0]) if p[0] in order else len(order))


def point_ok(git, repo, tmp, script, bref, point):
    """Run the checker on the commit the evidence was written for."""
    c, kind, f = point
    m = (PHASE_RX if kind == "gate" else CHECK_RX if kind == "check" else GATE_RX).fullmatch(f)
    prefix = m.group(1) or ""
    at = git("rev-parse", f"{c}^").stdout.strip() if kind == "gate" else c
    wt = os.path.join(tmp, f"at-{at[:12]}")
    if not add_worktree(repo, wt, at):
        say(f"evidence: cannot check out {at[:12]}")
        return False
    try:
        p = os.path.join(wt, f)
        collect_ci_jobs(p)
        if kind == "check":
            r = run_checker(script, wt, prefix, bref, "id")
            ok = not r.returncode and r.stdout.strip() and f"@{r.stdout.strip()}" in open(p).read()
            if not ok:
                say(f"evidence: {f} names no result for the state it was committed with ({r.stdout.strip()}{r.stderr.strip()})")
            return bool(ok)
        # the gate commit itself is the last committed state of the checklist: its 'Gate commit' item may be open
        args = ["check", p, *(["--repair"] if kind == "repair" else ["--before-commit"])]
        # rules released after the evidence was written do not apply to it (check-evidence.py --as-of)
        day = git("log", "-1", "--format=%cs", at).stdout.strip()
        r = run_checker(script, wt, prefix, bref, *args, *(["--as-of", day] if day else []))
        if r.returncode and "--as-of" in r.stderr and "unrecognized" in r.stderr:  # an older checker
            r = run_checker(script, wt, prefix, bref, *args)
        if r.returncode:
            say(f"evidence check failed for {f} at {at[:12]}:\n{r.stdout}{r.stderr}")
        return not r.returncode
    finally:
        with held():
            git("worktree", "remove", "--force", wt)


def state_bookkeeping(git, since, sha, f):
    """Compare STATE.md blobs in line order so bookkeeping is independent of Git's diff hunks.

    The /dev flow writes `Milestone End pending:` lines, and projects may mirror progress counters (n/m)
    and phase marks ([x]) from ROADMAP.md in tables checked by their own tests.
    """
    # A leading colon otherwise introduces pathspec syntax.
    pathspec = f"./{f}" if f.startswith(":") else f

    def read_state(commit, *, allow_missing=False):
        entry = git("ls-tree", "--full-tree", "-z", commit, "--", pathspec)
        if entry.returncode:
            return None
        if not entry.stdout:
            return ("100644", "") if allow_missing else None
        header, _, path = entry.stdout.removesuffix("\0").partition("\t")
        if path != f:
            return None
        mode, kind, oid = header.split()
        if mode not in ("100644", "100755") or kind != "blob":
            return None
        blob = git("cat-file", "blob", oid, text=False)
        return None if blob.returncode else (mode, blob.stdout.decode())

    def columns(line):
        # Keep outer delimiters in the original line, including empty cells at either edge.
        cells = line.split("|")
        start = int(not cells[0].strip())
        end = len(cells) - int(not cells[-1].strip())
        return start, [c.strip().lower() for c in cells[start:end]]

    def state_lines(text):
        lines = text.split("\n")
        fence = None
        headers = None
        for i, line in enumerate(lines):
            if fence:
                marker, indent = fence
                close = rf" {{0,{indent + 3}}}{marker[0]}{{{len(marker)},}}[ \t]*\r?"
                if re.fullmatch(close, line):
                    fence = None
                yield line
                continue
            if match := re.match(r"( {0,3}(?:[-+*]|[0-9]+[.)]) +)? {0,3}(`{3,}|~{3,})", line):
                fence = match[2], len(match[1] or "")
            if STATE_STATUS_RX.match(line):
                if i == len(lines) - 1:
                    yield ""  # Preserve the preceding newline for an unterminated status.
                headers = None
                continue
            if fence or "|" not in line or "\\|" in line or line.startswith(("    ", "\t")):
                headers = None
                yield line
                continue
            start, labels = columns(line)
            if headers is None and i + 1 < len(lines):
                _, sep = columns(lines[i + 1])
                if (len(labels) >= 2 and len(sep) == len(labels) and set(labels) & STATE_PROGRESS
                        and all(re.fullmatch(r":?-+:?", c) for c in sep)):
                    headers = labels
                yield line
                continue
            cells = line.split("|")
            if headers and len(labels) <= len(headers):
                for col, label in enumerate(headers[:len(labels)], start):
                    cell = cells[col]
                    if label in STATE_PROGRESS and STATE_COUNTER_RX.fullmatch(cell):
                        cells[col] = STATE_COUNTER_RX.sub(r"\g<1>" + "\x00C" + r"\g<2>", cell)
                    elif label in {"notes", "status", "notizen"} and "`" not in "|".join(cells[:col]):
                        cells[col] = STATE_MARK_RX.sub(r"\g<1>" + "\x00M", cell)
            yield "|".join(cells)

    try:
        new = read_state(sha)
        if new is None:
            return False
        old = read_state(since, allow_missing=True)
    except UnicodeError:
        return False
    if old is None or old[0] != new[0] or "\x00" in old[1] or "\x00" in new[1]:
        return False
    return list(state_lines(old[1])) == list(state_lines(new[1]))


# Both scripts also run as single files. Keep this replay identical in check-evidence and merge-when-green.
def merge_projection(git, before, incoming, prior=None):
    base = [f"--merge-base={prior}"] if prior else []
    merge = git("merge-tree", "--write-tree", "--name-only", "-z", *base, before, incoming)
    if merge.returncode not in (0, 1) or not merge.stdout:
        return None
    tree, *fields = merge.stdout.split("\0")
    if merge.returncode == 0:
        return tree.strip(), set()
    if "" not in fields or not fields[0]:
        return None
    return tree.strip(), set(fields[:fields.index("")])


def replay_base(git, since, sha, merged_base):
    """Replay only the incoming base changes, including integrations on merged topic branches."""
    present = git("merge-base", "--is-ancestor", merged_base, since)
    if present.returncode == 0:
        return since, set()
    if present.returncode != 1:
        return None
    merges = git("rev-list", "--reverse", "--topo-order", "--merges", "--parents",
                 sha, f"^{since}", f"^{merged_base}")
    if merges.returncode:
        return None
    expected, prior, conflicts = since, None, set()
    for line in merges.stdout.splitlines():
        _, before, *incoming = line.split()
        for parent in incoming:
            on_base = git("merge-base", "--is-ancestor", parent, merged_base)
            if on_base.returncode == 1:
                continue
            if on_base.returncode:
                return None
            # A later base update can hide an earlier conflict in the final tree.
            actual = merge_projection(git, before, parent)
            if actual is None:
                return None
            conflicts.update(actual[1])
            if prior:
                older = git("merge-base", "--is-ancestor", parent, prior)
                if older.returncode == 0:
                    continue
                if older.returncode != 1 or git("merge-base", "--is-ancestor", prior, parent).returncode:
                    return None
            step = actual if before == expected else merge_projection(git, expected, parent, prior)
            if step is None:
                return None
            expected, extra = step
            conflicts.update(extra)
            prior = parent
    return (expected, conflicts) if prior == merged_base else None


def unchecked_changes(git, since, sha, bref):
    """Compare the head with the gate state plus the base changes actually present in the head."""
    base = git("merge-base", "--all", sha, bref)
    if base.returncode or len(base.stdout.split()) != 1 or git("merge-base", "--is-ancestor", since, sha).returncode:
        return None
    projection = replay_base(git, since, sha, base.stdout.strip())
    if projection is None:
        return None
    expected, conflicts = projection
    names = diff_names(git, expected, sha, "ACDMRT")
    if names is None:
        return None
    return sorted({f for f in conflicts if not BOOK_RX.fullmatch(f)} | {
        f for f in names if not BOOK_RX.fullmatch(f)
        and not (os.path.basename(f) == "STATE.md" and state_bookkeeping(git, expected, sha, f))
    })


def drop_worktrees(git, tmp):
    """Remove `tmp` and every worktree registered inside it — also one an interrupted `git worktree add` left
    locked ("initializing"), which `remove --force` refuses and `prune` keeps: unlocked first, pruned once gone."""
    listed = git("worktree", "list", "--porcelain").stdout.splitlines()
    for wt in (l[len("worktree "):] for l in listed if l.startswith("worktree ")):
        if inside(wt, tmp):
            git("worktree", "unlock", wt)  # fails harmlessly when not locked
            git("worktree", "remove", "--force", wt)
    shutil.rmtree(tmp, ignore_errors=True)
    git("worktree", "prune")  # a worktree whose checkout never got its .git file: its folder is gone now


def repo_relative(repo, path):
    """`path` relative to the top of the git tree of `repo` (posix), or None."""
    top = subprocess.run(["git", "-C", repo, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode or not top.stdout.strip():
        return None
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(top.stdout.strip()))
    return None if rel == ".." or rel.startswith("../") else rel.replace(os.sep, "/")


# check-evidence.py loads these from its own folder (quality-register.py: the project's quality register)
EVIDENCE_SIBLINGS = ("quality-register.py",)


def base_script(repo, pr, base, rel, dest):
    """Write check-evidence.py (and the siblings it loads) as they are on origin's `base` branch (fetched now,
    never the PR head or the working folder) into dest; returns the script path or None. Its ref is removed on
    every way out (evidence() fetches its own)."""
    ref = f"refs/mwg/base-{pr}"
    git = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True)
    drop = on_stop(lambda: git("update-ref", "-d", ref))
    try:
        if git("fetch", "-q", "origin", f"+refs/heads/{base}:{ref}").returncode:
            say(f"evidence script: cannot fetch origin/{base} -> no merge")
            return None
        folder = os.path.dirname(rel)
        path = None
        for old in os.listdir(dest):  # a retargeted PR: nothing of an earlier base stays beside the new copy
            os.unlink(os.path.join(dest, old))
        for name in ("check-evidence.py", *EVIDENCE_SIBLINGS):
            got = subprocess.run(["git", "-C", repo, "show", f"{ref}:{(folder + '/' if folder else '') + name}"],
                                 capture_output=True)
            if got.returncode:
                if name == "check-evidence.py":
                    say(f"evidence script: {rel} is not readable on origin/{base} -> no merge "
                        "(pass --evidence-script with a copy outside --repo)")
                    return None
                continue  # a sibling the base does not have: the checker only needs it for a project with a register
            with open(os.path.join(dest, name), "wb") as f:
                f.write(got.stdout)
            path = os.path.join(dest, "check-evidence.py") if name == "check-evidence.py" else path
        return path
    finally:
        drop()


def evidence(repo, pr, sha, phase_file, script, base_ref):
    """True ok/skip, False failed or unverifiable, "moved" when the PR head is no longer `sha`.
    Unfinished .dev/phase-<N>.md files the PR adds or changes are checked on the head. A finished
    phase (file deleted), a `/dev check` record or a CI-repair checklist is checked on the commit it
    was written for. The newest evidence covers its recorded state plus any cleanly inherited base changes,
    so a fix after the gate needs fresh evidence."""
    ref = f"refs/mwg/pr-{pr}"
    git = lambda *a, text=True: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=text)
    drop = None
    try:
        with held():  # created and cleaned up whole: a stop signal waits for either
            tmp = tempfile.mkdtemp(prefix="mwg-")
            drop = on_stop(lambda: (drop_worktrees(git, tmp), git("update-ref", "-d", ref),
                                    git("update-ref", "-d", f"refs/mwg/base-{pr}")))
        wt = os.path.join(tmp, "head")
        if inside(script, tmp):  # defence in depth: never run a checker from the PR worktree
            say("evidence: script lies inside the PR worktree -> no merge")
            return False
        if git("fetch", "-q", "origin", f"+pull/{pr}/head:{ref}").returncode:
            say("evidence: cannot fetch the PR head -> no merge")
            return False
        if git("rev-parse", ref).stdout.strip() != sha:
            say("PR head moved while waiting")
            return "moved"
        got = merge_base(git, pr, sha, base_ref)
        if got is None:
            return False
        mb, bref = got
        points = []
        if phase_file:
            files = [phase_file]
        else:
            changed = diff_names(git, mb, sha, "d")
            log = git("log", "--format=", "--name-only", "-z", "--no-renames", "--diff-filter=D", f"{mb}..{sha}")
            deleted = None if log.returncode else sorted(
                {f.strip("\n") for f in log.stdout.split("\0") if f.strip("\n")} - set(changed or []))
            if changed is None or deleted is None:
                say("evidence: cannot diff the PR against its merge base -> no merge")
                return False
            files = [f for f in changed if PHASE_RX.fullmatch(f)]
            points = evidence_points(git, mb, sha, [f for f in deleted if PHASE_RX.fullmatch(f)], changed)
        if not files and not points:
            say("evidence: the PR changes no .dev/phase-<N>.md and no gate record -> skipped")
            return True
        failed = [p for p in points if not point_ok(git, repo, tmp, script, bref, p)]
        if failed:
            say(f"evidence: {len(failed)} of {len(points)} evidence points failed -> no merge")
            return False
        if points:
            c, kind, _ = points[0]
            # a gate's evidence is the state before the commit that deleted the phase file: its code counts too
            since = git("rev-parse", f"{c}^").stdout.strip() if kind == "gate" else c
            late = unchecked_changes(git, since, sha, bref)
            if late is None:
                say("evidence: cannot verify changes after the gate. Review the changes since the gate and "
                    "run /dev check on the affected files (see dev-check.md) -> no merge")
                return False
            if late:
                say(f"evidence: code changed after the newest gate evidence ({points[0][0][:12]}) and no "
                    f"/dev check covers it: {', '.join(late)}. Run /dev check on these changes "
                    "(see dev-check.md for the scope after a base merge) -> no merge")
                return False
        if files:
            if not add_worktree(repo, wt, sha):
                git("worktree", "prune")
                say("evidence: cannot check out the PR head")
                return False
            for f in files:
                p = os.path.join(wt, f)
                if not os.path.isfile(p):
                    say(f"evidence: {f} does not exist in the PR head")
                    return False
                m = PHASE_RX.fullmatch(f)
                collect_ci_jobs(p)
                r = run_checker(script, wt, (m.group(1) or "") if m else "", bref, "check", p)
                if r.returncode:
                    say(f"evidence check failed for {f}:\n{r.stdout}{r.stderr}")
                    return False
        say(f"evidence ok ({', '.join(files + [p[2] for p in points])})")
        return True
    finally:
        if drop:
            drop()


WAITING = None  # the reason last printed by waiting()


def waiting(reason):
    """Name what the helper waits for, once per reason (a lead reads the output only when it ends)."""
    global WAITING
    if reason != WAITING:
        WAITING = reason
        say(f"waiting: {reason}")


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--pr", type=int, required=True, action="append", dest="prs",
                    help="repeat for a merge window: merged one after another, CI and deploy once for the last state")
    ap.add_argument("--bisect", metavar="BASE_SHA",
                    help="after a window's red deploy: find the PR (the --pr list, in merge order) that turned main red")
    ap.add_argument("--poll", type=float, default=60)
    ap.add_argument("--max-min", type=float, default=70)
    ap.add_argument("--gap", type=float, default=30, help="seconds between the two capacity checks")
    ap.add_argument("--empty-suite-grace-min", type=float, default=10,
                    help="minutes before a third-party app's empty non-completed check suite is ignored")
    ap.add_argument("--ci-config", help="capacity config (JSON); default $DEV_CI_CONFIG or ~/.config/dev/ci.json")
    ap.add_argument("--follow-deploy", action="store_true", help="after the merge, wait for the merge commit's deploy runs")
    ap.add_argument("--deploy-max-min", type=float, default=40)
    ap.add_argument("--deploy-settle", type=float, default=300, help="seconds without a new run before a green deploy counts")
    ap.add_argument("--phase-file")
    ap.add_argument("--evidence-script", help="default: check-evidence.py beside this script; when that lies inside --repo "
                    "(the helper runs from the checkout it merges for), the base branch's copy on origin")
    ap.add_argument("--no-pr-ci", action="store_true", help="repo whose PRs run no CI: zero check runs count as green if no workflow triggers on pull requests")
    ap.add_argument("--method", choices=[m for m, _ in METHODS],
                    help="merge with this method only (a project rule, a promote PR's merge commit); refused -> exit 1")
    ap.add_argument("--head", help="merge only at this PR head (the one checked or approved); another head -> exit 1")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rl-backoff", type=float, default=60, help="first backoff (s) on a rate limit without reset header")
    return ap


class Terminated(BaseException):
    """A stop signal, raised where the helper is so every `finally` removes its temporary files."""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)
MERGE = None  # "sent": the merge request is out, only the PR tells whether it merged; "merged": printed as merged


class held:
    """Stop signals wait until the block is done (creating or removing temporary files), then arrive."""

    def __enter__(self):
        self.old = signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)

    def __exit__(self, *exc):
        signal.pthread_sigmask(signal.SIG_SETMASK, self.old)


CLEANUPS = []  # registered by on_stop and not run yet


def on_stop(fn):
    """Register cleanup `fn` (inside the held() block that creates what it removes); returns the call that runs it
    once with the stop signals blocked. A signal that cuts a `finally` short before that call leaves it to main()."""
    CLEANUPS.append(fn)

    def drop():
        with held():
            if fn in CLEANUPS:
                CLEANUPS.remove(fn)
                fn()
    return drop


def unblock():
    """In a child before exec: it must not inherit the stop signals blocked."""
    signal.pthread_sigmask(signal.SIG_UNBLOCK, STOP_SIGNALS)


def stop(signum, frame):
    for s in STOP_SIGNALS:  # a second signal must not cut the cleanup short
        if signal.getsignal(s) is stop:
            signal.signal(s, signal.SIG_IGN)
    raise Terminated(signum)


def main():
    for s in STOP_SIGNALS:
        if signal.getsignal(s) is not signal.SIG_IGN:  # ignored by the caller (nohup): stays ignored
            signal.signal(s, stop)
    try:
        return helper()
    except Terminated as t:
        with held():
            while CLEANUPS:  # those a signal cut short, newest first
                CLEANUPS.pop()()
        name = signal.Signals(t.signum).name
        try:
            say(f"terminated by {name} -> stopped; temporary files removed; " + {
                "sent": "the merge request was sent: check the PR (merged or not) before starting again",
                "merged": "the PR is merged (above), only following the deploy stopped"}.get(MERGE, "nothing merged"))
        except OSError:  # the terminal that sent SIGHUP is gone: the unwritten line would fail again at exit (120)
            try:
                os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            except (OSError, ValueError):
                pass
        return 128 + t.signum


def helper():
    a = build_parser().parse_args()
    a.pr, a.skip_msg, a.no_capacity, a.merged_sha = a.prs[0], None, None, None
    if len(set(a.prs)) != len(a.prs):
        say("--pr: each PR once")
        return 2
    if (len(a.prs) > 1 or a.bisect) and (a.head or a.phase_file):
        say("--head and --phase-file name one PR: not with several --pr or --bisect")
        return 2
    if a.bisect and (a.no_pr_ci or not re.fullmatch(r"[0-9a-f]{40}", a.bisect)):
        say("--bisect needs the window's base commit (40 hex) and PR CI: probe PRs show where main turned red")
        return 2
    global EMPTY_SUITE_GRACE_MIN
    EMPTY_SUITE_GRACE_MIN = a.empty_suite_grace_min
    if not os.path.isdir(a.repo):
        say(f"--repo must be the local checkout path (a directory), not owner/name: {a.repo}")
        return 2
    explicit = a.evidence_script is not None
    a.evidence_script = os.path.abspath(os.path.expanduser(a.evidence_script or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "check-evidence.py")))
    if not os.path.isfile(a.evidence_script):
        say(f"--evidence-script is not a regular file: {a.evidence_script}")
        return 2
    a.script_from_base = None  # repo-relative path of the default script, read from the base branch instead
    if inside(a.evidence_script, a.repo):
        if explicit:
            say("--evidence-script must not lie inside --repo (a PR could replace it)")
            return 2
        a.script_from_base = repo_relative(a.repo, a.evidence_script)
        if not a.script_from_base:
            say("--evidence-script (the default beside this script) lies inside --repo but not in its git tree -> "
                "pass --evidence-script with a copy outside --repo")
            return 2
    if a.phase_file and (os.path.isabs(a.phase_file) or ".." in a.phase_file.split("/")):
        say("--phase-file must be a path inside the PR head (relative, e.g. .dev/phase-1.md)")
        return 2
    global DEADLINE, RL_BASE, CFG
    CFG = ci_capacity.load_config(a.ci_config)
    if CFG is None:
        say("capacity config missing, unreadable or incomplete (queueVar, runnerPrefix, instancesVar) -> no merge")
        return 2
    DEADLINE = time.monotonic() + a.max_min * 60
    RL_BASE = a.rl_backoff
    slug = repo_slug(a.repo)
    if not slug:
        say("cannot derive owner/repo from the origin URL -> no merge")
        return 7
    a.script_dir, a.script_from_base_said, drop = None, None, None
    try:
        if a.script_from_base:
            with held():  # private; the base's checker lives here, removed below
                a.script_dir = tempfile.mkdtemp(prefix="mwg-script-")
                drop = on_stop(lambda: shutil.rmtree(a.script_dir, ignore_errors=True))
        if a.bisect:
            return bisect(a, slug)
        return window(a, slug) if len(a.prs) > 1 else run(a, slug)
    except RateLimited:
        say("rate limited (GitHub API) until --max-min ran out -> no merge")
        return 5
    finally:
        if drop:
            drop()


def run(a, slug):
    global MERGE
    def expired(what):
        if time.monotonic() >= DEADLINE:
            say(f"{what} within --max-min")
            return True
        return False

    methods = [a.method] if a.method else merge_methods(slug)
    while True:  # one pass per observed PR head; a moved head starts over
        info = pr_info(slug, a.pr)
        if not info:
            say("cannot read the PR head -> no merge")
            return 7
        sha, base, mstate, base_sha = info
        if a.head and sha != a.head:
            say(f"PR head is {sha[:7]}, not --head {a.head[:7]} -> no merge (a new head needs a fresh check)")
            return 1
        if mstate == "dirty":  # no pull_request CI runs on a conflict; waiting never resolves it
            say(f"merge conflict with {base} (mergeable_state dirty) -> the branch must bring in {base} and resolve it")
            return 3
        s = ci_state(slug, sha, a.no_pr_ci, base_sha, base)
        if s == "unsafe":
            return 7
        if s == "red":
            again = pr_info(slug, a.pr)
            if not again or again[0] != sha:  # red belongs to a head that is gone
                say("PR head moved while reading CI -> starting over")
                if expired("head kept moving"):
                    return 5
                time.sleep(a.poll)
                continue
            say("CI red")
            return 4
        if s != "green":
            waiting(f"CI {s} on {sha[:7]}" + (f" ({CI_WHY})" if CI_WHY else ""))
            if expired("CI not green"):
                return 5
            time.sleep(a.poll)
            continue
        say(f"CI green for {sha} (mergeable_state={mstate})")
        if mstate == "behind":  # "require branches to be up to date": waiting never makes it clean
            if a.dry_run:
                say("dry run: the branch is behind its base -> would update the branch, then wait for CI again")
                return 0
            say("branch behind its base -> updating the branch, then waiting for CI again")
            if not update_branch(slug, a.pr, sha):
                return 1
            if expired("branch kept falling behind"):
                return 5
            time.sleep(a.poll)
            continue

        script = a.evidence_script
        if a.script_from_base:
            if a.script_from_base_said != base:
                say(f"evidence script: from origin/{base} (default lies inside --repo)")
                a.script_from_base_said = base
            script = base_script(a.repo, a.pr, base, a.script_from_base, a.script_dir)
            if not script:
                return 2
        CI_JOBS.clear()
        ev = evidence(a.repo, a.pr, sha, a.phase_file, script, base)
        if ev == "moved":
            if expired("head kept moving"):
                return 5
            time.sleep(a.poll)
            continue
        if not ev:
            return 6
        if CI_JOBS:  # the full run the gate left to CI must have passed, required check or not
            jobs = ci_jobs_state(slug, sha)
            if jobs.startswith("red"):
                say(f"CI red: {jobs[4:]} — the full run the evidence names")
                return 4
            if jobs.startswith("missing"):
                say(f"evidence: {jobs[8:]} — the evidence names it as the full run, but it did not pass on {sha[:7]} "
                    "-> no merge (run it, or run the full run locally under machine.py heavy run)")
                return 6
            if jobs != "green":
                waiting(f"CI job named by the evidence still running on {sha[:7]}")
                if expired("CI not green"):
                    return 5
                time.sleep(a.poll)
                continue
            say(f"full runs named by the evidence passed: {', '.join(sorted(CI_JOBS))}")

        mark = RL_COUNT
        # the tree after the merge: the PR head may add or change a workflow, so both refs must be clean
        merge_triggers_ci_needed = not a.no_capacity and (merge_triggers_ci(slug, base_sha or base, base)
                                                          or merge_triggers_ci(slug, sha, base))
        if a.no_capacity:
            say(f"{a.no_capacity} -> no capacity check")
        elif merge_triggers_ci_needed and not CFG:
            say("no capacity config -> no capacity check")
            merge_triggers_ci_needed = False
        elif not merge_triggers_ci_needed:
            say(f"the merge triggers no workflow on {base} (base and PR head: only dispatch/schedule triggers) -> no capacity check")
        else:
            scope, code, detail = ci_capacity.resolve_scope(slug, CFG, capacity_variable, pages)
            if scope is None:
                say(detail)
                if code:
                    return code
                merge_triggers_ci_needed = False
        while merge_triggers_ci_needed:
            mark = RL_COUNT  # a rate-limit wait in either capacity read (or later) makes the pair stale
            first = capacity_ok(scope)
            if first is None:
                return 7
            if first:
                time.sleep(a.gap)
                second = capacity_ok(scope, second=True)
                if second is None:
                    return 7
                if second and RL_COUNT == mark:
                    break
            if expired("no capacity"):
                return 5
            time.sleep(a.poll)
        if merge_triggers_ci_needed:
            say("capacity ok twice")

        # pin: the head, its base branch and CI must still be exactly what was checked
        now = pr_info(slug, a.pr)
        if (not now or now[0] != sha or now[3] != base_sha or ci_state(slug, sha, a.no_pr_ci, base_sha, now[1]) != "green"
                or now[1] != base):
            say("PR head, base branch or CI changed since the check -> starting over")
            if expired("head kept changing"):
                return 5
            continue
        if RL_COUNT != mark:
            say("waited on a rate limit since the capacity check -> checking again")
            continue
        if a.dry_run:
            say("dry run: would merge")
            return 0
        MERGE = "sent"
        r = api("-X", "PUT", f"repos/{slug}/pulls/{a.pr}/merge", "-f", f"merge_method={methods[0]}", "-f", f"sha={sha}",
                *(("-f", f"commit_message={a.skip_msg}") if a.skip_msg else ()), once=True)
        if r.rc and 400 <= r.status < 500:  # refused: nothing merged. A success, a 5xx or no answer may have merged
            MERGE = None
        if r.limited:  # waited: capacity, head, base and CI are re-checked before the next attempt
            say("merge rate limited -> checking again before retrying")
            continue
        if r.status == 405 and REFUSED_METHOD.search(r.body) and a.method:
            say(f"merge method {a.method} not allowed here (--method {a.method}) -> no merge, no other method")
            return 1
        if r.status == 405 and REFUSED_METHOD.search(r.body) and len(methods) > 1:
            say(f"merge method {methods[0]} not allowed here -> {methods[1]}")
            methods = methods[1:]
            continue
        if r.status == 405 and re.search(r"status check", r.body, re.I):
            msg, names = refusal(r)
            new = names - NAMED.get(now[1], set())
            if now[1] not in DISTRUST or new:
                STALE_REFUSAL.pop(now[1], None)
                DISTRUST.add(now[1])  # the rules showed less than GitHub enforces: from now on every check counts
                NAMED.setdefault(now[1], set()).update(names)  # ... and these must be reported, too
                say(f"merge refused for a status check ({msg[:160]}) -> waiting for every check"
                    + (f", including {', '.join(sorted(new))}" if new else ""))
                if expired("CI not green"):
                    return 5
                time.sleep(a.poll)
                continue
            # every reported check and every check GitHub named passed, and it still refuses. GitHub's own view may
            # lag a few seconds behind a check that just finished: one more poll for the same head and names first.
            if STALE_REFUSAL.get(now[1]) != (sha, frozenset(names)):
                STALE_REFUSAL[now[1]] = (sha, frozenset(names))
                say(f"merge refused again for a status check ({msg[:160]}) although every reported check passed "
                    "-> one more try after a poll (GitHub may not have caught up yet)")
                if expired("CI not green"):
                    return 5
                time.sleep(a.poll)
                continue
            # the same refusal twice in a row, a poll apart: waiting cannot fix it
            say(f"merge refused again for a status check ({msg[:200]}) although every reported check"
                + (f" and {', '.join(sorted(names))}" if names else "") + f" passed on {sha[:7]} -> no merge, nothing forced. "
                "GitHub requires a check that does not come: a workflow its path filter or trigger skips, a check "
                "bound to another app, a rule this token cannot read. Fix the rule or the workflow, then start again.")
            return 10
        if r.status == 405 and re.search(r"out of date|not up to date", r.body, re.I):
            say("merge refused: branch out of date -> updating the branch, then waiting for CI again")
            if not update_branch(slug, a.pr, sha):
                return 1
            if expired("branch kept falling behind"):
                return 5
            time.sleep(a.poll)
            continue
        if not r.rc:
            try:
                answered = json.loads(r.body).get("merged") is True
            except (ValueError, AttributeError):
                answered = False
            done = answered and pr_merged(slug, a.pr)
            if not done:
                say(f"merge answered (HTTP {r.status}) but the PR is not merged: {r.body.strip()[:200]} -> no success")
                return 1
            MERGE = "merged"
            say(f"merged {sha} ({methods[0]})" + (" with [skip ci]" if a.skip_msg else ""))
            try:
                merge_sha = a.merged_sha = json.loads(r.body)["sha"]
            except (ValueError, KeyError, TypeError):
                merge_sha = a.merged_sha = None
            if not a.follow_deploy:
                return 0
            if not merge_sha:
                say("merge commit unknown -> deploy not followed")
                return 7
            try:
                return follow_deploy(slug, merge_sha, a)
            except RateLimited:
                say("rate limited while following the deploy")
                return 9
        if r.status == 409 or (
                r.status == 405 and "base branch was modified" in r.body.lower()):
            say("merge refused: head or base branch was modified -> starting over")
            if expired("head kept changing"):
                return 5
            time.sleep(a.poll)
            continue
        if r.status == 405:
            now = pr_info(slug, a.pr)
            if now and now[2] == "dirty":
                say(f"merge refused: conflict with {now[1]} (mergeable_state dirty) -> the branch must bring in "
                    f"{now[1]} and resolve it")
                return 3
        say(f"merge failed (HTTP {r.status}): {(r.err or r.body).strip()}")
        return 1


# ---- merge window (several --pr) and --bisect ----------------------------------------------------------------------

PATH_FILTER = re.compile(r"\bpaths(?:-ignore)?\b")  # any mention, flow style too: a false hit only costs the skip
TRAILER = re.compile(r"^Co-authored-by:.*$", re.M | re.I)


def summary(codes, prs, sha=None, merged=()):
    for n in prs:
        if n in codes:
            print(f"summary: #{n} exit {codes[n]}" + (f" sha {sha}" if sha and n in merged else ""), flush=True)


def first_bad(codes, prs):
    return next((codes[n] for n in prs if codes.get(n)), 0)


def git_in(repo):
    return lambda *a: subprocess.run(["git", "-C", repo, "-c", "user.name=merge-when-green",
                                      "-c", "user.email=merge-when-green@localhost", *a], capture_output=True, text=True)


def path_filter_at(slug, ref):
    """The first workflow at ref with a `paths`/`paths-ignore` filter, '' when none, None when unreadable. A filtered
    push workflow compares only the push's own commits: after merges with [skip ci] it would miss theirs."""
    d = api(f"repos/{slug}/contents/.github/workflows?ref={ref}")
    if d.status == 404:
        return ""
    try:
        entries = json.loads(d.body) if not d.rc else None
        for e in entries:
            if not str(e.get("name", "")).lower().endswith((".yml", ".yaml")):
                continue
            f = api(f"repos/{slug}/contents/.github/workflows/{e['name']}?ref={ref}")
            text = base64.b64decode(json.loads(f.body)["content"]).decode("utf-8") if not f.rc else None
            if text is None:
                return None
            if PATH_FILTER.search(text):
                return e["name"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return ""


def skip_message(slug, pr, method):
    """The merge commit's body as GitHub would write it, behind a [skip ci] line; None when unreadable."""
    if method == "merge":
        r = api(f"repos/{slug}/pulls/{pr}")
        try:
            body = json.loads(r.body)["title"] if not r.rc else None
        except (ValueError, KeyError, TypeError):
            body = None
    else:
        r = api(f"repos/{slug}/pulls/{pr}/commits?per_page=100")
        try:
            got = [c["commit"]["message"].strip() for c in json.loads(r.body)] if not r.rc else None
        except (ValueError, KeyError, TypeError):
            got = None
        if not got:
            return None
        trailers = list(dict.fromkeys(t.strip() for m in got for t in TRAILER.findall(m)))
        got = [TRAILER.sub("", m).strip() for m in got]
        body = got[0] if len(got) == 1 else "\n\n".join(f"* {m}" for m in got)
        if trailers:  # trailers stay the last paragraph
            body += "\n\n" + "\n".join(trailers)
    return f"[skip ci]\n\n{body}" if body else None


def simulate(git, base_sha, heads, method):
    """Merge the ready PRs in order on a scratch tree (git merge-tree): {pr: earlier PRs it conflicts with}."""
    prev, done, bad = base_sha, [], {}
    for n, sha in heads:
        r = git("merge-tree", "--write-tree", "--name-only", prev, sha)
        if r.returncode == 1:
            lines = r.stdout.split("\n\n")[0].split("\n")[1:]
            files = {f for f in lines if f}
            bad[n] = [m for m, msha in done if files & set(git("diff", "--name-only", base_sha, msha).stdout.split())]
            continue
        if r.returncode:
            say(f"window: cannot simulate the merges (git merge-tree: {r.stderr.strip()[:120]}) -> GitHub decides")
            return {}
        tree = r.stdout.split("\n")[0].strip()
        parents = ["-p", prev] + (["-p", sha] if method == "merge" else [])
        prev = git("commit-tree", tree, *parents, "-m", "merge window (scratch)").stdout.strip()
        done.append((n, sha))
    return bad


def open_pr(slug, git, base, tree, parent, title, draft):
    """Push a commit with tree's tree on `parent` to an own branch and open a PR for it: (number or None, branch)."""
    c = git("commit-tree", f"{tree}^{{tree}}", "-p", parent, "-m", title).stdout.strip()
    branch = f"mwg-{'probe' if draft else 'window'}-{int(time.time() * 1000)}"
    if not c or git("push", "-q", "origin", f"{c}:refs/heads/{branch}").returncode:
        say(f"cannot push {branch}")
        return None, None
    r = api("-X", "POST", f"repos/{slug}/pulls", "-f", f"title={title}", "-f", f"head={branch}", "-f", f"base={base}",
            "-f", "body=Opened by merge-when-green; it closes or merges it and removes the branch.",
            *(("-F", "draft=true") if draft else ()))
    try:
        return (json.loads(r.body)["number"] if not r.rc else None), branch
    except (ValueError, KeyError, TypeError):
        return None, branch


def drop_branch(git, branch):
    if branch:
        git("push", "-q", "origin", "--delete", branch)


def window(a, slug):
    """Several --pr: check each, merge the ready ones in order, CI and the deploy once for the last state."""
    prs, codes, follow, dry = list(a.prs), {}, a.follow_deploy, a.dry_run
    a.follow_deploy, a.dry_run = False, True
    a.no_capacity = "window: readiness only"
    ready = []
    for n in prs:
        a.pr = n
        say(f"window: checking #{n}")
        c = run(a, slug)
        codes[n] = c
        if not c:
            ready.append(n)
    a.dry_run, a.no_capacity = dry, None
    if not ready:
        summary(codes, prs)
        return first_bad(codes, prs)
    info = pr_info(slug, ready[0])
    if not info:
        say("window: cannot read the PR base -> no merge")
        return 7
    base, git = info[1], git_in(a.repo)
    refs = [f"+refs/heads/{base}:refs/mwg/window-base"] + [f"+pull/{n}/head:refs/mwg/window-{n}" for n in ready]
    with held():
        fetched = git("fetch", "-q", "origin", *refs).returncode == 0
        drop = on_stop(lambda: [git("update-ref", "-d", r.split(":")[1]) for r in refs])
    try:
        if not fetched:
            say("window: cannot fetch the base or a PR head -> no merge")
            return 6
        base_sha = git("rev-parse", "refs/mwg/window-base").stdout.strip()
        heads = [(n, git("rev-parse", f"refs/mwg/window-{n}").stdout.strip()) for n in ready]
        methods = [a.method] if a.method else merge_methods(slug)
        for n, with_ in simulate(git, base_sha, heads, methods[0]).items():
            say(f"window: #{n} conflicts with " + (", ".join(f"#{m}" for m in with_) or base)
                + " -> left out; it brings in the merged state after the window")
            codes[n] = 3
            ready.remove(n)
            heads = [h for h in heads if h[0] != n]
    finally:
        drop()
    if dry:
        say(f"dry run: would merge the window {', '.join(f'#{n}' for n in ready)}")
        summary(codes, prs)
        return first_bad(codes, prs)
    why = "rebase merges cannot carry [skip ci]" if methods[0] == "rebase" else None
    for ref in ([base_sha] + [h for _, h in heads]) if not why else []:
        f = path_filter_at(slug, ref)
        if f is None or f:
            why = f"workflow {f} has a path filter" if f else "workflows unreadable"
            break
    if why:
        say(f"window: no [skip ci] ({why}) -> each merge pushes; main's concurrency group runs the newest state")
    merged, last_skipped = [], False
    pinned = dict(heads)
    for i, n in enumerate(ready):
        a.pr, a.head = n, pinned[n]  # merge the simulated head only; a moved one needs a fresh check
        a.skip_msg = skip_message(slug, n, methods[0]) if not why and i < len(ready) - 1 else None
        a.no_capacity = "window: merged with [skip ci], it starts no workflow" if a.skip_msg else None
        a.merged_sha = None
        codes[n] = run(a, slug)
        if not codes[n]:
            merged.append(n)
            last_skipped, final = bool(a.skip_msg), a.merged_sha
    a.skip_msg = a.no_capacity = a.head = None
    if not merged:
        summary(codes, prs)
        return first_bad(codes, prs)
    listed = ", ".join(f"#{n}" for n in merged)
    if last_skipped:  # a later PR failed: the last merge on main skipped CI; an empty PR runs CI and the deploy
        say(f"window: the last merge carried [skip ci] -> a PR with an empty commit runs CI and the deploy for {listed}")
        tip = git("ls-remote", "origin", f"refs/heads/{base}").stdout.split()[:1]
        if tip and git("fetch", "-q", "origin", tip[0]).returncode == 0:
            num, branch = open_pr(slug, git, base, tip[0], tip[0], f"CI and deploy for the merge window ({listed})", False)
        else:
            num, branch = None, None
        try:
            c = 1
            if num:
                a.pr, a.merged_sha = num, None
                c = run(a, slug)
                final = a.merged_sha
            if c:
                if num:
                    api("-X", "PATCH", f"repos/{slug}/pulls/{num}", "-f", "state=closed")
                say(f"window: CI and deploy did not run for main's last state ({listed} merged) -> the next merge runs them")
                follow = False
        finally:
            drop_branch(git, branch)
    if follow and final:
        try:
            d = follow_deploy(slug, final, a)
        except RateLimited:
            say("rate limited while following the deploy")
            d = 9
        if d == 8:
            cmd = [sys.executable, os.path.abspath(__file__), "--repo", a.repo, "--bisect", base_sha]
            cmd += [x for n in merged for x in ("--pr", str(n))]
            if a.ci_config:
                cmd += ["--ci-config", a.ci_config]
            print("bisect: " + " ".join(shlex.quote(x) for x in cmd), flush=True)
            summary(codes, [n for n in prs if n not in merged])
            return 8
        for n in merged:
            codes[n] = d
        say(f"window: CI and deploy ran once for {final}: PRs {listed}")
    summary(codes, prs, final, merged)
    return first_bad(codes, prs)


def bisect(a, slug):
    """After a window's red deploy: probe PRs (main's tree after k merges, on top of main) find the first red state."""
    git, states, base = git_in(a.repo), [a.bisect], None
    for n in a.prs:
        r = api(f"repos/{slug}/pulls/{n}")
        try:
            d = json.loads(r.body) if not r.rc else {}
            sha, base = (d["merge_commit_sha"] if d.get("merged") else None), d["base"]["ref"]
        except (ValueError, KeyError, TypeError):
            sha = None
        if not sha:
            say(f"#{n} is not merged or unreadable -> no bisect")
            return 7
        states.append(sha)
    with held():
        ok = git("fetch", "-q", "origin", f"+refs/heads/{base}:refs/mwg/bisect-main").returncode == 0
        drop = on_stop(lambda: git("update-ref", "-d", "refs/mwg/bisect-main"))
    try:
        tip = git("rev-parse", "refs/mwg/bisect-main").stdout.strip() if ok else ""
        if not tip or any(git("cat-file", "-e", f"{s}^{{commit}}").returncode for s in states):
            say("cannot fetch main or a merge commit -> no bisect")
            return 7
        scope, code, detail = ci_capacity.resolve_scope(slug, CFG, capacity_variable, pages)
        if scope is None and code:
            say(detail)
            return code
        seen = {}

        def probe(k):
            if k in seen:
                return seen[k]
            while scope is not None and not capacity_ok(scope):
                if time.monotonic() >= DEADLINE:
                    return None
                time.sleep(a.poll)
            title = f"probe: main as after {k} of {len(a.prs)} window merge(s) (merge-when-green --bisect)"
            num, branch = open_pr(slug, git, base, states[k], tip, title, True)
            try:
                if not num:
                    say(f"cannot open probe PR for state {k}")
                    return None
                head = pr_info(slug, num)
                while head:
                    s = ci_state(slug, head[0], False, tip, base)
                    if s in ("green", "red"):
                        say(f"probe {k}/{len(a.prs)} (#{num}): CI {s}")
                        seen[k] = s
                        return s
                    if s == "unsafe" or time.monotonic() >= DEADLINE:
                        return None
                    waiting(f"probe {k}/{len(a.prs)} CI {s}")
                    time.sleep(a.poll)
                return None
            finally:
                if num:
                    api("-X", "PATCH", f"repos/{slug}/pulls/{num}", "-f", "state=closed")
                drop_branch(git, branch)

        n = len(a.prs)
        codes = {m: 0 for m in a.prs}
        top = probe(n)
        if top is None:
            say("probe CI did not finish within --max-min -> no verdict")
            return 5
        if top == "green":
            say("not reproducible by PR CI: main's state is green there -> the deploy or its environment; "
                f"#{a.prs[-1]} carries it (one /dev debug for the window)")
            codes[a.prs[-1]] = 8
        else:
            lo, hi = 0, n
            while hi - lo > 1:
                mid = (lo + hi) // 2
                s = probe(mid)
                if s is None:
                    say("probe CI did not finish within --max-min -> no verdict")
                    return 5
                lo, hi = (lo, mid) if s == "red" else (mid, hi)
            first = probe(0) if hi == 1 else "green"
            if first is None:
                say("probe CI did not finish within --max-min -> no verdict")
                return 5
            if first == "red":
                say(f"red before the window: main at {a.bisect[:7]} fails too -> no PR to blame; "
                    f"#{a.prs[-1]} carries it (one /dev debug)")
                codes[a.prs[-1]] = 8
            else:
                say(f"culprit: #{a.prs[hi - 1]} (PR CI red from its merge on, green before)")
                codes[a.prs[hi - 1]] = 8
        summary(codes, a.prs)
        return 8
    finally:
        drop()


if __name__ == "__main__":
    sys.exit(main())

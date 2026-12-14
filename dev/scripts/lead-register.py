#!/usr/bin/env python3
"""The OpenBot lead's task register: which task works on which phase, branch, worktree and PR.

  python3 lead-register.py set <repo> <phase> [--kind phase] [--title T] [--task ID] [--branch B]
      [--worktree PATH] [--pr URL] [--status S] [--question TEXT | --no-question] [--note TEXT]
  python3 lead-register.py report <repo> <phase> < report      what a task's report asks of the lead (below)
  python3 lead-register.py merge-end <repo> <phase> --exit <code> [--on-main yes|no] [--main main]   after merge-when-green.py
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

`report` reads a task's report on stdin (its QUESTION, DONE or WAIT lines and every `Warning:` or link line are
enough), writes status, question, PR, link and own calls to the register and prints what to do next. A QUESTION has
  QUESTION <id>: <phase name — area>: <background>. <question>; options <a (recommended): effect | b: effect>;
  owner: <product | rule | beyond dev | access>, <why only the owner can decide>
One that lacks a part goes back to its task once (`send back`, with the message to send); without `owner:` the task is
told to take its recommended option itself and to name it as its own call. A second incomplete one is asked as it is.
The owner's answer clears it: `set … --status running --no-question`. `ownCalls` collects [{"at", "text"}] for the
morning report.

kind: phase | roadmap (add, skip, reorder, init, archive) | milestone-end | debug | ui | check | other; a new entry
without --kind takes it from its name (`ui-nav` = ui), else phase.
status: queued | running | question | wait | done (DONE, merge pending) | merging | repair | merged |
deploy-red | closed | dropped. `slots` counts phase, debug and ui tasks in running, wait or repair; exit 5 when
--max (default 3) of them work at once in <repo>, or when phase_max (machine.py: $DEV_PHASE_MAX, else
$DEV_MACHINE_HOME/config.json, default 6) of them work at once in all registers together, or when that count has reached phase_max minus the slots still
unused of other repos' `phase_reserve` (machine.py: that repo keeps them free; its own lead may use them). Neither count
holds a `question` (the session waits for the owner and costs no CPU or tokens). The machine count also skips a task
untouched for 12 h or without a valid `updated` (it died without a report: the lead updates the register at every
report, so a live one is younger); that one still counts for the project cap. An unreadable register of another project is skipped. `worktrees` prints per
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

KINDS = ("phase", "roadmap", "milestone-end", "debug", "ui", "check", "other")
STATUSES = ("queued", "running", "question", "wait", "done", "merging", "repair", "merged", "deploy-red",
            "closed", "dropped")
WORKING = ("running", "wait", "repair")
SLOT_KINDS = ("phase", "debug", "ui")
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


def kind_of(key):
    """Kind of a new entry without --kind: a branch is named `<kind>-<slug>`, anything else is a phase."""
    return next((k for k in KINDS if k != "phase" and key.startswith(k + "-")), "phase")


def working(t):
    """The task holds a slot: it builds, repairs or waits for its own background job, not for the owner."""
    return t.get("kind") in SLOT_KINDS and t.get("status") in WORKING


def machine_working(own_path, own_tasks):
    """(all, {repo name in lower case: its own}) tasks that run now in every register: working,
    touched within PHASE_TTL (a task without a time-zone-aware `updated` is not counted)."""
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=PHASE_TTL)

    def live(t):
        if not isinstance(t, dict) or not working(t):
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


OWNER = ("product", "rule", "beyond dev", "access")


def question_gaps(line):
    """What a QUESTION line lacks to be asked; an empty list: complete."""
    body = re.sub(r"^QUESTION\s+[^\s:]+\s*:", "", line).strip()
    body, owner = (*re.split(r";\s*owner:", body, maxsplit=1, flags=re.I), "")[:2]
    head, opts = (*re.split(r";\s*options\b:?", body, maxsplit=1, flags=re.I), "")[:2]
    opts = re.split(r";\s*(?:URL|Screen|Prototype):", opts)[0]
    gaps = []
    area = re.match(r"(?:(?!\. ).)*?\s[—–-]\s[^:]*:\s+", head)  # the phase's own name may hold a colon
    if not area:
        gaps.append("the phase name — area in words")
    if not re.search(r"[.!?]\s+\S", head[area.end() if area else 0:]):
        gaps.append("the background (2-3 plain sentences) before the question")
    options = [o.strip() for o in opts.split("|") if o.strip()]
    if len(options) < 2:
        gaps.append("two options or more")
    if any(not re.search(r":\s*\S", o) for o in options):
        gaps.append("the effect of each option (`<option>: <effect>`)")
    if options and "recommended" not in options[0].lower():
        gaps.append("the recommended option first, marked (recommended)")
    if not owner.strip().lower().startswith(OWNER):
        gaps.append(f"`owner: <{' | '.join(OWNER)}>, <why>`")
    return gaps


def judge(t, text):
    """Write a task's report into its register entry; return the lines that say what the lead does next."""
    lines, out = [], []
    for raw in filter(None, map(str.strip, text.splitlines())):
        # a line of its own, or the last part of a result line; "warning:" inside a sentence is none
        warning = re.search(r"(?:^\W*|;\s*)(warning\W{0,3}:.*)", raw, re.I)
        if warning:
            out.append(f"tell the owner, verbatim: {raw if not raw[:warning.start(1)].strip('`*-> ') else warning.group(1)}")
            raw = raw[:warning.start()]
        if raw.strip("`* "):
            lines.append(raw.strip("`* "))
    for x in lines:
        link = re.search(r"\b(?:Prototype|URL):\s*(https?://\S+)", x)
        if link:
            t["note"] = link.group(0)
            out.append(f"link {link.group(1)}: name it at each mention of the phase once curl gives 200; dead: the task restarts it (companion.md)")
    send = f"openbot.message_task to {t.get('taskId') or '<task id>'}"
    questions = [x for x in lines if x.startswith("QUESTION")]
    if questions:
        ids = [(re.match(r"QUESTION\s+([^\s:]+)", q) or [None, "?"])[1] for q in questions]
        gaps = [(i, g) for i, g in zip(ids, map(question_gaps, questions)) if g]
        if any(i not in t.get("sentBack", []) for i, _ in gaps):
            t["sentBack"] = [*t.get("sentBack", []), *(i for i, _ in gaps)]
            out.append(f"send back, the owner is not asked: {send}:")
            out += [f"  {i} lacks {'; '.join(g)}." for i, g in gaps]
            out.append("  If none of product | rule | beyond dev | access applies, take your recommended option now, record it "
                       "as your own call and go on; else end with all QUESTION lines again, complete.")
            return out
        t.update(status="question", question=" || ".join(questions))
        out.append(f"ask the owner: {', '.join(ids)}" + (
            f" (still incomplete, say so: {'; '.join(f'{i} lacks ' + ', '.join(g) for i, g in gaps)})" if gaps else ""))
        out.append("not if its options touch none of product, rule, beyond dev, access, if it asks whether to fix on, or if a look "
                   f"is asked without a URL (`openbot-lead.md`): send it back, then `set <repo> {t['phase']} --status running --no-question`")
        return out
    first = next((x for x in lines if re.match(r"(DONE|WAIT)\b", x)), "")
    if first.startswith("WAIT"):
        t["status"] = "wait"
        return out + ["waits by itself: no message"]
    if not first.startswith("DONE"):
        return out + [f"{send}: finish with `DONE` or `QUESTION`"]
    t["question"] = None
    own = re.search(r"\bown calls:?\s+(.+?)\s*$", first, re.I)
    if own and not re.match(r"none\b", own.group(1), re.I):
        if own.group(1) not in [c.get("text") for c in t.get("ownCalls", []) if isinstance(c, dict)]:
            t.setdefault("ownCalls", []).append({"at": now(), "text": own.group(1)})
        out.append(f"tell the owner in one line, no question; own calls: {own.group(1)}")
    pr = re.search(r"https?://\S+/pull/(\d+)", first)
    if "context full" in first:
        out.append(f"new task, same worktree {t.get('worktree')}: /dev next {t['phase']} on {t.get('branch')}")
    elif pr:
        t.update(status="merging", pr=pr.group(0))
        out.append("merge: python3 \"$DEV_DIR/scripts/merge-when-green.py\" --repo <main checkout path> "
                   f"--pr {pr.group(1)} --follow-deploy")
    else:
        t["status"] = "done"
        out.append("no PR: nothing to merge")
    return out


def merge_end(t, code, on_main, main):
    """Write the merge helper's exit code into the entry; return the lines that say what the lead does next."""
    task = t.get("taskId") or "<task id>"
    send = f"openbot.message_task to {task}"
    if code != 5:
        t.pop("notReady", None)
    if code == 0 and on_main == "yes":
        t["status"] = "closed"
        return [f"openbot.close_task {task}",
                f"its link's server, if any: machine.py port free <port> --holder {t.get('branch')} --stop",
                "clean-up: `lead-register.py worktrees`, then start a queued task (`list --open`, `slots`)",
                f"every phase of the milestone [x] or [—] on origin/{main}: a `milestone-end` task, \"append `Milestone End "
                "pending: <milestone>` to STATE.md, then `/dev`\""]
    if code == 3:
        t["status"] = "repair"
        return [f"{send}: \"conflict with {main}: bring in origin/{main}, resolve it (ci.md, step 1), then DONE\""]
    if code == 4:
        t["status"] = "repair"
        return [f"{send}: \"CI red on <sha>: repair per ci.md, then DONE\""]
    if code == 5:
        if t.pop("notReady", None):
            return ["not ready a second time: tell the owner what blocks (the log's last lines)"]
        t["notReady"] = True
        return ["not ready in time: start the same helper again"]
    if code == 6:
        t["status"] = "repair"
        return [f"{send}: the helper's output with its lines on the evidence"]
    if code == 8:
        t["status"] = "deploy-red"
        return [f"openbot.close_task {task}", "a new task: /dev debug <run url>"]
    if code == 9:
        return [f"in the background: DEV_CI_BRANCH={main} ci-watch.sh <merge sha>; red: do as exit 8, green: as exit 0"]
    if code >= 128:
        return ["stopped: check the PR; not merged: start the same helper again, never `gh pr merge`"]
    return ["the log's last lines to the owner; the task stays open"]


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
    rp = sub.add_parser("report")
    rp.add_argument("repo")
    rp.add_argument("phase")
    me = sub.add_parser("merge-end")
    me.add_argument("repo")
    me.add_argument("phase")
    me.add_argument("--exit", type=int, required=True, dest="code")
    me.add_argument("--on-main", choices=("yes", "no"))
    me.add_argument("--main", default="main")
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
    text = sys.stdin.read() if a.cmd == "report" else ""
    if a.cmd == "report" and not text.strip("`* \n\t"):
        print("report: give the task's report on stdin", file=sys.stderr)
        return 2
    if a.cmd == "merge-end" and a.code == 0 and not a.on_main:
        print("merge-end: exit 0 needs the runner's --on-main yes|no (`runner.md`, \"Merge\")", file=sys.stderr)
        return 2
    try:
        with locked(a.repo) as path:
            d = load(path, a.repo)
            if a.cmd in ("report", "merge-end"):
                t = next((x for x in d["tasks"] if x["phase"] == a.phase), None)
                if t is None:
                    print(f"no entry {a.phase} in {a.repo}: `set` it first", file=sys.stderr)
                    return 2
                out = judge(t, text) if a.cmd == "report" else merge_end(t, a.code, a.on_main, a.main)
                t["updated"] = now()
                save(path, d)
                print("\n".join(out))
                return 0
            if a.cmd == "set":
                t = next((x for x in d["tasks"] if x["phase"] == a.phase), None)
                if t is None:
                    t = {"phase": a.phase, "kind": kind_of(a.phase), "title": None, "taskId": None, "branch": None,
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
                    t.pop("sentBack", None)
                t["updated"] = now()
                save(path, d)
                return 0
            tasks = d["tasks"]
            if a.cmd == "worktrees":
                print("\n".join(worktree_lines(tasks, a.path, a.main)))
                return 0
            if a.cmd == "slots":
                n = sum(1 for t in tasks if working(t))
                (total, per), cap = machine_working(path, tasks), machine.phase_max()
                # Unused slots reserved for other repos: this repo may not take them (its own reserve is free to it).
                held = {r: k - per.get(r, 0) for r, k in machine.phase_reserve().items() if r != a.repo.casefold() and k > per.get(r, 0)}
                kept = f", {sum(held.values())} kept free for {', '.join(sorted(held))}" if held else ""
                print(f"tasks working: {n} of {a.max} in {a.repo}, {total} of {cap} on the machine{kept}")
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

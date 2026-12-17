#!/usr/bin/env python3
"""The OpenBot lead's task register: which task works on which phase, branch, worktree and PR.

  python3 lead-register.py set <repo> <phase> [--kind phase] [--title T] [--task ID] [--branch B]
      [--worktree PATH] [--pr URL] [--status S] [--question TEXT | --no-question] [--note TEXT]
      [--decided TEXT [--action A --scope S]]
  python3 lead-register.py report <repo> <phase> [--root DIR] < report
  python3 lead-register.py told <repo> <phase>                  record that the owner received the notice
  python3 lead-register.py answer <repo> <phase> --id <question id> < answer
      store and relay the owner's dated answer to that question verbatim
  python3 lead-register.py merge-end <repo> <phase> --exit <code> [--on-main yes|no] [--main main]
      [--live yes|no] [--sha SHA] [--root DIR]    after merge-when-green.py; defaults to deriving live from DONE
  python3 lead-register.py list <repo> [--open]                 show pending owner notices first
  python3 lead-register.py slots <repo> [--max 3] [--take <phase>]   the per-project cap and the machine-wide cap
  python3 lead-register.py next <repo> [--root DIR] [--main main] [--max 3]
  python3 lead-register.py hold <repo> [--off]                  set a hold with the owner's dated words on stdin
  python3 lead-register.py worktrees <repo> --path <main checkout> [--main main]

The lead writes nothing to the repo, so its own state lives here, one JSON file per repo:
$DEV_LEAD_HOME/<repo>.json (default ~/.claude/dev-lead). <repo> is the main checkout's directory name.
It lets a new lead chat find its tasks again and a dashboard read them without a model:

  {"version": 1, "repo": "<repo>", "updated": "<ISO 8601 UTC>",
   "tasks": [{"phase": "14", "kind": "phase", "title": "phase-14-…", "taskId": "<openbot task id>",
              "branch": "…", "worktree": "<absolute path>", "pr": "<url>", "status": "running",
              "question": "<open QUESTION line or null>", "note": "<text or null>", "updated": "<ISO>",
              "decisions": [{"at": "<ISO>", "text": "<the owner's words with date, or approved: <card title> (<date>)>",
                             "action": "<optional action>", "scope": "<optional normalized scope>"}],
              "liveDeploy": "<after merge | by merge, optional>", "rollback": "<optional rollback text>"}]}

`set --decided` keeps an owner's answer or approval with the entry it came for (repeatable over time; a finished
phase's decisions stay). `--action` and `--scope` must accompany each other and `--decided`. Actions: live-db,
store-release, payment, message, external-storage, secret, force-push, branch-delete, product, rule. Scope is
case-sensitive, with leading and trailing whitespace removed and internal whitespace collapsed. `list` prints
decisions as `decided (<phase>): <text>` for the lead to bring into new tasks' briefs.

`report` settles a QUESTION with a step when exactly one decision anywhere in this register has the same action and
normalized scope (two or more, e.g. an approval and its withdrawal, are candidates the lead reads). It prints `settled <id> by (<phase>) <text>` with the message to send, the decision's recorded UTC date
and the live-deploy reminder. Line breaks in a settled decision are shown as escapes so each result stays on one line.
All settled means status `running` and no open question. Otherwise it keeps and asks only the unsettled questions.
For each it names candidates from its own entry and from other entries sharing two content words or one long one.
If both the question and a decision specify a step, a different action or scope excludes that decision even as a
candidate. Where either lacks a step, the lead reads each candidate and relays a decision that applies.

`report` reads a task's report on stdin (its QUESTION, DONE or WAIT lines and every `Warning:` or link line are
enough), writes status, question, PR, link and own calls to the register and prints what to do next. A QUESTION has
  QUESTION <id>: <phase name — area>: <background>. <question>; options <a (recommended): effect | b: effect>;
  owner: <product | rule | beyond dev | access>, <why only the owner can decide>[; step: <action> <scope>]
The optional step can appear anywhere after options. Completeness is checked without the step fields.
An unknown action or multiple step fields are treated as an absent step.
One that lacks a part goes back to its task once (`send back`, with the message to send); without `owner:` the task is
told to take its recommended option itself and to name it as its own call. A second incomplete one is asked as it is.
`answer --id` requires status `question` and an id from an open QUESTION (exit 2 otherwise). It records the owner's
dated words from stdin and prints the verbatim message to relay. A blank answer exits 2. The selected question's
valid step supplies action and scope. The remaining questions stay open. After the last answer, status becomes
`running` and the open question and send-back history are cleared.
`ownCalls` collects [{"at", "text"}] for the morning report.

A task finishes with `DONE from phase-<N>: <result>; PR <url|none>; CI <sha|none> green;
live <no | after merge | by merge>; rollback <trigger, steps, time to restore | none>; open <…>; own calls <…>`.
For a phase's DONE with a PR, a `.dev/phase-<N>.md` on origin/<branch> (read from the stored root) without a
`## Quality Gate` section is sent back before merging, with status unchanged (merge-when-green.py would exit 6).
For a DONE with a PR, a missing or invalid live field or a live deployment without a named rollback is sent back
before merging, with status unchanged. Otherwise `report` records the rollback and sets `liveDeploy` for
`after merge` or `by merge`, clearing it for `no`. A DONE without a PR, a context-full DONE and a live-closing DONE
keep their existing paths. `merge-end` uses `liveDeploy` to decide if the task goes live, with explicit
`--live yes|no` taking precedence. A successful live merge tells the task to deploy and check live for
`after merge`, or to check live for `by merge` because the merge already deploys. It includes the recorded rollback.
Exit 8 with live enabled sends the rollback and live check instruction and starts a debug task.
A live DONE leaves a `notice` with its time and text. If the task was reopened, its next live DONE appends to
any pending notice. A repeated live DONE on a closed entry leaves any pending notice as it is. With no pending
notice, it prints any warnings and `closed already: nothing to do`. A repeated successful live merge on a closed
entry leaves the notice as it is if `liveOk` records the same SHA from a previous exit 0 live merge.
Closing instructions show any pending notice before `openbot.close_task` and the `told` command just after it.
`list` shows pending notices even with `--open`.
After sending a notice to the owner, run `told` to move it to the entry's notice history.

`next` lists queued tasks and eligible phases up to the free slots, using the remembered ROADMAP.md folder
and reading ROADMAP.md and STATE.md from origin/<main> after a fetch attempt. A register hold, full slots,
an unreadable snapshot or a project pause marker prevents starts. When Milestone End is due, only queued
debug and UI tasks may start. Reports, merge results of closed/live/deploy-red, and `set --status closed`
or `set --status dropped` append the start instructions.

kind: phase | roadmap (add, skip, reorder, init, archive) | milestone-end | debug | ui | check | other; a new entry
without --kind takes it from its name (`ui-nav` = ui), else phase.
status: queued | running | question | wait | paused | done (DONE, merge pending) | merging | repair | merged |
live (after `merge-end` with live enabled; its task follows ci.md "Live deploy"; its next DONE closes it, also after a
QUESTION or WAIT in between) | deploy-red | closed (may have a pending owner notice) | dropped.
`slots` counts phase, debug and ui tasks in running,
wait or repair; exit 5 when
--max (default 3) of them work at once in <repo>, or when phase_max (machine.py: $DEV_PHASE_MAX, else
$DEV_MACHINE_HOME/config.json, default 6) of them work at once in all registers together, or when that count has reached phase_max minus the slots still
unused of other repos' `phase_reserve` (machine.py: that repo keeps them free; its own lead may use them).
Live, question and paused statuses hold no slot by themselves. A `live` task can run its deploy on CI and check
the result, a `question` task waits for the owner, and a `paused` task waits for a date or an outside event.
`slots` and `list` name each task silent for 12 h that still holds a slot.
`slots --take <phase>` skips `live` and `question` tasks. It checks and takes a slot in one step under a lock for all
projects, so two leads never get the last one. Taking a slot writes `reserved` (the time) into the entry (a new one
is created `queued`), and it counts as working until `set --status` ends it or 15 min pass without a start.
The machine count also skips a task
untouched for 12 h or without a valid `updated` (it died without a report: the lead updates the register at every
report, so a live one is younger); that one still counts for the project cap. An unreadable register of another project is skipped. `worktrees` prints per
worktree beside the main checkout
`candidate: <branch> <path>` (PR merged, nothing uncommitted, commits pushed, no open task in it) or
`not removable: <branch> (task running|task paused|uncommitted|unpushed|PR not merged)`; it removes nothing. Exit codes: 0 ok, 2 usage, 5 no free slot, 6 register or machine config.json unreadable.
"""
import argparse
import contextlib
import datetime
import fcntl
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import machine  # noqa: E402  (phase_max and its config.json, shared with the heavy limits)

KINDS = ("phase", "roadmap", "milestone-end", "debug", "ui", "check", "other")
STATUSES = ("queued", "running", "question", "wait", "paused", "done", "merging", "repair", "merged", "live",
            "deploy-red", "closed", "dropped")
WORKING = ("running", "wait", "repair")
ACTIONS = ("live-db", "store-release", "payment", "message", "external-storage", "secret", "force-push",
           "branch-delete", "product", "rule")
SLOT_KINDS = ("phase", "debug", "ui")
FINISHED = ("merged", "closed", "dropped")
PHASE_TTL = 12 * 3600
TAKE_TTL = 15 * 60  # a reservation whose task never starts
DEFAULT_MAX = 3
FIELDS = (("title", "title"), ("task", "taskId"), ("branch", "branch"), ("worktree", "worktree"), ("pr", "pr"),
          ("status", "status"), ("note", "note"), ("kind", "kind"))


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def home():
    return Path(os.environ.get("DEV_LEAD_HOME") or Path.home() / ".claude" / "dev-lead")


@contextlib.contextmanager
def locked(repo, take=False):
    """The repo's register, locked. `take` first locks the reservations of all repos (always in this order)."""
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    with open(h / f".{repo}.lock", "w") as lk, (open(h / ".slots", "w") if take else contextlib.nullcontext()) as all_:
        if take:
            fcntl.flock(all_, fcntl.LOCK_EX)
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


def age(stamp):
    """Seconds since an ISO time; None without a valid one that names its time zone."""
    try:
        at = datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.datetime.now(datetime.timezone.utc) - at).total_seconds() if at.tzinfo else None


def reserved(t):
    a = age(t.get("reserved"))
    return a is not None and -60 <= a < TAKE_TTL  # a time ahead would never expire


def new_entry(key):
    return {"phase": key, "kind": kind_of(key), "title": None, "taskId": None, "branch": None, "worktree": None,
            "pr": None, "status": "queued", "question": None, "note": None}


def working(t):
    """The task holds a slot: it builds, repairs or waits for its own background job, not for the owner or a date;
    or the slot is reserved for its start."""
    if not isinstance(t, dict) or not t.get("phase") or t.get("kind") not in SLOT_KINDS:
        return False
    status = t.get("status")
    return bool(status) and status != "live" and (status in WORKING or reserved(t))


def silent_lines(tasks):
    out = []
    for t in tasks:
        a = age(t.get("updated"))
        if working(t) and (a is None or a > PHASE_TTL):
            out.append(f"silent{'' if a is None else f' for {a / 3600:.0f} h'}: {t.get('phase')} ({t.get('status')}) "
                       "holds a slot: look at the task; it waits for a date or an event, or it died: `set --status paused`")
    return out


def machine_working(own_path, own_tasks):
    """(all, {repo name in lower case: its own}) tasks that run now in every register: working,
    touched within PHASE_TTL (a task without a time-zone-aware `updated` is not counted)."""
    def live(t):
        if not isinstance(t, dict) or not working(t):
            return False
        a = age(t.get("updated"))
        return a is not None and a <= PHASE_TTL

    per = {own_path.stem.casefold(): sum(1 for t in own_tasks if live(t))}
    for f in home().glob("*.json"):
        if own_path.exists() and os.path.samefile(f, own_path):
            continue  # the own register (also on a case-insensitive disk): counted from the locked data
        try:
            per[f.stem.casefold()] = per.get(f.stem.casefold(), 0) + sum(1 for t in json.loads(f.read_text())["tasks"] if live(t))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # another project's broken register blocks nobody
    return sum(per.values()), per


def slot_counts(path, tasks, maximum):
    project = sum(1 for t in tasks if working(t))
    (total, per), cap = machine_working(path, tasks), machine.phase_max()
    # This repo can use its own reserve and leaves unused slots reserved for other repos free.
    held = {r: k - per.get(r, 0) for r, k in machine.phase_reserve().items()
            if r != path.stem.casefold() and k > per.get(r, 0)}
    free = min(maximum - project, cap - sum(held.values()) - total)
    return project, total, cap, held, free


def run(*cmd, cwd=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None


def ok(*cmd, cwd=None):
    r = run(*cmd, cwd=cwd)
    return r is not None and r.returncode == 0


def load_sibling(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git_text(root, *args):
    result = run("git", "-C", root, *args)
    return result.stdout if result is not None and result.returncode == 0 else None


def project_files(root, ref):
    git_text(root, "fetch", "-q", "origin")
    prefix = git_text(root, "rev-parse", "--show-prefix")
    if prefix is None:
        return None, None, ""
    prefix = prefix.rstrip("\n")
    sha = git_text(root, "rev-parse", "--verify", f"refs/remotes/{ref}")
    if sha is None:
        return None, None, prefix
    rev = f"{sha.strip()}:{prefix}"
    return git_text(root, "cat-file", "blob", rev + "ROADMAP.md"), git_text(root, "cat-file", "blob", rev + "STATE.md"), prefix


def gate_gap(root, branch, phase):
    """The phase file on origin/<branch> when it has no '## Quality Gate' section (the merge helper would refuse it with
    exit 6), else None; also None when the branch or file cannot be read (a completed phase deletes it)."""
    if not root or not branch:
        return None
    git_text(root, "fetch", "-q", "origin", branch)
    prefix = git_text(root, "rev-parse", "--show-prefix")
    name = f"{(prefix or '').strip()}.dev/phase-{phase}.md"
    text = git_text(root, "cat-file", "blob", f"refs/remotes/origin/{branch}:{name}")
    if text is None or any(line.startswith("## Quality Gate") for line in text.splitlines()):
        return None
    return name


def dependencies(lines, state_check, statuses):
    """The first unfinished phase named in each phase's description."""
    blocked, seen = {}, set()
    phase = None
    for line in lines:
        if match := state_check.PHASE.match(line):
            _, _, phase, line = match.groups()
            if phase in seen:
                phase = None
            else:
                seen.add(phase)
        elif re.match(r"^\s*#{1,6}(?:\s|$)", line):
            phase = None
        if phase is None:
            continue
        for ref in re.findall(state_check.PHASE_IN_HEAD, line):
            ref = ref if ref in statuses else ref.rstrip(".")
            if ref != phase and ref in statuses and statuses[ref] not in "xX":
                blocked.setdefault(phase, ref)
    return blocked


def other_claims(state_check, root, ref, prefix):
    refs = git_text(root, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/remotes/origin")
    claims, seen = {}, set()
    for line in (refs or "").splitlines():
        name, sha = line.split()
        if name in ("refs/remotes/origin/HEAD", f"refs/remotes/{ref}") or sha in seen:
            continue
        seen.add(sha)
        text = git_text(root, "show", f"{sha}:{prefix}ROADMAP.md")
        for phase, (status, branch, date) in state_check.phases(text or "").items():
            if status in "~!" and branch:
                claims.setdefault(phase, (branch, date))
    return claims


def claim_line(state_check, phase, branch, date, today, root=None):
    try:
        stale = (today - datetime.date.fromisoformat(date)).days > state_check.STALE_DAYS
        stale = stale or (root is not None and not state_check.branch_exists(root, branch))
    except (OSError, ValueError):
        stale = True
    if stale:
        return f"ask the owner first: Phase {phase} stale claim by {branch} since {date} — take over or leave it"
    return f"skip Phase {phase}: claimed on {branch} since {date}"


def phase_lines(tasks, roadmap, root, ref, prefix, free, state_check, milestones):
    lines = roadmap.splitlines()
    first = {}
    for i, line in enumerate(lines):
        if match := state_check.PHASE.match(line):
            first.setdefault(match[3], (i, match))
    for heading, start, end, _ in milestones:
        phases = [(phase, match) for phase, (i, match) in first.items() if start <= i < end]
        if any(match[1] not in "xX—" for _, match in phases):
            break
    else:
        return
    today = datetime.date.today()
    claims = other_claims(state_check, root, ref, prefix)
    blocked = dependencies(lines, state_check, {phase: match[1] for phase, (_, match) in first.items()})
    entries = {t.get("phase"): t.get("status") for t in tasks}
    start = []
    for phase, match in phases:
        status = match[1]
        skip = f"skip Phase {phase}:"
        if status in "~!":
            claim = state_check.CLAIM.search(match[4])
            yield (claim_line(state_check, phase, *claim.groups(), today, root) if claim else
                   f"ask the owner first: Phase {phase} is [{status}] without a claim")
        elif status == " ":
            entry = entries.get(phase)
            if phase in blocked:
                yield f"{skip} builds on Phase {blocked[phase]} (not [x])"
            elif entry is not None and entry not in FINISHED:  # its own task: never a stale claim to ask about
                yield f"{skip} task {entry} in the register"
            elif phase in claims:
                yield claim_line(state_check, phase, *claims[phase], today)
            elif entry is not None:
                if entry == "dropped":
                    yield f"{skip} dropped"
                else:
                    yield f"{skip} register says {entry}, ROADMAP still [ ]: look first"
            else:
                start.append(phase)
    if start:
        picks = start[:free]
        steps = "; ".join(f"`slots --take {n}`, then a task with brief `/dev next {n}`" for n in picks)
        yield f"start next free phase(s): {', '.join(picks)} — {steps}; no question"
    else:
        yield f"no free phase in {heading}"


HOLD_TAIL = ("start nothing and do not ask to resume; the owner says when "
             "(then lead-register.py hold {repo} --off)")


def hold_text(d):
    hold = d.get("hold")
    text = hold.get("text") if isinstance(hold, dict) else None
    return " ".join(text.splitlines()) if isinstance(text, str) else ""


def next_lines(path, d, maximum=DEFAULT_MAX, merged_phase=None):
    repo = d["repo"]
    root, ref = d.get("root"), f"origin/{d.get('main', 'main')}"
    if hold := hold_text(d):
        yield f"on hold: {hold} — {HOLD_TAIL.format(repo=repo)}"
        return
    tasks = [t for t in d["tasks"] if isinstance(t, dict)
             and all(isinstance(t.get(key), str) and t.get(key) for key in ("phase", "kind", "status"))]
    *_, free = slot_counts(path, tasks, maximum)
    if free <= 0:
        yield "no free slot: start nothing"
        return
    state, milestones = "", []
    if root:
        roadmap, state, prefix = project_files(root, ref)
        if roadmap is None or state is None:
            yield f"cannot read {ref}:{prefix}ROADMAP.md: start no phase; git fetch, then lead-register.py next {repo}"
            return
        quota = load_sibling("codex-quota")
        state = "\n".join(quota.unfenced(state))
        roadmap = "\n".join(quota.unfenced(roadmap))
        pause = next((line.strip() for text in (state, roadmap) for line in text.splitlines()
                      if quota.PAUSED.search(line)), None)
        if pause:
            yield f"on hold: {pause} — {HOLD_TAIL.format(repo=repo)}"
            return
        state_check = load_sibling("state-check")
        milestones = state_check.milestones(roadmap)
    merged_milestone = next((phases for _, _, _, phases in milestones
                             if any(phase == merged_phase for phase, _ in phases)), [])
    milestone_due = (any(line.lstrip().startswith("Milestone End pending:") for line in state.splitlines())
                     # live: merged and deployed, the milestone is closed even while the task stays open
                     or any(t.get("kind") == "milestone-end" and t.get("status") not in (*FINISHED, "live")
                            for t in tasks)
                     or (bool(merged_milestone) and all(status in "xX—" for _, status in merged_milestone)))
    if milestone_due:
        yield "Milestone End due: start a milestone-end task first, no phase"
    kinds = ("debug", "ui") if milestone_due else SLOT_KINDS
    queued = sorted((t for t in tasks if t.get("status") == "queued" and t.get("kind") in kinds and not reserved(t)),
                    key=lambda t: t.get("updated") or "")
    for task in queued[:free]:
        key = task.get("phase")
        yield f"start queued: {key} (slots --take {key}, then its task)"
    free -= len(queued)
    if free > 0 and not milestone_due:
        if root:
            yield from phase_lines(tasks, roadmap, root, ref, prefix, free, state_check, milestones)
        else:
            yield f"start next free phases: run `lead-register.py next {repo} --root <folder with ROADMAP.md>`"
    if root:
        yield "first: state-check.py check — quality:/cause: phases go before these"


def worktree_lines(tasks, top, main):
    r = run("git", "-C", top, "worktree", "list", "--porcelain")
    if r is None or r.returncode:
        raise OSError(f"git worktree list failed in {top}")
    busy = {os.path.realpath(t["worktree"]): "task paused" if t.get("status") == "paused" else "task running"
            for t in tasks if t.get("worktree") and t.get("status") not in FINISHED}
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
        task = busy.get(os.path.realpath(path))
        why = (task if task else
               "uncommitted" if st is None or st.returncode or st.stdout.strip() else
               "unpushed" if not pushed else "PR not merged" if not merged else None)
        out.append(f"not removable: {branch} ({why})" if why else f"candidate: {branch} {path}")
    return out


OWNER = ("product", "rule", "beyond dev", "access")
LIVE_REMINDER = '(a live deploy: all of `ci.md` "Live deploy", rollback plan, checks, red → roll back)'
ROLLBACK_FIELD = 'rollback <trigger, steps, time to restore | none> (ci.md, "Live deploy")'
# Words that say nothing about what a decision is about (a QUESTION's own frame, filler in English and German).
FRAME = {w[:5] for w in {"recom", "optio", "owner", "produ", "beyon", "acces", "quest", "phase", "with", "that", "this", "from", "have",
         "will", "what", "when", "which", "also", "only", "then", "than", "into", "each", "should", "oder", "nicht",
         "eine", "einer", "einen", "dann", "wenn", "auch", "noch", "soll", "sollen", "werde", "wird", "sind", "nach",
         "über", "durch", "inhab", "appro", "freig", "diese", "dieser", "immer", "bitte", "same", "like", "make",
         "nehmen", "nutzen", "machen", "unsere", "your", "there", "where", "kann", "können", "dass", "beim", "einem"}}


def words(text):
    """The content words of a text, each cut to its first five letters, so `Stellen`/`Stelle` and `kaufmännisch`
    meet; acronyms (`VAT`, `DB`) count whole; dates, numbers and other short words carry no subject."""
    return ({w[:5] for w in re.findall(r"[^\W\d_]{4,}", text.casefold())} - FRAME
            | {w.casefold() for w in re.findall(r"\b[A-ZÄÖÜ]{2,3}\b", text)})


def related(decision, question):
    """Two shared content words, or one shared long word (a compound noun such as `Rechnungsnummer`)."""
    shared = words(decision) & words(question)
    longs = {w[:5] for w in re.findall(r"[^\W\d_]{9,}", decision.casefold())} & {
        w[:5] for w in re.findall(r"[^\W\d_]{9,}", question.casefold())}
    return len(shared) >= 2 or bool(longs - FRAME)


def normalize_scope(scope):
    return " ".join(scope.split())


def question_step(question):
    """Return the question without the step field, and its (action, scope) if recognized."""
    options = re.search(r";\s*options\b", question, re.I)
    if not options:
        return question, None
    field = re.compile(r";\s*step:\s*([^;]*)", re.I)
    steps = list(field.finditer(question))
    if not steps:
        return question, None
    if len(steps) > 1:
        return field.sub("", question), None
    step = steps[0]
    if step.start() < options.end():
        return question, None
    action, scope = (*step[1].split(maxsplit=1), "", "")[:2]
    scope = normalize_scope(scope)
    return question[:step.start()] + question[step.end():], (action, scope) if action in ACTIONS and scope else None


def record_decision(t, text, step=None):
    decision = {"at": now(), "text": text}
    if step:
        decision["action"], decision["scope"] = step
    t.setdefault("decisions", []).append(decision)


def settling(tasks, t, question, step):
    """Find the one exact decision, or collect the usual candidates for the lead. Two or more exact decisions on the
    same step (an approval and a later withdrawal) are no unique match: they become candidates the lead reads."""
    candidates, exact = [], []
    for entry in tasks:
        for decision in entry.get("decisions") or []:
            if not isinstance(decision, dict):
                continue
            action, scope = decision.get("action"), decision.get("scope")
            phase = entry.get("phase")
            if step and action in ACTIONS and isinstance(scope, str) and scope:
                if step == (action, normalize_scope(scope)):
                    exact.append((phase, decision))
                continue
            text = decision.get("text", "")
            if entry is t or related(text, question):
                candidates.append((phase, text))
    if len(exact) == 1:
        return exact[0], []
    return None, [(p, d.get("text", "")) for p, d in exact] + candidates


def answer(t, question_id, text):
    questions = re.split(r" \|\| (?=QUESTION\b)|\n", t.get("question") or "")
    matching = []
    for i, question in enumerate(questions):
        match = re.match(r"^QUESTION\s+([^\s:]+)\s*:", question)
        if match and match[1] == question_id:
            matching.append(i)
    if len(matching) != 1:
        return None
    _, step = question_step(questions.pop(matching[0]))
    record_decision(t, text, step)
    remaining = " || ".join(q for q in questions if q.strip())
    if remaining:
        t["question"] = remaining
    else:
        t.update(status="running", question=None)
        t.pop("sentBack", None)
    return [f'relay verbatim: openbot.message_task to {t.get("taskId") or "<task id>"} "{text}"']


CLOSED_ALREADY = "closed already: nothing to do"


def closing(t, main, repo):
    task = t.get("taskId") or "<task id>"
    notice = t.get("notice")
    out = []
    if notice:
        out.append(f"tell the owner in one line, no question: {notice['text']}")
    out.append(f"openbot.close_task {task}")
    if notice:
        out.append(f"after that line goes out, run `lead-register.py told {repo} {t['phase']}`")
    return out + [f"its link's server, if any: machine.py port free <port> --holder {t.get('branch')} --stop",
                  "clean-up: `lead-register.py worktrees`; then the start lines below (queued first, then free phases)",
                  f"every phase of the milestone [x] or [—] on origin/{main}: a `milestone-end` task, \"append `Milestone End "
                  "pending: <milestone>` to STATE.md, then `/dev`\""]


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


def judge(t, text, repo="<repo>", tasks=(), root=None):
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
    questions = [x for x in lines if x.startswith("QUESTION")]
    first = next((x for x in lines if re.match(r"(DONE|WAIT)\b", x)), "")
    live_done = not questions and first.startswith("DONE") and (t.get("live") or t.get("status") == "live")
    replaying = live_done and t.get("status") == "closed"
    if replaying and not t.get("notice"):
        return out + [CLOSED_ALREADY]
    for x in lines:
        link = re.search(r"\b(?:Prototype|URL):\s*(https?://\S+)", x)
        if link:
            if not replaying:
                t["note"] = link.group(0)
            out.append(f"link {link.group(1)}: name it at each mention of the phase once curl gives 200; dead: the task restarts it (companion.md)")
    send = f"openbot.message_task to {t.get('taskId') or '<task id>'}"
    if questions:
        unsettled, gaps, known = [], [], []
        for question in questions:
            i = (re.match(r"QUESTION\s+([^\s:]+)", question) or [None, "?"])[1]
            body, step = question_step(question)
            exact, candidates = settling(tasks or [t], t, body, step)
            if exact:
                phase, decision = exact
                date = decision["at"][:10]
                text = decision["text"].replace("\r", r"\r").replace("\n", r"\n")
                out.append(f'settled {i} by ({phase}) {text}: {send} '
                           f'"{i}: decided {date}: {text}; take it, go on" {LIVE_REMINDER}')
                continue
            unsettled.append((i, question))
            known.append((i, candidates))
            if missing := question_gaps(body):
                gaps.append((i, missing))
        if not unsettled:
            t.update(status="running", question=None)
            t.pop("sentBack", None)
            return out
        if any(i not in t.get("sentBack", []) for i, _ in gaps):
            t["sentBack"] = [*t.get("sentBack", []), *(i for i, _ in gaps)]
            out.append(f"send back, the owner is not asked: {send}:")
            out += [f"  {i} lacks {'; '.join(g)}." for i, g in gaps]
            out.append("  If none of product | rule | beyond dev | access applies, take your recommended option now, record it "
                       "as your own call and go on; else end with all QUESTION lines again, complete.")
            return out
        t.update(status="question", question=" || ".join(q for _, q in unsettled))
        if any(k for _, k in known):
            out.append(f"decided already? Read each; one that settles its question: {send} \"<id>: decided <date>: <text>; "
                       f'take it, go on" {LIVE_REMINDER}, '
                       "no card. An approval covers its work's later commits and fix rounds; a changed "
                       "step (another migration, other data, target or recipients) or another action is asked. All "
                       f"settled: `set {repo} {t['phase']} --status running --no-question`; else `--question` with the "
                       "rest, asked as below:")
            out += [f"  {i} <- ({p}) {d}" for i, k in known for p, d in k]
        out.append(f"ask the owner: {', '.join(i for i, _ in unsettled)}" + (
            f" (still incomplete, say so: {'; '.join(f'{i} lacks ' + ', '.join(g) for i, g in gaps)})" if gaps else ""))
        out.append("not if its options touch none of product, rule, beyond dev, access, if it asks whether to fix on, or if a look "
                   f"is asked without a URL (`openbot-lead.md`): send it back, then `set <repo> {t['phase']} --status running --no-question`")
        return out
    if live_done:
        if not replaying:
            if notice := t.get("notice"):
                first = f"{notice['text']} | {first}"
            t.update(status="closed", question=None, notice={"at": now(), "text": first})
        return out + closing(t, t.get("main") or "main", repo)
    if first.startswith("WAIT"):
        if t.get("status") == "paused":  # a late or repeated report takes no slot back
            return out + ["stays paused: before it goes on, `slots --take`"]
        t["status"] = "wait"
        return out + ["waits by itself: no message. Only for a date or an event outside the task: "
                      f"`set {repo} {t['phase']} --status paused`, it frees the slot"]
    if not first.startswith("DONE"):
        return out + [f"{send}: finish with `DONE` or `QUESTION`"]
    own = re.search(r"\bown calls:?\s+(.+?)\s*$", first, re.I)
    if own and not re.match(r"none\b", own.group(1), re.I):
        if own.group(1) not in [c.get("text") for c in t.get("ownCalls", []) if isinstance(c, dict)]:
            t.setdefault("ownCalls", []).append({"at": now(), "text": own.group(1)})
        out.append(f"tell the owner in one line, no question; own calls: {own.group(1)}")
    pr = re.search(r"https?://\S+/pull/(\d+)", first)
    if "context full" in first:
        out.append(f"new task, same worktree {t.get('worktree')}: /dev next {t['phase']} on {t.get('branch')}")
    elif pr:
        if t.get("kind", "phase") == "phase" and (gap := gate_gap(root, t.get("branch"), t["phase"])):
            return out + [f'send back, no merge yet: {send} "{gap} on {t.get("branch")} has no `## Quality Gate` '
                          'section: finish SKILL.md steps 4d-7 (`check-evidence.py check` exits 0), push, then DONE"']
        live = re.search(r";\s*live\s+(no|after merge|by merge)\s*(?=;|$)", first, re.I)
        if not live:
            return out + [f'send back, no merge yet: {send} "add to DONE: live <no | after merge | by merge>; '
                          f'{ROLLBACK_FIELD}"']
        deploy = live[1].lower()
        field = re.search(r";\s*rollback\s+([^;]+)", first, re.I)
        rollback = field[1].strip() if field else ""
        if deploy != "no" and (rollback.casefold() in {"", "tbd", "todo", "n/a", "-", "?", "none", "…", "..."}
                               or re.fullmatch(r"<[^<>]*>", rollback)):
            return out + [f'send back, no merge yet: {send} "a merge that goes live needs its rollback first: '
                          f'add to DONE: {ROLLBACK_FIELD}"']
        if deploy == "no":
            t.pop("liveDeploy", None)
        else:
            t["liveDeploy"] = deploy
        if rollback:
            t["rollback"] = rollback
        else:
            t.pop("rollback", None)
        t.update(status="merging", pr=pr.group(0))
        out.append("merge: python3 \"$DEV_DIR/scripts/merge-when-green.py\" --repo <main checkout path> "
                   f"--pr {pr.group(1)} --follow-deploy")
    else:
        t["status"] = "done"
        out.append("no PR: nothing to merge")
    t["question"] = None
    return out


def merge_end(t, code, on_main, main, repo, live="derive", sha=None, tasks=()):
    """Write the merge helper's exit code into the entry; return the lines that say what the lead does next."""
    task = t.get("taskId") or "<task id>"
    send = f"openbot.message_task to {task}"
    deploy = t.get("liveDeploy")
    if live == "derive":
        live = "yes" if deploy else "no"
    if (code == 0 and on_main == "yes" and live == "yes"
            and t.get("status") == "closed" and sha is not None and t.get("liveOk") == sha):
        return [CLOSED_ALREADY] + (closing(t, main, repo) if t.get("notice") else [])
    t["main"] = main
    if code != 5:
        t.pop("notReady", None)
    if code == 0 and on_main == "yes" and live == "yes":
        t.update(status="live", live=True, merged=sha, liveOk=sha)
        checks = 'live deploy of that commit and its checks per ci.md, "Live deploy"'
        # a merge window: several tasks share one merge commit; the first deploys it, the others only check
        mate = next((u for u in tasks if u is not t and sha and u.get("liveOk") == sha
                     and u.get("liveDeploy") == "after merge"), None)
        if mate:
            checks = f'phase {mate["phase"]}\'s task deploys it: check live (ci.md, "Live deploy" steps 3-4)'
        elif deploy == "by merge":
            checks = 'the merge already deploys: check live (ci.md, "Live deploy" steps 3-4)'
        rollback = t.get("rollback")
        if rollback and rollback.casefold() != "none":
            checks += f", red → roll back by your rollback: {rollback}"
        return [f'{send} "merged as {sha or "<merge sha>"} on {main}: {checks}, then DONE"; '
                'no card. Close at its DONE (`report`).']
    if code == 0 and on_main == "yes":
        t["status"] = "closed"
        return closing(t, main, repo)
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
        return [f'{send} "merge refused (exit 6): <the helper\'s evidence lines verbatim>; complete the gate '
                '(`check-evidence.py check` exits 0), push, then DONE"; not the owner: its next DONE starts the merge again']
    if code == 8 and live == "yes":
        t.update(status="live", live=True, merged=sha)
        return [f"{send} \"deploy red on {main}: if it reached live, roll back per your rollback plan and check "
                "(ci.md, \"Live deploy\", step 4), then DONE\"; no card", "a new task: /dev debug <run url>"]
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
    s.add_argument("--decided", metavar="TEXT", help="the owner's answer or approval, verbatim with date")
    s.add_argument("--action", choices=ACTIONS)
    s.add_argument("--scope")
    rp = sub.add_parser("report")
    rp.add_argument("repo")
    rp.add_argument("phase")
    rp.add_argument("--root")
    td = sub.add_parser("told", help="record that the owner received the notice")
    td.add_argument("repo")
    td.add_argument("phase")
    an = sub.add_parser("answer")
    an.add_argument("repo")
    an.add_argument("phase")
    an.add_argument("--id", required=True, help="the id of the open QUESTION to answer")
    me = sub.add_parser("merge-end")
    me.add_argument("repo")
    me.add_argument("phase")
    me.add_argument("--exit", type=int, required=True, dest="code")
    me.add_argument("--on-main", choices=("yes", "no"))
    me.add_argument("--main")
    me.add_argument("--root")
    me.add_argument("--live", choices=("yes", "no"), default="derive",
                    help="override whether the task goes live (default: derive from DONE)")
    me.add_argument("--sha", help="the merge commit the helper reported")
    ls = sub.add_parser("list")
    ls.add_argument("repo")
    ls.add_argument("--open", action="store_true")
    sl = sub.add_parser("slots")
    sl.add_argument("repo")
    sl.add_argument("--max", type=int, default=DEFAULT_MAX)
    sl.add_argument("--take", metavar="PHASE")
    nx = sub.add_parser("next")
    nx.add_argument("repo")
    nx.add_argument("--root")
    nx.add_argument("--main")
    nx.add_argument("--max", type=int, default=DEFAULT_MAX)
    hd = sub.add_parser("hold")
    hd.add_argument("repo")
    hd.add_argument("--off", action="store_true")
    wt = sub.add_parser("worktrees")
    wt.add_argument("repo")
    wt.add_argument("--path", required=True)
    wt.add_argument("--main", default="main")
    a = ap.parse_args()
    if a.cmd == "set" and (a.action is not None or a.scope is not None):
        if a.action is None or a.scope is None or not a.decided:
            s.error("--action and --scope must be used together with --decided")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", a.repo):
        print("repo: a plain directory name", file=sys.stderr)
        return 2
    if a.cmd == "answer":
        sys.stdin.reconfigure(newline="")
    text = sys.stdin.read() if a.cmd in ("report", "answer") else ""
    if a.cmd == "hold" and not a.off:
        text = sys.stdin.read().strip()
        if not text:
            print("hold: give the owner's dated words on stdin", file=sys.stderr)
            return 2
    if a.cmd == "report" and not text.strip("`* \n\t"):
        print("report: give the task's report on stdin", file=sys.stderr)
        return 2
    if a.cmd == "merge-end" and a.code == 0 and not a.on_main:
        print("merge-end: exit 0 needs the runner's --on-main yes|no (`runner.md`, \"Merge\")", file=sys.stderr)
        return 2
    try:
        with locked(a.repo, take=getattr(a, "take", None) is not None) as path:
            d = load(path, a.repo)
            if a.cmd == "hold":
                if a.off:
                    d.pop("hold", None)
                    print("hold lifted: fill free slots again")
                else:
                    d["hold"] = {"text": text, "at": now()}
                    print(f"on hold: {text}")
                save(path, d)
                return 0
            location_changed = False
            if a.cmd in ("next", "report", "merge-end"):
                if a.root is not None:
                    root = a.root if os.path.isabs(a.root) else os.path.abspath(a.root)
                    location_changed = d.get("root") != root
                    d["root"] = root
                if (main_branch := getattr(a, "main", None)) is not None:
                    location_changed |= d.get("main") != main_branch
                    d["main"] = main_branch
            if a.cmd == "next":
                if location_changed:
                    save(path, d)
                for line in next_lines(path, d, a.max):
                    print(line)
                return 0
            if a.cmd in ("report", "told", "answer", "merge-end"):
                t = next((x for x in d["tasks"] if x["phase"] == a.phase), None)
                if a.cmd == "answer" and (t is None or t["status"] != "question"):
                    print(f"answer: no open question for {a.phase} in {a.repo}", file=sys.stderr)
                    return 2
                if t is None:
                    print(f"no entry {a.phase} in {a.repo}: `set` it first", file=sys.stderr)
                    return 2
                if a.cmd == "told":
                    notice = t.get("notice")
                    if not notice:
                        print(f"nothing to tell: {a.phase} has no open notice")
                        return 0
                    t.setdefault("told", []).append({**notice, "toldAt": now()})
                    del t["notice"]
                    save(path, d)
                    print(f"owner told: {a.phase}")
                    return 0
                replay = False
                if a.cmd == "report":
                    before = t.copy() if t.get("status") == "closed" and t.get("notice") else None
                    out = judge(t, text, a.repo, d["tasks"], d.get("root"))
                    replay = t == before  # replaying an open notice does not touch the entry
                elif a.cmd == "answer":
                    if not text.strip():
                        print("answer: give the owner's answer on stdin", file=sys.stderr)
                        return 2
                    out = answer(t, a.id, text)
                    if out is None:
                        print(f"answer: no open question with id {a.id} for {a.phase} in {a.repo}", file=sys.stderr)
                        return 2
                else:
                    out = merge_end(t, a.code, a.on_main, d.get("main", "main"), a.repo, a.live, a.sha, d["tasks"])
                    replay = out[0] == CLOSED_ALREADY
                if not replay:
                    if t.get("status") != "paused":  # a late report: the resume still needs its slot
                        t.pop("reserved", None)
                    t["updated"] = now()
                if not replay or location_changed:
                    save(path, d)
                print("\n".join(out))
                status = t.get("status")
                merged = (a.cmd == "merge-end" and not replay
                          and (a.code == 8 or (a.code == 0 and a.on_main == "yes")))
                if a.cmd == "report" or (merged and status in ("closed", "live", "deploy-red")):
                    merged_phase = a.phase if merged and status in ("closed", "live") and t.get("kind") == "phase" else None
                    try:
                        for line in next_lines(path, d, merged_phase=merged_phase):
                            print(line)
                    except (machine.Broken, ValueError, OSError) as e:
                        print(f"start lines unavailable: {e}")
                return 0
            if a.cmd == "set":
                t = next((x for x in d["tasks"] if x["phase"] == a.phase), None)
                if t is None:
                    t = new_entry(a.phase)
                    d["tasks"].append(t)
                if a.status:
                    t.pop("reserved", None)
                if a.status == "live":
                    t["live"] = True
                for arg, key in FIELDS:
                    v = getattr(a, arg)
                    if v is not None:
                        t[key] = v
                if a.question is not None:
                    t["question"] = a.question
                if a.no_question:
                    t["question"] = None
                    t.pop("sentBack", None)
                if a.decided:
                    record_decision(t, a.decided, (a.action, normalize_scope(a.scope)) if a.action else None)
                t["updated"] = now()
                save(path, d)
                if a.status in ("closed", "dropped"):
                    try:
                        for line in next_lines(path, d):
                            print(line)
                    except (machine.Broken, ValueError, OSError) as e:
                        print(f"start lines unavailable: {e}")
                return 0
            tasks = d["tasks"]
            if a.cmd == "worktrees":
                print("\n".join(worktree_lines(tasks, a.path, a.main)))
                return 0
            if a.cmd == "slots":
                own = None
                if a.take is not None:
                    if hold := hold_text(d):
                        print(f"on hold: {hold} — start nothing (lead-register.py hold {a.repo} --off)")
                        return 5
                    own = next((t for t in tasks if t["phase"] == a.take), None) or new_entry(a.take)
                    if own["kind"] not in SLOT_KINDS:
                        print(f"no slot needed: {a.take} is a {own['kind']} task")
                        return 0
                    if own["status"] in ("live", "question"):
                        print(f"no slot needed: {a.take} is {own['status']}")
                        return 0
                    if own["status"] in FINISHED:
                        print(f"{a.take} is {own['status']}: a new task needs its own entry", file=sys.stderr)
                        return 2
                    if own["status"] in WORKING:
                        print("\n".join([f"{a.take} holds its slot already ({own['status']})", *silent_lines([own])]))
                        return 0
                tasks = [t for t in tasks if t is not own]  # its own earlier reservation does not refuse it
                n, total, cap, held, free = slot_counts(path, tasks, a.max)
                kept = f", {sum(held.values())} kept free for {', '.join(sorted(held))}" if held else ""
                mine = 0
                again = own is not None and reserved(own)
                if free > 0 and own:
                    own["reserved"] = own["updated"] = now()
                    if all(t is not own for t in d["tasks"]):
                        d["tasks"].append(own)
                    save(path, d)
                    mine = 1
                print(f"tasks working: {n + mine} of {a.max} in {a.repo}, {total + mine} of {cap} on the machine{kept}")
                for line in silent_lines(d["tasks"]):
                    print(line)
                if free <= 0:
                    print("no free slot: " + ("project" if n >= a.max else "machine") + " cap reached")
                    return 5
                if again:
                    print(f"already reserved for {a.take}, renewed: start it only if you reserved it; else its start is under way")
                elif own:
                    print(f"slot reserved for {a.take} for {TAKE_TTL // 60} min: start the task, then `set --status running`")
                return 0
            for t in tasks:
                if isinstance(notice := t.get("notice"), dict):
                    print(f"tell the owner ({t['phase']}): {notice['text']}; then lead-register.py told {a.repo} {t['phase']}")
            for t in tasks:
                if a.open and t.get("status") in FINISHED:
                    continue
                print(" | ".join(str(t.get(k) or "-") for k in
                                 ("phase", "kind", "status", "title", "taskId", "branch", "pr", "question")))
            for t in tasks:
                for x in t.get("decisions") or []:
                    if isinstance(x, dict):
                        print(f"decided ({t.get('phase')}): {x.get('text')}")
            for line in silent_lines(tasks):
                print(line)
            return 0
    except machine.Broken as e:
        print(str(e), file=sys.stderr)
        return 6
    except (ValueError, OSError) as e:
        print(f"register unreadable: {e}", file=sys.stderr)
        return 6


if __name__ == "__main__":
    sys.exit(main())

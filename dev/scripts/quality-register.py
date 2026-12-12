#!/usr/bin/env python3
"""The project's quality register: every finding the gate does not fix at once, one JSON line each.

    quality-register.py add --class C --key K --at FILE:LINE [--at …] --by "phase N" --text T
                            [--source ANALYZER] [--guard CHECK] [--branch B] [--date YYYY-MM-DD] [--round K]
                            [--root DIR]
    quality-register.py add --class Q --priority P1|P2|P3 --by "phase N" --text QUESTION --kind ui|fact
                            --background B --option "LABEL: EFFECT" --option … --why REASON [--at …] [--key K]
    quality-register.py set ID [--status "open | planned: phase N | fixed: <sha> | dropped: <reason>"] [--branch B]
    quality-register.py set QID --status "answered: phase N | dropped: <reason>"
    quality-register.py set QID [--kind …] [--background …] [--option … --option …] [--why …] [--text …] [--priority P]
    quality-register.py list [--all] [--priority P1] [--class C] [--key K] [--file PATH] [--planned N]
                             [--group key] [--count] [--json]
    quality-register.py list --questions [--ref origin/<main>] [--all] [--priority P] [--key K] [--count] [--json]
    quality-register.py check [--fix]
    quality-register.py verify [--apply]

The register is `docs/quality/register.jsonl` next to ROADMAP.md (`--root`, default: the working
directory), one object per line. It replaces the phase file's `## Minor (deferred)` for code findings
(gate.md, Step B); hand-overs to later phases stay `## Traps` in the phase file, feature ideas go to the
ROADMAP backlog. Gate records written before it keep their `## Minor (deferred)` and stay valid.

Why JSON lines in one file: the gate, Milestone End and status read it by script (filters, counts,
grouping by cause), every entry is one line, so a parallel phase branch adds lines without touching
others, and `docs/quality/.gitattributes` (`register.jsonl merge=union`, written by `add`) merges two
branches' additions without a conflict. An entry both branches changed then exists twice with one id;
every reader merges those, `check` notes them and `check --fix` (and every `add`/`set`) stores the merge: locations, reports and
added texts united, the furthest status kept (fixed > dropped > planned > open). People read it through `list`.

Entry fields:
    id        "<phase>-<n>" — the phase that first reported it, on its own branch (its phase file names
              the branch, or the branch is phase-<N>-…): n counts per phase, one branch per phase. Any other
              origin (another branch, an import, --by "check 2026-12-05"): the slug of --by plus 4+ hex
              of the finding, e.g. "check-2026-12-05-3fa2" — two branches never give two findings one id,
              and one finding added on two branches gets one id (merged). Older ids stay valid.
    key       cause key, area and mechanism in kebab-case: "form-label-wiring", "shell-pipe-status". A new
              key takes letters only ("accessibility", not "a11y"): a secret scanner's generic rule (gitleaks
              generic-api-key) reads `"key": "a11y-…"` as a token once the value has a digit; letters-only
              values never match it. Keys already in the register stay usable.
    class     F           defect with user impact (wrong result, broken page or URL, wrong display,
                          crash, barrier)
              R-reachable security, data integrity, calculation or noticeable performance risk on a
                          real path
              R-latent    the same only as a second line of defence or in theory
              W           maintainability (dead code, docs, duplicates, structure); W-test: a test gap.
                          A W or W-test entry for a weak test (class W-test or a test key such as
                          `test-cannot-fail`) at a test file the reporting phase changed (`--by "phase N"`,
                          diff against its phase file's `Phase base:`) is refused: a weak test of the
                          phase is critical, fixed in this gate's fix dispatch (gate.md Step B) — unless
                          --round is 3 or more: from round 3 a new finding that is critical only by the
                          triage goes to the register instead of another round
              S           style or convention; --guard names the lint, test or check that would
                          enforce it, without one it is fixed when the file is next touched
              (FP and Q are no entries: a false positive is dismissed with its reason in the gate
              summary, an open question goes to the owner.)
    priority  P1 for F and R-reachable, P2 for R-latent, P3 for W, W-test and S — set from the class
    at        ["path:line", …] — every location of this cause (path:line or path:line-line)
    text      the finding in one sentence
    source    the analyzer that reported it first (optional)
    guard     the proposed automatic check (optional, S and W)
    seen      [{"by": "phase 14", "date": "2026-12-01"}, …] — first report first; its length is the
              number of reports (one per phase or run)
    status    open | planned: phase N | fixed: <sha> | dropped: <reason>
    branch    the code exists only on this branch (a side line, e.g. desktop): verify reads it there
    round     the gate's fix round that found it (--round; from 3 on gate.md Step B registers it)

Text, key and guard are committed: never write a name the project's guards forbid outside their files
(a `git grep` check in CI or AGENTS.md) — describe it ("the 3-D Secure skip switch in
src/config/switches.ts"); a project may also exclude docs/quality/ from such a guard.

Owner questions (class Q) are no findings: `add --class Q` writes them to docs/quality/questions.jsonl
(union merge too) with --priority P1 (answer changes a decision soon), P2 (default) or P3, location
(path or path:line) and key optional; the same open question asked again counts a repeat. Another session
asks it later, so it is stored ready to ask: what code, configuration, docs or a decision answers is looked up,
never stored. All required, in plain words for somebody who does not know the code:
    --text        one question, naming the place in the product
    --background  2-3 sentences: what it is about, how it is today, why it matters
    --option      2 to 4 times "label: effect", the recommended one first
    --why         the reason for the recommendation
    --kind        ui: variants of look, layout, flow or behaviour; asked with a clicked-through Visual Companion
                  page (runtime.md). fact: scope, rule, data, cost, rights, also a label's wording or one yes/no
Entries from before 4.71 lack these fields: they stay valid, `list --questions` marks them `incomplete`, `set QID`
completes them (`--option` replaces all options). `list --questions` shows each with its background and options,
P1 first, and how it is asked: now, `ui` (page first) or `incomplete`; `--ref` reads a commit instead of the
working directory. Who asks, checks and records them: commands.md, "Open questions".

`add` dedupes: an open or planned entry with the same key, the same priority and a location in the same
file is the same cause — new locations join its `at` (other wording joins `text` as "— also <loc>: <text>",
so no finding is lost; a known location only counts), the reporting phase joins `seen` (once per phase),
no new entry. Not the same finding: one of another priority (a note never hides in, or raises, a P1
entry) and an entry planned for the reporting phase itself (that phase is fixing it; its gate reports
something new, which closing the phase must not mark fixed) — `new: … (same key and file: <id>)`.
It prints `new: <id> …` or `repeat: <id> (seen <n>x) …`, then `cause rule: …` once the key's open
entries were reported 3 times in all (3 entries, or fewer reported more often): plan one cause phase
for the key instead of a fix per entry (commands.md, "Quality and cause phases"). If ROADMAP.md (next
to docs/) already has an open `Phase <N>: Cause: <key>`, it prints `cause phase: Phase <N> … set <ids>
"planned: phase <N>"` for the key's open entries instead — never a second cause phase. `list` shows open
and planned entries, P1 first; `--group key` counts them per cause key, most first, and marks the keys
the cause rule hits (`[cause rule]`) or an open cause phase takes (`[cause phase <N>]`). `--planned N`
shows the entries "planned: phase N": the source of that phase's criteria.

`verify` (Milestone End, before the quality phase is planned) checks every open and planned entry
against the code: no file of its `at` exists any more → `gone:` (`--apply` sets `dropped: code
removed`); a file HEAD's history renamed → `moved:` (`--apply` moves the locations); files HEAD's
history never had but another branch's tip has → `elsewhere:` (never dropped; `set ID --branch B`);
an entry with `branch` is read on that branch (or origin/<branch>); a line past the file's end, or
none of the `code` the text quotes still in its files → `check:` — read the code, then `set` it
`fixed: <sha>` or leave it. Paths are relative to --root or, failing that, to the git top level.

`add`, `set` and `check` report a register or questions file git ignores (e.g. `docs/*` in .gitignore):
it would never be committed. Exit codes: 0 ok, 1 problems found (check), a rejected entry or an
ignored file (the entry is written), 2 usage error.
"""
import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REGISTER = Path("docs") / "quality" / "register.jsonl"
QUESTIONS = REGISTER.with_name("questions.jsonl")
ATTRIBUTES = ("register.jsonl merge=union", "questions.jsonl merge=union")
PRIORITY = {"F": "P1", "R-reachable": "P1", "R-latent": "P2", "W": "P3", "W-test": "P3", "S": "P3"}
NOT_ENTRIES = {"FP": "a false positive is no entry: write its reason and reference (decision, ADR) in the gate summary",
               "Q": "an open question is no entry: ask the owner (gate summary 'Questions:')"}
KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
NEW_KEY = re.compile(r"^[a-z]+(?:-[a-z]+)*$")  # new keys: no digits (secret scanners read "key": "a11y-…" as a token)
AT = re.compile(r"^(?P<path>[^\s:][^:]*):(?P<line>\d+)(?:-\d+)?$")
STATUS = re.compile(r"^(open|planned: phase \S+|fixed: [0-9a-f]{7,40}|dropped: \S.*)$")
Q_STATUS = re.compile(r"^(open|answered: \S.*|dropped: \S.*)$")
Q_FIELDS = ("id", "priority", "text", "seen", "status")
Q_ASK = ("kind", "background", "options", "why")  # what makes a stored question askable (entries before 4.71: none)
Q_KINDS = ("ui", "fact")
OPTION = re.compile(r"^[^:]*[^:\s][^:]*:\s*\S")  # "label: effect"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
Q_AT = re.compile(r"^[^\s:][^:]*(?::\d+(?:-\d+)?)?$")  # a question may name a whole file
RANK = {"fixed": 3, "answered": 3, "dropped": 2, "planned": 1, "open": 0}
CAUSE_RULE = 3
ALSO = " — also "  # `add` joins another finding of the same cause and file to `text`
FIELDS = ("id", "key", "class", "priority", "at", "text", "seen", "status")


def path_of(root, questions=False):
    return Path(root) / (QUESTIONS if questions else REGISTER)


def load(root, questions=False, ref=None):
    """(entries, problems) — entries in file order; a line that is no JSON object is a problem, not an entry.
    With REF the file as that commit has it (none there: no entries)."""
    f = path_of(root, questions)
    if ref:
        repo = Repo(root)
        commit = repo.ref(ref)
        if not commit:
            raise ValueError(f"--ref {ref}: no such commit here (git fetch first?)")
        text = repo.show(commit, (QUESTIONS if questions else REGISTER).as_posix()) or ""
    elif not f.is_file():
        return [], []
    else:
        text = f.read_text(encoding="utf-8")
    entries, problems = [], []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError as exc:
            problems.append(f"line {n}: not JSON ({exc})")
            continue
        if not isinstance(e, dict):
            problems.append(f"line {n}: not an object")
            continue
        entries.append(e)
    return entries, problems


def status_kind(status):
    return str(status).split(":", 1)[0]


def lacks(q):
    """The fields a stored question still needs (missing or malformed) before it can be put to the owner."""
    return [k for k in Q_ASK if not typed(k, q.get(k)) or ask_problems(**{k: q[k]})] + (
        [] if isinstance(q.get("text"), str) and q["text"].strip() else ["text"])


def typed(field, value):
    if field == "options":
        return isinstance(value, list) and all(isinstance(o, str) for o in value)
    return isinstance(value, str)


def ask_problems(kind=None, background=None, options=None, why=None):
    """What is wrong with the given fields (None: not given)."""
    out = []
    if kind is not None and kind not in Q_KINDS:
        out.append("--kind: ui (variants of look, layout, flow or behaviour) or fact")
    out += [f"{name}: empty" for name, v in (("--background", background), ("--why", why))
            if v is not None and not v.strip()]
    if options is not None and not 2 <= len(options) <= 4:
        out.append("--option: 2 to 4 times, the recommended one first")
    out += [f'--option {o!r}: give "label: effect"' for o in options or [] if not OPTION.match(o)]
    return out


def merge_dupes(entries):
    """One entry per id: union merges of two branches leave both versions of a changed line."""
    out, index = [], {}
    for e in entries:
        i = e.get("id")
        if i not in index:
            index[i] = len(out)
            out.append(e)
            continue
        a = out[index[i]]
        if "class" not in e:  # an owner question
            la, le, own = lacks(a), lacks(e), ("text", *Q_ASK)
            if all(a[k] == e[k] for k in own if k != "kind" and k not in la and k not in le):
                a.update({k: e[k] for k in la if k not in le})  # the same wording: each fills the other's gaps
            elif len(le) < len(la):  # two wordings never mix: the more complete version as a whole
                for k in (*own, "priority"):
                    a.pop(k, None)
                    a.update({k: e[k]} if k in e else {})
            if e.get("kind") == "ui":  # seen as a question about looks on one branch: its page comes first
                a["kind"] = "ui"
        elif isinstance(a.get("text"), str) and isinstance(e.get("text"), str):  # texts `add` appended on each branch
            parts = a["text"].split(ALSO)
            a["text"] = ALSO.join(parts + [p for p in e["text"].split(ALSO) if p not in parts])
        for loc in e.get("at", []):
            if loc not in a.setdefault("at", []):
                a["at"].append(loc)
        bys = {s.get("by") for s in a.setdefault("seen", [])}
        for s in e.get("seen", []):
            if s.get("by") not in bys:
                a["seen"].append(s)
                bys.add(s.get("by"))
        a["seen"].sort(key=lambda s: str(s.get("date", "")))
        if RANK.get(status_kind(e.get("status")), -1) > RANK.get(status_kind(a.get("status")), -1):
            a["status"] = e["status"]
    return out


def problems_of(entries):
    out = []
    for e in entries:
        i = e.get("id", "?")
        missing = [k for k in FIELDS if k not in e]
        if missing:
            out.append(f"{i}: missing {', '.join(missing)}")
            continue
        cls = e["class"]
        if cls in NOT_ENTRIES:
            out.append(f"{i}: class {cls} — {NOT_ENTRIES[cls]}")
        elif cls not in PRIORITY:
            out.append(f"{i}: unknown class {cls!r} (one of {', '.join(PRIORITY)})")
        elif e["priority"] != PRIORITY[cls]:
            out.append(f"{i}: priority {e['priority']} but class {cls} is {PRIORITY[cls]}")
        if not isinstance(e["key"], str) or not KEY.match(e["key"]):
            out.append(f"{i}: key {e['key']!r} is not kebab-case (area-mechanism)")
        if not isinstance(e["at"], list) or not e["at"]:
            out.append(f"{i}: 'at' needs at least one file:line")
        else:
            out += [f"{i}: location {a!r} is not path:line" for a in e["at"] if not isinstance(a, str) or not AT.match(a)]
        if not isinstance(e["text"], str) or not e["text"].strip():
            out.append(f"{i}: empty text")
        seen = e["seen"]
        if not isinstance(seen, list) or not seen or not all(
                isinstance(s, dict) and s.get("by") and DATE.match(str(s.get("date", ""))) for s in seen):
            out.append(f"{i}: 'seen' needs [{{\"by\": \"phase N\", \"date\": \"YYYY-MM-DD\"}}, …]")
        if not isinstance(e["status"], str) or not STATUS.match(e["status"]):
            out.append(f"{i}: status {e['status']!r} is not open | planned: phase N | fixed: <sha> | dropped: <reason>")
    return out


def question_problems(qs):
    out = []
    for q in qs:
        i = q.get("id", "?")
        missing = [k for k in Q_FIELDS if k not in q]
        if missing:
            out.append(f"{i}: missing {', '.join(missing)}")
            continue
        if q["priority"] not in ("P1", "P2", "P3"):
            out.append(f"{i}: priority {q['priority']!r} is not P1, P2 or P3")
        if not isinstance(q["text"], str) or not q["text"].strip():
            out.append(f"{i}: empty question")
        if not isinstance(q.get("at", []), list) or not all(isinstance(a, str) and Q_AT.match(a) for a in q.get("at", [])):
            out.append(f"{i}: 'at' must be path or path:line")
        if not isinstance(q["seen"], list) or not q["seen"] or not all(
                isinstance(s, dict) and s.get("by") and DATE.match(str(s.get("date", ""))) for s in q["seen"]):
            out.append(f"{i}: 'seen' needs [{{\"by\": \"phase N\", \"date\": \"YYYY-MM-DD\"}}, …]")
        bad = [k for k in Q_ASK if k in q and not typed(k, q[k])]
        out += [f"{i}: {k!r} has the wrong type" for k in bad]
        if not bad:
            out += [f"{i}: {p}" for p in ask_problems(*(q.get(k) for k in Q_ASK))]
        if not isinstance(q["status"], str) or not Q_STATUS.match(q["status"]):
            out.append(f"{i}: status {q['status']!r} is not open | answered: <where> | dropped: <reason>")
    return out


def dupes(entries):
    """Notes, not problems: every reader merges an id's versions; `check --fix` and every write store the merge."""
    ids = {}
    for e in entries:
        ids[e.get("id")] = ids.get(e.get("id"), 0) + 1
    return [f"note: {i}: id used {n} times (a union merge of two branches) — 'check --fix' merges them"
            for i, n in ids.items() if n > 1]


def save(root, entries, questions=False):
    f = path_of(root, questions)
    f.parent.mkdir(parents=True, exist_ok=True)
    attrs = f.parent / ".gitattributes"
    have = attrs.read_text(encoding="utf-8").splitlines() if attrs.is_file() else []
    missing = [a for a in ATTRIBUTES if a not in have]
    if missing:
        with attrs.open("a", encoding="utf-8") as fh:
            fh.write("".join(a + "\n" for a in missing))
    f.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8")


def ignored(root):
    """'<source>:<line>:<pattern>' when git ignores an untracked register or questions file, else None."""
    for rel in (REGISTER, QUESTIONS):
        if not (Path(root) / rel).is_file():
            continue
        r = git(root, "check-ignore", "-v", str(rel))
        if r is not None and r.returncode == 0 and r.stdout.strip():
            return r.stdout.split("\t", 1)[0].strip()
    return None


def ignored_message(root):
    rule = ignored(root)
    return None if not rule else (
        f"warning: {REGISTER.parent} is ignored by git ({rule}): the register is not versioned and lost with the "
        f"worktree — un-ignore it (e.g. a line `!{REGISTER.parent}/` after that rule) and commit it")


def origin_of(by):
    m = re.fullmatch(r"\s*phase\s+([0-9A-Za-z.]+)\s*", by, re.I)
    return m.group(1) if m else re.sub(r"[^0-9A-Za-z.]+", "-", by.strip().lower()).strip("-") or "x"


def own_phase_branch(root, phase):
    """False when git shows that this branch is not phase <phase>'s: its phase file names another branch, or
    without a phase file the branch name is not phase-<N>[-…]. Outside git: True (nothing to collide with)."""
    r = git(root, "branch", "--show-current")
    if r is None or r.returncode or not r.stdout.strip():
        return r is None or r.returncode != 0
    branch = r.stdout.strip()
    pf = Path(root) / ".dev" / f"phase-{phase}.md"
    if pf.is_file():
        first = pf.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0]
        return first.strip() == f"Branch: {branch}"
    return re.search(rf"(?:^|/)phase-{re.escape(phase)}(?:-|$)", branch) is not None


def next_id(entries, origin, root=".", by="", content=""):
    """'<phase>-<n>' for a phase reporting on its own branch (one branch per phase: n never collides); every
    other origin '<origin>-<4+ hex of the finding>', so two branches never give two findings one id."""
    if re.fullmatch(r"\s*phase\s+\S+\s*", by, re.I) and own_phase_branch(root, origin):
        used = [int(m.group(1)) for e in entries
                for m in [re.fullmatch(re.escape(origin) + r"-(\d+)", str(e.get("id", "")))] if m]
        return f"{origin}-{max(used, default=0) + 1}"
    digest, ids = hashlib.sha1(content.encode("utf-8")).hexdigest(), {str(e.get("id")) for e in entries}
    for n in range(4, 41, 2):
        if f"{origin}-{digest[:n]}" not in ids:
            return f"{origin}-{digest[:n]}"
    raise ValueError("no free id")


def file_of(loc):
    m = AT.match(loc)
    return m.group("path") if m else loc


TEST_KEY = re.compile(r"(^|-)tests?(-|$)")
PHASE_BY = re.compile(r"^phase[ -]?(\d[0-9A-Za-z.]*)\b", re.I)
TEST_DIRS = {"test", "tests", "__tests__", "spec", "e2e"}
TEST_FILE = re.compile(r"^test_.+|.+_(test|spec)\.[^.]+$|.+\.(test|spec)\.[^.]+$")


def is_test_path(path):
    parts = path.split("/")
    return bool(TEST_DIRS & set(parts[:-1])) or bool(TEST_FILE.match(parts[-1]))


def phase_files(root, by):
    """Paths (relative to the git top level) the reporting phase changed, from its phase file's `Phase base:`
    (and `Phase head:`); None when BY names a phase whose files cannot be read, an empty set for other reporters."""
    m = PHASE_BY.match(by.strip())
    if not m:
        return set()
    f = Path(root) / ".dev" / f"phase-{m.group(1)}.md"
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    base = re.search(r"^Phase base:\s*([0-9a-f]{7,40})\b", text, re.M)
    head = re.search(r"^Phase head:\s*([0-9a-f]{7,40})\b", text, re.M)
    if not base:
        return None
    r = git(root, "diff", "--name-only", base.group(1), *([head.group(1)] if head else []), "--")
    if r is None or r.returncode:
        return None
    out = set(r.stdout.split("\n"))
    if not head:
        r = git(root, "ls-files", "--others", "--exclude-standard", "--full-name")
        out.update(r.stdout.split("\n") if r is not None and not r.returncode else [])
    return {p for p in out if p}


def top_path(root, path):
    """PATH (relative to root, else to the git top level) relative to the git top level."""
    top = git_top(root)
    if top is None:
        return path
    for base in (Path(root), top):
        if (base / path).exists():
            return str((base / path).resolve().relative_to(top.resolve()))
    return str((Path(root) / path).resolve().relative_to(top.resolve())) if Path(root).resolve().is_relative_to(
        top.resolve()) else path


def weak_test_refusal(root, cls, key, at, by):
    """A weak test (W/W-test with a test key or class W-test) at a test file the reporting phase changed is
    critical for this gate (gate.md Step B): the message, or None. `add` skips this check from fix round 3
    (--round 3+): such a finding then goes to the register instead of another round."""
    if cls not in ("W", "W-test") or not (cls == "W-test" or TEST_KEY.search(key or "")):
        return None
    tests = sorted({file_of(a) for a in at or []} - {""})
    tests = [t for t in tests if is_test_path(t)]
    if not tests:
        return None
    changed = phase_files(root, by)
    if changed is None:
        print(f"note: weak-test check skipped — no readable `Phase base:` for {by!r} in .dev/", file=sys.stderr)
        return None
    mine = [t for t in tests if top_path(root, t) in changed]
    return (f"a weak test in a test file {by} changes ({', '.join(mine)}) is critical: it goes into this gate's fix "
            "dispatch (gate.md Step B), not into the register") if mine else None


def add(root, cls, key, at, by, text, source=None, guard=None, date=None, priority=None, branch=None, rnd=None,
        fields=None):
    """Returns the output line; raises ValueError for an entry the register refuses."""
    if rnd is not None and rnd < 1:
        raise ValueError(f"--round {rnd}: fix rounds start at 1")
    refusal = None if rnd is not None and rnd >= 3 else weak_test_refusal(root, cls, key, at, by)
    if refusal:
        raise ValueError(refusal)
    if cls == "Q":
        return ask(root, key, at, by, text, source, date, priority, fields)
    if any(v is not None for v in (fields or {}).values()):
        raise ValueError("--kind, --background, --option and --why belong to an owner question (--class Q)")
    if cls in NOT_ENTRIES:
        raise ValueError(f"class {cls}: {NOT_ENTRIES[cls]}")
    if cls not in PRIORITY:
        raise ValueError(f"unknown class {cls!r} (one of {', '.join(PRIORITY)}, Q for an owner question, FP outside the register)")
    if priority and priority != PRIORITY[cls]:
        raise ValueError(f"--priority: a finding's priority comes from its class ({cls} is {PRIORITY[cls]})")
    if not KEY.match(key or ""):
        raise ValueError(f"key {key!r}: kebab-case area-mechanism, e.g. form-a11y-wiring")
    bad = [a for a in at if not AT.match(a)]
    if not at or bad:
        raise ValueError(f"location {', '.join(bad) or '(none)'}: give path:line — without one it is a question, not an entry")
    if not text.strip():
        raise ValueError("empty text")
    date = date or datetime.date.today().isoformat()
    if not DATE.match(date):
        raise ValueError("--date needs YYYY-MM-DD")
    entries, broken = load(root)
    if broken:
        raise ValueError("register unreadable: " + "; ".join(broken))
    entries = merge_dupes(entries)
    if not NEW_KEY.match(key) and key not in {e.get("key") for e in entries}:
        raise ValueError(f"key {key!r}: a new key takes letters only (accessibility, not a11y): secret scanners "
                         f"read a key with digits as a token")
    files = {file_of(a) for a in at}
    same = [e for e in entries if e.get("key") == key and files & {file_of(a) for a in e.get("at", [])}]
    for e in same:
        # A note is no repeat of a P1 entry, and the phase fixing a planned entry reports something new.
        if (status_kind(e.get("status")) in ("open", "planned") and e.get("priority") == PRIORITY[cls]
                and e.get("status") != f"planned: {by}"):
            fresh = [a for a in at if a not in e["at"]]
            # A new location with other wording is a new finding of that cause: keep its text.
            added = fresh and " ".join(text.split()).lower() not in " ".join(str(e.get("text", "")).split()).lower()
            if added:
                e["text"] = f"{e.get('text', '')}{ALSO}{', '.join(fresh)}: {text.strip()}"
            e["at"] += fresh
            if by not in {s.get("by") for s in e.get("seen", [])}:
                e.setdefault("seen", []).append({"by": by, "date": date})
            save(root, entries)
            return (f"repeat: {e['id']} (seen {len(e['seen'])}x) {e['priority']} {e['class']} {key} — "
                    f"{', '.join(e['at'])} [{e['status']}]" + (" (text added)" if added else "")) + cause_rule(entries, key, root)
    closed = [e["id"] for e in same if status_kind(e.get("status")) not in ("open", "planned")]
    beside = [e["id"] for e in same if status_kind(e.get("status")) in ("open", "planned")]
    e = {"id": next_id(entries, origin_of(by), root, by, "\n".join([key, *sorted(at), text.strip()])),
         "key": key, "class": cls, "priority": PRIORITY[cls], "at": list(at),
         "text": text.strip(), "seen": [{"by": by, "date": date}], "status": "open"}
    if source:
        e["source"] = source
    if guard:
        e["guard"] = guard
    if branch:
        e["branch"] = branch
    if rnd is not None:
        e["round"] = rnd
    entries.append(e)
    save(root, entries)
    hint = (f" (closed before: {', '.join(closed)})" if closed else "") + (
        f" (same key and file: {', '.join(beside)})" if beside else "")
    return f"new: {e['id']} {e['priority']} {cls} {key} — {', '.join(at)}{hint}" + cause_rule(entries, key, root)


def ask(root, key, at, by, text, source=None, date=None, priority=None, fields=None):
    """An owner question (class Q) goes to questions.jsonl, ready to ask (commands.md, "Open questions")."""
    fields = {k: (fields or {}).get(k) for k in Q_ASK}
    missing = [f"--{k.removesuffix('s')}" for k in Q_ASK if fields[k] is None]
    if missing:
        raise ValueError(f"a stored question must be ready to ask, missing: {', '.join(missing)} (--help, \"Owner "
                         "questions\"). Code, docs or a decision answers it → look it up instead of storing it")
    bad = ask_problems(**fields)
    if bad:
        raise ValueError("; ".join(bad))
    priority = priority or "P2"
    if priority not in ("P1", "P2", "P3"):
        raise ValueError("--priority: P1, P2 or P3 (how much the answer changes)")
    if key and not KEY.match(key):
        raise ValueError(f"key {key!r}: kebab-case")
    bad = [a for a in at if not Q_AT.match(a)]
    if bad:
        raise ValueError(f"location {', '.join(bad)}: give path or path:line")
    if not text.strip():
        raise ValueError("empty question")
    date = date or datetime.date.today().isoformat()
    if not DATE.match(date):
        raise ValueError("--date needs YYYY-MM-DD")
    entries, broken = load(root, questions=True)
    if broken:
        raise ValueError("questions unreadable: " + "; ".join(broken))
    entries = merge_dupes(entries)
    norm = " ".join(text.split()).lower()
    for e in entries:
        if status_kind(e.get("status")) == "open" and " ".join(str(e.get("text", "")).split()).lower() == norm:
            e.setdefault("at", [])
            e["at"] += [a for a in at if a not in e["at"]]
            if by not in {s.get("by") for s in e.get("seen", [])}:
                e.setdefault("seen", []).append({"by": by, "date": date})
            if lacks(e):
                e.update(fields)
            save(root, entries, questions=True)
            return f"repeat: {e['id']} (asked for {len(e['seen'])}x) {e['priority']} — {e['text']}"
    ident = next_id([dict(x, id=str(x.get("id"))[1:]) for x in entries], origin_of(by), root, by,
                    "\n".join([key or "", *sorted(at), norm]))
    e = {"id": "q" + ident, "priority": priority, "text": text.strip(), "seen": [{"by": by, "date": date}],
         "status": "open", **fields}
    if key:
        e["key"] = key
    if at:
        e["at"] = list(at)
    if source:
        e["source"] = source
    entries.append(e)
    save(root, entries, questions=True)
    return f"question: {e['id']} {priority} — {e['text']}"


CAUSE_PHASE = re.compile(r"^\s*- \[[ ~!]\] Phase ([0-9A-Za-z.]+):? Cause: ([a-z0-9, -]+?)(?: @|$)")


def cause_phases(root):
    """{key: phase} for the cause phases ROADMAP.md (next to docs/) still has open ([ ], [~], [!])."""
    try:
        text = (Path(root) / "ROADMAP.md").read_text(encoding="utf-8")
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        m = CAUSE_PHASE.match(line)
        if m:
            for k in m.group(2).split(","):
                out.setdefault(k.strip(), m.group(1))
    return out


def cause_rule(entries, key, root=None, phases=None):
    """The cause-rule line for `key`, or '': its open entries were reported CAUSE_RULE times in all. A
    cause phase for the key still open in ROADMAP.md takes its open entries instead: no second one."""
    opened = [e for e in entries if e.get("key") == key and status_kind(e.get("status")) == "open"]
    phase = (cause_phases(root) if phases is None and root is not None else phases or {}).get(key)
    if phase and opened:
        return (f"\ncause phase: Phase {phase} (Cause: {key}) is planned — set "
                f"{', '.join(str(e.get('id')) for e in opened)} \"planned: phase {phase}\"; no new cause phase")
    reports = sum(len(e.get("seen", [])) for e in opened)
    if phase or reports < CAUSE_RULE:
        return ""
    return (f"\ncause rule: {key} reported {reports}x ({', '.join(str(e.get('id')) for e in opened)}) — plan one "
            f"cause phase for the key (fix the cause, add a guard, close every entry), no phase per entry "
            f"(commands.md, \"Quality and cause phases\")")


def set_status(root, ident, status=None, branch=None, text=None, priority=None, fields=None):
    new = {k: v for k, v in {"text": text, "priority": priority, **(fields or {})}.items() if v is not None}
    if status is None and branch is None and not new:
        raise ValueError("set needs --status or --branch (a question: also --kind, --background, --option, --why, --text)")
    if new:
        bad = ask_problems(**{k: new.get(k) for k in Q_ASK})
        bad += ["--text: empty"] if text is not None and not text.strip() else []
        bad += ["--priority: P1, P2 or P3"] if priority not in (None, "P1", "P2", "P3") else []
        if bad:
            raise ValueError("; ".join(bad))
    status = status and " ".join(status.split())  # an answer may come in several lines
    for questions in (False, True):
        entries, broken = load(root, questions)
        if broken:
            raise ValueError("register unreadable: " + "; ".join(broken))
        entries = merge_dupes(entries)
        for e in entries:
            if e.get("id") != ident:
                continue
            if new and not questions:
                raise ValueError(f"{ident} is a finding: only --status and --branch change")
            if questions and (branch or status is not None and not Q_STATUS.match(status)):
                raise ValueError(f"question {ident}: --status open | answered: <where> (e.g. phase 31) | dropped: <reason>")
            if not questions and status is not None and not STATUS.match(status):
                raise ValueError(f"status {status!r}: open | planned: phase N | fixed: <sha> | dropped: <reason>")
            e.update(new)
            if status is not None:
                e["status"] = status
            if branch:
                e["branch"] = branch
            save(root, entries, questions)
            return f"{ident}: {e['status']}" + (f" (on {branch})" if branch else "")
    raise ValueError(f"no entry {ident}")


def git(root, *args, stdin=None):
    """`git -C root ARGS` (CompletedProcess), None when git cannot run."""
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30, input=stdin)
    except (OSError, subprocess.SubprocessError):
        return None


QUOTED = re.compile(r"`([^`\n]{3,})`")


def resolve(root, path):
    """The file a register path names: relative to root, else to the git top level; None if neither exists."""
    for base in (Path(root), git_top(root)):
        if base and (base / path).is_file():
            return base / path
    return None


def git_top(root):
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None


class Repo:
    """Git lookups for verify; every method answers None/empty outside git."""

    def __init__(self, root):
        self.root = root
        r = git(root, "rev-parse", "--show-prefix")
        self.ok = r is not None and r.returncode == 0
        self.prefix = r.stdout.strip() if self.ok else ""
        self._refs = None

    def out(self, *args):
        r = git(self.root, *args) if self.ok else None
        return r.stdout if r is not None and r.returncode == 0 else ""

    def ref(self, branch):
        for ref in (branch, f"origin/{branch}"):
            if self.out("rev-parse", "--verify", "-q", f"{ref}^{{commit}}").strip():
                return ref
        return None

    def show(self, ref, path):
        r = git(self.root, "show", f"{ref}:{self.prefix}{path}") if self.ok else None
        return r.stdout if r is not None and r.returncode == 0 else None

    def renamed_to(self, path):
        """The file's current name when HEAD's history renamed it (followed up to 5 times), else None."""
        for _ in range(5):
            c = self.out("log", "-1", "--format=%H", "--", path).strip()
            new = None
            for line in self.out("diff", "-M", "--name-status", "--relative", f"{c}^", c).splitlines() if c else []:
                parts = line.split("\t")
                if len(parts) == 3 and parts[0].startswith("R") and parts[1] == path:
                    new = parts[2]
            if not new:
                return None
            if (Path(self.root) / new).is_file():
                return new
            path = new
        return None

    def elsewhere(self, path):
        """Branches whose tip has the file while HEAD's history never had it (code of a side branch)."""
        if not self.ok or self.out("log", "-1", "--format=%H", "--", path).strip():
            return []
        if self._refs is None:
            cur = self.out("branch", "--show-current").strip()
            refs = self.out("for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes").split()
            self._refs = [r for r in refs if r not in (cur, f"origin/{cur}", "origin") and not r.endswith("/HEAD")]
        if not self._refs:
            return []
        r = git(self.root, "cat-file", "--batch-check", stdin="".join(f"{x}:{self.prefix}{path}\n" for x in self._refs))
        hits = [x for x, line in zip(self._refs, (r.stdout if r else "").splitlines()) if not line.endswith("missing")]
        return sorted({x.split("/", 1)[1] if x.startswith("origin/") else x for x in hits})


def verify(root, apply=False):
    """Output lines: what still stands in the code for each open and planned entry."""
    entries, broken = load(root)
    if broken:
        raise ValueError("register unreadable: " + "; ".join(broken))
    entries = merge_dupes(entries)
    repo, n, lines = Repo(root), dict.fromkeys(("gone", "moved", "elsewhere", "check", "kept"), 0), []
    changed = False
    for e in entries:
        if status_kind(e.get("status")) not in ("open", "planned"):
            continue
        ident, key, branch = e.get("id"), e.get("key"), e.get("branch")
        names = list(dict.fromkeys(file_of(loc) for loc in e.get("at", [])))
        on = ""
        if branch:
            ref = repo.ref(branch)
            if not ref:
                n["check"] += 1
                lines.append(f"check: {ident} {key} — branch {branch} not found (set {ident} --branch <branch>)")
                continue
            texts, on = {f: repo.show(ref, f) for f in names}, f" (on {branch})"
        else:
            texts = {f: (lambda p: p.read_text(encoding="utf-8", errors="replace") if p else None)(resolve(root, f))
                     for f in names}
            moved = {f: repo.renamed_to(f) for f, t in texts.items() if t is None}
            moved = {f: m for f, m in moved.items() if m}
            if moved:
                n["moved"] += 1
                lines.append(f"moved: {ident} {key} — " + ", ".join(f"{f} → {m}" for f, m in moved.items())
                             + (" → location updated" if apply else " (--apply updates the location)"))
                if apply:
                    e["at"] = [moved.get(file_of(a), file_of(a)) + a[len(file_of(a)):] for a in e["at"]]
                    changed = True
                continue
            if not any(t is not None for t in texts.values()):
                where = sorted({b for f in names for b in repo.elsewhere(f)})
                if where:
                    n["elsewhere"] += 1
                    lines.append(f"elsewhere: {ident} {key} — {', '.join(names)} only on {', '.join(where[:3])} "
                                 f"(set {ident} --branch <branch> to check it there)")
                    continue
        if not any(t is not None for t in texts.values()):
            n["gone"] += 1
            if apply:
                e["status"] = "dropped: code removed"
                changed = True
            lines.append(f"gone: {ident} {key} — {', '.join(names)} no longer exist{on}"
                         + (" → dropped: code removed" if apply else " (--apply sets dropped: code removed)"))
            continue
        why = [f"{f} missing" for f, t in texts.items() if t is None]
        for loc in e.get("at", []):
            m, f = AT.match(loc), file_of(loc)
            if m and texts.get(f) is not None and int(m.group("line")) > len(texts[f].splitlines()):
                why.append(f"{f} has {len(texts[f].splitlines())} lines, not {m.group('line')}")
        quoted = QUOTED.findall(str(e.get("text", "")))
        present = {f: t for f, t in texts.items() if t is not None}
        if quoted and not any(q in t for q in quoted for t in present.values()):
            why.append(f"quoted {', '.join('`' + q + '`' for q in quoted)} no longer in {', '.join(present)}")
        if why:
            n["check"] += 1
            lines.append(f"check: {ident} {key} — {'; '.join(why)}{on}")
        else:
            n["kept"] += 1
    if apply and changed:
        save(root, entries)
    lines.append(f"verify: {sum(n.values())} checked — {n['gone']} gone, {n['moved']} moved, {n['elsewhere']} elsewhere, "
                 f"{n['check']} to check, {n['kept']} still in the code")
    return lines


def select(entries, every=False, priority=None, cls=None, key=None, file=None, planned=None):
    out = []
    for e in merge_dupes(entries):
        if not every and status_kind(e.get("status")) not in ("open", "planned"):
            continue
        if planned and e.get("status") != "planned: phase " + re.sub(r"^phase\s+", "", planned.strip(), flags=re.I):
            continue
        if priority and e.get("priority") != priority or cls and e.get("class") != cls or key and e.get("key") != key:
            continue
        if file and not any(file_of(a) == file for a in e.get("at", [])):
            continue
        out.append(e)
    return sorted(out, key=lambda e: (e.get("priority", "P9"), -len(e.get("seen", [])), str(e.get("id"))))


def how(q):
    """How a stored question is asked: 'now', 'ui' (its page first) or 'incomplete'."""
    return "incomplete" if lacks(q) else "ui" if q["kind"] == "ui" else "now"


def question_lines(rows):
    out = []
    for q in rows:
        at = f" {', '.join(q['at'])}" if q.get("at") else ""
        line = f"{q.get('priority')} {q.get('id')} x{len(q.get('seen', []))}{at} — {q.get('text')} [{q.get('status')}]"
        out.append(line + {"now": "", "ui": " — ui: build and click through its Visual Companion page, then ask",
                           "incomplete": f" — incomplete: {', '.join(lacks(q))}"}[how(q)])
        if q.get("background"):
            out.append(f"   background: {q['background']}")
        options = q["options"] if isinstance(q.get("options"), list) else []
        out += [f"   {n}{' (recommended: ' + str(q.get('why')) + ')' if n == 1 and q.get('why') else ''} {o}"
                for n, o in enumerate(options, 1)]
    if rows:
        n = [how(q) for q in rows]
        out.append(f"questions: {len(rows)} — {n.count('now')} to ask now, {n.count('ui')} ui (page first), "
                   f"{n.count('incomplete')} incomplete")
    return out


def add_question_args(parser):
    parser.add_argument("--kind", help="Q only: ui (variants of look, layout, flow or behaviour) or fact")
    parser.add_argument("--background", help="Q only: 2-3 plain sentences")
    parser.add_argument("--option", action="append", dest="options", help='Q only: "label: effect", recommended first')
    parser.add_argument("--why", help="Q only: the reason for the recommendation")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__.split("\n\n", 1)[1],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", default=".", help="folder of ROADMAP.md (default: working directory)")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="record a finding (dedupes by key + file)")
    a.add_argument("--class", dest="cls", required=True)
    a.add_argument("--key", help="cause key (required but for Q)")
    a.add_argument("--at", action="append", help="path:line, repeat for every location (required but for Q)")
    a.add_argument("--by", required=True, help='who reports it: "phase 14", "check 2026-12-05", "milestone 3"')
    a.add_argument("--text", required=True)
    a.add_argument("--source")
    a.add_argument("--guard")
    a.add_argument("--date")
    a.add_argument("--priority", help="Q only: P1, P2 (default) or P3")
    a.add_argument("--branch", help="the code lives only on this branch (verify checks it there)")
    a.add_argument("--round", dest="rnd", type=int, help="the gate's fix round that found it (3+: gate.md Step B)")
    add_question_args(a)
    s = sub.add_parser("set", help="change an entry's status or branch, complete a question")
    s.add_argument("id")
    s.add_argument("--status")
    s.add_argument("--branch")
    s.add_argument("--text", help="Q only: the question in plain words")
    s.add_argument("--priority", help="Q only: P1, P2 or P3")
    add_question_args(s)
    ls = sub.add_parser("list", help="open and planned entries, P1 first")
    ls.add_argument("--all", action="store_true", help="also fixed and dropped")
    ls.add_argument("--priority")
    ls.add_argument("--class", dest="cls")
    ls.add_argument("--key")
    ls.add_argument("--file")
    ls.add_argument("--planned", metavar="N", help='entries "planned: phase N" (a phase\'s criteria)')
    ls.add_argument("--group", choices=["key"])
    ls.add_argument("--count", action="store_true")
    ls.add_argument("--json", action="store_true")
    ls.add_argument("--questions", action="store_true", help="the owner's open questions instead, P1 first")
    ls.add_argument("--ref", help="with --questions: read this commit, e.g. origin/main, not the working directory")
    c = sub.add_parser("check", help="validate the register")
    c.add_argument("--fix", action="store_true", help="merge entries that share an id")
    v = sub.add_parser("verify", help="check open and planned entries against the code (Milestone End)")
    v.add_argument("--apply", action="store_true", help="set entries whose files are all gone to dropped: code removed")
    args = p.parse_args(argv)
    try:
        if args.cmd in ("add", "set"):
            fields = {k: getattr(args, k) for k in Q_ASK}
            print(add(args.root, args.cls, args.key, args.at or [], args.by, args.text, args.source, args.guard,
                      args.date, args.priority, args.branch, args.rnd, fields) if args.cmd == "add"
                  else set_status(args.root, args.id, args.status, args.branch, args.text, args.priority, fields))
            warn = ignored_message(args.root)
            if warn:
                print(warn, file=sys.stderr)
            return 1 if warn else 0
        if args.cmd == "verify":
            print("\n".join(verify(args.root, args.apply)))
            return 0
        if args.cmd == "list" and args.ref and not args.questions:
            raise ValueError("--ref only reads questions (--questions)")
        qs, qbroken = (load(args.root, questions=True, ref=getattr(args, "ref", None))
                       if args.cmd == "check" or args.questions else ([], []))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    entries, broken = ([], []) if args.cmd == "list" and args.questions else load(args.root)
    if args.cmd == "check":
        if args.fix:
            for q, es, bad in ((False, entries, broken), (True, qs, qbroken)):
                if not bad and path_of(args.root, q).is_file():
                    save(args.root, merge_dupes(es), q)
            entries, qs = (merge_dupes(entries) if not broken else entries), (merge_dupes(qs) if not qbroken else qs)
        warn = ignored_message(args.root)
        problems = broken + problems_of(entries) + [f"questions {p}" for p in qbroken] + question_problems(qs)
        problems += [warn] if warn else []
        for line in problems + dupes(entries) + dupes(qs):
            print(line)
        if not problems:
            print(f"register ok: {len(merge_dupes(entries))} entries" if entries else "register ok: no entries")
            if path_of(args.root, True).is_file():
                print(f"questions ok: {len(merge_dupes(qs))}")
        return 1 if problems else 0
    if args.questions:
        rows = sorted((q for q in merge_dupes(qs) if (args.all or status_kind(q.get("status")) == "open")
                       and (not args.priority or q.get("priority") == args.priority)
                       and (not args.key or q.get("key") == args.key)),
                      key=lambda q: (str(q.get("priority", "P9")), -len(q.get("seen", [])), str(q.get("id"))))
        if args.count:
            print(len(rows))
        elif args.json:
            print(json.dumps([{**q, "ask": how(q)} for q in rows], ensure_ascii=False, indent=1))
        elif rows:
            print("\n".join(question_lines(rows)))
        for line in qbroken:
            print(f"questions.jsonl {line}: not shown", file=sys.stderr)
        return 1 if qbroken else 0
    rows = select(entries, args.all, args.priority, args.cls, args.key, args.file, args.planned)
    if args.count:
        print(len(rows))
    elif args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    elif args.group:
        groups, phases = {}, cause_phases(args.root)
        for e in rows:
            groups.setdefault(e.get("key"), []).append(e)
        for k, es in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            prios = ", ".join(f"{pr} {sum(1 for e in es if e.get('priority') == pr)}"
                              for pr in ("P1", "P2", "P3") if any(e.get("priority") == pr for e in es))
            phase = phases.get(k) if any(status_kind(e.get("status")) == "open" for e in es) else None
            due = f" [cause phase {phase}]" if phase else " [cause rule]" if cause_rule(es, k, phases=phases) else ""
            print(f"{k}: {len(es)} ({prios}) — {', '.join(str(e.get('id')) for e in es)}{due}")
    else:
        for e in rows:
            print(f"{e.get('priority')} {e.get('class')} {e.get('id')} {e.get('key')} x{len(e.get('seen', []))} "
                  f"{', '.join(e.get('at', []))} — {e.get('text')} [{e.get('status')}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())

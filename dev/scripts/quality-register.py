#!/usr/bin/env python3
"""The project's quality register: every finding the gate does not fix at once, one JSON line each.

    quality-register.py add --class C --key K --at FILE:LINE [--at …] --by "phase N" --text T
                            [--source ANALYZER] [--guard CHECK] [--date YYYY-MM-DD] [--root DIR]
    quality-register.py set ID --status "open | planned: phase N | fixed: <sha> | dropped: <reason>"
    quality-register.py list [--all] [--priority P1] [--class C] [--key K] [--file PATH]
                             [--group key] [--count] [--json]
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
every reader merges those, `check` notes them and `check --fix` (and every `add`/`set`) stores the merge: locations and reports
united, the furthest status kept (fixed > dropped > planned > open). People read it through `list`.

Entry fields:
    id        "<phase>-<n>" — the phase that first reported it, n counts per phase (other origins:
              the slug of --by, e.g. "check-2026-12-05-1"); unique across parallel phases
    key       cause key, area and mechanism in kebab-case: "form-a11y-wiring", "shell-pipe-status"
    class     F           defect with user impact (wrong result, broken page or URL, wrong display,
                          crash, barrier)
              R-reachable security, data integrity, calculation or noticeable performance risk on a
                          real path
              R-latent    the same only as a second line of defence or in theory
              W           maintainability (dead code, docs, duplicates, structure); W-test: a test gap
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

`add` dedupes: an open or planned entry with the same key and a location in the same file is the same
finding — new locations join its `at`, the reporting phase joins `seen` (once per phase), no new entry.
It prints `new: <id> …` or `repeat: <id> (seen <n>x) …`, then `cause rule: …` once the key's open
entries were reported 3 times in all (3 entries, or fewer reported more often): plan one cause phase
for the key instead of a fix per entry (commands.md, "Quality and cause phases"). `list` shows open and planned entries, P1
first; `--group key` counts them per cause key, most first, and marks the keys the cause rule hits.

`verify` (Milestone End, before the quality phase is planned) checks every open and planned entry
against the code: no file of its `at` exists any more → `gone:` (`--apply` sets `dropped: code
removed`); a line past the file's end, or none of the `code` the text quotes still in its files →
`check:` — read the code, then `set` it `fixed: <sha>` or leave it. Paths are relative to --root or,
failing that, to the git top level.

Exit codes: 0 ok, 1 problems found (check) or a rejected entry, 2 usage error.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

REGISTER = Path("docs") / "quality" / "register.jsonl"
ATTRIBUTES = "register.jsonl merge=union\n"
PRIORITY = {"F": "P1", "R-reachable": "P1", "R-latent": "P2", "W": "P3", "W-test": "P3", "S": "P3"}
NOT_ENTRIES = {"FP": "a false positive is no entry: write its reason and reference (decision, ADR) in the gate summary",
               "Q": "an open question is no entry: ask the owner (gate summary 'Questions:')"}
KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
AT = re.compile(r"^(?P<path>[^\s:][^:]*):(?P<line>\d+)(?:-\d+)?$")
STATUS = re.compile(r"^(open|planned: phase \S+|fixed: [0-9a-f]{7,40}|dropped: \S.*)$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RANK = {"fixed": 3, "dropped": 2, "planned": 1, "open": 0}
CAUSE_RULE = 3
FIELDS = ("id", "key", "class", "priority", "at", "text", "seen", "status")


def path_of(root):
    return Path(root) / REGISTER


def load(root):
    """(entries, problems) — entries in file order; a line that is no JSON object is a problem, not an entry."""
    f = path_of(root)
    if not f.is_file():
        return [], []
    entries, problems = [], []
    for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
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


def dupes(entries):
    """Notes, not problems: every reader merges an id's versions; `check --fix` and every write store the merge."""
    ids = {}
    for e in entries:
        ids[e.get("id")] = ids.get(e.get("id"), 0) + 1
    return [f"note: {i}: id used {n} times (a union merge of two branches) — 'check --fix' merges them"
            for i, n in ids.items() if n > 1]


def save(root, entries):
    f = path_of(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    attrs = f.parent / ".gitattributes"
    if not attrs.is_file() or ATTRIBUTES.strip() not in attrs.read_text(encoding="utf-8"):
        with attrs.open("a", encoding="utf-8") as fh:
            fh.write(ATTRIBUTES)
    f.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8")


def origin_of(by):
    m = re.fullmatch(r"\s*phase\s+([0-9A-Za-z.]+)\s*", by, re.I)
    return m.group(1) if m else re.sub(r"[^0-9A-Za-z.]+", "-", by.strip().lower()).strip("-") or "x"


def next_id(entries, origin):
    used = [int(m.group(1)) for e in entries
            for m in [re.fullmatch(re.escape(origin) + r"-(\d+)", str(e.get("id", "")))] if m]
    return f"{origin}-{max(used, default=0) + 1}"


def file_of(loc):
    m = AT.match(loc)
    return m.group("path") if m else loc


def add(root, cls, key, at, by, text, source=None, guard=None, date=None):
    """Returns the output line; raises ValueError for an entry the register refuses."""
    if cls in NOT_ENTRIES:
        raise ValueError(f"class {cls}: {NOT_ENTRIES[cls]}")
    if cls not in PRIORITY:
        raise ValueError(f"unknown class {cls!r} (one of {', '.join(PRIORITY)}, or FP/Q outside the register)")
    if not KEY.match(key):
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
    files = {file_of(a) for a in at}
    for e in entries:
        if (e.get("key") == key and status_kind(e.get("status")) in ("open", "planned")
                and files & {file_of(a) for a in e.get("at", [])}):
            e["at"] += [a for a in at if a not in e["at"]]
            if by not in {s.get("by") for s in e.get("seen", [])}:
                e.setdefault("seen", []).append({"by": by, "date": date})
            save(root, entries)
            return (f"repeat: {e['id']} (seen {len(e['seen'])}x) {e['priority']} {e['class']} {key} — "
                    f"{', '.join(e['at'])} [{e['status']}]") + cause_rule(entries, key)
    closed = [e["id"] for e in entries if e.get("key") == key and files & {file_of(a) for a in e.get("at", [])}]
    e = {"id": next_id(entries, origin_of(by)), "key": key, "class": cls, "priority": PRIORITY[cls], "at": list(at),
         "text": text.strip(), "seen": [{"by": by, "date": date}], "status": "open"}
    if source:
        e["source"] = source
    if guard:
        e["guard"] = guard
    entries.append(e)
    save(root, entries)
    hint = f" (closed before: {', '.join(closed)})" if closed else ""
    return f"new: {e['id']} {e['priority']} {cls} {key} — {', '.join(at)}{hint}" + cause_rule(entries, key)


def cause_rule(entries, key):
    """The cause-rule line for `key`, or '': its open entries were reported CAUSE_RULE times in all."""
    opened = [e for e in entries if e.get("key") == key and status_kind(e.get("status")) == "open"]
    reports = sum(len(e.get("seen", [])) for e in opened)
    if reports < CAUSE_RULE:
        return ""
    return (f"\ncause rule: {key} reported {reports}x ({', '.join(str(e.get('id')) for e in opened)}) — plan one "
            f"cause phase for the key (fix the cause, add a guard, close every entry), no phase per entry "
            f"(commands.md, \"Quality and cause phases\")")


def set_status(root, ident, status):
    if not STATUS.match(status):
        raise ValueError(f"status {status!r}: open | planned: phase N | fixed: <sha> | dropped: <reason>")
    entries, broken = load(root)
    if broken:
        raise ValueError("register unreadable: " + "; ".join(broken))
    entries = merge_dupes(entries)
    for e in entries:
        if e.get("id") == ident:
            e["status"] = status
            save(root, entries)
            return f"{ident}: {status}"
    raise ValueError(f"no entry {ident}")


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


def verify(root, apply=False):
    """Output lines: what still stands in the code for each open and planned entry."""
    entries, broken = load(root)
    if broken:
        raise ValueError("register unreadable: " + "; ".join(broken))
    entries = merge_dupes(entries)
    lines, gone, check, kept = [], 0, 0, 0
    for e in entries:
        if status_kind(e.get("status")) not in ("open", "planned"):
            continue
        files = {}
        for loc in e.get("at", []):
            files.setdefault(file_of(loc), resolve(root, file_of(loc)))
        if not any(files.values()):
            gone += 1
            if apply:
                e["status"] = "dropped: code removed"
            lines.append(f"gone: {e.get('id')} {e.get('key')} — {', '.join(files)} no longer exist"
                         + (" → dropped: code removed" if apply else " (--apply sets dropped: code removed)"))
            continue
        texts = {f: p.read_text(encoding="utf-8", errors="replace") for f, p in files.items() if p}
        why = [f"{f} missing" for f, p in files.items() if not p]
        for loc in e.get("at", []):
            m = AT.match(loc)
            f = file_of(loc)
            if m and f in texts and int(m.group("line")) > len(texts[f].splitlines()):
                why.append(f"{f} has {len(texts[f].splitlines())} lines, not {m.group('line')}")
        quoted = QUOTED.findall(str(e.get("text", "")))
        if quoted and not any(q in t for q in quoted for t in texts.values()):
            why.append(f"quoted {', '.join('`' + q + '`' for q in quoted)} no longer in {', '.join(texts)}")
        if why:
            check += 1
            lines.append(f"check: {e.get('id')} {e.get('key')} — {'; '.join(why)}")
        else:
            kept += 1
    if apply and gone:
        save(root, entries)
    lines.append(f"verify: {gone + check + kept} checked — {gone} gone, {check} to check, {kept} still in the code")
    return lines


def select(entries, every=False, priority=None, cls=None, key=None, file=None):
    out = []
    for e in merge_dupes(entries):
        if not every and status_kind(e.get("status")) not in ("open", "planned"):
            continue
        if priority and e.get("priority") != priority or cls and e.get("class") != cls or key and e.get("key") != key:
            continue
        if file and not any(file_of(a) == file for a in e.get("at", [])):
            continue
        out.append(e)
    return sorted(out, key=lambda e: (e.get("priority", "P9"), -len(e.get("seen", [])), str(e.get("id"))))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=__doc__.split("\n\n", 1)[1],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", default=".", help="folder of ROADMAP.md (default: working directory)")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="record a finding (dedupes by key + file)")
    a.add_argument("--class", dest="cls", required=True)
    a.add_argument("--key", required=True)
    a.add_argument("--at", action="append", required=True, help="path:line, repeat for every location")
    a.add_argument("--by", required=True, help='who reports it: "phase 14", "check 2026-12-05", "milestone 3"')
    a.add_argument("--text", required=True)
    a.add_argument("--source")
    a.add_argument("--guard")
    a.add_argument("--date")
    s = sub.add_parser("set", help="change an entry's status")
    s.add_argument("id")
    s.add_argument("--status", required=True)
    ls = sub.add_parser("list", help="open and planned entries, P1 first")
    ls.add_argument("--all", action="store_true", help="also fixed and dropped")
    ls.add_argument("--priority")
    ls.add_argument("--class", dest="cls")
    ls.add_argument("--key")
    ls.add_argument("--file")
    ls.add_argument("--group", choices=["key"])
    ls.add_argument("--count", action="store_true")
    ls.add_argument("--json", action="store_true")
    c = sub.add_parser("check", help="validate the register")
    c.add_argument("--fix", action="store_true", help="merge entries that share an id")
    v = sub.add_parser("verify", help="check open and planned entries against the code (Milestone End)")
    v.add_argument("--apply", action="store_true", help="set entries whose files are all gone to dropped: code removed")
    args = p.parse_args(argv)
    try:
        if args.cmd == "add":
            print(add(args.root, args.cls, args.key, args.at, args.by, args.text, args.source, args.guard, args.date))
            return 0
        if args.cmd == "set":
            print(set_status(args.root, args.id, args.status))
            return 0
        if args.cmd == "verify":
            print("\n".join(verify(args.root, args.apply)))
            return 0
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    entries, broken = load(args.root)
    if args.cmd == "check":
        if args.fix and not broken:
            entries = merge_dupes(entries)
            if path_of(args.root).is_file():
                save(args.root, entries)
        problems = broken + problems_of(entries)
        for line in problems + dupes(entries):
            print(line)
        if not problems:
            print(f"register ok: {len(merge_dupes(entries))} entries" if entries else "register ok: no entries")
        return 1 if problems else 0
    rows = select(entries, args.all, args.priority, args.cls, args.key, args.file)
    if args.count:
        print(len(rows))
    elif args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    elif args.group:
        groups = {}
        for e in rows:
            groups.setdefault(e.get("key"), []).append(e)
        for k, es in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            prios = ", ".join(f"{pr} {sum(1 for e in es if e.get('priority') == pr)}"
                              for pr in ("P1", "P2", "P3") if any(e.get("priority") == pr for e in es))
            due = " [cause rule]" if cause_rule(es, k) else ""
            print(f"{k}: {len(es)} ({prios}) — {', '.join(str(e.get('id')) for e in es)}{due}")
    else:
        for e in rows:
            print(f"{e.get('priority')} {e.get('class')} {e.get('id')} {e.get('key')} x{len(e.get('seen', []))} "
                  f"{', '.join(e.get('at', []))} — {e.get('text')} [{e.get('status')}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())

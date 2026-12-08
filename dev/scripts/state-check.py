#!/usr/bin/env python3
"""Keeps ROADMAP.md and STATE.md a state, not a diary, and shows who works on which phase.

    state-check.py check [--root DIR] [--main REF] [--branch NAME]
    state-check.py archive "<milestone>" [--root DIR] [--dry-run]
    state-check.py migrate [--root DIR] [--branch NAME] [--dry-run]
    state-check.py align [--root DIR] [--dry-run]

`check` is read-only. It prints one line per finding and exits 1 if there is any, 0 if none,
2 on a usage error (no ROADMAP.md). Findings:

- `size:` STATE.md over STATE_LIMIT words or ROADMAP.md over ROADMAP_LIMIT words. Every session
  start reads both; one project measured 71 000 words in STATE.md and 120 000 in ROADMAP.md, read
  again on every turn. With STATE.md too large the three largest sections follow (text above the
  first `## ` counts as one) — `align` leaves STATE.md alone, `migrate` and moving by hand shrink it;
  with ROADMAP.md too large, every completed milestone is listed as `archivable:` (unless all of its
  phases are kept, below).
- `frontmatter:` ROADMAP.md's frontmatter is not the /dev standard — `defaults:` with
  `second-opinion: codex`, `flow: lean`, `builder: codex` and no `gate:` (owner decision for every
  project) — or still in an old layout: `phase-types:`/`skills:` at the top level, a phase type holding
  a plain skill list instead of `{ pre: [], post: [] }`, `goal:`/`core_value:` (they belong in
  STATE.md, `## Core Value`). `align` fixes all of it.
- `archive files:` a milestone links two or more of its own archive files (headed `# <heading> — …`
  or named with its slug; an older align made a second one): merge them verbatim into one, keep one link.
- `handoff:` a Handoff (or Session Continuity) heading below line HANDOFF_TOP — a reader that shows
  the first lines of a file never reaches it (one project had it at line 1021).
- `claimed:` a `[~]`/`[!]` phase claimed by another branch (`@claim:<branch>@<YYYY-MM-DD>`):
  another session works on it; skip it unless the user picks it.
- `stale claim:` its branch exists neither locally nor on origin, or the claim is older than
  STALE_DAYS days: ask the user before taking it over.
- `unclaimed:` a `[~]`/`[!]` phase without a claim (from before claims, or a forgotten one).
- `done on <main>:` the phase is `[x]`/`[—]` in ROADMAP.md on the main branch but not here —
  finished elsewhere, mark it instead of redoing it. `claimed on <main>:` the main branch shows a
  claim by another branch for a phase that is still `[ ]` here. Needs a current `git fetch`.
- `claimed on <ref>:` the same for every other local branch and every `origin/*` branch (not the
  own one) whose last commit is at most CLAIM_SCAN_DAYS days old. Claims live as a commit on the
  claiming branch; worktrees of one repo share their local branches, so every session on this
  machine sees them without a commit on main. Each phase is reported once, main first.
- `orphan handoff:` a `Handoff — <branch>` heading in STATE.md whose branch exists neither locally
  nor on origin, or is already merged into the main branch: remove the block.
- `long handoff:` a Handoff section with more than HANDOFF_LINES non-empty lines — a handoff keeps
  position, next step and open points; the diary belongs in the commits.
- `phase file invalid:` a `.dev/phase-<N>.md` whose first line is not `Branch: <branch>`.
- `orphan phase file:` a phase file whose branch exists neither locally nor on origin, or whose
  phase is `[x]`/`[—]` in ROADMAP.md on the main branch (after a squash merge the branch is no
  ancestor of main, so only the ROADMAP tells): save its Handoff and Traps (older: Minor) sections to
  docs/gates/phase-<N>.md, then delete it (an abandoned phase: ask the user first).
- `phase file missing:` a `[~]`/`[!]` phase claimed by the current branch has no phase file
  (only once the project is migrated; before that `migrate:` applies). Migrated means the marker
  `.dev/.gitkeep` next to ROADMAP.md exists here or on the main branch.
- `branch mismatch:` the phase file names another branch than the claim in ROADMAP.md.
- `migrate:` STATE.md still holds phase sections (Quality Gate, `### Phase N` under `## Phases`,
  Gate summary, CI lines `- <sha> — Phase N …`) — see `migrate`. Until the project is migrated
  this counts parts of every phase; after that only those `migrate` would move for this branch.
- `upstream:` the current branch tracks another branch (a worktree made from origin/main tracks it): with
  `push.default=upstream` a bare `git push` lands there. Unset it, push only with an explicit refspec.
- `quality:` docs/quality/register.jsonl has open P1 entries no phase plans (`planned: phase N`) and the next `[ ]`
  phase of the current milestone (the first with an open phase) is no `Quality:` phase, while that milestone has
  no running or done one (here, on main or on a recent branch: one per milestone). A done one covers only the
  entries open (or planned for it) in the register at the commit that marked it `[x]` (first-parent line, through
  a merge to where it came from; on every branch that shows it, the entries all of them had), so a P1 added later
  is reported. Another branch's milestone is this one by its heading, else by the most shared phases, else by its
  number (`Milestone 2`, `M2`, `v2.1`, `2.`); a Quality phase under a heading that matches nothing here is named in
  the finding (renamed?). `cause:` a key the cause rule
  hits (quality-register.py) has no open `Cause:` phase. Both are silent when the next phase's indented
  `Decisions:` line holds the owner's approval `feature first: "<owner's words>" <YYYY-MM-DD>` (or
  `feature first: card "<card title>" <YYYY-MM-DD>`): it covers that phase only. No register, no finding.
- `behind:` the current branch is behind its upstream — ROADMAP.md and STATE.md here are outdated;
  pull first (counts against the last fetch, `check` fetches nothing).

`archive` moves one milestone whose phases are all `[x]`/`[—]` to
`docs/roadmap-archive/<slug>.md` next to ROADMAP.md: its full ROADMAP.md section plus the
`Gate summary — Phase N` sections of its phases from STATE.md. ROADMAP.md keeps the heading and
one line pointing to the archive; nothing is deleted. Gate summaries are moved only when every
phase number of the milestone is unique in ROADMAP.md (numbering restarted per milestone would
make the match ambiguous). `--dry-run` prints what would move and writes nothing.

Project rules for `archive` and `align`, in ROADMAP.md's frontmatter (a block, not `{…}`):

    defaults:
      archive:
        keep: ['[—]', '-core']     # a phase line containing one of these stays in ROADMAP.md
        prefix: roadmap-erledigt-  # archive file name: <prefix><slug>.md

Kept phases (with their indented lines) stay under their milestone heading, below the `Done:` line;
a milestone with only kept phases left is not touched again. The archive file of a milestone is the
one its `Done:` line names; else the existing file under docs/roadmap-archive/ its section links
(`path` or [text](path)) and that is headed `# <heading> — …` or has the slug in its name (two
such → exit 2, nothing written); else `<prefix><slug>.md`, the slug from the whole heading
(`## Milestone 1: Catalog` → `milestone-1-catalog.md`) — without `prefix:`, the prefix the existing
archive files share before their milestone slug (from `Done:` lines and `# <heading> — archived`
first lines; mixed → none). After writing, `guards:` lists the repo's test files (git grep, test
paths only) that mention ROADMAP.md, roadmap-archive or the prefix: run them before the commit.

Phase files `.dev/phase-<N>.md` and gate files `docs/gates/phase-<N>.md` live next to ROADMAP.md;
<N> is the phase id verbatim from ROADMAP.md (3, 6a, 4.1), only `[0-9A-Za-z.]`. Line 1 of a phase
file is `Branch: <branch>`.

`align` brings one ROADMAP.md to the standard, as its own commit; it never changes a phase's state:
- frontmatter: sets the three standard keys under `defaults:` (first, in that order; a key's own
  comment stays), removes `gate:`, moves top-level `phase-types:` and `skills:` under `defaults:`,
  turns a plain skill list of a phase type into its `post:` list, moves `goal:`/`core_value:` into
  STATE.md `## Core Value`; every other key and comment stays as it is. Two blocks of the same kind
  (top level and under `defaults:`) or an inline `defaults: {…}` → exit 2, merge by hand, rerun.
- head: no heading or a bare `# Roadmap` becomes `# <project> — Roadmap` (with `project:`), and once
  `docs/roadmap-archive/` exists, an `Archive:` line points there.
- size: over ROADMAP_LIMIT words → `archive` for every completed milestone; still over → the
  `[x]`/`[—]` phases of open milestones (each with its indented lines) move verbatim to the
  milestone's archive file, a `Done: …` line in their place (a later `archive` merges it).
`defaults.archive` applies; `guards:` follows as for `archive`; STATE.md over STATE_LIMIT → a
`left: STATE.md` line (align does not touch it: `migrate`, then by hand).
Before anything is written every original line is checked: unchanged in ROADMAP.md or verbatim in
the archive (only the old first heading and merged `Done:` lines may go); open phases must be
unchanged. A miss → exit 2, nothing written. `--dry-run` prints the same and writes nothing.

`migrate` moves the phase-owned parts of an old STATE.md out of it, one output line per move:
`## Quality Gate — Phase N…`, `### Phase N…` under `## Phases` and `## Handoff — <branch>` (to the
phase claimed `@claim:<branch>@…` in ROADMAP.md) go to `.dev/phase-<N>.md`; `Gate summary — Phase N`
(also `Gate-Summary`) goes to `docs/gates/phase-<N>.md`, its heading normalized to `## Gate summary — Phase N`
with the rest of the old heading verbatim (other text before "Phase" follows as `Old heading: …`). Old
projects started phase numbers again per milestone: a number with gate summaries of two or more milestones
(`Phase 4 (M2)`, `Phase 4 (M3)`) gets `docs/gates/phase-<N>-m<M>.md` per milestone, and a summary naming its
milestone goes to its own such file when `phase-<N>.md` exists already; several without a milestone share
`phase-<N>.md` and are named by a `note:` line; a move into an existing file says `appended to the existing
file`. A Quality Gate or `### Phase N` part naming such a milestone goes beside its gate summary; other
parts and CI lines of a number split this way or listed twice in ROADMAP.md stay (`kept: … (phase number
used in several milestones …)`), as does a part naming another milestone than the one ROADMAP.md lists the
phase under. CI lines `- <sha> — Phase N <name>: <status>` go to the phase
file, for `[x]`/`[—]` phases to the gate file, as do the Quality Gate and `### Phase N` sections of
such phases; `## Current Position`, `## Progress` and `## Session Continuity` (German: `Aktuelle Position`,
`Fortschritt`, `Session-Kontinuität`, `Sitzungs-Kontinuität`, also without hyphen; whole words only) go to
`docs/roadmap-archive/state-<date>.md`. Only parts of the phase claimed by the current branch
(`--branch` overrides it, as for `check`) go to a phase file; parts of a phase claimed by another
branch, of an open unclaimed phase, or a handoff without a claimed phase stay in STATE.md and are
printed as `kept: … (claimed by <b>)` / `kept: … (no claimed phase)`. The `[~]`/`[!]` phase claimed
by the current branch always gets `.dev/phase-<N>.md` (`Branch: <branch>`), even with nothing to
move, and the marker `.dev/.gitkeep` (empty) is always created. Existing targets are extended,
never overwritten; a part whose text is already in its target is not appended again, only removed
from STATE.md (a rerun after a rebase conflict). A part bound for docs/ whose text (heading normalized or as
written) is already, as whole lines, in any file under docs/gates/ or docs/roadmap-archive/ is only removed from
STATE.md (`already in <file>: …`, counted as `already there`): a restored older STATE.md, a rerun on another day or
after a split by milestone adds no second copy. A gate part whose heading a gate record of the same phase number
holds with other text stays in STATE.md (`kept: … (a different version is in <file> — compare them and merge by
hand)`). Nothing is deleted. `--dry-run` prints the moves
and writes nothing.
"""
import argparse
import datetime
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import sys
from pathlib import Path

STATE_LIMIT = 3000
ROADMAP_LIMIT = 5000
HANDOFF_TOP = 80
STALE_DAYS = 7
CLAIM_SCAN_DAYS = 14
HANDOFF_LINES = 8
# Bullet `-` or `*`; the title may be bold or italic (`**Phase 3: Login**`, `*…*`, `__…__`, `_…_`);
# ids are only [0-9A-Za-z.].
PHASE = re.compile(r"^\s*[-*] \[(.)\]\s+(?:\*\*|__|\*|_)?(Phase\s+(\d[0-9A-Za-z.]*))(.*)$")
CLAIM = re.compile(r"@claim:(\S+)@(\d{4}-\d{2}-\d{2})\b")
# Session continuity in English and German ("Session-Kontinuität", "Sitzungs-Kontinuität", also without hyphen).
CONTINUITY = r"session continuity|(?:session|sitzungs)-?kontinuität"
HANDOFF = re.compile(rf"^#{{2,3}}\s+(handoff|{CONTINUITY})\b", re.I)
HANDOFF_BRANCH = re.compile(r"^#{2,3}\s+handoff\s*[—:-]\s*(\S+)", re.I)
GATE_SUMMARY = re.compile(r"^#{2,4}\s+Gate[- ]summary\b.*?\bPhase\s+(\d[\w.]*)", re.I)
DONE, ACTIVE = "xX—", "~!"
PHASE_FILE = re.compile(r"phase-([0-9A-Za-z.]+)\.md")
PHASE_IN_HEAD = r"\bPhase\s+(\d[0-9A-Za-z.]*)"
QUALITY_GATE = re.compile(r"^##\s+Quality Gate\b.*?" + PHASE_IN_HEAD)
PHASE_HEAD = re.compile(r"^###\s+Phase\s+(\d[0-9A-Za-z.]*)")
CI_LINE = re.compile(r"^\s*- [0-9a-f]{7,40} — Phase\s+(\d[0-9A-Za-z.]*)")
MARKER = ".dev/.gitkeep"
# Sections `migrate` archives, English and German: a whole word, so "Fortschrittsbericht" or
# "Aktuelle Positionierung" stay.
ARCHIVED = re.compile(rf"^##\s+(current position|aktuelle position|progress|fortschritt|{CONTINUITY})\b", re.I)
GATE_HEAD = re.compile(r"^#{2,4}\s+Gate[- ]summary\b(.*?)\bPhase\s+(\d[\w.]*)(.*)$", re.I)
# A milestone right after the phase number: `Phase 4 (M2)`, `(M 2)`, `(M5 ad-hoc)`, `(Milestone 3)`, `(Meilenstein 3)`.
GATE_MILESTONE = re.compile(r"^\s*\(\s*(?:M|Milestone|Meilenstein)\s*(\d+(?:\.\d+)*)\b", re.I)
RITE = re.compile(r"^[\s:—–*_-]*(Quality|Cause)[*_]*:[*_]*\s*([a-z0-9, -]*)", re.I)
FEATURE_FIRST = re.compile(r'\bfeature first: (?:card )?"([^"]*\S[^"]*)" (\d{4}-\d{2}-\d{2})\b')


def words(text):
    return len(text.split())


def git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def sections(lines, level):
    """(start, end) line ranges of headings of exactly `level` '#', fenced code ignored."""
    out, fence, start = [], False, None
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fence = not fence
        if fence:
            continue
        m = re.match(r"^(#+)\s", line)
        if m and len(m.group(1)) <= level:
            if start is not None:
                out.append((start, i))
                start = None
            if len(m.group(1)) == level:
                start = i
    if start is not None:
        out.append((start, len(lines)))
    return out


def phases(text):
    """{phase id: (state char, claim branch or None, claim date or None)} in file order."""
    out = {}
    for line in text.splitlines():
        m = PHASE.match(line)
        if m:
            c = CLAIM.search(m.group(4))
            out[m.group(3)] = (m.group(1), c.group(1) if c else None, c.group(2) if c else None)
    return out


def milestones(text):
    """[(heading, start, end, [(phase id, state char)])] for every '## ' section that lists phases."""
    lines = text.splitlines()
    out = []
    for s, e in sections(lines, 2):
        ps = [(m.group(3), m.group(1)) for m in map(PHASE.match, lines[s:e]) if m]
        if ps:
            out.append((lines[s][3:].strip(), s, e, ps))
    return out


def main_ref(root, given):
    if given:
        return given
    head = git(root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head
    for ref in ("origin/main", "origin/master"):
        if git(root, "rev-parse", "--verify", "-q", ref):
            return ref
    return None


def branch_exists(root, name):
    return any(git(root, "rev-parse", "--verify", "-q", ref) for ref in
               (f"refs/heads/{name}", f"refs/remotes/origin/{name}"))


def is_ancestor(root, a, b):
    return git(root, "merge-base", "--is-ancestor", a, b) is not None


def handoffs(lines):
    """[(heading line, number of non-empty body lines)] for every Handoff section, fences ignored."""
    out, fence = [], False
    heads = []
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"^(#+)\s", line)
        if m:
            heads.append((i, len(m.group(1))))
    for k, (i, lvl) in enumerate(heads):
        if not HANDOFF.match(lines[i]):
            continue
        end = next((j for j, l in heads[k + 1:] if l <= lvl), len(lines))
        out.append((lines[i].strip(), sum(1 for l in lines[i + 1:end] if l.strip())))
    return out


def phase_files(root):
    """{phase id: {"path", "branch", "sections"}} of `.dev/phase-<N>.md` next to ROADMAP.md.

    `branch` is None when line 1 is not `Branch: <branch>`; `sections` are the '## ' headings."""
    out = {}
    d = Path(root) / ".dev"
    for f in sorted(d.glob("phase-*.md")) if d.is_dir() else []:
        m = PHASE_FILE.fullmatch(f.name)
        if not m or not f.is_file():
            continue
        lines = f.read_text(encoding="utf-8").splitlines()
        b = re.match(r"^Branch:\s*(\S+)\s*$", lines[0]) if lines else None
        out[m.group(1)] = {"path": f".dev/{f.name}", "branch": b.group(1).strip("`") if b else None,
                           "sections": [lines[s].strip() for s, _ in sections(lines, 2)]}
    return out


def migrated(root, ref, prefix):
    """The marker `.dev/.gitkeep` next to ROADMAP.md exists in this checkout or on `ref` (main)."""
    if (Path(root) / MARKER).is_file():
        return True
    return bool(ref) and git(root, "cat-file", "-e", f"{ref}:{prefix}{MARKER}") is not None


def _pid(text):
    return text.rstrip(".")


def gate_heading(line):
    """`## Gate summary — Phase N<rest>` for an old gate summary heading (`### Gate-Summary — Phase N …`),
    the rest after the number verbatim; text between "Gate summary" and "Phase" other than dashes and
    colons is kept on a second line `Old heading: …`. An already standard heading comes back unchanged."""
    m = GATE_HEAD.match(line)
    if not m:
        return [line]
    new = f"## Gate summary — Phase {m.group(2)}{m.group(3)}".rstrip()
    if m.group(1).strip(" \t—–:-"):
        return [new, "Old heading: " + line.lstrip("#").strip()]
    return [new]


def gate_chunk(slines, idx):
    """The text a gate summary move writes: its heading normalized (gate_heading), the rest verbatim."""
    lines = [slines[i] for i in idx]
    return "\n".join(gate_heading(lines[0]) + lines[1:]).strip("\n")


def gate_targets(slines, sections_, existing):
    """{first line index: target} for the gate summary sections [(a, b, phase id)].

    A phase number with gate summaries of two or more milestones (old projects started their numbers again
    in every milestone: `Phase 4 (M2)`, `Phase 4 (M3)`) gets one file per milestone,
    `docs/gates/phase-<N>-m<M>.md`; one without a milestone keeps `phase-<N>.md`. So does a number that
    occurs once, unless `phase-<N>.md` already exists without this text: then a summary that names its
    milestone gets its own file rather than being appended to another milestone's record.
    existing(rel) is the text of an existing file or None. Also returns {phase id: {milestone: target}} for
    the numbers split by milestone."""
    tags = {}
    for a, b, pid in sections_:
        m = GATE_MILESTONE.match(GATE_HEAD.match(slines[a]).group(3))
        tags.setdefault(pid, []).append((a, b, m.group(1).lower() if m else None))
    out, splits = {}, {}
    for pid, items in tags.items():
        plain = f"docs/gates/phase-{pid}.md"
        split = len({t for _, _, t in items}) > 1
        old = existing(plain)
        for a, b, t in items:
            own = gate_chunk(slines, range(a, b))
            if t and (split or (old is not None and _lines_text(own) not in _lines_text(old))):
                out[a] = f"docs/gates/phase-{pid}-m{t}.md"
            else:
                out[a] = plain
            if split:
                splits.setdefault(pid, {})[t] = out[a]
    return out, splits


def phase_milestones(rtext):
    """{phase id: milestone number or None} from the `## Milestone N …` / `## M2 …` / `## Meilenstein N` heading
    a phase is listed under."""
    out = {}
    for heading, _, _, ps in milestones(rtext):
        m = re.match(r"(?:Milestone|Meilenstein|M)\s*(\d+(?:\.\d+)*)\b", heading, re.I)
        for pid, _ in ps:
            out[pid] = m.group(1).lower() if m else None
    return out


def repeated(rtext):
    """Phase numbers ROADMAP.md lists more than once (numbers started again per milestone)."""
    seen, out = set(), set()
    for line in rtext.splitlines():
        m = PHASE.match(line)
        if m:
            (out if m.group(3) in seen else seen).add(m.group(3))
    return out


def plan_migration(slines, own, today, branch, existing=lambda rel: None, dup=frozenset(), ms=None):
    """([(line indexes, heading, target, branch)], [(kept heading, reason)]) for STATE.md's phase parts.

    Only parts of phases claimed by `branch` (the current one) move to a phase file; parts of
    phases claimed by another branch stay (`claimed by <b>`). Gate summaries and parts of
    `[x]`/`[—]` phases belong to no branch and go to docs/gates/.

    A part naming a milestone other than the one ROADMAP.md lists the phase under (`ms`) stays. A number
    ROADMAP.md lists more than once (`dup`) or whose gate summaries were split by milestone is
    ambiguous: a Quality Gate or `### Phase N` section naming a milestone whose gate summary was split goes
    beside that summary (`phase-<N>-m<M>.md`), any other such section or CI line stays
    (`phase number used in several milestones`).

    target is a path relative to ROADMAP.md's folder; branch is the `Branch:` line of a new phase
    file (None for gate and archive files). Each line belongs to at most one move."""
    claimed = {who: pid for pid, (st, who, _) in own.items() if who and st in ACTIVE}
    current = branch
    owner = [None] * len(slines)
    moves, kept = [], []

    def phase_target(pid):
        """(target, Branch line) or (None, reason it stays)."""
        st, who, _ = own.get(pid, (None, None, None))
        if st and st in DONE:
            return f"docs/gates/phase-{pid}.md", None
        if who and who == current:
            return f".dev/phase-{pid}.md", who
        return None, f"claimed by {who}" if who else "no claimed phase"

    def take(a, b, head, target, branch):
        # a part nested in it that an earlier rule already moved keeps its own target
        idx = [i for i in range(a, b) if owner[i] is None]
        if not idx:
            return
        for i in idx:
            owner[i] = len(moves)
        moves.append((idx, head, target, branch))

    gates = []
    for lvl in (2, 3, 4):
        for a, b in sections(slines, lvl):
            m = GATE_SUMMARY.match(slines[a])
            if m and GATE_HEAD.match(slines[a]) and not any(ga < a < gb for ga, gb, _ in gates):
                gates.append((a, b, _pid(m.group(1))))
    targets, splits = gate_targets(slines, gates, existing)

    def part_target(pid, rest):
        """phase_target for a part whose number may be ambiguous; rest: its text after the number."""
        if pid in splits or pid in dup:
            t = GATE_MILESTONE.match(rest)
            t = t.group(1).lower() if t else None
            if t and t in splits.get(pid, {}):
                return splits[pid][t], None
            return None, "phase number used in several milestones — move it by hand"
        t = GATE_MILESTONE.match(rest)
        if t and (ms or {}).get(pid) != t.group(1).lower():
            # names a milestone ROADMAP.md does not list this phase under (an older one, archived)
            return None, "phase number used in several milestones — move it by hand"
        return phase_target(pid)
    for a, b, _ in gates:
        take(a, b, slines[a].strip(), targets[a], None)
    phases_sec = [(a, b) for a, b in sections(slines, 2) if re.match(r"^##\s+Phases\s*$", slines[a])]
    candidates = [(a, b, QUALITY_GATE.match(slines[a])) for a, b in sections(slines, 2)]
    candidates += [(a, b, PHASE_HEAD.match(slines[a])) for a, b in sections(slines, 3)
                   if any(pa < a < pb for pa, pb in phases_sec)]
    for a, b, m in sorted(candidates, key=lambda c: c[0]):
        if not m or owner[a] is not None:
            continue
        target, why = part_target(_pid(m.group(1)), slines[a][m.end(1):])
        if target:
            take(a, b, slines[a].strip(), target, why)
        else:
            kept.append((slines[a].strip(), why))
    for lvl in (2, 3):
        for a, b in sections(slines, lvl):
            if not HANDOFF.match(slines[a]) or ARCHIVED.match(slines[a]) or owner[a] is not None:
                continue
            m = HANDOFF_BRANCH.match(slines[a])
            pid = claimed.get(m.group(1).strip("`")) if m else None
            if pid and own[pid][1] == current:
                take(a, b, slines[a].strip(), f".dev/phase-{pid}.md", current)
            else:
                kept.append((slines[a].strip(), f"claimed by {own[pid][1]}" if pid else "no claimed phase"))
    for i, line in enumerate(slines):
        m = CI_LINE.match(line)
        if not m or owner[i] is not None:
            continue
        target, why = part_target(_pid(m.group(1)), line[m.end(1):])
        if target:
            take(i, i + 1, line.strip(), target, why)
        else:
            kept.append((line.strip(), why))
    for a, b in sections(slines, 2):
        if ARCHIVED.match(slines[a]) and owner[a] is None:
            take(a, b, slines[a].strip(), f"docs/roadmap-archive/state-{today.isoformat()}.md", None)
    moves.sort()
    return moves, kept


def phase_moves(moves):
    """Moves of phase-titled parts (Quality Gate, ### Phase N, Gate summary, CI lines). Handoffs are
    left to `orphan handoff:`/`long handoff:`, the archived sections hold no phase state."""
    return [m for m in moves if not m[2].startswith("docs/roadmap-archive/") and not HANDOFF.match(m[1])]


def recent_refs(root, today):
    """[(short name, commit)] of local and origin branches with a commit in the last CLAIM_SCAN_DAYS days."""
    raw = git(root, "for-each-ref", "--format=%(refname) %(objectname) %(committerdate:short)",
              "refs/heads", "refs/remotes/origin") or ""
    out = []
    for line in raw.splitlines():
        name, sha, date = line.split()
        if name == "refs/remotes/origin/HEAD":
            continue
        try:
            if (today - datetime.date.fromisoformat(date)).days > CLAIM_SCAN_DAYS:
                continue
        except ValueError:
            continue
        short = name.removeprefix("refs/heads/").removeprefix("refs/remotes/")
        out.append((short, sha))
    return out


def check(root, main=None, branch=None, today=None):
    root = Path(root)
    roadmap, state = root / "ROADMAP.md", root / "STATE.md"
    today = today or datetime.date.today()
    rtext = roadmap.read_text(encoding="utf-8")
    stext = state.read_text(encoding="utf-8") if state.is_file() else ""
    out = []
    if words(stext) > STATE_LIMIT:
        lines = stext.splitlines()
        secs = sections(lines, 2)
        top = secs[0][0] if secs else len(lines)  # text above the first '## ' counts as a section too
        big = sorted([(words("\n".join(lines[s:e])), lines[s].strip()) for s, e in secs]
                     + ([(words("\n".join(lines[:top])), "(above the first ##)")] if top else []),
                     reverse=True)[:3]
        out.append(f"size: STATE.md has {words(stext)} words (limit {STATE_LIMIT}); largest: "
                   + "; ".join(f"{h} ({n})" for n, h in big) + " — align leaves STATE.md alone: `migrate` "
                   "first if `migrate:` is listed, then move finished sections verbatim to docs/roadmap-archive/")
    if words(rtext) > ROADMAP_LIMIT:
        out.append(f"size: ROADMAP.md has {words(rtext)} words (limit {ROADMAP_LIMIT})")
        lines = rtext.splitlines()
        keep = settings(rtext)[0]["keep"]
        done = [(h[:60], words("\n".join(lines[s:e]))) for h, s, e, ps in milestones(rtext)
                if all(st in DONE for _, st in ps)
                and any(not is_kept(lines[a], keep) for a, *_ in phase_blocks(lines, s, e))]
        if done:
            out.append(f"archivable: {len(done)} completed milestones, {sum(n for _, n in done)} words — "
                       + "; ".join(h for h, _ in done[:5]) + ("; …" if len(done) > 5 else ""))
    rlines = rtext.splitlines()
    for heading, s, e, _ in milestones(rtext):
        own = linked(root, rlines, s + 1, e, heading)
        if len(own) > 1:
            out.append(f"archive files: {heading} has {len(own)} ({', '.join(own)}) — merge them verbatim into one, "
                       "keep one link")
    issues = frontmatter_issues(rtext)
    if issues:
        out.append(f"frontmatter: not the /dev standard ({', '.join(issues)}) — run /dev init align")
    for n, line in enumerate(stext.splitlines(), 1):
        if HANDOFF.match(line) and n > HANDOFF_TOP:
            out.append(f"handoff: '{line.strip()}' at line {n} — move it into the first {HANDOFF_TOP} lines")
    for head, n in handoffs(stext.splitlines()):
        if n > HANDOFF_LINES:
            out.append(f"long handoff: '{head}' has {n} lines (limit {HANDOFF_LINES}) — "
                       "keep only position, next step, open points")
    branch = branch if branch is not None else (git(root, "branch", "--show-current") or "")
    ref = main_ref(root, main)
    if ref and not git(root, "rev-parse", "--verify", "-q", ref):
        ref = None
    main_names = {ref, ref.removeprefix("origin/")} if ref else set()
    for line in stext.splitlines():
        m = HANDOFF_BRANCH.match(line)
        if not m:
            continue
        b = m.group(1).strip("`")
        if not b or b == branch or b in main_names:
            continue
        refs = [r for r in (f"refs/heads/{b}", f"refs/remotes/origin/{b}")
                if git(root, "rev-parse", "--verify", "-q", r)]
        if not refs or (ref and all(is_ancestor(root, r, ref) for r in refs)):
            out.append(f"orphan handoff: '{line.strip()}' — branch {b} is gone or merged; remove the block")
    own = phases(rtext)
    for pid, (st, who, when) in own.items():
        if st not in ACTIVE:
            continue
        if not who:
            out.append(f"unclaimed: Phase {pid} [{st}] — claim it before resuming")
            continue
        age = (today - datetime.date.fromisoformat(when)).days
        if not branch_exists(root, who):
            out.append(f"stale claim: Phase {pid} by {who} — branch gone; ask before taking it over")
        elif age > STALE_DAYS and who != branch:
            out.append(f"stale claim: Phase {pid} by {who} since {when} ({age} days); ask before taking it over")
        elif who != branch:
            out.append(f"claimed: Phase {pid} by {who} since {when} — skip unless the user picks it")
    prefix = git(root, "rev-parse", "--show-prefix") or ""
    scan = []
    if ref:
        scan.append((ref, git(root, "rev-parse", ref)))
    skip = {ref, branch, f"origin/{branch}"}
    scan += [(name, sha) for name, sha in recent_refs(root, today) if name not in skip]
    seen_sha, reported, others = set(), set(), []
    for name, sha in scan:
        if sha in seen_sha:
            continue
        seen_sha.add(sha)
        theirs = git(root, "show", f"{sha}:{prefix}ROADMAP.md")
        others.append((name, sha, theirs))
        for pid, (st, who, when) in phases(theirs or "").items():
            mine = own.get(pid)
            if not mine:
                continue
            if name == ref and st in DONE and mine[0] not in DONE:
                out.append(f"done on {ref}: Phase {pid} [{st}] — mark it here, do not redo it")
            elif st in ACTIVE and who and who != branch and mine[0] == " " and pid not in reported:
                reported.add(pid)
                out.append(f"claimed on {name}: Phase {pid} by {who} since {when} — skip unless the user picks it")
    theirs = phases((git(root, "show", f"{ref}:{prefix}ROADMAP.md") or "") if ref else "")
    files = phase_files(root)
    for pid, f in files.items():
        b = f["branch"]
        if b is None:
            out.append(f"phase file invalid: {f['path']} has no 'Branch:' first line")
            continue
        if not branch_exists(root, b) or theirs.get(pid, (" ",))[0] in DONE:
            out.append(f"orphan phase file: {f['path']} — branch {b} is gone or Phase {pid} is done on "
                       f"{ref or 'main'}; save its Handoff and Traps (older: Minor) sections to docs/gates/phase-{pid}.md, "
                       "then delete it (an abandoned phase: ask the user first)")
            continue
        who = own.get(pid, (None, None))[1]
        if who and who != b:
            out.append(f"branch mismatch: {f['path']} says {b}, claim says {who}")
    # Without the marker the project predates phase files: `migrate:` shows the way, not a missing file.
    done = migrated(root, ref, prefix)
    for pid, (st, who, _) in own.items() if done else ():
        if st in ACTIVE and who and branch and who == branch and pid not in files:
            out.append(f"phase file missing: Phase {pid} [{st}] claimed by this branch has no .dev/phase-{pid}.md")
    moves, kept = plan_migration(stext.splitlines(), own, today, branch, dup=repeated(rtext), ms=phase_milestones(rtext))
    # Before the migration every session's parts count, so the first one sees them all.
    k = len(phase_moves(moves)) + (0 if done else sum(1 for h, _ in kept if not HANDOFF.match(h)))
    if k:
        out.append(f"migrate: STATE.md holds {k} phase sections — run state-check.py migrate --dry-run")
    out += register_findings(root, rtext, [o for o in others if o[2]], prefix)
    upstream = git(root, "rev-parse", "--abbrev-ref", "@{u}")
    current = git(root, "branch", "--show-current")
    remote = git(root, "config", f"branch.{current}.remote") if current else None
    if upstream and current and remote and upstream != f"{remote}/{current}":
        out.append(f"upstream: {current} tracks {upstream} — a bare `git push` can land there: "
                   f"`git branch --unset-upstream`, then push only as `git push -u origin HEAD:refs/heads/{current}`")
    if upstream:
        n = int(git(root, "rev-list", "--count", "HEAD..@{u}") or 0)
        if n:
            out.append(f"behind: {branch or 'HEAD'} is {n} commits behind {upstream} — "
                       "pull before trusting ROADMAP/STATE here")
    return out


def register_module():
    path = Path(__file__).resolve().with_name("quality-register.py")
    spec = importlib.util.spec_from_file_location("quality_register", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rites(text, spans=None):
    """[(phase id, state, kind, keys)] of the Quality/Cause phases in ROADMAP text, only in the milestones whose
    (start, end) is in `spans` if given."""
    out = []
    lines = (text or "").splitlines()
    for h, s, e, _ in milestones(text or ""):
        if spans is not None and (s, e) not in spans:
            continue
        for line in lines[s:e]:
            m = PHASE.match(line)
            r = m and RITE.match(m.group(4))
            if r:
                out.append((m.group(3), m.group(1), r.group(1).capitalize(),
                            [k.strip() for k in r.group(2).split(",") if k.strip()]))
    return out


MILESTONE_NO = re.compile(r"^[*_\s]*(?:(?:milestone|meilenstein|ms|m)\s*(\d+(?:\.\d+)*)(?![\w.])|v(\d+(?:\.\d+)*)"
                          r"(?![\w.])|(\d{1,3}(?:\.\d+)*)(?!\d|\.\d)(?:[.:)]|\s+[—–-]\s))", re.I)


def milestone_no(heading):
    m = MILESTONE_NO.match(heading)
    return m and next(g for g in m.groups() if g)


def phase_keys(lines, s, e):
    """{(phase id, title)} of a milestone's phases, title without state, claim, tags and emphasis."""
    out = set()
    for line in lines[s:e]:
        m = PHASE.match(line)
        if m:
            t = re.sub(r"@\S+|[*_]", " ", m.group(4))
            out.add((m.group(3), " ".join(re.sub(r"[^\w\s]", " ", t).lower().split())))
    return out


def same_milestone(a, b):
    """Two (heading, phase keys) may be one milestone on two branches: the same heading, a shared phase (a
    renumbered milestone keeps its phases), or both numbered alike (`Milestone 2: …`, `M2`, `v2.1`, `2.`; a renamed
    title keeps it). `counterpart` prefers the first two over the number."""
    if a[0] == b[0] or a[1] & b[1]:
        return True
    na, nb = (milestone_no(h) for h in (a[0], b[0]))
    return bool(na and nb and na == nb)


def counterpart(text, here):
    """[(start, end)] of the milestone in ROADMAP `text` that is `here` (heading, phase keys, the phase keys of our
    other milestones): the most shared phases; none shared — among those that share no phase with another milestone
    of ours, the same heading, else the one with the same number. [] when none is."""
    lines = (text or "").splitlines()
    ms = [(h, s, e, phase_keys(lines, s, e)) for h, s, e, _ in milestones(text or "")]
    best = max((len(k & here[1]) for *_, k in ms), default=0)
    if best:
        return [(s, e) for h, s, e, k in ms if len(k & here[1]) == best]
    free = [(h, s, e) for h, s, e, k in ms if not any(k & o for o in here[2])]
    same = [(s, e) for h, s, e in free if h == here[0]]
    if same:
        return same
    no = milestone_no(here[0])
    same = [(s, e) for h, s, e in free if no and milestone_no(h) == no]
    return same if len(same) == 1 else []


def closed_with(root, rev, prefix, pid, here, cache, tip_done=False):
    """The register ids a done Quality Phase `pid` of milestone `here` could plan: those open (or planned for it) in
    the register at the commit that made it `[x]` on `rev`'s first-parent line — through a merge to the line it came
    from. None: not `[x]` in `rev` (closed in the working tree now, or no git): it covers every entry. A register
    snapshot, not a date: entries carry only a day, and one added later that day is no entry it saw. The commit is
    found by galloping back along the first-parent line (a phase stays done once done), a few `git show` per branch."""
    path = f"{prefix}ROADMAP.md"

    def done_at(c):
        if (pid, "done", c) not in cache:
            text = git(root, "show", f"{c}:{path}")
            cache[(pid, "done", c)] = any(p == pid and st in "xX" and kind == "Quality"
                                          for p, st, kind, _ in rites(text, counterpart(text, here)))
        return cache[(pid, "done", c)]

    line = (git(root, "rev-list", "--first-parent", rev) or "").split()
    if not line or not (tip_done or done_at(line[0])):  # tip_done: the caller read it there
        return None
    if (pid, line[0]) in cache:
        return cache[(pid, line[0])]
    on = set(line)
    closing = next((c for c in cache.get((pid, "closings"), []) if c in on), None)  # known from another branch
    if closing is None:
        lo, hi, step = 0, None, 1  # line[lo] done, line[hi] not
        while hi is None and lo < len(line) - 1:
            i = min(lo + step, len(line) - 1)
            if done_at(line[i]):
                lo, step = i, step * 2
            else:
                hi = i
        while hi is not None and hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if done_at(line[mid]) else (lo, mid)
        closing = line[lo]
        cache.setdefault((pid, "closings"), []).append(closing)
    if (pid, "ids", closing) in cache:
        return cache[(pid, "ids", closing)]
    parents = (git(root, "rev-list", "--parents", "-n", "1", closing) or "").split()[2:]
    came = next((p for p in parents if done_at(p)), None)
    if came:
        ids = closed_with(root, came, prefix, pid, here, cache, tip_done=True)
    else:
        ids = set()
        for row in (git(root, "show", f"{closing}:{prefix}docs/quality/register.jsonl") or "").splitlines():
            try:
                x = json.loads(row)
                if x.get("status") in ("open", f"planned: phase {pid}"):
                    ids.add(str(x.get("id")))
            except (ValueError, AttributeError):
                continue
    cache[(pid, line[0])] = cache[(pid, "ids", closing)] = ids
    return ids


def feature_first(lines, start):
    """The owner's approval in the indented lines under the phase line at `start`, if valid."""
    for line in lines[start + 1:]:
        if not line.startswith((" ", "\t")) or PHASE.match(line):
            break
        m = FEATURE_FIRST.search(line)
        if m:
            try:
                datetime.date.fromisoformat(m.group(2))
                return True
            except ValueError:
                pass
    return False


def register_findings(root, rtext, others, prefix=""):
    """`quality:` and `cause:` — register work no phase ahead of the features takes (docstring). `others`:
    [(ref, commit, ROADMAP text)] of the main and recent branches."""
    if not (root / "docs" / "quality" / "register.jsonl").is_file():
        return []
    qr = register_module()
    entries = qr.merge_dupes(qr.load(root)[0])
    current = next(((h, s, e) for h, s, e, ps in milestones(rtext) if any(st not in DONE for _, st in ps)), None)
    if not current:
        return []
    heading, s, e = current
    lines = rtext.splitlines()
    nxt = next((i for i in range(s, e) if (m := PHASE.match(lines[i])) and m.group(1) == " "), None)
    if nxt is not None and feature_first(lines, nxt):
        return []
    nid = PHASE.match(lines[nxt]).group(3) if nxt is not None else None
    out = []
    p1 = [str(x.get("id")) for x in entries if x.get("priority") == "P1" and x.get("status") == "open"]
    ms = [(s2, e2, phase_keys(lines, s2, e2)) for _, s2, e2, _ in milestones(rtext)]
    here = (heading, phase_keys(lines, s, e), [k for s2, e2, k in ms if (s2, e2) != (s, e)])
    mine = rites(rtext, [(s, e)])
    quality = [r for r in mine if r[2] == "Quality"]
    first = nxt is not None and RITE.match(PHASE.match(lines[nxt]).group(4) or "")
    if p1 and not (first and first.group(1).capitalize() == "Quality"):
        # A running Quality phase takes every entry; a done one those in the register when it was closed — on
        # every branch that shows it closed (a squash merge also carries entries main gained meanwhile).
        runs = [(r, "HEAD") for r in quality] + [(r, sha) for _, sha, t in others
                                                 for r in rites(t, counterpart(t, here)) if r[2] == "Quality"]
        views, cache = {}, {}
        done = {pid for (pid, st, _, _), _ in runs if st in "xX"}
        # running on a branch, and done on none (a stale claim on an old branch does not beat a closing)
        everything = any(st in "~!" and pid not in done for (pid, st, _, _), _ in runs)
        for (pid, st, _, _), rev in runs:
            if st in "xX":
                ids = closed_with(root, rev, prefix, pid, here, cache, tip_done=rev != "HEAD")
                if ids is not None:
                    views.setdefault(pid, []).append(ids)
                else:
                    views.setdefault(pid, [])
        seen = set().union(*(set.intersection(*v) for v in views.values() if v))
        if any(not v for v in views.values()):
            everything = True
        left = [] if everything else [i for i in p1 if i not in seen]
        closed = sorted(views, key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p)])
        if left:
            ids = ", ".join(left[:5]) + (", …" if len(left) > 5 else "")
            ahead = [r[0] for r in quality if r[1] == " "]
            where = (f"Phase {ahead[0]} (Quality) is not next in {heading} — Phase {nid} is" if ahead
                     else f"Phase {closed[0]} (Quality) closed before they were added, no other ahead of Phase {nid} in {heading}"
                     if closed and nid else f"no Quality phase ahead of Phase {nid} in {heading}" if nid
                     else f"no Quality phase in {heading}")
            # A done or running Quality phase on another branch under a heading that matches nothing here.
            ours = [(h, phase_keys(lines, s2, e2)) for h, s2, e2, _ in milestones(rtext)]
            hint = []
            for name, _, t in others:
                if counterpart(t, here):
                    continue
                tl = t.splitlines()
                for h, s2, e2, _ in milestones(t):
                    k = phase_keys(tl, s2, e2)
                    nh, nn = milestone_no(h), milestone_no(heading)
                    if any(same_milestone((h, k), o) for o in ours) or nh and nn and nh != nn:
                        continue
                    hint += [f"{name} has Quality Phase {pid} [{st}] under \"{h}\"" for pid, st, kind, _
                             in rites(t, [(s2, e2)]) if kind == "Quality" and st in "xX~!"]
            hint = (f" ({'; '.join(hint[:2])}, which matches no milestone here: if it is {heading} renamed, give "
                    "both the same heading or number)") if hint else ""
            out.append(f"quality: {len(left)} open P1 not planned ({ids}); {where}{hint} — make a Quality phase "
                       "the next phase and run it before any feature (next.md, \"State findings\")")
    taken = {k: pid for t in [rtext] + [o[2] for o in others] for pid, st, kind, keys in rites(t) if kind == "Cause"
             and st in " ~!" for k in keys}
    keys = sorted({str(x.get("key")) for x in entries if qr.status_kind(x.get("status")) == "open"})
    due = []
    for k in keys:
        if k not in taken and qr.cause_rule(entries, k, phases={}).startswith("\ncause rule:"):
            n = sum(len(x.get("seen", [])) for x in entries
                    if x.get("key") == k and qr.status_kind(x.get("status")) == "open")
            due.append(f"{k} ({n}x)")
    if due:
        out.append(f"cause: {len(due)} key{'s' if len(due) > 1 else ''} with the cause rule and no Cause phase: "
                   + ", ".join(due[:5]) + (", …" if len(due) > 5 else "")
                   + " — plan `Phase <N>: Cause: <key>` next, after the Quality phase (next.md, \"State findings\")")
    return out


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "milestone"


STUB = re.compile(r"^Done: (\d+) phases? \((.+)\) — details in `([^`]+)`\s*$")
ARCHIVE_DIR = "docs/roadmap-archive"
LINK = re.compile(r"(?:`|\]\(<?)(?:\./)?(docs/roadmap-archive/[^`)>\s]+\.md)")
ARCHIVE_HEAD = re.compile(r"^# (.+?) — (?:done phases, )?archived \d{4}-\d{2}-\d{2}")
TEST_PATH = re.compile(r"(^|/)(tests?|specs?|__tests__|e2e|guards?)/|(^|/)test_[^/]*$|_test\.\w+$|\.(test|spec)\.\w+$")


def phase_blocks(rlines, s, e):
    """[(start, end, phase id, state char)] of the phases in lines s..e, each with its indented lines."""
    out, i = [], s
    while i < e:
        m = PHASE.match(rlines[i])
        if not m:
            i += 1
            continue
        j = i + 1
        while j < e and (not rlines[j].strip() or _indent(rlines[j]) > _indent(rlines[i])):
            j += 1
        while j - 1 > i and not rlines[j - 1].strip():
            j -= 1
        out.append((i, j, m.group(3), m.group(1)))
        i = j
    return out


def is_kept(line, keep):
    return any(k in line for k in keep)


def settings(text):
    """`defaults.archive` of ROADMAP.md: ({"keep", "prefix"}, error or None)."""
    return archive_settings(split_fm(text)[0])


def archive_settings(fm):
    out = {"keep": [], "prefix": ""}
    top = {b["key"]: b for b in blocks(fm or [], 0) if b["key"]}
    a = {b["key"]: b for b in children(top.get("defaults"))[0] if b["key"]}.get("archive") if "defaults" in top else None
    if not a:
        return out, None
    if _value(a["head"]):
        return out, "write `defaults.archive:` as a block, `keep:` and `prefix:` on their own lines"
    for b in children(a)[0]:
        if b["key"] == "prefix":
            out["prefix"] = _value(b["head"])
        elif b["key"] == "keep":
            v = (KEY.match(b["head"]).group(3) or "").split(" #")[0].strip()
            if v.startswith("["):
                raw = re.findall(r"'[^']*'|\"[^\"]*\"|[^,\s][^,]*", v[1:v.rindex("]")] if "]" in v else v[1:])
            else:
                raw = [l.strip()[2:].split(" #")[0] for l in b["body"] if l.strip().startswith("- ")]
            out["keep"] = [x.strip().strip("'\"") for x in raw if x.strip().strip("'\"")]
    return out, None


def detect_prefix(root, rtext):
    """The name prefix the existing archive files share before their milestone slug ('' if none or mixed)."""
    found = set()
    lines = rtext.splitlines()
    for a, b in sections(lines, 2):
        for l in lines[a + 1:b]:
            m = STUB.match(l)
            stem = Path(m.group(3)).stem if m else ""
            if m and stem.endswith(slug(lines[a][3:])):
                found.add(stem[:-len(slug(lines[a][3:]))])
    d = Path(root) / ARCHIVE_DIR
    for f in sorted(d.glob("*.md")) if d.is_dir() else []:
        first = f.read_text(encoding="utf-8").split("\n", 1)[0]
        m = ARCHIVE_HEAD.match(first)
        if m and not f.name.startswith("state-") and f.stem.endswith(slug(m.group(1))):
            found.add(f.stem[:-len(slug(m.group(1)))])
    return found.pop() if len(found) == 1 else ""


def linked(root, rlines, s, e, heading):
    """Existing files under docs/roadmap-archive/ that lines s..e link (`path` or [text](path)) and that
    belong to the milestone: first line `# <heading> — …`, or its slug in the file name."""
    out = []
    for l in rlines[s:e]:
        for m in LINK.finditer(l):
            rel = m.group(1)
            if rel in out or not (Path(root) / rel).is_file():
                continue
            with open(Path(root) / rel, encoding="utf-8") as f:
                first = f.readline().rstrip()
            if first.startswith(f"# {heading} — ") or first == f"# {heading}" or slug(heading) in Path(rel).stem:
                out.append(rel)
    return out


def archive_rel(root, rtext, heading, prior, cfg, links=()):
    """A milestone's archive file: (path, error). The one its stub names, else the one its section links,
    else <prefix><slug>.md (prefix set or detected); two links → error, never a new file."""
    if prior:
        return prior[0][1].group(3), None
    if len(links) == 1:
        return links[0], None
    if links:
        return None, (f"{heading} links {len(links)} archive files ({', '.join(links)}) — keep one link "
                      "or name its file in a `Done:` line")
    pre = cfg["prefix"] or detect_prefix(root, rtext)
    name = slug(heading)
    return f"{ARCHIVE_DIR}/{name if name.startswith(pre) else pre + name}.md", None


def guards(root):
    """Test files of the repo that read ROADMAP.md or the archive (git grep over tracked files)."""
    top = git(root, "rev-parse", "--show-toplevel")
    if not top:
        return []
    pre = settings((Path(root) / "ROADMAP.md").read_text(encoding="utf-8"))[0]["prefix"] \
        if (Path(root) / "ROADMAP.md").is_file() else ""
    terms = ["ROADMAP.md", "roadmap-archive"] + ([pre] if pre else [])
    hits = git(top, "grep", "-l", "-I", "-F", *[x for t in terms for x in ("-e", t)]) or ""
    return [f for f in hits.splitlines() if TEST_PATH.search(f) and not f.endswith(".md")]


def say_guards(root):
    g = guards(root)
    if g:
        print(f"guards: {', '.join(g[:8])}{' …' if len(g) > 8 else ''} — they read ROADMAP.md or the archive: "
              "run them before the commit; red → restore the files, add what they need to "
              "`defaults.archive` (keep:, prefix:), rerun")


def archive(root, name, dry_run=False, today=None):
    root = Path(root)
    roadmap, state = root / "ROADMAP.md", root / "STATE.md"
    rtext = roadmap.read_text(encoding="utf-8")
    ms = milestones(rtext)
    hits = [m for m in ms if name.lower() == m[0].lower()] or [m for m in ms if name.lower() in m[0].lower()]
    if len(hits) != 1:
        print(f"archive: {len(hits)} milestones match '{name}' — give a unique part of the heading", file=sys.stderr)
        return 2
    heading, s, e, ps = hits[0]
    ids = [i for i, _ in ps]
    open_ = [i for i, st in ps if st not in DONE]
    if open_:
        print(f"archive: {heading} still has open phases: " + ", ".join(f"Phase {i}" for i in open_), file=sys.stderr)
        return 2
    cfg, err = settings(rtext)
    if err:
        print(f"archive: {err}; nothing written", file=sys.stderr)
        return 2
    rlines = rtext.splitlines()
    # A milestone archived before keeps its stub line; a second archive adds to it instead of replacing it.
    prior = [(i, m) for i in range(s + 1, e) if (m := STUB.match(rlines[i]))]
    rel, err = archive_rel(root, rtext, heading, prior, cfg, linked(root, rlines, s + 1, e, heading))
    if err:
        print(f"archive: {err}; nothing written", file=sys.stderr)
        return 2
    target = root / rel
    stay = [(a, b) for a, b, _, _ in phase_blocks(rlines, s, e) if is_kept(rlines[a], cfg["keep"])]
    stay_idx = {n for a, b in stay for n in range(a, b)}
    ids = [m.group(3) for i in range(s, e) if (m := PHASE.match(rlines[i])) and i not in stay_idx]
    if not ids:
        print(f"archive: {heading} — nothing to move ({len(stay)} kept by defaults.archive.keep)")
        return 0
    body = "\n".join(l for i, l in enumerate(rlines[s:e], s)
                     if i not in {j for j, _ in prior} and i not in stay_idx).rstrip()
    all_ids = [i for m in milestones(rtext) for i, _ in m[3]]
    unique = all(all_ids.count(i) == 1 for i in ids)
    moved, slines = [], []
    if state.is_file():
        slines = state.read_text(encoding="utf-8").splitlines()
        if unique:
            for lvl in (2, 3, 4):
                for a, b in sections(slines, lvl):
                    m = GATE_SUMMARY.match(slines[a])
                    if m and m.group(1) in ids:
                        moved.append((a, b))
    moved.sort()
    summaries = "\n\n".join("\n".join(slines[a:b]).rstrip() for a, b in moved)
    date = (today or datetime.date.today()).isoformat()
    print(f"archive: {heading} — {len(ids)} phases, {words(body)} words, {len(moved)} gate summaries → {rel}")
    if stay:
        print(f"kept: {len(stay)} phase{'s' if len(stay) != 1 else ''} in ROADMAP.md (defaults.archive.keep)")
    if not unique:
        print("archive: phase numbers repeat in ROADMAP.md — gate summaries stay in STATE.md")
    if dry_run:
        say_guards(root)
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    old = target.read_text(encoding="utf-8") if target.is_file() else ""
    part = f"# {heading} — archived {date}\n\n{body}\n"
    if summaries:
        part += f"\n## Gate summaries (from STATE.md)\n\n{summaries}\n"
    target.write_text((old + "\n" if old else "") + part, encoding="utf-8")
    first, last = ids[0], ids[-1]
    span = f"Phase {first}" if first == last else f"Phase {first} – Phase {last}"
    count = len(ids) + sum(int(m.group(1)) for _, m in prior)
    span = ", ".join([m.group(2) for _, m in prior] + [span])
    stub = [rlines[s], "", f"Done: {count} phase{'s' if count != 1 else ''} ({span}) — details in `{rel}`", ""]
    stub += [l for a, b in stay for l in rlines[a:b]] + ([""] if stay else [])
    roadmap.write_text("\n".join(rlines[:s] + stub + rlines[e:]).rstrip() + "\n", encoding="utf-8")
    if moved:
        keep = [l for i, l in enumerate(slines) if not any(a <= i < b for a, b in moved)]
        state.write_text("\n".join(keep).rstrip() + "\n", encoding="utf-8")
    say_guards(root)
    return 0


def recorded(root):
    """{path relative to root: text (_lines_text)} of every file under docs/gates/ and docs/roadmap-archive/ (the
    gate and archive records a part of STATE.md may already have been moved to)."""
    out = {}
    for d in ("docs/gates", "docs/roadmap-archive"):
        for f in sorted((Path(root) / d).glob("*.md")) if (Path(root) / d).is_dir() else ():
            if f.is_file():
                out[f"{d}/{f.name}"] = _lines_text(f.read_text(encoding="utf-8", errors="replace"))
    return out


def _lines_text(text):
    """Text with \\n line ends and no trailing blanks, framed by line breaks: a match is whole lines only."""
    return "\n" + "\n".join(l.rstrip() for l in text.replace("\r\n", "\n").strip("\n").split("\n")) + "\n"


def already_in(records, target, forms):
    """The record (target first, then the others in name order) that holds one of `forms` verbatim as whole
    lines (`- Result: pass` is not found inside `- Result: passed after 3 reruns`), or None."""
    want = [_lines_text(f) for f in forms if f.strip()]
    for rel in [target] + [r for r in records if r != target]:
        text = records.get(rel)
        if text is not None and any(w in text for w in want):
            return rel
    return None


def same_heading(records, target, heads):
    """A gate record of the same phase number (`phase-<N>.md`, `phase-<N>-m<M>.md`, target first) with a line
    equal to one of `heads` (the part's first line, normalized or as written), or None. Only for gate targets:
    archived sections such as `## Progress` share their heading by nature. A different version kept only in a
    milestone archive (docs/roadmap-archive/) is not looked for: such a part is moved to docs/gates/ (both
    versions then exist, nothing is lost)."""
    m = re.fullmatch(r"docs/gates/phase-([0-9A-Za-z.]+?)(?:-m[0-9.]+)?\.md", target)
    if not m:
        return None
    sib = re.compile(rf"docs/gates/phase-{re.escape(m.group(1))}(?:-m[0-9.]+)?\.md")
    for rel in [target] + [r for r in records if r != target and sib.fullmatch(r)]:
        text = records.get(rel)
        if text is not None and any(line.strip() in heads for line in text.splitlines() if line.strip()):
            return rel
    return None


def migrate(root, dry_run=False, today=None, branch=None):
    root = Path(root)
    state = root / "STATE.md"
    today = today or datetime.date.today()
    branch = branch if branch is not None else (git(root, "branch", "--show-current") or "")
    rtext = (root / "ROADMAP.md").read_text(encoding="utf-8")
    own = phases(rtext)
    # The active phase claimed by this branch always gets its phase file, even with nothing to move.
    create = [f".dev/phase-{pid}.md" for pid, (st, who, _) in own.items()
              if st in ACTIVE and branch and who == branch and not (root / ".dev" / f"phase-{pid}.md").is_file()]
    slines = state.read_text(encoding="utf-8").splitlines() if state.is_file() else []
    def existing(rel):
        f = root / rel
        return f.read_text(encoding="utf-8") if f.is_file() else None

    moves, kept = plan_migration(slines, own, today, branch, existing, repeated(rtext), phase_milestones(rtext))
    create = [c for c in create if c not in {m[2] for m in moves}]
    records = recorded(root)
    parts, untagged, go, there = {}, {}, [], []
    for move in moves:
        idx, head, target, mbranch = move
        gate = GATE_HEAD.match(slines[idx[0]])
        raw = "\n".join(slines[i] for i in idx).strip("\n")
        chunk = gate_chunk(slines, idx) if gate else raw
        if target.startswith("docs/"):
            # A restored older STATE.md (merge conflict) brings back parts moved before, maybe to another file
            # (another day's archive, a split by milestone, a milestone archive): the same text anywhere in
            # docs/gates/ or docs/roadmap-archive/ is only removed from STATE.md; another version of a record
            # with the same heading stays in STATE.md, to be compared by hand.
            found = already_in(records, target, {chunk.strip(), raw.strip()})
            if found:
                there.append(move)
                print(f"already in {found}: '{head}' ({'would be removed' if dry_run else 'removed'} from STATE.md, "
                      "not appended again)")
                if gate and not GATE_MILESTONE.match(gate.group(3)):
                    untagged.setdefault((_pid(gate.group(2)), found), []).append(head)
                continue
            other = same_heading(records, target, {chunk.split("\n", 1)[0].strip(), raw.split("\n", 1)[0].strip()})
            if other:
                kept.append((head, f"a different version is in {other} — compare them and merge by hand"))
                continue
        go.append(move)
        old = existing(target)
        extra = "; appended to the existing file" if old and _lines_text(chunk) not in _lines_text(old) else ""
        print(f"{'would move' if dry_run else 'moved'}: '{head}' → {target} ({words(chunk)} words{extra})")
        parts.setdefault(target, [mbranch, []])[1].append(chunk)
        if gate and not GATE_MILESTONE.match(gate.group(3)):
            untagged.setdefault((_pid(gate.group(2)), target), []).append(head)
    for (pid, target), heads in untagged.items():
        if len(heads) > 1:
            print(f"note: {len(heads)} gate summaries of Phase {pid} name no milestone → "
                  f"{'both' if len(heads) == 2 else 'all'} in {target}; check whether they belong to different milestones")
    for rel in create:
        print(f"{'would create' if dry_run else 'created'}: {rel} (Branch: {branch})")
    if not (root / MARKER).is_file():
        print(f"{'would create' if dry_run else 'created'}: {MARKER}")
    for head, why in kept:
        print(f"kept: '{head}' ({why})")
    print(f"migrate: {len(go)} moves, " + (f"{len(there)} already there, " if there else "") + f"{len(kept)} kept"
          + (" — dry run, nothing written" if dry_run else ""))
    if dry_run:
        return 0
    (root / MARKER).parent.mkdir(parents=True, exist_ok=True)
    if not (root / MARKER).is_file():
        (root / MARKER).write_text("", encoding="utf-8")
    for rel in create:
        (root / rel).write_text(f"Branch: {branch}\n", encoding="utf-8")
    moves = go + there
    if not moves:
        return 0
    for target, (mbranch, chunks) in parts.items():
        f = root / target
        f.parent.mkdir(parents=True, exist_ok=True)
        old = f.read_text(encoding="utf-8").rstrip("\n") if f.is_file() else ""
        if not old:
            if mbranch:
                old = f"Branch: {mbranch}"
            elif target.startswith("docs/roadmap-archive/"):
                old = f"# STATE.md — archived {today.isoformat()}"
        # already there as whole lines: a rerun, not appended again (a mere substring is no copy: appended)
        new = [c for c in chunks if _lines_text(c) not in _lines_text(old)]
        if new:
            f.write_text("\n\n".join(([old] if old else []) + new) + "\n", encoding="utf-8")
    taken = {i for idx, *_ in moves for i in idx}
    keep = [l for i, l in enumerate(slines) if i not in taken]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip("\n")
    state.write_text(text + "\n", encoding="utf-8")
    return 0


# --- frontmatter standard and `align` ---

STANDARD = (("second-opinion", "codex"), ("flow", "lean"), ("builder", "codex"))
KEY = re.compile(r"^(\s*)([^\s#:][^:]*?):(?:\s+(.*?))?\s*$")
CORE_KEYS = ("goal", "core_value")


def split_fm(text):
    """(frontmatter lines or None, body text)."""
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return lines[1:i], "\n".join(lines[i + 1:])
    return None, text


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _value(head):
    """The scalar after `key:` without a trailing comment or quotes ('' for a block)."""
    m = KEY.match(head)
    v = (m.group(3) or "") if m else ""
    if not v.startswith(("[", "{", "'", '"')):
        v = v.split(" #")[0]
    return v.strip().strip("'\"")


def blocks(lines, indent):
    """[{key, pre, head, body}] of the keys at `indent`; comments and blank lines right above a key
    belong to it, deeper lines to the key above them. Trailing comments: an item with key None."""
    items, pending, cur = [], [], None
    for line in lines:
        s = line.strip()
        deeper = _indent(line) > indent
        if not s or (s.startswith("#") and not deeper):
            pending.append(line)
            continue
        if not deeper and not s.startswith("#"):
            m = KEY.match(line)
            cur = {"key": m.group(2).strip() if m else s, "pre": pending, "head": line, "body": []}
            items.append(cur)
            pending = []
            continue
        if cur is None:
            pending.append(line)
            continue
        cur["body"] += pending + [line]
        pending = []
    if pending:
        items.append({"key": None, "pre": pending, "head": None, "body": []})
    return items


def _lines(item):
    return item["pre"] + ([item["head"]] if item["head"] is not None else []) + item["body"]


def children(item):
    body = item["body"] if item else []
    ind = min((_indent(l) for l in body if l.strip() and not l.strip().startswith("#")), default=2)
    return blocks(body, ind), ind


def _plain_list(item):
    v = _value(item["head"])
    if v.startswith("["):
        return True
    first = next((l.strip() for l in item["body"] if l.strip() and not l.strip().startswith("#")), "")
    return not v and first.startswith("- ")


def _list_items(item):
    """(items, comments) of a plain list, inline or as `- x` lines."""
    head = KEY.match(item["head"]).group(3) or ""
    comments = []
    if head.startswith("["):
        inner, _, rest = head[1:].partition("]")
        if "#" in rest:
            comments.append(rest.split("#", 1)[1].strip())
        return [x.strip() for x in inner.split(",") if x.strip()], comments
    out = []
    for l in item["body"]:
        s = l.strip()
        if s.startswith("- "):
            v, _, c = s[2:].partition(" #")
            out.append(v.strip())
            if c.strip():
                comments.append(c.strip())
        elif s.startswith("#"):
            comments.append(s[1:].strip())
    return out, comments


def frontmatter_issues(text):
    """What keeps ROADMAP.md's frontmatter from the standard; [] when it is the standard."""
    fm, _ = split_fm(text)
    if fm is None:
        return ["no frontmatter"]
    top = {b["key"]: b for b in blocks(fm, 0) if b["key"]}
    kids = {b["key"]: b for b in children(top.get("defaults"))[0] if b["key"]}
    out = []
    for k, v in STANDARD:
        got = _value(kids[k]["head"]) if k in kids else ""
        if got != v:
            out.append(f"{k}: {got or 'missing'}")
    if "gate" in kids:
        out.append(f"gate: {_value(kids['gate']['head']) or '?'}")
    out += [f"top-level {k}" for k in ("phase-types", "skills") if k in top]
    out += [f"{k}: in frontmatter" for k in CORE_KEYS if k in top]
    for src in (top.get("phase-types"), kids.get("phase-types")):
        if src:
            out += [f"phase-types.{b['key']}: plain list" for b in children(src)[0]
                    if b["key"] and _plain_list(b)]
    return out


def _scalar(item):
    v = _value(item["head"])
    if v in ("", ">", "|", ">-", "|-"):
        v = " ".join(l.strip() for l in item["body"] if l.strip())
    return v


def align_frontmatter(fm):
    """(new frontmatter lines, notes, core values, error) — error set: change nothing."""
    fm = fm or []
    top = blocks(fm, 0)
    keyed = [b["key"] for b in top if b["key"]]
    dup = {k for k in keyed if keyed.count(k) > 1}
    if dup:
        return None, [], [], f"key {', '.join(sorted(dup))} appears twice"
    byk = {b["key"]: b for b in top if b["key"]}
    d = byk.get("defaults")
    if d and _value(d["head"]):
        return None, [], [], "inline `defaults:` value"
    kids, ind = children(d) if d else ([], 2)
    kidk = {b["key"]: b for b in kids if b["key"]}
    for k in ("phase-types", "skills"):
        if k in byk and k in kidk:
            return None, [], [], f"`{k}:` at the top level and under `defaults:`"
        if k in byk and _value(byk[k]["head"]):
            return None, [], [], f"top-level `{k}:` is not a mapping"
    notes, new = [], []
    for k, v in STANDARD:
        if k in kidk:
            b = kidk[k]
            old = _value(b["head"])
            if old != v:
                notes.append(f"set defaults.{k}: {v} (was {old or 'empty'})")
                m = re.match(r"^(\s*[^:]+:)(\s*)([^#]*?)(\s+#.*)?$", b["head"])
                b = dict(b, head=f"{m.group(1)} {v}{m.group(4) or ''}")
            new += _lines(b)
        else:
            notes.append(f"set defaults.{k}: {v} (was missing)")
            new.append(f"{' ' * ind}{k}: {v}")
    for b in kids:
        if b["key"] in dict(STANDARD):
            continue
        if b["key"] == "gate":
            notes.append(f"removed defaults.gate: {_value(b['head'])}")
            continue
        new += _lines(b)
    for k in ("phase-types", "skills"):
        if k in byk:
            notes.append(f"moved top-level {k} under defaults")
            new += [(" " * ind + l) if l.strip() else l for l in _lines(byk[k])]
    # plain skill lists of a phase type → its post list
    sub = blocks(new, ind)
    for b in sub:
        if b["key"] != "phase-types":
            continue
        types, tind = children(b)
        body = []
        for t in types:
            if t["key"] and _plain_list(t):
                items, comments = _list_items(t)
                notes.append(f"phase-types.{t['key']}: plain list → post")
                line = f"{' ' * tind}{t['key']}: {{ pre: [], post: [{', '.join(items)}] }}"
                body += t["pre"] + [line + (f"  # {'; '.join(comments)}" if comments else "")]
            else:
                body += _lines(t)
        b["body"] = body
    new = [l for b in sub for l in _lines(b)]
    core = []
    for k in CORE_KEYS:
        if k in byk:
            core.append(_scalar(byk[k]))
            notes.append(f"moved {k} to STATE.md ## Core Value")
    out, placed = [], False
    for b in top:
        if b["key"] in ("phase-types", "skills") + CORE_KEYS:
            continue
        if b["key"] == "defaults":
            out += b["pre"] + [b["head"]] + new
            placed = True
        else:
            out += _lines(b)
            if b["key"] == "project" and not d:
                out += ["defaults:"] + new
                placed = True
    if not placed:
        out = ["defaults:"] + new + out
    return out, notes, core, None


def put_core_value(state, values):
    """Add the values to STATE.md's `## Core Value` (creating file or section); True if changed."""
    text = state.read_text(encoding="utf-8") if state.is_file() else \
        "# Project State\n## Core Value\n## Constraints\n## Requirements\n## Blockers & Risks\nNone.\n"
    lines = text.split("\n")
    i = next((n for n, l in enumerate(lines) if re.match(r"^##\s+Core Value\s*$", l)), None)
    if i is None:
        at = 1 if lines and lines[0].startswith("# ") else 0
        lines[at:at] = ["## Core Value"]
        i = at
    j = next((n for n in range(i + 1, len(lines)) if lines[n].startswith("#")), len(lines))
    section = "\n".join(lines[i + 1:j])
    add = [v for v in values if v and v not in section]
    if not add:
        return False
    at = max([n + 1 for n in range(i + 1, j) if lines[n].strip()], default=i + 1)
    lines[at:at] = add
    state.write_text("\n".join(lines), encoding="utf-8")
    return True


def archive_done(root, heading, today=None):
    """Move the `[x]`/`[—]` phases of an open milestone verbatim to its archive file; [ids] moved."""
    roadmap = Path(root) / "ROADMAP.md"
    rlines = roadmap.read_text(encoding="utf-8").split("\n")
    hit = [m for m in milestones("\n".join(rlines)) if m[0] == heading]
    if len(hit) != 1:
        return []
    _, s, e, _ = hit[0]
    cfg = settings("\n".join(rlines))[0]
    every = phase_blocks(rlines, s + 1, e)
    first = every[0][0] if every else None
    found = [(a, b, pid) for a, b, pid, st in every if st in DONE and not is_kept(rlines[a], cfg["keep"])]
    if not found:
        return []
    runs = []
    for k, (a, b, pid) in enumerate(found):
        if runs and all(not l.strip() for l in rlines[found[k - 1][1]:a]):
            runs[-1][1] = pid
        else:
            runs.append([pid, pid])
    spans = [f"Phase {a}" if a == b else f"Phase {a} – Phase {b}" for a, b in runs]
    prior = [(n, STUB.match(rlines[n])) for n in range(s + 1, e) if STUB.match(rlines[n])]
    rel, err = archive_rel(root, "\n".join(rlines), heading, prior, cfg, linked(root, rlines, s + 1, e, heading))
    if err:
        print(f"align: {err}; nothing written")
        return None
    count = len(found) + sum(int(m.group(1)) for _, m in prior)
    span = ", ".join([m.group(2) for _, m in prior] + spans)
    stub = f"Done: {count} phase{'s' if count != 1 else ''} ({span}) — details in `{rel}`"
    target = Path(root) / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    old = target.read_text(encoding="utf-8") if target.is_file() else ""
    date = (today or datetime.date.today()).isoformat()
    part = f"# {heading} — done phases, archived {date}\n\n" + "\n".join(
        "\n".join(rlines[a:b]) for a, b, _ in found) + "\n"
    target.write_text((old + "\n" if old else "") + part, encoding="utf-8")
    drop = {n for a, b, _ in found for n in range(a, b)} | {n for n, _ in prior}
    at = prior[0][0] if prior else first
    out = []
    for n, l in enumerate(rlines):
        if n == at:
            out.append(stub)
        if n not in drop:
            out.append(l)
    roadmap.write_text(re.sub(r"\n{3,}", "\n\n", "\n".join(out)), encoding="utf-8")
    print(f"archive: {heading} — {len(found)} done phases → {rel}")
    return [pid for _, _, pid in found]


def align_head(text, project, archived):
    fm, body = split_fm(text)
    lines = body.split("\n")
    i = next((n for n, l in enumerate(lines) if l.strip()), len(lines))
    notes = []
    h1 = f"# {project} — Roadmap" if project else None
    if i < len(lines) and lines[i].startswith("# "):
        if h1 and re.fullmatch(r"#\s+roadmap\s*", lines[i], re.I):  # a fuller heading stays
            notes.append(f"head: '{lines[i]}' → '{h1}'")
            lines[i] = h1
        at = i + 1
    elif h1:
        notes.append(f"head: added '{h1}'")
        lines[i:i] = [h1, ""]
        at = i + 1
    else:
        at = i
    end = next((n for n in range(at, len(lines)) if lines[n].startswith("## ")), len(lines))
    if archived and not any("roadmap-archive" in l for l in lines[:end]):
        lines[at:at] = ["Archive: finished milestones and phases, verbatim, in `docs/roadmap-archive/`."]
        notes.append("head: added the Archive line")
    head = "---\n" + "\n".join(fm) + "\n---\n" if fm is not None else ""
    return head + "\n".join(lines), notes


def align(root, dry_run=False, today=None):
    root = Path(root)
    orig = (root / "ROADMAP.md").read_text(encoding="utf-8")
    fm, body = split_fm(orig)
    new_fm, notes, core, err = align_frontmatter(fm)
    err = err or archive_settings(fm)[1]
    if err:
        print(f"align: {err} — merge by hand, then rerun; nothing written")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for rel in ("STATE.md", "docs/roadmap-archive"):
            src = root / rel
            if src.is_dir():
                shutil.copytree(src, tmp / rel)
            elif src.is_file():
                shutil.copy2(src, tmp / rel)
        text = "---\n" + "\n".join(new_fm) + "\n---\n" + body.lstrip("\n")
        (tmp / "ROADMAP.md").write_text(text, encoding="utf-8")
        if core:
            put_core_value(tmp / "STATE.md", core)
        before = words(text)
        if words(text) > ROADMAP_LIMIT:
            for heading, _, _, ps in milestones(text):
                if all(st in DONE for _, st in ps) and archive(tmp, heading, today=today) == 2:
                    print(f"align: archive stopped at {heading} (reason above); nothing written")
                    return 2
            text = (tmp / "ROADMAP.md").read_text(encoding="utf-8")
        if words(text) > ROADMAP_LIMIT:
            for heading, _, _, ps in milestones(text):
                if archive_done(tmp, heading, today=today) is None:
                    return 2
            text = (tmp / "ROADMAP.md").read_text(encoding="utf-8")
        project = next((_value(l) for l in new_fm if l.startswith("project:")), "")
        arch = tmp / "docs/roadmap-archive"
        text, hnotes = align_head(text, project, arch.is_dir() and any(arch.iterdir()))
        notes += hnotes
        (tmp / "ROADMAP.md").write_text(text, encoding="utf-8")
        # every original body line: unchanged here or verbatim in the archive
        # compared without trailing blanks: `archive` trims the file's end
        new_lines = {l.rstrip() for l in text.split("\n")}
        arch_lines = set()
        for f in arch.rglob("*.md") if arch.is_dir() else ():
            arch_lines |= {l.rstrip() for l in f.read_text(encoding="utf-8").split("\n")}
        first = next((l.rstrip() for l in body.split("\n") if l.strip()), None)
        lost, opened, moved = [], 0, 0
        for l in (l.rstrip() for l in body.split("\n")):
            m = PHASE.match(l)
            if m and m.group(1) not in DONE:
                opened += 1
                if l not in new_lines:
                    lost.append(l)
                continue
            if not l.strip() or l in new_lines or STUB.match(l) or (l == first and re.fullmatch(r"#\s+roadmap", l, re.I)):
                continue
            if l in arch_lines:
                moved += 1 if m else 0
                continue
            lost.append(l)
        if lost:
            print(f"align: {len(lost)} lines would be lost, e.g. '{lost[0][:80]}' — nothing written")
            return 2
        for n in notes:
            print(n)
        st = tmp / "STATE.md"
        if st.is_file() and words(st.read_text(encoding="utf-8")) > STATE_LIMIT:
            print(f"left: STATE.md has {words(st.read_text(encoding='utf-8'))} words (limit {STATE_LIMIT}) — align "
                  "leaves it alone: state-check.py migrate --dry-run, then migrate; still over → move its largest "
                  "finished sections verbatim to docs/roadmap-archive/ (`check` names them)")
        if words(text) > ROADMAP_LIMIT:
            lines = text.split("\n")
            big = sorted(((words("\n".join(lines[s:e])), lines[s].strip()) for s, e in sections(lines, 2)),
                         reverse=True)[:3]
            print(f"left: ROADMAP.md still has {words(text)} words (limit {ROADMAP_LIMIT}); largest: "
                  + "; ".join(f"{h} ({n})" for n, h in big) + " — move finished prose by hand, verbatim")
        changed = []
        for f in [tmp / "ROADMAP.md", tmp / "STATE.md"] + (sorted(arch.rglob("*.md")) if arch.is_dir() else []):
            if not f.is_file():
                continue
            rel = f.relative_to(tmp)
            dst = root / rel
            if not dst.is_file() or dst.read_text(encoding="utf-8") != f.read_text(encoding="utf-8"):
                changed.append((f, dst))
        if not changed:
            print("align: nothing to change")
            return 0
        print(f"phases: {opened} open unchanged, {moved} done archived verbatim")
        print(f"align: ROADMAP.md {before} → {words(text)} words; "
              + ", ".join(str(d.relative_to(root)) for _, d in changed)
              + (" — dry run, nothing written" if dry_run else ""))
        if not dry_run:
            for f, dst in changed:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst)
        if any(ARCHIVE_DIR in str(d) for _, d in changed):
            say_guards(root)
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--root", default=".")
    c.add_argument("--main")
    c.add_argument("--branch")
    a_ = sub.add_parser("archive")
    a_.add_argument("milestone")
    a_.add_argument("--root", default=".")
    a_.add_argument("--dry-run", action="store_true")
    m_ = sub.add_parser("migrate")
    m_.add_argument("--root", default=".")
    m_.add_argument("--dry-run", action="store_true")
    m_.add_argument("--branch")
    al = sub.add_parser("align")
    al.add_argument("--root", default=".")
    al.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if not (Path(a.root) / "ROADMAP.md").is_file():
        print(f"no ROADMAP.md in {a.root}", file=sys.stderr)
        return 2
    if a.cmd == "archive":
        return archive(a.root, a.milestone, a.dry_run)
    if a.cmd == "align":
        return align(a.root, a.dry_run)
    if a.cmd == "migrate":
        return migrate(a.root, a.dry_run, branch=a.branch)
    found = check(a.root, a.main, a.branch)
    for line in found:
        print(line)
    if not found:
        print("state-check: ok")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

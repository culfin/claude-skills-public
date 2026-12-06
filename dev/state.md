# State — the phase file and the shared STATE.md

A phase has exactly one branch at a time; its branch is
`phase-<N>-<slug>`; consecutive phases of a run may share branch and worktree. **Its file
`.dev/phase-<N>.md`** lies next to ROADMAP.md (`<N>` verbatim: 3, 6a, 4.1): created at the claim,
committed with the phase (never git-ignored), deleted at completion, written only by the claiming
branch.

## Phase file

```markdown
Branch: phase-6-filters
## Position
Gate, first open item "Spec checker" — next: dispatch the review wave (YYYY-MM-DD)
Phase base: 8e01b7d
Acceptance criteria:
- [ ] Filter by status and date range; empty result shows the empty state
- [ ] Filters survive a reload
Criteria complete.

## Quality Gate — Phase 6: Filters
<!-- checklist per gate.md, "Gate Checklist" -->

## CI
- 3f9c2a1

## Handoff
Stopped YYYY-MM-DD: gate Step D, build red in src/filter.ts (cause found, no fix dispatched yet)
Next: Step B fix dispatch with the build error, then Step D again

## Traps
- Phase 7 reuses `parseRange()` in src/filter.ts:12; no second date parser
```

- **Branch:** line 1, the only line a takeover replaces.
- **Position:** one line — step, next action, date; written only at a halt, pause or hand-off (between
  them commits, ledger and Gate Checklist carry it). Progress is counted from ROADMAP.md, never stored.
- **Phase base:** `git rev-parse HEAD` at the claim, kept on a takeover; the gate diffs against it. A `[!]` claimed after its merge: base and `Phase head:` per `state-old-format.md`, "Migration".
- **Domain model:** core-rule phases only (`SKILL.md` 4a): `Current:` how the code implements the rule today, with `file:line`; `Intended:` the rule after the phase in the owner's words, including what happens to existing and manually entered data; `Confirmed: <who>, <date>`; the spec quotes it, the Spec checker reads it.
- **Acceptance criteria:** the draft of a small phase, the requirement the Spec checker and E2E read; the last line `Criteria complete.` marks it finished (`SKILL.md`, Resume logic).
- **Quality Gate:** read by `check-evidence.py check` without a file argument.
- **CI:** `- <sha>` per gate commit, never a status: that stays untracked in
  `$(git rev-parse --git-common-dir)/dev-ci/<sha>` (`ci.md`).
- **Handoff:** written at pause and interruption, at most 8 lines — where it stopped, Next, Open,
  Traps. Approvals are only those recorded in the phase file or ROADMAP.md.
- **Traps:** what a later phase must know (findings: the register, below). An older `## Minor (deferred)` stays valid, carried like `## Traps`.
- **`## UI review — approved findings`:** `/dev ui` during the phase appends the approved IDs
  (`- UI-1`, details in `UI-REVIEW.md`). Each ID is fixed to its criterion in `UI-REVIEW.md`
  in 4c, or before the gate goes on if the phase is `[!]` (a code change: touched gate checks
  reopen). An ID leaves once `UI-REVIEW.md` says `fixed` or `not fixed: <reason>`; the phase does not
  become `[x]` while one is listed.

## Gate records — `docs/gates/`

Permanent, one path per record (Milestone End and Pre-Release Review read them):

- `docs/gates/phase-<N>.md` — `## Gate summary — Phase N: <Name>` (`gate.md`); from completion on
  also its `## CI` SHAs (a later CI repair opens its checklist here) and `## Traps`.
- `docs/quality/register.jsonl` — the project's quality register, and `questions.jsonl` the owner's
  open questions; only via `scripts/quality-register.py` (format: its `--help`).
- `docs/gates/check-<YYYY-MM-DD>-<branch slug>.md` — the Check summary of `/dev check` (`dev-check.md`).

## STATE.md — shared

Only what every phase shares. The one status line a phase writes here is `Milestone End pending:`; a change its own requirement asks for is content, in the gate's diff and reviewed like code:

```markdown
# <Project name> — Project State
## Core Value
## Constraints
## Requirements
## Blockers & Risks
Milestone End pending: <milestone name>
```

- **Core Value, Constraints:** fixed after init unless the user changes them. **Blockers & Risks:**
  append new, remove resolved.
- **`Milestone End pending:`** one line per closed milestone, set by the completion that closes it; its Milestone End removes only that line.
- **Size:** ≤ ~3000 words (`state-check.py`); history goes to commits, `docs/gates/`, `docs/roadmap-archive/`.

**Decisions** live in ROADMAP.md, one indented line under the phase line, for every session:
`  - Decisions: <answers> (<YYYY-MM-DD>)` — written only under unclaimed phases and the own, never
under another session's claim. It stays after the phase and moves with it.

## Old format (not migrated)

No marker `<prefix>.dev/.gitkeep` on `origin/<main>` → read `state-old-format.md`.

**Not for either file:** plan details, code-level decisions, debug state, velocity metrics.

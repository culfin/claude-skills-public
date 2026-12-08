# /dev next — pick a phase, handle state findings

## Pick a phase

**Triggered by:** `/dev next <N>` (also the brief of a child task). `/dev next <N> on <branch>` (a
child that continues a phase): first `git fetch -q && git switch <branch>`; the claim is then this
branch's. Session Start runs as usual; step 6 then takes Phase N instead of the first open one:

- `[x]`/`[—]` → say so, stop.
- Claimed by another branch → say by whom; AskUserQuestion: leave it (Recommended) or take it over
  (Pre-Phase step 2, "Takeover").
- Builds on a phase not yet `[x]` (its line, a line below it or its `Goal:` names that phase) → say
  so; AskUserQuestion: that phase instead (Recommended), Phase N anyway, stop.
- Otherwise resume or start it as step 8 does. The run ends after Phase N (one status line, no next
  phase).

---

## State findings

Each finding of `state-check.py check` (Session Start, step 1):

- `frontmatter:`, `size:` of ROADMAP.md → offer `/dev init align` (`roadmap-creation.md`) as its own branch and PR, never inside a phase (OpenBot lead: a task).
- `size:` of STATE.md, `handoff:`, `archivable:` → offer archiving (Milestone End, step 5 in `commands.md`) in the bundled round; never rewrite without the user's yes.
- `upstream:` → `git branch --unset-upstream` now, before any push.
- `behind:` first → `git pull --ff-only` (a dirty or diverged tree: say so and stop).
- `migrate:` next, before any other finding → `state-old-format.md`, "Migration".
- `orphan phase file:` → phase done: save (unless already there) and delete as the finding says, in the next commit. Still `[~]`/`[!]`, branch gone: ask the user — take over, or discard (Position, criteria → `## Abandoned` there; delete the file; phase back to `[ ]`, no `@claim:`).
- `phase file missing:` → create it now: `Branch:`, `## Position`, `Phase base:` (parent of the phase's `roadmap: claim` commit). A `[!]` phase left from the old format or gated after its merge: `state-old-format.md`, "Migration".
- `phase file invalid:`, `branch mismatch:` → own claim: correct the `Branch:` line; another branch's claim: ask the user.
- `quality:`, `cause:` → before any feature phase (`/dev next <N>`: before N, then N): add the phase(s) it names
  (`commands.md`, "Quality and cause phases") or move the existing one as the milestone's next `[ ]` phase,
  commit, run it. A feature first only with the owner's verbatim approval, recorded under that feature phase:
  `  - Decisions: feature first: "<owner's words>" <YYYY-MM-DD>` (a card: `feature first: card "<title>" <date>`).
- `orphan handoff:`, `long handoff:` (old format) → `state-old-format.md`.

---

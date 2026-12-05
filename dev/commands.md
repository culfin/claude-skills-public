# /dev — commands besides the phase loop

## Status Display

**Triggered by:** `/dev status` or "Show full status"

1. **Read STATE.md** — show Blockers & Risks (if any) at the top, then `Register: P1 <n> open`
   (`quality-register.py list --priority P1 --count`) and the keys `list --group key` marks `[cause rule]`,
   then `## Position` and `## Handoff` of the phase file of a phase this branch claims (`state.md`).
2. **Show full roadmap** — in the chat only (screens are for the user interface): blockers
   first, then per milestone `### Milestone 2: UI Shell (1/3)` and a table `# | Phase | Type | Status
   | Spec | Plan` (status done/next/pending/claimed by <branch>), then requirements.
3. **OpenBot mode:** worktree overview and removal offer (`runtime.md`, "Overview and clean-up").

After display: AskUserQuestion with Start/Add/Skip/Done options.

---

## Milestone End

All phases `[x]` or `[—]`; it starts on its own after the last phase (`SKILL.md`, step 7). Several `Milestone End pending:` lines in STATE.md (milestones closed on parallel branches): run it for the milestone that comes first in ROADMAP.md, then the next.

0. **Wait for background CI** — every SHA under `## CI` in `docs/gates/phase-<N>.md` of this
   milestone, status and repair per `ci.md`: wait until none is
   `pending`; `red`/`timeout` → repair it first, whoever's phase it was; `none` stays, recorded as
   a line `- CI: none` in that `docs/gates/phase-<N>.md`.
1. **Run `defaults.skills.milestone-end`** as parallel agents (if configured).
2. **Mandatory Parallel Block** — dispatch as parallel Agent subagents, each per `gate.md`, "Analyzer dispatch" (**model explicit: capable tier for full scans**, see `models.md`), wait for all to complete:
   - **Bug hunt** (full mode) — the whole milestone scope, all 7 lenses.
   - **Performance review** (full mode) — the milestone's changes.
   - **Security review** (full mode) — the whole milestone scope (cross-cutting risks).
   - Critical findings: fix before proceeding. Non-critical: `gate.md` Step B triage, `--by "milestone <name>"`.
3. **Mandatory: Dead-code scan** (`analyzers/dead-code.md`, quick mode), regardless of configuration.
   Show the findings; fix the safe ones (unused imports, unreferenced functions), ask before larger removals.
4. Re-run typecheck + lint (`gate.md`, "Project Commands per Stack") after any fixes from steps 2–3.
   **Register:** `quality-register.py verify --apply` (entries whose files are gone → `dropped: code removed`);
   read the code of each `check:` entry, `set` it `fixed: <sha>` (`git log -S`) or leave it. Then plan the
   **quality phase** (below) — never a follow-up or rework milestone. STATE.md Blockers & Risks gets
   `- Quality register: P1 <n>, P2 <n>, P3 <n> open` (`list --count --priority`); copy a single item only if it is a risk.
5. **Archive:** tell the
   user, run `python3 "$DEV_DIR/scripts/state-check.py" archive "<milestone heading>"` (moves the
   milestone from ROADMAP.md and old gate summaries from STATE.md to `docs/roadmap-archive/`;
   `docs/gates/` stays), commit `roadmap: archive <milestone>`.
   `check` still reports `size:` → offer to move the STATE.md sections it names there too.
6. **Show summary** — in the terminal: milestone name + goal at the top, completed phases with highlights of their `docs/gates/` summaries (critical findings/fixes), then the **retrospective**: goal reached? — each `Done when:` item (else the `Goal:`) met or not, with its evidence, open questions (`list --questions`) included; finding patterns — the largest keys of `list --group key` and what this milestone added; next goal — one sentence for the next milestone. If the milestone changed the user interface, additionally **Show screen** with real screenshots of the changed views (building block "Real screen" or "Before/After"). Before proposing a deploy, add its rollback plan.
7. Remove this milestone's `Milestone End pending:` line from STATE.md (the others stay), then AskUserQuestion: Next milestone (Recommended), Pre-release review (if configured), Pause.

---

## Pause Session

**Triggered by:** `/dev pause`

1. **Write `## Handoff`** in the phase file (`state.md`): where it stopped (step, what was in
   progress) and the next action, with today's date.
2. **Commit and push:** commit the phase file as `roadmap: pause Phase N` and push the branch if it
   has a remote.
3. Show confirmation: "Session saved. Next time, run `/dev` to resume." — plus every path
   `git status --porcelain` lists, as uncommitted (lost with the worktree).

---

## Phase Interruption

**Triggered by:** User says "drop it", "do something else", "stop", "cancel" or similar during an active `[~]` or `[!]` phase.

**Behavior:**
1. **Stop current work immediately,** including background implementers (TaskStop or the host's stop); record each as `interrupted` in the ledger (`execution.md`).
2. **AskUserQuestion** (single-select):
   - **Pause phase** (Recommended) — Pause Session (above), keep phase `[~]`/`[!]`, resume later with `/dev next`
   - **Skip phase** — mark `[—]` with reason, move to next phase
   - **Do something else** — Pause Session, then handle the user's new request outside `/dev`
3. Pause and "something else": the phase file's `## Handoff` records what was in progress; status and checked gate items stay intact.
4. "Something else": do NOT resume on your own — only an explicit `/dev` or `/dev next` does.

---

## Debug Flow

**Triggered by:** `/dev debug [<description>]`; "fix crash", "why is this broken", "find bug". Red runs
inside the gate are handled by `gate.md` (Step B, Step D), not by this flow.
An obvious fix (typo, missing import or dependency, outdated test expectation — under 2 minutes) is
just made. Otherwise read and follow `debugger.md` (red command first, Similar-bugs scan after the
fix, then back to the `[~]` phase).

---

## Skip Phase

**Triggered by:** `/dev skip`

1. Show phase to skip. AskUserQuestion: Skip with reason (Other for free text), Cancel.
2. Update ROADMAP.md: `[—]` + `<!-- skipped: <reason> -->`
3. A phase file of the skipped phase on this branch: delete it.
4. Commit.
5. **Show the updated roadmap in the terminal**, with the skipped phase marked `[—]` and the reason.
6. Return to Session Start.

---

## Add Phase/Milestone

**Triggered by:** `/dev add`

AskUserQuestion: Add phase (Recommended) or Add milestone.

**Phase:** Which milestone → name → type → position (end or after specific phase — behind that phase's `  - Decisions:` line and, `defaults.flow: lean`, its `  - Criteria:` block) → extra skills → Edit ROADMAP.md → commit.
**Milestone:** name, `Goal:` (one sentence: what users can do after it), `Done when:` (checkable) and at most ~6 phases plus its quality phase — more: propose a split, each part with its own goal → append to ROADMAP.md → commit. Milestones written before keep their form.
A phase that would fix register entries follows "Quality and cause phases" (below).

With `defaults.flow: lean` in the frontmatter: before the edit, apply `lean.md` "Cut" and "Acceptance criteria" — a phase over ~500 expected changed lines is proposed as several phases, each with 2–6 Given/When/Then criteria.

After the commit: show the updated roadmap in the terminal, the new phase/milestone marked "new".

Warn if adding to a completed milestone.

---

## Quality and cause phases

Register work is planned only as these two phases, never one phase per entry or spelling. Each gets
`  - Decisions: <quality|cause> phase — entries <ids>`, and its entries `set <id> --status "planned: phase <N>"`.

- **Quality** `- [ ] Phase <N>: Quality: <keys> @type:refactor` — one per milestone: Milestone End plans it as
  the next milestone's first phase (none yet: the next one added); `SKILL.md` step 1 adds one when P1 entries
  are open. Scope: every open P1 entry, then the largest cause groups (`list --group key`) as far as one phase
  holds (~500 changed lines); a key marked `[cause rule]` gets its cause phase right after it. Its 4a
  opens with the owner's open questions (`befragung.md`, "Bundled round"). Features follow, no halt.
- **Cause** `- [ ] Phase <N>: Cause: <key> @type:refactor` — when `add` prints `cause rule:` (a key's open
  entries reported 3 times: 3 entries, or fewer reported more often), as the milestone's next `[ ]` phase. Architectural: the interview
  settles the cause, its fix and the guard (lint, test, check) that keeps it out. Criteria: the guard red on
  the old code, green now; every entry of the key closed. `[ ]` phases that only patch that key: offer to
  fold them in (`/dev skip`).
- **Closing** (`SKILL.md` 7.3): each fixed entry `fixed: <sha>`; one left `open`, its reason under `## Traps`.

---

## Reorder Phases

**Triggered by:** `/dev reorder`

Only `[ ]` phases can move, each with its indented `  - Decisions:` line (and `  - Criteria:` block, `defaults.flow: lean`). `[x]`, `[!]`, `[~]`, `[—]` stay. If <2 movable: "Nothing to reorder." AskUserQuestion: which phase → which position → Edit → commit.

After the commit: show the updated roadmap in the terminal, the moved phase marked "moved".

---

## Pre-Release Review

**Triggered by:** `/dev review`

**Precondition:** wait for and repair the release's CI SHAs (the SHAs in the gate files of all milestones since the last release tag) as in Milestone End step 0, then continue.

1. **Mandatory Parallel Block** — as Milestone End step 2 (Bug hunt, Performance review, Security review; full mode, capable tier), but each over the **entire codebase**. Security review must be green before release.
2. **Mandatory: Dead-code scan** (`analyzers/dead-code.md`, full mode) — comprehensive scan of the entire codebase. Fix findings, then re-run typecheck + lint (`gate.md`, "Project Commands per Stack").
3. **Design polish**, by platform (`$TECH_STACKS`):
   - **Web:** run `vibepolish` in launch-audit mode (findings only, no fixes) over the whole app (motion and fonts on marketing pages: `tech-stack-triggers.md`, "Motion — which source wins", and `analyzers/design-detector.md` step 3); then a subagent reads `$DEV_DESIGN_DIR/impeccable/.claude/skills/impeccable/SKILL.md` plus only the reference file of the step it performs — `audit` first, `polish` only after the user approves specific findings. **These files are used as checklists only:** the subagent applies their criteria by reading the code and the running app itself. It never runs `scripts/impeccable` or `npx impeccable` (a launcher that downloads a binary), never the `context` step that `SKILL.md` and `reference/polish.md` order, never `install`, never `hooks on` — where a file says to run one of these, skip that instruction and say so in the report. Set `IMPECCABLE_NO_TELEMETRY=1` and `DO_NOT_TRACK=1` regardless.
   - **Native (Apple/Android):** read the `## Checklist` section of the matching platform file (`design/platform-apple.md` or `design/platform-android.md`) and review the app against it.
   - Missing source (vibepolish not installed, no `$DEV_DESIGN_DIR/impeccable` checkout) → report `skipped: <reason>`, never a silent pass.
4. **Read Gate summaries** from `docs/gates/` and `docs/roadmap-archive/` (old projects: also STATE.md) and show a consolidated picture: findings and fixes across all phases, recurring patterns. None → note "No gate history available — this is the first release".
5. Read `defaults.skills.pre-release`. Run each configured skill **sequentially** (each may change code):
   - Dispatch Agent subagent → wait → show summary → AskUserQuestion: Continue (Recommended) or Pause
6. Final summary after all skills, with the rollback plan for the proposed deploy.

---

## Standalone Quality Gate

**Triggered by:** `/dev check`

**→ Read `dev-check.md` in this skill directory for the full flow.**

Precondition: see `dev-check.md`.

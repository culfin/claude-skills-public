# /dev — commands besides the phase loop

## Status Display (`/dev status`, "Show full status")

1. **Read STATE.md** — show Blockers & Risks (if any) at the top, then `Register: P1 <n> open`
   (`quality-register.py list --priority P1 --count`) and the keys `list --group key` marks `[cause rule]`,
   then `## Position` and `## Handoff` of the phase file of a phase this branch claims (`state.md`).
2. **Show full roadmap** — chat only: per milestone `### Milestone 2: UI Shell (1/3)` and a table `# | Phase | Type | Status
   | Spec | Plan` (status done/next/pending/claimed by <branch>), then requirements and the line of `deps-status.py`
   (repeat it, `not checked` too; change nothing; it fails → say so).
3. **OpenBot mode:** `openbot-lead.md` (register, worktree "Overview and clean-up").

After display: "Open questions" (below); none → AskUserQuestion with Start/Add/Skip/Done options.

## Open questions (`/dev questions [<ids>]`)

The owner's questions the gates stored in `docs/quality/questions.jsonl`. Asked without being told to: on `/dev status` and its wordings ("what
next?", "what is open?"), in a `Quality:` phase's 4a, at Milestone End. OpenBot lead: `openbot-lead.md`, "Open questions".

1. **List:** `quality-register.py list --questions` in this checkout; none → one line, done.
2. **Check each** against the current code (`git fetch -q`, `origin/<main>`): the code at its location, `Decisions:` lines, ADRs. Already decided, done or
   answerable there → not asked: one line with the source, `set <id> --status "answered: <source>"` (moot: `"dropped: <reason>"`).
3. **Complete** each `incomplete` one: `set <id> --kind … --text … --background … --option … --why …`, read from the code.
4. **`ui` ones:** build the Visual Companion page and click through it first (`runtime.md`, "Asking for the user"); several
   questions about one view share a page.
5. **Ask** with AskUserQuestion, P1 first, at most 4 per card, the next card after the answers: place and background,
   the question, each option with its effect, the recommended one first with its reason; `ui`: the page's link. No
   question as chat text or table. Those ready now go first, the others follow. "Later" leaves it open.
6. **Record** each answer, verbatim with date, on the `Decisions:` line of the phase it changes (none: offer `/dev add`);
   `set <id> --status "answered: <phase N or owner YYYY-MM-DD>: <answer>"`; commit `roadmap: owner answers`.

**Child task** (brief `/dev questions <ids>`, with answers if the lead has some): record those, then 2–4, commit, push; ask with up to
4 `QUESTION` lines in one report, the stored id in each (`ui`: with `URL:`), then 6, then the next ones; each recorded or "later" → PR, `DONE`.

## Milestone End

All phases `[x]` or `[—]` (`SKILL.md`, step 7). Several `Milestone End pending:` lines in STATE.md (parallel branches): run it for the first milestone in ROADMAP.md, then the next.

0. **Wait for background CI** — every SHA under `## CI` in `docs/gates/phase-<N>.md` of this
   milestone (`ci.md`): wait until none is `pending`; `red`/`timeout` → repair it first, whoever's
   phase it was; `none` stays as `- CI: none`.
1. **Run `defaults.skills.milestone-end`** as parallel agents (if configured).
2. **Mandatory Parallel Block** — parallel Agent subagents, each per `gate.md`, "Analyzer dispatch" (model: `models.md`), wait for all to complete:
   - **Bug hunt** (full mode) — the whole milestone scope, all 7 lenses.
   - **Performance review** (full mode) — the milestone's changes.
   - **Security review** (full mode) — the whole milestone scope (cross-cutting risks).
   - Critical findings: fix before proceeding. Non-critical: `gate.md` Step B triage, `--by "milestone <name>"`.
3. **Mandatory: Dead-code scan** (`analyzers/dead-code.md`, quick mode), regardless of configuration.
   Show the findings; fix the safe ones, ask before larger removals.
4. Re-run typecheck + lint (`gate.md`, "Project Commands per Stack") after any fixes from steps 2–3.
   **Register:** `quality-register.py verify --apply` (entries whose files are gone → `dropped: code removed`);
   read the code of each `check:` entry, `set` it `fixed: <sha>` (`git log -S`) or leave it. Then plan the
   **quality phase** (below) — never a follow-up or rework milestone. STATE.md Blockers & Risks gets
   `- Quality register: P1 <n>, P2 <n>, P3 <n> open` (`list --count --priority`); copy a single item only if it is a risk.
5. **Archive:** tell the
   user, run `python3 "$DEV_DIR/scripts/state-check.py" archive "<milestone heading>"` (moves the
   milestone and old gate summaries from STATE.md to `docs/roadmap-archive/`; `docs/gates/` stays;
   `defaults.archive` applies, `roadmap-creation.md` Align step 2); run the
   `guards:` it names, green → commit `roadmap: archive <milestone>`.
   `check` still reports `size:` → offer to move the STATE.md sections it names there too.
6. **Show summary** — in the chat: milestone name + goal at the top, completed phases with highlights of their `docs/gates/` summaries (critical findings/fixes), then the **retrospective**: goal reached? — each `Done when:` item (else the `Goal:`) met or not, with evidence, open questions (`list --questions`) included; finding patterns — the largest keys of `list --group key` and what this milestone added; next goal — one sentence for the next milestone. The milestone changed the user interface → also **Show screen** with real screenshots of the changed views (building block "Real screen" or "Before/After"). Then the line of `deps-status.py`. Before proposing a deploy, add its rollback plan.
7. Remove this milestone's `Milestone End pending:` line from STATE.md, then "Open questions" (above), then AskUserQuestion: Next milestone (Recommended), Pre-release review (if configured), Pause.

## Pause Session (`/dev pause`)

1. **Write `## Handoff`** in the phase file (`state.md`), with today's date.
2. **Commit and push:** commit the phase file as `roadmap: pause Phase N` and push the branch if it
   has a remote.
3. Show "Session saved. Next time, run `/dev` to resume." plus every path
   `git status --porcelain` lists, as uncommitted (lost with the worktree).

## Phase Interruption

On "drop it", "do something else", "stop", "cancel" or similar during an active `[~]` or `[!]` phase.

1. **Stop current work,** including background implementers (TaskStop or the host's stop); record each as `interrupted` in the ledger (`execution.md`).
2. **AskUserQuestion** (single-select):
   - **Pause phase** (Recommended) — Pause Session (above), keep phase `[~]`/`[!]`, resume later with `/dev next`
   - **Skip phase** — mark `[—]` with reason, move to next phase
   - **Do something else** — Pause Session, then handle the user's new request outside `/dev`
3. Both keep the phase status and checked gate items.
4. "Something else": do NOT resume on your own — only an explicit `/dev` or `/dev next` does.

## Debug Flow

On `/dev debug [<description>]`; "fix crash", "why is this broken", "find bug". Red runs inside the gate: `gate.md` (Step B, Step D), not this flow.
Outside a `[~]`/`[!]` phase of this branch, an obvious fix (typo, missing import or dependency, outdated test
expectation — under 2 minutes) is made, else read and follow `debugger.md`. Inside one the main session writes
no product code: the obvious fix goes to a fix dispatch (`[~]`: implementer, `execution.md`; `[!]`: `gate.md`
Step B), the debugger flow to one subagent with `debugger.md` as its brief; then back to the phase.

## Skip Phase (`/dev skip`)

1. Show phase to skip. AskUserQuestion: Skip with reason (Other for free text), Cancel.
2. Update ROADMAP.md: `[—]` + `<!-- skipped: <reason> -->`
3. A phase file of the skipped phase on this branch: delete it.
4. Commit.
5. **Show the updated roadmap in the chat**, the skipped phase marked `[—]`.
6. Return to Session Start.

## Add Phase/Milestone (`/dev add`)

AskUserQuestion: Add phase (Recommended) or Add milestone.

**Phase:** Which milestone → name → type → position (end or after specific phase — behind that phase's `  - Decisions:` line and, `defaults.flow: lean`, its `  - Criteria:` block) → extra skills → Edit ROADMAP.md → commit.
**Milestone:** name, `Goal:` (one sentence: what users can do after it), `Done when:` (checkable) and at most ~6 phases plus its quality phase — more: propose a split, each part with its own goal → append to ROADMAP.md → commit. Milestones written before keep their form.
A phase that would fix register entries follows "Quality and cause phases" (below).

With `defaults.flow: lean`: before the edit, apply `lean.md` "Cut" and "Acceptance criteria".

After the commit: show the roadmap in the chat, the new entry marked "new".

Warn if adding to a completed milestone.

## Quality and cause phases

Register work is planned only as these two phases, never one phase per entry or spelling; a part the owner cuts off (several parts, or one entry on its own) stays `Phase <N>.<k>: Quality: …`. Each gets
`  - Decisions: <quality|cause> phase — entries <ids>`, and its entries `set <id> --status "planned: phase <N>"`.

- **Quality** `- [ ] Phase <N>: Quality: <keys> @type:refactor` — one per milestone: Milestone End plans it as
  the next milestone's first phase (none yet: the next one added); `state-check.py check` reports `quality:` while P1
  entries are open and no phase plans them (`next.md`). Scope: every open P1 entry, then the largest cause groups (`list --group key`) as far as one phase
  holds (~500 changed lines); a key marked `[cause rule]` gets its cause phase right after it. Its 4a
  opens with the owner's open questions (`befragung.md`, "Bundled round"). Features follow, no halt.
- **Cause** `- [ ] Phase <N>: Cause: <key> @type:refactor` — when `add` prints `cause rule:` (a key's open
  entries reported 3 times: 3 entries, or fewer reported more often), as the milestone's next `[ ]` phase (`check`: `cause:`). Architectural: the interview
  settles the cause, its fix and the guard (lint, test, check) that keeps it out. Criteria: the guard red on
  the old code, green now; every entry of the key closed. `[ ]` phases that only patch that key: offer to
  fold them in (`/dev skip`).
- **Criteria** (4a): one per entry of `quality-register.py list --planned <N>` — the register is the source,
  not the `Decisions:` line or a brief.
- **Closing** (`SKILL.md` 7.3): each entry of `list --planned <N>` fixed → `fixed: <sha>`; one left `open`, its reason under `## Traps`.

## Reorder Phases (`/dev reorder`)

Only `[ ]` phases can move, each with its indented `  - Decisions:` line (and `  - Criteria:` block, `defaults.flow: lean`). If <2 movable: "Nothing to reorder." AskUserQuestion: which phase → which position → Edit → commit.

After the commit: show the roadmap in the chat, the moved phase marked "moved".

## Pre-Release Review (`/dev review`)

**Precondition:** wait for and repair the CI SHAs in the gate files of all milestones since the last release tag, as in Milestone End step 0.

1. **Mandatory Parallel Block** — as Milestone End step 2 (Security review: critical), but each over the **entire codebase**. Security review must be green before release.
2. **Mandatory: Dead-code scan** (`analyzers/dead-code.md`, full mode, entire codebase). Fix findings, then re-run typecheck + lint (`gate.md`, "Project Commands per Stack").
3. **Design polish**, by platform (`$TECH_STACKS`):
   - **Web:** run `vibepolish` in launch-audit mode (findings only, no fixes) over the whole app (motion and fonts on marketing pages: `tech-stack-triggers.md`, "Motion — which source wins", and `analyzers/design-detector.md` step 3); then the design pass (`design/INDEX.md`) over the whole app — uncertain findings (triage: `design/INDEX.md`) only after the user approves them.
   - **Native (Apple/Android):** read the `## Checklist` section of the matching platform file (`design/platform-apple.md` or `design/platform-android.md`) and review the app against it.
   - Missing source (vibepolish not installed, a design source missing under `$DEV_DESIGN_DIR`) → report `skipped: <reason>`, never a silent pass.
4. **Read Gate summaries** from `docs/gates/` and `docs/roadmap-archive/` (old projects: also STATE.md) and show findings and fixes across all phases, recurring patterns. None → note "No gate history available — this is the first release".
5. Read `defaults.skills.pre-release`. Run each configured skill **sequentially** (each may change code):
   - Dispatch Agent subagent → wait → show summary → AskUserQuestion: Continue (Recommended) or Pause
6. Final summary after all skills, with the rollback plan for the proposed deploy.

## Standalone Quality Gate (`/dev check`)

**→ Read and follow `dev-check.md`** (precondition included).

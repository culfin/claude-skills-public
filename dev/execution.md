# Execution — step 4c

The main session dispatches every implementer and reviewer itself and writes no product code until the gate
commit; inline only per `execution-waves.md` (`Task <n>: built inline — <reason>` first).

## Setup

- **`$SDD`** = `<active superpowers root>/skills/subagent-driven-development`; the active root is the
  `installPath` in `~/.claude/plugins/installed_plugins.json`, elsewhere `DEV_SUPERPOWERS_ROOT`, checked
  once per session with `python3 "$DEV_DIR/scripts/check-superpowers.py" --root <root>` (`blocked` → the
  steps needing it are blocked; `runtime.md`). Its prompts and scripts are used directly, its skill is
  not invoked (`sources.md` O1, O16).
- **Phase branch** = the branch the session is on when the phase starts. Task branches merge into it; nothing else is merged or pushed here.
- **Workspace:** `bash "$SDD/scripts/sdd-workspace" <plan file>` prints the git-ignored directory for
  this phase. Ledger, briefs, reports and review packages live there as files; the chat gets one status line per task (`Task 3: complete, review clean`).
- **UI tasks** (the task creates or changes UI files, `gate.md`, whatever the phase `@type:`): pass the
  `design/INDEX.md` and `stack/INDEX.md` rows marked `4c` whose trigger the task meets (`--triggers --step 4c`,
  `SKILL.md` router). `ux-ui-design` among the available skills → whoever writes the UI code invokes
  `ux-ui-design` first; the dispatch says so, and that generic design skills yield (`tech-stack-triggers.md`).
- **Tests while building:** every implementer dispatch says: run only the tests your change reaches (`gate.md`,
  "Local or CI") — not the full suite before committing; the gate runs it.
- **Before the first dispatch,** scan the plan for tasks that contradict each other or the spec. Rule
  on each (the spec is binding, the plan argues from it) and write `Ruling: <what> — <why>` to the
  ledger; ask the user only if the answer changes what gets built and no reading of the spec decides.

## Small phase (no plan)

Copy the phase's acceptance criteria from its phase file (`state.md`) into
`.superpowers/sdd/phase-<N>-<phase base, 7 chars>.md` and run `sdd-workspace` on it; it is plan and brief. One implementer with `$SDD/implementer-prompt.md`,
in the current tree, then the gate: no task review and no fix loop here — gate Step A is the review.
Build route (no chain: `claude`) → `Route:` under `Phase base:`.
Report statuses: `$SDD/SKILL.md`, "Handle the report".

## Planned phase

Read `execution-waves.md` (ledger, waves, task review, fix loop, merge).

## Scope boundary

Execution ends when every task is complete and merged — no `finishing-a-development-branch`, no PR, no
whole-branch review. Then `SKILL.md`, 4d.

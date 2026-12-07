# Roadmap Creation — Detail

**Triggered by:** `/dev init`

If ROADMAP.md exists: `/dev init align` runs "Align" (below) without asking; `/dev init` asks — Align
(Recommended), Overwrite, Cancel.

### Interactive flow using AskUserQuestion:

**1. Project goal** — free text via Other
**2. Phase types** — multiSelect: UI, Landing (landing pages, marketing — bold design), Backend, Auth, Security, Refactor, Data, Migration, Docs + Other
**3. Milestone count** — adaptive single-select based on project scope:
  - Small (1-3 phases): 1, 2 (Recommended), 3 + Other
  - Medium (4-6 phases): 3, 4 (Recommended), 5 + Other
  - Large (7+ phases): 4, 5, 6+ (Recommended) + Other
**4. Per milestone** — name, `Goal:` in one sentence and `Done when:` (checkable; free text), at most ~6 phases (more → split into milestones, each its own goal; multiSelect from types), per-phase skills (multiSelect, optional). A phase with migrations is `migration`, never `data` or `backend`.
**5. Triggers** — offer the installed skills (the Skill tool's list; `~/.claude/skills/`,
`.claude/skills/`) per trigger point, multiSelect: milestone-start, milestone-end, pre-release, and
pre-/post-phase per type. `/dev` does not search for or install new skills.

**Placement guidance for the user:**
- **Read-only analysis** (reports, audits, stack-specific reviews) → safe as automatic triggers
- **Code-modifying** (refactoring tools, test generators) → better on-demand, not automatic
- **Project-type-dependent** (browser automation: web only, store screenshots: app stores only)

**Recommended defaults** (mark as Recommended in AskUserQuestion):

The gate's checks (`gate.md`) and the mandatory milestone-end and pre-release analyses (`commands.md`) are not configured here; `@gate: full` forces the large tier. List only additional, optional skills:

- Post-phase UI (web): `playwright-cli` (for interactive browser testing beyond E2E)
- Post-phase UI (native): `writing-clearly-and-concisely`

**Frontmatter — the standard for every project** (Codex builds normal phases and gives a second
opinion, full gate; `defaults.gate: slim` only if the user asks for it, `gate-slim.md`):

```yaml
---
project: <name>
defaults:
  second-opinion: codex
  flow: lean
  builder: codex
  phase-types:              # only types with chosen skills
    ui: { pre: [], post: [playwright-cli] }
  skills: { milestone-start: [], milestone-end: [], pre-release: [] }
---
# <name> — Roadmap
```

With `defaults.flow: lean`, plan the phases per `lean.md` "Cut" and "Acceptance criteria" before the preview.

**6. Preview and confirm** — Write and commit (Recommended), Edit first, Start over.

Write ROADMAP.md to project root.

**7. Create STATE.md** — always, alongside ROADMAP.md, with the sections of `state.md`, "STATE.md — shared"
(no `Milestone End pending:` line): Core Value one sentence from the project goal; Constraints from user
input, or empty; Requirements from user input, or "Open — defined in the first milestone"; Blockers & Risks `None.`

**8. Marker** — create the empty file `.dev/.gitkeep` next to ROADMAP.md: the project uses phase
files from the start (`state.md`, "Old format").

Commit ROADMAP.md, STATE.md and `.dev/.gitkeep` together.

## Align — `/dev init align`

Brings an existing project to the standard above, as its own branch and PR; no phase work in it.

1. Run `python3 "$DEV_DIR/scripts/state-check.py" align --dry-run`, then without `--dry-run`. It sets
   the standard keys, removes `gate:`, moves the old layout over (top-level `phase-types:`/`skills:`
   under `defaults:`, a plain skill list → that type's `post:`, `goal:`/`core_value:` → STATE.md
   `## Core Value`), keeps every other key and comment, and fixes the head. Over ~5,000 words it moves
   completed milestones, then done phases, verbatim to `docs/roadmap-archive/`. It never changes a
   phase's state; a line it would lose → exit 2, nothing written.
2. **Guards first:** the dry run's `guards:` names the repo's tests that read ROADMAP.md or the archive.
   Read them before the real run; what they require goes into the frontmatter, never into a hand fix
   after the tool (the next align or milestone end would undo it):
   ```yaml
   defaults:
     archive:
       keep: ['[—]', '-core']     # a phase line containing one of these stays in ROADMAP.md
       prefix: roadmap-erledigt-  # archive file names; without it: the existing files' prefix
   ```
   After the run, run those tests (the project's test command); red → restore ROADMAP.md, STATE.md and the
   archive (`git checkout`, new files deleted), adjust `defaults.archive`, rerun. Commit only green.
3. Exit 2 → merge the named blocks by hand, dropping no setting, and rerun. `left:` → move the
   finished prose it names (old decisions, reports, history) by hand, verbatim, to
   `docs/roadmap-archive/<slug>.md`, a pointer line in its place; open phases stay as they are.
   `left: STATE.md` → `state-old-format.md`, "Migration", as its own commit.
4. `state-check.py check` shows no `frontmatter:` and, unless only open phases are left, no `size:`
   for ROADMAP.md. Commit ROADMAP.md, STATE.md and `docs/roadmap-archive/` as `roadmap: align to the
   /dev standard`, push, open the PR (`runtime.md`; OpenBot task: `DONE` with the PR, the lead merges).

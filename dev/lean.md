# Lean flow

Read only with `defaults.flow: lean` in ROADMAP.md frontmatter.

`defaults.builder: codex|claude` builds a normal phase in 4c (missing → `codex`, any other value → `claude`). Each phase's `@type:` and 4a decide first; sensitive wins over UI:

| Phase | Builds in 4c | Adds |
|---|---|---|
| Sensitive: `@type:` `auth`, `security`, `migration` or `data`, or it touches SQL, server or deploy files, or secrets | Claude implementer, capable tier: `(sensitive: <subject>)` | the gate's Codex items, as with `defaults.second-opinion: codex` |
| UI: `@type:` `ui` or `landing`, or it builds UI (`SKILL.md` 4a) | Claude, `(ui)` in the `description` | step 7: **Show screen** for the owner's acceptance, building block "Before/After" per changed view; a child task adds `Screen: <page path>` and `URL: <link>` (`companion.md`) to its `DONE` |
| Normal: all others | `defaults.builder` | — |

## Cut

When planning phases (`/dev init`, `/dev add`, bundled round over several phases), estimate each
`[ ]` phase's diff (code and tests). Above ~500 changed lines, propose independently mergeable
phases of at most ~500 lines:

- **Vertical:** one user-visible capability, or one self-contained refactor, end to end — not
  "models", then "API", then "UI".
- **Tests pass and `<main>` works after each phase.** Depend only on earlier phases.
- Name each `Phase N.<k> — <capability>` under the original number, with its own `@type:`.
- Only `[ ]` phases are cut.

One `AskUserQuestion`: cut (Recommended, with phase list and sizes) or keep one phase.
Honor and record the choice on the phase's `  - Decisions:` line.

## Acceptance criteria

When planning each new or cut phase, add 2–6 criteria under its `Decisions:` line (or directly
under the phase line if absent). The first cut phase keeps the original `Decisions:` line.
The others get `  - Decisions: see Phase N.1`. Example:

```markdown
- [ ] Phase 4.2 — Column mapping @type:ui
  - Decisions: mapping saved per file layout (2026-01-10)
  - Criteria:
    - Given an uploaded CSV with unknown headers, When the mapping step opens, Then each header has a target field dropdown
```

- One observable outcome per criterion, with its input; no test code or implementation detail.
- Give each needed edge-case or error-path criterion its own line (empty file, duplicate, no access).
- Keep `Criteria:` with its phase and write it only under `[ ]` phases.

In 4a, copy criteria to the phase file as `Acceptance criteria:` checkboxes ending with
`Criteria complete.`. Treat the phase as small unless 4a classifies it architectural. The gate's
Spec checker reads them as usual (`gate.md`). The builder first writes one test named after each criterion.

## One phase, one worker

- **One session builds and gates one phase.** No mid-phase hand-off. Apply the context hint only at phase end, never between 4c tasks.
- **After step 7 the run ends** with "Phase N done — `/clear`, then `/dev next`" (child task:
  report done to the starter, `runtime.md`).

## Builder: Codex

When Codex builds (table above), it, else Kimi (`runtime.md`), replaces the Claude implementer in 4c; this session keeps planning and the gate.

1. Write the brief as for the implementer (`execution.md`: the small phase's
   `.superpowers/sdd/phase-…` file, or the plan) and add the command for the tests the change reaches (`gate.md`, "Local or CI"). The worktree must be clean
   at the phase HEAD.
2. Run in the background (its end wakes you), `--out` under `$TMPDIR`:
   `python3 "$DEV_DIR/scripts/build-chain.py" run --brief <file> --head <HEAD sha> --out <file> --roadmap <path>`
   `--roadmap`: the phase's `<prefix>ROADMAP.md` relative to the worktree root (monorepo:
   `apps/web/ROADMAP.md`); omitted = `ROADMAP.md` at the root.
   Start no other processes in the worktree while it runs: its sweep kills them.
3. **Exit 0:** the changes are uncommitted in the worktree; `--out` holds `files:` (Kimi: and `review-attention:`),
   `ignored-new:`, `ignored-changed:`, `hooks-changed:` and its summary with `open:`. Read the diff and
   `ignored-new:`/`ignored-changed:` before running the tests. Re-run
   the commands under `tests:` once (no `node_modules` in the worktree: install first, as the links are gone): green and a `red-proof:` per new test → no finisher; else the
   Claude implementer finishes only the gaps (open items, red or missing tests) in the same worktree. Inspect
   `hooks-changed:` before committing; commit the phase's paths explicitly. Add `Builder: codex` under `Phase base:` in the phase file only if
   Codex's diff is the bulk of the phase; the Claude implementer wrote a task or more than a few
   lines → no line. Then the gate.
4. **Exit 3** (`route: claude (<reasons>)`) → the usual 4c with the Claude implementer on the same worktree.
   The scripts have reset it to `--head` and undone any Codex commit. With `--keep-partial` Codex's
   partial changes stay uncommitted: then hand the implementer the `--out` file, which lists them.
   No `Builder:` line; Codex edits kept → `Route: codex`. `partial: not touched` (changed `.git` or git config, `codex left processes
   running`, or a failed analysis): nobody builds in that worktree until you have inspected it and those processes are
   gone (`ps`, `lsof +D <worktree>`).
5. **Exit 2**, or a reason naming a dirty worktree, wrong `--head` or `--roadmap`: fix the call.

The script runs Codex under a permission profile: writes only in the worktree, no network, no push;
`.env` files stay the worktree's symlinks, never copied or printed.

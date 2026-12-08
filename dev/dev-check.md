# `/dev check` — Standalone Quality Gate

Outside the phase lifecycle: **the same** gate steps (A–D, tier, evidence, commit, CI) as the phase gate,
with `$CHECK_SCOPE` in place of the phase-changed files; the step definitions are in `gate.md`.

## Procedure

**Precondition:** No active phase.
- If ROADMAP.md exists and contains a phase with `[~]` or `[!]` claimed by the current branch: stop with "Phase N is still active (`[~]`/`[!]`). Use `/dev next` to complete the quality gate of the running phase."
- All phases `[x]` or `[—]`: proceed.
- If no ROADMAP.md: proceed, but write no Check summary file. Check-Commit is still created.

**1. Snapshot scope** — before ANY skill runs, capture changed files:

```bash
git diff --name-only HEAD
git diff --name-only --cached
git ls-files --others --exclude-standard   # new, untracked files
```

Deduplicated, they are `$CHECK_SCOPE`, fixed for the whole run.

**After a merge of `<main>`** (`ci.md`, step 1; the phase is `[x]`): `$CHECK_SCOPE` = the code files the merge
commit changed against both parents (`comm -12 <(git diff --name-only HEAD^1 HEAD | sort) <(git diff
--name-only HEAD^2 HEAD | sort)`), no question; tier `gate-tier.py --base HEAD^1`.

If `$CHECK_SCOPE` is empty: AskUserQuestion — "No changes found since the last commit. Continue anyway?" (Yes / No).
- **Yes**: all scope-dependent steps run in full-codebase mode.
- **No**: stop, no action.

**2. Run the Quality Gate:**

| Step | What | Notes |
|------|------|-------|
| Tier | `gate-tier.py --base HEAD` | Decides small/large for `$CHECK_SCOPE` (uncommitted and untracked changes); full-codebase mode is always large |
| A | Diff review | `analyzers/diff-review.md`, scope `$CHECK_SCOPE` |
| A | Spec checker | Only if the user names a spec; otherwise skipped with the note "no spec" |
| A | Security review | Either tier, when the security trigger matrix matches `$CHECK_SCOPE` |
| A | Tech-Stack, Performance, Accessibility, UX, Polish reviews, Codex | Per the Step A table in `gate.md`, evaluated against `$CHECK_SCOPE` |
| B | Fix + Fix review | Bundled fix of all critical findings, Fix review on the fix diff |
| C | Similar-bugs scan | Only if Step B fixed a defect |
| D | Typecheck + lint + tests, Production Build, E2E Tests | `gate.md`, "Local or CI": full runs in CI, else locally in `heavy run` |
| — | Check summary | Written to `docs/gates/check-<YYYY-MM-DD>-<branch slug>.md` (see below); skipped if no ROADMAP.md |
| — | Evidence check | `check-evidence.py` needs a gate checklist; `/dev check` has none. Instead, every result line in the check summary carries its `@state` (from `check-evidence.py id`), and all must be current before the check commit (review results may keep the wave's state when a current Fix review covers the change since) |
| — | Check-Commit | `chore: dev check [gate-pass]` |
| — | CI | If `.github/workflows/` exists — `ci-watch.sh` on the check commit as in `ci.md`, its SHA under `## CI` in the check file. It waits for the final status and reports it in the post-check summary; `red`/`timeout` → repair as in the gate (own SHA); `none` is reported, not green |

Any step failure stops the run — no Check-Commit is created.

**3. Check summary format** (`docs/gates/check-<YYYY-MM-DD>-<branch slug>.md`, the slug is the branch name with `/` → `-` — `state.md`):

```markdown
## Check summary — YYYY-MM-DD — N files
- Tier: small|large — <first reason>
- Found: <N critical + M notices> (Diff review: X, Spec checker: Y, security: W)
- Fixed: <what was fixed, in one sentence>
- Tests: <Spec checker N gaps, tests red→green verified | no gaps>
- Skipped checks: <none | check — reason>
```

In full-codebase mode `entire codebase` replaces `N files` (here and in step 4). A second check that day on that branch appends to the file. Permanent — never removed.

**4. Post-check summary** — after the check commit, show what ran:

- **≥ 3 findings across all checks:** a findings table in the chat — grouped by category (critical / notice), tools that ran, what was fixed. Runs regardless of whether ROADMAP.md exists.
- **< 3 findings:** chat only, without repeating the check summary — two lines:

```
✓ All checks green — [N critical + M notices fixed]
Scope: N files | Commit: chore: dev check [gate-pass]
```

**5. Post-check action** — AskUserQuestion after the summary:

| ROADMAP.md status | Options |
|-------------------|---------|
| No ROADMAP.md | "Done" |
| Completed (all `[x]`/`[—]`) | "Done" + "Start pre-release review" (`/dev review`) |
| Active (at least one `[ ]` phase) | "Done" + "Start next phase" (`/dev next`) |

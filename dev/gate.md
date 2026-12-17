# Quality Gate

The gate cannot be skipped or configured away.

## Project Commands per Stack

Step D runs typecheck, lint, test and build — **only what the project configures** (no linter or type checker: "not configured"); all that runs must be green.
Order: the CI workflow, `Makefile`/`justfile` targets, package scripts
(`package.json`, `pyproject.toml`, `composer.json`), then the standard command of each tool the
project configures or its stack always has (TypeScript without a typecheck script: `$PM tsc --noEmit`). `$PM` from the lock file: `pnpm-lock.yaml`, `bun.lock(b)`, `yarn.lock`; else `npm`.
Each local Vitest/Playwright run: check its config's `maxWorkers`/`workers`; unset or >4 → `--maxWorkers=4`/`--workers=4`.
Swift and .NET typecheck with the build. No build file (`scripts.build`, `Makefile`, `Cargo.toml`,
`go.mod`, `Package.swift`, `.csproj`) → evidence "no build step".

**Local or CI**: a workflow that runs on the PR branch (`pull_request`, or `push`
without a branch filter) and runs a check → that CI job is its full run. Locally only what the diff
reaches: new and changed test files and the tests of changed modules (`vitest related --run <files>`,
`jest --findRelatedTests <files>`), lint on the changed files,
typecheck where cheap — never the whole suite, lint or build. Evidence `<n> passed; full: CI <job>` (no
test reached: `no related tests; full: CI <job>`), the build `full: CI <job>`; the merge waits for it
green, required check or not. No such job (the PR's CI skips that suite, e.g. E2E only after the merge) → its
full run locally, never `full: CI`, only as `python3 "$DEV_DIR/scripts/machine.py" heavy run <repo>
--holder <branch> --wait-min 60 -- <command>` in the background (`runtime.md`).

---

## Tier

At gate entry, `gate-tier.py` decides the tier:

```bash
python3 "$DEV_DIR/scripts/gate-tier.py" --base <phase base> --type <@type> --tasks <n> [--gate full]
```

`<phase base>` is the phase file's `Phase base:` line, unchanged by a CI repair (none recorded →
the parent of its `roadmap: claim` commit; a `Phase head:` line: `state-old-format.md`). `*.md` files count only towards sensitive paths,
not size. Copy line 1 and its `- …` reason lines into the checklist header. Exit 2: git failed — fix the base ref, never guess a tier. `@gate: full` forces large (`--gate full`).
A sensitive path the script missed → rerun the tier with `--gate full`, name the path in the gate summary; never argue the tier.

## Phase Types

**The diff decides the gate; a type can only add reviewers or raise the tier, never remove one.**
In planning a type only steers 4a.

**Gate additions by type:**

| `@type:` | Adds |
|---|---|
| `migration` | Security review; Diff review checks the rollback path; E2E includes a migration smoke test (migrate up, verify data, migrate down if possible) |
| `backend` | Large tier: Security review; with `postgres` also `pg:design-postgres-tables` when migrations or SQL changed |
| `data` | `pg:design-postgres-tables` with `postgres`, when migrations or SQL changed |
| `auth`, `security`, `data` | Security review in full scope, not phase scope |
| `landing` | Taste pre-flight in either tier |
| `refactor` | Similar-bugs scan also when code moved (Step C) |

The rollback check and smoke test also apply whenever `gate-tier.py` names `DB change:`.

---

## Gate Checklist

```markdown
## Quality Gate — Phase N: <Name>
<!-- tier: small|large — <reasons from gate-tier.py> -->

<!-- Step A, always -->
- [ ] Diff review
- [ ] Spec checker
<!-- Step A, conditional -->
- [ ] Security review
- [ ] Tech-Stack Review: Next.js docs
- [ ] Tech-Stack Review: <stack id>  <!-- one per matching stack except `nextjs` -->
- [ ] Performance review
- [ ] Accessibility review
- [ ] Taste pre-flight
- [ ] UX review
- [ ] Polish review
- [ ] Design check
- [ ] Second opinion: codex diff
<!-- Steps B and C, only when Step B ran -->
- [ ] Fix review
- [ ] Security review — final
- [ ] Similar-bugs scan
- [ ] Second opinion: codex fix
<!-- Step D and closing, always; Build and E2E: not for `@type: docs` with a `*.md`-only diff (Phase Types) -->
- [ ] Typecheck + lint + tests
- [ ] Base run
- [ ] Production Build
- [ ] E2E Tests
- [ ] Gate summary (docs/gates/phase-N.md)
- [ ] Gate commit
```

**Evidence rules:**
- **A checkmark carries its evidence and the state it ran on:**
  `- [x] Typecheck + lint + tests — 0 errors, 412 passed @3f9c2a1b7d04`. Tick it right after the
  check: `python3 "$DEV_DIR/scripts/check-evidence.py" mark "<item>" "<evidence>"`. **Test items name how
  many tests ran,** per suite (`unit 412 passed, e2e 18 passed`), or `no tests configured`.
- A trigger that does not fire → the item is not listed.
- **Skipped is closed, never passed.** Only Taste pre-flight, UX review, Polish review
  and Tech-Stack Review items may be closed as `skipped: <reason>` (no `@…`), when the optional source
  or tool they need is missing (design sources under `$DEV_DESIGN_DIR`, a stack source under
  `$DEV_STACK_DIR` or bundled docs, a skill not installed), and Second
  opinion items without substitute:
  `- [x] Polish review — skipped: vibepolish not installed`. It does not block the phase, never
  counts as "no findings", and is listed under the gate summary's "Skipped checks".
- **Evidence belongs to one state of the code.** After a fix, the Step A review items stay valid
  while a checked `Fix review` carries the current state.
  Typecheck + lint + tests, Base run, Production Build, E2E Tests, Similar-bugs scan, Fix
  review and their Second opinion items are always rerun on the final state. If the scope or the acceptance criteria
  change, rerun the affected reviews.
- **A command whose output was not read has not run.** A pipe (`| tail`, `2>/dev/null`) can
  swallow the exit status; in doubt rerun without it. A Shell runner's verdict counts as read (`runner.md`).

---

## Step A — Review wave

Dispatch every Step A item **in one message** as parallel foreground Agent subagents ("Analyzer
dispatch"); Diff review: Codex first (`runtime.md`). Record the wave's `@state` for Step B. Rows tagged `5c` (`--triggers --step gate`)
belong to this wave, `5g` to E2E.

| Item | Analyzer / source | When |
|---|---|---|
| Diff review | `analyzers/diff-review.md` | always |
| Spec checker | the prompt below | always |
| Security review | `analyzers/security.md` | **either tier**, whenever its trigger matrix in `tech-stack-triggers.md` matches, including a `gate-tier.py` reason `ops files` or `dependency manifest`, or a gate addition by type |
| Tech-Stack Review: `<stack id>` | per `tech-stack-triggers.md` and `stack/INDEX.md`; reports criticals and at most 3 notes (more → first 3) | large tier, matching files changed |
| Performance review | `analyzers/performance.md` | large tier, only on cause (`tech-stack-triggers.md`) |
| Accessibility review | `analyzers/accessibility.md` | UI files changed, **either tier** |
| Taste pre-flight | taste source per `design/INDEX.md` row "4a landing", pre-flight checks only | `@type: landing` |
| UX review | `ux-ui-design` in Review mode on the changed views' screenshots (below) and code, findings only; its severity 4 → critical, the rest notes | UI files changed, **either tier, any `@type:`** |
| Design check | `design/INDEX.md`, "Full design check" (UX review, Taste pre-flight are parts); safe → critical, uncertain → asked now, not `Q` | UI files changed |
| Polish review | `vibepolish`, focused review, audit only (no fixes, no `AUDIT.md`), on the same screenshots and the changed views' direct dependencies; its confirmed Critical → critical, the rest notes | web UI files changed, either tier; native UI: not run, UX review covers it |

**UI files** (web UI files: its first list) are those of the Accessibility review row in `tech-stack-triggers.md`;
the diff decides, not `@type:`. **Screenshots** (UX, Polish review): the running app per `ui-review.md` step 2, each changed view at 390 and 1440 px, plus the longest-label language; not startable → "judged from code".
**The project's axe (or similar) specs** run on the changed views with the screenshots and after each fix round that changes UI files, not only in Step D; violations are Accessibility review findings.

**Analyzer dispatch** (also `/dev check`, Milestone End, `/dev ui`). Never open `analyzers/CONTRACT.md`
or the analyzer file. The
prompt names both by absolute path (`$DEV_DIR/analyzers/…`) for the subagent to read, then gives the
mode (`phase`; `fix` = Step B's fix diff only; `full`), the file list and, for `phase`/`fix`, the diff
as a file, untracked files included (`git ls-files --others --exclude-standard`), the requirement,
`$TECH_STACKS`, the page kind (`landing` or app UI), the settled decisions (the phase's `Decisions:`,
do-not-propose-again ADRs, the threat model; verbatim or by path — a finding against one is FP, in the Design check a question) and its model (`models.md`). Ask for refutation; never hand over why the change is right. Its `Result:` line is the item's evidence; a
finding without file:line, quoted line and failing input is an open question, not a finding. Spec
checker and Second opinion too.

**Codex** — by default (ROADMAP frontmatter `defaults.second-opinion: codex` or unset), on every host, each run
of Diff review or Fix review (not a test-patches-only one) gets its Second opinion item (role `diff`, `fix`; Similar-bugs scan gets
none), run in the background:
`bash "$DEV_DIR/scripts/codex-review.sh" --role <role> --prompt <file> --input <file> --head <HEAD sha> --out <file>`.
`--prompt`: the Claude item's prompt; `--input`: its diff file plus
untracked files the prompt names. Exit 0 → its findings count like any analyzer's, but a critical one
only Codex raised is critical only if it breaks a criterion's or a hard project rule's wording, crashes
or loses data, or is a weak test (Step B); else a note: no question, no round. Evidence: its `Result:` line, `codex`, `@…`. On a Codex host: `runtime.md`. Exit 3 → `skipped: codex failed — <fallback line>`, never a substitute. `codex-hang` → also a report `Warning:` (`runtime.md`). Codex first replaces both; else Claude runs regardless. Codex wrote it (`runtime.md`) → no Second opinion.

**Spec checker** — gets the diff and the requirement (`@spec:`, untagged `D-NN` count as criteria; else the phase file's acceptance
criteria, else the ROADMAP.md phase description; none → item closed as "no spec"). It numbers
the acceptance criteria (C1, C2, …) and returns a verdict table first —
`C1 | met / not met / untested | test name or file:line` — then its findings, each with a quote of the requirement: (a) required but missing or partial, (b) implemented but not
required, (c) implemented but probably wrong, (d) acceptance criterion without a test. (a), (c), (d)
are critical, (b) is a note. For each (d) it writes the test, **sees it red once** (break the
checked code, test red, restore, test green) and returns it as a patch with that evidence.
Dispatch it with `isolation: "worktree"` (an OpenBot task: `runtime.md`, "Subagent worktrees"), the phase HEAD sha and, as a second file, `git diff HEAD` plus untracked files: it
runs `git checkout --detach <sha>`,
then applies only that second file.
Patch saved: `git worktree remove --force <path>`, `git branch -D` its own agent branch only. Simplicity never removes a
requirement: a dropped criterion, error handling, trust-boundary validation, or security or
data-integrity behaviour is critical.

**Effect probe** (Spec checker) — for at most 2 criteria `met` by an
existing test, security- or contract-critical ones first: name that test, break the guarding line in its worktree, run only that test,
restore. Still green → critical, the test cannot fail; no named red
test → invalid, not passed.

**Timeouts.** A subagent running over 15 minutes: cancel, restart once.
Still no report → item open with "timeout", phase `[!]`, Step D may go on. Only an independent
substitute counts (same analyzer in another subagent, or an equivalent tool), never the implementer.

## Step B — Fix

- **Only (d) findings with their proven patches:** apply them (`git apply`), run those tests, commit, tick `Fix review — test patches only` with that run; no fix dispatch or other review.
- **First triage every non-critical finding** (ledger `minor` lines too; a `parked` defect is critical): `F` a defect users meet
  (wrong result, broken page or URL, wrong display, crash, barrier); `R-reachable` a security, data,
  calculation or noticeable performance risk on a real path, `R-latent` only in theory or behind another
  guard; `W` maintainability (`W-test` a test gap outside the phase's own tests); `S` style; `FP` a misreading or against a decision,
  ADR or the threat model; `Q` for the owner. **`F` in a changed file or against a criterion is critical.**
  **So is a weak test in a file the phase diff changes** (cannot fail, green on the phase base, too loose,
  a mock or copy instead of the real path, a guard that misses cases — a guard test globs its files and reports a
  planted `self-test` violation): it joins this gate's fix dispatch; `add` refuses it.
  FP → `Not findings:` with reason and reference (also a guard's gap that takes deliberate hiding by the project's own developers); Q → `add --class Q --priority <P1–P3>
  --kind <ui|fact> --background --option "<label>: <effect>" --why`, ready to ask (`--help`), no halt now, and `Questions:`.
  The rest, one entry per cause however small: `python3 "$DEV_DIR/scripts/quality-register.py" add --class
  <c> --key <area-mechanism> --at <file:line>… --by "phase <N>" --source <analyzer> --text "<finding>"`
  (S: `--guard <check>` if one could enforce it); it counts repeats; `cause rule:` → the cause phase
  (`commands.md`, "Quality and cause phases"). Hand-overs → `## Traps`.
- **All critical findings go to one foreground fix dispatch** (model per `models.md`; attempts 1 and 2 of a
  non-sensitive finding: `build-chain.py --attempt <1/2>` first) with the Spec checker's test patches; it follows `receiving-code-review`.
  Its prompt ends: "Reply with only: per finding `F<n>: fixed|open — <file:lines> — <change>; test <name> red→green`; `COMMIT: <sha> <subject>` or `COMMIT: none — <reason>`; `VERIFIED: <command>: <pass>/<total>`; `CONCERNS: <one line each>` or `CONCERNS: none`."
  Never the main session's own edits, not even one line (`hooks/lead-edit-check.py` denies them).
  Lowering the floor (skipping a test, loosening a check) is not a fix. An unclear cause (finding or red run): the fix agent follows `superpowers:systematic-debugging`.
- **Fix review** — rerun only the analyses that had a critical finding or whose area the fix touches, with the
  requirement (a weakened criterion is critical), each only on the diff since the `@state` it last reviewed (unclear: the wave's),
  untracked files included: `git diff <that @state> $(python3 "$DEV_DIR/scripts/check-evidence.py" id)`.
  Each open finding goes into one prompt to confirm closed; the Spec checker judges only their criteria and those the diff
  touches; its other verdicts stand. Add `- [ ] Fix review` (and
  `- [ ] Similar-bugs scan` if a defect was fixed) now; tick Fix review with the merged result.
  Its Security rerun: capable, sensitive too (`Security review (round <k>, capable: <subject>)`), new findings critical.
  Sensitive: `Security review — final` (critical) once, after the last round, on the whole phase diff; never repeated.
- A Fix review with a new critical finding (by its triage too) starts the next round k (fix dispatches run + 1). In a
  fixed finding's area it is that finding's next attempt (`models.md` tier). A red run always blocks.
- **Rounds run until nothing critical is open: no limit, halt or question about going on.** None of it goes to the
  register, however late or small. Two analyses, or finder and fixer, disagree → the requirement's wording decides,
  else ask the user (once per run).
- **New approach, not another patch:** a finding or its fix's regression still open after 3 attempts, or a third place
  with the same kind of defect (`kind: <mechanism>` in each fix dispatch's
  `description`, across rounds) → a root-cause pass (`superpowers:systematic-debugging`, `Root-cause pass (kind: <mechanism>)`)
  only searches, 45 minutes at most, then an interim report; its brief names the cause, every place, one guard test;
  one dispatch fixes all at the cause (shared part, redesign, removal), not sensitive: `build-chain.py --attempt cause`
  first; attempts restart. A cause that needs a product choice → `QUESTION` about that choice, never about the rounds.

## Step C — Similar-bugs

Only if Step B fixed a defect, or `@type: refactor` moved code: `analyzers/similar-bugs.md`, whole codebase, with the fixes (file, defect, fix) or moves as
input. Codex first: `runtime.md`. A confirmed twin goes back through Step B; complex ones: one register entry per pattern.

## Step D — Verify

1. **Typecheck + lint + tests and Production Build** per "Local or CI", in parallel (sequential only if both write the same output dir).
   **Each run is a Shell runner's** (`runner.md`), all in one message: a `heavy run` (`runtime.md`) you start in the background and
   a runner reads its log and exit code at the end, never you; any other command it runs in the foreground. Tick from its `CMD`
   counts if its `STATE` equals your `check-evidence.py id` now; red: its `FAILED` and `ERRORS` go into the fix dispatch.
   Before `[gate-pass]` run `python3 "$DEV_DIR/scripts/floor-guard.py" --base <phase base>` (`--root` as for the tier); its result
   (`floor-guard: 0 critical` or the list) joins that evidence. A critical finding blocks: undo it (`guard-…`: add the self-test or glob instead),
   or record it in `.floor-guard-allow` with the reason after the user's explicit approval. Notes
   (type or lint suppressions) never block; list them in the gate summary.
   **Base run:** `python3 "$DEV_DIR/scripts/base-run.py" --base <phase base>` runs the phase's new tests on
   the base's code (E2E: `ci-only`); its first line is the evidence. Tests that load a build output the checkout
   lacks (a native Node module) come out red there for that alone, which proves nothing: rerun with `--prepare
   "<its build command>"` (built in the base tree; a `note:` may name it). It is a heavy run: always inside
   `machine.py heavy run` (above). A test green there cannot fail: critical, a fix
   round — unless it pins behaviour the change must keep: `; guard <file::name>: <why>`. `error:` → rerun.
2. **E2E Tests** — the changed flows' specs (a build they need: in `heavy run`), the full suite per "Local or CI"; small tier only if UI files or a user flow changed, large tier
   wherever the phase touches flows (`e2e-testing.md`).
3. **A code change forced by a red test, build or E2E run is a fix round** and goes through Step B:
   add or refresh `Fix review` (plus the Diff review) and `Similar-bugs scan`, then rerun Step D. It counts as an attempt on the finding it fixes.

## Gate summary

In `docs/gates/phase-<N>.md` before the gate commit:

```markdown
## Gate summary — Phase N: <Name>
- Tier: small|large — <first reason>
- Path: <n> dispatched, <n> built inline (<reasons>) | no plan — inline only `docs-only`, `generated`, `revert`, `no-agent: no subagent tool`
- Found: <N critical (Step D too) + M notes> (Diff review: X, Spec checker: Y, security: W)
- Fixed: <what was fixed, in one sentence>
- Tests: <Spec checker N gaps, tests red→green proven | no gaps>
- Criteria: <C1 met (<test>); C2 untested → test added; …>; effect probe: <C2 red | none>
- Criticals: <finder — what; finder — what (Codex alone, Step D too) | none>
- Skipped checks: <none | check — reason, one per skipped item>
- Register: <n new, m repeats — ids | none>; Not findings: <finder — what — reason, reference | none>
- Questions: <ids | none>
- Known pre-existing failures: <none | test, evidence it fails on the base, follow-up>
```

**Pre-existing failure** — only with proof: the **same** failure (same test, same cause) on the unchanged base, in a separate worktree, never by resetting the user's tree; this change neither causes nor hides it; its own tests pass. Record it — *completed with a known pre-existing failure*, never "all green"; it never excuses a failing required CI run.

## Evidence check and Gate commit

**Evidence check:** `python3 "$DEV_DIR/scripts/check-evidence.py" check --before-commit` must
exit 0. It lists open, evidence-less or stale items; rerun those (`covered:`
items: only the Fix review). It checks consistency, not truth: read the evidence.

**Gate commit** — once every other item is `[x]`, before any post-phase skill:
`chore: quality gate — Phase N <name> [gate-pass]`.
- First `git branch --show-current` and `git status --porcelain`. Wrong branch → stop and ask.
- Stage the phase's paths explicitly, `.dev/phase-<N>.md`, `docs/gates/phase-<N>.md` and `docs/quality/` included,
  never `git add -A` or `git add .`. Files the phase did not touch stay out; unclear → ask.
- Push and `ci-watch.sh` (`ci.md`, steps 1–2).

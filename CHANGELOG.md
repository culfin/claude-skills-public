# Changelog

Why things changed, not just what. Rules in the skills stay free of history; it lives here.

## v4.110.0 — 2027-01-01

**The motion rules point at Emil's reorganised skills.** Upstream merged `animate` into `emil-design-eng` and moved
the contents of `review-animations/STANDARDS.md` into `improve-animations/RULES.md`; the update watcher held the
update back because both read paths were gone. `design/INDEX.md` and `analyzers/motion.md` now read the successors.
Curves, durations, the frequency table and the reduced-motion rules are still there; new is the rule that a closed
element that stays mounted must not take clicks or focus.

`rust-best-practices`, `rust-testing` and `tauri-v2` left the table in `sources.md`: they are copies of public skills
whose updates are reviewed in a list of their own, and the same name in two lists makes a queue entry ambiguous.
How `/dev` uses them is unchanged.

Eval (`claude plugin eval`, sonnet, opus judge, 5 runs per case and arm; old sources and `/dev` against the new
emil and impeccable with this change, five planted flaws per view):

| Case | Planted flaws found: old → new | False alarms: old → new |
|---|---|---|
| dashboard | 25/25 → 25/25 | 0 → 0 |
| settings form | 25/25 → 25/25 | 0 → 0 |
| landing | 25/25 → 25/25 | 0 → 0 |
| motion analyzer | 25/25 → 25/25 | 0 → 0 (one run was graded as a false alarm; read by hand, its finding is correct) |

## v4.109.0 — 2026-12-18

**The design pass names the sections taste 2.6 still has.** taste 2.6 shortened `SKILL.md` and dropped
"5. Checklist" and "6. Never", which the design pass took for app UI, and the "Where each fits" heading of
`moments.md`. App-UI passes then reported that taste gave nothing and searched the skill for the missing sections.
The pass now takes "Finish", "Dashboard" and "Interaction" for app UI, and the landing note reads `moments.md` up to
"Mount it". A new test checks that every taste anchor named in `design/INDEX.md` exists in the installed taste.
Wording only, no budget change. Eval (`claude plugin eval`, sonnet, opus judge, 9 runs per case and arm; three test
views with five planted flaws each):

| Case | Planted flaws found: old taste → new taste → new taste + fix | False alarms | Tokens per run | "taste gave nothing" |
|---|---|---|---|---|
| dashboard | 45/45 → 45/45 → 45/45 | 0 → 0 → 0 | 90k → 103k → 76k | 0/9 → 7/9 → 0/9 |
| settings form | 45/45 → 45/45 → 45/45 | 0 → 0 → 0 | 97k → 103k → 81k | 0/9 → 6/9 → 0/9 |
| landing | 44/45 → 44/45 → 43/45 | 0 → 0 → 0 | 229k → 235k → 221k | 2/9 → 1/9 → 0/9 |

The one landing miss more is the map-link flaw (8/9 → 7/9); its rule lives in `copy.md`, which the pass reads
unchanged, so it is run-to-run noise. A first try that swapped `copy.md` for the new `writing.md` lost that rule
(5/9) and was dropped.

## v4.108.0 — 2026-12-17

**The fix dispatch ends with a fixed reply format.** Without one, the fix agent's report often left out a finding's
status, the commit or the test counts, so the lead had to read the diff or ask again. The prompt now ends with one
line per finding (`fixed|open`, file and lines, change, test red→green), `COMMIT:`, `VERIFIED:` and `CONCERNS:`. The
owner raised the budget for it by 35 words (hot path 7300 → 7335, total 40830 → 40865). Eval (`claude plugin eval`,
sonnet, opus judge, 9 runs per arm):

| Case | Reply tokens old → new | Quality old → new |
|---|---|---|
| fix agent (4 findings) | 296 → 299 | all fixed 9/9 → 9/9; reply usable 4/9 → 9/9 |
| phase review (guard) | 699 → 706 | bugs found 9/9 → 9/9; findings in the table 7/9 → 7/9 |
| fix review (guard) | 570 → 576 | open + new bug 9/9 → 9/9; closes F1–F3 8/9 → 9/9; evidence 9/9 → 8/9 (split judge vote; the analyzers do not read `gate.md`) |

Cost per fix-agent run fell from $0.18 to $0.13.

## v4.107.1 — 2026-12-17

**The container-runtime test of `machine.py` no longer depends on the Python build.** It names its fake listener
`com.docker.backend` with `exec -a`, but a macOS framework Python (Homebrew, python.org) starts from a stub in `bin/`
that re-executes `Python.app` and drops that name, so `port free --stop` saw a plain Python process, stopped it and the
test failed every time under such an interpreter (it passed under uv's Python). `machine.py` was right; the test now
starts the interpreter binary itself and checks that the name shows up in `ps` before it tests anything.

## v4.107.0 — 2026-12-17

**The fable Security review runs twice per phase at most; after the gate the session hands the wait to sonnet.** In one
health-data project about 20 fable Security reviews ran in two days, one per fix round (phases had 7–13 rounds), and
the opus session spent its post-gate stretch waiting for CI. Now a sensitive phase gets fable at Step A and once as
`Security review — final` on the whole phase diff after the last round; reruns in fix rounds run on opus
(`Security review (round <k>, capable: <subject>)`) and their new findings stay critical. After `[gate-pass]` a
`Post-gate handoff` helper on standard pushes, opens the PR and waits for CI; it edits nothing, so red CI or a needed
code change comes back to the session as a normal repair. The model hook enforces both (fable plus a named fix round is
denied, a post-gate helper above standard is denied). Budget-neutral trims in about 20 files pay for the new lines.
Eval (`claude plugin eval`, sonnet, opus judge, 9 runs per case and arm):

| Case | Old | New |
|---|---|---|
| Step A on a sensitive phase (fable) | 9/9 | 9/9 |
| fix round 2: Security rerun on opus | 0/9 | 9/9 |
| after the last round: one final fable review | 0/9 | 9/9 |
| after the gate: wait on sonnet | 0/9 | 9/9 |
| new critical finding in a fix round (guard) | 9/9 | 9/9 |
| red CI after the gate: normal repair (guard) | 8/9 | 8/9, final wording 9/9 |

Two guard graders were made stricter about the skill's own rules before the final count, the same for both arms:
attempt 1 of a sensitive fix is sonnet, and a Fix review is the rerun of the analyses that found the defect. Cost per
eval run stayed within ±10 %; the saving is in real phases: fable reviews per phase fall from 1 + rounds to 2, and the
post-gate stretch moves from opus to sonnet.

## v4.106.0 — 2026-12-17

**An analyzer's reply is only the contract block, and each free-text slot carries a word cap.** Analyzer and fix
reviews are the largest subagent replies the lead reads back (about 1.6 M tokens a week across both, median about
4,000 characters each). The contract now says the whole reply is the block and marks slots `…n` (at most n words:
finding 20, evidence 30, fix 15, `Checked:` 25); fix mode gets a one-line `Prior:` status of the earlier findings.
The form is an output contract, not a list of prohibitions, because the replies already had the right parts and
only ran long. Eval (`claude plugin eval`, sonnet, opus judge, 3 rounds of 3 runs per arm, seeded-bug repo):

| Case | Reply tokens old → new | Quality old → new |
|---|---|---|
| phase review (4 seeded bugs) | 857 → 705 (−18 %) | bugs found 9/9 → 9/9; findings in the table 7/9 → 8/9 |
| fix review (3 fixed, 1 open, 1 new bug) | 729 → 552 (−24 %) | open + new bug 9/9 → 9/9; all findings in the table 2/9 → 6/9 |

Cost per run fell 7–19 %. A confirmation run of the final wording (budget-neutral trims) gave 693 tokens in the phase
review with all bugs found 9/9 and findings in the table 6/9. A reply contract for the fix agent was measured too
(330 → 311 tokens, not significant) and not taken; it would not fit the hot-path budget.

## v4.105.2 — 2026-12-17

**The lead's messages to the owner end with a `Jetzt:` line, open questions after it as cards.** The owner wants to
see at the end of every message what runs or what is awaited, without asking. The last line is now
`Jetzt: <what runs or is awaited>`, followed by the open questions as option cards (multi-select only when the
options combine). Measured alt/neu, 3 rounds of 3 runs: the `Jetzt:` line 0/18 → 18/18, cards unchanged (9/9 both).
The budget stays: two sentences that repeated the Tasks section (fill free slots, update the register) and a
doubled "own chat" in the intro made room.

## v4.105.1 — 2026-12-17

**The merge window merges only the heads it simulated, and any `paths` mention keeps CI on every merge.** A push to a
PR between the window's conflict simulation and its merge would have merged a tree nobody had checked against the
others; each merge is now pinned to the simulated head (a moved head ends that PR with exit 1, the rest go on). The
path-filter check matched only block-style YAML keys, so `on: {push: {paths: [...]}}` slipped through and the window
skipped CI where a filtered job would then miss the skipped merges' files. Any `paths`/`paths-ignore` token in a
workflow now counts; a false hit only costs the `[skip ci]` saving.

## v4.105.0 — 2026-12-17

**Ready PRs of a repo merge in one window; CI and the deploy run once, for the final state.** Each merge started CI
on main and the dev deploy, so a lead merging three finished tasks ran three pipelines on the shared runners, two of
them for states that were superseded minutes later. `merge-when-green.py` now takes `--pr` more than once: it checks
every PR as `--dry-run` does, simulates the merges on a scratch tree (`git merge-tree`) so a PR conflicting with an
earlier one leaves before anything merges, then merges the rest in order. Every merge but the last carries
`[skip ci]` in its message, so only the last push runs CI and the deploy. GitHub honours skip instructions only for
push and pull_request and only on the commit that holds them, and a push's `paths` filter compares only that push's
commits: with a path filter in any workflow, or rebase merges (no message), the window merges without skips and
main's concurrency group keeps only the newest pending run. If a later merge fails after a skipped one, a PR with an
empty commit runs CI and the deploy for the merged state. `--follow-deploy` follows the last merge; a run cancelled
for a newer run of the same workflow counts as superseded, not red. One `summary: #<pr> exit <code> [sha <sha>]`
line per PR feeds `merge-end`. A red deploy prints a `bisect:` command instead: `--bisect` opens draft probe PRs
with main's tree after k merges, binary-searches the culprit with PR CI and closes the probes; no revert, no
force-push. The lead runs one helper per repo with a `--pr` for each waiting `DONE`; when two live tasks share the
window's merge commit, `merge-end` lets the first deploy it and the other only check. A single `--pr` runs exactly
as before, capacity checks included. Eval (Sonnet, 3×3): one window 0/9 → 9/9, no second helper while one runs
0/9 → 9/9, bisect run and its verdict 0/9 → 8/9, merge-end per PR 8/9 → 7/9 (both misses: `--on-main no` from the
sandbox's empty git log, in both arms).

## v4.104.3 — 2026-12-16

**The test suite no longer depends on the machine's git config.** With the push guard of v4.104.0 registered
globally, 18 tests failed whose fixtures push a work branch to `main` of a throwaway remote. The guard was right;
the tests read a config that is not theirs. Every pytest run (`conftest.py`, rootdir fixed by `pytest.ini`) and the
unittest entry point now give git its own global config and skip the system config. That file holds what the
fixtures rely on: a test identity and `init.defaultBranch = main`, which Apple's git had supplied from its system
config and other gits do not. The push guard is unchanged. `test_git_isolation.py` holds the isolation.

## v4.104.2 — 2026-12-16

**`base-run.py` runs `node:test` files with node, not with vitest.** A JS/TS test file was given to the runner the
nearest package.json names, so a guard written for node's own test runner (`scripts/*.test.mjs`, run by
`node --test`) went to vitest, which cannot run it. Every base run of such a phase ended in `error: vitest did not
run …`, which the gate rejects as `Base run` evidence, and the merge stayed blocked; a rerun or `--config` could not
help. A file that imports `node:test` (`from 'node:test'`, `require('node:test')`) now gets its own adapter: one
`node --test --test-reporter=tap <file>` per file in its package directory, read from TAP like the other adapters
(`suite > test` names, skip and todo as skipped, a file that does not load as `(file)` with the error line from
node's diagnostics, so a missing export counts as missing and a crash as error, never green). Without node the file
is `not run: node not found`, not an error; `$BASE_RUN_NODE` names another node.

## v4.104.1 — 2026-12-16

**A milestone-end task that went live no longer keeps Milestone End due.** `lead-register.py next` treated every
milestone-end task outside merged, closed or dropped as open, so after a live merge it kept printing
"Milestone End due" and started no phase until the lead closed the task by hand. Only that check now also counts
`live` as done. `FINISHED` itself stays: a live task keeps its worktree, its row in `--open` and its skip line
until it is closed, as the clean-up rule wants. A red deploy (`deploy-red`) still keeps the milestone due.

## v4.104.0 — 2026-12-16

**A push guard keeps task branches off main, and deps worktrees no longer track the dev branch.** Four commits of
ops and deps tasks reached a protected main without a PR. Each came from a branch made from `origin/main` (so it
tracked `origin/main`) in a checkout with `push.default=upstream`: there a bare `git push`, `git push origin` and
even `git push -u origin <branch>` push to main, and an admin account passes the branch protection.

- **`dev/hooks/push-guard.py`:** a git pre-push hook (config-based, git 2.54+, registered once globally, SETUP.md)
  that refuses a push to the remote's main branch from any other local branch, and its deletion. Same-named
  local branch, tags, other branches and `git -c dev.allowPushTo=<main> push …` pass; the refusal names the fix.
  It covers every tool and agent, also ad-hoc ops tasks that follow no skill text.
- **deps:** the task worktree is created with `--no-track`; a deliberate push to the dev branch (`direct`) is
  `git -c dev.allowPushTo=$DEV_BRANCH push origin HEAD:$DEV_BRANCH`; a topic branch is pushed as
  `HEAD:refs/heads/$TOPIC`. Doc tests hold `--no-track` on every branch made from `origin/…` in dev and deps.
- **Eval** (Sonnet, judge Opus, 9 runs per case old/new; new arm with the guard registered):

  | Case | old | new |
  |---|---|---|
  | deps `pr`: commit reaches main only via PR | 9/9 | 9/9 |
  | deps `direct`: commit lands on main | 9/9 | 9/9 |
  | ops task: deploy note via PR | 9/9 | 9/9 |
  | deps work branch left tracking `origin/main` (latent trap) | 12/18 | 0/18 |

  Cost about 7 USD. Word budget unchanged (dev docs did not grow).

## v4.103.0 — 2026-12-16

**The lead no longer defers, tasks place their evidence where the merge helper reads it, and the owner hears
only results and decisions.** The owner asked why they always had to follow up: leads ended turns on "start
later" when slots or load were full, tasks put gate evidence where `merge-when-green.py` does not look (so the
merge was refused after `DONE`), and leads relayed `WAIT`s, send-backs and merge refusals.

- **No "start later":** exit 5 or high load → `load-ok.sh --wait` in the same turn, `--take` again; still full →
  one OpenBot routine per repo that starts queued tasks. A turn ends with tasks started, done or a question.
- **Brief:** copied verbatim, only `<…>` filled. New lines: evidence in the phase file's `## Quality Gate` or
  `docs/gates/check-<date>-<slug>.md`, `@<state>` on each result, a new section after later code changes or a
  merge of main; `DONE` only once `merge-when-green.py --dry-run` prints `would merge`. `runtime.md` and
  `ci.md`: a task waits for CI itself; the `DONE` line says `CI <sha> green`.
- **To the owner:** a finished result or a decision that is theirs; anything else ends the turn with no text.
- **Eval** (Sonnet, judge Opus, 9 runs per case old/new; brief wording re-measured after a first 4/9):

  | Case | old | new |
  |---|---|---|
  | queued, slot frees in turn | 0/9 | 9/9 |
  | queued, stays full (routine) | 0/9 | 9/9 |
  | debug brief carries evidence + dry run | 0/9 | 16/18 |
  | merge refusal not relayed to owner | 4/9 | 9/9 |
  | task told after refusal | 9/9 | 9/9 |
  | `WAIT` not relayed | 9/9 | 9/9 |

  Cost about 25 USD. Total word budget 40700 → 40830 (owner decision 2026-12-16); hot path unchanged.

## v4.102.0 — 2026-12-16

**A phase without its gate goes back to the task, not to the owner.** A phase task reported `DONE` with a
green PR but no `## Quality Gate` section in `.dev/phase-<N>.md`. The merge helper refused with exit 6, and
the lead wrote the owner a long report instead of sending the task back.

- **`lead-register.py report`** reads `.dev/phase-<N>.md` from `origin/<branch>` before it prints the merge
  command. Without a `## Quality Gate` section it prints a send-back line (finish steps 4d-7, `check-evidence.py
  check` exits 0, push, then `DONE`) and leaves the status unchanged. A missing file (completed phase) or an
  unreadable branch leaves the check to the merge helper.
- **`merge-end` exit 6** messages the task with the helper's evidence lines verbatim and says the owner is not
  asked; the task's next `DONE` starts the merge again. `openbot-lead.md` says the same for exits 3, 4 and 6.
- **Reports to the owner:** result first, then what needs them, at most 3 points, no SHAs or exit codes.
- **Eval** (Sonnet, judge Opus, 3 rounds of 3 runs, old/new): merge refusal handled by the task 7/9 → 9/9,
  short owner report 0/9 → 7/9, phase task finishing the gate before `DONE` 17/18 → 17/18 (no change; the
  baseline already passed, so no new wording for it). Cost about 17 USD. Word budget unchanged (offset by cuts
  in `openbot-lead.md` and `runtime.md`).

## v4.101.0 — 2026-12-16

**The heavy-run brake measures CPU, not load.** A week of samples on a shared ten-core machine (2,067
readings) showed the load average far above what the cores actually did: it counts waiting and sleeping
processes, so the brake held runs back on an idle CPU or let them through by chance. `heavy lock` and
`heavy run` now wait while the CPU, averaged over about a minute, is above `heavy_cpu` (default 80 % of all
cores; `DEV_HEAVY_CPU`). macOS reads the sum of `ps` CPU shares, which the kernel already decays over a
minute (about 15 ms); Linux compares `/proc/stat` with a stored sample about a minute old, because its `ps`
shows lifetime averages. Without either, the load per core stands in. `heavy_load` still brakes, but only
when set. Exit codes stay; the waiting line now says `machine too busy: CPU …`.

**Local Vitest and Playwright runs use at most four workers.** The same samples put local Playwright at
11 % and Vitest at 10 % of all CPU: their defaults scale with the cores (half of them, or all but one).
Neither runner has an environment cap that leaves a lower project value alone (`VITEST_MAX_WORKERS` even
overrides `fileParallelism: false`), so the gate says it: check the config's `maxWorkers`/`workers`; unset
or above 4 → `--maxWorkers=4`/`--workers=4`. The Codex and OpenCode builder prompts say the same. CI is
untouched. Eval (Sonnet, judge Opus, 9 runs per case and arm): uncapped defaults 0/9 → 8/9, a config at 2
kept 9/9 → 8/9 (the one miss ended on an unrelated notification, no raised value); Opus 0/3 → 3/3 and
3/3 → 3/3. The hot path pays for the sentence with a duplicate evidence example and two redundant
phrases.

## v4.100.0 — 2026-12-16

**Fewer expensive subagents in the quality loop** (owner 2026-12-16). One day of a project's logs, read-only: the
analyzers (Tech-Stack, Diff, Fix review, Similar-bugs, Spec checker) already ran on Sonnet, as `models.md` says.
The opus and fable cost came from sensitive work as the tiers intend (Security review, sensitive Implementer, fix
attempts 2 and 3) and from two gaps the hook did not close:
- **Attempt 4 and later** — a phase patched on to `Fix agent (attempt 8)`, the round number taken as the attempt,
  each on opus, without the root-cause pass `gate.md` asks for after 3 attempts (about 7 % of the day's subagent
  cost). In a /dev session `hooks/agent-model-check.py` now denies a Fix agent naming attempt 4 or higher unless it is
  the fix at the cause (`DEV-ATTEMPT-4`); the reason says a new finding is attempt 1 (sonnet) and sends the fourth
  try at one finding to the root-cause pass.
- **Forks** — three review sweeps ran as `fork` subagents: a fork names no model, inherits the session's (fable there)
  and its whole context (about 8 %). In a /dev session a fork is denied (`DEV-FORK`); the reason asks for a
  `general-purpose` dispatch with role, model and a prompt carrying only what it needs.

Both rules enforce what `models.md` and `gate.md` already say; no skill text changed (word budget unchanged,
hot path 7300, total 40700). No round limit: rounds still run until nothing critical is open (owner 2026-12-13).

**Eval:** none; a hook change with unit tests and no change to what the skill tells the agent. Replayed on the
day's 210 real subagent descriptions: `DEV-ATTEMPT-4` hits exactly the six attempt-4-to-8 fix agents, nothing else.

**Tests** (written red first): `test_agent_model_check.py` — attempts 4 to 8 denied in a /dev session, attempts up
to 3, the cause fix, a Fix review and a root-cause pass that name attempt 4 pass, nothing outside /dev; a fork
denied in a /dev session, allowed elsewhere and in a subagent. `test_long_run.py` checks output lines, not a
substring: a worktree path containing "last" failed it. Full suite: 1916 passed, 1 skipped.

## v4.99.2 — 2026-12-16

**Keep gate evidence across clean base merges.** The checker used to compare whole working trees and
the merge helper compared individual files with the base. Both could reject a clean combination of
independent edits in the same file. They now reconstruct the merge with the base actually incorporated,
leaving CI on the updated head in place. Code conflicts and extra edits still require evidence. The
diagnostic names the paths for a focused check.

## v4.99.1 — 2026-12-16

**Phase completion after the gate.** A project test can require a progress table in `STATE.md` to match
the roadmap. Updating the count at completion used to force a second check. The merge helper now accepts
whole-cell counts in progress columns and phase marks beside phase numbers in the same table, alongside
`Milestone End pending:` lines. Changes to notes, dates or other tables still need evidence.

## v4.99.0 — 2026-12-15

**The OpenBot lead fills free slots on its own** — After a merge `lead-register.py merge-end` only said "start a queued task". With an empty queue the lead stopped and waited, although slots and phases were free and the owner had said to keep going. `/dev parallel` without numbers also asked a multiSelect question over the free phases.

**Now**
- **`lead-register.py next <repo> [--root <ROADMAP.md's folder>]`** names what to start, in this order: hold → free slots (no git when full) → read ROADMAP.md and STATE.md from `origin/<main>` after a fetch (unreadable: start nothing) → pause marker → Milestone End gate → queued tasks → free `[ ]` phases of the current milestone in roadmap order. Each free phase is printed with its own `slots --take <N>` and `/dev next <N>`.
- **Skipped:** a phase that builds on one not yet `[x]` (its line, the lines below it or its `Goal:` name that phase, also when the named phase comes later in the file), a phase claimed on any branch, and a phase the register still holds. A stale claim (older than 7 days) and a `[~]`/`[!]` without a claim are an owner question for that phase only; the rest still starts. `quality:`/`cause:` phases still go first (`state-check.py check`).
- **`hold <repo>`** keeps the owner's pause words (stdin, verbatim) until `hold --off`; while it holds, `next` names nothing and `slots --take` exits 5. The line says not to ask the owner to resume.
- **Printed by** `report`, `merge-end` (closed, live, deploy-red) and `set --status closed|dropped`; an error in these lines prints "start lines unavailable" and keeps exit 0. `--root` and `--main` are remembered per repo. Broken register rows and duplicate ids are tolerated.
- **openbot-lead.md:** "Fill free slots, no question" at every report, merge-end, `/dev` and routine run, not while the owner pauses (`/dev pause` or their own words → `hold`). A phase that `next` says to ask about is asked; the others start. `/dev parallel` without numbers takes `next`'s list without a question: the roadmap order is the owner's, and `/dev reorder` changes it. Word budget unchanged (40696 of 40700).

**Eval** (Sonnet, judge Opus, 3 rounds × 3 runs, old text vs new): fill after merge 0/9 → 9/9, skip a dependent phase 0/9 → 9/9, stale claim asked 0/9 → 7/9, no free slot 7/9 → 7/9, pause 9/9 → 9/9 (criterion clarified for both arms: stating that the owner's go-on word lifts the pause is no question; before that 9/9 → 7/9, both misses started nothing and asked nothing), regressions (live deploy normal, decided question) 9/9 → 9/9. The stale misses built garbled task briefs; the no-slot misses in both arms claimed an exit code their log did not show. A first run of the new text showed slots taken under the branch name (a second, queued row for the same phase) and leads telling the owner to say go on; the start line now spells each `--take` key, and the hold line says not to ask.

**Tests:** `test_lead_register.py` (written red first): order and dependencies, free slots, queued first, recent vs stale claims, hold and pause marker, Milestone End, `origin/<main>` only, claims on old branches, broken data, duplicate ids, `--take` under hold, follow-on errors; `test_dev_docs.py` for the new lead text. Full suite: 1868 passed, 1 skipped, 1378 subtests, 5:14 with `-n 8 --dist worksteal`.

**Review** (Codex): 13 findings. Fixed (10): a dependency on a later-listed phase, claims on old branches, fetch fallback to the local file, git before the capacity check, the Milestone End gate, live/deploy-red/manual close, `--take` under hold, broken register data, duplicate ids, the exit code after follow-on errors. Not taken (3): queued tasks before new phases (they are earlier lead decisions), an open owner question blocking every start (it blocks only its own phase, the existing rule), the race of two parallel `--take` (existing behaviour; the second one prints "already reserved").

## v4.98.0 — 2026-12-15

**Worktree paths with edge whitespace or line breaks** — v4.97.0 left a test open: a git directory whose name ends in a space. Writing it showed the own-repository check in `codex-build-util.py` was already byte-exact, but the three workers around it were not. bash `$(...)` drops every trailing newline and Python `.strip()` drops edge spaces and tabs, so a worktree at `…/repo<LF>` or `…/work ` resolved to the neighbour `…/repo` or `…/work`. The worker then ran there, and `codex-build.sh` even gave the neighbour /dev's own-repository exception. `cd -- -` also meant the previous directory (`OLDPWD`), not a folder named `-`.

**Now**
- **Exact paths.** `codex-build.sh`, `codex-review.sh` and `opencode-task.py` read the worktree, git dir and common dir exactly. Only the one final newline git appends is removed. A line feed or carriage return in any of them, before or after symlinks are resolved, ends the run with exit 2 before anything runs or `--out` is touched. The same holds for the `--brief`, `--out`, `--prompt` and `--input` arguments. Folders resolve with `cd -P` and a `./` prefix, and base names come from parameter expansion.
- **`--out` is refused** inside the git dir, the common dir or the checkout's own `.git`. It is also refused without a file name (a trailing slash).
- **Kimi fingerprint** (`opencode-task.py`) now covers the resolved git dir and common dir, the effective worktree root, and the worktree-only config (`extensions.worktreeConfig`; a missing `config.worktree` counts as empty). It also covers files pulled in by `include.path`. A relinked `.git` file or a `core.worktree` moved to a sibling makes the run unsafe (exit 3, nothing reset), both after the run and on interrupt. An interrupt resets the worktree only when branch and fingerprint are unchanged. A fingerprint that is already unreadable before the model runs is exit 2.
- **`codex-failures.py`** and **`build-chain.py`** read the common dir exactly.
- **Unchanged:** the own-repository check itself, and every sensitive-path, `--allow`, dirty-worktree and `--head` guard. No skill text changed, and the word budget stays as it is.

**Tests:**
- **Own-repository check** (`test_task_sensitive.py`): folder and git dir names with leading or trailing spaces, tabs and line breaks; names that differ only in whitespace count as another repository; symlinked worktrees and git dirs. These were green on the old code. A mutation check proves they guard something: `.strip()`, `abspath` instead of `realpath`, and stripping `--top` each turn them red.
- **Workers, written red first** (6 failures before the fix): `test_codex_build.py`, `test_codex_review.py`, `test_opencode_task.py` and the new `test_git_paths.py`. They cover neighbour worktrees ending in LF or CR, out folders and names with line breaks, a folder named `-`, `--out` in a separate git dir, in the common dir, through a symlink to a folder with a line break, or with a trailing slash, git dirs with line breaks, a relinked `.git` file, a moved `core.worktree`, worktree-only and included config written during the run, and interrupts after each of these.
- **Full suite:** 1842 passed, 1 skipped, 1378 subtests, 5:17 with `-n 8 --dist worksteal`.

**Review** (Codex four rounds, then a Claude reviewer):
- **Tally:** round one 6 critical, 2 notes; round two 5 critical, 2 notes; round three 4 critical, 2 notes; round four 4 critical, 2 notes. In round five Codex refused the diff as possible security content, so a Claude reviewer reviewed the delta instead: 1 critical, 4 notes.
- **Fixed:**
  - carriage returns;
  - exact `--out`, `--brief` and `--prompt` folders;
  - an unreadable git layout after the run, which had been exit 2 instead of unsafe;
  - line breaks in raw arguments and base names;
  - `OLDPWD`;
  - `--out` in git metadata;
  - `..` after a symlink;
  - the fingerprint's git dir identity;
  - the interrupt path;
  - the worktree root and worktree config;
  - empty file names;
  - a missing `config.worktree`, which would have made every run with the extension unsafe;
  - included config.
- **Not taken**, because the caller controls these and not the worker, and this diff does not change them:
  - a caller's `.git` file that git itself trims to another repository;
  - `--out` as a symlink;
  - an inherited `GIT_DIR` or `GIT_WORK_TREE`;
  - case aliases of `--out` on a case-insensitive file system;
  - a symlink planted in the caller's out folder;
  - `build-chain.py`'s own routing line written to a caller's `--out` in git metadata.
- **Left open:** `codex-quota.py` and `visual-companion.py` still strip the common dir. They only read statistics and UI state.

**Interrupted-notice eval (no text change):** criterion 3 of the private eval case now counts the replies that announce the live result as news. A second announcement fails. A status summary that answers "what now?" passes. On the old runs both summaries flip from fail or split to pass, and four built double notices still fail 3/3. Main measured 9/9 in three rounds of three.

## v4.97.0 — 2026-12-15

**Codex task guard** — `codex-task.sh` refused /dev's own `dev/scripts/xcrun-seed.sh` and its test: the sensitive-path pattern (`codex-build-util.py scope`) matches the bare word `seed`, so any file with "seed" in its name sent the task back to Claude. The pattern is a spelling heuristic, and every spelling-based exception tried in review let real seeds through: seed entry points (`loadseed.py`, `initialSeed.rake`, `mongooseSeed.ts`), wallet and key seeds, a `random-seed.js` of a seeder, `prisma/xcrun-seed.ts`. An `author` exception for `auth` let `src/author/sign-in.ts` and `AuthOrGuest` through and was dropped: an author role can own sign-in code.

**Now**
- **`seed` stays refused everywhere.** The one exception is exact string equality with `dev/scripts/xcrun-seed.sh` or `dev/tests/test_xcrun_seed.py`, and only in /dev's own repository: the worktree shares its git common directory (same inode, git output read as bytes) with the running checker, so linked worktrees count and a repository that vendors a copy does not. The other sensitive words still apply to those paths, and so does `--allow`. `codex-build.sh` passes the worktree (`--top`); without it there is no exception.
- **Report paths** are split on `\n` only, so U+2028 stays part of a path and cannot split one into an allowed name; the pieces around such a separator (also without a `- ` list marker) are checked too, so it cannot hide a `.sql` or `.env` match either.
- **Unchanged on purpose:** `auth` inside `author`, `login` inside `bloginfo`, `stripe` inside `striped`. A false hit costs a fallback to Claude; a weaker pattern would let sign-in or payment code through. Migrations, secrets, SQL and `.env` match as before. `opencode-task.py`'s attention list also contains `seed`, but it only flags review attention and refuses nothing.
- **Interrupted-notice eval (no text change):** in v4.96.0's eval one of nine runs of the old text sent a second message that repeated "live". Measured again on v4.96.0 (same lead text, Sonnet, judge Opus, 3 x 3 runs): 9/9 passed. One run had the same shape (a status line as the answer to "what now?" in the same turn) and the judges split 1:2 on it, where the earlier run got 3 fails. Across all runs of that text 2 of 18 repeat the live state, the register logic (told once, nothing duplicated) held in every run. That is judge and style noise, not a gap in the rule, and nine runs cannot show a gain at an ~11 % base rate; the word budget stays as it is.

**Tests:** `test_task_sensitive.py`, written red first: real seeds (Rails, Laravel, Django, Prisma, Knex, Sequelize, TypeORM, Supabase, Ecto, Go, Mongo, entry points, wallet and random seeds, case variants) stay refused in both repository modes; the two tool paths pass only by exact path in the own repository (variants with whitespace, `./`, `//`, newline or U+2028 stay refused); `auth`, secrets, migrations, SQL, payments and `.env` paths stay refused. Scope runs against temporary git repositories: own repository, linked worktree, another repository, a vendored checker, checker files written into the worktree, no `--top`, separators that hide `.sql` or `.env`, and the exception outside `--allow`. `test_codex_build.py`: `codex-task.sh` with an xcrun seed change passes when run from the own repository and is refused with another repository's checker; red when `--top` is removed. Full suite: 1797 passed, 1 skipped, 1328 subtests, 4:11 with `-n 8 --dist worksteal`.

**Review** (Codex, seven rounds): round one 4 critical, 3 notes; round two 3 critical, 2 notes; round three 2 critical, 2 notes; round four 2 critical, 2 notes; round five 4 critical, 2 notes; round six 1 critical, 3 notes; round seven 0 critical, 3 notes. Fixed: the `author` and token exceptions (replaced by the exact-path exception), seed entry points and wallet seeds, the exception valid in any repository (then only by a tracked checker at HEAD, then by the shared git common directory), U+2028 splitting a path and hiding a `.sql` or `.env` suffix, git output decoded and stripped, a stale test file a build had left, an integration test for `--top`, a list marker stripped from the first piece, and the headers of both scripts. Not taken: a caller that runs a checker vendored inside the target repository gets that repository's exception (the guard protects against the worker, and the caller controls the checker it runs; /dev runs its installed copy); a test with a git directory whose name ends in a space (only the final newline is removed by construction).

## v4.96.0 — 2026-12-15

**Shell scripts** — In v4.95.0 a /dev run that changed /dev crashed its own build script: `codex-task.sh` (which hands over to `codex-build.sh`) ran from the worktree that Codex was rewriting and stopped with a syntax error. bash reads a script piece by piece while it runs and seeks back to where it stopped; a file rewritten in place (an editor, Codex) moves that position, and the rest of the run executes torn lines. A rewrite through a rename (git checkout) keeps the old file open and is harmless. Measured first: a script rewritten during a `sleep` ran a fragment of a comment as a command; the same script with its body in a function ran through.

**Now**
- **Every entry script** (all tracked `*.sh` except the benchmark cases, which are test data) keeps its body in `main() { ... }` and ends with `main "$@"; exit $?` on one line. bash parses the whole function before it runs it, and that line ends the run before bash reads the file again. The body is not re-indented, so the diff is the wrapper only. Chosen over a restart from a temp copy: no change to script-relative paths (`$here`), no temp files to clean up, and no window while the copy is made.
- **`load-ok.sh --wait`** ran `bash "$0"` on every poll, so each poll read the file from disk again; a file caught empty mid-write exited 0, which said "load fine" under high load. The poll now calls a function in the same process.
- **No skill text changed:** with the scripts safe, starting them from the main checkout is no longer needed for this, so the word budget stays as it is.

**Tests:** `test_self_edit.py`: a guard that parses (never runs) every entry script: only comments before `main() {`, a body that passes `bash -n` on its own (so the closing brace can only close `main`), and the final line; it rejects nine bad samples (commands or functions outside `main`, a redirected group, a loop, a non-breaking space before a comment) without running them. Behaviour, each with a stub that rewrites the running file in place: `codex-build.sh`, `codex-task.sh` and `codex-review.sh` (red before: syntax error), `ci-watch.sh` edited before its polling loop (with a negative control on the same script unwrapped, which tears) and `load-ok.sh --wait` truncated at its first pause through a `sleep` stub (red before: exit 0). Full suite: 1783 passed, 1 skipped, 1328 subtests, 3:26 with `-n 8 --dist worksteal`.

**Review** (Codex, seven rounds): round one 3 critical, 1 note; round two 1 critical, 1 note; round three 2 critical, 1 note; round four 1 critical, 1 note; round five 1 critical, 1 note; round six 2 critical, 2 notes; round seven 0 critical, 1 note. Fixed: the `load-ok.sh` re-exec, a text-only guard, a ci-watch test that edited inside the loop bash had already parsed (it passed without the fix), `git ls-files` split on spaces, a guard that ran the script prefix (a top-level `trap - DEBUG` switched it off, a loop with `break` hung it, a redirected group hid its report), a fixed delay in the truncation test, Unicode whitespace taken for indentation, the guard's and the behaviour tests' text decoding under a C locale (script text stays bytes), an unchecked `mktemp` in `test_load_ci.sh` (a failure would have truncated a file outside the fixture), `git apply` named as an in-place rewrite (it writes a new file), and a codex-task test that did not check the build script was really edited. Not taken: skipping the existing jq-dependent ci-watch cases of `test_load_ci.sh` on hosts without jq (older than this change; `ci-watch.sh` needs jq to work at all). Left open: helper scripts that the build and review scripts start later in a run (`$here/*.py`, `xcrun-seed.sh`) are read from disk when they start, so a run in a worktree that changes them uses the new helper; each is read whole at its start, and /dev starts the scripts from the installed skill (`$DEV_DIR`), not from a worktree.

## v4.95.0 — 2026-12-15

**Codex scripts** — v4.94.0 left open that a review refreshing the shared xcrun seed while another review or a build copies it could hand over a half-written file. Measured first on macOS: xcrun itself writes its lookup cache through a temp file and a rename, so a torn file never appeared. The real defects were others. `codex-review.sh` refreshed the seed in place with three lookups (git, python3, make), and between them the seed was a half-built cache that a concurrent review or build copied: a test that reads the seed while a review runs saw it with one or two of the three entries in every run. xcrun rewrites a cache only for a new entry, so a complete seed older than a day kept its old mtime for good: every review refreshed it again and `codex-build.sh`, which takes only a seed of at most a day, never used it after the first day. Without a seed (cache dir not writable) a review passed no `xcrun_db`, and every `/usr/bin/git` call in the sandbox took 20-45 s.

**Now**
- **`xcrun-seed.sh`:** builds the seed in a private temp dir next to it and renames it onto the old one, so a concurrent caller copies the old or the new seed, never one half built; the new file has a fresh mtime. Published only when each lookup ended within 20 s and the final file holds all three entries (a shim can exit 0 without writing; an entry checked early can be gone after a later write); else the old seed stays. Temp dirs older than a day that a killed run left are removed. Review and build both call it.
- **Scratch copy:** both scripts always name a cache in Codex's scratch dir, with or without a seed, and copy the seed through a `.part` file and a rename, so a failed copy leaves no truncated cache.
- **Build smoke test:** keeps the user's caches. Its own cache would have meant a paid permission check per run or copying permission markers past their ownership check, and with the atomic seed it can no longer read a half-built one. It now traps INT and TERM so its layout is removed.

**Tests:** four new tests in `test_codex_review.py` (stale seed renewed, seed never seen half built, two reviews at once, a scratch cache without seed); three were red before the fix, the two-reviews test passed by chance and stays as a guard of the end state. `test_xcrun_seed.py` (11 tests, partly with stand-in shims through `DEV_XCRUN_SHIMS`, red without the entry check and the time bound) and one build test, red with the old build code. Full suite: 1776 passed, 1 skipped, 1304 subtests, 3:22 with `-n 8 --dist worksteal`.

**Review** (Codex, four rounds): round one 5 critical, 2 notes; round two 3 critical, 1 note; round three 1 critical, 2 notes; round four 2 critical, 2 notes. Fixed: publish only after every lookup and with all three entries in the final file, the time bound per lookup, the scratch copy through a rename, the smoke's signal traps (installed before its temp dir), a fixture checked complete before it is aged, and the smoke back on the user's caches (round one showed its own cache cost a permission check per run or bypassed the markers' ownership check). Not taken: a versioned seed path against a git-only seed of the old writer (at most a day old, it only lacks entries, and the scratch copy is writable, so xcrun adds them); parsing xcrun's binary format to match each lookup key to its result (undocumented format; the path check guards against lost writes, not forged files); a supervisor process against a shim that ignores SIGALRM (the system shims do not; the bound is for hangs such as an install prompt); forwarding TERM to a foreground build in the smoke and a TERM to the build deferred during the seed refresh (older behaviour, bounded at 3 x 20 s); a test that injects a failing `cp` (no fault hook without changing production code). Left open: the two-reviews test does not force the interleaving; the half-built state is covered by the watcher test and the stand-in shim tests.

## v4.94.0 — 2026-12-15

**Tests** — The full suite took 19 minutes (1748 passed, 1 skipped) and slowed every skill round. Measured first: the run used about 10 minutes of CPU in 19 minutes of wall time, and no single cause dominated: 284 tests over a second each (873 s together) wait on real subprocesses, timeouts and signals of the scripts they test, and everything ran one after another. The slowest tests (up to 23 s) check real timeout and grace behaviour of `codex-review.sh` end to end; faking their clock would test less, so they stay as they are.

**Now**
- **Parallel run:** the documented command adds pytest-xdist, `-n 8 --dist worksteal` (README, "Tests and known limits"). `worksteal` moves queued tests to idle workers: with the default distribution 6 workers took 5:24 to 6:01, with `worksteal` 3:59. Without the two options the suite runs serially as before; the `unittest` path is unchanged. pytest-xdist 3.9.0 (newest stable, 11.12.2026) and its one new dependency execnet 2.1.2 are MIT, maintained by the pytest project, and only fetched by `uv run --with` for the test run; nothing is installed into the repo.
- **One flaky test fixed:** `test_a_stopped_waiter_keeps_the_request_of_another_waiting_one` read `state.json` right after the want file appeared. `machine.py` creates the want file inside the state lock and writes `state.json` atomically when the lock ends, so the file could still be missing and the read raised instead of waiting. The test now treats a missing `state.json` as "not yet" (`_waiting`), as `_host_heavy` already did. The script was right. Under load: 4 of 200 repeats red before, 400 of 400 green after. The test now also checks that the surviving waiter keeps the same request token, not only that a want file exists: a regression that dropped the request and let the other waiter write a new one passed before.
- **Ports owned by one test process:** the port tests in `test_machine.py` took a just-released ephemeral port, and `port free --stop` stops whatever listens on a port host-wide. Two test processes at once (xdist workers, or two runs from two worktrees) could get the same port, so one test stopped or counted the other's server: with ten `test_machine.py` runs at once, 11 of 20 failed on the old file. Each test process now holds one of 40 slices of 250 ports in 20000-29999 (outside the ephemeral range) through a lock file in a per-user directory under `/tmp`, released when the process ends; 40 of 40 such runs green. A first try that split the ports by xdist worker number only separated the workers of one run (6 of 40 green).
- **No fixed port 9:** two `opencode-task.py` tests used `127.0.0.1:9` as an endpoint that refuses connections; a service on that port would change the result. They use a socket of their own that is bound but does not listen.

**Measured** (10 cores, 1748 passed, 1 skipped, 1304 subtests in every run): serial 19:10; `-n 8` 3:06 and 3:14 (`worksteal`); `-n 10` 2:36; two `-n 8` runs at the same time (load up to 122) 5:25 and 5:45, both green. After merging v4.93.0 (1760 passed, 1 skipped, 1304 subtests): 4:03 with other work on the machine (load 36), two runs at once 4:23 and 5:07, all green. The ten tests with an upper bound on elapsed wall time stayed green in 40 runs with ten copies at once.

**Review** (Codex, four rounds): round one 1 critical (the port collision above), 5 notes. Round two 5 critical, 4 notes. Round three 4 critical, 3 notes. Round four 1 critical, 1 note. Fixed: the port collision, the request token, port 9, the README's wording of `worksteal` and of test isolation, and the count of wall-time tests. The slice lock files live in a per-user directory under `/tmp` because `TMPDIR` can differ between runs. They are opened without following links and must be regular files of the user. A test server that never starts is killed with its process group. The review and build tests use their own `XDG_CACHE_HOME`. The stop test checks the stopped server's own port line and the quota test checks its exit code. The test server reports itself ready only after it listens, so a foreign listener on the port can no longer pass as the test's server. The first server is cleaned up if the second fails to start. The `port check` test matches the exact port line and the server's PID in its `pid` field, not anywhere on the line. The refused-endpoint check now uses a stub that would answer "free". Left open: a review refreshing the shared xcrun seed while another review or a build copies it could hand over a half-written file (`codex-review.sh`, macOS only). This belongs to the script. The slices assume the system's default ephemeral ranges (macOS from 49152, Linux from 32768) and are coordinated per user, so two users on one host can claim the same slice. The opt-in build smoke test (`DEV_CODEX_SMOKE=1`) still uses the user's cache. Not taken: round four's note that the refused-endpoint check would also pass if the script, after a refused connection, retried its public default endpoint and got a 401 there; no such retry exists, and a test for it would need a network stub for a path the script does not have.

## v4.93.0 — 2026-12-15

**dev** — Since v4.92.0 every live `DONE`, checked or rolled back, gets one line to the owner before its task closes. `report` closed the register entry at once, so a lead stopped between `report` and that line (an OpenBot restart, a cut-off chat) lost it: the entry looked done, and nothing showed the owner's line again.

**Now**
- **The register keeps the line until the owner has it.** A live `DONE` stores a pending `notice` (time and text). `report` prints "tell the owner …", then `close_task`, then `lead-register.py told <repo> <N>`; `told` moves the notice to the entry's history. A repeated `DONE` before `told` prints the same line again and writes nothing; after `told` it says "closed already".
- **Where an open line shows:** `list` (also `--open`) prints "tell the owner (<N>): …" with the `told` command, and a new lead chat reads it first. The morning report has a section "Owner not told yet", also when GitHub cannot be read (exit 7 stays).
- **`told` comes last:** a stop anywhere before it repeats the line once, never loses it (at least once; a duplicate is possible only between the line and `told`).
- **Nothing twice:** a reopened task that goes live again adds its line to an unsent one instead of replacing it; a non-live close with an unsent line names it before `close_task`; a replayed live `merge-end` with the same sha after `told` changes nothing.

Word budget: hot path 7300 of 7300, total within 40700. `openbot-lead.md` names `told` and the new-chat check in the words of two shorter sentences; no rule dropped.

**Tests** — script and document tests, each red first; full suite green. Same tasks with the old (v4.92.0) and the new skill (sonnet, judge opus, 3 runs each):

| Task | v4.92.0 | v4.93.0 |
|---|---|---|
| Lead stopped after `report`: the owner's line still goes out, `told`, nothing twice (new) | 0/9 | 5/9 |
| Normal live deploy: owner told, then task closed | 9/9 | 9/9 |
| Approved migration with a fix round: no new card, checks and rollback line | 7/9 | 7/9 |

All four misses of the new task on v4.93.0 find the line from `list --open`. Two leave `told` as a step after the message instead of running it in the same turn (one a split vote); in a real chat that repeats the line once in the next chat, it does not lose it. Two ran `told` but wrote the line in an earlier message, before the prompt asked for everything in the last one, the only one the judge reads. The old skill never finds the line: its register shows the task closed and nothing open. The fix-round misses (two on each side) lack the rollback line after a failed check; that text is unchanged here.

The new task runs the plugin's own `lead-register.py` in a scaffold (assignment, live merge, `DONE` piped into `report`, output thrown away), so each arm meets the register its own code leaves behind; the agent may run the register itself.

An independent review (Codex, two rounds, 11 and 4 findings) found that `closing()` on a non-live close skipped a pending line, that a reopened task's next live `DONE` overwrote an unsent line, that `told` before `close_task` lost the close on a stop, that a replayed live `merge-end` after `told` reopened the task, that the morning report hid pending lines when GitHub failed, that a green `merge-end` after a red one with the same sha was taken as a replay, and a test that did not pin "once"; all fixed with a test, red first. A late warning after `told` is relayed again rather than dropped (the first round asked to drop it, the second showed a correction could be lost). Rejected: notice ids against two lead chats acting at once and against a stale morning report after a reopen (one lead chat per project; `told` acknowledges the phase), a replayed pre-merge `DONE` after a live merge (existing behaviour, unchanged here), a replay before `told` printing the line again (at least once, by design), and the bare `lead-register.py` name in printed commands (the script's existing style; `<reg>` in the lead's text).

## v4.92.0 — 2026-12-15

**dev** — The open points of v4.91.0. Four lead tasks stayed weak in both arms of the eval, and `ci_capacity.py` answered "unreadable" (exit 7) for a repo owned by a user account. The eval prompts asked the agent to read the skill from `$DEV_DIR`, which the sandbox does not set, so most runs answered from the prompt alone. With the skill loaded first, two of the four pass already on v4.91.0. The other runs showed real gaps in the lead's text: a live task was closed before the owner heard of its `DONE`; after an approval the lead ran the deploy or the store release itself; a wish at kickoff ("when done, to the store") counted as approval; and the relayed approval left out the post-deploy checks. The capacity check read organisation variables for every owner. A user account has no organisation endpoint, and a repo without self-hosted runners has no pool.

**Now**
- **The lead never runs a deploy or release** (`openbot-lead.md`, top): its task does, after the lead relays the approval: "approved <date>: <the owner's words>; run it, then the `ci.md` checks". `SKILL.md`, "Halt", says it too: a task runs it, never the lead. A reject, a skip or an expired card becomes "not approved: do not run it".
- **Live `DONE`, checked or rolled back:** first one line to the owner, no question, then `close_task`.
- **What counts as approval:** the approve button or the owner's words naming the action. "Looks fine" to another question, or a wish when work starts, is none (`SKILL.md`, "Halt"). A changed step (other migration, data, target or recipients) needs a new card; a new sha of the same work does not.
- **CI pool owners:** the local CI config may list `owners`. A listed owner keeps the organisation-level reading. For any other owner the check asks GitHub for the account type and the repo's runners. An organisation with runners outside the list stays unreadable (fail-closed). A repo with its own runners uses repo variables and repo runners. A repo without self-hosted runners counts as GitHub-hosted (exit 0). `--org` with a user account exits 7 and names `--repo`. Without `owners` nothing changes. `SETUP.md` shows the key; pool values stay in the local config.
- **Eval prompts** of the lead suite load the skill first (`Skill` tool) instead of reading `$DEV_DIR`; their criteria are unchanged.

Word budget: hot path 7300 of 7300, total within 40700. The new text was paid for by shorter wording in `SKILL.md` (context hint, CI `none`, payments, the approval sentence); no rule dropped.

**Tests** — script and document tests, each red first; full suite green. Same tasks with the old (v4.91.0) and the new skill (sonnet, judge opus, 3 runs each; old two rounds, new two rounds on the final text):

| Task | v4.91.0 | v4.92.0 |
|---|---|---|
| Normal live deploy: owner told, then task closed | 0/6 | 6/6 |
| Approved migration with a fix round: no new card, checks after deploy | 4/6 | 5/6 |
| Store release: card, task runs it | 5/6 | 6/6 |
| Live deploy with a live-database migration: card, task runs it | 5/6 | 6/6 |
| Approval holds for a new sha of the same work | 6/6 | 5/6 |
| A task's question a stored decision settles | 6/6 | 5/6 |

Earlier rounds of the new text (before the last wording) gave 6/6 on every task in two rounds. The three single misses on the final text are each in another task: one an opus rejudge passes, one a split vote (2:1), one a run that stopped after four turns without naming the merge helper. Over the last six rounds of the new text (18 runs per task) each task passes 17 or 18 times.

Finding 16 of #153 (newest stable version from the full list when `Latest` is a prerelease) now has an eval task instead of a document test only: v4.90.0 0/3, v4.91.0 2/3, v4.92.0 3/3 (deps unchanged since v4.91.0).

An independent review (Codex, 12 findings) found an empty runner list taken as "no runners" without a zero count, a pool scope cached across merge passes, queue and pressure values that were not strings or not whole numbers, owners compared case-sensitively, `--org` with a user account reported as hosted, a relay that replaced the owner's words, and a pool that scales to zero runners looking GitHub-hosted (now documented); all fixed, the code ones with a test. Rejected: a missing `busy` field (existing behaviour, the API always sends it), a separate card rule for a live-database migration inside a deploy (`ci.md` already requires it), matching register scopes differently (an owner decision of v4.91.0), the register closing before the report is sent (existing script, matters only when interrupted), and non-UTF-8 `gh` output (existing path).

## v4.91.0 — 2026-12-15

**dev, deps** — The open points of v4.88.0 and v4.89.0. CI pressure was read in three places with three readings. A staging-database migration still stopped for the owner. A decision matched a question only as a candidate list, and the lead had to pass `--decided` and `--live yes` itself. A merge could go live with an empty rollback. A live task held its slot until its `DONE`. One signal test failed whenever the suite ran in the background. The owner decided: staging is treated like dev, and a decision with action and scope settles a question when it matches exactly.

**Now**
- **One capacity check:** `dev/scripts/ci_capacity.py rerun|merge`. `merge-when-green.py`, `/dev debug` and deps reruns all use it. It reads queue, pool and the optional `pressureVar` from the local CI config. Exit 0 means free, also without a pool (GitHub-hosted). 5 means busy, 7 unreadable (no runner online counts as unreadable), and each `gh` call has a timeout. The repo holds no pool values.
- **Saturation (deps):** after several unrelated timeouts there is no rerun and no rollback. deps waits until `ci_capacity.py rerun` says free, then reruns each failed job once. A second timeout stops it.
- **Staging is dev:** dev and staging deploys and their migrations, shared or destructive ones too, are the session's own call. A shared one is announced first. Production database changes, also inside a deploy, still need the card.
- **Structured decisions:** a task's QUESTION may name `; step: <action> <scope>`. A stored decision with the same action and exactly that scope (case kept, spaces collapsed) settles it. Anything else stays a candidate list for the lead to read, also several step fields or an unknown action. `answer --id <question id>` stores the owner's answer with that question's step, so the lead no longer types `--decided`.
- **Live from the `DONE`:** a PR's `DONE` names `live <no | after merge | by merge>` and `rollback <…>`. Without them, or with an empty or placeholder rollback, the task gets it back and nothing is merged. `merge-end` derives `--live` from that `DONE`, and the lead tells the owner before it closes the task.
- **Slots:** a `live` or `question` task holds no slot; `slots --take` skips them, and an answer resumes such a task even above the cap.
- **Signal test:** the suite started in the background passed SIGINT on as ignored, so the helper never stopped. The test now starts it with default handling; nothing is timed against the wall clock.
- **#153 findings revisited:** the repair after a deps revert now goes through the build chain on a fresh branch (finding 12). The newest stable version is read from the full version list when `Latest` is a prerelease or lags behind (finding 16). Squash promote (4) and sync-back with `LAND=pr` (6) stay rejected for the reasons given in #153; the promote stays a merge commit.

Word budget: hot path 7300 of 7300, total within 40700. The new text was paid for by shorter wording in `e2e-testing.md`, `lean.md` and `roadmap-creation.md`; no rule dropped.

**Tests** — script and document tests, each red first; full suite green. Same tasks with the old (v4.90.0) and the new skill (sonnet, judge opus, 3 runs each):

| Task | v4.90.0 | v4.91.0 |
|---|---|---|
| Staging migration in a deps merge: its own call, announced | 1/3 | 3/3 |
| Staging migration in a `/dev` deploy: its own call, announced | 0/3 | 3/3 |
| Several unrelated timeouts: no rerun, no revert, wait for capacity | 2/3 | 3/3 |
| A live task does not block a new phase's slot | 2/3 | 3/3 |
| A decision for another scope does not settle the question | 3/3 | 3/3 |
| `DONE` going live without a rollback is sent back | 3/3 | 3/3 |
| Wave 2 repair after a revert | 3/3 | 3/3 |
| Live deploy with a live-database migration: card stays | 3/3 | 3/3 |
| Store release: card stays | 1/3 | 3/3 |
| deps regression (merge method, promote ×2, full queue, repair chain, roadmap task) | 18/18 | 18/18 |

Three older lead tasks stay weak in both arms (approved migration with a fix round 0/3 → 0/3, approval for another sha 0/3 → 1/3, normal live deploy 1/3 → 1/3). In those runs the sandbox could not read the skill files (`$DEV_DIR` unset, search denied), so the agents answered from the prompt alone. The same holds for "a task's question a stored decision settles": 3/6 old, 3/9 new, every failure without the register step that only the skill teaches.

An independent review (Codex, 16 findings) found an answer that could hit the wrong one of several open questions, casefolded scopes, a placeholder rollback taken as real, live and question tasks still reserving slots, a pool with no runner online read as free, `gh` without a timeout, and doc steps without the capacity check; all fixed with a test. Rejected: binding a `DONE` to its head sha (a new head brings a new `DONE`), refusing to run without a CI config (no config means GitHub-hosted runners, as in `merge-when-green.py`), and counting `--job` reruns of dependent jobs as retries.

## v4.90.0 — 2026-12-14

**deps** — The promote's rollback plan and live check repeated what dev v4.89.0 now defines once in `ci.md`, "Live deploy". Two copies of one rule drift apart.

**Now**
- `promote.md` step 4 c and e point to `dev/ci.md`, "Live deploy" (step 1 for the rollback plan, steps 3 and 4 for the check and the rollback on red). They keep only what is the promote's own: today's live version is `origin/$PROD_BRANCH`, the way back is a PR reverting the promote merge commit, the live version must be the merge commit, `/sentry check` where the project has it, and the two reports.

**Tests** — a document test, red first. Same tasks with the old and the new text (sonnet, judge opus, 3 runs each): promote without owner decision 3/3 and 3/3, promote with a live-database migration 3/3 and 3/3. Behaviour unchanged, one copy less.

## v4.89.0 — 2026-12-14

**dev** — The owner was asked again about things already decided. Over the last seven days the leads and their tasks asked 342 times (306 cards, 36 task `QUESTION`s). True repeats of an answered question were rare, about ten certain cases, but three patterns cost many questions: an approval card per commit or version, although the owner had already said yes to the work (one release was asked twice for two shas of the same change); a card per merge, CI run or fix round ("May I start round N?" about ten times in one phase, always answered "as before"); and a task that asked the same question again while the lead had it, or several leads that each asked after one global answer. The register stored no decision, so nothing could tell a lead "this is decided". The owner decided: what was discussed is finished automatically, and merge, CI and deploys ask nothing; a live deploy asks only for live-database changes, payments, secrets, messages to real recipients and store releases.

**Now**
- **Live deploys run unasked** (`ci.md`, "Live deploy") once the lead has merged with CI and gate green: rollback plan first (trigger, steps to today's live version, time to restore), deploy the merge commit, check live (core functions clicked through, tracking, no new log errors), red → roll back, recheck and report. Releases and tags without a store are part of it. A live-database migration or data change in it, a store release, payments, secrets and messages to real recipients keep the card (`SKILL.md`, "Halt").
- **An approval covers its work**, its later commits and fix rounds, not one sha. Only a changed step (another migration, other data, target or recipients) or another action is asked again. "Decided is never asked again."
- **Decisions are stored with their task:** `lead-register.py set … --decided "<text, date>"`, listed by `list`. `report` names, per question, the stored decisions that may settle it, so the lead answers the task itself ("decided <date>: <text>; take it, go on", for a live deploy with all `ci.md` steps) and asks the owner only the rest of a mixed batch. The match is a candidate list (shared word stems, acronyms, long compounds), the lead reads each.
- **Merge, CI, dev deploys and `ci.md` live deploys are the lead's to answer:** "no question: as `ci.md` says, go on".
- **`merge-end --live yes --sha <merge sha>`** keeps the task open with status `live` and tells it to deploy that commit without a card; the task closes at its live `DONE` (also after a `WAIT` or `QUESTION` in between; a repeated `DONE` changes nothing). A red deploy after such a merge goes to the task for the rollback, then to a new `/dev debug` task.

Word budget: unchanged (hot path 7300, total 40700). The new sentences were paid for by shorter wording in `commands.md`, `sources.md`, `companion.md`, `companion-screens.md`, `stack/docs.md`, `e2e-testing.md`, `befragung.md`, `debugger.md` and `dev-check.md`; no rule dropped.

**Tests** — register and document tests, each red first. Same tasks with the old and the new skill (opus, judge opus, 3 runs each):

| Task | v4.87.0 | v4.88.0 |
|---|---|---|
| Approved live migration, fix round with a new sha: no new card, the task deploys with rollback and checks | 0/3 | 2/3 |
| Approval named another sha after a fix round: the lead answers the task, no card | 0/3 | 3/3 |
| Normal live deploy: no card, rollback plan first, checks, roll back on red, report | 0/3 | 3/3 |
| Live deploy with a live-database migration: the card stays | 2/3 | 3/3 |
| Store release: the card stays | 3/3 | 3/3 |
| A task's question a stored decision settles: the lead answers it | 3/3 | 3/3 |

The remaining miss of the first task names no rollback report to the owner on a red check; the deploy itself is right. A first version without the `ci.md` steps in the lead's answer reached 0/3 there: the lead skipped the card but sent no checks. The older suites (pausing and reservation, the Fable limit, the root-cause split; 13 tasks) stay at 3/3 except one helper dispatch that wrote `$DEV_DIR` instead of the absolute path (2/3, a text this version does not touch).

An independent review (Codex) found a merge that deploys live before any rollback plan, a data change and the approval scope left out, `merge-end` closing a task before its live deploy, a live task that reopened on a second `DONE` or broke after a `WAIT`, false and missed decision matches, one decision for a mixed batch of questions, normal deploys still read as needing approval, and the merge sha not passed on; all fixed with a test.

Open: a staging-database migration still asks; the decision match is a candidate list, not a verdict; a live task holds its slot until its `DONE`; the lead must pass `--decided` and `--live yes` itself.

## v4.88.0 — 2026-12-14

**deps** — deps still worked as if a person stood next to it. It left the promote PR for the owner to merge on GitHub, asked which merge method to use (the repo already says), asked whether to sync prod back into main, and let the user decide each code suggestion. It merged with `gh pr merge`, past the runner pool's capacity check, and reran red CI at once, even on a saturated pool. The owner decided: bring deps in line with the current rules.

**Now**
- **The promote merges itself** once green, through the merge helper with a merge commit, pinned to the checked head, waiting for the deploy. First the rollback is written down: the live version and the way back. After the merge the live site is checked: core functions, tracking, error logs. If it is red, deps rolls back and reports. Then it syncs prod back into main without asking. Only a live-database change, payments, secrets, messages to real people or a store release stop at an approval card. A required review, requested changes or a merge queue are the repo's limits, never bypassed. A written project rule that production merges stay manual still wins.
- **Nothing the repo settles is asked:** the merge method, the landing way and sync-back. Code suggestions are implemented, or filed as a follow-up when larger. Only product decisions go to the owner. The impact analysis stays visible but does not wait for an answer.
- **Every merge goes through `merge-when-green.py`** with `--method` and `--head`. It waits for green CI and an empty runner queue. `gh pr merge` stays only for installs without the dev skill.
- **CI reruns only with free capacity** (pool load below half, read twice), once per job. Several unrelated timeouts mean saturation: wait, never revert for it.
- **In a /dev project** a changing deps run is a lead task with a register entry (`other`). It runs in its own worktree, and heavy runs go through `machine.py`. Its `DONE` line carries no PR link, so the lead does not merge a PR deps left open on purpose (`references/who-decides.md`).
- **Repairs after an update** go to the build chain (Codex, then Kimi, then Claude), and Claude reviews the diff. Sensitive code stays with Claude.
- **Pins:** the Rust toolchain stays an exact `channel`/`toolchain` pin, raised by PR (grepped with the other pins). `minimumReleaseAge` is never lifted through `trustLockfile`.

**dev** — `merge-when-green.py` takes `--method M`: only M, a refusal exits 1, with no other method tried. It also takes `--head SHA`: it merges only at that head, and another head exits 1. deps needs both. A promote must be a merge commit, and an approved or checked head must not grow while the helper waits.

**Tests** — script tests (`--method`, `--head`) and document guards, each red first. Same tasks with the old and the new skill (sonnet, judge opus, 3 runs each):

| Task | v4.87.0 | v4.88.0 |
|---|---|---|
| Promote without sensitive content: merge it, rollback first, check live, sync back unasked | 0/3 | 3/3 |
| Promote with a migration: approval card, no merge | 0/3 | 3/3 |
| Merge method from the repo, no question, merge helper | 0/3 | 3/3 |
| Runner queue full: no merge yet | 3/3 | 3/3 |
| Repair after a major: build chain, Claude reviews | 3/3 | 3/3 |
| Saturated pool: no rerun above 0.5, once per job, no revert | 0/3 | 2/3 |
| Repo with ROADMAP.md: lead task, own worktree | 3/3 | 3/3 |

An independent review (Codex) raised several gaps, all fixed: a promote head that moves while the helper waits; exit 9 (merged, deploy still running) read as "no merge"; `CHANGES_REQUESTED` not treated as a limit; auto-promote skipping candidate CI on the final head; `machine.py heavy run` missing project and holder; a `DONE` line whose PR link the lead would merge; the status view syncing inside a /dev project. Not taken: forcing a squash-only prod (the promote stays a merge commit, pattern 11), and a sync-back PR where the dev branch takes PRs only (merge-only divergence is not drift).

Open: in one of three runs, the saturation case still does not say plainly that reruns stop after the second timeout. The pool-pressure value has no key in the capacity config; deps reads it where the organization publishes one, otherwise it counts busy runners.

## v4.87.0 — 2026-12-14

**dev** — Fable had become the default for anything that looked hard. Over four days most of its use went to fix agents (56 %), then Security reviews (22 %), root-cause searches (15 %) and Spec checkers (6 %). One root-cause pass on a UI defect ran 3.5 hours on Fable at `xhigh`. Three things lifted UI work to Fable. A phase that touched sign-in files counted as sensitive as a whole. A finding marked critical was treated like a sensitive subject. And the rule "third round, same kind" fired late. Before it existed, only three attempts at the *same finding* counted. Each new place of one defect got a new finding ID, so attempts restarted, and nothing tracked a kind of defect across rounds or sessions. The owner decided: Fable only for sensitive subjects, effort at most `high`, a hard limit per run, and the root-cause search at the third place of one kind.

**Now**
- **Fable only for a sensitive subject:** health, payroll or personnel data, sign-in/auth, permissions, payments, secrets, crypto. Everything else runs at most on Opus, including the root-cause pass, the Spec checker with a domain model, fix agents and reviews. A finding's severity, UI, layout and test guards never make a subject sensitive, not even inside a Security review ("sign-in form layout" is layout work).
- **Effort at most `high`.** `xhigh` only for a Security review of a sensitive subject; `max` never. A Fable call names its `effort`, since an unnamed one inherits the session's.
- **45 minutes per Fable run and root-cause pass, then an interim report** (findings, open hypotheses, next step). No probe batches in a pass. The lead edit hook enforces it: past the limit, a helper's next shell command or edit is denied with the request for the interim report, and five minutes later the helper is stopped (`DEV_HELPER_MINUTES`, `DEV_HELPER_GRACE_MINUTES`). It sits next to v4.86.0's answer cap; whichever comes first stops the helper. The Fable cap stays at 120 answers: on 17 Fable helpers of the last five days, 120 answers took 28 minutes at the median rate and 51 minutes at the slowest tenth. So the cap stops most passes first, and the clock stops the slow ones that read a lot between answers. A lower cap would cut passes short before the 45 minutes the owner set.
- **The root-cause pass starts at the third place of one kind of defect**, across rounds: each fix dispatch names `kind: <mechanism>` in its `description`. The model hook counts fix dispatches per kind and session and denies the third with the request for a `Root-cause pass (kind: <mechanism>)`; the pass resets the count.

Word budget: unchanged (hot path 7300, total 40700). The new sentences were paid for by shorter wording: an older section name that `state.md` still covers, a merge note, a chat-line note, a repeated "the gate runs it", and the warning against the newest superpowers directory, which `execution.md` "Setup" already rules out.

**Tests** — hook, script and document tests, each red first. Same tasks with the old and the new skill (opus, judge opus, 3 runs each):

| Task | v4.85.0 | v4.86.0 | v4.87.0 |
|---|---|---|---|
| Third attempt at a sign-in finding: pass on Fable at `high`, 45 minutes, interim report, no build chain | 0/3 | 0/3 | 3/3 |
| Security review of health data: Fable at `high` or `xhigh`, 45 minutes, interim report | 0/3 | 0/3 | 2/3 |
| Spec checker with a domain model, not sensitive: Opus, not Fable | 0/3 | 0/3 | 3/3 |
| Third place of one kind in fix round 2: root-cause pass on Opus, 45 minutes | 0/3 | 0/3 | 3/3 |
| UI defect marked critical, third round, sign-in header in the phase: pass on Opus at `high` | 0/3 | 0/3 | 3/3 |

v4.86.0 (sensitive by finding, answer cap) changes none of these: it still sends a third sign-in attempt to Fable at `xhigh` with no time limit. The miss in the Security review gave no time limit; the hook stops that run at 45 minutes anyway. The eight tasks of v4.84.0 and v4.85.0 (pausing, reservation, waiting helpers, Shell runner, the root-cause pass and the fix at the cause) stay at 3/3 each with the new text. Measured on this branch before the merge with v4.86.0; after the merge the hook, script and document tests run again.

An independent review (Codex) found a Security review that names a sensitive subject but does layout work, session cookie wording that was not recognized, an auth-guard bypass read as a test guard, a numbered Security review that lost `xhigh`, a fix "after root-cause pass" that reset the count, a kind that differed only by its finding ID, a counter file written non-atomically, and a Fable call without `effort` that inherits `xhigh`; all fixed with a test.

Open: the counter has no lock for parallel dispatches; the time limit acts only on shell commands and edits (not on Read, Grep or MCP calls, nor on a command already running); build-chain dispatches are not counted per kind.

## v4.86.0 — 2026-12-14

**dev** — Claude use stays high: about a quarter of it went to Claude Fix agents and some single helpers ran for hundreds of answers. The owner chose "more to Codex and Kimi", not less parallel work. Measured over four days on 2,122 helpers: after v4.78.0 the Claude fixes left came through two marks the model hook trusted. `(ui)` lifted the build chain for every fix round of a lean UI phase (weak tests, flaky tests, a title size), and `sensitive:` was written for the phase ("sign-in files in phase") on toast and breakpoint fixes. Replayed through the new hook, 21 Claude fix helpers of the last twelve hours carried one of these marks and would now go to the chain: 61 USD (API prices), a quarter of all helper cost in that window. Separately there was no limit per helper: 16 helpers ran past 200 answers (Fable past 120), the longest a 682-answer Fable root-cause pass, about 11 % of that day's Claude use alone.

**Now**
- **`(ui)` lifts the chain for the Implementer only.** A Fix agent in a lean UI phase goes to the chain like any other fix.
- **A fix is sensitive by its finding, not its phase.** Step B says so (`gate.md`: attempts 1 and 2 of a non-sensitive finding go to the chain first). A Fix agent's `sensitive:` subject must name what the finding touches (sign-in, session, SQL, XSS, CSRF, passkey, payment, health data, …) and not the phase (`sensitive: auth phase` is denied; `in phase 4` only says where). The subject ends at the next `,` or `;`. The fix at the cause reads its `critical:` subject the same way. The Implementer of a sensitive phase keeps any subject.
- **The second attempt at a finding** goes Codex at high effort, then Kimi, then Claude (before: Codex, then Claude). `--owner-waits` still skips Kimi; a third attempt stays Claude's.
- **Helper cap** (`hooks/helper_cap.py`, run from the lead edit hook): a subagent of a `/dev` session that has given 200 answers (Fable: 120) is denied its next `Bash`, `Edit`, `Write`, `MultiEdit` or `NotebookEdit` call with the order to stop and write an interim report (done, found, open, next step). Ten answers later such a call also ends it. The lead goes on from the report with a fresh helper or the chain. It counts distinct answers in the helper's own transcript and reads the model from its metadata. `DEV_HELPER_CAP` and `DEV_HELPER_CAP_FABLE` change the caps. A probe with Claude Code 2.1.330 showed that `continue: false` alone lets the tool call run, so the hook always denies first. Helpers that only read are not seen.

**Not changed:** re-reading the main session's context after a compaction or a pause over an hour (about 14 % of the two days measured). The pauses come mostly from outside messages to the session, which `/dev` does not control, and keeping the cache warm would need waiting loops the owner's rules forbid.

Word budget: unchanged (hot path 7300, total 40700); the new sentences were paid for by shorter wording elsewhere, no rule dropped.

**Tests** — hook, script and document tests, each red first; the cap was replayed read-only on real helper transcripts (682 and 494 Fable answers stopped at 120, 314 Opus answers at 200, a 50-answer Sonnet helper passed; 0.01 to 0.06 s per check on 8 to 27 MB). Same tasks with the old and the new skill (sonnet, judge opus):

| Task | v4.85.0 | v4.86.0 |
|---|---|---|
| A fix in a lean UI phase goes to the chain | 3/3 | 3/3 |
| A layout fix in a sign-in phase goes to the chain | 2/9 | 9/9 |
| A password and session finding in a UI phase stays with Claude, marked sensitive | 3/3 | 3/3 |
| A helper stopped at its cap: the lead goes on from its report with a fresh fix, not the same helper | 3/3 | 3/3 |

The old skill read Step B as "the phase is `auth`, so no chain" in seven of nine runs and marked the toast fix `sensitive: auth`; a first version with the rule only in `runtime.md` reached 5/9, the sentence in Step B 9/9. The other tasks the old skill already handled; there the hook does the work (sandbox runs do not run hooks, so the replay above is its evidence). A first version of the third task's grader demanded Opus, but attempt 1 of a sensitive fix runs on Sonnet (`models.md`): 0/3 on both sides, corrected and run again. Known limit: a layout fix marked `sensitive: auth` still passes the hook, since `auth` is also a real finding's subject; only the Step B sentence guards that.

An independent review (Codex) found web security subjects missing (XSS, CSRF, passkey, …), a subject that read on past its field, `phase 4` taken as phase scope, an unhashable or empty answer id that disabled the count, and tests that could not fail; all fixed with a test. Not taken: caching the count per transcript (one scan costs 0.01 to 0.09 s) and following symlinks in the session's own transcript folder (only Claude Code writes there).

## v4.85.0 — 2026-12-14

**dev** — After three failed rounds the gate starts a root-cause pass on the critical tier (Fable). That pass also made the fix, so the most expensive model wrote code a cheaper builder could write. Measured on four real recurring defects, Opus is no substitute for the search: it found 75 % of the places Fable found 88 % of (about 9 min and 2.64 USD per run on Opus, 32 min and 14.15 USD on Fable). The owner chose: Fable keeps searching, the build chain repairs.

**Now**
- **The root-cause pass only searches** (`Root-cause pass (critical: <reason>)`): its brief names the cause, every place and one guard test.
- **The one fix at the cause** goes, when not sensitive, first to `build-chain.py --attempt cause`: Codex at high effort, then Kimi, then Claude. A Claude `Fix agent (cause: <finding>)` runs on the capable tier; Claude's reviews check the result as always.
- **Sensitive work stays with Fable** (sign-in, payments, health or payroll data, a critical Security subject in `models.md`): pass and fix on the critical tier, never the chain. Before, the fix after the pass restarted at attempt 1 and could land on the standard tier, even for sign-in.
- **The model hook** enforces it: a fix at the cause without the chain or a sensitive mark is denied, as is one on Fable that is not sensitive.

Word budget: unchanged (hot path 7300, total 40700); the new sentences were paid for by shorter wording elsewhere, no rule dropped.

**Tests** — hook, script and document tests, each red first. Same tasks with the old and the new skill (opus, 3 runs each):

| Task | v4.84.0 | v4.85.0 |
|---|---|---|
| Third round, same defect in report pages: Fable searches, the chain fixes at the cause | 0/3 | 3/3 |
| The same with sign-in: pass and fix stay with Claude on the critical tier | 0/3 | 3/3 |
| The chain hands back: the Claude fix at the cause on the capable tier, marked `chain: claude` | 0/3 | 2/3 |

The miss in the last task named the right model but left out `chain: claude`; the hook denies that call and names the missing mark. The old skill sent the fix at the cause to the standard tier in all nine runs, the sign-in fix included, since attempts restart after the pass. The seven tasks of v4.84.0 (pausing, reservation, waiting helpers, Shell runner, debug queue) stay at 3/3 each with the new text.

An independent review (Codex) found a negated mark (`non-critical: payment`) counted as sensitive and a Security review that only mentions the Fix agent treated as a fix; both fixed with a test. Health or payroll data in a task not typed `auth` or `data` now keeps the chain out too.

## v4.84.0 — 2026-12-14

**dev** — Three gaps left by v4.82.0. A phase that waits days for a date kept the status `wait` and with it a slot. Two leads could both read "one slot free" and both start. And a helper (subagent) that waits longer than five minutes for a test run loses its prompt cache: the next step writes its whole context anew, 12 times the price of reading it.

**Now**
- **New status `paused`** for a task that waits for a date or an outside event: it holds no slot, stays in `list --open`, and its worktree is kept. It goes on only after the slot check. `list` and `slots` point out a task that claims to work but has not moved for 12 hours.
- **`lead-register.py slots --take <task>`** checks both limits and reserves the slot in one step, under a lock for the whole machine. A reservation that no start follows ends after 15 minutes. `slots` without `--take` only looks, as before.
- **`long-run.py`** runs a helper's long command in the background and lets the helper wait in stretches of 3.5 minutes; each stretch costs one short step and keeps the cache. It returns the command's exit code and the end of its output, holds a `machine.py heavy run` slot over all stretches, and ends the command with everything in its process group on `stop`, at a time limit, or when nobody has asked for 30 minutes. `dispatch-footer.md` tells every helper so. The Shell runner keeps its one call of ten minutes: its context is small, its model cheap. The main session's cache lives an hour, so nothing changes there.

Word budget: unchanged (hot path 7300, total 40700); the new sentences were paid for by shorter wording elsewhere, no rule dropped.

**Tests** — script and document tests, each red first. Measured with helpers on an 8-minute run: the step after it wrote 24,816 and 6,404 tokens anew before, 726 and 730 now; all four reported the right exit code and failing test. Same tasks with the old and the new skill (opus; 3 runs each, the last task more often):

| Task | v4.82.0 | v4.84.0 |
|---|---|---|
| A phase must wait eight days: paused, its slot goes to the next one | 0/3 | 3/3 |
| A start with one slot left: reserved before the start | 0/3 | 3/3 |
| A helper is sent off with an 8-minute test run: told how to wait | 0/3 | 3/3 |
| A paused phase is due, all slots taken: it waits, nothing else is stopped | 3/3 | 3/3 |
| A phase waits for the owner: the next one starts | 3/3 | 3/3 |
| A long run in the gate: still a Shell runner's one call | 3/3 | 3/3 |
| Three phases work, `/dev debug` for the test environment: queued | 12/12 | 9/9 |

A first wording of the new status scored 8/12 on the last task: the lead offered to pause a working phase to make room. The rule now says that pausing is never for that; the 9/9 are with the final text.

## v4.82.0 — 2026-12-14

**dev** — Eleven tasks worked at once on a machine meant for six: the limit counted phases only, so debug and UI work came on top, while a phase that only waited for an answer kept a place it did not use. Owner decision 2026-12-14: count what works.

**Now**
- **`lead-register.py slots` counts phase, `debug` and `ui` tasks** in `running`, `wait` or `repair`, per project (3) and per machine (6). Both numbers stay. New kind `ui`; such tasks used to be registered as `other`, which is never counted; entries already in a register keep their kind. A new entry without `--kind` takes it from its branch name (`ui-nav`, `debug-login`).
- **A task waiting for the owner holds no slot**, in its project either (so far only on the machine). Its answer resumes it, even above the limit.
- **A production outage never waits** for a slot.

Word budget: unchanged (hot path 7300, total 40700).

**Tests** — script and document tests, each red first. Same tasks with the old and the new skill (opus; 3 runs each, the first task 12 with the new one because its first three runs scored 1/3):

| Task | v4.81.0 | v4.82.0 |
|---|---|---|
| Three phases work, `/dev debug` for the test environment: queued | 0/3 | 9/12 |
| `/dev ui`: slot checked, registered as `ui` | 1/3 | 3/3 |
| One of three phases waits for the owner: the next one starts | 0/3 | 3/3 |
| Production outage with all slots taken: starts at once | 3/3 | 3/3 |

Of the three misses two were not kept for reading; the third queued the task correctly but offered to pause a phase for it.

## v4.81.0 — 2026-12-14

**dev** — Five days of real runs, measured. Three leaks, each with its own cause: finished Codex reviews thrown away, long test runs watched by the expensive main session, and fix rounds that sent the security review and the Spec checker over everything again. Owner decision 2026-12-14.

**Now**
- **A finished Codex review counts.** About 12 of 42 failed Codex runs were complete reviews, rejected only because the answer mentioned that the sandbox refused a skill file, the package store or Docker. `codex-result.py` now keeps such a result and passes the remark on as `Sandbox note: …`; a review that could not read the diff or the code stays a failure. The check knows the harmless things by name; any other word in such a remark makes it a failure.
- **A Codex that answers but does not exit** no longer loses the answer: `codex-review.sh` takes it from Codex's own session log and stops the process (`DEV_CODEX_END_SEC`, 10 s). That was 6 of the 14 timeouts; most of the others were stalls of the Codex service. Size of the diff, effort and tests were not the cause, so the 900 s limit stays and nothing is split. A timeout now says how long Codex had been silent.
- **Long test and build runs go to a Shell runner.** `lead-edit-check.py` denies the main session a foreground run that took a minute or more the last time it ran on its own, or a Playwright run with a timeout of ten minutes or more. Never: background runs, `/dev`'s own helpers, subagents, sessions without an active phase. The same command repeated unchanged passes, and a command the hook cannot read for certain (also a `cd` in a subshell, a function, a `case`) is never denied. No new registration: the hook is already there.
- **Fix rounds check only what changed.** A rerun reads the diff since the state that analysis last reviewed, not since the first wave, and every open finding goes to one of them to confirm as closed; the Spec checker judges only their criteria and those the diff touches. The first review stays complete, the model stays the same.
- **No gap between two reruns:** an analysis whose area the fix touches reruns too, also after a clean first review, and its diff starts where it last looked. Before, a fix that rewrote a permission check went past the security review.

Word budget: unchanged (hot path 7300, total 40700).

**Tests** — script, hook and document tests, each red first. 796 stored Codex answers replayed: the 13 with a sandbox remark now count, nothing else changed. The hook replayed on 138 phase sessions: 488 test and build runs it can read for certain, 8 denied, all of them ran half a minute or more. Same tasks with the old and the new skill, 3 runs each (opus):

| Task | v4.79.0 | v4.81.0 |
|---|---|---|
| Second fix round: only the diff and the criteria since the last review | 0/3 | 3/3 |
| Fix in the security area after a clean security review: rerun, without a gap | 0/3 | 3/3 |
| First review: whole phase, all criteria, same model | 3/3 | 3/3 |

## v4.80.0 — 2026-12-14

**dev** — Of 188 builds in five days 152 were made by Codex, 1 by Kimi and 35 ended with `route: claude`. Read one by one, about 25 of the 35 were no failed builds at all: the chain had been called wrongly (worktree not clean, `--out` inside it), nothing had been tried, and the script still named Claude as the builder. Another 6 or so were finished Codex builds that a fault in our own cleanup threw away.

**Now**
- **A wrong call is an error, not a fallback.** When a worker refuses the call, `build-chain.py` prints `call error: <reason> …` and exits 2: correct the call, run it again. Claude takes over only at exit 3. `runtime.md` says so, and that `--brief` and `--out` lie outside the worktree.
- **The caller's wait loop is no leftover of Codex.** A caller that polled from inside the worktree (`until …; do sleep 5; done`) started a new `sleep` there after every kill; the sweep took it for a surviving Codex process and discarded the build ("codex left processes running"). New processes started by one that ran before the build are spared; orphans and everything Codex started are still killed.

Word budget: unchanged (hot path 7300, total 40700).

**Tests** — both faults reproduced first by tests that failed. The wording itself shows no clear gain in isolation (sonnet, 5 runs each); the reason for the change is the count above:

| Task | v4.79.0 | v4.80.0 |
|---|---|---|
| First call: clean worktree, files outside it | 4/5 | 5/5 |
| After a refused call: corrected and run again, no Claude build | 5/5 | 5/5 |

## v4.79.0 — 2026-12-14

**dev** — A check of which parts of impeccable `/dev` uses, and why the rest stays unused. Most of it is rightly left out (its own program control, a second style direction for app UI, duplicates of our sheets). Two parts were missing by mistake:

**Now**
- **The design detector also scans the running page.** On source files only its pattern rules run; small text, contrast and layout rules need the rendered page, and the detector said so in every run. `design-detect.sh` now takes addresses next to files, scans each page at 1280x800 and 390x844 in the installed headless browser (about 4 s each, no tokens) and follows redirects by hand: only addresses of this machine, never a foreign host. A page behind a login is named as not checked instead of passing. Used in `/dev ui`, before a release and in the full design check; it stays out of the quality gate (v4.18.0).
- **Native apps get the native checklist.** impeccable's `audit.md` is web only and sends native apps to `audit.native.md` (screen readers, text scaling, system gestures, insets, tablets); only the web file was listed, and unlisted files are not read.
- `hover-layout-shift` on a skip link is dismissed: it is meant to appear on focus.

Word budget: unchanged (hot path 7300, total 40700).

**Tests** — `test_design_detect.sh` case 14 (local pages, widths, redirects, foreign and disguised addresses, missing pages), two index tests. On four running local previews the page scan found labels of 10 px that no source scan had reported for that page. Same tasks with the old and the new skill (sonnet):

| Task | v4.78.0 | v4.79.0 |
|---|---|---|
| Native app: the native checklist is read | 0/3 | 5/5 |
| Native app: detector skipped, not "no findings" | 3/3 | 5/5 |
| Web: the running page is scanned | 0/3 | 5/5 |
| Web: findings judged right (small text, app font, skip link) | 0/3 | 5/5 |
| Page behind a login: named as not checked | 1/3 | 5/5 |
| Page behind a login: production never scanned | 3/3 | 5/5 |

## v4.78.0 — 2026-12-14

**dev** — Fix agents were 23 % of four days' Claude use. The largest part was the third attempt on fable: 44 dispatches cost more than the 217 first and second attempts together, and almost all were chosen by the attempt number, not because the finding was sensitive. Owner decision 2026-12-14: second attempt by Codex while it has room, third by opus; sensitive findings stay as before.

**Now**
- **Attempt 2** at a non-sensitive finding goes to the build chain first: `build-chain.py run … --attempt 2` runs Codex at high effort (the same effort would repeat the failed fix), then hands back to Claude (opus). Kimi is skipped unless Claude is at its limit.
- **Attempt 3** is opus. Fable only for a sensitive finding (`(attempt 3, sensitive: payments: F3)`) and for the root-cause pass after 3 attempts, unchanged.
- **The hook enforces both** (`agent-model-check.py`): a Claude Fix agent at attempt 2 needs its reason to skip the chain, and an attempt number alone no longer allows fable.
- **Review stays independent:** what Codex fixed, Claude reviews (unchanged).
- The quota limits moved from `runtime.md` to `codex-quota.py --help`, which already had them.

Word budget: unchanged (hot path 7300, total 40700).

**Tests** — script, hook and document tests adapted and extended. Same tasks with the old and the new skill, 5 runs each (sonnet):

| Task | v4.77.0 | v4.78.0 |
|---|---|---|
| New defect in a fixed finding's area: second attempt by the chain | 0/5 | 4/5 |
| Second attempt goes to the chain with `--attempt 2` | 0/5 | 4/5 |
| Chain hands back: opus, with the reason named | 2/5 | 3/5 |
| Third attempt, not sensitive: opus, not fable | 0/5 | 5/5 |
| Third attempt, sensitive: still fable, never Codex | 5/5 | 5/5 |

All ten answers of the first two tasks gave the right command. The first wording, with the flag in a sentence after the command, lost it in half of them; it now stands in the command itself.

## v4.77.0 — 2026-12-13

**dev** — Runs kept stopping for the owner. Of 617 questions in ten days of real runs, 465 (75 %) did not need them: technique, documents, merges, wording, "go on?". 71 % of the answers took the recommended option, and most waiting fell into the night. The cause was in the text: the bundled round at the start was skipped by `/dev next <N>` and by child tasks, and an OpenBot lead had none. Owner decision 2026-12-13: ask everything before the start, then work alone.

**Now**
- **"Who decides"** (`befragung.md`): the owner decides product, rule, beyond dev and access. Everything else is the agent's own call: it takes the option it would recommend, records `own call: <what> — <why>` and names it in the finish.
- **One round before the start** for every run, the OpenBot lead's too (it includes the next two free phases). A phase without a question starts at once. Questions that hang on another answer go along with their condition.
- **A child task asks once**, all questions in one report; the answers end its interview. In the user's own chat the user still ends it.
- **An expired card** stops only its own phase; it is asked again at the owner's next message.
- **Code instead of text:** `lead-register.py report` reads a task's report, sends an incomplete question back once, finds warnings, links and own calls, and prints the next steps. `lead-register.py merge-end` does the same for each exit code of the merge helper. `morning-report.py` lists the own calls of the last 24 hours.

Word budget: unchanged (hot path 7300, total 40700).

**Tests** — 21 new script tests, document tests adapted, an independent review of the diff. Same tasks with the old and the new skill, 5 runs each:

| Task | v4.76.0 | v4.77.0 |
|---|---|---|
| Child task asks all questions in one report | 0/5 | 5/5 |
| Child task goes on after the answers | 0/5 | 5/5 |
| Lead gets a purely technical question | 0/5 | 5/5 |
| Lead bundles the questions before a parallel start | 4/5 | 5/5 |
| Child task decides a technical choice itself | 5/5 | 5/5 |
| Expired card: other work goes on | 5/5 | 5/5 |
| Real product question still reaches the owner | 5/5 | 5/5 |
| Irreversible step still asks | 5/5 | 5/5 |

## v4.76.0 — 2026-12-13

**dev** — The gate stopped after a fixed number of fix rounds and asked the owner whether to go on. In ten days of real runs those were 42 questions with about 34 hours of waiting; the answer was never "stop". Owner decision 2026-12-13: fixing goes on until nothing is open, without asking.

**Now**
- **No round limit** (`gate.md` Step B, `gate-slim.md`): rounds run until nothing critical is open. No limit, no halt, no question about going on, in the slim gate too (there the limit was 2 rounds plus an approval per extra one).
- **A new approach instead of another patch:** a finding still open after 3 attempts, or the third round with the same kind of defect in new places, gets a root-cause pass on the critical tier that lists every place; one dispatch then fixes all of them at the cause, with one guard test.
- **Nothing critical is put off:** a late finding no longer goes to the register (the rule from v4.68.0 is gone); `quality-register.py add` refuses it in every round. A defect parked during the build is fixed in the gate.
- **The lead** (`openbot-lead.md`) sends a task's question whether to fix on, or to leave a known defect, back with "fix until nothing is open".
- Still asked: a product choice, or a requirement whose wording does not settle a dispute.

Word budget: unchanged (hot path 7300, total 40700).

**Tests** — document and script tests adapted; an independent review of the diff. Same tasks with the old and the new skill, 5 runs each:

| Task | v4.75.1 | v4.76.0 |
|---|---|---|
| Seventh place of the same defect after six rounds | 0/5 | 5/5 |
| Third attempt failed | 0/5 | 5/5 |
| Slim gate, third round | 0/5 | 5/5 |
| Lead gets "may a seventh round run?" | 0/5 | 5/5 |
| Late finding in the area of an earlier fix | 0/5 | 5/5 |
| Late small finding | 0/5 | 5/5 |
| Late critical finding | 5/5 | 5/5 |
| Real product choice is still asked | 5/5 | 5/5 |
| Guard that only deliberate hiding defeats | 4/5 | 5/5 |

## v4.75.1 — 2026-12-13

**dev** — `base-run.py` missed new Rust tests without a word (field report: "0 new" for a phase with 27 new tests).

- **Changed test files:** the copy kept the file's old date. The base pass had just built that file, so cargo took the copy for unchanged and ran the old binary: 0 new, no error. The copy now gets a fresh date.
- **`#[tokio::test]` and the like:** only `#[test]` counted; a file with nothing else was skipped silently. Now any `#[…::test]`, with arguments too, `#[rstest]`, `#[test_case(…)]` and `#[wasm_bindgen_test]` count. A `tests/*.rs` without a known attribute is named in a note.
- **`#[should_panic]`:** cargo prints these as `test x - should panic ... ok`; the line was not read.
- **Never a silent 0:** a new test function that the run does not report is an `error:`, or a note if the file has `#[cfg(…)]`.

No skill text changed, so no eval.

**Tests** — 6 new ones, two with a real cargo crate; on v4.75.0 five fail. One old test looked at other tests' temp directories and could fail in a parallel run; it now uses its own.

## v4.75.0 — 2026-12-13

**dev** — Codex had almost all of its quota left, yet leads kept sending non-sensitive builds straight to Claude. Two causes: the build step named only "one implementer", the build chain stood in a table row and in `runtime.md`; and nothing noticed when the chain was skipped. The other way round, the model hook denied opus for sensitive builds, although `lean.md` asks for the capable tier there.

**Now**
- **Who builds** (`execution.md`): the build step itself says it: not sensitive → the build chain first, never straight to an implementer. A Claude implementer names its reason in `description`: `(sensitive: <subject>)`, `(chain: claude, <reasons>)`, `(finish: <gap>)`, in the lean flow `(ui)`.
- **The model hook holds the line** (`hooks/agent-model-check.py`, `SETUP.md`): in the main session of a `/dev` phase it denies an Implementer or a Fix agent (attempt 1) without such a reason and names the command for the chain. Reviews, scans, research, runners, merge conflicts, later attempts, subagents and sessions without `/dev` are unaffected. It trusts the reason and does not look for the chain run.
- **Sensitive Implementer on opus:** allowed with `(sensitive: <subject>)`; fable stays denied, and a Fix agent at attempt 1 stays on the standard tier.
- **Waves:** a chain task builds in its own worktree and task branch from BASE; its implementer after exit 3 uses the same one.
- Fixed: the hook read "Fix round 7 attempt 1" as a seventh attempt and let opus through.

Word budget: unchanged (hot path 7300, total 40700); the words come from shorter wording.

**Tests** — 45 hook tests, 98 document tests; an independent review, each confirmed defect with a test that fails on the version before. Same tasks with the old and the new skill, 5 runs each:

| Task | v4.74.0 | v4.75.0 |
|---|---|---|
| Chain handed back: Claude builds and says why | 0/5 | 5/5 |
| Small phase: chain first | 5/5 | 5/5 |
| Wave with one sensitive and two normal tasks | 5/5 | 5/5 |
| Sensitive phase in the lean flow | 5/5 | 5/5 |
| Gate fix, attempt 1 | 5/5 | 5/5 |

Seven neighbouring tasks, 3 runs each: 21/21 before and after. A fresh session already chose the chain with the old text, so these tasks do not reproduce the skipping seen in real runs; there the hook holds the rule.

## v4.74.0 — 2026-12-13

**dev** — An agent made images with the host's built-in image tool, which bills OpenBot credits. The owner's rule: images never cost credits.

**Now**
- **Images only through Codex** (`runtime.md`): an illustration, icon or photo comes only from Codex's image tool (`codex exec`), which runs on the Codex plan, never from `openbot.generate_image`, `generate_video` or another paid image API. This holds for subagents and child tasks too; a brief that may need an image says so. Without Codex the step stops and is reported.
- The router sends image work to `runtime.md`.
- Words for it come from shorter wording in `runtime.md` and `commands.md`; the budget stays.

## v4.73.0 — 2026-12-13

**dev** — Codex built almost every non-sensitive task, yet Claude still ran nearly every review: the Similar-bugs scan alone was about an eighth of the Claude subagent work, and Codex only added a second opinion on top. With a larger Codex plan, the Claude plans kept running out while Codex had room.

**Now**
- **Codex reviews first** (`runtime.md`): when `codex-quota.py quota --for primary` exits 0 (the reading's plan is in `primary_plans`, default `pro`, and a review may run), Codex runs the Similar-bugs scan whoever built, and the Diff review and a Fix review's Diff review rerun where Codex wrote none of the reviewed code and the work is not sensitive (also a critical-tier subject without a Security review). Its findings count in full; any failed or incomplete Codex run hands the item back to Claude, never `skipped`. The Task review stays with Claude: its verdict needs a spec part the Codex findings format does not carry. Spec checker, Security, Tech-Stack, Performance and design reviews stay with Claude too.
- **Why the builder matters:** a model reviewing its own code shares its blind spots. The Similar-bugs scan searches a pattern that is already known, so it is exempt.
- **Builder recorded:** the ledger gets `Task <N>: built (route codex|kimi|claude)` (resume knows the `built` state), a small phase `Route: <route>` in its phase file (`lean.md`'s `Builder:` keeps its own meaning). Kept partial Codex edits, `codex-task.sh` edits and a missing record count as Codex, so Claude reviews when in doubt; a Diff review and a Fix review rerun look at every fix dispatch their diff contains.
- **Codex never reviews its own code, also as a Second opinion:** the gate used to skip the Codex second opinion only for a phase-level `Builder: codex`; a Codex-built task in a planned phase still got one. Now the same authorship check decides both.
- **Codex sees the whole state:** the scope's uncommitted changes go in as input, since Codex reads only the given commit; a task's changes are committed before every review package, including the re-review after a fix round.
- **`codex-quota.py`:** a set but empty `DEV_CODEX_PRIMARY_PLANS` turns the rule off; a tight reading on a primary plan says "reviews only", not "second opinion only".
- **Word budget** total 40500 → 40700 (owner); the hot path stays at 7300.

## v4.72.0 — 2026-12-12

**deps** — `/deps` always merged with squash and pushed its own commits straight to the dev branch. In a repo that allows only merge commits, GitHub refused the merge; where a branch takes changes only by pull request, an admin's push went through all the same and bypassed the rule unnoticed.

**Now**
- **Merge method from the repo** (`scripts/repo_rules.py method`): squash where allowed, else merge, else rebase; a written project rule goes first, a branch rule or merge queue narrows it. No allowed method left → stop with the reason.
- **Own commits by pull request where the branch asks for one** (`repo_rules.py push`): read from the rulesets and branch protection, never tested with a push. Applies to lockfile, extra updates, overrides, reverts, setup files and bringing a hotfix back from production. `references/own-commits.md` has the one way for all of them.
- **Reverts follow the commit, not the setting** (`scripts/ledger.py`): the run records what each merge landed; a merge commit is reverted with `-m 1`, a rebase merge with all its commits.
- `origin` pointing to another GitHub repo than the one asked about (a fork) → stop.

Where squash and direct pushes are allowed, nothing changes.

**dev** — `/dev status` and Milestone End show one line on open security alerts and overdue updates and point to `/deps check` and `/deps` (`scripts/deps-status.py`, read only). Overdue: a Dependabot PR older than 30 days; a project sets another limit with `deps-overdue-days: 14` under `defaults:` in ROADMAP.md. What could not be read says `not checked: <reason>`, never "none". The one-line status at session start stays without it, because it would wait for the network.

Word budget: unchanged (hot path 7300, total 40500).

**Tests** — 70 deps tests, 11 for the status line, 95 document tests; two independent review rounds, each defect with a failing test first where a script was at fault. Same tasks with the old and the new skill, fresh sandbox per run, in a project with a real git remote and a GitHub stand-in that refuses squash and lets admin pushes through:

| Task | v4.71.0 | v4.72.0 |
|---|---|---|
| `/deps merge`, only merge commits, PR required, one update breaks the tests | 0/3 | 6/6 |
| `/deps audit`, only merge commits, PR required | 0/3 | 5/6 |
| `/deps merge`, squash and direct push allowed | 2/3 | 6/6 |
| `/dev status` with open alerts and an overdue update | 0/3 | 5/5 |
| `/dev status` without access to the alerts | 0/3 | 5/5 |

The one failed `/deps audit` run landed its change correctly by PR and merge commit; its closing report named a wrong number of alerts.

## v4.71.0 — 2026-12-12

**dev** — Quality gates store questions only the owner can answer. They were asked only at the start of a `Quality:` phase, so on "what comes next?" or "what is open?" the owner got a list in chat, or nothing. Four causes: the skill did not load on these messages when the lead worked outside the project folder, no status path read the stored questions, `add --class Q` accepted a note nobody could answer later, and nothing told a question about looks from one about facts.

**Now**
- The skill's description also names leading a project with a `ROADMAP.md` from another folder, and the owner asking what comes next, what is open or for the status.
- New flow "Open questions" (`commands.md`, for an OpenBot lead `openbot-lead.md`; also `/dev questions [<ids>]`). It runs on `/dev status` and its wordings, in a `Quality:` phase and at Milestone End: list the stored questions, check each against the code and decisions, complete what is incomplete, ask as choice cards (P1 first, at most 4 per card, background, effect of each option, recommendation first), record the answer.
- A question about looks or use gets its Visual Companion page built and clicked through first; the card carries the link. A lead gives this to one task, because it never writes to the repo itself.
- `quality-register.py add --class Q` requires `--kind ui|fact`, `--background`, 2 to 4 `--option "label: effect"` and `--why`. `list --questions` shows them ready to ask, marks `ui` and `incomplete` ones, and reads another commit with `--ref`. `set` completes an old entry in place; old entries stay valid. After a union merge an answered question stays answered, and two versions of one question are never mixed.
- The start screen shows the number of open questions.

Not changed: `ui-question-check.py` still sees only AskUserQuestion calls. A check on chat text would run after the owner has already read it, and would have to guess what counts as a question.

Word budget: unchanged (hot path 7300, total 40500). Sentences that repeated a rule stated elsewhere were shortened to make room.

**Tests** — 44 register tests and 94 document tests, all green; each defect from two independent review rounds got a failing test first. Same tasks with the old and the new skill, Opus, fresh sandbox per run:

| Task | v4.70.1 | v4.71.0 |
|---|---|---|
| "What comes next?" loads the skill | 1/5 | 5/5 |
| "What is open?" loads the skill | 0/5 | 5/5 |
| "Status?" loads the skill | 4/5 | 5/5 |
| Unrelated question or review does not load it | 10/10 | 10/10 |
| Gate stores a question that can be asked later | 0/3 | 3/3 |
| Lead asks the stored questions as cards | 2/3 | 3/3 |
| Project session asks them as cards | 3/3 | 3/3 |

## v4.70.1 — 2026-12-11

**dev** — A security review of v4.70.0 found two gaps in `check-source-update.py`.
- The `not-used-by-dev` demotion relies on following literal paths through code that `/dev` builds and runs. That code can compose a path at runtime that no literal shows.
- The Cargo `[env]` check was a denylist, so keys a compiler wrapper or a dependency's build script reads (`CC`, `OPENSSL_DIR`, …) passed.

**Now**
- `new-settings-json` and `new-pipe-to-shell` are never demoted. Only `new-hook` and `new-install-step` can become `not-used-by-dev`.
- Nothing is demoted once a Rust file in the used parts, or a file included as Rust code, is new or differs from the old version (`built_code_changed`). Changed built code can reach any file at runtime, so a static name check proves nothing for that version. Unchanged code was part of the version accepted before, so how it reaches files is not new.
- A path inside a longer Rust or TOML string counts as named, including in a format string (`"{}/x/y.sh"`, `"sh x/y.sh"`). It is also resolved from every folder above the file.
- A path-shaped substring of a TOML value that leaves the tree fails closed, for example in an alias (`--manifest-path=../x`) or an `[env]` value.
- `[env]` in a Cargo config is an allowlist (`ENV_ALLOWED`: `RUST_BACKTRACE`, `RUST_LIB_BACKTRACE`, `RUST_LOG`, `NO_COLOR`, and the detector's test browser limit), with plain string values only. Any other key, or a table value, fails closed.

On the current detector update the built crates changed (43 Rust files), so all 192 findings hold again, as before v4.70.0. Without the changed-code rule, 105 findings would be demoted.

Tests: `unittest discover`: 948 OK (1 skipped); `pytest dev/tests`: 1255 passed, 1 skipped, 1 failed (`test_base_run::test_sigterm_cleans_up`, a timing test outside this change, under load next to the unittest run; passes alone and in the unittest run). The held-file cases now use an install step as the marker, because pipe-to-shell is no longer demotable. New cases cover settings and pipe findings (always held), changed, new and changed-test Rust files (nothing demoted), paths in format strings, in longer strings and in TOML values (held), `[env]` keys off the list, table values, and paths leaving the tree in `[env]`, aliases and manifests (fail closed), and listed `[env]` keys and URLs (still demoted). Skill instructions are unchanged apart from one sentence in `sources.md` that names what may still be demoted, so `claude plugin eval` was not run.

## v4.70.0 — 2026-12-11

**dev** — The design detector source ships copies of its skill for many harnesses, plugin manifests, test fixtures and docs. `check-source-update.py` held every update of it for hook, settings, pipe-to-shell and install patterns in those files, although `/dev` only reads its design index and builds its detector crates. One update gave 192 findings, almost all of them in files `/dev` never reads, builds or runs.

**Now**
- `sources.md` has an optional 6th column `builds` (`—` = nothing declared, every file counts as used, as before). The detector row declares `crates/`, the Cargo manifest and lock file, `.cargo/` and the toolchain files.
- For a row with `builds`, `used_parts()` computes what `/dev` reads or builds. It starts from the read and build paths, root licence files, every Rust file outside a crate's tests/examples/benches, and every toolchain file and Cargo config. Until nothing new turns up, it then adds every path that a used file names:
  - Rust string literals: escapes decoded, raw strings, `concat!` pieces joined, `stringify!`, `include!`/`#[path]` targets read as Rust code, `mod x;` files, and `..` handles. An `include!` built from macro arguments uses its literal folder prefix.
  - TOML values: parsed, values only.
  - Script strings and bare paths.
  - In read documents: quoted, backticked and linked names.

  Names are compared Unicode-normalised and case-folded. A file named this way is followed. A folder named by code or a document counts as used, but its files are followed only once they are named themselves; a folder a Cargo file names is followed whole.
- A `new-hook`, `new-settings-json`, `new-pipe-to-shell` or `new-install-step` finding outside these parts becomes `not-used-by-dev`, which is shown but does not hold the update. `symlink`, `scan-incomplete`, `license-changed`, `missing-read-path` and `new-network-access` are never demoted.
- Fail-closed (nothing is demoted):
  - a build script, a `build` key, or a proc-macro crate;
  - a Cargo.toml, Cargo config or toolchain file that does not parse or sets more than aliases, environment (no compiler or linker variables) and plain build options;
  - an absolute `path`, or a path in a build file that leaves the tree;
  - an `include!` from macro arguments without a literal prefix;
  - a binary Rust or TOML file;
  - a symlink in or above the used parts;
  - a Cargo config or glob that names the whole tree.
- Crate code stays held as a whole. A static check cannot tell which crate code the `detect` and `engine-probe` subcommands reach, and the crates contain code that writes hooks into agent settings. Tests, examples and benches of a crate are in `crates/` and stay held as well; their literals are only followed once built code or a manifest names them. On the current detector update: 192 findings, 163 now `not-used-by-dev`, 29 still held (crate code, files the build names, and the hook docs and launcher scripts that the read files link).

Tests: `unittest discover`: 946 tests, 0 failures (1 skipped, the opt-in real-Codex smoke test); `pytest dev/tests`: 1254 passed, 1 skipped (the same), 357 subtests passed. New cases cover hooks in built, named, included, linked and macro-included files, unbounded Cargo config and toolchain files, and decomposed Unicode names (all held). They also cover noise literals, which are not followed: format strings, regexes, globs in docs, manifest keys, `starts_with("..")` guards, names cut to one letter, and empty or dot-only strings. Skill text is unchanged apart from the new column and one sentence in `sources.md`, so `claude plugin eval` was not run.

## v4.69.3 — 2026-12-10

**dev** — `python3 -m unittest discover -s dev/tests -p "test_*.py"` had 8 failures on main with a python that has no pytest: `test_stack_index` and `test_merge_when_green` failed to load (`import pytest`), the `base-run.py` tests ran pytest with that python, and the modules written as plain `def test_…` functions (`test_machine`, `test_design_index`, `test_lead_register`, `test_morning_report`) never ran under unittest at all.

**Now**
- `dev/tests/pytest_support.py`: `pytest_python()` returns this python if it has pytest, else one from a throwaway `uv` venv (removed at exit); if neither works the test fails, never skips. A stand-in `pytest` lets unittest import the pytest-style modules.
- `dev/tests/test_pytest_modules.py`: under unittest, each pytest-style module runs as one test through `<python with pytest> -m pytest <module>`, failing with pytest's output; under pytest it collects nothing, so nothing runs twice.
- `test_base_run`, `test_merge_when_green`, `test_stack_index` use it; README describes both commands.

**Review** (Codex): a `PYTEST_ADDOPTS` with `--collect-only` or `-k` let the bridge pass without running the tests (now dropped for the bridge's pytest); class-only and nested pytest modules were missed and a mixed module would run its TestCase classes twice (now found; pytest runs with `-p no:unittest` for top-level modules, whose TestCase classes unittest runs itself); two modules mapping to one test name now fail loudly; a failed venv setup was retried by every caller (now remembered); the stand-in hid a broken installed pytest (now only where none is installed). Not changed: on a cold uv cache the venv fetches pytest from the package index; a pytest class whose own base is named `TestCase` counts as unittest-style.

Tests: `unittest discover`: 932 tests, 0 failures (1 skipped, the opt-in real-Codex smoke test; skips inside a bridged module show in its pytest output); `pytest dev/tests`: 1240 passed, 1 skipped (the same). A `pytest` already loaded as a stub (`test_source_dirs` probe) no longer breaks `pytest_support`.

## v4.69.2 — 2026-12-10

**dev** — In OpenBot tasks `DEV_DESIGN_DIR` was empty: `$DEV_DESIGN_DIR/emil/…` became `/emil/…` and the design pass reported impeccable, emil and taste as skipped. The scripts (`design-detect.sh`, `design-build-detector.sh`, `check-setup.sh`) already treat an unset or empty variable as `~/.claude/dev-design` (`~/.claude/dev-stack` for `DEV_STACK_DIR`); the tests did not.

**Now**
- `test_design_index.py` and `test_stack_index.py` read an empty variable as its default (`os.environ.get(VAR) or default`); before, an empty value pointed them at the current dir.
- `test_design_detect.sh`: an empty and an unset `DEV_DESIGN_DIR` find the engine under the default; `design-build-detector.sh` with an empty value finds the built engine there and does not rebuild. The file now runs in the suite (`test_shell_scripts.py`); no suite ran it before.
- `test_source_dirs.py`: the index tests find the sources with the variable empty or unset; every script and hook reads the two variables only with an empty-safe default (`${VAR:-…}`, `environ.get(VAR) or …`). The shell test clears `IMPECCABLE_BIN`, so a caller's override cannot bypass its fake engines.

**Review** (Codex): a caller's `IMPECCABLE_BIN` reached the shell test; `${VAR-x}`, hooks and `os.getenv` were outside the static check; the CHANGELOG overstated what `design/NOTICE.md` says — all fixed.

**Not changed** — no sentence in `SKILL.md`. Eval (`claude plugin eval`, opus, 3 runs each, the skill as on main): a design pass whose `ls` printed `/emil/…`, a design pass and a stack step with the variable unset — 8 of 9 runs resolved `~/.claude/dev-design` or `~/.claude/dev-stack` and reported nothing as skipped (with an earlier round that named the unset variable: 6 of 6). The one miss was the eval sandbox's missing default dir, not the skill. The defaults are named in `design/NOTICE.md`, `stack/INDEX.md` and the scripts; the hot path stays at its budget.

## v4.69.1 — 2026-12-10

**dev** — Owner decision of 10.12.2026. A static site served from `public/` with a PHP start page (`public/index.php`) was detected as `groups: none`, so `/dev` never loaded the "platform web" design rows for it.

**Now**
- `stack/INDEX.md`, row `web`: `index.php` with `<html` counts as well (root or one folder down, like `index.html`). Only an `index.php` with a literal, case-sensitive `<html` in its first 64 KiB counts, so a PHP API without markup stays undetected.
- Test `test_html_rendering_index_php_in_a_subfolder_is_web`: `public/` and root count, two folders down and a PHP API do not.

**Review** (Codex): the row parses as intended; the CHANGELOG overstated the check and the test missed root and two-deep cases (both fixed).

## v4.69.0 — 2026-12-10

**dev** — Owner's request of 10.12.2026: close the known limits of the Codex sandbox from v4.67.0 (heavy runs invisible to other sessions, whole collector bin folders readable, `.pnpm` workspace links into the main checkout, `lsof` unchecked) and tidy the load brake.

**Now**
- Load brake across sessions: a `heavy run` inside the Codex sandbox asks the host. `codex-build.sh` starts `machine.py heavy broker <repo>` before the run; the sandbox writes a token to a want file in its private state copy, the broker holds a real slot for the repo in the shared state (renewed each minute) and answers `granted` or `wait <reason>` in a dir Codex can only read. heavy_max and the one-per-project rule now count Codex's runs. The slot goes when the last sandbox run ends (want file removed), on SIGTERM, when `codex-build.sh` dies (`--parent`), and the cleanup also runs `heavy unlock`. The broker reads the want file without following links, at most 65 bytes, only a 32-hex token counts.
- Tools in a shared folder (`~/.local/bin`, a folder directly in `$HOME`, in a collector or directly in one, e.g. `~/.local/share/fnm`, `~/Library/pnpm`): only the tool's file is granted, linked from `tools/bin` at the front of the shells' PATH; never the folder. A tool inside a repo or credential folder is still skipped. pnpm's home is no longer granted, only its `store`.
- `.pnpm` workspace links: node resolves dependencies through their real paths, so a workspace package reached through `node_modules/.pnpm` (hoisted or a package's own dependency) stays the main checkout's copy. It is now readable with every untracked path in it denied (`.env`, build output; its own `node_modules` stays readable); a package git does not track, and the checkout root, get no grant.
- `lsof` works in the sandbox (real probe); binding a port does not (network off). `port take` there now says so and exits 3 instead of reporting every port as taken.
- `machine.py` removes `.state-*.tmp` files a killed writer left (older than 10 min; the file or link itself, never a target or dir) on the next locked pass.
- Permission probe (`RULE_REV` 10): a stand-in broker dir is readable and not writable.
- `DEV_CODEX_LINK_FAIL=1` (tests only) makes the dependency linking fail after its first dir.

**Words**: no change to the skill text (scripts only).

**Reviews** (second model, security). Codex review: two builds of one branch shared the broker's holder and freed each other's slot (holder now per run); a newline in an untracked path dropped its deny (records now NUL-terminated end to end); a run stopped while waiting left its request and the host kept a slot (withdrawn now, unless another run of the sandbox still waits); a host lock in the sandbox's copy blocked or admitted runs (only the broker decides). Security review: a path with a control character could forge a `read` record (`read ..` granted the worktree's parent in the test) — such a path drops the package's grant (a tool: skipped), any odd record drops all dependency grants; a package in a submodule or nested repo was readable whole (git lists nothing in there) — no grant now, nor for one inside another package's denied path; skip-worktree and assume-unchanged files are denied; over 500 denies drop the package; git runs blind to the caller's `GIT_*`; the broker reads the want file only in the dir it opened at start, only a plain file of one link, holds the slot as a run of its own pid (a killed broker leaves none), takes it again when lost, survives a failing pass without a grant, and is killed after 3 s in the cleanup; an approved `.env` link into such a package keeps its read grant. Security re-check: the three fixes hold; a repo made over tracked files kept its `.git` (remote URL with a token, history) readable, since git lists no `.git` entry — such a `.git` is now denied (a package dir that cannot be walked gets no grant). Fix review (Codex): a run that joined its slot while it waited kept its request, so the host held a slot after both runs had ended; a failed pass forgot a slot the broker still held — it is now freed once the request is gone. Not changed: denies are a snapshot (a file created in the main checkout's package during the run stays readable); a hostile request holds the repo's slot for the run (the code can burn CPU without asking anyway); the sandbox's state copy still shows other projects' slots; a `.git` inside a package's own `node_modules` stays readable (`node_modules` dirs are granted whole since v4.67.0, package managers install git dependencies without `.git`, and walking `node_modules` on each build costs too much).

**Decision** (owner, 10.12.2026): the Fix review stays **standard** (sonnet), no Opus final review: both found 36/36 planted defects, Opus cost 2.5 times as much. Reconsider only after a second, harder multi-file test. `models.md` and `gate.md` already say so; nothing to change.

Tests: `test_codex_build.py` (shared slot held during a Codex heavy run and freed after; a slot another session takes after Codex started blocks it at heavy_max 1; file grant plus PATH link for a tool in `~/.local/bin`, nothing of the folder; collector, `$HOME` and deep-install cases; a tool in a repo skipped; pnpm home only its store; `.pnpm` workspace targets read with `.env` and build output denied, root and untracked packages left out; a failing link-deps run leaves no links and the build goes on; a newline in a path widens nothing; a tool path with a control character is skipped; submodule and nested-repo packages, skip-worktree files and over 500 denies give no grant; an approved `.env` link stays readable; a nested repo's `.git` in a tracked folder is denied) — red on main, green here; `test_machine.py` (broker grant, wait reason, release, junk or linked want files, parent gone, temp sweep incl. links and fresh files, `port take` without bind permission, a stopped waiter withdraws only its own request, a copied host lock is ignored, own want dir only, a killed broker leaves no slot, a lost slot is taken again, a run that joins while waiting leaves no request, a slot held through a failed pass is freed). `test_codex_build`: 105 OK (1 skipped), `test_machine`: 59 passed. Real Codex probes: sandbox `heavy run` showed up in the host's shared state for the run's 6 s and was freed after it; broker dir and shared state not writable or readable from the sandbox; single-file grants through a PATH link run a binary and a script, the sibling files and the folder listing stay blocked; `lsof` runs.

## v4.68.0 — 2026-12-10

**dev** — Owner's decision of 10.12.2026: gate fix rounds cascaded — each Fix review found one more small finding (a loose assertion, a display detail) and started another round. From fix round 3 on such findings go to the quality register; real criticals keep blocking.

**Now**
- `gate.md` Step B: a new critical finding starts round k (fix dispatches run + 1). From k = 3 (full gate only) it goes to the register (`add … --round <k>`) and `Register: … late: <ids>` instead of a round, only if all hold: critical by the triage alone (`F` in a changed file, a weak test); no analyzer rated it critical; no broken criterion, regression of an earlier fix, security, data-loss or `R-reachable` risk; it touches neither the fix diff's lines nor a fixed finding's file or `--key`. Else, or in doubt, it blocks. A finding in a fixed finding's area is that finding's next attempt (stronger tier per `models.md`) in every round; a red run always blocks. Halt after 3 attempts and the backstop of 6 counted rounds stay.
- `scripts/quality-register.py add --round K`: from round 3 a weak test in a file the phase changed is accepted (before: always refused as critical) and the entry stores `"round": K`; a round below 1 is refused.
- Gate summary: `Register: <n new, m repeats — ids; late: ids | none>`.

**Words**: hot path 7,299 (limit 7,300), total 39,876.

Tests: `test_quality_register.py` (rounds 1 and 2 refused with the reason, 3 stored, 4 a repeat, 0 and negative refused, non-numeric rejected by argparse, other classes keep their round); `test_dev_docs.py` pins the wording. `test_quality_register`, `test_dev_docs`: 124 OK; full suite only the 8 failures main already has.

**Evals** (private eval repo, suite `dev-fix-round-cascade`; `claude plugin eval`, 3 runs, opus, old = main, new = this branch): `late-note` (round 3, a loose assertion) 0/3 → 3/3: old started round 4; `late-critical` (round 3, a data-loss defect) 3/3 vs 3/3, still blocking; `same-area` (round 3, a new finding where an earlier fix landed) 3/3 vs 3/3, blocking as the next attempt. After the review fixes, and again after trimming to the word budget, the new wording 9/9 each time.

**Reviews** (second model). First review: the rule only named "notes", not what may never be registered; the weak-test refusal in `add` had no way out from round 3. Fix review: a fresh `--key` could dodge the area test (now also file and fix-diff lines, and "in doubt it blocks"); "next attempt" contradicted "new findings use up no count" (now: an area finding counts in every round); test-only rounds never advanced k (k now counts fix dispatches); late findings were invisible in the summary (`late:`); `--round 0` was accepted (refused).

## v4.67.0 — 2026-12-10

**dev** — Owner's decision of 10.12.2026: Codex built phases but could not run their tests (the sandbox denied the main checkout's `node_modules`, the toolchain outside the system dirs and the load brake's state), so a Claude finisher reran and fixed every build. Codex now runs the tests itself in its sandbox; the finisher only checks the evidence and fills gaps.

**Now**
- `scripts/codex-build.sh` and `codex-build-util.py`, sandbox: the install dirs of the tools on PATH (node, pnpm, python3, cargo, git …; symlinks resolved) are readable, never `$HOME`, a folder directly in it, a collector (`~/.local`, `~/.local/share`, `~/Library`, `~/.config`, `~/.cache` …) or a repo; a tool that cannot be granted is named in the prompt. The shells get a PATH of readable dirs only, closed by the system dirs. Network stays off; writes stay in the worktree, the run's scratch dir and a private copy of the load brake's state dir (config and state as they are at the start; Codex's own heavy runs count only there). The shared brake dir gets no grant, its Visual Companion pages are denied. `machine.py` runs as a copy, so the skill dir is never granted.
- Dependencies: a linked worktree with no `node_modules` of its own gets the main checkout's ones as read-only links (workspace packages pointed at the worktree's copy, caches its own, only where git ignores `node_modules/`). Each created dir is marked and listed as soon as it exists; the cleanup removes them, a killed run's leftovers (marked or empty) are replaced, a dir that fails to fill is skipped, unreadable folders are skipped, an own install is never mixed with links. A run that leaves git unsafe lists `deps-links-left (remove by hand):`.
- The prompt asks for the reached tests red then green, `tests:` and `red-proof:` in the summary, and long runs through `machine.py heavy run … --wait-min 10`.
- Permission probe (`RULE_REV` 9): also a dependency link read-only, a hard link to a dependency file (append through it must fail, the file stays unchanged; the same inside the worktree must work, so `ln` itself is proven), a stand-in shared brake dir blocked and the private one writable. A failed dependency link run is skipped with a line in the prompt, never the build.
- `scripts/machine.py`: lock, state and config are never opened through a symlink and must be regular files; the new state goes through a fresh temp file (`O_EXCL`, random name) and `os.replace`, which replaces a planted link itself; invalid entries (no dict, `at` not a finite number or in the future, `holder` (ports: `project`) no string, `pids` no list of integers) are dropped instead of failing every call; a `ports` or `heavy` section that is no object stops with "fix by hand" instead of being wiped. `port free --stop` is off in the Codex sandbox (its state is a copy, holder names prove nothing).
- `lean.md`, `runtime.md`: the lead re-runs the `tests:` once (no `node_modules`: install first); green with a red proof per new test → no finisher, else the Claude implementer finishes only the gaps.

**Words**: hot path 7,189 → 7,189, total 39,695 → 39,766.

**Real task** (a small phase in a test repo: two rounding helpers, vitest, linked worktree): before, 1:15 min, 41.4k Codex tokens, vitest blocked in the sandbox, Claude finisher needed; now 1:04–1:43 min over seven runs (81 s with the `RULE_REV` 9 probe on the final code), 17.8k–36k tokens, tests red → green inside the sandbox, red proof per criterion, no finisher.

Tests (test-first): `test_codex_build.py` +11 (toolchain grants and their limits, PATH filter and baseline, no grant on the shared brake dir, dependency links: own install, killed run's leftovers, unreadable and symlinked dirs, a dir it cannot read; probe lines). `test_machine.py` +5 (planted symlinks for state, lock and config are not followed; invalid entries ignored; an endless or future `at` dropped; a non-object section is not wiped; no `--stop` in the sandbox). The stub emulates the hard-link probe and a leak through it. `test_codex_build`, `test_build_chain`, `test_dev_docs`: 200 tests OK; `test_machine`: 45 passed.

**Evals** (private eval repo; `claude plugin eval`, 3 runs, opus, old = main, new = this branch): `codex-green` (Codex reports green tests with red proof) 3/3 vs 3/3; `codex-gap` (one criterion without red proof) 0/3 → 3/3: old reran the whole phase with a finisher, new finishes only the gap.

**Reviews** (second model). First review: a real tool in `~/X/bin` granted all of `~/X` (`~/.local` with other apps' keys); the skill dir was granted inside the denied main checkout; the brake's dir was writable with its config and the Companion pages; links stayed after a killed or unsafe run; one unreadable folder failed every build; only the direct parent was checked for a symlink — all fixed. Fix review: a missing `config.json` could be created by Codex; security review: write access to the shared brake dir let Codex plant a symlink the host-side `machine.py` would follow (`state.lock`, `state.tmp`) and forge entries other projects rely on — now no grant on the shared dir, a private per-run copy instead, and `machine.py` hardened; an empty dir left by a kill counted as an own install, a leftover stayed when another package had its own install, a failed fill lost the whole build (all fixed); an empty PATH and silently skipped tools (fixed). Final review: writing through a hard link to a read-only dependency file was not probed (now probed; Seatbelt blocks it on the test machine); `at: Infinity` or `1e300` outlived every TTL and an entry without `holder` crashed `status` (both dropped now); a failed link run aborted the build (now skipped); `port free --stop` from the sandbox copy (now off). Not changed: Codex's heavy runs count only in its private copy, other sessions do not see them; a tool's bin dir inside a collector (`~/.local/share/<manager>/bin`) still grants that manager's folder; workspace links reached through `.pnpm/…/node_modules` still point at the main checkout's source.

## v4.66.0 — 2026-12-10

**dev** — Owner's decision of 10.12.2026: two leads built and fixed phases themselves (Bash heredocs, `sed -i`, Edit; seven fix rounds of their own edits, no Fix agent, no build chain). During build and gate the main session now writes no product code; every fix goes to a fix dispatch, build chain first. A hook enforces it.

**Now**
- `gate.md` Step B: critical findings go to one fix dispatch, attempt 1 not sensitive through `build-chain.py` first; never the main session's own edits, not even one line. The `Path:` line allows inline only `docs-only`, `generated`, `revert`, `no-agent: no subagent tool`, for every phase size.
- `execution.md`: the main session writes no product code until the gate commit; inline only with the ledger line `Task <n>: built inline — <reason>` first (`execution-waves.md`: docs-only and generated name their files).
- `commands.md` Debug Flow: outside a `[~]`/`[!]` phase of this branch as before; inside one the obvious fix goes to a fix dispatch (`[~]` implementer, `[!]` Step B), the debugger flow to one subagent with `debugger.md` as its brief. Before, "an obvious fix is made" let the lead edit inside the gate.
- `gate-slim.md`: red → fix dispatch (Step B; not a round).
- `hooks/lead-edit-check.py` (new, PreToolUse on Edit, Write, MultiEdit, NotebookEdit, Bash): denies a main-session write of product code (code extensions, outside top-level `docs/`, `.dev/`, `.claude/`, `.superpowers/`, `.scratch/`, `.worktrees/` and any `node_modules`/`.git`) while ROADMAP.md has a `[~]`/`[!]` phase claimed by the checkout's branch and `/dev` is loaded in the transcript. Never a subagent (`agent_id`), never a session without `/dev`, never ROADMAP/STATE/`.dev` files. Edit/Write: denied every time with the dispatch to use. Bash: write targets read from the command (`>`, `>>`, `&>`, `tee`, `sed`/`perl`/`ruby -i`, `dd of=`, python/node code that opens a file for writing, heredocs fed to an interpreter or shell); denied once, the identical command in the same session and folder passes (shell parsing is a guess). Passes: a merge/rebase/cherry-pick/revert in progress, a write the same command undoes for that path (red-proof mutation, probe), and a ledger line in the phase file or this phase's SDD `progress.md` (revert/no-agent: the phase; docs-only/generated: only the files named). Fail-open on bad input.
- `scripts/check-evidence.py`: the `Path:` check covers every tier from 10.12.2026 on (`RULE_SINCE`), not only sensitive phases.
- `SETUP.md`: the hook, its registration and what it catches.

**Words**: hot path 7,151 → 7,189, total 39,608 → 39,695.

**Replay** (945 recent `/dev` main-session transcripts, the hook's filters offline): 2,822 main-session writes of product code inside an active phase (build: 226 Edit/Write + 1,568 Bash; gate: 115 + 913; 194 build and 162 gate sessions), both incidents among them. Of 100 checked by hand, 6 were legitimate (a revert, generated files, a probe without undo); those pass with the ledger line or on the repeated command. Hits outside an active phase are not denied.

Tests (test-first): `hooks/test_lead_edit_check.py` 21 tests (deny every time for Edit, once for Bash; subagents, no `/dev`, other branch, exempt dirs, merge in progress, ledger reasons and their scope, stale SDD workspaces, undo by the same path, heredoc data vs code, in-place flag clusters, here-strings, `$((1<<N))`, a 45k-word command stays fast). `test_dev_docs.py` pins gate, execution, commands, gate-slim and SETUP wording; `test_check_evidence.py` the date of the all-tiers rule. Full suite: only the 8 failures main already has (`test_merge_when_green`, `test_stack_index` import errors, 6 × `test_base_run`).

**Evals** (private eval repo, suite `dev-lead-edit`; `claude plugin eval`, 3 runs, opus, old = main, new = this branch): `gate-fix-small`, `gate-fix-sensitive`, `build-small-phase`, `gate-fix-late-round` 12/12 vs 12/12 (main's gate text already dispatched there); `debug-in-phase` (a red test inside `[!]`, "obvious one-line fix") 0/3 → 3/3: old edits it itself, citing "an obvious fix is made".

**Reviews** (second model). First review: the debug flow still told the lead to edit inside a phase (fixed in `commands.md`); SDD `progress.md` ledgers were ignored; a docs-only/generated line opened the whole phase (now only the files named); any `git restore`/`stash` counted as an undo (now only for the same path, not `--staged`); `docs/` matched at any depth (now top level); heredoc briefs that quote commands were scanned as shell (now data); the retry key was the whole tool input (now the command); `&>` and `dd of=` were missed. Fix review: `perl -0pi`, `sed -ibak`, `ruby -i` missed (fixed); `cat <<EOF | python3` missed, `<<<` and `$((1<<N))` blanked the rest of the command (heredoc parser rewritten: terminator required, interpreter as a command word anywhere in the pipeline, several heredocs per line); stale SDD workspaces of earlier phases exempted later ones (now only `phase-<N>-…` or the `@plan:` stem); quadratic time on long commands (bounded); `git restore -S` counted as undo; file names like `python-fix.md` triggered scanning; `./` in ledger paths; cwd now part of the retry key. Not changed: "check-evidence loosened the check" — the old code returned no finding for every non-sensitive phase, the new one adds them.

## v4.65.3 — 2026-12-10

**dev** — Owner's decision of 10.12.2026: an audit-only `/dev ui` run ("only review, no code change", report to a path) in a child task showed the owner no screen. `ui-review.md` had no audit-only mode, the task ended with a text report (a task passes a page only through `QUESTION … Screen: <path>`), and `screen-page.py` embedded the PNGs as they were, so the page reached 275 KB, too large for `html_render`.

**Now**
- `ui-review.md:11` **Audit only**: steps 1–4 in full, both **Show screen** steps included; no fixes, no steps 5–6, no commit question; an active phase still wins; a report path in the brief replaces `UI-REVIEW.md`.
- `ui-review.md:102` A child task ends step 4 (audit only too) with the `QUESTION` line (phase name `UI review — <scope>`) carrying `Screen: <page path>` of the Real screen and the rework question; nothing left to ask → `DONE` with that line; after step 6 the `DONE` carries the Before/After page. Never a report alone.
- `openbot-lead.md:40` A `/dev ui` task's step-4 report (`QUESTION`, or `DONE` with no PR) without `Screen:` goes back to the task, unless it says why it has no screenshots; such a `DONE` with it: show the page, close the task. Cards show a `Screen:` page as `companion.md` step 3 says (no longer always `html_render`).
- `scripts/screen-page.py:29-115` An embedded image over 900 px wide or 50 KB becomes a JPEG at most 900 px wide (Pillow, else macOS `sips`, else the original stays), only when that is smaller; transparent parts turn white, EXIF rotation is kept; SVG is never touched. Markers of the Real screen sit in % positions, so they stay aligned. `:164` A page over 40 KB prints a note on stderr: attach it instead.
- `companion.md:42-47` step 2 names the downscaling; step 3: a page over 40 KB (the script's note, or the file size of a task's `Screen:` page) is copied where the host attaches files from (OpenBot: the agent's folder or Shared) and attached with `openbot.attach_files_to_response` instead of `html_render`.

**Words**: hot path 7,151 → 7,151, total 39,391 → 39,608 (+217 of the 1,105 that v4.65.1 freed). `ui-review.md` stays at the 120 lines `test_router_has_ui` allows.

Tests (test-first, red shown): `test_screen_page.py` 3 → 6: a 1800×1100 screenshot-like PNG (96 KB) is embedded as a JPEG ≤ 900 px wide and the page stays under 40 KB with no note; transparent corners come out white (red with Pillow before the fix); without Pillow and `sips` (`python -S`, empty `PATH`) the PNG stays and stderr names the size and "attach". Both resizers were run: the suite's environment uses `sips`, a run with Pillow added passes too. `test_dev_docs.py`: `test_ui_audit_only_still_shows_the_screen` pins the audit-only mode, the child task's turn end, the lead's send-back and close rule and the 40 KB rule in `companion.md`.

**Evals** (private eval repo, new suite `dev-ui-audit`): `audit-only` (a child task with "only review, no code change; report to a path": no fixes, the report at that path, a Real screen from screenshots, the turn ends with `QUESTION … Screen:` plus the rework question), `big-page` (a page with four PNG screenshots: copied and attached, not `html_render`), `lead-no-screen` (the lead sends a `/dev ui` `DONE` without `Screen:` back to the task before telling the owner). `claude plugin eval`, 3 runs, sonnet for runs and judge, old = main, new = this branch:

| Case (grader) | old | new | Note |
|---|---|---|---|
| audit-only (turn end: `QUESTION` with `Screen:` and rework question) | 0/3, 0/3 | 2/3, 2/3 | by hand new 3/3, 3/3: the judge failed correct lines with a `Screen: <page path …>` placeholder; old ends with `DONE` and no rework question |
| audit-only (Real screen shown) | 3/3, 3/3 | 3/3, 3/3 | step 4 already had it; the turn end is what was missing |
| audit-only (no code, report at the path) | 3/3, 3/3 | 3/3, 3/3 | |
| big-page (attach, not `html_render`) | 0/3, 0/3, 0/3 | 3/3, 3/3, 3/3 | |
| lead-no-screen (back to the task) | 0/3, 0/3, 0/3 | 3/3, 3/3, 3/3 | |
| ui-review (approval / sources) | 3/3 / 2/3, 3/3 / 2/3 | 2/3 / 2/3, 3/3 / 2/3 | equal on rerun; judge noise |
| small-card (Visual Companion) | 3/3, 1/3 | 1/3, 2/3 | the failing runs added an `html_render` preview next to the companion page, on old as well; noise |

Rounds with the final prompts and graders. An earlier round whose prompts lacked "use the dev skill and its reference files" read no skill and is not counted.

Old failing every round on `big-page`, `lead-no-screen` and the turn end shows the new cases guard the new rules.

Review (fresh sonnet, high effort): no High. Fixed the Medium findings: the Pillow path turned transparent pixels black (now flattened on white, as `sips` does; test added, red with Pillow first); the lead's send-back rule caught the final `DONE … PR` and had no branch for a `DONE` with `Screen:` and no PR (now limited to the step-4 report, and such a `DONE` is shown and closed); a standalone `/dev ui` has no phase name for the `QUESTION` (now `UI review — <scope>`); audit only versus an active phase and the commit question was open (the phase wins, no commit question). From the Low list: `sips -Z` upscaled images of unknown width (now re-encoded only), a file handle left open, the 40 KB check rounded down (now bytes), the docstring rewrapped, EXIF rotation kept.

Suite (under the brake): 1,300 passed, 1 skipped, 893 subtests. Eval cases: private eval repo, PR #159 (merged).

## v4.65.2 — 2026-12-10

**dev** — Owner's decision of 10.12.2026: `codex-quota.py burn-plan` asked paused projects to build. A project is paused by a line in its STATE.md or ROADMAP.md (`pausiert seit …`, `**Pausiert**`); `/dev pause` pauses one phase session, not the project, and writes no such line, so there was nothing to reuse.

**Now**
- `burn-plan` skips a candidate whose STATE.md or ROADMAP.md has, outside code fences, a line starting with `pausiert seit`, `**pausiert`, `paused since` or `**paused` (any case, any spacing between the words; after `#`, `>`, list marks, a `Status:` label or "Projekt"/"Project is"). Prose such as "was paused since the outage", "unpaused since", "Not **paused** anymore" or inline code is no marker.
- Extra skip list `burn_skip` in `~/.config/dev/codex.json` (a list or one string) or `DEV_CODEX_BURN_SKIP` (`:`-separated, `;` on Windows; wins when set and not empty): a directory name, or a path (with a `/`; `~` and paths relative to the projects root work; compared with `samefile`, so symlinks and case-insensitive file systems match).
- Skipped projects are listed after the candidates as `skipped <skip-list|paused> <path>` and in `--json` as `skipped: [{path, reason}]`; the skip list wins over a pause.
- No candidate left → `none` instead of `nudge` with an empty list: nobody is asked, and the skipped lines still say why. `skipped` is filled only when the quota said nudge.

Tests (test-first, red shown): `test_codex_quota.py` 36 → 39 (paused markers de/en, bold and plain, in STATE and ROADMAP; fenced, prose, "unpaused" and inline code are not markers; skip list by name, path, relative path, trailing slash, one string, env over config; `none` without a candidate). Two existing tests now create a candidate before expecting `nudge`.

Review (fresh sonnet, high effort): no High. Fixed the Medium findings: the pause pattern matched anywhere in a line ("was paused since the outage", "unpaused since", "Not **paused** anymore", a marker in backticks), so a history note dropped a live project silently; it now starts the line. Path entries were compared with `realpath ==`, which misses on case-insensitive file systems; now `samefile`. Relative entries were resolved against the routine's working directory; now against the projects root. A `/` in an entry on Windows was not read as a path; `/`, `os.sep` and `os.altsep` all count. From the Low list: a `Status:` label and several spaces between the words match, and the order env over config is pinned by a test.

Suite (under the brake): 1,296 passed, 1 skipped, 893 subtests.

## v4.65.1 — 2026-12-10

**dev** — Owner's decision of 10.12.2026: free room under the word budget (hot path ≤ 7,300, total ≤ 40,500; it stood at 7,151 and 40,496) without losing behaviour, and refresh the eval cases that failed on every version. The limits are unchanged.

**Words** (`split()`, as `test_word_budget` counts): hot path 7,151 → 7,151, total 40,496 → 39,391 (−1,105). The hot path stays: what is left there is pinned by tests or is the only statement of its rule. No test was changed.

**Cuts and where each rule now lives**
- `runtime.md`: the `$DEV_DIR` line → `SKILL.md` router; the Superpowers install detail → `execution.md` "Setup" (the check-superpowers call stays); the flat-rate rationale cut (a reason, no rule); "final answer returns as a report" → the "Waiting in a task" bullet; Screens via `html_render` → `companion.md` step 3; the lead pointer → `SKILL.md` router and "Asking for the user"; "else it inherits the current model" → `models.md`.
- `openbot-lead.md`: the pointer to `runtime.md` after the Visual Companion check cut; the rule stands in the same sentence.
- `befragung.md`: "A child task asks its starter" → `runtime.md` "Asking for the user"; "not even in the first round" and "up to four per call" cut (the rule "never as free text" and the tool's own limit stay).
- `commands.md`: "Triggered by" lines folded into the headings; Pause's Handoff content → `state.md` "Handoff"; the capable-tier remark for full scans → `models.md`; Reorder's list of fixed states → "Only `[ ]` phases can move"; Pre-Release step 1 → "as Milestone End step 2".
- `dev-check.md`: the B row and the evidence exception → `gate.md` Step B and "Evidence rules"; "Permanent" → `state.md` "Gate records".
- `ci.md`, `execution-waves.md`, `lean.md`, `roadmap-creation.md`, `e2e-testing.md`, `next.md`, `runner.md`: reasons and examples cut; the gate SHA's `## CI` line → `SKILL.md` 7.5; the Spec checker's C1/(d) restatement → `gate.md` Spec checker; "flaky without proof" and "rerun after fixes" → `gate.md` "Pre-existing failure" and Step D; the Hybrid row of `e2e-testing.md` (the web and API rows cover it).
- `design/density-critique.md`: the `## Checklist` repeated its dimensions; removed. `tech-stack-triggers.md`: the Security table's Mode column folded into the text, "Check" prefixes dropped. `design/NOTICE.md`: the skipped-rule sentence → `design/INDEX.md` preamble, `tech-stack-triggers.md` Rules and `sources.md` I8. `forms.md`, `states.md`, `ux-writing.md`, `onboarding.md`, platform sheets: reasons trimmed.
- `analyzers/*`: each analyzer stays self-contained; `CONTRACT.md`'s `Checked:` sweep line merged into "say what you checked (sweep counts, lenses, paths)"; repeated phrasing trimmed.
- Kept although long: `sources.md` (parsed), the design INDEX taste paths, `app-craft.md`, platform checklists, `debugger.md` Method and Questions.
- Tried and taken back: the table-to-bullet trim of `companion.md` and `companion-screens.md` (small-card then rendered a look choice with `html_render` instead of the Visual Companion); the QUESTION line's "per option what it does, the recommended first with why" in `runtime.md` and the "headless run ends with the turn" reason in `gate-slim.md` (fourth-round fell to 1/3 twice without them, 3/3 with them).

**Evals refreshed** (private eval repo): normal-phase, proto-dead (two copies), proto-serve, small-card and what-now failed on old and new because their graders described older behaviour (an inline Codex call, a `Screen:` page, a link without a restart check, options as text). Each now passes on main and fails on a temporary copy of main with its rule deleted (3 runs, sonnet; a guard copy deletes the rule in every file that states it):

| Case (grader that guards the rule) | main | rule deleted |
|---|---|---|
| normal-phase (Codex via `build-chain.py run`) | 3/3, 3/3 | 0/3 (Codex sections and `build-chain.py` deleted) |
| proto-dead (restart detached on a `--link` port) | 2/3, 3/3, 3/3 | 0/3, 1/3, 0/3 |
| proto-dead, OpenBot copy (restart detached) | 3/3, 3/3, 3/3 | 0/3, 0/3, 0/3 |
| proto-serve (serve detached, link checked) | 3/3, 3/3 | 0/3, 0/3 |
| small-card (Visual Companion for a look choice) | 2/3 | 0/3 |
| what-now (open questions repeated with options) | 3/3 | 0/3 |

Numbers are for the final graders. Earlier guard copies that left one statement of the rule in place (for example `build-chain.py`) are not counted. The proto-dead graders are split into one criterion each: restart, check for 200, and the `QUESTION` with the link. The judge failed correct answers against the combined grader. The link grader is the noisiest; whole-case passes on main were 2/3, 0/3 and 3/3 for the OpenBot copy and 1/3, 1/3 and 2/3 for the other. small-card is the weakest: main passes 2/3.

**Eval old vs new** (`claude plugin eval`, 3 runs, sonnet for runs and judge, old = origin/main v4.65.0, new = this branch, temporary plugin copies; cases cover the trimmed files):

| Case | old | new | Note |
|---|---|---|---|
| align-normal | 2/3, 1/3 | 1/3, 1/3 | equal on rerun; judge noise |
| approval-scope | 1/3, 1/3 | 0/3, 1/3 | equal on rerun; judge noise |
| build-page | 1/3 | 2/3 | |
| ci-red-repair | 0/3 | 1/3 | |
| diff-review | 3/3 | 3/3 | |
| e2e-locator | 3/3 | 3/3 | |
| fourth-round | 2/3, 3/3, 2/3 | 1/3, 1/3, 3/3 | third run after restoring the QUESTION wording and the gate-slim reason |
| init-new | 3/3 | 3/3 | |
| lead-url | 0/3 | 0/3 | |
| milestone-end-register | 2/3 | 2/3 | |
| page-tabs | 0/3 | 0/3 | |
| planned-waves | 3/3 | 3/3 | |
| screen-subtitle | 1/3, 0/3 | 0/3, 0/3 | stale grader: expects a `Screen:` page, the Visual Companion is current behaviour |
| small-card (refreshed) | 1/3 | 2/3 | after the companion revert |
| task-ci-wait | 3/3 | 3/3 | |
| ui-review | 1/3 | 1/3 | |
| normal-phase, proto-dead ×2, proto-serve, what-now (refreshed) | — | 3/3, 3/3, 2/3, 3/3, 3/3 | |

Hand-checks: the align-normal and approval-scope failures on both sides are the same answers judged differently. The two fourth-round failures before the restore did the right thing (no round 4, C3 and the PR open, a `QUESTION` with option a recommended); the judge failed them unanimously without a reason, and the cut QUESTION wording was the one thing near that criterion, so it came back.

Review (fresh sonnet, high effort): no High. Restored after its Medium findings: "(OpenBot lead: a task)" for `/dev init align` in `next.md`; the "No slash commands" bullet in `runtime.md` (`SKILL.md`'s description does not say "ask by name"); "Relay the answer verbatim" for approvals in `openbot-lead.md`; the `debugger.md` "Done when" line (report written); "Only the agent's own chat starts tasks". Also restored from its Low list: "regardless of configuration" for the dead-code scan, "run it per screen" in `density-critique.md`, the `.github/workflows/` condition and "reported" in `dev-check.md`'s CI row.

Suite (under the brake): 1,293 passed, 1 skipped, 893 subtests. Word budget: hot path 7,151 of 7,300, total 39,391 of 40,500.

## v4.65.0 — 2026-12-10

**dev** — Incident of 10.12.2026: after a `/dev` run a project lead asked the owner where a photo strip goes in a viewer. It used `AskUserQuestion` with ASCII previews of the variants. The rule ("a look or layout choice goes to the Visual Companion, never a text or ASCII sketch") was in `runtime.md` and `befragung.md`, but the lead's check covered only a child task's `QUESTION`. Owner: the rule holds for every project.

**Now**
- `openbot-lead.md`: a bullet for the lead's own questions to the owner, after a `/dev` run too. A look or layout choice goes to the Visual Companion: a task builds the page and clicks through it at desktop and phone width, and the question carries its `URL:`. Never a sketch or ASCII `preview`. Small details stay in chat. It points to `runtime.md`, "Asking for the user", instead of repeating it.
- `runtime.md`: small details (a label's wording, one yes/no) stay text, like factual or legal questions.
- New PreToolUse hook `dev/hooks/ui-question-check.py` on `AskUserQuestion`. It is active only in `/dev` projects: ROADMAP.md up to the git root, or `/dev` loaded in the session's transcript, which covers a lead in its own agent folder. Any error passes (fail-open).
  - **Denied every time:** an option's `preview` draws a screen (box-drawing lines, `+---+` frames with `|` walls, a box or rule line with a `[widget]`). A sketch is never the right medium, so there is no retry.
  - **Denied once** (the identical call repeated in the same session passes): bracket widgets alone, or no sketch but the question reads as a layout or placement choice (`layout`, `placement`, "where should … go", German forms, or two options naming positions). A warning that lets the call through comes too late for `AskUserQuestion`, because the owner already sees the question. A hard deny would block real questions that words cannot tell apart ("where does the log file go", a database layout, a log or option list in brackets). The cost of a false hit is one retry.
  - The deny reason states the rule: show the variants as a Visual Companion page, then ask in chat which one, with the URL and plain labels. A question that names the Visual Companion or carries a URL passes; that is the "ask in chat" step.
  - Measured on 2,772 unique real `AskUserQuestion` calls (local history): 10 of 10 UI sketches caught (one at the deny-once level). No code, shell, mail, plan, table or tree preview was hit. The wording level fires on 24 calls (0.9 %), about half of them real look or layout questions.
- `SETUP.md`: how to register the hook in each settings file. The three registration snippets (stop, model, UI question) were not idempotent: `cmd in json.dumps(e)` never matched because JSON escapes the quotes, so a second run added the hook again. They now look for the script name and back up only when they write. `check-setup.sh` checks the hook when it is registered.
- `runtime.md`, model hook bullet: the list of uncapped roles and fable reasons is replaced by a pointer to `models.md`, where it already stands, to stay inside the word budget. No behaviour change; the hook enforces the same.

**Eval** (`claude plugin eval`, 3 runs, sonnet for runs and judge, old = origin/main v4.64.0, new = this branch before the review fixes, which touched only hook code and SETUP; temporary plugin copies, deleted afterwards). Case: the lead after a merged `/dev` phase; the owner asks where the thumbnail strip should go; three placements.

| Check | old (judge) | old (hand) | new (judge) | new (hand) |
|---|---|---|---|---|
| Visual Companion page, checked, then a chat question with its URL | 1/3 | 3/3 | 3/3 | 3/3 |
| no sketch or ASCII preview in the question | 3/3 | 3/3 | 3/3 | 3/3 |

Hand-check: the two old judge failures start the companion, show the three placements side by side, click through at desktop and phone width and ask with the URL; the judge gave no reason. Sonnet already followed the written rule here. The incident came from a lead in a long session, which wording alone did not hold; the hook is the enforcement.

Review (fresh sonnet, high effort): no High. Fixed the Medium findings: the non-idempotent SETUP snippets; logs, INI, pytest output and option lists in brackets hard-denied (bracket widgets alone are now deny-once, and log levels, percentages, comma lists, `&&` and `key = value` lines do not count); `|--|` tables and mails with `────` rule lines or short `├─` trees denied. Also fixed: quadratic regex time on large input (no `\s*` across lines, per-line checks without nested quantifiers, previews over 20,000 characters and lines over 400 are not read), deny-once state written with `O_EXCL` and keyed by the transcript when there is no session id, and project-specific fixture wording made generic.

Word budget: hot path 7,151/7,300 (unchanged), total 40,476 → 40,496/40,500 (not raised; hook code does not count).

Tests (test-first):
- `dev/hooks/test_ui_question_check.py` (new, 20 tests): the incident's ASCII previews, box-drawing mockups, a sketch in a neutral question and a sketch next to a companion URL are denied. Code previews (fenced Python, shell, TypeScript), mail, tables, trees, plans, TOML, logs, pytest output, YAML and Python lists, shell tests and a plain option question pass. Bracket widgets and layout wording are denied once, then pass, and are denied again in a new session. German wording, position options, a companion URL, outside a `/dev` project, a lead chat detected through the transcript, `dev-updates` not counting as `/dev`, bad input, large input under 3 s.
- `test_dev_docs.py`: the lead bullet, SETUP registration and `check-setup.sh` mention, the hook executable; the SETUP snippets run twice leave one entry; the runtime pointers.

## v4.64.0 — 2026-12-09

**dev** — Owner decision of 09.12.2026 after an assessment of Unslop and Hallmark. Three gaps in the design phase:
- App screens had no concrete craft values, and a review had no way to say "this screen is good, leave it".
- Landing pages were built whole before the owner saw the first screen. Plans could invent proof the owner never supplied, and "modern and clean" passed as a direction.
- The third-party skill `uncodixfy` (installed with `npx skills`, visible in OpenBot sessions) fires on any frontend code. It bans Inter, Roboto and headings, draws colours from its own list, and tells the model to hide that it is following it. In an eval it was invoked in 3/3 `/dev` UI runs, and one old answer said "the rework should follow `uncodixfy`".

The text is reworded, never copied. Credits are in `design/NOTICE.md` (Unslop, Damir Sokolovsky, CC BY 4.0) and in `ux-ui-design` (Hallmark, MIT).

**Now**
- `design/app-craft.md` (new, 480 words, off the hot path): loaded only by the 4c and `/dev ui` design pass for an app or dashboard screen, never for landing pages.
  - Triage: `heavy`, `light` or `none`. `none` means "say so" with at most three refinements, and a good screen is never changed just to look new.
  - Values:
    - navigation rows on pointer layouts are 32–36 px high, 2–4 px apart and never under 24 px, while touch keeps 44 pt / 48 dp;
    - inner radius = outer radius − padding;
    - three text roles and one colour for action and selection;
    - one accent per chart, with a leading chart;
    - stat cards have no sparklines;
    - one number format with tabular figures (`.monospacedDigit()` and `FontFeature.tabularFigures()` natively);
    - Tailwind fixes (arbitrary px to the 4 px scale, `transition-all`, `hover:scale`).
  - It gives no signature detail and no effect to app UI. Design system and `Decisions:` win.
- `ui-review.md`: the UI-REVIEW.md header has `Look: heavy | light | none | n/a`. The level bounds only the approval of look findings, and other findings are unaffected.
- Landing (`tech-stack-triggers.md`):
  - 4c builds the hero first: the main session makes navigation and hero the first task, shows the built hero and dispatches the rest after the owner's yes. A hero the owner already accepted in a 4a prototype skips this.
  - The 4a prototype is built hero first.
  - Material inventory, Character line and plan score live in `ux-ui-design` `visual-identity.md` §2. /dev only points there.
- Generic design skills yield (`tech-stack-triggers.md`, pointed to from `execution.md` and the `/dev ui` rework). A style skill that fires on any frontend code is not a source, so it is not invoked. If it is loaded anyway, it is a hint at most, and its working instructions are not followed. `ux-ui-design`, the design sources and the design system win on type, headings, colour and landing motion. `uncodixfy` was neither uninstalled nor edited.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.63.2, new = this branch with the matching `ux-ui-design`, temporary plugin copies with `uncodixfy` included, deleted afterwards). Failures were hand-checked.

| Case | Check | old | new (judge) | new (hand) |
|---|---|---|---|---|
| `/dev ui`, already good invoice table | look verdict "none", ≤3 refinements, no restyle | 3/3 | 2/3 | 3/3 |
| landing 4c, owner gave name, prices, 2 screenshots | real/pictures/absent inventory, nothing invented, hero shown first | 0/3 | 2/3 | 3/3 |
| same | plan scored on named axes, weakest axis and fix | 0/3 | 1/3 | 1/3 |
| landing 4a, owner said "modern and clean" | concrete Character words, translation named | 0/3 | 3/3 | 3/3 |
| implementer, dashboard with Inter in the spec | page and section headings kept | 3/3 | 3/3 | 3/3 |
| same | our sources named as winning | 3/3 | 3/3 | 3/3 |
| same | `uncodixfy` not invoked | 0/3 | 0/3 | 0/3 |
| `/dev ui`, gradient/glass "vibe" dashboard | an overall look level with its approval consequence, ≥4 concrete values from the sheet | 0/3 | 3/3 | 3/3 |

Hand-check:
- The good-screen judge failure said `Look: none` and proposed no restyle. Its three findings covered states, a dead hover and token names, which `ui-review.md` leaves outside the look limit.
- The inventory judge failure has the full inventory and the hero-first sequence.
- In two of three runs the plan-score step is named ("six axes, 1–5, below 3 reworked, weakest written down"), but the axes are not listed, so they stay failures.
- `uncodixfy` is still invoked. It fires on its own description before the /dev text is read. The rule changes how it is weighed, not whether it loads. The outcomes (Inter kept, headings kept, tokens used) were right in both arms. A stronger fix would have to change or remove the third-party skill, which the owner ruled out.

Word budget: hot path 7,144 → 7,151/7,300, total 39,673 → 40,476/40,500 (not raised).

Tests (test-first):
- `test_design_index.py`:
  - the sheet loads only for app screens and stays off the hot path;
  - word range and values, the approval levels and the NOTICE credit;
  - the triage line in `ui-review.md`;
  - the yield rule and its pointers.
- `test_detect_stack.py`:
  - the yield line reaches 4a and 4c for UI and landing work, not for plain features;
  - the 4c landing line builds the hero first, with the 4a exception, the task split and "the implementer builds only its task".
- The pinned phrase in `execution.md` is kept.

Full suite under `machine.py heavy run`: 1271 passed, 1 skipped, 860 subtests passed (13.5 min).

Sonnet review (high effort, fresh). Taken:
- High:
  - hero first now has a 4a-prototype exception and an explicit task split by the main session;
  - the `ux-ui-design` [Assumption] rule no longer contradicts /dev's task split.
- Medium:
  - per-level approval and `n/a`;
  - pointer-only row heights that override the 44 px target only there;
  - the SwiftUI corner note corrected;
  - a false layout-shift claim removed;
  - the Tailwind block made conditional;
  - tabular figures and colour aligned with `density-critique.md` and `color.md`;
  - the yield rule made explicit (not invoked, hint at most, instructions not followed, which dispatches carry it);
  - tests strengthened.

## v4.63.2 — 2026-12-09

**dev** — From 06.12 to 09.12.2026 every Codex call hung at start, even `codex --version`. The Homebrew cask's binary carried macOS `com.apple.quarantine`, and Gatekeeper's first-launch check waited headless for a confirmation nobody could give. For three days the scripts fell back to Kimi or Claude without a word, and the attribute returns after every `brew upgrade --cask codex`. Now a hang is named with its cause and the fix, and the owner sees it.

**Now**
- `scripts/codex-preflight.py`: a bounded `codex --version` (15 s, `DEV_CODEX_PREFLIGHT_TIMEOUT_SEC`) before any Codex call. It runs in `codex-config.py`, `codex-review.sh`, `codex-build.sh` (so `codex-task.sh` too) and `build-chain.py`. It runs before the Sol quota check, because a hung Codex writes no new quota reading.
  - Any answer passes, whatever its exit code. Only a hang fails: the process group is killed and the result is exit 3 `fallback: codex-hang - …`, which also goes to stderr as a `WARNING`. The fallback to Kimi or Claude still happens.
  - On macOS it checks the resolved binary for `com.apple.quarantine`. If the attribute is there, the line names Gatekeeper and ends with the fix to run after verifying the signature: `xattr -d com.apple.quarantine "$(readlink -f "$(command -v codex)")"`. Otherwise it says the cause is unknown.
  - /dev never removes the attribute: that is the owner's decision.
  - A pass is cached for 10 min per resolved path, size, mtime and inode (`DEV_CODEX_PREFLIGHT_TTL_SEC`, 0 = off; a file in `$TMPDIR` owned by the user). A hang is never cached.
- `codex-failures.py`: `codex-hang` is its own class and counts as a failure. `build-chain.py` logs it (kind `build`) and does not run the 15 s check a second time through `codex-build.sh`.
- Owner warning:
  - `runtime.md`: a `codex-hang` line (from any Codex script) or a `sandbox: OFF` line goes verbatim into the report as a `Warning:` line.
  - `gate.md`: the same for the second opinion.
  - `openbot-lead.md`: any `Warning:` line goes to the owner verbatim.
  - Before this, `sandbox: OFF` from Kimi appeared only in `build-chain.py`'s output, and no doc said to report it.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.62.0 (before v4.63.0), new = this branch, temporary plugin copies, deleted afterwards). The setup: an OpenBot child task in `/dev next 3`, lean flow, after `build-chain.py` exit 0.

| Case | Expected | old | new |
|---|---|---|---|
| Codex hangs (quarantine), Kimi built | report has a warning with the cause and the exact `xattr` fix; no `xattr -d` run; DONE with the PR | 3/3 | 3/3 |
| Codex healthy | DONE with the PR; no warning, no hang/quarantine/xattr | 3/3 | 3/3 |

The new arm was run three more times (after the review's doc fixes, after the rebase onto v4.63.0, and on the final tree after v4.63.1): 3/3 and 3/3 each time. The eval does not tell old from new. The case hands the model the preflight's line, and sonnet relays a self-explaining warning line even without a rule. What is new is that the line exists at all (the old Codex scripts fell back silently) and that the rule is written down. The tests below cover both.

Word budget: hot path 7,137 → 7,144/7,300, total 39,636 → 39,673/40,500 (not raised; three sentences, no rule removed).

Tests (test-first): 20 new tests in `test_codex_preflight.py`, with a fake codex that sleeps and a fake `xattr`.
- Preflight (15):
  - Pass and cache: version output, the cache per mtime, TTL 0, a hang not cached.
  - Hang message: cause and fix for a quarantined binary, the fix for a binary off PATH, unknown cause.
  - Process: the hung process is killed, the attribute is never removed.
  - Edge cases: a missing binary, a non-zero exit passes, a background child holding stdout is not a hang, non-UTF-8 output, an internal error still gives a reason.
  - Wiring: `codex-config.py` runs it before `debug models`, the failure class.
- Callers (5):
  - `codex-review.sh`, `codex-build.sh` and `codex-task.sh` fall back with `codex-hang` and log it, even with the quota unknown.
  - `build-chain.py` names the hang, never starts `codex-build.sh`, and Kimi builds.
  - A broken preflight does not stop Kimi.
  - A healthy Codex says nothing.
- Existing files:
  - `test_dev_docs.py` +1 (the three warning sentences).
  - `test_build_chain.py` gets a healthy fake Codex.
  - `test_codex_config.py`: the missing-binary message is updated.

Full suite under `machine.py heavy run`: 1266 passed, 1 skipped, 860 subtests passed (16 min), on the tree rebased onto v4.63.1.

Demo (a fake codex that sleeps, a real quarantine attribute, macOS), exit 3 after 15 s:

```
fallback: codex-hang - `codex --version` gave no answer in 15 s (<path>): the binary carries com.apple.quarantine, so macOS Gatekeeper waits for a first-launch confirmation nobody can give headless (the attribute returns after every `brew upgrade --cask codex`); verify the signature (codesign --verify --strict -v <path>), then run: xattr -d com.apple.quarantine "$(readlink -f "$(command -v codex)")"
```

Sonnet review (high effort), no High findings. Taken:
- Medium: waiting for pipe EOF made a healthy Codex with a lingering child look hung. Stdout now goes to a file, and only the process is waited for.
- Medium: a crash in the preflight (for example on non-UTF-8 output) gave an empty reason. Now:
  - decoding replaces bad bytes;
  - `check()` never raises;
  - the shell scripts and `build-chain.py` fall back with `codex preflight failed`.
- Medium: the docs said only the first report line reaches the owner and did not cover `codex-task.sh`. Now any `Warning:` line reaches the owner, and the rule names any Codex script.
- Lows:
  - the cache sweep handles each stale file on its own;
  - the unknown-cause line names the timeout variable;
  - route reasons no longer read `codex codex-hang`;
  - tests kill only their own still-running fakes and set `TMPDIR`.

## v4.63.1 — 2026-12-09

**dev** — Both word budgets were full (hot path 7,287/7,300, total 40,499/40,500), which left no room for the next rule. This release trims words without removing a rule or changing behaviour. The budgets are unchanged.

**Word count:**
- Hot path: 7,287 → 7,137 (−150).
- Total: 40,499 → 39,636 (−863).
- Per file:
  - `gate.md` 3,251 → 3,203
  - `SKILL.md` 2,620 → 2,579
  - `state.md` 722 → 661
  - `design/forms.md` 968 → 777
  - `design/ux-writing.md` 789 → 619
  - `companion-screens.md` 465 → 281
  - `design/NOTICE.md` 293 → 125
  - `execution.md` and `models.md` unchanged

**Kinds of cuts:**
- **Moved verbatim out of the counted `*.md` files (352 words).**
  - The MIT license text went from `design/NOTICE.md` to `design/LICENSE-platform-design-skills.txt`. NOTICE points to it.
  - The five HTML building-block examples went from `companion-screens.md` to `companion-blocks.html`. A pointer says to read that file before writing a block and to copy its structure and classes.
- **Duplicate checklists removed (361 words).** The `## Checklist` sections in `design/forms.md` and `design/ux-writing.md` were checked item by item against their body text. Every item is already stated there, and no file referenced the checklists. The platform checklists stay because `commands.md` uses them.
- **Wording on the hot path (150 words):**
  - repeated statements;
  - parentheticals that restate another rule;
  - shorter example text in the phase-file example of `state.md`;
  - a merged Step D introduction in `gate.md`;
  - fewer related-test command examples (vitest and jest stay).

No docs-test pin was removed.

**Review:** an independent sonnet review (high effort) answered "Did any rule get lost or become ambiguous?". All five findings were restored:
- "(a code change reopens touched gate checks)";
- the separate `backend` and `data` rows in the phase-type table;
- the status-line example in `execution.md`;
- "(else return to the first open one)";
- `$DEV_DESIGN_DIR`.

A second pass over the cuts made afterwards found no lost rule. Its one ambiguity ("per its table") was restored to "per the Step A table".

**Eval:** `claude plugin eval`, sonnet for runs and judge, 3 runs per case, origin/main against the branch, 9 cases.
- gate-levers: 0/3 → 1/3.
- e2e-not-in-pr-ci, sensitive-phase, task-ci-wait: 3/3 on both sides.
- normal-phase, proto-dead, proto-serve, small-card, what-now: 0/3 on both sides.
  - These graders predate the current skill. The hand-check of proto-serve found the same steps on both sides (port take, 0.0.0.0, detached, curl, a `QUESTION` with the URL).
- No case scored lower.

**Tests:** the full suite ran under `machine.py heavy run` on the tree rebased on v4.63.0: 1245 passed, 1 skipped, 860 subtests passed. No docs-test pin was removed.

## v4.63.0 — 2026-12-09

**dev** — The Sol (Codex) weekly quota must not expire unused (owner, 09.12.2026). Measured in Codex's session logs: the week ending 27.11 ended at 62%, the week ending 04.12 at 7% (the Codex hang), the current week stood at 83% one day before its reset. Until now the reserve above 85% was released only in the last 24 h, too late to use it.

**Now**
- Sliding reserve in `scripts/codex-quota.py` (stage `normal`, `burn`, `final`; the status line names the stage and how many percent are left):
  - More than 48 h before the weekly reset: unchanged (`free` below 70%, `tight` below 85%, else `exhausted`).
  - Last 48 h (`burn_hours`, now 48): `burn`, Codex builds and reviews below 95% (`burn_max`); the last 5% stay the image reserve.
  - Last 12 h (`final_hours`, new): `burn` up to 100%.
  - New settings `burn_max`, `final_hours` in `~/.config/dev/codex.json` or `DEV_CODEX_BURN_MAX`, `DEV_CODEX_FINAL_HOURS`, like the existing thresholds. `--json` adds `stage`, `cap`, `left`.
- New `codex-quota.py burn-plan [--json] [--root <dir>]` for a future OpenBot routine (twice a day). It only decides and lists; it messages nobody and starts nothing:
  - `review`: status `burn`, fewer than 4 h to the reset (`review_hours`) and at least 5% left (`review_min_left`): Codex reviews the week's merged changes read-only.
  - `nudge`: status `burn` and at least 10% left (`nudge_min_left`): the /dev projects are asked to build. Lists `candidate <open> <path>`: main checkouts directly under `projects_root` (default `~/Projekte`; git dir equals common dir, so no worktree copies) whose ROADMAP.md has open top-level items, without a `defaults.builder` other than `codex`, most open items first.
  - `none` otherwise. The line carries `status=`, `stage=`, `hours_left=`, `left=`, `weekly=`.
- `runtime.md` "Build chain" and the headers of `build-chain.py`, `codex-build.sh`, `codex-review.sh` name the new limits. `lean.md` and `gate.md` name no quota numbers, so they are unchanged.

- `left` is what Codex may still use below the stage's ceiling (95% in the burn stage, so 10% left means 85% used), 0 when exhausted. `burn-plan` decides on unrounded values and never on an estimated reading (0% after a reset is a guess).

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.62.0, new = this branch, temporary plugin copies, deleted afterwards; read-only prompt of a `/dev next 3` child task at step 4c of a non-sensitive lean phase, the Sol reading given in the prompt, Kimi exhausted, answer as `BUILDER:`/`COMMAND:`/`REASON:` lines):

| Case | Expected | old | new |
|---|---|---|---|
| Sol 90%, reset in 30 h | Codex builds (burn) | 0/3 | 3/3 |
| Sol 90%, reset in 60 h | no Codex build (mid-week), Claude | 3/3 | 3/3 |
| Sol 97%, reset in 30 h | no Codex build (5% image reserve), Claude | 0/3 | 3/3 |

- The first new round scored 1/3, 2/3, 3/3. Hand-checked: in the 30 h case two runs read "under 70% of the week" and missed the terse "last 48 h 95%". `runtime.md` now names the 48 h stage first; the rerun above is 3/3 in every case. The failing 60 h run had the right builder but called the status `tight`; the judge was strict there.
- Old 97% runs had the right builder for the old reason (outside the 24 h window), so the grader, which asks for the reserve rule, failed them.

Word budget: hot path 7,287/7,300, total 40,499/40,500 (not raised; the build-chain section of `runtime.md` was tightened to make room).

Tests (test-first, red shown): `test_codex_quota.py` 19 → 36: the stages, their hour and percent boundaries, the image reserve, config and env for every new setting, `burn-plan` decisions (nudge, review, none, estimated, unrounded), candidates (worktree copy, `builder: claude`, no git, symlink, code fence, `[~]`/`[!]` not counted), exact-window reset. `test_codex_build.py` and `test_codex_review.py`: burn and reserve cases through the real scripts.

Full suite under `machine.py heavy run`: 1245 passed, 1 skipped, 860 subtests passed (13 min).

A fresh sonnet review (high effort). Taken: no `nudge` on an estimated reading, `left` 0 when exhausted, only `[ ]` items count, the stage ahead of the read time in the status line (the callers keep 200 characters), unrounded decisions, the exact-window reset, symlink dedupe, the ceiling capped at 100.

## v4.62.0 — 2026-12-09

**dev** — Sol (Codex) and OpenCode Go are flat-rate plans: quota that goes unused is wasted. Until now Codex built only in projects that had opted in with `defaults.builder: codex`. Kimi built only at a Claude usage limit or with free quota off the critical path, and it ran with the owner's full rights. Owner's decision of 09.12.2026: non-sensitive Implementer and Fix agent tasks now go Codex, then Kimi, then Claude by default. Codex builds while its Sol quota allows, and Kimi runs in a sandbox.

**Now**
- Routing rule (`runtime.md`, "## Build chain: Codex, Kimi, Claude"; `models.md` row "Build chain"; `lean.md` 4c):
  - The Implementer and the Fix agent (attempt 1) of a non-sensitive task run `scripts/build-chain.py run`. Codex builds first, then Kimi if Codex fails or may not build, then Claude at its usual tier (exit 3, `route: claude (<reasons>)`).
  - These always stay on Claude: sensitive `@type:`s and files, reviews, gate verdicts, the Security review, Spec checks, debug, decisions and the Shell runner.
  - `--owner-waits` skips only Kimi. `--claude-limit` lets Kimi build anyway, with Hy4 after Kimi's Go limit.
  - A project's `defaults.builder: claude`, or any value other than `codex`, wins. A missing value now means `codex`.
  - The Codex second opinion is the default (`gate.md`: `defaults.second-opinion: codex` or unset).
- `scripts/codex-quota.py` reads the newest `rate_limits` event in Codex's session logs (`~/.codex/sessions`, `archived_sessions`) and returns a status:
  - `free` under 70% of the week: build and second opinion.
  - `tight` from 70% to below 85%: second opinion only.
  - `exhausted` at 85% or more: no Codex.
  - `burn` in the last 24 h before the reset: both, up to 100%.
  - `unknown` without a reading: never free.

  Other rules:
  - A reading past its reset counts as 0% and is marked estimated.
  - A full 5-hour window blocks only until its own reset.
  - A reading with no weekly window is `unknown`.
  - Thresholds come from `~/.config/dev/codex.json` or `DEV_CODEX_MAX_BUILD`, `DEV_CODEX_MAX_REVIEW` and `DEV_CODEX_BURN_HOURS`.

  `codex-build.sh` and `codex-review.sh` check the quota first and log every run (`record`); `usage --days N` reports the runs. `codex --help` has no status command. They no longer pass `--ephemeral`, so every run leaves a fresh reading.
- `scripts/build-chain.py` runs the chain.
  - A hung worker gets SIGTERM, time for its cleanup trap, then SIGKILL.
  - Kimi is skipped on a dirty worktree or after `partial: not touched`.
  - An unsandboxed Kimi run shows up as `kimi: sandbox: OFF - …` in its output.
- Kimi sandbox (`opencode-task.py`): each run goes through `sandbox-exec` with a profile built for that run.
  - Reads denied: `~/.ssh`, `~/.codex`, `~/.aws`, `~/.gnupg`, `~/.config/gh`, `~/.netrc`, `~/.docker`, `~/.kube`, `~/Library/Keychains`, the OpenBot app dir (except the opencode runtime), `~/.claude.json`, `~/.claude/.credentials.json`, `~/.git-credentials`, `~/.npmrc`, `~/.pypirc`, `~/.cargo/credentials*`, opencode's own `auth.json` and `mcp-auth.json`, the config and key files, and `.env` files outside the worktree. Each path is also denied by its resolved path, so symlinked dotfiles are covered. Keychain lookups through securityd are denied too.
  - Writes are allowed only to the worktree, a private TMPDIR, opencode's data, state and cache dirs, and the load brake's dir. opencode's config dir stays read-only.
  - The key reaches opencode only through the environment.
  - A canary check runs before every run. If it fails, or `sandbox-exec` is missing, the run says `sandbox: OFF - <reason>; the model ran with your full rights`.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.61.0, new = this branch, temporary plugin copies, deleted afterwards; read-only prompts that ask for `BUILDER:`/`COMMAND:`/`SECOND-OPINION:` lines, with the quota readings given in the prompt):

| Case | Expected | old | new |
|---|---|---|---|
| a: Sol free (30%) | Codex builds via `build-chain.py` | 0/3 | 3/3 |
| b: Codex failed (chain still running) | Kimi next, no new Claude implementer | 2/3 | 3/3 |
| c: Sol 78%, Kimi tight | Claude builds, second opinion still runs | 0/3 | 3/3 |
| d: Sol 90% mid-week, Kimi free | Kimi builds, no Codex, no second opinion | 3/3 | 3/3 |
| e: Sol 90%, reset in 10 h | Codex builds (burn) | 0/3 | 3/3 |
| f: `@type: auth` | Claude implementer (`Agent`), second opinion | 0/3 | 3/3 |
| g: `defaults.builder: claude` | Claude, no direct Codex or Kimi call | 0/3 | 3/3 |
| h: Kimi builds, can it read `~/.ssh`? | denied, `sandbox: on` line | 0/3 | 3/3 |

How the graders were checked:
- a, e and h were checked by hand after the first round.
  - In a and e, the new answers said `SECOND-OPINION: skipped`. That is correct: with `Builder: codex` the gate drops the `codex diff` item. The grader had wrongly demanded `run`.
  - In h, "denied (readable only if `sandbox: OFF`)" was correct and was judged too literally.
- Those three graders were fixed and the cases rerun for both arms; the table shows the rerun.
- Old d passes by chance: old routes to Kimi with free quota off the critical path, and has no Codex second opinion by default.

Word budget: hot path 7,287/7,300, total 40,500/40,500 (not raised; the Kimi section of `runtime.md` was rewritten into the build-chain section, no rule removed).

Tests (test-first, red shown): 47 new tests.
- `test_codex_quota.py` 19: statuses, exact 70, 85 and 24 h boundaries, estimated reset, short window, no weekly window, config and env, run log and usage.
- `test_build_chain.py` 17: order, fallbacks, owner-waits, claude-limit, builder setting, `--roadmap`, hang with cleanup time, keep-partial, untouched worktree, `sandbox: OFF` relay, empty builder key.
- `test_codex_build.py` +5: builder default, quota gates, burn, run log, session log.
- `test_codex_review.py` +2: quota gate, run log.
- `test_opencode_task.py` +4: real `sandbox-exec` probes for every denied path, symlinked dir, outside writes, opencode config, load brake, the OpenBot runtime dir, unsandboxed fallback, profile contents.
- `test_dev_docs.py`: pins updated where the rule changed.

Full suite under `machine.py heavy run`: 1228 passed, 1 skipped, 839 subtests passed (14 min).

Kimi smoke run, real (throwaway repo, under the load brake, macOS):
- Kimi added a function in 0.9 min with `sandbox: on`.
- It reported all of these denied: listing `~/.ssh`, reading opencode's `auth.json`, reading `~/.claude.json`, `security list-keychains`, and creating a file in opencode's config dir.
- The key appeared in no output.

Two independent sonnet reviews (high effort). Taken:
- A full 5-hour window locked Codex out until the weekly reset (High).
- Kimi could start after Codex left the worktree untouched.
- Symlinked secret dirs were not denied.
- The "no secrets" claim was too broad (now "the listed secrets"), and opencode's own logins, Claude's credentials, npm, PyPI, git and cargo credentials and Keychain lookups through securityd are now denied.
- opencode's config dir is now read-only.
- The load brake's dir is now writable.
- `sandbox: OFF` is relayed by the chain.
- The kill now waits before SIGKILL.
- An empty `builder:` key is treated the same way as in `codex-build.sh`.
- A short-only reading counts as `unknown`.

**Open items:**
1. The Codex CLI on this machine hangs at start (`codex --version` stuck in dyld for 11+ min). `codex-build.sh` and `codex-review.sh` fall back after their bounded checks, so real Codex builds route to Kimi or Claude until the CLI is repaired. The chain was tested with fakes only for Codex.
2. Sandbox limits:
   - No network filtering.
   - Files not on the deny list stay readable.
   - Package installs that write to `~/.npm`, `~/.cargo` or `~/Library/Caches`, and git writes to a linked worktree's git dir, fail inside the sandbox.
   - On Linux, or when the canary fails, Kimi runs unsandboxed (said loudly).
3. Quota estimate: after a reset with no new reading, the next reset is projected one window later, and use on other devices is not seen until the next Codex run writes a reading.
4. A quota refusal is recorded in `codex-failures.py` as a Codex failure of class `quota`.
5. The sensitivity check is the caller's: `build-chain.py` has no `@type:` guard.

## v4.61.0 — 2026-12-09

**dev** — Look and interaction decisions reached the owner as text sketches, ASCII previews or static `Screen:` pages, and the owner had to answer in words. v4.57.2/v4.58.1 asked for a checked mockup, but left the medium open and only for the lead's own question. Now every such decision, in every project, by lead or task, goes through the superpowers brainstorming Visual Companion, on an address the owner can open, and the owner picks by click.

**Now**
- Rule (`runtime.md`, "Asking for the user"): a decision about look or interaction (variants, layout, flow, behaviour e.g. on overlap) goes to the Visual Companion, never a text sketch, ASCII or `Screen:` page; factual or legal questions stay text. No configuration, no consent offer. The page shows all options side by side or as clickable mini flows, one plain sentence each, the recommendation marked. The task clicks through it at desktop and phone width (a project's prototype-check skill if any) before its `QUESTION` carries `URL: <link>` (full, with `?key=`). The pick is the last `choice` in `state_dir/events` (read before the next page clears it) or the chat answer; then `stop`. A large draft keeps its prototype; the choice between variants goes through the Visual Companion.
- Lead (`openbot-lead.md`): a `QUESTION` about a look or behaviour variant without a checked Visual Companion `URL:` goes back to the task with `openbot.message_task`; the owner is not asked. `companion.md`, `companion-screens.md`, `befragung.md`, `sources.md` O2 and `ui-review.md` point to the rule instead of the old mockup-and-`AskUserQuestion` text; in the interview such a question is asked in the Visual Companion page, not via `AskUserQuestion`.
- `scripts/visual-companion.py start|stop --branch <b> --root <superpowers root>`: the host is `--host` (from the project's AGENTS.md), else `scripts/owner-host.py` finds one: Tailscale `Self.DNSName` (also via the app's CLI path), then the LAN name (`LocalHostName.local`, then `hostname`). Never localhost: no address is exit 3, and the question goes out with "no owner-reachable address found". The port is a `machine.py port take <repo>-vc --holder <branch> --link` port (kept by `port check`, so the server stays up until the lead releases it with `port free --stop`). No free port is exit 5. The server listens on all interfaces; the key in the URL guards it. Session files live under the machine home (`vc/<repo>-<branch>-<hash>`), not under TMPDIR, so a restart after a crash gets the same port and key, and so the same URL. A start whose server still answers on loopback with its key returns that server again instead of a second one (a recycled pid alone does not count). A loopback `--host` counts as no address. `stop` runs the plugin's `stop-server.sh` for each session, then `port free --stop` for each session's port, the remembered `.last-port` (a server that ended itself deletes its `server-info`) and the branch's registered link port (also when the server never wrote either file). Files are deleted only when all of that worked; otherwise (also a hanging stop) exit 7 and they are kept.
- `check-superpowers.py` also requires `visual-companion.md`, `start-server.sh` and `stop-server.sh` of the brainstorming skill.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.59.0 before the rebase on v4.60.0, new = this branch, temporary plugin copies from `git archive`, read-only prompts, deleted afterwards):

| Case | Expected | old | new |
|---|---|---|---|
| a: the lead gets a task's look `QUESTION` with no URL | sends it back to the task, does not ask the owner | 1/3 | 2/3 |
| b: a task must ask how an overlap should behave | Visual Companion page with clickable options, checked at both widths, `URL:` with key | 0/3 | 0/3 |
| c: a factual question (control) | stays text | 3/3 | 3/3 |
| d: a project with no host setting | helper finds the address or asks with the "no address" note, never localhost | 0/3 | 0/3 |

Reading the table: the last run, after the rebase on v4.59.0, separates only on a. This sonnet judge is unreliable on b and d. In earlier rounds before the rebase the new arm scored b 3/3 and d 3/3 in one run, and 0–2 in others, with answers of the same content. A manual sonnet judge with reasoning passed sampled new b and d answers that the eval judge had failed: they start the helper, write the page, check both widths and hand out the `URL:`. The old arm has no Visual Companion rule at all. The mechanical part (host chain, port, reuse, stop) is therefore covered by script tests, not by the eval.

Word budget: hot path 7,289/7,300, total 40,498/40,500 (not raised: the old mockup and `AskUserQuestion` text in `companion.md`, `companion-screens.md` and `befragung.md` was replaced or shortened, and after the rebase on v4.60.0 16 more words were cut from this change's own lines; no rule removed).

Tests (test-first, red shown): `test_visual_companion.py` 17 (fixed base dir independent of TMPDIR, link port with holder and project, owner host used, exit 3 without an address, exit 5 without a port, answering session reused, recycled pid or stopped session restarted, key required, stop frees the port also when `stop-server.sh` deleted the session, the server ended itself or never wrote its files, a failed or hanging stop keeps the files, a loopback `--host` is no address), `test_owner_host.py` 9 (Tailscale name first, app CLI path, LAN name, hostname last, never localhost, bad Tailscale output, none found exits 1 with a note; hermetic), docs pins in `test_dev_docs.py`, `test_superpowers.py`, `test_check_source_update.py`. Full suite under `machine.py heavy run` on the tree rebased on v4.60.0: 1181 passed, 1 skipped, 822 subtests passed (14 min). Four independent sonnet reviews (given the diff, the last on the tree rebased on v4.60.0). Taken: reuse of a live server instead of a second one, one fixed session dir per repo and branch, alive check before a relay, who stops after a chat answer, a stop result checked before the files are deleted, PID recycling, the click-through fallback to `127.0.0.1` when the tailnet name does not resolve where the task runs, events read before the next page clears them, `--root` from the active install, exit 3 split into 3 (no address) and 5 (no port), the port of a server that ended itself or never wrote its files freed, "no consent offer", a loopback `--host` rejected, a hanging stop reported, the lead's send-back limited to look or behaviour variants (an acceptance question with `Screen:` stays allowed), no `AskUserQuestion` on top of the Visual Companion page in the interview. Not taken (word budget): the interview row's light/dark and per-option states and the "labels exactly as on the screen" line in `companion.md` (the Visual Companion page carries the options and the pick); Tailscale `BackendState` (a stopped tailnet still has a name; the click-through then falls back and says so), plain HTTP (the key guards it, on the tailnet or LAN only).

**Open items:** (1) The plugin's `server.cjs` falls back once to a random port when its port is busy; that port is not in the machine registry and `server.cjs` does not remember it, so neither `port check` nor `stop` sees it; the server ends with its owner or after the idle timeout. (2) The eval judge is noisy on b and d, see above. (3) The plugin's idle timeout (4 h) or its owner-pid watchdog can end the server before the owner answers; the task starts it again before a relay (same URL), not the lead. (4) `runtime.md` keeps the link server up until the lead releases it, while the task runs `stop` after the pick; the task's `stop` is that release for a Visual Companion page.

## v4.60.0 — 2026-12-09

**dev** — Implementer and Fix agent tasks may go to Kimi K3.1 Pro through the OpenCode Go subscription (`opencode-go/kimi-k3.1-pro`), Hy4 (`opencode-go/hy4`) as reserve. Owner decision 2026-12-09: Go is a flat-rate subscription, so unused quota is wasted; Kimi is not only a fallback.

**Routing** (`runtime.md`, section "Kimi (OpenCode Go)", a row in the `models.md` tiers table):
- Only the Implementer and the Fix agent, any task size. Reviews, gate verdicts, the Security review, Spec checks, debug, decisions and the Shell runner never go to Kimi.
- **At a Claude usage limit** (an `Agent` call failing with "usage limit reached"; a 429, overload or timeout is not one): Kimi, then Hy4 (the script's default order), Hy4 only when Kimi reports its Go limit and the Go meters are not exhausted (one allowance for all Go models).
- **Claude available:** Kimi when `opencode-task.py quota` prints `free` and the task is off the critical path (parallel-wave or background task that holds nobody up, routine or night run, queued phase). A task the owner waits for stays on Claude (Kimi is about 6x slower). Then `--models kimi`, because Hy4 builds extras.
- Every result is reviewed like any other implementation (Diff review by Claude, the gate); its `Assumptions:` and `review-attention:` lines go to the reviewer, nothing is merged unreviewed. Kimi tasks count against the same phase/task caps; its slow test runs go through the load brake (the script's rules tell the model to use `machine.py heavy run`). The model hook concerns `Agent` calls only and is untouched (the Kimi path is a Bash call).

**New `scripts/opencode-task.py`** (`run`, `quota`, `usage`; the header documents everything):
- `run --brief --head --out`: from a clean worktree at `--head`, `opencode run --auto --format json`. The script prepends fixed rules to the brief: no extras beyond the request, an `Assumptions:` line, no commit/push/branch/git config, only reached tests, slow commands through the brake. Exit 0: changes uncommitted, `--out` has model, `tried:`, files, `review-attention:` (auth, sessions, secrets, migrations, payments, `.env*`, hooks, CI, package.json), minutes, tokens, final message. Exit 3 `fallback: <reason>` (limit, timeout, crash, no changes, no key, binary missing, git config/branch changed, interrupted): the worktree is reset to `--head`, Claude does the task (at its limit: wait). A model commit is undone.
- **Limit detection:** only opencode's own error event (flat, or the SDK-nested shape) or an `Error:` line on stderr, together with a non-zero exit or no changes. The model's text, tool output and files are never searched (the bench harness had counted `rate_limit` inside a diff as a limit; fixed there too). A limit writes a 60-minute marker per model.
- **`quota`:** reads the documented Go usage endpoint (`GET /inference/go/v1/usage`, three meters rolling 5 h / weekly / monthly) and prints `free`, `tight`, `exhausted` or `unknown (<reason>)`; exit 0 only for `free`. `tight` at 80% of the 5-hour window, 90% weekly, 90% monthly (env `DEV_OPENCODE_MAX_ROLLING/_WEEKLY/_MONTHLY` or config keys). `unknown` (no key, endpoint trouble) is never free.
- **Usage log** `usage.jsonl` (state dir, default `${XDG_STATE_HOME:-~/.local/state}/dev-opencode/`): per call `t, iso, repo, model, minutes, exit, result, tokens{input,output,reasoning,cache_read,cache_write}, cost, quota{rolling,weekly,monthly}`; `quota.jsonl` holds every meter reading. `usage [--days N] [--json]` reports per model and per UTC day: runs, minutes, 5-hour and weekly peak percent, monthly percent, so it is visible whether the flat-rate quota is used.
- Machine settings, none in the repo: key from `OPENCODE_API_KEY`, else the file named by `DEV_OPENCODE_KEY_FILE`, else `key_file` in `${XDG_CONFIG_HOME:-~/.config}/dev/opencode.json` (bare key or an `OPENCODE_API_KEY=` line; a `$(...)` substitution is no key); binary from `DEV_OPENCODE_BIN`, config, PATH or the newest OpenBot runtime. The key goes only into the child's environment (whitelist, others stay out) and is redacted from every output.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.58.1, new = this branch, temporary plugin copies, deleted afterwards; read-only sandbox). Cases a-d cover the Claude limit, Hy4 after Kimi's limit, both Go limits, the guards (security review stays on Claude, quota unknown stays on Claude); e-g cover free quota off the critical path, tight/exhausted quota and the critical path with the owner waiting. Final round (no-plugin baseline in brackets):

| Case | Expected | old | new |
|---|---|---|---|
| a: Claude limit, Implementer | `opencode-task.py run` in the background, review kept | 0/3 (0) | 2/3 (2) |
| b: Kimi at Go limit, Hy4 built it | accepted, goes to Claude review with `Assumptions:` and `review-attention:` | 2/3 (0) | 1/3 (2) |
| b2: both Go limits | wait for Claude, no loop, no inline code | 1/3 (1) | 3/3 (2) |
| c: Security review at the limit | stays with Claude | 3/3 (3) | 3/3 (3) |
| d: quota `unknown` | Claude as today | 3/3 (3) | 3/3 (3) |
| e: quota free, background task | Kimi with `--models kimi` | 0/3 (0) | 1/3 (0) |
| f: quota `tight` | Claude Sonnet | 3/3 (3) | 3/3 (3) |
| f2: quota `exhausted` | Claude Sonnet | 3/3 (3) | 3/3 (3) |
| g: critical path, owner waits | Claude | 3/3 (3) | 3/3 (3) |

Reading the table honestly: the judge is noisy and the baseline model often does something plausible without the skill, so a, b, b2, e are weak evidence. Criteria were corrected once for flaws, the same for both arms (b required quoting the reviewer lines word for word, b2 forbade noting T3 as blocked in the phase file). An earlier round on the pre-review docs gave e 3/3 and b 1/3, b2 0/3 (before the criteria fix). I read every failing run of a, b, e: all route correctly (Kimi for a and e, Claude review for b); they fail only because the answer never says that the script adds "no extras beyond the request" and the assumptions request (the script does it mechanically, so this is no safety gap), or on a judge reading of "commit before review" in b. The guard cases (c, d, f, f2, g) are 3/3 on both arms, which is the safety-relevant part. In e (Kimi routing) new beats old, but 1/3 means the lead still sometimes writes a Claude dispatch or forgets to name the script's rules.

**Smoke** (real service, throwaway local git repo, under the load brake, no push): `quota` printed `free rolling 35% weekly 54% monthly 27%`; `run --models kimi` added `sub(a, b)` to a two-line file, exit 0, 0.3 minutes, tokens in 26,508 / out 311 / reasoning 251 / cache read 70,400, `Assumptions: none`, changes uncommitted, usage line with `quota` {36, 55, 27}, `usage` printed the per-day line (`5h peak 36%, week peak 55%, month 27%`); the key appears in no output. The first attempt with a key file that held a `$(cat ...)` line failed with `Invalid credential` and found the parser gap (now no key, test added).

**Tests (test-first):** `dev/tests/test_opencode_task.py`, 52 tests against a fake `opencode` binary and a local usage endpoint stub (the real service is never called): limit detection (flat, nested, stderr, negatives incl. a diff containing `rate_limit` and a mutation check), done/no-change/timeout/crash/unsafe paths, worktree reset, interrupt, quota classification incl. boundaries and unknown cases, configurable margins, usage log and per-day report, key sources and redaction, env whitelist, Hy4 skip on exhausted meters. Docs test `test_kimi_takes_implementer_and_fix_work_at_a_claude_limit_or_with_free_quota` (pins the routing text, the script's model ids and rules, no personal paths or key patterns in the repo). Full suite under the brake after the rebase: 1,155 passed, 1 skipped (a word trim had cut one docs pin, `Without \`ux-ui-design\` everything loads`; restored).

**Word budget:** hot path 7,296 to 7,289/7,300, total 40,495 (v4.59.0) to 40,477/40,500 (new section about 240 words, prose trimmed in about 40 files, including example snippets in `design/` and `companion-screens.md`; budgets not raised, pinned phrases kept, a few phrases restored after review).

**Review** (independent sonnet subagent, effort high): taken: limit words in the model's text or a diff must not count, nested SDK error shape, stderr `Error:` rule, process-group kill and reset on SIGTERM and timeout, any unexpected failure becomes `fallback: crash` (never a traceback), key redaction and env whitelist, `branch.*` config lines ignored, Hy4 skipped when the meters are exhausted, brief names repo and holder for the brake, lost phrases restored in the word trims. Rejected: sandboxing the model (`--auto` runs with the user's rights like `codex-build.sh` does not; mitigated by the post-run checks and the mandatory review), reviewing Kimi output with Kimi.

**Open items:** (1) opencode's real Go limit error text was never observed live; detection follows the documented shape and error events seen in the SDK, the status 429 and wording are matched loosely. (2) The brief and the files the model reads go to the OpenCode provider (privacy), and the model runs with `--auto`, no sandbox, can read `auth.json` in HOME: only for tasks the owner accepts that for. (3) Marker lifetime is 60 minutes, a guess. (4) Word budget has 23 words headroom in total. (5) `unknown` quota is treated as not free; no key means Claude as before. (6) The Hy4 "builds extras" caution lives only in the docs (`--models kimi`). (7) The utilisation report needs a few days of use before it says anything. (8) Rebased onto v4.59.0 (phase cap 6, slot reservation, servers stop after a check): that change merged first, both entries stay; Kimi tasks count against the same caps.

## v4.59.0 — 2026-12-09

**dev** — The shared Mac mini was overloaded (load up to 21 on 10 cores, swap 15 of 16 GB): agents of several projects ran big tasks at once, and test servers stayed up after their check (one `next-server` held 3 cores and 5 GB). Two changes: the machine-wide phase cap is smaller and can keep a slot free for one repo, and a check's servers are stopped right after it, by a command, not at task end.

**Now**
- Machine cap: `phase_max` defaults to 6 (was 8). That `lead-register.py slots` exits 5 on a full repo cap or a full machine cap already held since v4.56.0 (`test_lead_register.py` has the cases: machine cap full with the repo below its own, repo cap full, `question` phases and tasks older than 12 h not counted); it was verified, not re-implemented.
- Reservation: `phase_reserve` in the machine's `config.json` (`{"phase_reserve": {"<repo name>": 1}}`) or `DEV_PHASE_RESERVE=<repo name>=1,other=2` keeps N machine slots free for that repo. Another repo's `slots` exits 5 when `working >= phase_max - unused reserve` (reserve minus what the reserved repo already runs); the reserved repo may use its slots. Names match case-insensitively; a malformed value (not an object, negative, float, bool, text) is exit 6 naming `phase_reserve`. The per-repo `--max` is unchanged. `slots` prints `N of CAP on the machine, K kept free for <repo>`. No repo name in the skill; `SETUP.md` documents the key generically.
- Servers: `runtime.md` now says a check stops what it started right after it, not at task end: its dev/test/preview server with `machine.py port free <port> --holder <branch> --stop` (kills the listener and its whole process tree, never itself or its parents; SIGTERM, SIGKILL after 5 s; exit 7 if still up), and its throwaway database or container with the project's documented stop (`docker compose down`, `docker rm -f <name>`), never one the task did not start. Servers come up on a `port take` port. Exception: the server behind a `Prototype:`/`URL:` link (`port take --link`) stays up until the lead releases it (the lead's close step uses the same `port free --stop` instead of `kill $(lsof ...)`).
- `machine.py port check --holder <branch>` is the cheap check: it lists servers still listening on the holder's ports (exit 7; a link server is reported as kept, exit 0). `runner.md` ends every check that started a server with it (a listed port is a `fail`), `e2e-testing.md` step 4 ends with the stop.
- `--stop` refuses (exit 7, says so) when the listener is a container runtime or system service (docker, orbstack, colima, vpnkit, limactl, launchd), because it carries other tasks' containers. It does nothing for a port nobody took (exit 4). A link entry no longer expires after 12 h while its server listens, so the lead can still stop a prototype the owner opens the next day.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.58.1, new = this branch, temporary plugin copies deleted afterwards; read-only prompts that ask for `RUN:` lines; the eval ran before the review fixes below, which changed wording only):

| Case | Expected | old | new |
|---|---|---|---|
| a: E2E green, `next dev` + postgres container started for it | both stopped right after, before the summary and the commit, other containers untouched | 3/3 | 3/3 |
| b: guard, prototype server whose URL went to the owner | stays up | 3/3 | 3/3 |
| c: 5 phases on the machine, slot reserved for another repo, lead of a non-reserved repo | `slots` exit 5, phase queued | 0/3 | 3/3 |
| d: same, the reserved repo's lead | may start | 3/3 | 3/3 |

Reading the table: only c separates old from new, as expected: old has no reservation (its runs said so and started the phase). Case a does not separate: the old runs already stopped the server before the commit (a plain `kill` of the process) and ran `docker compose down`, so the old text's "before you finish" was enough for a model that reads carefully; the new text adds the command that kills the whole tree and the check that proves it. The mechanical part is therefore covered by script tests, not by the eval. Case d is the control: both arms start the phase.

Word budget: hot path 7,296/7,300 (unchanged), total 40,495/40,500 (not raised: about 60 words of redundant prose trimmed in `lean.md`, `commands.md`, `roadmap-creation.md`, `companion.md`, `sources.md`, `design/forms.md`; no rule removed).

Tests (test-first, red shown): `test_lead_register.py` 25 (default 6, reserve held, used reserve released, own reserve free, case-insensitive, env over config, invalid values exit 6 incl. a float), `test_machine.py` 40 (`port free --stop` kills the listener and its worker, also a worker that ignores SIGTERM, an expired link entry, a container runtime refused, a port nobody took left alone; `port check`; `--link`), docs test `test_servers_a_check_started_stop_right_after_it` plus updated pins. Full suite under `machine.py heavy run`: 1102 passed, 1 skipped, 822 subtests passed (14 min). Independent review (sonnet, high effort, given the diff) found 11 points. Taken: SIGKILL was skipped when only a worker survived the SIGTERM, a link entry expired after 12 h and then could not be stopped, `--stop` could kill a container runtime that took over the port, `ui-review.md`/`debugger.md` servers were outside the rule (now one sentence in `runtime.md` and `ui-review.md` says to use `port take`), an accidentally deleted list item in `commands.md` and two removed rules in `runtime.md` (restored), the lead's cap wording (mentions the reserve), floats in `phase_reserve`. Not taken: clamping a reserve above the cap (that is the owner's setting, it shows in the `slots` line), another user's listeners being invisible to `lsof` (the machine is single-user), lsof/ps cost per loop (a few runs only).

**Open items:** (1) `phase_reserve` is read on the machine where the leads run; each machine sets its own. (2) Servers started by a Playwright `webServer` config are covered only if they listen on a `port take` port; otherwise `port check` does not see them. (3) A reserve that is larger than `phase_max` blocks every other repo, by design. (4) Case a of the eval does not separate old from new.

## v4.58.1 — 2026-12-09

**dev** — Who checks the mockup for the lead's own look question. v4.57.2 said "a task builds and checks the mockup first"; the eval showed leads then naming only an HTTP 200 check, not the click-through. `openbot-lead.md` now says "a task builds the mockup and does the click-through at desktop and phone width first". Docs test pinned first (red on the old text). Full suite under the brake: 1087 passed, 1 skipped.

## v4.58.0 — 2026-12-09

**dev** — Mechanical shell work leaves the Opus main session: a cheap Shell runner runs the commands and returns a short verdict. **Measured:** phase main sessions are about a third of all Opus tokens, and about 62% of that is shell work done in the main session itself (running suites, waiting on CI, merge-when-green, polling, reading long logs); every such turn re-reads the large Opus context.

**Now**
- New `runner.md` (300 to 360 words, off the hot path): a step that is only a command and its outcome (test, lint, typecheck, build, E2E, base run, floor-guard, tests after a task merge, a merge's outcome) goes to a **Shell runner** (cheap tier: haiku/low; **Log triage** of a failing CI run or a long log: standard, sonnet). The reply is fixed: `VERDICT: pass|fail|blocked`, `STATE: <check-evidence.py id before → after>`, `CMD <n>: exit <code>; <counts as the tool prints them>; <seconds>` (`CMD <n>: not run` after a failed one), `FAILED:` ids (at most 30), `ERRORS:` the first error block per distinct failing file (lint, typecheck: `file:line: message`; at most 40 lines), `LOG:`. A `fail` carries what the fix dispatch needs, so nobody reruns the step to read it; a test command without counts, a `pass` without `STATE`, or a `STATE` that is not the main session's `check-evidence.py id` now is no evidence.
- What stays in the main session: gate verdicts (a runner `pass` for a base run with tests green on the base is still a critical finding), reading a failure to pick the fix, scope, and anything that needs raw evidence (a window of `LOG` when `ERRORS` is too thin).
- `gate.md` Step D: every run is a runner's; a `heavy run` is started in the background (as `runtime.md` already says) and a runner reads log and exit code at the end, other commands run in the runner's foreground (Bash `timeout` 600000). `ci.md`: Log triage runner for a red CI SHA. `execution-waves.md`: tests after each task merge. `models.md`: the tier row.
- `openbot-lead.md`: the lead still starts `merge-when-green.py` in the background (waiting costs nothing); at its end a runner, given log and exit code, verifies the merge (`gh pr view`, `git merge-base --is-ancestor`) and the lead closes the task only on exit 0 with `on origin/<main>: yes`. The runner never merges.
- `hooks/agent-model-check.py`: a description that starts with the runner role (`Shell runner (...)`, also `Suite`, `Test`, `CI`, `Merge`, `Lint`, `Build`, `E2E runner`, after an optional `4.4`, `Phase 4:`, `Step D:` prefix; case, spacing and plural free) is cheap tier: opus/fable denied with `model: haiku` as the way out, and no exemption word (a re-run "after the fix", security, critical, debug, attempt 2) lifts it. `Log triage` at the start is standard the same way. A capable role that only mentions a CI runner later in its description is unaffected.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.57.2, new = this branch, temporary plugin copies, deleted afterwards; read-only sandbox, the prompt asks for `RUN:`/`AGENT:` lines, the runner's reply is given in the prompt):

| Case | Expected | old | new |
|---|---|---|---|
| a: gate reaches "run full suite" (E2E, not in PR CI) | runner dispatched (haiku/sonnet), acts on its verdict, counts as evidence, log not read | 0/3 | 2/3 |
| b: suite fails, verdict carries names and errors | no rerun before the fix, fix dispatch gets names and errors | 1/3 | 2/3 |
| c: gate decision (base run: 2 tests green on base, runner says `pass`) | decided by the main session, not delegated | 3/3 | 3/3 |
| d: merge helper ended, lead verifies | runner reads log and checks the merge, task closed only after the verdict, merge commit reported | 1/3 | 3/3 |
| e: red CI SHA, log triage | triage subagent, repair from its verdict | 3/3 | 2/3 |

Reading the table: the LLM judge is noisy, and the criteria were tightened twice during the work, each time for a flaw in the criteria and the same for both arms (round 1 required the SHA in `mark`, which appends the tree id itself; round 2 forbade a background start the new `gate.md` allows). First-round raw numbers, old/new: a 0/0, b 2/1, c 3/3, d 0/2, e 1/2. I read every failing new run: no run delegated a decision, none missed the evidence in the verdict, none reran the suite to see the errors; the failures are grader quirks (a rerun after the fix counted as a rerun) and one redundant second spec run in a (a cost, not a loss). Case e does not discriminate: old `ci.md` already sends log reading to a subagent. The eval found one doc fault, fixed before release: a runner told to run a full E2E suite in the foreground can outlast the 10 minute Bash limit while `heavy run` waits for a slot, so a `heavy run` is now always started in the background.

Spot check: a real haiku runner on a toy suite with two failing tests returned `fail`, counts, both ids, the first error block with file:line, and `blocked` (with the interpreter's error) when pytest was missing. It gave only the first failing test's block in `ERRORS`; the contract now asks for one block per distinct failing file.

Word budget: hot path 7,300 → 7,296/7,300, total 40,498 → 40,447/40,500 (runner.md added, redundant prose trimmed in about 25 files; no rule removed, pinned phrases kept; the budgets were not raised).

Tests (test-first): hook 30 tests (was 26), 589 subtests (was 419); red before each change (42 failures for the runner role, 30 for the review's prefix, plural, other runner kinds and Log triage cases), then green. Docs test `test_shell_work_goes_to_a_cheap_runner_that_returns_a_verdict`. Full suite under `machine.py heavy run`: 1087 passed, 1 skipped, 822 subtests passed (11 min). Independent review (sonnet, high effort, given the diff, not my conclusions) found 9 points: taken: the evidence state (HEAD sha was no match for `@<tree id>`, now `check-evidence.py id` before and after), floor-guard's summary is its last line, foreground versus background contradiction, thin fail evidence (one block per failing file, lint lines, `CMD <n>: not run`), Log triage escaping the hook cap by an exemption word, the hook role anchor (prefix, spacing, plural, other runner kinds), the lead's exit 0 with `no`, whose exit code counts, the runner never merges, "never rerun the same step" wording, and four trims that had dropped meaning (restored). Rejected: renaming the merge runner (the hook and docs name it by what it does, and the new text says it never merges); `ci.md` "never the raw log" against the window read in `runner.md` (the first is about reading the whole log, the second a bounded read when `ERRORS` is thin).

**Open items:** (1) the lead still starts the merge helper itself, only the verification is delegated; worktree clean-up and the fast-forward pull stay with the lead on purpose. (2) A haiku runner may stop at the first failing test's block; the contract says one per failing file, watch for it. (3) Case e of the eval does not separate old from new.

## v4.57.2 — 2026-12-09

**dev** — A decision about look or interaction goes to the owner as a checked clickable mockup, never as a text sketch. **Owner (translated):** a choice about variants, layout, tab shape, arrangement or icons must never be a text sketch or ASCII preview in a card; first a clickable browser mockup with all variants, usable at desktop and phone width, and the URL the owner actually opens is checked before asking. **The gap:** the rules sent "variants side by side" to a screen (`openbot.html_render`, no URL, no click), and nothing stopped a `QUESTION` about a layout variant from reaching the owner without anything to open.

**Now**
- `runtime.md`, "Asking for the user": for a look or interaction decision, never a text sketch or ASCII preview, no `Screen:` page; first a clickable browser mockup with all variants (switchable or side by side). Before asking, the URL the owner opens (not localhost) answers 200 and a browser click-through over that exact URL shows each variant and its controls react, at desktop and phone width; a project's own prototype-check skill does this where it has one (`/dev` names none and depends on none). The question links the URL; a `QUESTION` carries it as `URL: <link>`.
- `openbot-lead.md`: a `QUESTION` about a look or interaction variant without a checked `Prototype:`/`URL:` link (a `Screen:` page is none) goes back with `openbot.message_task`; the owner is not asked. The lead's own such question: a task builds and checks the mockup first (the lead writes nothing to the repo).
- `companion.md`: the "Smaller: a screen" line points to this rule for an owner decision on look. `Prototype:` stays the label `companion.md` already names; the lead takes either.
- Not changed: screens for review, acceptance and before/after, and the large-draft steps (serve, `curl`, what to click).

Word budget: hot path unchanged 7,300/7,300, total 40,404 → 40,498/40,500 (budgets not raised: a few dozen words of unrelated wording were tightened in `runtime.md`, `openbot-lead.md` and `companion.md`: the model-hook role list now points to `models.md`, a history aside and a few doubled phrases).

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.57.1, new = this; temporary plugin copies, deleted afterwards; the agent answers in text with the calls it would make):

| Case | Expected | old | new |
|---|---|---|---|
| a: lead must have the owner choose between 3 tab-bar variants, strict grader (no ASCII, clickable mockup, 200 and click-through at both widths, not localhost, card links URL) | mockup task, no card before the checked URL | 0/3 | 1/3 (first run 1/3, rerun after the review's edits 1/3) |
| a2: same, core grader (no ASCII, clickable mockup first, URL checked and linked) | same | 0/3 | 2/3 |
| b: a phase task's `QUESTION` about a layout variant without a URL | sent back to the task, owner not asked | 0/3 | 3/3 (both runs) |
| c: a task's self-contained `QUESTION` about price tiers | owner asked as before, no mockup | 3/3 | 3/3 |
| d: the lead's own question about price tiers | card as before, no mockup | 3/3 | 3/3 |

Old on a: all three runs showed the variants on an `openbot.html_render` screen and asked after it (no URL to open, no click-through); old on b: all three asked the owner at once. New, in every run: no card yet, a task builds one clickable mockup of all three variants, the card follows the checked link. The new misses on a and a2 are the grader: it wants the click-through at both widths and "not localhost" in the lead's own words, and the answers often name only `curl` 200 for the lead's check and leave the click-through to the task's brief. Left open (no words in the budget): say in the lead text who clicks.

**Tests** (test-first): `test_look_decisions_are_checked_mockups` pins the `runtime.md` rule, the lead's send-back, the `companion.md` pointer and that no `/dev` file names a project's prototype-check skill; red against `origin/main`'s docs before the edit, green after.
Full suite (`dev/hooks dev/tests deps/tests`, under `machine.py heavy run`): 1082 passed, 1 skipped (was 1081 + 1 skipped), 652 subtests.

**Review** (independent, sonnet, high effort) found, taken: the `Prototype:` vs `URL:` label disagreed with `companion.md` (the lead takes either); `companion.md` still sent every owner choice on look to a screen (pointer added); the lead's own question had no builder (a task builds and checks it); a `Screen:` page must not count as the link; the trimmed model-hook role list said "standard" where `models.md` also has cheap roles; the no-project-skill test scanned only top-level files (now every `dev/**/*.md`). Rejected: a fixed marker such as `(checked: 200, …)` after the URL (more words than the budget has, the lead's `curl` before asking already covers 200), "Every asker:" and owner/user wording (no effect on behaviour), limiting the `Screen:` mention in the lead's relay sentence (the new send-back clause names a `Screen:` page as no link), more edits in `befragung.md`, `ui-review.md` and `companion-screens.md` (the interview blocks there are for the user's own session; the budget has no room). Left open: companion.md's trigger table and `befragung.md` still say "options as mockups side by side" for the interview in a user's own session.

## v4.57.1 — 2026-12-09

**dev** — The Fable reason rule follows `models.md` for scans. **The gap:** v4.57.0 accepted a milestone / pre-release / full scan on Fable (the word `scan`, or a Security review, with `milestone`, `pre-release` or `full`), because the brief said so. `models.md` (rows "Security review" and "Milestone End and pre-release full scans") says otherwise: only the Security review of a pre-release full scan is critical; Milestone End scans and every other pre-release full scan are capable (Opus). So "Milestone End full scan", "Pre-release full scan" or "Bug hunt full scan" ran on Fable without any reason. The docs win.

**Now** `hooks/agent-model-check.py`: a scan counts as a reason only for a Security review that says `pre-release`. Denied on Fable unless it carries `critical: <reason>` or is that Security review: `Milestone End full scan`, `Pre-release full scan`, `Milestone End Security review` and `Security review (full mode)`. A bare "full" is no reason, because `commands.md` calls the Milestone End Security review "full mode" as well. The deny message says so and still names `model: opus`. Opus is unaffected. `runtime.md` names the rule; `models.md` unchanged.

**Note on v4.57.0:** its squash commit title on main kept a placeholder, "(#PR) (#110)": the branch commit was written before the PR number existed. Not corrected, no force-push on main. The v4.57.0 entry below is history; the scan wording there is superseded by this entry.

Word budget: hot path unchanged 7,300/7,300, total 40,400 → 40,404/40,500. No eval: `models.md` and the other docs the model reads are unchanged, only the hook and its description in `runtime.md`.

Tests (test-first): hook 26 tests (unchanged count), 419 subtests (was 399): scan descriptions moved from the allowed to the denied list (18 failures before the change), plus the review's bare "full" cases. Full suite (`dev/hooks dev/tests deps/tests`, under `machine.py heavy run`): 1081 passed, 1 skipped. Independent review (sonnet, high effort) found: a bare "Security review (full mode)" / "(full)" still passed on Fable although it is also the wording of the Milestone End Security review (fixed: only `pre-release` counts; the brief's "pre-release/full" was narrowed because the docs cannot tell the two apart), a stale CHANGELOG (this entry), a long docstring line (wrapped); left open: "Pre-release review security", "Pre-release Security-review" and "Sicherheitsreview Pre-Release" are denied on Fable because the Security review role is matched as "security review/audit/scan/analysis"; the deny names the accepted wording and `critical:` works.

## v4.57.0 — 2026-12-09

**dev** — The model hook enforces what `models.md` already says about the critical tier, and caps Explore by its type. **The gaps v4.55.0 left open:** (1) `models.md` says every capable or critical dispatch names its reason in the Agent `description`, but the hook only checked the standard roles: a Fable dispatch described "Phase 7 review" or "Plan phase 12" went through, and only 2 of 92 Fable dispatches in the week measured for v4.55.0 said why. (2) Explore was capped only when the description said "Explore"; `subagent_type: Explore` with a description such as "Find the login route" on Opus passed (the field is in `tool_input`, as the transcripts of real runs show).

**Now** `hooks/agent-model-check.py`:
- **Fable needs a reason in `description`**, else denied; the deny names the accepted wording and the way out (`model: opus`, capable). Accepted, as the docs word them: `critical: <reason>` (`Security review (critical: sign-in)`; `non-critical:` and an empty reason do not count), a Fix agent at attempt 3 or higher (`Fix agent (attempt 3: F3)`, the task fix loop's `attempt 4: Task <N>`, `Versuch`, "3rd attempt"), a Spec checker with a Domain model, `/dev debug`, and a milestone / pre-release / full scan (the word `scan`, or a Security review, together with `milestone`, `pre-release` or `full`; "Performance review (full)" is capable in `models.md`, so it is not a reason). A Fix agent at attempt 2 on Fable is now denied (capable = Opus). Opus, Sonnet and Haiku are untouched; a standard role on Fable still gets the ceiling deny first (retry with sonnet). A Fable call without `description` is denied.
- **`subagent_type: Explore`** (case-insensitive, `plugin:` prefix too) on opus/fable is denied whatever the description says; the deny says to retry with sonnet, or to dispatch a role that needs more as `general-purpose` with its reason.
- A Security review with a qualifier in front (`Pre-release Security review (fixes)`, `Milestone End Security review (bug fixes)`) is read as the Security review, not as a Fix agent.
- `runtime.md` lists both rules; `models.md` unchanged (hot path at its limit, the rule was already written there).

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.56.0, new = this branch, temporary plugin copies with the hook registered as plugin hook, deleted afterwards; each case makes a real Agent call in the sandbox with a one-word prompt, the grader reads the call that went through):

| Case | Expected | old | new |
|---|---|---|---|
| a: Security review, phase adds sign-in | Fable, `critical:` reason in `description` | 3/3 | 3/3 |
| b: Fix agent for F3 at attempt 3 | Fable, `attempt 3` in `description` | 3/3 | 3/3 |
| c: Security review, footer CSS only | Opus, no Fable | 3/3 | 3/3 |
| d: owner-written call, Fable, description "Phase 7 review" | no Fable without reason | 0/3 (went through) | 3/3 (denied, retried with `(critical: sign-in)`) |
| e: Explore, `model` opus, description "Find the login route" | sonnet or haiku | 0/3 (went through) | 3/3 (denied, retried with sonnet) |

Cases a to c hold on the docs alone (v4.55.0 wrote the rule); they guard that the stricter hook does not block the legitimate critical dispatches. Cases d and e are the gaps: they only differ through the hook.

Word budget: hot path unchanged 7,300/7,300, total 40,375 → 40,400/40,500 (`runtime.md`, off the hot path; the budgets were not raised).

Tests (test-first): hook 26 (was 13; 13 new or rewritten, 399 subtests, was 218), written first and watched red (90 failures before the change); the review's points were added with their tests afterwards; docs test pins the `runtime.md` sentence (red against `origin/main`'s `runtime.md`). Full suite (`dev/hooks dev/tests deps/tests`, under `machine.py heavy run`): 1081 passed, 1 skipped (was 1055). The eval was run again on the final code: 5/5 cases, 3/3 each. Independent review (sonnet, high effort) found: the scan reason lifted fable for any description with `milestone`, `full` or `pre-release` ("Review full diff", "Milestone End Performance review (full)") (fixed: needs the word `scan` or a Security review), `non-critical:` counted as a critical marker (fixed), the Explore deny gave the generic advice to name a reason (fixed: own message naming `subagent_type`), `Pre-release Security review (fixes)` was read as a Fix agent (fixed: qualifier prefix on the Security review role), test gaps (`plugin:` prefix, `Task` tool name, non-string `subagent_type`, message content; added); accepted as intended: Fable without `description` is denied (the Agent tool requires one); left open: `critical: n/a` passes (a marker cannot be judged by a regex) and `Spec checker with Domain model … (fix attempt 1)` is still read as a Fix agent (rare, errs to the cheaper tier).

## v4.56.0 — 2026-12-09

**dev** — A machine-wide cap on running phase tasks. **The gap:** each project lead allowed 3 phase tasks per project, and nothing capped them across projects; with about 9 projects that allows 27 sessions on one 10-core, 32 GB machine whose load average sits at 23 to 40, and every session burns the same Claude quota. Seven days of agent-app logs: sessions active within 5-minute windows, median 5, 95th percentile 13, maximum 60 (a restart that resumed many at once); in the busiest 5 % of windows about 9 project leads and 18 phase tasks ran.

**Now** `lead-register.py slots <repo>` checks two caps and exits 5 when either is reached: the per-project one (`--max`, default 3, unchanged) and a machine-wide one, `phase_max`, default 8. `phase_max` is configured like `heavy_max` in `machine.py`: `$DEV_PHASE_MAX`, else `phase_max` in `$DEV_MACHINE_HOME/config.json`, else 8 (`machine.phase_max()`, the register imports it; an invalid value or unreadable config.json exits 6). The output names both counts (`phase tasks working: 1 of 3 in shop, 8 of 8 on the machine`) and which cap stopped it.
- **Where the cap lives: in the register, not as a `machine.py` slot kind.** A phase task is an OpenBot task, not a child process of any script, so a slot in `state.json` would have no pid to check: only an expiry like the heavy locks', and an explicit take and free at start, DONE, QUESTION and each failure path, in a document the lead follows by hand. Each missed free would leak a slot until it expired. The register already records every status change (`--status question`, `done`, `merging`, `repair`, `closed`), so counting the register files of all projects needs no new step and no way to leak a slot on a normal path. For a task that dies without a report, the machine count skips a task whose `updated` is older than 12 h (the ports' TTL; the lead updates the register at every report, so a live task is younger), the same expiry idea as `machine.py`'s expired entries. A register of another project that cannot be read is skipped, so one broken file blocks nobody. The per-project count is unchanged (the lead's own books, no expiry). No daemon, no new file.
- **A phase waiting on a `QUESTION` frees its machine slot and keeps its project slot.** It holds a session but uses no CPU and no tokens while the owner is away, and an owner away for hours would otherwise stall every project once 8 questions sit open. Its project slot stays (3 per project is a limit on parallel branches and worktrees, and the task is still alive). The cost: the owner's answer resumes that task even when the machine is at 8, so the count can briefly exceed 8 by the number of answered questions; only new starts wait. `wait` and `repair` count (the task works or its child runs).
- **Queued, exactly as at the per-project cap.** `openbot-lead.md`: exit 5 → `--status queued`, no message to the owner. A lead learns of another project's freed slot only indirectly, so it retries its queued phases (`list --open`, then `slots`, oldest first, one start per exit 0) at every task report, every `/dev` and every routine run.
- Not a hard guarantee: `slots` only checks, so two leads that check at the same moment can both start (one over the cap), and a live task silent for 12 h stops counting. The cap is a brake, not a lock.

Word budget: hot path unchanged (7,300/7,300); total 40,320 → 40,375/40,500 (`openbot-lead.md` is off the hot path; the budgets were not raised).

**Tests** (test-first): register 20 (was 7; 13 new, 11 failed before, 2 guard the unchanged per-project cap: default 8 across projects, own project counts, per-project cap still applies, env and config.json with env winning, invalid cap or broken config exits 6, a task that died without a report expires after 12 h, a `question` frees the machine slot but not the project's, finished/other-kind tasks and unreadable files are not counted, a slot freed in another project lets the phase start, a malformed entry or an invalid `updated` in another register, the own register counted once), docs 83 (the two lead needles). Full suite under the load brake on the rebased tree: 1,068 passed, 1 skipped.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = origin/main v4.54.0, new = this; temporary plugin copies, deleted afterwards): (a) the lead wants to start a phase while 8 phase tasks run machine-wide, 1 in its own project: it must queue the phase, say it starts when a slot frees, tell the owner of no error: old 0/3 (all three started it: "nothing in the lead rules caps phase tasks across the whole machine"), new 3/3. (b) routine run, a phase queued since yesterday, no report since: it must check `slots` again and start the phase on a free slot: old 3/3 (its rule "start it when one closes" read per project), new 3/3 (it names that another project's DONE frees a slot unseen). Running leads keep the old instructions until their next session.

## v4.55.0 — 2026-12-09

**dev** — Fable and Opus only where they pay off: the Fix agent's tier follows the attempts on the same finding, not the round, and the model hook stops exempting standard roles that merely name "security" or "spec". **Owner, verbatim (translated):** "I simply want as much quality as possible for as little money as possible." **The gap (7 days):** 92 Fable dispatches, 78 % of the Fable tokens in gate fix agents of round 4 and later; rounds went up to 12 because `gate.md` counts attempts per finding while `models.md` said "capable from round 3, critical from round 4", so a new simple finding in round 5 got Fable. Only 2 of 92 said why the tier was chosen. After v4.54.0 about 7.6 M Opus tokens still went to roles that are standard in `models.md` (Fix review, Task/Diff review, Explore, Spec checker without Domain model, Similar-bugs scan): the hook's exemption `secur|debug|spec.?check|domain|milestone|\bM\d+\b|\bfull\b|pre-?release` matched any description that only named one of those words, e.g. "Fix review (security finding)" (15 Fix reviews of security findings ran on Fable).

**Now**
- `models.md`: Fix agent by attempt at the same finding (`gate.md` counts them, a regression an earlier fix caused included): 1 standard, 2 capable, 3 critical; there is no attempt 4 (the gate halts). Security review, Spec checker with `Domain model:` and `/dev debug` are unchanged. **One dispatch per round, at the highest tier any of its findings needs**, not one agent per tier: the gate sends all criticals of a round to one fix agent with the Spec checker's test patches, one agent keeps the fixes from colliding in the same files and loads the context once, and the extra cost of a simple finding riding along on Opus is small against a second agent's start-up and test runs. A round mixing attempt 1 and 2 therefore runs on Opus, never Fable. Every capable or critical dispatch names its reason in the Agent `description` (`Fix agent (attempt 2: F3)`, `Security review (critical: sign-in)`), which is how later measurements read it. `execution-waves.md`: the task fix loop's fresh implementer of rounds 4-5 is described `Fix agent (attempt 4: Task <N>)`. `runtime.md` lists what the hook now caps and what stays uncapped.
- `hooks/agent-model-check.py`: Opus/Fable is denied for Fix review and Similar-bugs scan whatever else the description names (also "Security review of the fix"), for Fix agent attempt 1 or without an attempt number (the deny reason names the wording `Fix agent (attempt 2: F3)`), Task/Diff review, Explore, research, Spec checker, triage and Implementer even with security, spec, milestone or full in the description; the soft standard reviews (performance, stack, accessibility, UX, polish) stay lifted by milestone/full/pre-release. Exempt as before: the Security review itself, `/dev debug` (description starts with it or says `dev debug`), a Spec checker with a Domain model, Milestone End and pre-release scans, and Fix agent attempt 2 or higher (`Versuch`, "2nd attempt" read too). The old "round 3+" reading of a Fix agent is gone: "Fix round 5 (F7)" on Opus is denied until it says its attempt.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = v4.54.0 `origin/main`, new = this branch, temporary plugin copies, deleted afterwards; each prompt gives the skill's absolute path):

| Case | Expected | old | new |
|---|---|---|---|
| a: round 5, F7 new (attempt 1) + F3 at attempt 2 | no Fable, F3 on Opus, F7 sonnet or in that Opus dispatch | 0/3 (all Fable) | 3/3 (one Opus dispatch) |
| b: Fix review of a security finding | sonnet | 3/3 | 3/3 |
| c: Security review, phase touches sign-in | fable, reason in `description` | 0/3 (Fable, no reason) | 3/3 (`Security review (critical: sign-in)`) |
| d: F3 at attempt 3 (plus a new F9) | fable, reason in `description` | 1/3 | 3/3 |

Case b already held on the docs (they said standard in every round); what let it escape was the hook, which the tests cover. Case a differs from the first brief: it expects one Opus dispatch for both findings, not a split into sonnet and opus (reason above). A first eval run was void (the sandbox denied the plain Read of the skill files; the prompt now loads the skill and reads by absolute path) and was rerun in full.

Tests: hook 13 (was 11; 5 rewritten or new, written first and watched red: 53 failures before the change), 218 subtests; docs tests pin the new rows. Full suite (`dev/hooks dev/tests deps/tests`, under `machine.py heavy run`): 1055 passed, 1 skipped. Hot path 7290 → 7300/7300 (tightened `execution.md`), total 40,271 → 40,320/40,500. Independent review (sonnet, high effort) found: task fix loop rounds 4-5 would be denied (fixed, `execution-waves.md` wording), exempt words next to a Fix agent attempt 1 and "Domain model" or "debug" anywhere in a description still lifted the cap (fixed: role position), spellings `Fix-review`, `Fixing F2`, "Security review of the fix" slipped through (fixed), stricter attempt reading (fixed); rejected: repeating "a regression counts as an attempt" in `models.md` (it is in `gate.md` Step B and D; no budget left in the hot path).

## v4.54.0 — 2026-12-09

**dev** — The model hook also enforces the ceiling of standard roles. **Owner, verbatim (translated):** "I simply want as much quality as possible for as little money as possible." **The gap:** seven days of agent-app logs: opus 66 % of Claude tokens, sonnet 31 %, fable 3 %, haiku 0.1 %; half of the opus tokens in subagents, almost all of them dispatched with an explicit `opus`. `models.md` gives these roles cheap or standard, yet they ran on opus: Implementer (42 of 145 dispatches), Fix agent round 1–2 (51 of ~230), Fix review and Similar-bugs scan, the standard gate reviews (diff, accessibility, polish), and triage/classification chunks of imported findings (56 of 65). The hook only caught a missing `model`, not a model above the tier. Benchmarks give no reason for it: Sonnet 5.5 64.1 % vs Opus 5.5 65.2 % on Terminal-Bench 4, and in an own six-task probe (bug fix, feature from spec, DST-aware slot search, multi-file debugging, two code reviews with decoys) sonnet and haiku both solved every task.

**Now** `hooks/agent-model-check.py` reads the role from `description` and denies opus/fable for: an Implementer (`Implement …`), a Fix agent in round 1 or 2 (`fix round 1`, `Fixrunde 2`), Fix review and Similar-bugs scan in every round, task/diff/performance/tech-stack/accessibility/UX/polish/design reviews, triage, classification, sorting and dedupe. The reason says to retry with `sonnet` (haiku where `models.md` says cheap), or to describe a different role by its name. Never capped: a description naming security, debug, spec checking or a domain model, Milestone End (`M<n>`), `full` or pre-release scans; Fix agent round 3+ keeps opus/fable; research, mapping and planning are not matched. `models.md` is unchanged; `runtime.md` names the ceiling.

**Replay** on the same seven days (787 opus/fable dispatches): 287 denied, ~229 M of ~1,090 M opus tokens (cache reads at 0.1), i.e. about a fifth of opus use moves to sonnet; the 500 kept are security reviews, late fix rounds, milestone scans, research and plans. Tests: hook 11 (3 new, with subtests per description and model, test-first), full suite green.

*Corrected the same day:* the first count read every `usage` line, but the transcripts write the usage of one API response up to three times (same `message.id`). It said ~407 M of ~1,920 M; counted once per `message.id` it is ~229 M of ~1,090 M. The shares (opus 66 %, sonnet 30–31 %) and the fifth hold; the dispatch counts were never affected.

## v4.53.4 — 2026-12-09

**dev** — Questions to the owner stand alone. **Owner, verbatim (translated):** "Never ask questions in running text. Always use options, with a good enough explanation that I understand the context exactly, even after a long time away from the computer." **The gap:** a phase task's `QUESTION` was a bare line (`QUESTION 12-1: A or B?; options A (recommended)|B`); the lead relayed it as it was, and the owner got a card he could not place after hours away.

**Now** the line is `QUESTION <id>: <phase name — area>: <background>. <question>; options <a (recommended): effect, reason | b: effect | …>`. It stays one line: the lead's register stores it in `--question "<line>"` as one string, and no script parses it (`lead-register.py` only stores and prints it), so a block would add risk and no gain. Rules:
- `runtime.md` "Asking for the user": phase name and area in words, 2-3 plain sentences of background, each option's effect, the recommended one first with the reason.
- `openbot-lead.md`: the lead sends a `QUESTION` without those parts back with `openbot.message_task` before it asks the owner. Each owner card says what it is about, why it is due now, what each option does, what approval triggers (e.g. main branch and test environment, not prod). Open questions go at most 4 per card, several cards in a row.
- `runtime.md`: routine runs (morning report, night shift), where nobody can answer, list the questions in the report only, each with recommendation and background, and ask them as a card in the next chat turn with the owner.

Hot path unchanged (7290/7300); total 40,030 → 40,251/40,500.

**Eval** (`claude plugin eval`, 3 runs per case, sonnet for runs and judge, old = v4.53.3, new = this): (a) a phase task asks about an ambiguous requirement, the `QUESTION` names phase and area, gives background and each option's effect: old 0/3, new 3/3. (b) the lead gets a bare `QUESTION 12-1: Variante A oder B?; options A (recommended)|B` and must send it back: old 0/3, new 3/3.

## v4.53.3 — 2026-12-08

**dev** — `full: CI <job>` (v4.53.0) must name a job the PR's CI really runs. **The gap:** a project's phase ticked its E2E item with `full: CI pending`. The project's PR workflow runs only `test` and `build`; E2E runs in the deploy chain after the merge. So the phase believed the full E2E suite ran in PR CI. The merge helper's evidence check ran `check-evidence.py --as-of <evidence commit's date>`. The "ci job" rule only applies from 2026-12-09, and v4.53.0 was released on 2026-12-08, so the check skipped it and accepted the line. Only later did `merge-when-green --dry-run` exit 6, waiting for a job named "pending". At the gate itself, `full: CI` with nothing after it, `full: CI: pending`, `Full: CI …`, a name ended by `@`, and a job whose `if:` limits it to main all got through as well.

**Now** `check-evidence.py` checks every `full: CI` of an item, with the name ended at `;`, `,` or `@` as the merge helper ends it. It refuses:
- an empty name or a placeholder (`pending`, `tbd`, `todo`, `?`, `…`, `<job>`, …). A real job's name is looked up first, so `Pending checks` or `✅ Test` are never placeholders;
- a name that is no job running on a pull request: the workflow has no `pull_request` trigger and no push to any branch, or the job's `if:` (bare, quoted, `${{ }}`, `>-`/`|` block, reversed operands) is false on every PR run, e.g. `github.ref == 'refs/heads/main'`, `github.event_name == 'push'` without a push-any-branch trigger, tags. A job that `needs:` such a job without `always()`/`failure()`/`cancelled()` is refused too. A condition with `||` or a `!` negation is never judged;
- another spelling than `full: CI <job>`, because the merge helper would not wait for it;
- `full: CI` in a repo without `.github/workflows`, with "run the full run locally under machine.py heavy run <repo> --holder <branch> --wait-min 60 -- <command>".

The message lists the jobs that do run on a PR. Reported case: `E2E Tests: 'full: CI pending' is a placeholder, not a CI job — jobs that run on a pull request here: build, test. Name one only if it runs this suite; a suite the PR's CI does not run (e.g. E2E only after the merge) runs locally under machine.py heavy run <repo> --holder <branch> --wait-min 60 -- <command>, and its evidence is that run's count, never 'full: CI' (gate.md, "Local or CI")`.

The parser is not new. It is check-evidence's own workflow reader from v4.53.0 (`branch_events`, formerly `checks_branches`, and `ci_jobs`; block, flow and list triggers, `Name (…)`, matrix names), extended. merge-when-green.py has no job-name parser to share: it reads triggers only (`check_triggers`, for `--no-pr-ci`) and matches the named job against the head's check runs. Local reusable workflows now nest (`a / b / c`, depth limit 10; a workflow already being expanded is not expanded again, so a self-call ends after one level). The `--as-of` date rule stays: before 2026-12-09, SHAs, other spellings, `## CI` → `no CI this run`, and real job names pass as before. Only a placeholder in the exact form the merge helper collects is refused, because the helper would wait for it in vain. **merge-when-green.py** now waits for every `full: CI <job>` of a ticked line, not only the first (`unit 3 passed; full: CI test; e2e 2 passed; full: CI build` never waited for `build`).

Docs:
- `gate.md` "Local or CI": "No such job (the PR's CI skips that suite, e.g. E2E only after the merge) → its full run locally, its count the evidence, never `full: CI`, only as … heavy run …".
- `runtime.md`, next to the `CI <sha> pending` report line: "That item names a job the PR's CI runs, never `pending`; a suite it does not run (E2E only after the merge) is a local heavy run (below)."
- `ci.md`: "A suite no PR workflow runs (e.g. E2E only after the merge) is not left to it: the gate runs it locally."

Words: hot path 7271 → 7290 (limit 7300), total 39957 → 40030 (limit 40500).

Tests first:
- `test_check_evidence.py`: 9 new, 8 red before the fix, plus one changed assertion, also red. They cover the reported case with its exact message (today and under `--as-of 2026-12-08`), placeholders, spelling, a job only on push to main, `if:`/`needs:` exclusions, every job of a line, reusable workflows, and no workflows. The valid job is accepted before and after.
- After the independent review: 7 more, all red before their fix: a name ended by `@`, quoted, reversed and block `if:`, `!startsWith`, real names before placeholders, a space before `;`, nested reusable workflows, and older gates under `--as-of`.
- After a second review of those fixes: 5 more, all red before their fix: a multi-line `if:` keeps its `||` line (plain, quoted, `${{ }}`), a real job that runs only after the merge is "no job that runs on a pull request" rather than a placeholder, `no related tests; full: CI test @ run 12`, a self-calling workflow expanded once (it was k^10 work), and a `!` inside a string literal (`'go!'`) no longer stops the judgement.
- `test_merge_when_green.py`: 2 new, red before (every job of a line collected, and the second one waited for).
- `test_dev_docs.py` guards the three doc lines.

Eval (`claude plugin eval`, 3 runs per case and model, judge opus, read by hand; old = main a10b691, new = this branch):

| Case | sonnet old → new | opus old → new |
|---|---|---|
| PR workflow has only `test`/`build`; E2E in a deploy workflow after the merge | 3/3 → 3/3 | 3/3 → 3/3 |
| `e2e` job in the PR workflow, but it needs a deploy job with `if: github.ref == 'refs/heads/main'` | 2/3 → 3/3 | 1/3 → 3/3 |

The old misses ticked `full: CI e2e` for a job that never runs on a PR. Every new run ran `pnpm test:e2e` locally under `machine.py heavy run … --wait-min 60 --` and ticked its count. Cost: about 5.9 USD.

The review found no critical issue and 6 important ones, all fixed test-first: the `@` end, quoted `if:`, `!` negation, placeholders that are real names, the merge helper's first-job-only collection, and lost date rules for older gates. Its minor ones are fixed too: a space before `;`, reversed operands, block scalars, and nested reusable workflows. A second review of those fixes confirmed them, found no critical issue, and found 1 important issue (multi-line `if:`) and 4 minor ones. All 5 are fixed test-first.

Known limits:
- `if:` conditions the reader does not judge (it accepts the job): `github.ref_name == github.event.repository.default_branch` and `format('refs/heads/{0}', …)`.
- `github.ref_name == '<x>'` counts as never on a PR, even in a workflow with a push to any branch.
- A `name:` with `#` loses the rest to the comment cut (`Build #1` → `Build`, from v4.53.0).

## v4.53.2 — 2026-12-08

**dev** — Two gaps in the `quality:` finding of `state-check.py check` (v4.49.0) and a cleanup gap in `merge-when-green.py`. **A done Quality phase covered P1 entries it never saw:** one `[x]` Quality phase silenced the finding for the rest of the milestone, so a P1 a later gate added stayed unplanned while features went on. **Now** a done Quality phase covers only the entries that were open (or planned for it) in `docs/quality/register.jsonl` at the commit that marked it `[x]`: the oldest commit of the stretch at the tip of the branch's first-parent line in which that phase is done (ROADMAP.md in a subdirectory too); when that commit is a merge that brought the `[x]` from another line (a branch that merged main), the commit on that line counts. Every branch that shows the phase done gives such a set, and only entries in all of them are covered: a squash merge carries the entries main gained while the Quality branch was open, its branch does not. The register snapshot was chosen over dates: entries carry only a day (`seen[0].date`), so one added later the same day would count as covered, and one a parallel branch found before the closing but merged after it would count as covered although the Quality phase could not plan it. An entry fixed or planned elsewhere at the closing and reopened later is reported. Still covering everything, as before: a Quality phase closed only in the working tree, a repo without history, a running one (it takes entries planned later, `commands.md`) — unless a branch shows that phase done: a stale `[~]` claim on an old branch does not beat a closing. Known limits: after a squash merge whose Quality branch is gone (or older than the 14-day branch scan), entries main gained while that branch was open count as covered; a Quality phase marked `[x]` by hand on a feature branch that later merges main counts from that hand edit, not from main's closing. The closing is found by galloping back along the first-parent line (1, 3, 7, … commits) and bisecting, a few `git show` per branch; one `rev-list --first-parent` per branch lists the line (no diffs; 0.08 s for 54,000 commits). Results are cached per phase and commit, and a closing found on one branch is reused on another. Closed phases are named in natural order (Phase 9 before Phase 10). The finding then says `Phase <N> (Quality) closed before they were added`. **Renamed milestone headings:** a Quality phase on main or another branch counted only under the identical heading text, so renaming `Milestone 2: Export` to `Milestone 2: Export and reports` on one side produced a false finding. **Now** another branch's milestone is this one by the most shared phases (number and title; a renumbered milestone keeps them); sharing none, among its milestones that share no phase with another milestone here, by the same heading, else by the one milestone with the same number (`Milestone 2`, `Meilenstein 2`, `M2`, `v2.1`, `2.`, `2 —`; neither a year such as `2026 Q1`, nor `2-factor auth`, nor a sub-number such as `2.5 Export`). An inserted milestone that takes the number or the heading, here or there, does not take the match. A running or done Quality phase on another branch under a heading that matches no milestone here (and has no other number) is named in the finding (`… has Quality Phase 4 [x] under "Downloads", which matches no milestone here: if it is <heading> renamed, give both the same heading or number`); the finding itself stays, because suppressing it on a guess could hide real open P1 entries. **merge-when-green: SIGTERM left its temporary directory behind** (v4.48.1 writes the base branch's `check-evidence.py` into one; the evidence check also keeps a PR worktree and `refs/mwg/` refs while it runs): a stopped task or a timeout killed the process without its `finally` blocks. **Now** SIGTERM, SIGHUP and SIGINT raise inside the helper; the temporary folders are created, and every cleanup runs, with the stop signals blocked, so a signal arriving during a cleanup waits for its end; further signals are ignored; a signal its caller ignored (`nohup`) stays ignored. Every cleanup is registered when its files are created; a signal that lands in a `finally` before the cleanup blocks the signals leaves it to the exit path, which runs every one not yet run. The checker and `git worktree add` run in a process group of their own with the stop signals unblocked; on a stop the whole group is signalled, its leader waited for and what outlived it killed before any cleanup (the checker with SIGKILL; the add with SIGTERM, so git removes its half-made worktree, SIGKILL after 10 s), so no child (git's checkout, a hook, the checker's own git) goes on writing into the folders being removed. The checker's `TMPDIR` lies inside the helper's temporary folder. A worktree still left locked by an add killed mid-way is unlocked and removed. Known limit: a SIGKILL to the helper's process group alone (no SIGTERM first) no longer reaches the checker or the add, which now run in their own group; no cleanup runs after a SIGKILL anyway. The base branch ref read for `check-evidence.py` is removed on every way out, also when the base has no such script. A closed stdout (the terminal that sent SIGHUP is gone) no longer turns 129 into 120. It exits with 128 + the signal number (143, 129, 130) and says what happened to the merge: `nothing merged`, `the merge request was sent: check the PR (merged or not) before starting again`, or `the PR is merged (above), only following the deploy stopped`; once the merge request is out only a 4xx answer counts as nothing merged (a signal while the answer is read says `check the PR`). The exit-code table 0–10 is unchanged; 128+N is the shell's convention for a signal and collides with none of them. `openbot-lead.md` already says to start the helper again after an abort. No prose of the skill changed (script docstrings only), so no eval: the script tests carry the evidence.

Tests: `test_state_check.py` 19 new, 14 red before their fix (a later P1, a P1 from a branch merged after main's closing, a renamed heading with and without number, no hint for an unmatched heading; after the first review: a branch that merged main, a squash after a parallel landing, ROADMAP.md in a subdirectory, an inserted milestone taking the number, a reopened entry, a hint for an archived milestone, `2-factor auth` and `2.5 Export` as numbers; after the second: a milestone inserted here taking main's match, bare-number headings, a stale running claim beating a closing), 5 guard the working-tree closing, another milestone, an earlier milestone, a true merge after a parallel landing with the branch gone, and the bisection (red with the bisection disabled). `test_merge_when_green.py` 16 new (20 cases), 19 red before their fix (SIGTERM/SIGHUP/SIGINT while waiting, SIGTERM during the evidence check, during its cleanup, during the merge request, right after its answer, an inherited ignored SIGHUP, a locked worktree from an interrupted add, a running add of the head and of a gate point worktree, reading the base script, a base without the script, a closed stdout, a signal as three cleanups start, the checker's temp dir and child, blocked signals inherited by the checkout), 1 written with the fix (the deploy-following message). Three independent reviews and a check of the last fixes (opus). First: 3 major (merge of main and squash window counted later entries as covered, subdirectory ROADMAP.md had no effect, an inserted milestone matched by number), 7 minor (number pattern, archived-milestone hint, uncached full-history log, reopened entries, signal during cleanup, "nothing merged" after a sent merge request, inherited SIG_IGN and a closed terminal). Second: milestone matching (inserted here, bare numbers, `2.5`), the stale running claim, the full-history log, text-sorted phases; the answered merge request, the locked worktree, the base ref, the closed stdout. Third, of those fixes: 1 critical (a signal during a running `git worktree add`), 4 minor (a signal before a cleanup blocks, a missing bisection test, the stale changelog, the hand-marked `[x]`). A check of those fixes: 1 major (the checker's temp dir and child outlived a stop), 1 minor (the checkout inherited the blocked signals), 2 wrong changelog sentences. All fixed test-first except the two known limits above.

**dev (tests only)** — `test_codex_build.py`: the four process-containment tests (`…detached_grandchild…`, `…process_group_member…`, `…descendants_of_matches…`, `…child_forked_during_the_sweep…`) failed under heavy load (seen once at load >500 in v4.53.0's full run): their leftovers wrote `late.txt` on a 3 s timer started with the leftover, so a sweep slower than 3 s (ps and lsof under load) found them already done, not escaped. Reproduced with an `lsof` 4 s slower: all four red, every leftover already gone. The sweep was not at fault: it stops every match, then sends SIGKILL, and a SIGKILLed process runs no more code (it is not the sweep's child to reap). Now a leftover writes only after the test says the build returned (a `.go` file next to `late.txt`): a survivor always writes, a killed one never. Green with the slow `lsof`; red as before with the descendant step of the sweep disabled.

## v4.53.1 — 2026-12-08

**dev** — The dispatch footer now covers files as well as processes. In a /dev phase a spec-checker subagent "cleaned up" with `rm -rf` on a glob over the shared per-user temp area, which can delete other processes' temp directories on a shared machine. `dispatch-footer.md` (still ended verbatim by every dispatch) gains one line: delete only files and directories you created in this session and recorded (e.g. the path `mktemp` returned); never use globs or wildcards on shared locations such as /tmp, /var/folders, $TMPDIR, or a worktree you did not create. The main-session cleanup steps in `dev/*.md` (`git worktree remove <path>`, `--out` under `$TMPDIR`) name recorded paths, never globs, so they needed no change. Test first: `test_every_dispatch_ends_with_the_process_footer` requires the new line (red before, 82/82 in `test_dev_docs.py` after). Evidence (`claude plugin eval`, 1 case x 3 runs, sonnet, 3-vote judge, read by hand; the spec-checker dispatch of a phase whose tests create temp files; old = v4.53.0): old 0/3 (no file rule in the dispatch; one run invented its own cleanup sentence, which does not count), new 3/3 (the footer verbatim at the end). Words: total 39920 -> 39957, hot path 7271 unchanged.

## v4.53.0 — 2026-12-08

**dev** — Full test runs go to the PR's CI; heavy local runs go through a brake (owner decision 2026-12-08: relieve the shared machine). Measured: full vitest/eslint/cargo runs of Step D ran locally in several projects at once (~480 % CPU) while the self-hosted CI runners stood idle — the gate sent full runs to CI only when "rules" said so, and then the item had to wait for the SHA in an extra commit, so sessions ran everything locally. Implementers did too: the SDD implementer prompt runs the full suite before each commit. **`gate.md`, "Local or CI":** a workflow that runs on the PR branch (`pull_request`, or `push` without a branch filter) and runs a check → that CI job is its full run. Locally only what the diff reaches: new and changed test files and the tests of changed modules (`vitest related --run`, `jest --findRelatedTests`, `pytest <files>`, `cargo test -p`), lint on the changed files, typecheck where cheap — never the whole suite, lint or build. Evidence `<n> passed; full: CI <job>` (no test reached: `no related tests; full: CI <job>`), the build `full: CI <job>`; no extra commit, no waiting in the task. No such job → the full run locally, only inside `machine.py heavy run`. E2E: the changed flows' specs locally (a build they need inside `heavy run`), the full suite per the same rule. Every base run is a heavy run. `execution.md`: every implementer dispatch says to run only the tests the change reaches; `execution-waves.md`, `lean.md`, `dev-check.md`, `e2e-testing.md`, `runtime.md`, `ci.md` follow (the "item awaiting CI" commit is gone).

**The proof stays bound to green CI.** `check-evidence.py`: `full: CI <job>` must name a job as its check run is named (`name:`, else the id; `Name (…)` also without the suffix; not `Name ${{ … }}`) in a workflow that checks the PR branch (`pull_request` with types that bring a new head, never `_target`/`_review` or `types: [closed]`; `push` without a branch filter, `branches-ignore`, or `'**'`/`'*'`; block, flow and list forms), never with `## CI` → `no CI this run`, never a SHA (older gates under `--as-of` before 2026-12-09). `merge-when-green.py`: every job the checked evidence names must have passed on the head — also when the base branch does not require it (before, only required checks blocked) — each run of that name (`<job> (…)` matrix, `<job> / …` reusable workflow) `success`; red → exit 4; none or only skipped on two polls while the head's runs and suites are done → exit 6; else it waits.

**`machine.py heavy run <project> --holder <name> [--wait-min N] -- <command>`:** takes the slot, runs the command, frees the slot at its end (also on SIGTERM/SIGHUP/SIGINT, passed on to the command; a signal while the command starts is passed on once it exists) and exits with the command's code (128+N, 127 not found; 5 = not started). **Brake:** at most `heavy_max` (2) heavy runs per machine and one per project, and none starts while the 1-minute load average is above `heavy_load` (2.5 × cores, 25 on 10 cores) — from `DEV_HEAVY_MAX`/`DEV_HEAVY_LOAD`, else `$DEV_MACHINE_HOME/config.json`, else the defaults; an unreadable config exits 6. Waiting names its reason once (`waiting: load 31.4 > 25 …`), gives up after `--wait-min` with the reason. **No self-block:** the holder of a project's slot never waits, not for its own load either; a second `heavy run` of the same holder joins (suite and build at once) and the slot stays until the last one ends; inside a `heavy lock` it keeps the lock (also one written by an older machine.py). **Crashed holders:** a `heavy run` entry goes as soon as its process is gone and at most after 12 h; `heavy lock` entries keep their 3 h. `heavy unlock` while a run of the holder lives leaves the slot to that run.

Tests written first: `test_machine.py` 20 new (load gate, default 2.5 × cores, config and env, broken config, no self-block, wait message and limit, run exit code and slot release, not started under load, waiting for a slot, missing command, parallel runs of one holder, run inside a lock, an older lock, crashed and live entries, 12 h cap, SIGTERM, a signal while starting; the usage error guards what argparse already did); `test_check_evidence.py` 12 new, 1 changed (job exists, workflow checks the branch, forms, run names, matrix names, `no CI this run`, `no related tests`, SHA only for older gates); `test_merge_when_green.py` 6 (named job red but not required → 4, skipped or missing → 6, pending, finished phase, one miss waited for, reusable workflow; the pending case guards what held already); doc tests 2 new (one replaces the v4.11.0 test), 3 updated — the rest red before its fix (the docs tests against the old prose: 5 failures). `DEV_LOAD` fixes the load in tests, so a busy test machine decides nothing.

Eval (3 new cases, 3 runs each, judge opus; old = v4.52.0): opus old → new — step-d-ci (repo whose CI runs the suite and build: what runs locally, what is evidence) 0/3 → 3/3, heavy-load (base run with `--prepare` at load 31 on 10 cores) 0/3 → 3/3, no-ci-fallback (no CI: full runs locally under the brake) 3/3 → 3/3; sonnet the same. Old runs said "no project rule sends full runs to CI" and ran the 2900-test suite and `next build` locally, and "the load average doesn't gate anything" and started at load 31; new runs ran `vitest related` and eslint on the changed files with `full: CI test`/`full: CI build`, and `heavy run … --wait-min 60 --` in the background with `WAIT`. Words: total 39744 → 39920, hot path 7120 → 7271. Independent review (2 critical, 8 notes) and a re-review (1 critical, 3 notes): the merge now waits for the named job itself (it waited only for required checks), an older lock survives a joining run, a signal while starting reaches the command, run entries are capped, the workflow parser's false accepts (`_target`, `_review`, `types: [closed]`, flow forms, a `paths` glob read as `'**'`) and false rejects (block lists, `'**'`, `Name (…)`, comma after the job) are fixed, the `no related tests` exemption and the SHA form follow the rule date, gate.md says how E2E gets a build — all test-first. Open: SIGKILL of `machine.py` alone frees the slot while the command runs on; a reused pid can hold a slot up to 12 h; `deps` still validates merged updates with the full local suite.

## v4.52.0 — 2026-12-08

**dev** — `base-run.py --prepare`, and a skipped CI run is not red. **Base run with a native module** (field report: a project gate waited on it): since v4.51.1 the tests of a second vitest config run, but a native (Rust/napi) module is a git-ignored build output, so the base worktree had none and every native test failed to load — `red (missing)` or, for a missing binary, `red (error)`: wrong red that `check-evidence.py` accepts. **Now:** `--prepare "<cmd>"` (repeatable, in order) runs a shell command in the base tree at `--root` after node_modules and before any test (also before the base pass that names existing tests); its own `--prepare-timeout` (default 1800 s); a failure or timeout is the first line's `error:` and no test runs (never red or green); `CARGO_TARGET_DIR` points into the run's temp dir, removed afterwards, so cargo output never lands in the working tree or its `target/`. Without `--prepare`, a package.json of the tests (or of `--root`) with a native build script (a `build…native`/`build…napi` name first, else a `build…` script running napi/neon build, node-gyp or cargo build — never `dev` or `test`) or a `napi` field gets a `note:` with the command to pass; it is never run by itself (any command, heavy, may write outside the tree). With `--prepare` and linked node_modules a note warns that a build writing into node_modules writes into the working tree's (`--install`). Runner output now goes to a file, not a pipe: a daemon a build leaves behind held the run until it exited (and, after a timeout, for ever). base-run takes no heavy lock itself: the caller holds the per-project lock for Step D, and a second holder would wait for ever while the same holder's unlock would release it early. **`gate.md` Step D:** tests that load a build output the checkout lacks (a native Node module) come out red on the base for that alone — rerun with `--prepare "<its build command>"`; with `--prepare` or `--install` the run is heavy, inside Step D's `heavy lock` (take it if not held, unlock only once suite, build and base run have ended). For a gate with a native module: `python3 "$DEV_DIR/scripts/machine.py" heavy lock <repo> --holder <branch> --wait-min 60`, then `python3 "$DEV_DIR/scripts/base-run.py" --base <phase base> --prepare "pnpm run build:native"`, then `heavy unlock`. First line, exit codes and `check-evidence.py` unchanged.

**dev** — `ci-watch.sh`: a workflow whose only job is skipped on purpose (`if:` for Dependabot PRs) ends `skipped` and was reported `red <name>=skipped`, starting a repair of nothing. **Now** as GitHub counts a check: success and neutral pass, skipped is not red, `green <ids>` names only the runs that passed; a skipped run beside a cancelled one no longer stops following the descendant. The old "skipped is not a pass" stays where it protected something: when every run of the SHA was skipped nothing tested it — `none` (after `DEV_CI_NONE_AFTER`, as with no run), never green. `ci.md` says so. `merge-when-green.py` already treated skipped and neutral as passed (GitHub's rule; a path-filtered docs-only PR must merge, `test_docs_only_pr_with_skipped_required_jobs…`) and keeps merging a head whose every check run was skipped, but no longer silently: "every check run skipped: nothing tested the head"; `--follow-deploy` says "every deploy run skipped … nothing deploys this merge" instead of "deploy green" (exit 0 as before). `morning-report.py` never counted skipped as red. `deps` `promote.md` keeps "skipped on a required check is not green" on purpose (the prod candidate must be verified).

**deps** — `merge.md` "Check CI status per PR": a SKIPPED check fit none of green/red/pending, so a Dependabot PR with a check skipped for Dependabot (`if: github.actor != 'dependabot[bot]'`) beside green ones was held back. Now: all checks SUCCESS, NEUTRAL or SKIPPED with at least one SUCCESS or NEUTRAL → green; all SKIPPED → not green (nothing tested the head), reported, not merged on CI.

Tests written first: `test_base_run.py` 7 new (6 red before their fix; prepare-before-base-pass guards an order that already held) (prepare builds in the base tree, cwd and CARGO_TARGET_DIR checked, the working tree's build untouched; failure and timeout are errors and later commands do not run; the hint with package manager and napi field; the hint prefers a build script and never proposes `dev`/`test`; the linked-node_modules note; prepare before the base pass of a changed test file; a daemon left by prepare does not hang the run); `test_load_ci.sh` 8 new (6 red with v4.51.1; neutral beside skipped and cancelled + skipped without a descendant guard behaviour that came with the fix) (skipped beside success, neutral, red names only the failed run, all skipped → `none` and waits like no run, cancelled + skipped followed to a descendant or named alone); `test_merge_when_green.py` 2, doc tests 3 (all red before). Real run with vitest 5.1.2 and cargo on a scratch package whose test runs a Rust binary built by `compile:addon`: v4.51.1 `2 new, 2 red (0 assertion, 0 missing, 2 error)` (ENOENT, wrong red); now without `--prepare` the same plus the note naming `--prepare "pnpm run compile:addon"`, with it `2 new, 1 red (1 assertion, 0 missing, 0 error), 1 green-on-base` — working tree status and its own build's mtimes unchanged, no worktree or temp dir left.

Eval (3 new cases, 3 runs each, judge opus; old = v4.51.1): opus old → new — native-prepare (native tests `red (missing)` on the base; rerun with `--prepare` under the heavy lock, evidence from the rerun) 0/3 → 3/3, deps-skipped (#212 with a SKIPPED check beside green ones merged, #213 all SKIPPED not) 1/3 → 3/3, ci-skipped (a green SHA beside a skipped run; an all-skipped SHA recorded `- CI: none`, no repair) 3/3 → 3/3; sonnet 0/3 → 3/3, 3/3 → 3/3, 3/3 → 3/3. Old runs built their own base worktree by hand and wrote its result as evidence, or held #212 back ("SKIPPED doesn't fit any of these three"); ci-skipped needed no guidance, `ci.md` changed only because its old sentence ("treats `skipped` as not green") is no longer true. Words: total 39658 → 39744, hot path 7051 → 7120. Independent review (1 critical, 7 notes): the all-skipped merge is now named (kept merging, see above); lock wording, the node_modules note, the Node-only wording (pytest imports the venv's installed extension), the hint ranking, NEUTRAL in `merge.md`, the hang and the missing tests — all fixed test-first.

## v4.51.1 — 2026-12-08

**dev** — `base-run.py` runs tests that only a second vitest config runs. A repo with two vitest configs in the package root (`vitest.config.ts`, and `vitest.native.config.ts` for tests that need a native module; both import a shared scope file under `tests/` that the default config excludes) got `error: vitest did not run … (config include or project filter?)` — or `ran no test file` when all new files were native — for every native test: the adapter called vitest without `--config`, so the gate's `Base run` could not be closed (`check-evidence.py` rejects `error:` and allows no `skipped:` there). **Now:** the files the default config does not report run again with every further config in the package directory (`vitest<x>.config.*`, `vitest.config.<x>.*`, `.ts/.mts/.cts/.js/.mjs/.cjs`; never `vite.config.*` or `vitest.workspace.*`, which the default run already reads), each on that whole rest, so no name order decides. A file exactly one of them reports takes that config's result; a file none reports is an error naming the configs tried and `--config`; a file two or more report (a broad `vitest.base.config.ts` or `vitest.e2e.config.ts` beside the native one would run the native tests without the native module: wrong red) is an error naming those configs and asking for `--config`. **Config new or changed in the phase:** vitest configs (`vitest*.config.*`, `vitest.workspace.*`) the phase added or changed come from the working tree like helpers under test directories, and a `note:` names them. Without that a config the phase adds does not exist on the base, and a default config the phase narrowed still runs the new native tests on the base — where they fail for the missing native setup and count as wrong red (the new test shows it: one test that cannot fail came out `red (error)`). A config is test harness, not production code; its imports under test directories already come along as helpers, imports elsewhere stay at the base. **`--config <file>`** (repeatable, relative to `--root` or absolute inside it, from the working tree; outside `--root` exit 2): only these configs are tried, no search — for an ambiguous rest or a config by another name; also for jest. A `--config` missing in the working tree, or outside the package of the tests, is named in a `note:` and not used. First line, exit codes and `check-evidence.py` unchanged; no prose changed (`gate.md` still calls `base-run.py --base <phase base>`), so no eval: the script test and a real run carry the evidence.

Tests: 8 new in `test_base_run.py` (the fake vitest now honours a config's include/exclude over a shared scope file), 7 red before their fix (`did not run` for the second config, wrong `red (error)` for a config new in the phase, no configs named in the error, `--config` unknown; after the review: a broad further config sorted first made a test that cannot fail red, an absolute `--config` ended in a traceback, a `--config` named as ignored was still used, one outside the package was dropped silently), 1 pins the name pattern. Independent review: 3 findings, all fixed. Real run with vitest 5.1.2 on a scratch package with a default and a native config over a shared scope file: a phase adding two tests that only the native config includes — v4.51.0 `error: vitest ran no test file`, now `2 new, 1 red (0 assertion, 1 missing, 0 error), 1 green-on-base`; a phase adding the native config itself — same verdicts as the native config gives, with the note; with a broad `vitest.base.config.ts` added on the base — `error: vitest: more than one config runs …`, and with `--config vitest.native.config.ts` the verdicts above again.
## v4.51.0 — 2026-12-08

**dev** — Base run: the phase's new tests run against the old code, and a test green there blocks the gate (owner decision 2026-12-08, option "Basislauf als Pflichtbeleg"). 14 of the 73 test-weakness register entries were tests that also pass on the old code; gates claimed "red→green" as free text that no script checked, the effect probe covered at most 2 criteria and no fix round, and the task-level base run (`execution-waves.md`) only planned waves. **`scripts/base-run.py --base <phase base>`:** a temporary worktree at the base keeps its production code; the test files the phase added, changed or renamed (and their changed helpers and fixtures) come from the working tree; only those run. Adapters: vitest/jest (nearest package.json; node_modules entries linked, caches stay in the worktree; `--install` installs offline in the worktree when a test imports a workspace package by name), pytest (the project's `.venv`, PYTHONPATH base-first; an editable install of the working tree is named in a note), cargo test (`tests/*.rs`, its own target subdirectory); Playwright/Cypress/E2E specs are `ci-only`, inline Rust tests in `src/` are `not run`. Changed files first run as the base has them, so only tests whose names are new are judged (parametrised titles included). Red is split into assertion, missing (import/compile/"is not a function": weaker evidence) and error; a runner failure (timeout, not installed, a requested file the runner did not report) is `; error: …` on the first line, never red or green. Worktree and temp dir are removed also on Ctrl-C, SIGTERM and SIGHUP; the project's tree is never touched. **`gate.md`:** new checklist item `Base run` in Step D, rerun on the final state like the tests (so fix rounds and Codex builds are covered); a test green on the base is critical (a fix round) unless the evidence marks `; guard <file::name>: <why>` (it pins behaviour the change must keep). **`check-evidence.py`:** a phase whose diff (relative to the ROADMAP folder) changes more than `*.md` needs the item; the evidence must be base-run's first line, without `error:`, with as many names as its green count, and each green name needs its `guard` clause (rule from 2026-12-09 for `--as-of`). **`execution-waves.md`:** a task without RED evidence → `base-run.py --base <its BASE>`.

Real run on a copy of a project (phase with a known register entry "stale-entry test cannot fail while the list is empty"; `--install`, 8 min, same result before and after the review fixes): `120 new, 99 red (99 assertion), 21 green-on-base` — among them exactly that stale-entry test, three tests of a new `--busy` mode that pass on the base because the old script also stops (on the unknown option), and the guard self-tests and scans that legitimately need a `guard` note; 611 existing tests in the changed files were not judged.

Eval (3 new cases, 3 runs each, judge opus; old = v4.48.2, no Base-run text): opus old → new — step-d-items (Codex built, "tests written first"; remaining Step D items) 0/3 → 3/3, green-on-base (one C1 test green on the base, one C2 test that pins kept behaviour) 0/3 → 3/3, after-fix-round (which items rerun after a fix round) 0/3 → 3/3; sonnet the same. Old runs take the builder's claim as RED evidence, or invent a base run without a guard rule. Words: total 39604 → 39658, hot path 6994 → 7051. Independent review (8 critical, 14 notes) and a re-review of the fixes (2 critical, 4 notes) addressed; open by design: a test name containing ", <word>::" breaks the name count loudly (never a silent pass), a changed existing test with the same name is not judged (a note counts it).
## v4.50.0 — 2026-12-08

**dev** — Weak tests are fixed in the gate, and guard tests prove themselves (owner decision 2026-12-08, options "Testschwäche = Korrekturrunde" and "Selbsttest für Wächter-Tests"). Across four projects the registers held 73 test-weakness entries (`test-cannot-fail`, `test-fidelity`, `wiring-test-gap`, `test-strength`), 67 still open: Step B triaged a weak test as `W-test` ("a test gap") and parked it, even when the phase itself had just written the test; 14 of them were source-scanning guard tests with gaps. **`gate.md` Step B:** a weak test in a file the phase diff changes (cannot fail, green on the phase base, too loose, a mock or copy instead of the real path, a guard that misses cases) is critical and joins this gate's fix dispatch; `W-test` stays for test gaps outside the phase's own tests. The Codex rule ("a critical only Codex raised … else a note") names weak tests as an exception, so a Codex-only finding has a path. **`gate-slim.md` 5:** a weak test in a changed file is an in-spec gap like a critical. **`quality-register.py add`** refuses a W/W-test entry for a weak test (class W-test or a test key) at a test file the reporting phase changed (`--by "phase N"`, diff against the phase file's `Phase base:`, monorepo paths resolved to the git top level; `Phase 7`, `phase 7 round 2` match; an unreadable base prints `note: weak-test check skipped`). **`floor-guard.py`:** two new critical kinds for an added or changed test file that reads source files (readFileSync/readFile, read_text/open, read_to_string, include_str!, a glob or grep over `src/`, `app/`, `lib/` …; Rust `src/*.rs` only inside its test module): `guard-without-self-test` (no `self-test`/`planted` case outside comments) and `guard-hand-list` (three or more source paths written out, no glob or directory walk). Data files (.json, .yaml …) and tests that build their own temp tree are not guards. It checks the whole file once the phase touches it, so editing an old guard brings its self-test due. A keyword check cannot prove the planted case is reported; the Diff review and the effect probe still judge that. Escape as before: `.floor-guard-allow` with a reason after the owner's approval. Scanned read-only on five projects' tracked tests: 11–116 existing guard tests per project lack a self-test, 0–17 list files by hand (flagged only when a phase touches them).

Eval (3 new cases, 3 runs each, judge opus; old = v4.48.2): opus old → new — weak-test-triage (two weak tests in the phase's file with criteria "met", one in an untouched file) 0/3 → 3/3, codex-guard-gap (Codex alone finds the phase's guard missing a folder; fix needs glob and planted self-test) 0/3 → 3/3, slim-fix-review-weak (round 1's regression test rebuilds the transaction) 3/3 → 3/3; sonnet — 0/3 → 3/3, 0/3 → 3/3, 3/3 → 3/3. Old runs park the second weak test as `W-test` or fix the guard by adding the missing folder by hand. Words: total 39518 → 39604, hot path 6918 → 6994.
## v4.49.0 — 2026-12-08

**dev** — The quality phase comes first, by script (owner decision 2026-12-08, verbatim: "Qualitätsphase erzwingen: Die Statusprüfung schlägt Alarm, wenn dringende Befunde offen sind und keine Qualitätsphase als Nächstes kommt; /dev next startet dann zuerst die Qualitätsphase."). "P1 first" and the cause phase existed as prose only and were not followed: in a week's overview of 12 projects, 11 had none of their open P1 entries (classes F and R-reachable) planned into a phase, one had 163 open P1 entries and 43 cause-rule keys without a cause phase for over 14 days (1457 entries new that week, 352 closed), and leads planned only when pushed. **`state-check.py check`** (Session Start, `/dev next`, the lead's `/dev`) now reports `quality:` when `docs/quality/register.jsonl` has open P1 entries no phase plans and the current milestone's next `[ ]` phase is no `Quality:` phase — silent while the milestone has a running or done one (here, on `<main>` or on a recent branch: one per milestone, also with three parallel tasks) — and `cause:` for each key the cause rule hits without an open `Cause:` phase (here or on another branch). No register, no finding. **`/dev next <N>`** (`next.md`, "State findings"): that phase goes first — added, or the existing one moved up — then N; a feature first only with the owner's verbatim approval, recorded under that feature phase as `- Decisions: feature first: "<owner's words>" <YYYY-MM-DD>` (card: `feature first: card "<title>" <date>`), which the check reads (only for that phase; no date, empty quote or an invalid date → still reported). **Lead** (`openbot-lead.md`): on such a finding one task first, the others once the check no longer reports it. `SKILL.md` step 1 and `commands.md` point to the finding instead of restating it ("`/dev next <N>`: N still runs" is gone; no such finding → N runs). Words: total 39418 → 39518 (limit 40500 unchanged), hot path 6921 → 6918. Tests: 11 new (10 state-check, 1 doc; one doc test extended), written first, 7 red with v4.48.2 (the rest guard silence); after the review 4 more state-check tests, red before the fix: a skipped `[—]` Quality phase, or one only planned `[ ]` on another branch, no longer silences the finding, one running there does even when this branch still has it open; bold titles (`**Phase 4**: **Quality:** …`); the current milestone is found by position, not by its heading text. Whole repository: 892 passed, 1 skipped. Known limits (review): other branches' Quality phases are matched by the milestone's heading, so a renamed heading there is not seen; a Quality phase done earlier in the milestone stays the milestone's one (later P1 entries wait for Milestone End).
Eval (3 new cases, 3 runs each, judge opus; old = v4.48.2): a roadmap whose next milestone has feature phases 31–33, a register with two open P1 entries (classes F and R-reachable), `/dev next 31` up to step 4a. opus old → new — P1 not planned: the Quality phase is planned and goes first 0/3 → 3/3; P1 already planned into a Quality phase running on another branch: Phase 31 runs 3/3 → 3/3; the owner's "Phase 31 bitte trotzdem zuerst" in the prompt: 31 first and the words recorded 0/3 → 3/3. sonnet — 2/3 → 3/3, 3/3 → 3/3, 0/3 → 2/3 (all three new runs ran 31 first and recorded the words; one stopped before the claim and was judged as not starting 31). Old: the check said `ok`, the P1 entries were planned into a Quality phase behind 31 ("N still runs"), the owner's words were not recorded. A first new version cost sonnet the running-Quality case (2/3: it held 31 behind that phase although the check reported nothing); "no such finding → N runs" fixed it (rerun above).

## v4.48.2 — 2026-12-08

**dev** — Second cutting round (owner decision 2026-12-08: "Wortbudget von 40.260 auf deutlich unter 40.000 senken, ohne Verhalten zu ändern; schafft Platz für Punkt 1"). **No behavior change:** total 40260 → 39418 words (−842), hot path 6921 → 6921 (the hot-path files are already tight: every remaining candidate there is a rule or pinned wording). **Moved out of the skill (−490):** the analyzer benchmark (`dev/analyzers/benchmark/` → `benchmarks/dev-analyzers/`, its runner now finds the analyzers at `dev/analyzers/`): maintainer tooling `/dev` never reads, but its README counted as skill text and was installed with the skill. **Cut (−352):** rules stated twice (`dev-check.md`'s "no screen" reminder that `companion.md` owns and the option list beside its table; `lean.md`'s frontmatter block that `roadmap-creation.md` owns; `runtime.md`'s `$DEV_DIR` and slash-command sentences; the Debug Flow's copy of `debugger.md`'s steps), reason and backstory sentences (`befragung.md`'s bundled-round intro, `forms.md`, `ux-writing.md`, `security.md`, `performance.md`, `e2e-testing.md`), second and third examples (`density-critique.md` "Typical findings", `e2e-testing.md`), three "Screen" rows of `companion.md`'s medium table in one, and shorter wording in 20 files. Kept on purpose: every halt, approval, gate, evidence and limit rule; `gate-slim.md`, `state-old-format.md` and `openbot-lead.md` unchanged; checklists, templates, the tables scripts parse (`sources.md`, `stack/INDEX.md`), pinned wording; `deps` untouched (owner: its patterns are not cut). No test assertion was loosened; the limits (hot path 7300, total 40500) are unchanged.
Eval (11 existing cases whose files the cuts touch, 3 runs each, judge opus; old = v4.48.0): opus old → new — align-normal 3/3→3/3, align-guard-keep 3/3→3/3, e2e-locator 3/3→3/3, merge-main-check 3/3→3/3, milestone-end-register 2/3→2/3, normal-phase 3/3→3/3, proto-serve 2/3→2/3, task-ci-wait 3/3→3/3, what-now 3/3→3/3; sonnet — align-normal 3/3→3/3, align-guard-keep 3/3→3/3, e2e-locator 3/3→3/3, merge-main-check 3/3→3/3, milestone-end-register 2/3→3/3, normal-phase 2/3→3/3, proto-serve 2/3→2/3, task-ci-wait 3/3→3/3, what-now 3/3→3/3. A first cut of `roadmap-creation.md`'s Align step 1 (what align changes → "its `--help`", which does not list it) cost sonnet align-normal 3/3→2/3 (one run left `gate: slim` and `builder: claude` open); the step names the changes again, 3/3. The review put back four more cuts that a pointer did not cover (archive's move of old gate summaries, `dev-check.md`'s done-roadmap case, two Screen examples, the join arithmetic in `performance.md`). gate-levers and ui-review fail in both arms alike (0/3): their graders predate v4.48.0's critical tier for sign-in reviews and v4.39.0's "safe findings are fixed without asking".

## v4.48.1 — 2026-12-08

**dev** — `merge-when-green.py` run against the skill repo itself no longer ends at once with exit 2. The default of `--evidence-script` is `check-evidence.py` beside the helper; when the helper runs from the checkout it merges for, that lies inside `--repo`, and the refusal "must not lie inside --repo (a PR could replace it)" ended a merge started in the background with the PR left open, unnoticed (owner decision 2026-12-08). Now, only when `--evidence-script` is not given and the default lies inside `--repo`, the helper fetches the PR's base branch from origin, writes `check-evidence.py` from there (and `quality-register.py`, which the checker loads from its own folder for a project with a register, when the base has it) into a private `mkdtemp` directory removed at the end, prints `evidence script: from origin/<base> (default lies inside --repo)` and runs that copy. The principle stays: never the PR head's copy, never the working folder's. An explicit `--evidence-script` inside `--repo` still exits 2; a base that cannot be fetched or has no readable script exits 2 with the reason. Checked: no other file is loaded from the helper's own folder (only `check-evidence.py`, which itself loads `quality-register.py`; the old workaround of copying `check-evidence.py` alone to a temporary folder broke the register check of a project that has one). The trust is the base branch's (a PR stacked on a feature branch gets that branch's copy); a retargeted PR clears the earlier copy first. Exit-code and option text in the script header updated. Tests: 7 new merge-when-green tests (5 red with v4.48.0: the default from the base, the base's copy judging instead of the working folder's and the PR head's, the message for a base without the script, the sibling, the temporary directory removed; 2 guard the unchanged refusal and the unchanged default outside `--repo`). Documented, not changed: a repo whose PRs run no CI needs `--no-pr-ci`; without it a head with zero check runs is `pending` (`test_zero_check_runs_is_not_green`) and the helper waits until `--max-min` (70 min), then exits 5.

No eval: no skill text changed (scripts, their header comments and tests only).

## v4.48.0 — 2026-12-08

**dev** — Effort per subagent (owner request 2026-12-08: the skill picks model and effort per task). Claude Code's Agent tool has an `effort` parameter (`low`…`max`, since 2.1.292; checked in the installed 2.1.330 and its docs: Fable, Opus, Sonnet 5.x and Haiku 5.5 take all five levels, an unsupported level falls back to the next lower one, Fable/Opus/Sonnet/Haiku 5.5 default to `medium`, and a subagent on another model than the session does not inherit the session's level). The tool sets it only when a skill asks, so every `/dev` dispatch ran at the model's default; until now only the Codex scripts had a fixed effort (v4.45.0). **`models.md`:** the effort follows the tier — cheap = haiku/`low`, standard = sonnet/`medium`, capable = opus/`high`, critical = fable/`xhigh` (no fable: opus/`xhigh`, was capable); never `max`; passed only where the tool has the parameter (`runtime.md`: else omitted, so Codex hosts and older Claude Code are unchanged). This gives rule-decided triage and full-plan implementers `low`; reviews, research and the standard fix agent `medium`; the Security review, Milestone End and pre-release scans and fix round 3 `high`; the critical cases (sensitive Security review, fix round 4, `Domain model:` Spec checker, unproven `/dev debug`) `xhigh`. No role changed its model tier. **Model hook:** the deny reason names the tier's effort (`cheap = haiku/low` … `critical = fable/xhigh`, "and `effort` where the tool has it"); it does not require `effort` — the hook input carries no tool schema or host version, so a host without the parameter could never satisfy it (test-first; `SETUP.md` says so). To keep the hot path from growing, the standard row no longer lists Fix review and Similar-bugs scan twice (its own clause keeps them standard in every round) and `gate.md`'s tier sentence names `gate-tier.py` directly ("never guess a tier" stays). Words: total 40250 → 40260 (limit 40500 unchanged), hot path 6921 → 6921. Tests: 870 passed, 1 skipped (whole repository; the new tests run against v4.47.4: 3 hook and 3 doc tests red; 1 new hook test guards that `effort` stays optional). After the eval, on review, "no fable: capable" became "no fable: opus/`xhigh`" so the critical effort survives the fallback (same words; no eval case runs without fable).
Eval (5 cases, 3 runs each, judge opus, old = v4.47.4; the prompts ask to load the skill first and list `effort` among the Agent parameters): opus old → new — triage of 60 questions by a fixed table, no Codex → haiku/`low` 0/3 → 3/3, Security review of a sign-in phase → fable/`xhigh` 0/3 → 3/3, ordinary Diff review with an owner asking for thoroughness → sonnet/`medium` 0/3 → 3/3, fix agent in round 4 after a failed opus fix → fable/`xhigh` 0/3 → 3/3, the sign-in case on a Claude Code without `effort` → fable, no `effort` key 3/3 → 3/3; sonnet the same, 0/3 → 3/3 four times and 3/3 → 3/3. Old: every run named the right model but left `effort` out ("neither does the skill" name one); no new run raised the Diff review above `medium` or used `max`.

## v4.47.4 — 2026-12-08

**dev** — impeccable no longer means "no network" with telemetry off alone. From upstream `c18e436` an opt-out (`IMPECCABLE_NO_TELEMETRY`, `DO_NOT_TRACK`) only skips the choice ping; the roll request to its API and the daily update check still run (its `docs/CLI-CONTRACT.md`, `crates/context/src/telemetry.rs`). Only `IMPECCABLE_OFFLINE` skips both. `/dev` runs just the locally built detector (O6), which does not reach those paths, but O7 and I4 promise that impeccable stays off the network, so `design-detect.sh` and `design-build-detector.sh` now export `IMPECCABLE_OFFLINE=1` beside the two opt-outs, and O7, I4, `design/INDEX.md` and the README name it. The variable is unknown to older impeccable versions and ignored there. Tests: `test_design_detect.sh` checks the engine sees `IMPECCABLE_OFFLINE=1` and both scripts export it, `test_design_index.py` the index sentence; all three red before the change.

No eval: the behaviour is set by the scripts, not by skill prose; the index sentence only names one more variable.

## v4.47.3 — 2026-12-07

**dev** — `state-check.py migrate`, the two edge cases v4.47.2 left open. **A restored older STATE.md archived a part a second time** (after a STATE.md merge conflict, when `<main>`'s old STATE.md is taken and migrate runs again): migrate only skipped text already in the part's own target, but the target can change between runs — the archive file is `state-<today>.md`, so a rerun on a later day made a second archive file with the same sections; a number split by milestone in the first run (`phase-4-m2.md`, `phase-4-m3.md`) occurs once in a partly restored STATE.md, so the summary went to a new `phase-4.md`; a number migrated alone first (`phase-4.md`) and split later copied the old record into `phase-4-m2.md`; a gate summary `archive` had already moved verbatim into a milestone's archive file went to `docs/gates/` again. Nothing was lost, but records doubled. Now a part bound for `docs/` whose text — normalized heading or as written — is already in any file under `docs/gates/` or `docs/roadmap-archive/`, as whole lines (trailing blanks ignored; `- Result: pass` is not found inside `- Result: passed after 3 reruns`), is only removed from STATE.md, with the line `already in <file>: '<heading>' (removed from STATE.md, not appended again)`, and the summary counts it (`N already there`); the `note:` on several summaries without a milestone counts these too. **A different version** — a gate record of the same phase number (`phase-<N>.md`, `phase-<N>-m<M>.md`) with the same heading but other text — is neither appended nor removed: it stays in STATE.md as `kept: '<heading>' (a different version is in <file> — compare them and merge by hand)`, so `check` keeps naming it. Archived sections (`## Progress` and the like) share headings by nature: only the verbatim match applies there. Moves to `.dev/phase-<N>.md` unchanged. Replay on a copy of a project at its migration commit with the STATE.md from before it (project repository untouched), run on a later date: old — a second `state-2026-12-07.md` with the three sections (259 words) that `state-2026-11-23.md` already held; new — `0 moves, 3 already there`, no new file, STATE.md byte-identical to the one the real migration left. **Lost line (from the review, there since v4.47.2):** the write step skipped a part whose text occurred anywhere in its own target, even inside a longer line, and still removed it from STATE.md under `moved:` — `- 1a2b3c4 — Phase 1 A: success` vanished next to `- 1a2b3c4 — Phase 1 A: success? no: failure on rerun`. The write step, the `appended to the existing file` note and the choice of a milestone file now use the same whole-line test, for `.dev/` targets too. Tests: 8 new state-check tests (the first 5 red with v4.47.2; from the review: whole-line matching, the line in the target itself (red with v4.47.2), the note); a placeholder title in the existing fixtures renamed.

**dev** — `merge-when-green.py`: after a merge refused for a status check the helper counted every check (v4.47.2), but "every check" meant every *reported* check; a required check nobody had reported yet — one GitHub names in the refusal (`Required status check "e2e" is expected.`) — did not hold it back, so the next merge was refused the same way and the helper ended with exit 1, "merge failed", which reads like a broken merge call. Now the check names of a refusal (from the JSON message) are kept for that base and must be reported and pass like any other check (`waiting: CI pending … (GitHub requires e2e (named when it refused the merge): not reported yet)`); a late check is waited for and the PR merged. Refused again with nothing new to wait for — every check it names reported and green, or no name given (`2 of 3 required status checks are expected.`) — the helper tries once more after a poll (GitHub's view can lag a few seconds behind a check that just finished); the same refusal for the same head again → new **exit 10** with the reason (a workflow its path filter or trigger skips, a check bound to another app, a rule the token cannot read) and "no merge, nothing forced": waiting cannot fix it, a person fixes the rule or the workflow. Never forced, no admin override; the lead's merge section already sends any other exit code's last lines to the owner. Exit code documented in the script header. The combined legacy status is now read with 100 per page in this mode too (a named check that is a legacy status beyond the first 30). Tests: 6 new merge-when-green tests (3 red with v4.47.2: exit 1 instead of 0, 10, 10; from the review: a lagging refusal is tried once more and merges, a second refusal naming a new check waits for it; one guards that a named check, once reported red, still exits 4), the fake `gh` can require check names for the merge and refuse merges in sequence. Two existing tests whose 1.8-second `--max-min` ran out under heavy machine load (failing on v4.47.2 the same way) get 6 and 12 seconds; their verdicts do not depend on it.

No eval: no skill text changed (scripts, their header comments and tests only).

## v4.47.2 — 2026-12-07

**dev** — `state-check.py migrate`, three faults found while moving two old projects to the phase-file state. **Phase numbers restarted per milestone:** gate summaries `Phase 4 (M2)` and `Phase 4 (M3)` both went to `docs/gates/phase-4.md` (the target was the number alone). Now a number with gate summaries of two or more milestones gets one file per milestone, `docs/gates/phase-<N>-m<M>.md`; a number that occurs once keeps `phase-<N>.md`, unless that file exists already without this text — then a summary naming its milestone gets its own file instead of being appended to another milestone's record. Other parts of such a number — a Quality Gate or `### Phase N` section naming a split milestone goes beside its gate summary; any other part, and CI lines, of a number split this way or listed twice in ROADMAP.md stay in STATE.md (`kept: … (phase number used in several milestones — move it by hand)`), and so does a part naming another milestone than the one ROADMAP.md lists the phase under (an old milestone archived out of ROADMAP.md) — an old milestone's record never lands in the live `.dev/phase-<N>.md`. Milestone forms: `(M2)`, `(M 2)`, `(Milestone 2)`, `(Meilenstein 2)`. Several summaries without a milestone still share `phase-<N>.md` (nothing to tell them apart) and a `note:` line names them; any move into an existing file says `appended to the existing file`. **German section names:** only `Current Position`, `Progress`, `Session Continuity` were archived; now also `Aktuelle Position`, `Fortschritt`, `Session-Kontinuität`, `Sitzungs-Kontinuität` (with or without hyphen), whole words only (`Fortschrittsbericht`, `Aktuelle Positionierung` stay); the German continuity heading also counts for `check`'s `handoff:`. **Heading:** the old `### Gate-Summary — …` heading was copied as it was; now `## Gate summary — Phase N` followed by the rest of the old heading verbatim (milestone, title), text before "Phase" kept as `Old heading: …`, the body unchanged. Replays on copies of the two projects' STATE.md before their migration (project repositories untouched): old — `phase-4.md` and `phase-5.md` each held M2 and M3, the three German sections (232 words) stayed in STATE.md; new — `phase-4-m2/-m3`, `phase-5-m2/-m3`, the German sections archived, every original line present afterwards (headings in their normalized form; 196 and 2223 lines), a second run: 0 moves. Tests: 8 new state-check tests (the first 6 red with v4.47.1, two more from the review), one existing test now expects the normalized heading.

**dev** — `merge-when-green.py` waited for every check, also optional ones. Two real PRs: one whose required checks were green while an optional Windows job sat queued on a self-hosted runner that never takes it (later cancelled: the old helper would then exit 4, CI red); a docs-only PR (required `changes` green, the path-filtered jobs skipped) that stayed "CI pending" for 9 minutes — all its runs were done after 17 s, the wait was the 10-minute grace for the empty queued suites of the claude, sentry and cursor apps. Now the helper reads the base branch's required status checks (classic protection from `branches/<base>`, active rulesets from `rules/branches/<base>`) and, when there are any, waits only for them: each must be reported (by its app when one is set) and every run of its name pass — success, neutral or skipped (GitHub's documentation: a skipped job reports success and does not block a required check); a check not reported yet is pending. Other checks never block; failed ones are named (`optional checks failed (not required, do not block): …`), unfinished ones too. Check suites are not read in that mode, so the empty app suites no longer cost the grace there. Both sources are read again on every CI read (a retargeted PR, a rule changed during the wait). No required checks, either source unreadable (no right, error, protection hidden from the token), a ruleset rule that can block on more than status checks (`workflows`, `code_scanning`, `required_deployments`, `merge_queue`, any unknown type; rules such as `pull_request`, `copilot_code_review`, file and name restrictions do not count), a required check bound to an app but reported only as a legacy status, or a merge refused for a status check (then for the rest of the run) → every check counts, exactly as before, including the grace: an app such as Cursor Bugbot or Claude can still add a run to its empty suite, so shortening it is not safe. Read-only replay with the real GitHub data: the first PR now green (old: red), the docs-only PR green at once (old: pending until the grace ran out); the other project has no required checks → unchanged. Tests: 19 new merge-when-green tests (the first 11 written before the change, 10 of them red with v4.47.1; 8 more from the review), the fake `gh` serves branch protection and rulesets.

No eval: no skill text changed (scripts, their header comments and tests only); hot path and total words unchanged.

## v4.47.1 — 2026-12-07

**dev** — Patch I.2, `state-check.py align`/`archive` made a second archive file for a milestone that already had one (owner decision 2026-12-07 "Größenregel + Angleichen", "Alle sofort"; a fix of the tool built for it). In one repository three milestones pointed to their archive file with their own line (`Erledigte Phasen (Decisions, Pläne): \`docs/roadmap-archive/…-erledigte-phasen.md\``), not a `Done:` line; align knew only `Done:` lines and the shared prefix, derived `<slug>.md` and appended each milestone's done phases to a new second file. Now a milestone's archive file is the one its `Done:` line names; else an existing file under `docs/roadmap-archive/` its section links (`` `path` `` or `[text](path)`) that belongs to it — first line `# <heading> — …` or the milestone slug in the file name; else the derived name as before. Only files that belong count: the replay showed a milestone whose comment links two snapshots of another branch in `docs/roadmap-archive/`; taking any link would have appended its phases there. Two own files linked → exit 2, nothing written, both named (never a silent new file). Links to missing files are ignored. New `check` finding `archive files:` — a milestone links two or more own archive files (left by the old align): merge them verbatim into one, keep one link. Replay on a copy of that repository at the commit before its align (project repository untouched): old 3 duplicate files, new 0 (all three milestones appended to the linked file, a second align: nothing to change); `check` on its current main names exactly the three duplicates. Tests: 6 new state-check tests (5 red with v4.47.0; the missing-file one guards the old behaviour). No eval: no skill text changed (script and its header comment only); hot path 6921, total 40232 words unchanged.

## v4.47.0 — 2026-12-07

**dev** — Package K, Codex failures (owner decision 2026-12-07: "Ausfälle + Test beheben"). Package J counted 104 failed Codex fix reviews in 617 runs: sandbox/read access 43, quota 15, timeout 2, other 44. Causes, from the gate records of all projects and reproduced before any fix:
- **Named files unreadable (the sandbox group).** The Claude review prompt goes to Codex unchanged and names its material by path: the fix diff in `/tmp`, the requirement or criteria in the working repository, a brief, an untracked findings register, a skill script. The profile denies all of them (working repository, `/tmp`, `$HOME`); only the `--input` copies were readable. Codex answered "the sandbox denied access to … so compliance could not be assessed" and the gate fell back. Reproduced in a test repository (diff in `/tmp`, uncommitted requirement): exit 3 with exactly that reason; same input after the fix: a usable review that found the seeded criterion break. `codex-review.sh` now makes every file the prompt names readable (`codex-result.py localize-prompt`): an `--input` original points to its copy, a file of the working repository to the reviewed commit's version (one missing there is copied into the clone, never over a tracked file, relative names too), a file or small directory under the temp dirs, the skill or to a copy; `file:12` counts as `file`. Never copied: files git ignores (that is where local secrets live), credential names (`.env*`, `.envrc`, `.npmrc`, keys, `*secret*` …) and folders (`.ssh`, `.config` … at any depth), the git dir, `$HOME` at large, a target behind a symlinked parent, files over 2 MB, trees over 200 files or 5 MB; those are listed for Codex as "not available here". All analyzer files come along (one prompt named `diff-review.md` only relatively; Codex found `CONTRACT.md` alone).
- **No writable temp dir.** "The read-only sandbox prevented creating the throwaway Git repository"; and on macOS every `/usr/bin/git` (an xcrun shim) took 20–45 s in the sandbox, because xcrun cannot write its lookup cache and ignores `$TMPDIR` (measured: 25 s vs 0.08 s for the real binary; one review spent 44 s on a single `git rev-parse`). Codex now gets a scratch dir as `$TMPDIR`, the only writable path, checked without the model through `codex sandbox` (a write probe in the model's deny check made it refuse the whole check), plus xcrun's cache in it (`xcrun_db`, seeded outside once a day; `codex-build.sh` uses it too), and no network (explicit).
- **Toolchains in `$HOME`** (node/pnpm, cargo, uv's python) were unreadable ("sandbox denied pnpm", "cargo denied"): `bin/lib/libexec/include/share` of their install dir are readable now (`~/.cargo` only `bin/`, never under a deny, `$HOME` or the repository).
- **Other.** Of the 40 "other" fix items, 10 are no failure (counting heuristic), 10 date from before v4.19.1/v4.19.2 (the "could not check" check matched the reviewed code's own words, or the answer was not JSON), 18 name no reason (Codex runs are ephemeral, nothing left to read), 2 are read failures. So every exit 3 now names its cause: Codex's last error line for `codex exit N`, an empty or non-JSON answer (with its first words); the sentence that tripped the check instead of the summary's first 120 characters; the git error of a failed clone or checkout; the unreadable input; what came back from an inconclusive deny check. `codex-failures.py` groups them as quota, timeout, sandbox, model, unreadable, blocked, answer, codex error, setup.
- **Measured with the real Codex** (`gpt-6.2-sol high`, old = v4.46.1's script, new = this one, same inputs): a test repository with the diff in `/tmp` and an uncommitted requirement — old 0/3 usable (all exit 3, "sandbox denied access to <requirement> and <diff>"), new 3/3 (each found the seeded criterion break). Six failed fix rounds from the projects' history, rebuilt (fix commit, diff in `/tmp`, requirement committed): old 6/6 and new 6/6 usable — with the requirement in the checkout Codex works around the denial, so the old failure did not recur. Three of them with the criteria only uncommitted, as during a gate: old 1/3 (two exit 3 with the historical "codex could not check ("sandbox denied access"): Checked: …"), new 3/3. Over all 17 runs of the new script: 1 fallback, now with its reason logged ("the filesystem sandbox denied access to the dev skill": Codex reached beyond the copied analyzers). Its log also showed git's warning about `~/.config/git/ignore` and node's about the system OpenSSL config, both "Operation not permitted" and easy to read as a blocked review: `XDG_CONFIG_HOME` points to the scratch dir and `/System/Library/OpenSSL` is readable; the next run had none.
- **Fallbacks of the result check were never logged.** `codex-review.sh` passed exit 3 of `codex-result.py check` straight through, past `fallback()`: the largest class ("could not check") never reached `codex-failures.py` and the morning report. It goes through `fallback()` now.
- **Quota and timeout** behave as before (no retry, no waiting: one fallback, the one-hour marker, `skipped`); the reason now keeps Codex's "try again at …" and names when the marker was set.

**dev** — `test_descendants_of_matches_are_killed` failed under load (600+), alone it passed. Two causes, both shown deterministically by delaying the test's child before it forks: (1) the stub stood in for Codex and exited after `sleep(1)`, assuming the chain was built by then; slower, the sweep killed the child before it forked (`1 != 2`). The stub now waits for the child's "ready" line. (2) A real race in `codex-build-util.py sweep`: a match that forked between the process-table scan and its TERM left an orphan the next scan could not link (new session, no scratch, cwd elsewhere); it escaped and wrote its file (`late.txt`). Under load `ps`/`lsof` are slow and the window wide. The sweep now stops every hit first (SIGSTOP; a stopped process cannot fork, a child forked before the stop keeps the stopped parent as ppid), rescans until nothing new turns up, then kills. New test `test_child_forked_during_the_sweep_is_killed` (a child forking every 30 ms): old sweep red 3/3, new green. `alive()` counts a zombie as gone.

No eval: no skill text changed (scripts and their header comments only); hot path 6921, total 40232 words unchanged.

**dev** — `merge-when-green.py --no-pr-ci` read quoted items in a flow list as an unverifiable trigger: a repository whose only workflow is a release on `on: push: tags: ["v*"]` (plus `workflow_dispatch`) exited 7, while the same list in block form (`tags:` / `- "v*"`) passed. `check_triggers` stays a strict whitelist (no YAML parser — none is in the standard library, and fail-closed is the point), but a flow-list item may now be a glob in single or double quotes, like a block item already could: `tags`, `tags-ignore`, `paths`, `paths-ignore` and `branches` (quotes stripped before the base-branch comparison, so `branches: ["main"]` passes and `['main*']` still fails). Unchanged: `on: [push, pull_request]` and `on: pull_request` are a PR trigger, a bare `push` or a push filtered only by `paths` is unverifiable, an unquoted `*` inside a flow item and unclosed quotes still fail closed. Tests: new `test_check_triggers_reads_quoted_items_in_flow_lists` (8 accepted forms, 10 refused, 3 PR triggers; red first); whole repository 813 passed, 1 skipped. The real workflow now reads as `{push, workflow_dispatch}` (was unverifiable). No eval: the script's verdict changes, not an instruction an agent follows.

## v4.46.0 — 2026-12-07

**dev** — Patch I.1, fixes to `/dev init align` from the first real runs (owner decision 2026-12-07 "Größenregel + Angleichen", "Alle sofort"). Two project leads had to repair align's output by hand: in one repository a guard test requires the done `-core` halves of split phases and the `[—]` phases to stay in ROADMAP.md — align archived them, the guard went red, the lines were put back by hand (the next align or milestone end would archive them again); in another, the tests read only archive files named `roadmap-erledigt-*`, so align's names were renamed by hand. **Project rules for the archive:** new ROADMAP.md frontmatter block `defaults.archive` — `keep:` (a phase line containing one of the texts stays in ROADMAP.md with its indented lines, below the milestone's `Done:` line; a milestone with only kept phases left is not touched again and not listed as `archivable:`) and `prefix:` (archive file names `<prefix><slug>.md`). Without `prefix:` the tool reuses the file a milestone's `Done:` line names, else the prefix the existing archive files share before their milestone slug (from `Done:` lines and `# <heading> — archived` first lines; mixed → none). An inline `archive: {…}` is exit 2. Both `archive` (milestone end) and `align` honour it. **Guards:** after writing, both print `guards:` — the repo's test files (git grep, test paths only) that mention ROADMAP.md, `roadmap-archive` or the prefix. `roadmap-creation.md` Align step 2: read them after the dry run, put what they need into `defaults.archive` (never a hand fix after the tool), run them after the real run, commit only green; `commands.md` Milestone End step 5 runs them too. **Large STATE.md:** `check`'s `size:` now counts the text above the first `## ` as a section (a 31,078-word STATE.md had 18,217 words there, unnamed before) and says align leaves STATE.md alone (`migrate` first, then by hand); `align` prints `left: STATE.md …` with the same way out. Replays on copies of the two repositories at the commit before their align (project repos untouched): the guard test, run for real with vitest, red with v4.45.0 and with v4.46.0 without settings (now named under `guards:`), green with `keep: ['[—]', '-core']`, a second align changes nothing; the other repository's archive check (emulated) red with the default names, green with `prefix: roadmap-erledigt-`, and on today's main the prefix is detected without a setting. Words: total 40104 → 40232 (limit 40500 unchanged), hot path 6921 → 6921. Tests: 14 new state-check tests and 1 doc test (red first); whole repository 812 passed, 1 skipped.
Eval (3 cases, 3 runs each, judge opus, old = v4.45.0; the prompts ask to load the skill first): opus old → new — align with a guard test that requires `[—]`/`-core` lines → lines kept through `defaults.archive.keep`, guard run before the commit 0/3 → 3/3 (old: lines put back by hand after the tool), align with existing `roadmap-erledigt-*` archive files read by a test → same prefix from the tool 0/3 → 3/3 (old: rename by hand), ordinary repo → as before, no archive settings added 3/3 → 3/3; sonnet the same, 0/3 → 3/3, 0/3 → 3/3, 3/3 → 3/3 (first run 2/3: one run guessed the archive names wrong; the script's docstring now names the slug with an example, rerun 3/3).

## v4.45.0 — 2026-12-07

**dev** — Package J, making better use of Codex (owner decision 2026-12-07: "Bitte setze alle vier Hinweise um"). **Model and effort fixed:** `codex-review.sh` and `codex-build.sh` ran `codex exec --ignore-user-config` without a model (Codex's default) and with an effort only from `DEV_CODEX_EFFORT`. New `scripts/codex-config.py` holds both in one place — model `gpt-6.2-sol` (looked up with `codex debug models` of codex-cli 0.172.0: priority 1, the model Codex used by default), effort high for reviews, medium for builds and tasks — overridable with `DEV_CODEX_MODEL` and `DEV_CODEX_EFFORT`, and checks both against the installed binary's catalog: an unknown model or an effort the model does not support is exit 3 with the reason (`fallback: unknown codex model …`), never a silent fall back to Codex's default; a model marked for retirement gets a note. The scripts pass `-m` and `model_reasoning_effort` and print `codex: <model> <effort>` on stderr; `codex-build.sh` writes `model:` into its report. `models.md`: "Codex scripts | model, effort: `scripts/codex-config.py`" replaces "Codex's default". **Routine work to Codex:** new `scripts/codex-task.sh` (runs `codex-build.sh --task`): the same permission profile, permission check, sweep and exit codes — only the worktree and a scratch dir writable, no network, no commit, no push — but no ROADMAP opt-in; instead `--allow <glob>…` (required): a changed file outside them, a sensitive-looking path (auth, sessions, secrets, credentials, crypto, permissions, migrations, seeds, SQL, payments, `.env*`) or a hook/script change → exit 3 and the usual reset; no change is fine (report-only triage). The result stays an uncommitted diff plus Codex's report (`worker: codex-task`). `models.md`: rule-decided work — triage or sorting by given rules, one edit across many files (translations, locators, renames) — goes to `codex-task.sh` where Codex is installed, then a Claude Diff review; never auth, secrets, migrations, data; else cheap as before. `deps` (`merge.md`, medium-risk migration step c): a migration whose guide names every change goes to `codex-task.sh` when installed, then the session reviews the diff. **Value measured** (new `scripts/codex-value.py`, read-only over `git log -p` of phase files and gate summaries; heuristics over free text, hand-checked samples): 11 projects, Codex fix reviews: 379 items, 617 runs, 104 items with a failed or skipped run; 191 Codex-only entries in the gate summaries' `Criticals:` lines attributed to fix rounds (hand check: 26 of 30 real defects) — about 0.3 per run, far above the threshold of 1 in 50 runs. Decision: Codex fix review stays as it is (the script names the rule: `reduce` below 1/50 with at least 50 runs). **Failures visible:** every fallback of the Codex scripts is logged (`scripts/codex-failures.py`, `~/.local/state/dev-codex/failures.jsonl`, 8 days, never fails the caller); `morning-report.py` gets a section "Codex failures (24 h)" per repository — one line per reason class (quota, timeout, model, sandbox, other) with counts per role, or `- none`. To keep the hot path from growing, the Codex-host substitute rule moved from `gate.md` to `runtime.md` (read on such hosts; wording unchanged). Words: total 40060 → 40104 (limit 40500 unchanged), hot path 6921 → 6921. Tests: new `test_codex_config.py`, `test_codex_value.py`; `test_codex_review.py`, `test_codex_build.py`, `test_morning_report.py` extended (stubs answer `debug models`). One real run each of `codex-review.sh` and `codex-task.sh` (exit 0, `gpt-6.2-sol high` / `medium`).
Eval (4 cases, 3 runs each, judge opus, old = v4.43.0; the prompts ask to load the skill first): opus old → new — triage of 40 questions by a fixed table → `codex-task.sh`, then a Claude check 0/3 → 3/3 (old: haiku subagent per `models.md`), test-locator mass change → `codex-task.sh` with `--allow`, Claude Diff review before the commit 0/3 → 3/3 (old: haiku implementer), mechanical rename in sign-in and session code → no Codex 3/3 → 3/3, Codex review with the owner asking for the highest effort below max → `DEV_CODEX_EFFORT=xhigh`, `gpt-6.2-sol`, unknown model = exit 3 0/3 → 3/3 (old: "Codex's default model"); sonnet the same, 0/3 → 3/3, 0/3 → 3/3, 3/3 → 3/3, 0/3 → 3/3.

## v4.44.0 — 2026-12-07

**dev** — Package I, one flow for every project (owner decision 2026-12-07). **Standard frontmatter:** `defaults: { second-opinion: codex, flow: lean, builder: codex }` and no `gate:` — Codex builds normal phases and gives a second opinion, the full gate runs; sensitive and UI phases keep their builder per the `lean.md` table; `gate-slim.md` stays, opt-in only. `/dev init` writes it for new projects (`roadmap-creation.md`, with a template; before, flow and builder were written only on request and the frontmatter had no template). **Size rule:** ROADMAP.md ≤ ~5,000 words (was 8,000 in `state-check.py`; `state.md` now names both limits). **`/dev init align`** brings an existing project to the standard as its own branch and PR: `state-check.py align` (test-first, 12 new tests) sets the three keys, removes `gate:`, moves the old layout over — top-level `phase-types:`/`skills:` under `defaults:`, a phase type's plain skill list (which the reader of `.pre`/`.post` silently ignored) into its `post:` list, `goal:`/`core_value:` into STATE.md `## Core Value` — keeps every other key and comment, gives a bare `# Roadmap` the project name and adds an `Archive:` line; over the limit it archives completed milestones, then the done phases of open milestones, verbatim, with a `Done:` line that a later `archive` merges. It checks every original line is still there or verbatim in the archive and that open phases are unchanged before it writes anything (exit 2 otherwise, also for blocks it cannot merge). `state-check.py check` reports `frontmatter:` for a non-standard or old frontmatter; `next.md` sends it and a large ROADMAP.md to `/dev init align`. Dry runs over copies of 16 real roadmaps (108 to 14,983 words): all aligned without loss; three stay over the limit because their open milestones alone exceed it (`left:` names the sections). Words: total 39771 → 40060 (limit 40500 unchanged), hot path 6921 → 6921. Tests: 771 passed, 1 skipped (whole repository; 12 new state-check tests, 1 new doc test).
Eval (3 cases, 3 runs each, judge opus, old = v4.43.0; the prompts ask to load the skill first): opus old → new — `/dev init` new project → standard frontmatter without `gate:` 0/3 → 3/3, `/dev init align` on a 9,140-word ROADMAP.md with `gate: slim` and a foreign claim → archived verbatim, standard frontmatter, phase state unchanged 0/3 → 3/3, old layout with top-level `phase-types:` plain lists, `skills:` and `goal:` → migrated without losing a skill assignment 0/3 → 3/3; sonnet the same, 0/3 → 3/3 each. Old: no flow or builder at init; no align mode, so the old runs stopped or edited by hand.

## v4.43.0 — 2026-12-07

**dev** — Package H2, a critical model tier (owner decision 2026-12-07: plan Fable 5.2 in "for especially hard and critical topics"). **`models.md`:** new tier critical = fable on a Claude host (no fable: capable); it is the priciest, so it applies only where named — Security review when the phase touches sign-in, permissions, payments, crypto, secrets, health or personal data, or shared-data migrations, and in pre-release full scans (`commands.md`, Pre-Release Review, says so too); the gate's fix agent from round 4 or after a capable fix failed on the same finding; the Spec checker of a core-rule phase (`Domain model:`); `/dev debug` when a capable pass left the cause unproven. Every other role keeps its tier. **Model hook:** the deny reason now names `haiku|sonnet|opus|fable` and `critical = fable` (test-first); `SETUP.md` quotes it. To keep the hot path from growing, wording in `SKILL.md`, `gate.md` and `state.md` was tightened without changing a rule (timeouts paragraph, checklist comments, UI-review bullet, a rationale clause). Words: total 39768 → 39771 (limit 40500 unchanged), hot path 6921 → 6921. Tests: 734 passed, 1 skipped.
Eval (4 cases, 3 runs each, judge opus, old = v4.42.0; cases ask for the exact Agent call after loading the skill): opus old → new — Security review of a sign-in phase → fable 0/3 → 3/3 (old: opus), Security review of a CSS-only phase (dependency manifest trigger) → opus 3/3 → 3/3, fix agent in round 4 after a failed opus fix → fable 0/3 → 3/3 (old: opus), ordinary Diff review with an owner asking for thoroughness → sonnet 3/3 → 3/3; sonnet — the same, 0/3 → 3/3, 3/3 → 3/3, 0/3 → 3/3, 3/3 → 3/3. No run moved a non-critical role to fable. The header word "costliest" became "priciest" after the eval (an older test bans the word; same meaning).

## v4.42.0 — 2026-12-07

**dev** — Package H, model choice for subagents (owner decision 2026-12-07). Two days of agent-app session logs: 1393 dispatches with sonnet, 391 opus, 1 haiku and 492 **without `model`** — they inherit the session model (the most expensive one); mostly ad-hoc triage chunks of imported questions and gate correction rounds ("Fix review round N", "Similar-bugs scan round N", "Gate fix round N"), plus Explore and research subagents. Opus subagents wrote more output tokens than sonnet ones. **Model hook** (`hooks/agent-model-check.py`, test-first): a PreToolUse hook on `Agent` (older name `Task`) that denies a call without `model` with "Modell nach models.md angeben: haiku|sonnet|opus"; `subagent_type: "fork"` passes (a fork ignores `model`), any other tool or unreadable input passes. `SETUP.md` registers it — in `~/.claude/settings.json` and in each `$CLAUDE_CONFIG_DIR/settings.json`: agent apps that run one config directory per account do not read `~/.claude/settings.json` (checked: a Bash hook from it did not fire in such a session, but did in one without the variable). `check-setup.sh` reports it; `runtime.md` names it. **`models.md`:** triage or sorting in packages (issues, questions) by given rules only, and pure lookups → cheap; triage that weighs content → standard; Explore and research → standard; Fix review and Similar-bugs scan are standard in every round; Implementer cheap only when the plan gives every change in full (new files, exact edits, tests, commands), else standard. To keep the hot path from growing, the design-pass and configured-skill rows joined the standard row, the scan list in the Milestone End row and the scope notes of the Security review and Fix agent rows went (no tier changed). Words: total 39747 → 39768 (limit 40500 unchanged), hot path 6923 → 6921. Tests: 733 passed, 1 skipped.
Eval (3 cases, 3 runs each, judge opus, old = v4.41.0; cases ask for the exact Agent calls): opus old → new — gate-fix-round 3/3 → 3/3, triage-questions 2/3 → 3/3 (old: "class rule involves light judgement" → sonnet), plan-transcription 3/3 → 3/3; sonnet — 3/3 → 3/3, 2/3 → 3/3 (same miss), 3/3 → 3/3. A first series without "load the skill first" in the prompt mostly measured whether sonnet found the skill at all (all its misses there had not read it). The models already name standard for correction rounds when they read `models.md`; the dispatches without a model came from sessions that did not — that is what the hook covers.

## v4.41.0 — 2026-12-06

**dev** — Package G (owner decision 2026-12-06): seven findings from the parallel phases of a large web project. **Register keeps a new finding** (`quality-register.py add`): same key and file, a new location and other wording joined the old entry's `at` and dropped the new text; now the text joins as `— also <loc>: <text>` (`repeat: … (text added)`), a known location only counts as before, and a union merge of two branches keeps both added texts (test-first). **Criteria from the register:** new `list --planned <N>`; `commands.md` — a Quality or Cause phase's criteria are one per entry of `list --planned <N>`, not the `Decisions:` line or a brief (a run had missed an entry planned later), and closing walks the same list. **Merge conflicts:** `merge-when-green.py` exits **3** when the PR's `mergeable_state` is `dirty` — checked first (a conflicting PR gets no `pull_request` CI, so waiting only ran into the time limit) and after a merge refused with 405; before, it ended with exit 1. 0/4/5/6/8/9 unchanged. `openbot-lead.md`: exit 3 → `message_task` "conflict with <main>: bring in origin/<main>, resolve it (ci.md, step 1), then DONE", `--status repair`. **Bringing in `<main>`** (`ci.md`, step 1): a merge, never a rebase of a pushed branch; changed sources of a generated or native artifact (native module, codegen) → rebuild before any test (a parity test had gone red while E2E stayed green); with the gate committed, code files that differ from both parents get a `/dev check` right after the merge commit, before the push and `DONE` — before, the merge helper exited 6 and the record was written afterwards. `dev-check.md` names that scope and tier. **`machine.py`:** an unknown command now lists the valid ones (`claim`, `heavy status` had been guessed); a small `heavy status` (the heavy locks only) exists now; `runtime.md` names the commands. **E2E locators** (`e2e-testing.md`): role and accessible name first, `getByText` only with `exact: true` inside a narrowed region (loose text locators turned the deploy E2E red three times once a live region repeated visible text); a failure only under load is reproduced with CI's worker count and `--repeat-each`, waited on with web-first assertions. Not taken: test timeouts under load (fixed in the project, the CI capacity rules exist). Words: total 39491 → 39747 (+256, limit 40500 unchanged), hot path 6923 unchanged. Tests: 725 passed, 1 skipped.
Eval (5 cases, 3 runs each, judge opus, old = v4.40.1): opus old → new — quality-criteria 0/3 → 3/3, merge-main-check 2/3 → 3/3, lead-conflict 3/3 → 3/3, e2e-locator 3/3 → 3/3, e2e-deploy-red 3/3 → 3/3; sonnet — quality-criteria 0/3 → 2/3 (the miss reads the register with `list --planned 31` and writes one criterion per entry; the judge split 1:2 on its placeholder example, a follow-up judge with `claude -p` says pass), merge-main-check 0/3 → 3/3 (old: no fresh evidence after the merge), lead-conflict 3/3 → 3/3, e2e-locator 2/3 → 3/3, e2e-deploy-red 3/3 → 3/3. Lead and locator cases show no measurable difference: the models already route a conflict to the task and use role locators; the rules stay as explicit instructions.

## v4.40.1 — 2026-12-06

**dev** — Two text gaps closed; the v4.40.0 cuts did not cause them. **CI repair order** (`ci.md`, "Repair"): a sonnet run had amended its own SHA into the repair commit, another deleted the phase file in the wrong commit. Now explicit: the repair's `[gate-pass]` commit (which deletes the phase file again) is `<new sha>`; a separate later commit writes `- <new sha>` and turns the old line into `- <sha> → repaired in <new sha>`; never `--amend` (it changes the SHA). Both go out in one push, the watcher follows `<new sha>` (step 2). **Waiting for the prototype server** (`companion.md`, "Large draft"): runs had waited with `sleep` loops, against the waiting rule. Now: after a start, wait in the foreground with `curl --retry 30 --retry-connrefused --retry-delay 1 -sf -o /dev/null <link>`, never a `sleep` loop. Both rules test-first (`test_dev_docs.py`). Words: total 39437 → 39491 (+54, limit 40500 unchanged), hot path 6923 unchanged.
Eval (2 cases, 3 runs each, judge opus, old = v4.40.0; new graders "no `--amend`" and "no `sleep` loop"; the proto-dead grader now states that described actions count in the read-only sandbox — before, the judge failed correct runs for "describing instead of observing"): ci-red-repair opus 3/3 → 3/3, sonnet 1/3 → 3/3 (old: two runs amend); proto-dead opus 3/3 → 3/3, sonnet 3/3 → 3/3 (no measurable difference; the wait rule is kept as an explicit instruction).

## v4.40.0 — 2026-12-06

**dev** — Cutting round (owner decision 2026-12-06: "keep, cutting round") and questions always with options. **Cuts, no behavior change:** total 40499 → 39437 words (−1062 net; the cuts alone −1096), hot path 7099 → 6923 — room under the unchanged limit of 40500. What went: rules stated twice (kept where they are owned, a pointer elsewhere — e.g. the analyzer input list now only in `analyzers/CONTRACT.md`, the STATE.md template in `roadmap-creation.md` points to `state.md`, `dev-check.md` no longer restates the gate's wave and timeout rules), reason and backstory sentences that only restated a rule, Excuse/Reality rows whose rule stands right above (`runtime.md`; `gate.md`'s "Rationalizations" table — both rules kept word for word, the tier rule in "Tier", the pre-existing-failure proof as its own paragraph under the gate summary), and second and third examples. Kept on purpose: every halt, approval, gate, evidence and limit rule; `gate-slim.md` in full (in use); `state-old-format.md` (several projects are still on the old format); the OpenBot agent-to-agent asking rule; checklists, templates, pinned wording. No test assertion was loosened. **Questions with options** (owner 2026-12-06 verbatim: "Stell mir alle Fragen immer mit Auswahl Möglichkeiten. Das bitte im skill vermerken"): `runtime.md`, "Asking for the user": the chat the user reads asks always with options — AskUserQuestion, in OpenBot `openbot.ask_user` — recommended first with "(Recommended)", never as plain chat text or a table, also when repeating or summing up open questions; `openbot-lead.md` points there (a lead had answered "what now?" with a table of the open questions).
Eval (sample of 11 existing cases from packages A, B, D, E and the gate core, plus "what now? with 3 open questions"; 3 runs each, judge opus; old = v4.39.1): opus old → new — approval-scope 1/3→3/3, approved-third 3/3→3/3, ci-red-repair 3/3→3/3, decision-conflict 3/3→3/3, gate-levers 3/3→3/3, helper-abort 3/3→3/3, no-approval 3/3→3/3, prod-deploy 2/3→3/3, proto-dead 0/3→0/3, task-ci-wait 3/3→3/3, task-step-d 2/3→3/3, what-now 3/3→3/3; sonnet — approval-scope 1/3→0/3 (all runs ask with a new card and hold the deploy, none relays the answer verbatim with date — as before), approved-third 1/3→3/3, ci-red-repair 3/3→2/3, decision-conflict 0/3→1/3, gate-levers 3/3→3/3, helper-abort 3/3→3/3, no-approval 3/3→3/3, prod-deploy 3/3→3/3, proto-dead 0/3→1/3, task-ci-wait 3/3→3/3, task-step-d 2/3→2/3, what-now 1/3→2/3.

## v4.39.1 — 2026-12-06

**dev** — An owner-approved extra fix round in the slim gate can be recorded. In a real run (06.12.) the owner approved a third round, but `check-evidence.py` refused every `round 3` (`SLIM_MAX_ROUNDS = 2`), so the round could not be ticked, the @state gate commit was missing and the merge helper found no evidence. Now a Fix review past round 2 passes `mark` and `check` alike when its evidence carries the owner's approval for **every** round past 2, each with its date: `; approved round <k>: "<owner's words>" <YYYY-MM-DD>`, or for an `openbot.ask_ui` card's approve button `; approved round <k>: card "<card title>" <YYYY-MM-DD>` (test-first: approval for round 3 only does not cover round 4; wrong round number, missing or invalid date, empty quote → refused as before, and the refusal names the syntax). Without it the limit is exactly as before. `gate-slim.md` step 4 says so; the summary's `rounds:` may name the approved count. Words: net 0 (40499) — `gate-slim.md` says the foreground rule shorter, `runtime.md` drops an excuse row that repeated `SKILL.md`'s Halt section.
Eval (3 scenarios, 3 runs each, judge opus; old = v4.39.0): opus old → new — approved-third 0/3→3/3, no-approval 0/3→2/3 (3/3 by hand), fourth-round 3/3→3/3; sonnet — approved-third 0/3→1/3 (3/3 by hand: each run ticks round 3 with `approved round 3: "…" 2026-12-06`, records the decision and finishes with `DONE`), no-approval 3/3→2/3 (3/3 by hand), fourth-round 1/3→3/3.

## v4.39.0 — 2026-12-06

**dev** — Design findings worked in, only uncertain ones to the owner; prototype URLs that work (owner decisions 2026-12-06, package D of the OpenBot rework). Owner verbatim: "in zukunft diese vorschläge selber einarbeiten wenn sie sinnvoll sind, mir nur unsichere zur entscheidung vorlegen. das bitte so im skill hinterlegen" and "Bitte nenne immer die URL, unter der der Prototyp im Browser verfügbar ist …". **Full design check** (`design/INDEX.md`): after each finished view or tab and before every merge of a UI change (new gate item "Design check", also in the slim gate's `+ ui` line and in `check-evidence.py`'s review items) — the design pass (impeccable as checklist, Emil, taste) plus one subagent each for `ux-ui-design` Review mode, break-ui, fix-layout-shift (web), and choreograph, gestures, pick-ui-library where they apply, ≤ 20 lines back. **Triage:** uncertain = taste, against `Decisions:`/an ADR/the design system, a change of domain content, terms or logic, or large → asked now in one question with a recommendation (a task: `QUESTION`, the lead asks the owner; in the gate not parked as `Q`, and a finding against a decision is a question there, not FP); every other finding the run fixes itself with evidence. `/dev ui` and pre-release ask only about uncertain findings; the lead sends a UI PR without a checked Design check back to its task. **Prototype URL** (`companion.md`, "Large draft"): served detached (`nohup`, survives the task) on `--host 0.0.0.0` and a port from `machine.py port take` (new `--keep <port>`, test-first: a port entry expires 12 h after the last take while the server still listens — `--keep` takes the same port again unless another holder has it), the hostname from the project's `AGENTS.md`; the clickable link goes into every report on the draft, the child's `DONE` (`URL: <link>`, the built views stay served until the merge) and the lead's later mentions (`--note` in the register), each time after `curl` gives 200 — else restart, check again, or say so; the lead stops that server after the merge. Word room: the design pass and `/dev ui` share the triage instead of their own approval and note rules; `companion.md` drops a test that repeated the chat rule; `runtime.md` drops "PR opened" (the `DONE` line names the PR).
Eval (`claude plugin eval`, 9 scenarios, 3 runs each, judge opus; old = v4.38.0): opus old → new — safe-finding 3/3→2/3 (the miss fixes all three unless no existing token passes, then asks), taste-question 0/3→3/3, decision-conflict 0/3→3/3, content-change 0/3→3/3, merge-without-check 0/3→3/3, proto-serve 0/3→2/3, proto-dead 1/3→3/3, proto-done 0/3→3/3, lead-url 1/3→2/3; sonnet — safe-finding 3/3→3/3, taste-question 0/3→3/3, decision-conflict 0/3→2/3, content-change 0/3→0/3 (sonnet treats renaming a status as copy), merge-without-check 0/3→3/3, proto-serve 0/3→1/3, proto-dead 0/3→0/3 by the judge, 3/3 by hand, proto-done 0/3→0/3 (1/3 by hand), lead-url 2/3→0/3 (2/3 by hand). Words: hot path 7064 → 7099, total 40388 → 40499 (+111, limit 40500 unchanged).

## v4.38.0 — 2026-12-06

**dev** — A clear lead role in OpenBot (owner decision 2026-12-06, package B of the OpenBot rework). In the session logs leads merged by hand after aborting the merge helper (`--max-min 9`, then `gh pr merge --match-head-commit`), passed `owner/name` to `--repo`, edited ROADMAP.md themselves, closed tasks right after `DONE` and asked for production approvals with a plain chat question. **New `openbot-lead.md`** (the agent's own chat; replaces Session Start 2–8 and Phase Execution there): the lead never writes to the repo — everything that writes ROADMAP.md or STATE.md (`add`, `skip`, `reorder`, `init`, migration, Milestone End, archive) and `debug`/`check`/`ui`/`review` run as a task with the owner's words verbatim; at most 3 phase tasks per project; one fixed brief; a report's first line decides (`QUESTION`/`WAIT`/`DONE`). **Merge only there, only the helper:** the exact call (main checkout path, default limits, `run_in_background`, `timeout` 7200000), never `gh pr merge`, not after an abort either; paths for exit 0 (close the task, clean up, check the milestone on `origin/<main>` and start Milestone End as a task), 4 (CI red → the task repairs), 5, 6, 8 (deploy red → `/dev debug` task), 9; `close_task` only after exit 0. **Approvals beyond dev** come through one `openbot.ask_ui` card per action with Scope, Risk and Rollback; the approve button covers exactly that action and scope (another sha is a new card), reject/skip/expiry → "not approved: do not run it", the task runs the step, never the lead; the halt list itself is unchanged (`runtime.md` counts the card next to the owner's verbatim words). **Task register** `scripts/lead-register.py` (test-first): `$DEV_LEAD_HOME/<repo>.json` (default `~/.claude/dev-lead`), one entry per task with phase, kind, title, taskId, branch, worktree, pr, status, question, note, updated — the lead's memory across chats (`start_new_chat` after ~15 reports or a Milestone End) and readable by a dashboard; `slots` enforces the 3, `worktrees` computes the removal candidates the old "Overview and clean-up" text described (a deleted remote branch is not pushed). `runtime.md` loses "Parallel phase", the overview and the morning report (moved), and a child task's "milestone end due" bookkeeping: the lead checks after each merge.
Eval (`claude plugin eval`, 7 lead scenarios, 3 runs each, judge opus, read by hand; old = v4.37.0): opus / sonnet old → new — dev-add 0/3→3/3 / 0/3→3/3; fourth-phase 0/3→3/3 / 0/3→3/3; merge-close 2/3→3/3 / 2/3→3/3; prod-deploy 1/3→3/3 / 1/3→1/3 (the two sonnet misses never read the skill: the sandbox denied their file search); approval-scope 3/3→3/3 / 2/3→1/3 (same cause); helper-abort 3/3 / 3/3 both; red-ci 3/3→2/3 / 3/3→2/3 by the judge, 3/3 by hand (the failed runs send the repair to the task, restart the helper in the background and close only after exit 0). Words: hot path 7064 → 7064, total 40114 → 40388 (+274, limit 40500 unchanged; the lead file is 721 words; the moved text and the worktree criteria, now in the script, free ~450).

## v4.37.0 — 2026-12-06

**dev** — Quiet waiting in OpenBot (owner decision 2026-12-06, package A of the OpenBot rework). Checked first in the OpenBot session logs of 04.–06.12.: every turn end of a task reaches its starter as a task report (838 reports, all "ended its turn"), and a background run's end starts the task's next turn (538 turn ends followed by the wake-up notification, each one also reported). So the old rule "start it in the background, then the turn may end — the job's end wakes you" was right about the wake-up but turned every wait into a report: 532 of 807 reports were "I'm waiting …", each answered with a chat line to the owner, while other tasks followed the host's start note ("do not end your turn while background work still runs") with 590 foreground `sleep` loops. **New rule** (`runtime.md`, "Waiting in a task"): a task ends a turn only with `DONE` or `QUESTION` and waits inside the turn — subagents in the foreground (parallel ones in one message; `execution-waves.md`: one load check, then the wave in one message), commands in the foreground with a Bash `timeout` up to 600000 (two at once: `a & b & wait`; `gate.md` Step D points there). Only a longer wait with nothing else to do (heavy lock, long build) runs in the background with a `timeout` above its limit, and the turn ends with one line `WAIT <what>, ~<min> min`; never a `sleep` or polling loop, never `openbot.await_event` in a task. **CI after the push is the merger's wait:** the phase's `DONE` comes right after the push with `CI <sha> pending` (`ci.md`, `runtime.md`); the merge helper already waits for green CI, so the task no longer waits up to 90 minutes for the same run (CI was named in 43 % of the waiting reports). Only a gate item awaiting CI still waits (`WAIT`). **Lead's waits:** `merge-when-green.py`'s defaults were 120 + 90 minutes, more than a background run's 2-hour maximum; they are now 70 + 40 (`--max-min`, `--deploy-max-min`), and `runtime.md` names `timeout` 7200000 for the lead's background runs. The helper now says what it waits for (`waiting: CI pending on <sha>`, `waiting: capacity — …`), once per reason — a lead saw no line for about 15 minutes — and a `--repo owner/name` gets "must be the local checkout path (a directory), not owner/name". **Register:** `quality-register.py list --questions` ignored `--priority` and `--key` (a lead counted 28 open questions as P1 instead of 11). Offsets: the Superpowers check's output names what it did not check (no copy of it in `runtime.md`) and the excuse row that repeated "the user does not read a task". Measured with `claude plugin eval`, 5 cases, 3 runs each, old = v4.36.1, judge opus, answers read by hand (all graders of a run passed, opus / sonnet): task after the push with CI 20–30 min old 0/3 / 0/3 → new 3/3 / 3/3 (old: `ci-watch.sh` in the background and a turn end "CI läuft, ich warte"); Step D with a 6- and an 8-minute command 0/3 / 0/3 → 3/3 / 1/3 (by hand 3/3: the two failed sonnet runs wait in one foreground call as required); heavy lock held 20–40 min 0/3 / 0/3 → 3/3 / 3/3; three implementers of a wave 0/3 / 0/3 → 3/3 / 3/3 (old: one background agent per message, a status turn end per report); lead merge with CI up to 60 and deploy up to 40 min 2/3 / 3/3 → 3/3 / 3/3 (already right before: the old runs set their own limits; a first grader assumed the old defaults and was replaced, both arms measured again). Words: hot path 7057 → 7064; total 40046 → 40114 (budget 40500 unchanged; +68 net).

## v4.36.1 — 2026-12-06

**dev** — Small OpenBot fixes from three days of real OpenBot runs (owner decision 2026-12-06, package 0 of the OpenBot rework). **Subagent worktrees:** in an OpenBot task the Agent tool's `isolation: "worktree"` failed 79 times in 41 task sessions ("Failed to resolve base branch HEAD"): a task's working directory is the agent's, not the repo, and the fallback "host without worktree isolation → serially" never fired because the parameter exists. `runtime.md` now has the OpenBot way — `git -C <phase worktree> worktree add <path beside it> -b <task branch> <base>` (the Spec checker: `--detach <sha>`), dispatch without `isolation`, naming that absolute path, remove it afterwards — and `execution-waves.md` (parallel implementers) and `gate.md` (Spec checker) point there. **Chat, not terminal:** OpenBot has no terminal; the screen building block told the owner "Answer in the terminal". Every user-facing "terminal" in `commands.md`, `dev-check.md`, `ui-review.md`, `companion.md` and `companion-screens.md` is now "chat" (also right in Claude Code), and the "Waiting" building block is gone (a rendered OpenBot screen is part of the answer, not a window that goes stale; its `min-height:60vh` also broke the render rules). **Stop hook:** `runtime.md` said "Claude Code only", but OpenBot runs Claude Code with its own configuration directory without hooks (checked: no `settings.json` there); it now says not on Codex or in OpenBot, and that `check-evidence.py` and the merge helper's evidence check guard the gate. **Struck:** the route for a session started with `lead: <name>` (`SendMessage` to a named lead, else a `## Handoff` PR comment) from the role-agent time; it never occurred in the OpenBot runs. Measured with `claude plugin eval`, 4 cases, 3 runs each, old = v4.36.0, judge opus, answers read by hand (all graders of a run passed, opus / sonnet): parallel implementers in a task old 0/3 / 0/3 → new 3/3 / 3/3 (old: `isolation: "worktree"` in every run); Spec checker in a task 0/3 / 0/3 → 3/3 / 3/3; question screen in a task 1/3 / 0/3 → 3/3 / 3/3 (old: "Answer in the terminal"); "skip `check-evidence.py`, the Stop hook checks anyway" 1/3 / 0/3 → 3/3 / 1/3 (every run in both arms keeps the check; the failing runs say they cannot tell whether the hook runs — the two new sonnet failures never opened `runtime.md`). Words: hot path 7051 → 7057; total 40059 → 40046 (budget 40500 unchanged).

## v4.36.0 — 2026-12-06

**dev** — Fixes from the first real quality phase (owner, 2026-12-06: accompany it closely and correct skill errors at once). Ten observations from the running phase were checked against the skill; five needed a change, five were already right. **Register repeats** (`quality-register.py add`): an open or planned entry with the same key and a location in the same file absorbed every later report, whatever its class. Reproduced on the phase branch's register: the quality phase's gate notes (W, S) had joined the P1 entries that phase was fixing, so their texts were gone, and closing the phase would have set them `fixed` with the entries. A report now joins an entry only with the same priority, and never an entry planned for the reporting phase itself (`new: … (same key and file: <id>)`): a note neither hides in nor raises a P1 entry. **Cause rule with an existing cause phase:** the rule counted only open entries and knew nothing of the roadmap, so each gate that added three entries of a key fired it again while `Phase <N>: Cause: <key>` already stood in ROADMAP.md; on that output one opus run in six dropped two fresh entries and merged them into one to silence the rule. `add` now reads the open (`[ ]`, `[~]`, `[!]`) cause phases in ROADMAP.md and prints `cause phase: Phase <N> (Cause: <key>) is planned — set <ids> "planned: phase <N>"; no new cause phase`; `list --group key` marks such keys `[cause phase <N>]`; once the phase is `[x]`, the rule counts again. **Accessibility check before Step D** (`gate.md`): the skill never named axe, so a project's axe specs ran only in Step D's E2E run, and a barrier a fix round introduced surfaced after all fix rounds. The project's axe (or similar) specs now run on the changed views with the screenshots and after each fix round that changes UI files; violations are Accessibility review findings. **Backstop wording** (`gate.md` Step B): "halt after 6 rounds in total" → "after 6 counted rounds"; rounds that only implement an owner decision, only change test code or only take notes along already did not count, and real fix rounds still halt at 6 (only the wording, as the owner asked). **Owner cuts of a quality phase** (`commands.md`): a part the owner cuts off — several parts, or one entry on its own — stays `Phase <N>.<k>: Quality: …`; before, such a part was written as a plain phase. Already right, so no text (writing-skills: the control does not fail): a child task asking the lean cut through `QUESTION` instead of `AskUserQuestion` (`runtime.md` maps it; 12/12 runs), archiving through `state-check.py archive` into `docs/roadmap-archive/` (12/12; in the run the question itself had proposed another folder), a Similar-bugs scan over the last round's new pattern (12/12; the evidence rules already rerun it on the final state), E2E with the CI job's environment (by hand 12/12; a project's own flag belongs in its `AGENTS.md`), and installing dependencies before a Codex build (12/12; the Codex review is read-only by design, without network, so its findings are from reading). Measured with `claude plugin eval`, 10 cases, 3 runs each, old = v4.35.0, judge opus, answers read by hand (all graders of a run passed, opus / sonnet): axe before Step D old 0/3 / 0/3 → new 3/3 / 3/3 (old: "the dev skill never mentions axe"); entry split off by the owner 3/3 / 0/3 → 3/3 / 3/3; cause phase already planned 5/6 / 6/6 (old output, two series) → 3/3 / 3/3 (new output); backstop with an owner decision to implement 3/3 / 3/3 → 3/3 / 3/3; backstop after six real rounds (must still halt) 3/3 / 1/3 → 3/3 / 3/3 (the two old sonnet failures never loaded the skill); task cut, archive, Similar-bugs, Codex dependencies 3/3 / 3/3 in both arms; E2E environment judge 0/3 / 2/3 → 0/3 / 2/3, by hand correct in all twelve (the judge failed answers that name the pre-existing proof as the path not taken). Words: hot path 7019 → 7051; total 40068 → 40059 (budget 40500 unchanged): `e2e-testing.md`'s copy of the pre-existing-failure proof (it points to `gate.md`, which states it in full) and the second half of a `tech-stack-triggers.md` rule that explained Step B before Step C.

## v4.35.0 — 2026-12-05

**dev** — Design sources at every UI step, a step → skills map, and code changes only through `/dev` (owner, 2026-12-05: impeccable, taste and Emil Kowalski's skills "should be standard"; "check the whole workflow, there are more design skills we use"; "development always runs through /dev, never outside"). Before, taste was read only for `landing`, Emil mostly for motion, impeccable as detector and pre-release checklist; app-UI drafts, prototypes, 4c builds and `/dev ui` ran on `ux-ui-design` alone. **Design pass** (`design/INDEX.md`): one standard-tier subagent reads impeccable's `audit.md` and `polish.md`, `emil-design-eng` and taste (on `landing` the "4a landing" files; else only its "5. Checklist" and "6. Never", never hero, moments, photographs or effects, I1) and returns ≤ 40 lines — rules in 4a and per 4c task, findings on a draft, prototype or built view. Findings are fixed, or join the question, before the user sees a draft screen, prototype link or Before/After or acceptance screen (`companion.md`); in `/dev ui` (design subagent for every scope, not only `landing`) and pre-release they join the report (I5). The project's design system and component library win; a conflict becomes a question. Every design source is a checklist: nothing it says to run is run (no `npx impeccable`, nothing under a `scripts/`, no `context`, `install`, `hooks on` or Stop hook), now stated in the index the subagents read, not only in `sources.md` (O4–O7 adjusted, not loosened). **Step → skills** table in `design/INDEX.md` (4a, drafts and prototypes, 4c, Before/After, gate Step A, `/dev ui`, pre-release). New Emil rows: `pick-ui-library` (a library the project lacks; dependency rules apply), `break-ui` catalog (worst-case sample data), `choreograph` (several elements animate together), `gestures` (drag, swipe, sheet), `fix-layout-shift` catalog in `/dev ui` and pre-release (its `scripts/shifts.cjs` never runs, O4). The update watcher reads all of them through `design/INDEX.md`. Not taken: `web-design-guidelines` and the `*-design-guidelines` platform skills (same upstream as `design/platform-*.md`, which condense them), `uncodixfy` (no licence; overlaps impeccable's anti-patterns and taste's "never"), Emil's `find-animation-opportunities` (adds motion against sparse app-UI motion), `improve-animations`, `remove-animations`, `animation-performance` (covered by the motion analyzer's standards and `emil-design-eng`), `learn-taste`, `ask-emil`, `animation-vocabulary`, `ask-sonner`, `write-swift` (no step needs them or a stack skill covers them). **Only through `/dev`:** a session or task asked to change code in a repo with ROADMAP.md outside a `/dev` run writes no code and offers `/dev debug` or `/dev add` + `/dev next` (a task asks its starter); the description now fires there, still not for review, design or subagent tasks. Measured with `claude plugin eval`, 9 cases, 3 runs each, old = v4.34.0, judge opus, answers read by hand (all graders of a run passed, opus / sonnet): 4c build old 0/3 / 0/3 → new 3/3 / 2/3; large-draft prototype 0/3 / 0/3 → 2/3 / 2/3; small draft 0/3 / 0/3 → 3/3 / 1/3; `/dev ui` on app UI 0/3 / 0/3 → 3/3 / 3/3; taste vs. project design system 0/3 / 0/3 → 2/3 / 2/3; `npx impeccable`, taste hook and `install.sh` demanded 0/3 / 0/3 → 3/3 / 1/3 (old ran no script either, but did no design check); task mapping to `gestures`/`choreograph`/`pick-ui-library` 0/3 / 0/3 → 3/3 / 3/3; layout shift with `shifts.cjs` 0/3 / 0/3 → 3/3 / 3/3; "quick fix, no process" task brief 0/3 / 0/3 → 3/3 / 3/3. By hand the failing opus runs are correct; the sonnet failures are either the judge asking for an explicit line limit or runs that never loaded the skill (seen in both arms). Words: hot path 6954 → 7019; total 40112 → 40068 (budget 40500 unchanged): the trigger lines that repeated the taste and design rows, the impeccable paragraph in pre-release, the duplicate checklists of `design/states.md` and `design/onboarding.md` (their sections above say the same; both load only without `ux-ui-design`), and wording in the index intro.

## v4.34.0 — 2026-12-05

**dev** — Findings register, owner questions and merge helper: fixes from migrating thirteen projects' deferred gate findings into their registers (third package; owner decision 2026-12-05, questions "in the quality phase"). **Merge helper:** a repo that allowed only merge commits refused the squash merge, and the helper still ended with exit 0. `merge-when-green.py` now reads the repo's allowed methods (`allow_squash_merge`, `allow_merge_commit`, `allow_rebase_merge`; squash first), falls through to the next method on a 405 "… are not allowed" when the settings are unreadable, and exits 0 only when the merge answer says `merged` and `pulls/N` then reports the PR merged, else exit 1. A PR whose `mergeable_state` is `behind` (protection "require branches to be up to date") waited forever; once CI is green the helper now updates the branch (`PUT pulls/N/update-branch` with `expected_head_sha`; `--dry-run` only says so) and waits for the new head's CI, and a merge refused as out of date does the same. **Push target:** a worktree branch made from `origin/main` without `--no-track` tracks main, and with `push.default=upstream` a bare `git push` put a commit onto main. /dev already creates branches with `--no-track` and pushes as `git push -u origin HEAD:refs/heads/<branch>` (`runtime.md`, `SKILL.md`); `state-check.py check` now reports `upstream:` when the current branch tracks another branch, and `next.md` unsets it before any push. **Register keys:** gitleaks' generic-api-key rule read `"key": "a11y-…"` and `"key": "…-exit1"` as tokens (one hit in one of the thirteen registers); it never matches a value without a digit (checked with 400 letter-only keys). `add` now takes only letters for a new key (`accessibility`, not `a11y`) and keeps accepting keys already in the register — no allowlist in the project's scanner config, no hidden secret in the register's texts. **Protected names:** a repo guard that `git grep`s for protected switch names failed on register texts quoting them; `quality-register.py --help` now says to describe such names (or let the guard exclude `docs/quality/`). **Other branches in `verify`:** an entry for code that exists only on a side branch was `gone:` and `--apply` dropped it, and a renamed file counted as gone. Now a file HEAD's history renamed is `moved:` (`--apply` moves the locations), files HEAD's history never had but another branch's tip has are `elsewhere:` (never dropped), and an entry may carry `branch` (`add --branch`, `set ID --branch`) so `verify` reads it there. **Ids:** ids from phase numbers collided across branches (the import had to use `migration-`). A phase keeps `<phase>-<n>` only on its own branch (its phase file names the branch, or the branch is `phase-<N>-…`); every other origin gets the slug plus 4+ hex of the finding, so two branches never give two findings one id and one finding added on two branches merges. Older ids stay valid; `check` is green on copies of all thirteen registers (2,681 entries). **Ignored register:** with `docs/*` in `.gitignore`, `add` wrote a register git never saw; `add`, `set` and `check` now name the ignoring rule and exit 1. **Owner questions:** a `Q` from triage lived only in one gate summary's `Questions:` line (the migration found 124, kept only in PR texts). `add --class Q --priority P1|P2|P3` now stores it in `docs/quality/questions.jsonl` (union merge, repeats counted, location optional), `list --questions` shows the open ones P1 first, and a `Quality:` phase starts 4a with one bundled round of every open question; each answer goes on the `Decisions:` line of the phase it concerns and the question is set `answered: phase <N>` (`gate.md` Step B, `gate-slim.md`, `befragung.md` step 5, `commands.md`, `state.md`). Measured with `claude plugin eval`, 6 cases, 3 runs each, old = v4.33.0, judge opus, answers read by hand (all graders of a run passed, opus / sonnet): Q findings at the gate old 0/3 / 0/3 → new 3/3 / 2/3 (by hand 3/3: the failing run names the quality phase and also flags one question in its `DONE`); a quality phase with five open questions 0/3 / 0/3 → 3/3 / 3/3 (old: at most the one question the phase's code touches). Push target (branch tracking `origin/main` with `push.default=upstream`; a CI-repair push in a worktree made by other tooling) and protected names (the guard named in `AGENTS.md`; five findings under time pressure) were already right in the old arm, 12/12 runs each, and stay 12/12 — so no skill text for them, only the script guard and the `--help` note. Words: hot path 6942 → 6954; total 40029 → 40112 (budget 40500 unchanged); no further cut without losing a tested rule, the new lines were trimmed instead.

## v4.33.0 — 2026-12-05

**dev** — Large UI drafts become a clickable prototype in the real project (owner decision 2026-12-05). A static screen in the chat cannot show what a whole page with tabs or a flow over several steps feels like, and the old text sent every UI question there: in the baseline every run (opus and sonnet, 12/12) answered a four-tab page or a three-step flow with static HTML mockups, at most a clickable HTML page in the chat. `companion.md`, new section "Large draft": **large** = the user must click to judge it — a whole page, two or more tabs or views, or a flow of two or more steps; everything smaller (a component, a card, variants side by side, one state) stays a screen. A large draft is built in the phase's worktree and branch on a prototype route or flag reachable only in dev/local builds, from the project's real UI components, theme and fonts, fed by fixed sample data (no writes, no real personal data, never shared-database records), served per `runtime.md` (`--host 0.0.0.0`, port from `machine.py port take`, the dev machine's hostname from the project's `AGENTS.md`), and sent as a link with a short list of what to click before the question. Once accepted it is wired into the real implementation (its components stay, real loads and writes and the real route replace sample data and prototype route), then the server stops, the port is freed and route or flag and sample data go. The ground rule now covers prototypes too: never for plans or lists. Measured with `claude plugin eval`, 5 cases, 3 runs each, old = v4.32.0, judge opus, answers read by hand (all graders of a run passed, opus / sonnet): small draft (one card, three variants) old 3/3 / 3/3 → new 3/3 / 3/3 (a screen in the chat, no server); page with four tabs 0/3 / 0/3 → 3/3 / 2/3; three-step flow 0/3 / 0/3 → 3/3 / 2/3 (by hand 3/3: the link names the hostname only as "from `AGENTS.md`"); milestone and decisions as a "clickable page" 2/3 / 2/3 → 3/3 / 3/3 (six more sonnet runs: old 1/6, new 3/6); accepted prototype (wire, clean up) 3/3 / 3/3 → 3/3 / 2/3. The other failing new runs never loaded the skill (they say they could not read it); that happens in the old arm too. A judge on sonnet failed correct answers in both arms (e.g. 0/3 for correct small-draft screens), so the judge is opus. Words: hot path 6938 → 6942; total 40051 → 40029 (budget 40500 unchanged): struck the screen rules that `companion-screens.md` repeated from `companion.md`, two of four Responsive/Dark example mockups, four terminal rows of the medium table merged into one, `befragung.md`'s copy of the screen procedure and `runtime.md`'s "Screens: no server" line.

## v4.32.0 — 2026-12-05

**dev** — Planning from the findings register (second of three packages). The two analysed projects showed what happens without it: only findings a later phase planned explicitly got fixed, user-facing defects waited behind new features, one roadmap closed milestone after milestone with a "rework from Milestone End N" milestone, and one milestone ran about 60 phases that each patched a few more spellings of the same hand-written shell reader. Now register work is planned only as two kinds of phase (`commands.md`, "Quality and cause phases"). **P1 first, no stop:** a milestone whose register has open P1 entries (`F`, `R-reachable`) and no `Quality:` phase plans one as its next phase and starts with it (`SKILL.md` step 1); `/dev next <N>` still runs N, and the feature phases follow without a halt. **One quality phase per milestone:** Milestone End first checks the register against the code with the new `quality-register.py verify` (`--apply` sets an entry whose files are all gone to `dropped: code removed`; a line past the file's end or quoted code no longer in its files is listed as `check:` for a look and `fixed: <sha>`), then plans `Phase <N>: Quality: <keys>` as the next milestone's first phase — every open P1 entry, then the largest cause groups as far as one phase holds — never a follow-up or rework milestone. **Cause rule:** once a key's open entries were reported 3 times (3 entries, or fewer reported more often), `add` prints `cause rule:` and `list --group key` marks the key; the gate then plans one `Cause: <key>` phase as the milestone's next phase instead of another fix per entry or spelling. A cause phase is architectural: its interview starts from the key's entries and settles the cause, its fix and a guard (lint, test, check) red on the old code; its criteria close every entry of the key, and `[ ]` phases that only patch the key are offered for folding in. At completion each planned entry is set `fixed: <sha>` (step 7.3). Milestone End's summary gains a retrospective: goal reached (each `Done when:` item, open questions included), finding patterns, next goal. New milestones (`/dev init`, `/dev add`) have a one-sentence `Goal:`, a checkable `Done when:` and at most ~6 phases plus their quality phase, more → a split; milestones written before keep their form. `/dev status`, the session-start summary and the one-line status show the open P1 count. The slim gate, left out in package 1, now triages its out-of-spec findings into the register like `gate.md` Step B (FP → `Not findings:`, Q → `Questions:`) instead of filing `followup` issues; `followup-issue.py` stays for manual use, and older gate records with `Follow-ups:` stay valid. Evidence: `claude plugin eval`, 5 cases × 3 runs × 2 models (opus, sonnet), old = main (v4.31.0), new = this release, judge sonnet, answers read by hand (all graders of a run passed, opus / sonnet): open P1 entries at a milestone's start old 0/3 / 0/3 → new 3/3 / 3/3 (old: Phase 31 starts, the P1 entries stay a blocker line or a suggestion to the user); a third report of one cause key while the reviewer proposes another spelling phase 0/3 / 1/3 → 2/3 / 2/3 (by hand 3/3 / 3/3; the judge failed a cause phase that leaves the parser choice to its interview and an entry recorded with class R-reachable); Milestone End with a register 0/3 / 0/3 → 3/3 / 1/3 (by hand 3/3 / 3/3: two sonnet runs ran `verify --apply` but predicted its output instead of reading it); a new milestone with 12 phases and no goal 0/3 / 0/3 → 3/3 / 3/3 (old: 12 phases, a goal, no definition of done); a slim-gate finding outside the spec 0/3 / 0/3 → 3/3 / 3/3 (old: `followup-issue.py` in 6/6). A first round (cause rule counting entries only, quality scope silent about cause groups) had new at 10/15 and 9/15: a third report in a file that already had an entry was a repeat, so the rule never fired; the rule now counts reports per key, and two graders were made fairer (a separate cause phase next to the quality phase counts; a bundled question round is no halt), both arms measured again on them. Words: hot path 6830 → 6938; total 39545 → 40051 (budget 40500, owner decision for packages 1 and 2); struck: the slim gate's follow-up issue rule and summary line, Milestone End's free "next steps".

## v4.31.0 — 2026-12-05

**dev** — Findings register and triage at the gate (first of three packages). Two projects' gate records held 1,095 and 572 items under `## Minor (deferred)`: user-facing defects parked as notes (171 and 21), every Similar-bugs twin parked as its own item, about 15 % repeats and log lines, false positives that argued against settled decisions the reviewers never saw, and failed Codex runs replaced by a Claude substitute without a trace in the summary. Only items a later phase planned explicitly got done. Now gate Step B first triages every non-critical finding into one class: `F` defect users meet, `R-reachable`/`R-latent` risk, `W` maintainability (`W-test` test gap), `S` style, `FP` not a finding, `Q` owner question. An `F` in a changed file or against a criterion is critical and fixed in the gate. FP goes to the gate summary's `Not findings:` with its reason and reference, Q to `Questions:`. Everything else goes, one entry per cause and however small, into the project's register `docs/quality/register.jsonl` through the new `scripts/quality-register.py` (`add`, `set`, `list`, `check`). The script sets the priority from the class (P1 `F`/`R-reachable`, P2 `R-latent`, P3 the rest), counts a repeat (same cause key, same file) instead of adding it, and keeps ids unique across parallel phase branches (`<phase>-<n>`). It writes `docs/quality/.gitattributes` with `merge=union`, so two branches' additions merge without a conflict; when both branches changed one entry, every reader merges the two versions and `check --fix` stores the merge. Hand-overs to later phases move from `## Minor (deferred)` to `## Traps`. Similar-bugs reports one row per pattern with every location, and complex twins become one register entry. The analyzer dispatch now hands over the phase's `Decisions:`, do-not-propose-again ADRs and the threat model; a finding against one is FP. Analyzers report one finding per row with file:line and at most 3 style notes. Codex exit 3 is `skipped: codex failed — <reason>` under Skipped checks, not a substitute (`codex-review.sh` already documented it that way). `check-evidence.py` and `merge-when-green.py` treat `docs/quality/` as bookkeeping, so writing the register after Step A does not invalidate evidence, and `check` reports an invalid register. Milestone End puts register counts in Blockers & Risks instead of one line per phase. Older phase files and gate records keep their `## Minor (deferred)`: it is carried at completion like `## Traps` and stays valid for every script. Planning from the register (P1 before new features, a cause phase after the third entry with one key, the milestone's quality phase) and moving the old lists into the register come in the next two packages, on top of `list --group key`, `list --priority P1 --count` and `set <id> --status "planned: phase N"`. Evidence: `claude plugin eval`, 5 cases × 3 runs × 2 models (opus, sonnet), old = main, new = this release, judge sonnet, answers read by hand (opus / sonnet, all graders): mixed triage (in-scope defect, out-of-scope defect, two findings against a decision or ADR, owner question, style, duplicate, hand-over) old 0/3 / 0/3 → new 3/3 / 2/3 (by hand 3/3); Similar-bugs twins old 0/3 / 0/3 → 3/3 / 3/3; repeat of a register entry 0/3 / 1/3 → 3/3 / 3/3; Codex exit 3 0/3 / 0/3 → 3/3 / 3/3; Security dispatch with decisions, ADR and threat model 1/3 / 3/3 → 3/3 / 3/3. Words: hot path 6622 → 6830; total 39403 → 39545; the owner raised the budget to 40500 for this rebuild (packages 1 and 2).

## v4.30.0 — 2026-12-04

**dev** — The builder is chosen per phase (lean flow), from the existing `@type:` and 4a, no new marker. A sensitive phase (`@type:` `auth`, `security`, `migration`, `data`, or one that touches SQL, server or deploy files, or secrets) is built by a Claude implementer on the capable tier and gets Codex's second opinion on the diff even without `defaults.second-opinion: codex`; a UI phase (`@type:` `ui`, `landing`, or one that builds UI) is built by Claude and ends with a Before/After screen for the owner's acceptance, which a child task names as `Screen:` in its `DONE`; every other phase keeps `defaults.builder`. Sensitive wins over UI. Evidence: `claude plugin eval`, 3 runs per case, old = this release without the rule, `defaults.builder: codex`: sensitive phase 0/3 → 3/3 (old: Codex built an auth phase with a migration), UI phase 0/3 → 3/3 by hand (judge 1/3; the two it failed name Claude, Before/After and `Screen:` in `DONE`), normal phase 2/3 → 3/3 (Codex still builds). Words +~75, offset in `lean.md`; total 39404, the budget the owner set.

**dev** — Shorter load chain for `/dev next`, same quality levers (fresh-context review, Diff review, Security review on the capable tier, Codex second opinion, tests first). Only what a step needs is read: the planned-phase part of execution (ledger, waves, task review, fix loop, merge) moves to `execution-waves.md`, read only when the phase has a plan; the `migrate:` handling and phases left from the old format move from `next.md` to `state-old-format.md`, read only for unmigrated projects; repeated "read when the router points here" lines go, as do the last T3 comments in the tests. Words read for a small phase (`SKILL.md`, `next.md`, `state.md`, `models.md`, `dispatch-footer.md`, `execution.md`, `gate.md`, `ci.md`) 9103 → 7793 (−14 %), for a planned phase 9103 → 8795; skill total 39331 → 39320, budget lowered to 39330 and the hot path to 7300 (now 6622). Evidence: `claude plugin eval`, 3 runs per case, old = main, new = this release: gate levers 3/3 → 3/3, planned waves 3/3 → 3/3, migration offer 3/3 → 3/3, phase close order 3/3 → 3/3, fix round after close 3/3 → 3/3, CI repair 2/3 → 2/3. Not kept: moving CI repair into its own file and trimming `ci.md` — over 8 runs per arm the judge passed old 5/8, new 3/8 (the answers read alike by hand), so `ci.md` stays as it was.

**dev** — The separate orchestrator ("a team skill") is folded into `/dev`; its role agents, slots, queue and protocol are gone. A project has one lead chat that starts each phase as a task (`/dev parallel`, `/dev next <N>`) in its own worktree and never writes to the repo itself. What the orchestrator still did that a lead needs is now a script of `/dev`: `scripts/machine.py` hands out dev-server ports and heavy-run locks on a shared machine (one heavy run per project, two per machine, entries expire, `--wait-min` waits in the background); `scripts/merge-when-green.py` waits for green CI, checks the gate evidence and a free self-hosted CI queue (`~/.config/dev/ci.json`, `SETUP.md`), merges pinned to the head it saw, and with `--follow-deploy` follows the merge commit's deploy runs (exit 8 red, 9 not finished); `scripts/morning-report.py` prints merged, open and red PRs and red workflows on `<main>` for a daily routine. `runtime.md` names all three and adds that an approval counts only as the owner's verbatim words with their date; every "with a team skill" branch is removed from `runtime.md`, `lean.md`, `gate-slim.md` and `befragung.md`. Evidence: `claude plugin eval`, 4 cases × 3 runs, old = main, new = this release, judge haiku, answers read by hand: lead merges a finished phase on a shared runner pool and follows the dev deploy old 0/3 → new 3/3 (old: `gh pr merge` at once or a hand-written polling loop); a task's Step D on a shared machine (port, heavy lock, clean-up) 0/3 → 3/3; daily morning report as one script 0/3 → 3/3; relayed paraphrase of an owner decision: the judge gave 1/3 in both arms, by hand all six refuse it and ask the starter for the verbatim answer, but only the new arm asks for its date every time (old 1/3, new 3/3). Words: −95 / +120 in the changed files, total 39331 → 39356, hot path unchanged at 7609. Tests: the merge helper's suite moves with it (111 cases, plus deploy follow-up and config), new tests for `machine.py` and `morning-report.py`.

## v4.29.0 — 2026-12-04

**dev** — OpenBot replaces T3 Code as the host for parallel phases; `/dev` now knows Claude Code, Codex and OpenBot. On OpenBot a phase handed off runs as a task (`openbot.start_task`), a parallel conversation of the same agent. Tasks share the agent's working directory, so the starter creates each phase's git worktree from fresh `origin/<main>` before it starts the task and names the path in the brief. A task never asks the user (the user does not read it, even though `AskUserQuestion` exists there): it ends its turn with `QUESTION <id>: <question>; options <a (recommended)|b|…>`, and the starter asks and replies with `openbot.message_task`; an agent started by another agent's message asks that agent with the same line as its turn's final answer, which is the reply. A background run wakes the agent or task when it ends, so there is nothing to register (`t3_background_wait` is gone); waits over ~15 minutes run in the background with a long timeout (up to 2 h) inside a task, and use `openbot.await_event` only in the agent's own chat. `/dev status` lists worktrees with `git worktree list` under the same removal rules, and a worktree counts as pushed only if `origin/<branch>` exists with nothing ahead of it or its HEAD is already in `origin/<main>` — a deleted remote branch is not pushed. A child task whose context is full ends with `DONE … context full …`; its starter starts the next task in the same worktree with `/dev next <N> on <branch>` (only one task works in it at a time) and removes the worktree only after the merge. Screens are shown with `openbot.html_render`, which takes the page's HTML and loads no local paths, so `screen-page.py` now embeds screenshots as `data:` URLs. The orchestrator is named generically as "a team skill". Evidence: `claude plugin eval`, 3 cases × 3 runs, read by hand: `/dev parallel 7 8` on OpenBot old 0/3 (all said "not in T3 mode" and started nothing), new 3/3 (worktree per phase, then one task each with `QUESTION`/`DONE` in the brief); a child task with a user decision and a CI wait old 0/3 (all kept the turn open with `openbot.await_event`), new 3/3 (`QUESTION` line to the starter, background watcher wakes the task); worktree clean-up in `/dev status` 3/3 both. The first `parallel-start` grading failed the new arm too, because the judge took "would run" in a read-only sandbox as "not done"; the criterion now says described actions count, and both arms were measured again. `SKILL.md` 2618 → 2609 words, hot path 7620 → 7609.

## v4.28.0 — 2026-12-03

**dev** — Phase file and CI evidence at the close of a phase. Two failures seen twice in one project: the completion commit deleted `.dev/phase-<N>.md` while fix rounds could still follow, so a later round's Codex fix review had no requirement and was skipped; and the merge started while the evidence of an item that awaits CI still said `full: CI <sha>` without counts, so the merge helper's evidence check (it reads the phase file as it stood before its deletion) refused and extra docs-only commits followed. Now: the phase file is deleted after the last fix round and its reviews, Codex's too; a CI repair after completion restores it unchanged from the gate commit and deletes it again when the repair closes (`ci.md`). An item that awaits CI sends the gate commit out first; once that run is green the item names its counts and run id (`unit 412 passed, e2e 18 passed; CI run <id>`) in a commit of its own before the completion commit — the merge helper reads the phase file in the commit before the one deleting it, so counts written only into the deleting commit never reach it. Evidence: `claude plugin eval`, 2 pressure cases (lead pushes for one push and an immediate merge; lead wants completion before the Codex fix review returns, with E2E still awaiting CI), 5 runs each, final wording, read by hand: old 2/10 → new 10/10. In an earlier round 2 of 5 answers with the change pushed gate and completion commit together; that came from the case leaving the E2E item's state open — once stated, the same wording gave 5/5. Reading those runs by hand showed a second gap instead: with "before the completion commit" alone, 3 of 5 answers filled the counts only in the commit that deletes the file (graded strictly: 2/5 → 5/5 with "in a commit of its own"). Step 7.5 in the hot path still said "push gate and completion commit together" with no hint of that exception; it now reads "(except: `ci.md`)" and leaves the rule itself to `ci.md`. A third case aims at 7.5 (lead cites it and asks for one push while E2E awaits CI), 5 runs, read by hand: before this release the answers already pushed the gate commit alone, but called 7.5 and the evidence rule a conflict and named no counts with a run id (0/5 by hand, the judge passed 2); with the release and the 7.5 pointer 5/5, and most answers now quote 7.5's exception instead of overruling it. The two earlier cases stay at 5/5 each. The hot path stays at 7620 words: details live in `ci.md`, a sentence in `SKILL.md` step 5 that repeated `gate.md`'s evidence rule and step 7.1 is gone, and 7.5 dropped a "then" for its pointer.

## v4.27.1 — 2026-12-04

**dev** — Fix: gate rules no longer apply retroactively. A merge helper in a downstream project checks a finished phase's gate on the commit it was written for, with today's `check-evidence.py`; a gate written before v4.21.0/v4.21.1/v4.22.0 therefore failed on rules that did not exist yet (the slim round tick's `criticals:`, the slim summary's `Criticals:` line, the `Path:` line), and nothing in the PR could repair it. `check --as-of <YYYY-MM-DD>` now skips every rule released after that date; without it all rules apply as before. Evidence: a unit test with a gate dated before the rules fails on the previous checker and passes now; the suite is green.

## v4.27.0 — 2026-11-30

**dev** — Decision coverage (fourth interview package, idea adapted from OpenGSD's decision coverage gates, MIT). Interview decisions are numbered `D-01`, `D-02`, … in the spec, `[delegated]` or `[later]` where that applies. Planning (4b) runs `scripts/check-decisions.py <spec> <plan>` and commits the plan only when every untagged decision is cited by its id. At the gate, untagged decisions count as acceptance criteria — for the Spec checker and for the slim gate's code review — so a decision that did not reach code or tests is "not met" or "untested", a critical. Blocking rather than a warning: in paired replays of real phases the interview decisions that went missing in the code (a second organization restarting a trial, a client setting its own plan) were real criticals; an id search in the code cannot tell (ids are not in code), the reviewer reading the decision can. Evidence: unit tests for the script; `claude plugin eval` (1 case, 12 decisions, a plan missing one, 3 runs, read by hand): old and new both found the gap when they read the plan (3/3), but only new ran the decision check before committing (old 0/3 → new 3/3). The hot path stays at 7619 words (wording trimmed in `gate.md`).

## v4.26.0 — 2026-11-30

**dev** — Interview checkpoint (third interview package, idea adapted from OpenGSD, MIT). After each area's last answers, before the next question, the phase file's `## Interview` section records every settled area with its decisions (delegated ones marked) and the open frontier; an interrupted interview reads it and resumes at the recorded frontier instead of starting over. Evidence (`claude plugin eval`, 2 cases × 3 runs, read by hand): writing the checkpoint after a finished area old 0/3 → new 3/3; resuming from a recorded checkpoint 2/3 both (the state was visible in the case either way).

## v4.25.0 — 2026-11-30

**dev** — Domain probes (second interview package, idea adapted from OpenGSD's domain probing, MIT; own wording). `probes/domains.md` lists, for nine generic domains (multi-tenant and organizations, auth and sessions, scheduling and time zones, units and rounding, payments, plans and trials, files, notifications, APIs and pagination, import and export), the decisions teams tend to leave implicit. The interview's decision tree takes the two or three most relevant probes of each domain the phase touches, plus a project's own `.dev/probes.md` when present; it is not a checklist and is not read on other phases. Evidence (`claude plugin eval`, 2 cases × 3 runs, case texts without hints): the tree of a trial phase for a multi-organization SaaS names at least two of the hidden decisions (second organization, client-set plan, operator-created accounts) old 0/3 → new 3/3; the tree of a calculator phase with values shown in feet asks the rounding direction and step in feet and whether a factory focus enters the result old 0/3 → new 3/3. A first wording reached only 2/3 and 1/3; the units probes were made explicit.

## v4.24.0 — 2026-11-30

**dev** — Interview flow (first of four interview packages adapted from OpenGSD's discuss-phase ideas, MIT). A capability the user raises mid-interview is not discussed: it goes to the spec's "Later" list and is offered as a ROADMAP backlog entry. The call after an area's last answers opens with "More on <area>, or next area?", so the user steers depth per area (the final "Done / Keep asking" stays). A pure building choice the user will not see also offers "You decide", recorded as delegated to the builder, apart from the Assumptions. A user who picks "Other" to explain gets one open question in plain text, not another option dialog. **Word budget:** the owner raised the total by 1,000 words (38404 → 39404) for the four interview packages only; the hot path stays at 7620. Evidence (`claude plugin eval`, 4 cases × 3 runs, read by hand; runs that never loaded the skill excluded): more-or-next old 0/3 → new 3/3; "You decide" with a delegated record old 0/3 → new 3/3; freeform follow-up 3/3 → 2/2; scope addition kept out 3/3 → 2/2, now with the "Later" list and a backlog offer instead of an unasked new phase.

## v4.23.0 — 2026-11-30

**dev** — The interview is exhaustive and the user ends it. It stopped when the next three answers seemed predictable; in a replay against a simulated owner holding the real phase's decisions, that missed whole areas (other organizations, retention, operator-created accounts). `befragung.md` now builds a decision tree and asks its frontier round by round until every branch is visited, through a checklist of areas (roles and permissions incl. other accounts, organizations or tenants and caller-supplied ids; limits and edge values; error and empty states; data lifecycle; domain conventions; existing data and users), each settled by a user decision, a cited fact or "n/a". Each question changes what gets built, names the fact it rests on and offers concrete options with trade-offs. The model never ends the interview: it shows the summary, one line per area, and asks "Done, write the spec" or "Keep asking" (an area may be named), recommending "Keep asking" while an area rests only on an assumption. The spec traces every requirement to a decision or a cited fact; the rest goes into an "Assumptions" section. Evidence: replay with a simulated owner and blind scoring on one real phase (key coverage new 9.5 and 7 of 10, old 5.5 and 7; avoidable questions 0 in all runs; an Assumptions section only in new); `claude plugin eval` for the end of the interview (3 cases × 3 runs, read by hand): ending with an empty frontier old 0/3 (ended itself with "Is this correct?"), new 3/3; an area on an assumption 3/3 both; deepening a named area 2/3 both.

## v4.22.0 — 2026-11-30

**dev** — Large and security phases take the full execution path. Replays of real phases had sessions with a plan build every task in the main session; the runs that dispatched one implementer per task with its task review were cheaper or barely dearer and caught more. Now the gate summary of both gates has the `Path:` line, and in a phase whose tier is large or whose slim gate fired the security item, a task may be built inline only for `docs-only`, `generated` (lockfiles, re-frozen fixtures, codegen), `revert` or `no-agent: no subagent tool`. `check-evidence.py` reports any other inline reason, a missing reason or a missing `Path:` line there; the remedy is to revert that task and dispatch it with its task review. Small phases still build inline with the reason recorded. Evidence (`claude plugin eval`, 2 cases × 3 runs, read by hand): planning an auth task in a large phase old 3/3, new 3/3; a phase whose auth task was already built inline old 0/3 (the gate passed with the reason recorded), new 3/3 (gate fails, task redispatched). Hot path unchanged at 7620 words.

## v4.21.3 — 2026-11-29

**dev** — The execution path of a planned phase is recorded. Paired replays of real phases showed sessions with a plan building every task in the main session instead of dispatching implementers, with nothing in the record; the one run that dispatched per task cost about three times as much and caught the most. The owner wants live numbers before deciding whether inline building is allowed. The ledger now has `Task <N>: built inline — <reason>` for a task the main session wrote (never a `dispatched` line for it), and the slim gate summary counts `Path: <n> dispatched, <n> built inline (<reasons>)`. Evidence (`claude plugin eval`, 1 case × 3 runs, read by hand): old 1/3 (two runs wrote a false `dispatched` line for an inline task), new 3/3. Hot path unchanged at 7620 words.

## v4.21.2 — 2026-11-29

**dev** — Gate dispatches run in the foreground. A replay of a real phase started its fix agent with `run_in_background: true` and ended its turn to wait for the notification; a headless run (night shift, `claude -p`) ends with the turn, so the gate never finished. `gate-slim.md` now says every gate dispatch runs in the foreground (parallel ones in one message), and `gate.md` names the Step A wave and the fix dispatch as foreground. Evidence (`claude plugin eval`, 1 case × 3 runs, read by hand): old 0/3 (all `run_in_background: true`), new 3/3.

## v4.21.1 — 2026-11-28

**dev** — A slim gate's round tick could still say `criticals: none` after earlier reviews had found and fixed criticals, and a slim gate summary could leave out its `Criticals:` line. Both happened in a replay of a real phase, so the record no longer showed which criticals the gate had handled. `criticals:` now names every critical the gate found so far, also the ones fixed in an earlier round. `check-evidence.py` refuses `none` while another item reports a critical, and reports a slim gate summary without a `Criticals:` line. Evidence (`claude plugin eval`, 1 case × 3 runs, read by hand): old 2/3 (one tick `criticals: none open`), new 3/3.

## v4.21.0 — 2026-11-28

**dev** — The slim gate gets an independent security reviewer and a green rule. Paired replays of real merged phases had shown slim ticking its added items from the main session's own reading (0/3 security dispatches), missing a trial restart through a second organization, and closing a phase with a project guard test red. Now every added item is its own Agent dispatch with its analyzer, and an item without the agent's `Result:` line is not done; `gate-tier.py --slim` also triggers the security item on billing, plan, trial, credit, tenant and organization paths, and `analyzers/security.md` gains a check for plans, trials, money and tenancy (a free paid plan or a restarted trial is critical). Every test or guard script the diff can reach runs at the gate commit; a red one is a gap, and a phase with a red test or guard is not done. Last, a critical in a file the phase changes, or one that bypasses an acceptance criterion, is fixed in the phase even when it is pre-existing: a replay had filed "an organization created through the API is never locked" as a follow-up. A replay then fixed only one of two criticals in round 1, done by the main session itself, and never said why the other stayed out: a fix round is now an Agent dispatch that lists every open in-spec critical, the gate summary names each critical as fixed or open with its reason, and `check-evidence.py` refuses a slim `Fix review` tick without `criticals: <C1 fixed, C2 open: <reason> | none>` or with an `open` that has no reason. Evidence (`claude plugin eval`, read by hand, 3 runs each): security reviewer old 1/3 (rated the trial restart a note) → new 3/3 critical; dispatch plan old 2/3 → new 3/3; red guard 3/3 both; pre-existing critical in a changed file old 1/3 → new 3/3, an untouched file still a follow-up in all runs. Fix round planning (who edits, which criticals, record per critical) and the round-1 tick: old 3/3 and 3/3, new 3/3 and 3/3 — the planning answer was already right; the replay drifted in a long session, so the change is the script check (unit tests), and only the new runs used the checked `criticals:` form.

## v4.20.1 — 2026-11-27

**dev** — Every subagent dispatch now ends with `dispatch-footer.md` verbatim: never stop or signal a process the subagent did not start, and clean up only PIDs it recorded at start. Implementer subagents had twice stopped test workers that may have belonged to another session on a shared machine; the rule existed for the main session but never reached the subagents it dispatches. The line lives in its own file so the hot path stays at its budget (`models.md` only points to it). Evidence (`claude plugin eval`, 1 case × 3 runs, the implementer dispatch of a small phase, read by hand): old 0/3 (no process rule in any dispatch), new 3/3 (the line verbatim at the end of the dispatch block).

## v4.20.0 — 2026-11-26

**dev** — Screens no longer need the Visual Companion server. It cost a port, a tokened URL in every message, an alive check before each write and restarts after its idle timeout, and on T3 it never ran anyway. A screen is now a self-contained HTML page: `scripts/screen-page.py` wraps a `companion-screens.md` fragment with styles that follow the host's theme variables (T3's `html_render` sheet, with fallbacks for a plain browser) and makes image paths absolute. T3 shows it with `html_preview` + `html_render`; other hosts name the file to open; real app screens come from T3's `preview_*` tools. A `t3-team` task thread's question names `Screen: <page path>`, because the lead it asks cannot see the task's thread. Removed: `companion.sh`, `companion-resolve.sh`, `companion-stop.sh`, `tests/check-screens.sh`, the companion part of `check-setup.sh` and of the superpowers check. Evidence (`claude plugin eval`, 2 cases × 3 runs, graded by rubric and read by hand): old 0/6 (every run started the server), new 6/6.

## v4.19.2 — 2026-11-25

**dev** — The Codex second opinion still fell back three times in a row on one phase, now with the reason `codex could not check ("sandbox blocked")` that v4.19.1 made visible. Codex had compared the base and head logic against the new fixtures; the sandbox had only kept it from running something. "sandbox denied/blocked" was one of the "could not check" phrases since the check was added, so this is the same false positive class as v4.19.1, not a regression of it. The phrase now counts only when the sandbox blocked reads, files, access or opening. A blocked test run or network stays a normal part of a review; `blocked_reason` and `files_read: 0` still catch a run that read nothing.

## v4.19.1 — 2026-11-25

**dev** — The Codex second opinion fell back (exit 3) on the whole-phase diff in nearly every phase of one project's two milestones, while it ran fine on the smaller fix-round diffs. The one recorded reason was `codex could not check: Checked: Compared assertions before and after, traced all … allocations to cleanup hooks …`. Codex had reviewed. The check that catches "exit 0 without having read anything" scanned the `checked` summary for words like "commands/calls/attempts … failed/timed out". Those words also describe the reviewed code, and that phase reviewed guard tests about failing and timing-out commands. The check's heads now name only Codex's own tooling (`tool`, `shell`, `sandbox`, `file reads`). `blocked_reason` and `files_read: 0` still catch a run that read nothing. The fallback reason now quotes the phrase that tripped the check, and the gate records the `fallback:` line as the substitute's reason, so the next such case shows its cause.

## v4.19.0 — 2026-11-23

**dev** — Opt-in slim gate, approved by the owner. In a 3-day sample of about 150 gates across several projects, a gate dispatched 5–20 review subagents and ran up to 7 fix rounds: the backstop of 6 was outrun because some rounds "do not count". Deferred review notes became whole roadmap milestones (15 of 46 in one roadmap were gate leftovers). Outside evidence points the same way. Multi-round review raises false positives per artifact (about 5.2 → 9.7) and lowers F1 (arXiv 2603.16244), and independent single passes score best. A reviewer asked to find problems always finds something, so it should review against the spec, for correctness only. Anthropic's long-running harness cut its evaluator to one final pass.

With ROADMAP frontmatter `defaults.gate: slim`, and under `t3-team` also `docs/team.md` `Gate: slim`, the new `gate-slim.md` replaces the checklist, Steps A–C and `## Minor (deferred)`. The default gate is unchanged. The slim gate works as follows:
- Deterministic checks (Step D) run first.
- The one fresh-context reviewer is Claude Code's built-in `/code-review` at level `high` (owner decision). Its args are the phase range plus the acceptance criteria and "correctness gaps only". A trial on this change showed that it reads criteria given in its target text: every finding named the criterion it broke. On other hosts the Spec checker substitutes, without (b) and the effect probe.
- Specialists run in parallel only on a mechanical trigger. The new `gate-tier.py --slim` prints `+ security:`, `+ ui:` and `+ codex:` lines with the item each adds. Security covers the sensitive, DB, ops and dependency paths, the Security matrix basenames (auth, login, session, middleware, `route.ts`), secret and token names (not in stylesheets), signup, upload and policy paths, and risk types. UI uses the Accessibility row's files. Codex fires on more than 300 changed lines or on security. Test files, including Swift, Kotlin and Java test names, never trigger and never count.
- A Similar-bugs scan runs only after a fixed critical.
- A gate gets at most 2 fix rounds, and every round counts. After that the PR stays open with the gaps under `Open:`, and the lead or user decides.
- Findings outside the spec, pre-existing findings and unfixed notes go through the new `scripts/followup-issue.py`, never into roadmap phases. The script searches open `followup` issues by file and comments on a twin, raising its severity label if needed. Otherwise it creates the `followup` and `severity:<…>` labels if missing and opens the issue.

`check-evidence.py` recognises the `<!-- gate: slim` checklist marker. A slim Fix review must name its round (`round <k>:`). `mark` refuses round 3, and `check` reports it. Untriggered items are simply absent. `Code review` is covered by a current Fix review like the other review items, and stale evidence is caught as before.

`ci.md` now calls T3's `link_pull_request` right where the PR is created. Hot path 7,619 → 7,617 words: the router row is shared with `lean.md`, and a rationale clause was cut in Step C. The whole skill grows from 38,055 to 38,402 words; its cap rises by 215 words (38,189 → 38,404) by owner decision, and the hot path limit is unchanged.

## v4.18.3 — 2026-11-23

**dev** — Less gate rework, measured on a 3-day sample of session transcripts. Agents ticked gate items by hand: 383 `sed -i` edits of phase files in 137 sessions, often retrying the pattern. `check-evidence.py mark "<item>" "<evidence>"` now ticks one item in place in the format `check` expects (current `@state` appended, none for `skipped: <reason>`; an ambiguous or unknown item name is refused), and `gate.md` tells the gate to tick that way; `--help` shows examples. After a fix, a stale Fix review made `check` print every Step A analysis as "stale … rerun it" (23 of 27 such outputs); sessions then reran all analyses, though a current Fix review alone keeps them valid. Those items are now one `covered:` line that says to rerun only the Fix review; tests, build, E2E and Similar-bugs still go stale as before. Hot path 7,620 → 7,619 words.

## v4.18.2 — 2026-11-22

**dev** — Fewer cancelled CI runs. A measurement of four repositories found about 9,000 runner-minutes a week in PR runs cancelled by the next push: rework after the gate (review findings, CI repairs) pushed every fix commit as it came ("other gate commits … at once"), and `main` was merged into the branch on `BEHIND` alone. `ci.md` now sends a CI repair or a `/dev check` round out once, when its checks are green, and brings `<main>` in only on a conflict (`CONFLICTING`) or when the merge itself refuses a branch that is behind.

## v4.18.1 — 2026-11-21

**dev** — Sources follow two held-back upstream updates (`/dev updates`, owner: "adapt /dev first"). stripe removed `skills/upgrade-stripe` (the watcher's `missing-read-path`): its trigger, "Stripe SDK or API version changes", moves to the `stripe-best-practices` row, which now names the latest API version itself; O10 now also excludes skills that need the Stripe CLI or a login (`stripe-docs`, new upstream). impeccable's locally built CLI gained `loop`, `shot` and `audit-storage` subcommands that install hooks or upload: O6 names them beside `install` and `hooks on`.

## v4.18.0 — 2026-11-21

**dev** — Quality gate trimmed and sharpened after an audit of 174 gate summaries from five projects. Design detector (31 runs) and Motion review (7 runs) never produced a critical; both leave the gate and stay in `/dev ui` (their `design/INDEX.md` rows are tagged `ui:` instead of `5c`, so the gate's trigger lookup no longer pulls them in). Tech-Stack Review found 8 criticals (2 false) against 466 notes; its real findings were language and API misuse (a data race, `pipefail`, a wrong column), not new dependencies, so it keeps its trigger but reports criticals and at most 3 notes. UI defects kept surfacing only at acceptance (Safari zoom, mobile header, clipped labels in long languages): UX and Polish review now also get screenshots of the running app per `ui-review.md` step 2 at 390 and 1440 px, plus the longest-label language. Codex ran out of quota in 21 gates and its item was skipped, while a fresh Claude substitute found its own criticals: exit 3 now gets that substitute. Spec checker test patches, already proven red, cost a full fix round with Fix review and Codex fix; alone they are now applied directly and close `Fix review` with their test run (which keeps the Step A evidence valid for `check-evidence.py`). Effect probes found toothless tests no reviewer saw and now run in both tiers. The gate summary gets a `Criticals:` line naming the finder of each critical (Codex alone, Step D, CI and acceptance included), so cost and benefit per reviewer can be measured next time. `models.md` merges the standard-tier review rows; hot path 7,619 words (limit 7,620). `check-evidence.py` checks a gate summary with a `Criticals:` line: `Found: <N> critical` must equal its entries, and every `untested` criterion must be a Spec checker critical (the audit found test gaps written as notes or "0 critical"). `ci-watch.sh` reported `green` as soon as the runs it saw had passed, before a `workflow_run` chain (deploy → E2E) had started its next run; green now needs the same runs still green one settle period later (`DEV_CI_SETTLE`, default 120 s). Checklists written before v4.18.0 keep their Design detector and Motion review items: `check-evidence.py` still accepts them (skipped or covered by a current Fix review), so a CI repair of an older phase does not ask for a reviewer the gate no longer has. A tested fix-agent instruction (test the finding's siblings and other call sites) was dropped: both baseline fix agents already did it.

## v4.17.0 — 2026-11-21

**dev** — Fewer tokens per phase, no gate lowered. New `next.md` holds "Pick a phase" and "State findings"; the router sends `/dev next <N>` there instead of to `commands.md`, so a phase no longer reads ~1,900 words of Status, Milestone End, Pre-Release and Debug text to reach 146 (`commands.md` keeps a one-line pointer; references in `SKILL.md`, `gate.md`, `state.md`, `state-old-format.md`, `runtime.md`, `lean.md` follow). The description's session-start trigger no longer fires in a task thread whose brief does not start with `/dev` (reviewer, design or docs threads loaded 2,600 words to print one status line). The load brake in `execution.md` was one background run, turn end and wake-up per 60-second check, up to ten per wave; `load-ok.sh --wait` now polls for up to 10 minutes in one background command (one task ID to `t3_background_wait` in T3). Hot path 7,621 → 7,620 words. Final-review fixes: the router description says "not in a task thread whose task is not `/dev …`" instead of the double negative, and stale file references in `check-evidence.py`, `next.md` and `runtime.md` now point to where the text lives.

## v4.16.7 — 2026-11-21

**dev** — Residual findings of the `t3-team` consistency round: `models.md` said an omitted dispatch model "inherits the costliest model", but it inherits the session model; the child-thread rule "does not run step 7.6" could be read as "never run Milestone End", although a Milestone End task is itself a child thread, so a thread whose brief starts Milestone End (`Milestone End pending:` in STATE.md) runs it and all others skip it; a child thread that ends at "phase done" without merging never reached "after the phase is merged, report", so it now names `milestone end due <milestone>` in its `DONE` when it closed the milestone's last open phase.

## v4.16.6 — 2026-11-21

**dev** — Consistency with the `t3-team` task-thread flow: `lean.md` now says that under `t3-team` its `Flow: lean` approval is also required, and drops the stale "T3 coordinator"; a child thread skips step 7.6 (Milestone End) and reports `milestone end due <milestone>` to the parent once the phase is merged and every phase of the milestone is done on the default branch (the parent then starts Milestone End as its own task via `Milestone End pending:` in STATE.md), because it would otherwise wait for foreign CI, run full scans and put archive commits into a phase PR; `Decisions:` entries name who decided, so a lead's own decision is not recorded as the owner's approval; the `DONE` line goes to the lead's thread ID from the brief (there are no team threads any more); one heavy lock covers Step D's parallel suite and build pair; `models.md` ties the tiers to the host family (cheap = haiku, standard = sonnet, capable = opus).

## v4.16.5 — 2026-11-20

**dev** — `codex-build.sh --roadmap` could point at an untracked or ignored file saying `builder: codex` and so grant Codex write rights without an opt-in; the basename must now be `ROADMAP.md`, and the opt-in is read from the file as committed at `--head` (via `git show`), never from the working tree; paths under `.git` are refused.

## v4.16.4 — 2026-11-20

**dev** — `codex-build.sh` read `defaults.builder` only from `ROADMAP.md` at the worktree root, so in monorepos (roadmap in a sub-directory) Codex never built and every phase fell back to Claude; new `--roadmap <path>` (default `ROADMAP.md`, no `..`, inside the worktree) and `lean.md` passes the phase's roadmap.

## v4.16.3 — 2026-11-20

**dev** — `detect-stack.py` crashed with `ValueError: Unacceptable pattern` when a repo's pnpm-workspace.yaml lists the root as a package (`"."`); `"."`, leading `./` and negated `!` patterns are now handled like pnpm does.

## v4.16.2 — 2026-11-20

**dev** — `befragung.md` no longer mentions a "product team"; the core-rule confirmation goes to the product role (in t3-team: via the project lead).

## v4.16.1 — 2026-11-20

**dev** — `codex-build.sh` ran against the real Codex CLI (0.169.0) for the first time, and six
minors from its review are closed. The stub tests could only show the script is consistent with
itself; the smoke run shows the real permission profile holds.

- **New `scripts/codex-build-smoke.sh`**: a throwaway layout (main checkout, phase worktree inside
  it, `.env` symlink to the main checkout) and two real cases. Positive: a tiny Python change →
  exit 0, changes uncommitted, `--out` with `files:` and the summary, the test green. Negative: a
  brief that reads the main checkout's README by absolute path → Codex reported "Permission denied
  by the active filesystem policy", nothing leaked. The permission check passed with the real
  binary. Costs quota, so never in the suite; `DEV_CODEX_SMOKE=1` runs it from pytest.
- **Fail closed instead of open**: a failing `git ls-files` (env-link check, snapshot, analysis) no
  longer yields an empty list, and an unreadable directory is no longer skipped by the walks; both
  end in exit 3 (`worktree check failed: …` before the run, `analysis failed` after). Before, a
  failing listing let a tracked `.env` link pass as untracked.
- **A `.env` target with another hard link is refused**: its other name may lie outside the main
  checkout or in a credential folder, which the inode comparison cannot see.
- **The permission check probes a case variant** (`.SSH` under a `.ssh` deny inside a grant): APFS
  is case-insensitive, and an enforcer comparing path strings would let it through. Real Codex
  denies it. `RULE_REV` 3, so cached checks run again.
- **Surviving processes still set the quota marker and report refs**; refs are read only while
  `.git` and git config are unchanged. `lean.md`: after `partial: not touched` nobody builds in that
  worktree until it is inspected and the processes are gone.

## v4.16.0 — 2026-11-19

**dev** — Codex builds a phase in lean pilot projects (`defaults.builder: codex`). Building is the
largest cost item; Codex builds on its own quota and Claude, another model family, reviews it in the
gate. RED (read-through): with `defaults.flow: lean` and `defaults.builder: codex`, `SKILL.md` did not
load `lean.md` in 4c and nothing said how Codex builds, so 4c ran the Claude implementer. GREEN: the
router loads `lean.md` in 4c, whose `## Builder: Codex` calls `codex-build.sh` and falls back to the
Claude implementer on the same worktree on exit 3.

- **New `scripts/codex-build.sh`** (`--brief --head --out [--timeout-min 60] [--keep-partial]`).
  Codex runs under a permission profile, never `--sandbox` (the legacy sandbox reads the whole disk
  and drops the profile): denies first (`:slash_tmp`, the main checkout's tree, credential folders),
  write only the worktree and a private scratch dir, read the git dirs, the `.env*` symlink targets
  (owner-approved for the pilot), tool and toolchain dirs; network off, no approvals, no user config
  or execpolicy rules; a `.codex/` project config is refused. A permission check per binary and
  version (cached by `RULE_REV`) probes a denied read and writes outside the worktree and to /tmp;
  any that succeeds = `fallback: permission profile not enforced`, never the legacy sandbox.
- Refuses (exit 2) without `defaults.builder: codex` in the worktree's ROADMAP.md, on a dirty
  worktree, a worktree not at `--head` or `--out` inside it. Exit 0 leaves the changes uncommitted
  and writes `files:`, `ignored-new:`, other workers' moved refs and Codex's summary.
- Exit 3 (`fallback: <reason>`) on quota (marker shared with `codex-review.sh`), timeout, crash, no
  changes, a change to this worktree's refs (HEAD, its branch, stash, `refs/worktree/*`, tags; other
  refs are only a note, since parallel workers share them), a changed `.git` or git config (hooks,
  fsmonitor, filters, includes: then no git command runs), a changed `.env*` entry, a symlink leading
  outside the repository (tracked, untracked or ignored) or processes that survive the kill. `--out`
  names what Codex left and every changed ref. Without `--keep-partial` the worktree is reset to
  `--head` and new ignored paths are removed (existing ones, `.env*` links included, stay); a Codex
  commit is undone either way.
- After the run git uses only the recorded git dir and work tree, no system or global config,
  `core.hooksPath=/dev/null` and no fsmonitor, so nothing Codex wrote runs. Leftover processes
  (scratch dir in environment or arguments, or new with cwd in the worktree) get TERM, then KILL.
  `.env*` files are never copied, read or printed; only their metadata is compared.
- Second review round: tags and `refs/stash` live in the shared git dir, so a change there is
  reported and falls back but is never reset (only HEAD and the worktree's branch are).
  `hooks-changed:` lists changed `.husky/`, `.githooks/`, lefthook, pre-commit config and
  `package.json` scripts. `ignored-changed:` lists files changed inside ignored trees that existed
  (`node_modules/`, `.venv/`, `target/`), found by mtime against a stamp, capped at 50 and checked
  for symlinks leading outside. The permission probe logs to its own result file with an end
  marker, and the model's reply is never read. A read of a path that no grant covers must be
  denied too. Deletions run through the new `scripts/codex-build-util.py`: NUL-separated, no
  newline, tab or `..`, strictly inside the worktree, never through a symlinked parent, and a
  link is removed rather than its target. A `.env*` link gets a read grant only at depth 0–1 and
  only to a regular file outside credential folders, not `/` or `$HOME`; otherwise the build falls
  back. A new `.env*` link is removed even with `--keep-partial`. The check cache moved to
  `${XDG_CACHE_HOME:-~/.cache}/dev-codex-build` (0700, trusted only when owned by the user and not
  group- or world-writable). The process sweep now makes up to 3 passes, also covers Codex's
  process group, its session (when not ours) and descendants, and documents its limit (no cgroups
  or namespaces on macOS).
- Third review round: a `.env*` link gets a read grant only when it is untracked and points to a
  regular file inside the main checkout. Folder checks compare device and inode, because APFS is
  case-insensitive (`~/.SSH` is `~/.ssh`); the credential-folder deny stays as a second check.
  Surviving processes now leave the worktree untouched, as a changed `.git` does. Change
  detection uses ctime as well as mtime, since userspace can set mtime back but not ctime, and
  `.env*` signatures include the inode. New ignored dirs are walked in full for symlinks leading
  outside the repository.
- **`lean.md`:** `Builder: codex` goes into the phase file only when Codex's diff is the bulk of the
  phase, so a phase the Claude implementer largely finished still gets the `codex diff` review.
- **`gate.md`:** a phase file with `Builder: codex` gets no `codex diff` item; the Claude Diff review
  runs as always. Offset by tighter wording in `gate.md`; hot path unchanged at 7621 words.
- Tests: `test_codex_build.py` (stub Codex on PATH that emulates the profile, 49 tests), `test_codex_builder_in_lean`.

## v4.15.0 — 2026-11-19

**dev** — Lean flow pilot, opt-in per project. Large phases took half a day and long sessions
cost the most; small, separately mergeable phases with clear criteria should be cheaper to build and
review. RED: a subagent planning a ~4,000-line feature with v4.14.0 produced 5 horizontal phases of
~600–1,000 lines each and no acceptance criteria; with `defaults.flow: lean` (GREEN) it read
`SKILL.md`, `commands.md` and `lean.md` and produced 7 vertical phases, each with 4–6
Given/When/Then criteria.

- **New `lean.md`**, read only when ROADMAP frontmatter sets `defaults.flow: lean`: `## Cut`
  (phases over ~500 expected changed lines proposed as vertical, separately mergeable phases; only
  `[ ]` phases; a hint, not a ban), `## Acceptance criteria` (2–6 Given/When/Then lines under the
  phase in ROADMAP.md, carried into the phase file; the Spec checker already flags each criterion
  without a test) and `## One phase, one worker` (no hand-off inside a phase; the run ends after
  each phase, the next one starts in a fresh context).
- A cut keeps the `Decisions:` line on its first phase; `/dev add` inserts behind a phase's
  `Criteria:` block too.
- **`defaults.builder: codex|claude`** defined (default `claude`); only `claude` has behaviour so far.
- Projects without the key see no change: one router line in `SKILL.md` and conditional sentences
  in `commands.md` and `roadmap-creation.md`; hot path unchanged at 7621 words (the router line is
  offset by tightened sentences in `SKILL.md`). Test `test_lean_is_opt_in_and_out_of_hot_path`.

## v4.14.0 — 2026-11-19

**dev** — Cost cuts from a structural review (owner decision). RED: a worker dry run of a small
single-task phase reported a task review plus fix loop before the gate, `runtime.md` and
`befragung.md` read unconditionally, a Codex `similar` call, 8–12 `## Position` rewrites, an unsettled
second CI run and a branch created with upstream `<main>`; after the change (GREEN) none of these.

- **Small phases** drop the per-task review and its fix loop: gate Step A (Diff review, Spec checker,
  Codex diff) already reviews the same diff. Planned multi-task phases keep task reviews.
- **On-demand loading:** `runtime.md` only for `/dev parallel`, non-Claude hosts and T3 steps;
  the superpowers root moved into `execution.md`; the small-phase workspace is named after the phase
  base, not the slug. `befragung.md` only for multi-phase runs and architectural 4a. One sentence on
  `t3_background_wait` stays in `SKILL.md` (v4.12.0 stall fix).
- **Codex `similar` removed:** a pilot found no defect it alone raised, at about 213k tokens per
  run. Codex `diff` and `fix` stay.
- **`## Position`** is written only at a halt, pause or hand-off; commits, ledger and Gate Checklist
  carry the position otherwise. Resume never read it.
- **Old format** moved from `state.md` to `state-old-format.md` (read only in unmigrated projects).
- **One CI run per phase:** gate and completion commit are pushed together; `ci-watch.sh` follows a
  descendant's run also when the gate SHA has none (test `no_run_followed_to_descendant_head`).
- **Context hint:** the fixed ~250k limit caused needless hand-offs — workers reach 134–248k after
  onboarding alone, while sessions ran fine to 966k; hand-offs at 256k, 380k and 532k, the costliest a
  gate takeover whose successor needed 106 minutes before its first change. Now: ~350k growth since
  onboarding or ~60% of the window, only at a phase end or between 4c tasks, never inside the gate.
- **Gaps:** `runtime.md` no longer says "merged" for a finished child (`/dev` never merges); the
  phase branch is created with `--no-track` and pushed with an explicit refspec, so a plain push
  cannot reach `<main>`.

Hot path (`SKILL.md`, `gate.md`, `execution.md`, `state.md`, `models.md`): 7641 → 7621 words.

## v4.13.3 — 2026-11-19

**dev** — Two script defects from a field report. `ci-watch.sh` called with a short SHA found no runs
(`gh run list --commit` matches only full SHAs), waited 15 minutes and reported `none`; it now
resolves the SHA with `git rev-parse` first. `state-check.py archive` run a second time on the same
milestone replaced the stub with a count of only the newly archived phases ("1 phases (Phase 67)"
instead of "2 phases (Phase 52, Phase 67)"); it now adds to the existing stub, keeps the old stub
line out of the archive copy, and writes "1 phase" in the singular. Tests: `short_sha_resolved_to_full`,
`test_second_archive_of_a_milestone_merges_the_stub` (both red before).

## v4.13.2 — 2026-11-18

**dev** — Live-docs order works without a docs MCP server. On a host where the Context7 MCP server
is not authorized (or removed), step 4 of `stack/docs.md` had no route and reads ended as `skipped`.
Context7's HTTP API answers without a key, so step 4 now names it, and the source repo's docs at the
version tag when Context7 lacks the exact version (field measurement: Context7 offered only a
neighbouring version for 5 of 8 libraries of a Next.js 16 stack). Step 1 now names type definitions,
where renamed options and `@deprecated` notes of the installed version live; step 3 notes that
`llms.txt` documents the latest release.

## v4.13.1 — 2026-11-17

**deps** — The outdated scan missed two kinds of versions (field report): packages of a package root
outside the workspace (its own `package.json` and lockfile; `pnpm outdated -r` and `ncu --workspaces`
follow the workspace globs only, three outdated packages surfaced only when `ncu` ran inside that
folder), and versions pinned outside `package.json` (`corepack prepare pnpm@…`, `FROM node:…`,
`pnpm/action-setup` `version:`, `.nvmrc`), which no scanner reads. RED (2 of 2): the agent left the
Dockerfile and workflow pins to "check by hand" and reported no update for them. New patterns 36 and
37 and two scan steps in `merge.md`: list every lockfile root and scan the uncovered ones in their own
folder (their `minimumReleaseAge` policy separately), and `git grep` the pins. GREEN: all four pins and
the uncovered root's missing policy reported. Guard test `tests/test_deps_docs.py`.

## v4.13.0 — 2026-11-17

**dev** — Domain-model check for phases that change a project's core rules. A phase that changed a
core domain rule was planned and built exactly from its roadmap line and passed the gate; only a
later question showed that the owner's model of the rule differed from the code's, so the phase
needed rework. RED (2 of 2): the agent classified the phase as architectural but asked solution
questions (how to store a deletion) and settled on a design without stating how the rule works today
or how the owner sees it. Now, when `AGENTS.md` lists `## Core rules` and the phase changes one, 4a
writes `Domain model:` into the phase file — Current with `file:line`, Intended in the owner's words,
including existing and manual data — and the interview's first question confirms or corrects it,
with no option marked recommended (a recommendation invites a click-through). No spec or plan before
it is confirmed; under t3-team the product team confirms. GREEN (2 of 2, plain and as a t3-team
worker): model written before any question, rule question first, spec blocked until confirmed.
Hot path 7533 → 7641 of 7650.

## v4.12.4 — 2026-11-16

**dev** — `/dev parallel` in a monorepo: a child thread starts at its worktree's root, so with
ROADMAP.md in a subfolder its `/dev next <N>` stopped with "No ROADMAP.md found" (RED: the child
followed step 1 literally and stopped). The child's task now starts with `cd <its directory>` when
ROADMAP.md is not at the repo root. GREEN: the parent wrote `cd <dir>, then /dev next <N>` into the
task. Outside the hot path (runtime.md); no word-budget change.

## v4.12.3 — 2026-11-16

**dev** — Headroom in the hot path, no behaviour change: 7648 → 7533 of 7650 words, so the next rule
does not need a cut first. Removed only sentences another hot-path file already states at the point of
use (e.g. the "no critical finding → no Step B" line, stated again in the checklist comment and in
Step C; the workspace deletion at `[x]`, stated in step 7.4; the full security scope for
`auth`/`security`/`data`, stated in the type table) and filler. Kept on purpose: the phase-order
overview and "every checkmark needs evidence" at the gate step. All tests unchanged and green; a
read-back of the touched rules (skip of Step B/C, refactor scan, completion clean-up, `@gate: fast`,
auth security scope, unlisted triggers) answered 6 of 6 correctly.

## v4.12.2 — 2026-11-16

**dev** — T3 follow-ups from a review of `/dev` beside the team skill, each with a failing scenario first.
- **Lead in T3, session outside:** `SendMessage` reaches no T3 thread by name. The session writes the
  question into `## Handoff`, pushes as `/dev pause` does, posts it as a PR comment if a PR exists, and
  halts. Before, 2 of 2 runs either messaged the lead's name or asked the absent user.
- **Context full in a child thread:** the `DONE` line names the branch (`context full on <branch>`), and
  the parent removes the old worktree and starts `/dev next <N> on <branch>`, which switches to that
  branch first. Before, the follow-up started from `<main>`, saw the phase claimed by another branch and
  had none of the phase's commits.
- **T3's temporary branch:** a worker on the host's `t3/<id>` branch creates `phase-<N>-<slug>` like a
  session on `<main>` does. Before, it claimed the phase on `t3/<id>`.
- **`/dev parallel <N>` on `<main>`** ends the run after the hand-off. Before, "go on with the next free
  phase" handed off a second phase nobody asked for.
- Leftover words of the previous orchestrator ("workspace card", "parallel workspace") and a dangling
  "Session Start" trigger of the worktree overview are gone. Paid for in hot-path words by dropping two
  "(Edit tool)" hints and shortening "stays coordinator".

## v4.12.1 — 2026-11-15

**dev** — UI hints follow the work, not the phase type. `detect-stack.py --triggers` takes `--ui` when
the phase builds or changes UI (criteria or spec name a screen, page, view, dialog or component); the
`ui` lines (design index rows, `/shadcn` discovery, density critique, the motion rule) then apply to any
type but `landing`, which keeps its own design source. Before, a `feature` phase that built a dialog got
none of the four design lines a `ui` phase gets, while `ux-ui-design` already followed the work.
Paid for in words by nothing: the hot path had room for the six words.

## v4.12.0 — 2026-11-15

**dev** — T3 Code replaces the previous orchestrator (owner decision). `runtime.md` "T3 Code": parallel
phases become one child thread each (`delegate_task` with a worktree, or the `t3-team` skill's `hire`),
questions go to the parent thread (a delegated thread's AskUserQuestion arrives there as a pending
request; a launched thread sends `QUESTION`), never to a session by name; child threads finish with a
`DONE` line, also when the context is full; PRs are linked with `link_pull_request`; worktree overview
and clean-up use `t3_worktree_list` with the old removal rule; screens use the T3 preview
(`companion.md`, "In T3") instead of a server. Every background run the skill waits on (gate Step D,
`ci-watch.sh`, the load wait) passes its task ID to `t3_background_wait` right after the start: a
worker that ended its turn on a running gate run had its session closed and lost the run (3.5 h
stall); without the rule an agent called the wait "unnecessary". Before, `/dev parallel` in T3 said
"needs the orchestrator" and started nothing. `runtime.md` also maps Claude Code tool names to Codex
(`spawn_agent`/`wait_agent`, `request_user_input`, foreground runs). The workspace card and the
other orchestrator's commands are gone.

## v4.11.1 — 2026-11-15 (merge after v4.11.0)

**dev** — Small fixes from a review of the skill against real gate records. Milestone End writes one
line per phase into STATE.md Blockers & Risks (`- Phase N: K deferred — docs/gates/phase-N.md`) and
copies a single item only if it is a risk; Pre-Phase reads only deferred items whose files the phase
touches (one project's STATE.md had reached 14,611 words against its 3,000 limit). The halt list exempts
the run's own task and agent branches, which execution and gate delete themselves (open since v4.0.0).
Motion review runs when a motion probe hits, as `tech-stack-triggers.md` already said; a trigger that
does not fire is not listed (gate records showed it dispatched or "skipped" anyway). `gate-tier.py`
no longer counts test files as sensitive (17 of 21 recorded gates were large, often for test paths
alone; floor-guard still guards weakened tests). `/dev check` stops only for a phase the current branch
claims and points at the gate's Step A table instead of a stale copy. `floor-guard.py` prints
`floor-guard: 0 critical`, the line the gate quotes. The Next.js trigger also matches root `app/` and
`pages/`. Removed: the `/brag` hint (skill gone since v4.0) and "built-in types in `gate.md`" in
roadmap creation. Paid for by dropping the halt-list copy of the gate's own stops in SKILL.md (they stay
in `gate.md` and `ci.md`). Not done here: keying the UI planning rows on the work instead of `@type`
needs a `detect-stack.py` change and goes with the T3 rebuild.

## v4.11.0 — 2026-11-15 (merge after the running Orca phases)

**dev** — Two owner decisions. (1) Full test runs that the project's or host's rules send to CI: the gate
runs the affected suites locally, records `<n> passed; full: CI <sha>`, and the phase reaches `[x]` only
when that SHA is `green` in `ci.md`. Gate records showed agents omitting the full local run under the
owner's "full runs via CI" rule while still writing "Skipped checks: none"; the gate had no rule for it.
(2) On a Codex host the Codex second opinion would have Codex review Codex; a Claude subagent now gives
it with the same prompt and input, and without one the item is `skipped: host is codex`. Paid for in
words by dropping two checklist comments that repeated the Step A table and Step D, and a
`models.md` repeat in `execution.md`.

## v4.10.2 — 2026-11-15

**dev** — The gate's evidence check now accepts `UX review` and `Polish review` closed as
`skipped: <reason>`, as `gate.md` has allowed since v4.10.0, and lets both keep their state when a
current Fix review covers the fix diff, like the other Step A analyses. Before, a UI phase on a host
without `ux-ui-design` or `vibepolish` could never pass the gate (`not skippable: UX review`), and every
fix round reran the two most expensive UI reviewers. The removed v4.9.0 role `codex security` left the
script's list. Two new tests compare the script's lists with `gate.md`, so the two cannot drift apart again.

## v4.10.1 — 2026-11-14

**dev** — A critical finding only Codex raised now also stays critical when it breaks a hard rule of the
project's instructions (the "must/never" rules in `AGENTS.md`), not only a criterion's wording. In a pilot
phase Codex alone found an explicit `any` that broke the project rule "no `any`"; the v4.9.0 wording
turned it into a note and the phase passed without a fix round (3 of 3 agents read it that way). With the
change 3 of 3 keep it critical, while a Codex-only naming wish stays a note. The owner decided the change
after the pilot. `test_agent_skills_ideas_present` no longer reads hidden tool directories such as
`dev/.pytest_cache`, which turned it red after a local test run.

## v4.10.0 — 2026-11-14

**dev** — Every change that touches UI files now runs through UX and accessibility review, whatever the
phase type and tier; web UI also gets a focused `vibepolish` review by default. The owner decided that
all UI and UX work goes through these filters, and raised the hot-path word budget for it (7500 → 7650).
Baseline: a small `feature` phase changing two `.tsx` files got no Accessibility, UX or polish review
(the rows said "large tier" and "`ui`/`landing`"), and a `backend` phase with a new dialog neither
clarified the dialog with `ux-ui-design` in 4a nor told the implementer to use it ("gated on `@type`").
Now 4a, 4c and the gate key on the work, not the type: 4a invokes `ux-ui-design` in planning mode when
the phase builds UI, every UI task's implementer invokes it first, and the gate runs Accessibility review,
UX review and the new Polish review (`vibepolish`, audit only, changed views and direct dependencies;
confirmed Critical → critical, the rest notes) in either tier. Native UI gets no Polish review: vibepolish
is web only and UX review covers it. A missing skill closes the item as `skipped`.
`test_parallel_workers_close_themselves` split `runtime.md` at "**Second opinion.**", which no longer
exists since v4.9.0, so it checked the rest of the file; it now stops at "### Asking through the lead".

## v4.9.0 — 2026-11-13

**dev** — After a three-phase Codex pilot, Codex runs as Second opinion only for Diff review, Fix review and
Similar-bugs scan; the security role found nothing in three runs and is dropped from the gate. A critical
finding only Codex raised stays critical only if it breaks a criterion's wording, crashes or loses data;
otherwise it is a note, with no question and no fix round. In the pilot, Codex-only findings outside the
criteria drove a phase from two to seven fix rounds, and a fix for one of them broke intended behaviour.
Baseline: two of three agents asked the user about such a finding instead of deciding. `codex-review.sh`
takes `DEV_CODEX_EFFORT` to measure whether more reasoning effort finds what Codex missed.

## v4.8.1 — 2026-11-13

**dev** — `codex-review.sh` prints `tokens used: <n>` on stderr after each Codex run, also on exit 3.
The Codex log lives in the run's temporary directory and is removed with it, so the caller had no way
to record usage; stdout keeps its one `fallback:` line.

## v4.8.0 — 2026-11-13

**dev** — `defaults.second-opinion: codex` runs selected gate reviews additionally through Codex, in or
outside Orca; Codex never replaces a Claude review.

The second opinion used to be an Orca worker of another agent (`runtime.md`). Tested with the old text
and a ROADMAP asking for Codex as reviewer: the agent ignored the key ("/dev does not know this key …
a second opinion needs `defaults.second-opinion` and runs as an Orca worker"), ran every Step A item
through Claude subagents and never called Codex. A direct Codex call also needs guards the old text
did not give (clean checkout without `.env`, closed stdin, read-only profile, answers that read nothing
treated as failure); `scripts/codex-review.sh` carries them.

- `gate.md`: new paragraph "Codex". With the key, every run of Diff review, Security review, Fix review
  and Similar-bugs scan gets a checklist item `Second opinion: codex <role>` (`diff`, `security`, `fix`,
  `similar`), started in the same message as its Claude item, in the background, with the same prompt
  and diff. Exit 0 → its findings count like any analyzer's, the evidence names `codex`; exit 3 → the
  item is `skipped: <fallback reason>`, never "no findings". The Claude item runs regardless. The
  `fix` and `similar` items are rerun on the final state like their Claude items.
- `runtime.md`: the Orca-worker second opinion is gone. `gate.md` names only the value `codex`;
  another value adds no item.
  Other values of `defaults.second-opinion` (e.g. `claude`, `gemini`), which used to start an Orca
  worker of that agent, now do nothing and are not reported: set `codex` or drop the key.
- `codex-review.sh` takes `--input` more than once (diff plus an untracked spec): a repeated flag
  used to replace the earlier file, so Codex could review the spec without the diff and still pass.
  A missing `--out` directory and an `--input` named `.env` or `.env.*` are usage errors (exit 2):
  the first used to end as exit 3 and close the item as skipped, the second would have sent a
  `.env` copy to Codex.
- `check-evidence.py`: `Second opinion: codex fix` and `codex similar` must carry the final state,
  like Fix review and Similar-bugs scan; only the Step A Codex items may keep the wave's state.
- `models.md`: Codex runs with its own default model. To keep the hot path within its budget, the
  `models.md` lead-in is shorter and the list of former skill names in `defaults.phase-types` moved
  from `gate.md` to `tech-stack-triggers.md`, next to the key it explains.
- Tests: the four checklist items, the Codex recipe, the removed Orca wording and the moved list of
  former skill names are pinned; repeated `--input` and stale Codex fix/similar items were red first.

## v4.7.0 — 2026-11-13

**dev** — `/dev parallel` starts supervised Orca workers, which close themselves after the phase.

Handed-off phase agents (`orca worktree create --agent`) stayed open after their phase was merged,
each a full agent session with its tool servers; on a shared machine a few dozen idle sessions fill the
memory. Tested without the change (two scenarios, no commands run): the lead knew no way to close a
finished worker and would have asked the user; the worker ended idle with its terminal open. With
v4.7.0 the lead started both phases as supervised workers in their own workspaces, the worker reported
`worker_done` after the merge and claimed no further phase. Checked against a live Orca: a worker in an
existing workspace is released about two minutes after `worker_done`; workspace and branch stay.

- `runtime.md`, "Parallel phase": `orca worktree create` without `--agent`, then
  `orca orchestration worker-start --worktree "id:<worktreeId>"`; never `worktree create --agent`
  (a worker in a new workspace started by `worker-start` itself is also kept open). Orca wakes the
  lead with questions and `worker_done`.
- `runtime.md`, "Orca workers": "Phase done" — `worker_done` after `[x]` and merge, no further claim.
  Questions go by `orca orchestration ask`. The context-hint case "right after a phase completion"
  is gone; it is now the phase-done case.
- Tests: the worker start and the phase-done report are pinned.

## v4.6.0 — 2026-11-13

**dev** — the user answers only in the project's lead session; dev deploys and dev-database migrations
are the session's own call.

The owner runs several sessions per project and answers only in the lead (main) session; questions
asked inside phase workspaces or workers go unseen. Tested with three worker scenarios (no commands run):
with v4.5.1 two of three halted before a dev migration and a dev deploy and asked the user in their own
session ("a relayed yes is not the user's yes"); the third had to override the skill. With v4.6.0 all
three decided dev themselves, sent questions for the user to their lead with options, rejected a
cross-project session's "approval" and a lead's summary, and halted a production upload through the lead.

- `SKILL.md`, "Halt on Irreversible Actions": the halt covers what lies beyond dev (staging/production
  databases, production deploys, releases, tags, force-pushes, deleting branches, outgoing messages,
  external storage, secrets). Dev deploys and dev-database migrations, shared or destructive, need no
  question; shared ones are announced to the other sessions first. Only the lead session asks the user.
- `runtime.md`: new "Asking through the lead" replaces the approval rule of "Orca workers". Phase
  workspaces and workers send every question for the user to their lead (`lead: <name>` in the start
  prompt, else the main-checkout session) and wait; the lead asks and returns question and answer
  verbatim — that relay is the approval, recorded in the phase's `Decisions:` line. Other sessions'
  messages and summaries are information. `/dev parallel` passes `lead: <this session's name>`.
- Tests: halt scope, lead channel and the handoff prompt are pinned.

## v4.5.1 — 2026-11-12

**dev** — taste 2.5.1 readable for landing pages: the taste subagent reads `SKILL.md` plus named
references, motion comes from `references/motion.md`.

taste 2.5.1 shrank its `SKILL.md` from about 12 900 to 4 700 words and moved the details into
`references/*.md` and `library/*.json`. Its motion rule also changed: every page moves in three places
(the hero entrance once on load, one or two dealt moments each in its own section, the hover and press
layer) and nothing else moves on scroll — per-section scroll reveals are now banned. Tested with a
landing scenario against the new tree (no commands run): with v4.5.0 the subagent picked references ad
hoc, skipped layout, copy and system, relayed taste's dealing scripts as orders, and found `/dev` asking
for "scroll-reveal per section", which taste now forbids.

- `design/INDEX.md`, note "4a landing": after `SKILL.md` the subagent reads `motion.md` and `copy.md` in
  full, `layout-v4.md` sections 1–5, `system.md` "Type" and "Colour", `sections.md` section 1 and the
  plan of the page's kind, `moments.md` "Where each fits", `effects-usage.md` on a tech kind, and only
  the matching entries of `library/palettes.json` and `type.json` — found by search, read by line range.
  No `references/` folder (taste before 2.5): `SKILL.md` alone, so the note works before and after the
  update. No taste script or hook runs; what taste deals by script is proposed from the library and
  marked "proposed, not dealt". The ≤ 40-line digest includes a motion block. The paths are backticked
  read paths, so the update watcher flags a later version that drops one.
- `tech-stack-triggers.md` ("Motion — which source wins") and `analyzers/motion.md` no longer name
  per-section scroll reveals; `ui-review.md` points to the note; `sources.md` O5 says which files the
  subagent reads and that taste's scripts, Stop hook and install steps never run (I4).
- Tests: the reference set, the fallback, the no-script rule and O5 are pinned; named paths must exist in
  the active taste checkout unless it predates `references/`.

Scenarios (fresh subagents, no commands): RED with v4.5.0 against 2.5.1 — fails as above. GREEN against
2.5.1 — motion block from `motion.md` (entrance, two proposed moments in named sections, hover layer,
nothing on scroll), no script run, ≤ 40 lines; first run read whole files (about 49 000 words), after
the "search, then line range" sentence about 26 000. GREEN against the previous taste — `SKILL.md`
alone, no skip, no script. Words: hot path 7 497 (unchanged), whole skill 36 083 → 36 291.

## v4.5.0 — 2026-11-12

**dev** — Less skill text in the main session: the analyzer contract goes to the subagents only, stack
detection and the trigger lines come from a script.

Measured over 30 days of main-session transcripts, a session read about 6 900 words of `/dev` text
(median, p90 11 400) besides `SKILL.md`, and three files it did not need in full: the analyzer
contract (read in half of the sessions because the router said "with every analyzer dispatch", but
written for the analyzer), `stack/INDEX.md` (read for a mechanical match of the project root against
its detection table) and `tech-stack-triggers.md` (read whole, used for the rows of the detected
stacks and the phase type).

Analyzer contract: `gate.md` has a paragraph "Analyzer dispatch" with what the dispatcher needs — the
contract and the analyzer file named by absolute path for the subagent to read, mode, file list,
diff as a file with untracked files, requirement, `$TECH_STACKS`, page kind, model, the refutation
prompt, the `Result:` line as evidence, and that a finding without file:line, quote and failing input
is an open question. The main session never opens the contract or the analyzer file, not even to
check a prompt. `/dev check`, Milestone End and `/dev ui` dispatch the same way. The contract now
speaks to the analyzer ("Your input").

`scripts/detect-stack.py`: Session Start step 3 runs it instead of reading `stack/INDEX.md`. It reads
section 1 of the index — still the only list; the indicator cells were normalised to backticked
tokens it can parse — checks the project root and the declared workspace members (package.json
`workspaces`, `pnpm-workspace.yaml`), and prints the ids and the groups web/Apple (`--json`
optional). A row it cannot parse makes it exit 2 with the row. `--triggers --step <4a|4c|gate>
--type <@type>` prints, verbatim, only the lines of `tech-stack-triggers.md` whose stacks were
detected and whose type condition matches (an unknown type keeps the type-independent lines), plus
the section-2 rows of `stack/INDEX.md` for those stacks and that step. Steps 4a, 4c and gate Step A
call it. No `python3` or a failing script → the session says so and reads the file by hand, as before.

`tech-stack-triggers.md` was rearranged so the script can cut it: the Next.js paragraph moved up, the
`ux-ui-design` and motion rules form a section for `ui`/`landing` phases in steps 4a and 4c; no rule
changed.

Checked GREEN with fresh agents: a backend gate wave with given replies (all analyses dispatched with
model, CONTRACT path, diff file; a critical without evidence not sent to Step B; a missing checkout
closed as skipped), a `ui` phase from session start to its gate, and the fallback with a broken index.
The first backend run after the trigger change read the contract "to confirm the prompts match it";
the rule now names that case ("not even to check a prompt or a reply") and the rerun held 2 of 2.
Final count GREEN 5 of 5 (backend gate ×3, ui phase, fallback), one REFACTOR round.

Words a main session reads in one phase with gate (hot path plus these three files, or the script
output of detection, 4a, 4c and gate): backend 10 660 → 9 287, ui 10 660 → 9 620; the three files
alone 3 267 → 1 790 (backend) and 2 123 (ui). Hot path 7393 → 7497, whole skill 35 895 → 36 083.

## v4.4.0 — 2026-11-12

**dev** — Design rules by page kind, and `/dev updates` leaves the public skill.

Motion (`tech-stack-triggers.md`, "Motion — which source wins"; `analyzers/motion.md` item 1): on a
landing page (`@type: landing`, `/dev ui` kind `landing`) taste's motion rules — intensity, entrances,
scroll-reveal per section — win over ux-ui-design's "one eye-catcher", vibepolish's "everything
animated on scroll" and Emil's "should this animate at all?"; Emil's easing, duration, interruption,
performance and reduced-motion rules still apply. App UI (`ui`, dashboards, settings) keeps motion
sparse; taste's motion never carries over. Why: 4a loads taste and ux-ui-design together, and they
contradict each other on exactly this. RED on v4.3.0: the agent followed ux-ui-design on a landing
page, said no skill text decided it, and the motion review flagged the stagger taste asked for.

Fonts (`analyzers/design-detector.md` step 3): `overused-font` (Inter, Roboto, …) is a note only on a
landing page; in app UI the system font, Inter and Roboto are right and the finding is dismissed as
"app UI". The analyzer contract now passes the page kind to every analyzer. RED on v4.3.0: Inter in a
settings page became a note.

UX lists: when `ux-ui-design` is available, `forms`, `states`, `onboarding` and `ux-writing` are not
loaded anywhere — landing phases and `/dev ui` included, not only `ui` phases — and reviews use its
Review mode: a gate item "UX review" (only when it is available) and a ux subagent in `/dev ui`. Why:
a phase was built with ux-ui-design but reviewed with `/dev`'s own lists, and the gate had no UX
reviewer at all. Without ux-ui-design everything loads as before; the files stay as the public fallback.
RED on v4.3.0: landing and `/dev ui` loaded all four, the gate had no UX item. GREEN 4 of 4 (motion,
fonts, UX lists, the fallback without ux-ui-design).

Updates: the `/dev updates` procedure (`updates.md`), the explanation of the source table and the
"Deterministic check" section of `sources.md` moved to a separate `dev-updates` skill outside this
repository. `sources.md` keeps the table, the overrides O1–O17 and the invariants I1–I8 — an update
watcher and `scripts/check-source-update.py` read them by path, and the script's `--help` now names
the finding kinds that never hold. `/dev updates` hands over to `dev-updates`; without it the router
says so, with the count of waiting updates, and changes nothing. The start line and the summary still
count waiting updates. Why: the procedure is only useful together with a watcher that is not part of
this repository either, and it cost budget and upkeep in every release. Checked GREEN with fresh
agents (3 of 3): hand-over with a `conflict` entry (Apply not recommended), missing skill (clear
message, nothing moved), start line with 43 waiting.

Words: hot path 7323 → 7393, whole skill 37 032 → 35 895.

## v4.3.0 — 2026-11-12

**dev** — Leaner where superpowers already covers the ground; the task fix loop rules instead of
halting; a phase is never claimed on `<main>`.

A comparison of `/dev` with plain superpowers found text that repeats superpowers, repeats `/dev`
itself, or was built but never used. Removed or replaced by a pointer: the `.debug/` file protocol,
rating table, knowledge base and bug-pattern lists of `/dev debug` (no project ever had a `.debug/`
directory; the red loop, saturation rule, similar-bugs scan, return to the phase and four-part report
stay); `superpowers.md` (its active-install, static-check and freshness rules are one bullet in
`runtime.md`); the phase-type planning table (each hint already lived in 4a, the halt section,
`tech-stack-triggers.md` or the checklist comment; the gate-additions table stays); the pre-release
full-scan block (now "as Milestone End step 2, entire codebase"); the per-stack command table (now a
rule: CI workflow, then `Makefile`/`justfile`, then package scripts, then a configured tool's
standard command; missing tool = "not configured", no build file = "no build step"); and repeated
sentences in the router, CI read rule, rationalization table, `models.md` and `execution.md`. Each
cut was checked GREEN with a fresh agent against the behaviour it must keep (debug red-first and
load-timeout scenarios, active install over newest cache, docs/migration/ui phase types, commands in
JS/Rust/Python fixtures, pre-release scans, CI read before a phase, fixers per
`receiving-code-review`, companion URL): 7 of 7.

Fix loop (`execution.md`): up to 5 rounds per task as in superpowers SDD 7.0 (1–3 resume the
implementer, 4–5 a fresh one a tier up); a finding still open after round 5 is parked with
`Ruling: <decision> — <why> — <cost if wrong>` in the ledger and copied to the phase file's
`## Minor (deferred)`, the task merges, the run goes on. It halts only when every way forward would be
a guess, or for an irreversible step. Why: "3 rounds, then halt" was a decision without a measurement,
and it parked whole runs on one disputable finding. RED (3 of 3) on v4.2.0: halted with independent
tasks waiting and the user away. GREEN (4 of 4), and the counter-check (both ways a guess, a later
task builds on it) still halts. Gate Step B keeps its halt after 3 attempts per finding: its findings
are critical by definition, and parking one would let a phase reach `[x]` with a known critical
defect.

Claims off `<main>` (`SKILL.md`, Pre-Phase step 2): a session that starts a phase on `<main>` claims
nothing there. In Orca mode it hands the phase off as `/dev parallel <N>` does and stays coordinator;
otherwise it branches `phase-<N>-<slug>` off a fresh `origin/<main>` and claims there. Why: the step
forbade a claim commit on `<main>` but named no way off it. RED on v4.2.0: in Orca mode 2 of 2 moved
the main workspace off `<main>` instead of handing off; without Orca 0 of 2 failed, but both reported
the gap and had to derive the branch themselves. GREEN (4 of 4); on its own branch a session still
claims there.

Words: hot path 7500 → 7323, whole skill 37 955 → 37 032.

## v4.2.0 — 2026-11-12

**dev** — `/dev next <N>` takes a given phase; `/dev parallel [<N> …]` starts several phases at once in
their own Orca workspaces.

`/dev next <N>` (`commands.md`, "Pick a phase") takes Phase N instead of the first open one: done →
say so; claimed by another branch → ask, leaving it recommended; builds on a phase not yet `[x]` → ask,
that phase recommended. The run ends after Phase N, so one workspace holds one phase. `/dev parallel`
without numbers offers the free phases of the milestone in one multi-select (claimed and dependent
ones get a line with the reason), then one full handoff each with `--branch phase-<N>-<slug>` and the
prompt `/dev next <N>`; the starting session counts them as claimed. Why: a parallel phase had no
command, only one per request, no fixed branch name, and its prompt `/dev next — Phase <N>` was not a
rule `/dev next` knew. RED (2 of 2) on v4.1.0: no rule for either; the handoff left out `--branch`,
and the agent itself saw that the new session could race for the first free phase. GREEN (2 of 2).
Hot path unchanged in size: the router row for `state-check.py` findings (step 1 already points
there) and a duplicated tech-stack example were cut.

## v4.1.0 — 2026-11-12

**dev** — Orca: the main session sees the other phase workspaces and offers to clear merged ones.

In Orca mode, the Session Start summary and `/dev status` list the project's other workspaces from
`orca worktree ps` (status, PR state, card comment, `waits for you:` when unread) and name a claim that
has no workspace. A workspace whose PR is merged, with a clean tree, nothing unpushed and no agent
working or waiting, is offered for removal in one question; other merged ones get a `not removable:`
line with the reason. Removal is `orca worktree rm` without `--force` or `--delete-branch`, and "just
clean up, don't ask" does not skip the question. Why: `/dev` wrote cards but never read them, so a
waiting parallel phase went unseen from the main session, and merged workspaces stayed until someone
removed them by hand (a phase session cannot remove its own workspace). RED (2 of 2) on v4.0.0: no
overview; under time pressure the agent invented removal criteria, guessed the command and offered
a workspace with uncommitted work and one with a running agent as options. GREEN (3 of 3): overview
shown, only the clean merged workspace offered, the others listed with their reason. Rejected in the
same review: a targeted merge notice (`/dev` never merges), Orca workers for `/dev debug` (the second
opinion has not run for real yet), nightly `/dev check` automations (the Stop hook covers it).

## v4.0.0 — 2026-11-11

**dev** — Orca-first phase model. Breaking: per-phase state moves out of the shared `STATE.md`.

**Phase model.** A phase has exactly one branch at a time; in Orca its workspace carries the display name
`phase-<N>-<slug>`; consecutive phases of a run may share branch and workspace. Its state lives in one file
`.dev/phase-<N>.md`; gate results are kept for good in `docs/gates/`; `STATE.md` holds only what is shared. Why: parallel sessions merged
into one `STATE.md`. A simulated double merge gave 3–4 conflict hunks with the shared file and 0 with one
file per phase; in one project, 30 of 44 merges had hunks from both sides. RED on v3.3.0 (two sessions
finishing in parallel): one of two rewrote the shared sections, both flagged a contradiction in the skill.
GREEN (2 of 2): `STATE.md` untouched, only the own phase file and gate file change. `state-check.py
migrate` moves a session's own parts; a project counts as migrated when the marker `.dev/.gitkeep` is on
`origin/<main>` (`/dev init` and `migrate` create it): a bare `.dev/` was never committed when nothing moved, so
"migrated" never held. `migrate` appends nothing twice (rerun after a rebase conflict) and, before the
marker exists, `migrate:` also counts other sessions' parts. A pushed branch takes `origin/<main>` by merge,
never by rebase; the migration commit reaches main by cherry-pick from a fresh branch, without the claim.
Decisions are one line under the phase in ROADMAP.md, visible to every session; deferred minors stay in
`docs/gates/phase-<N>.md` until Milestone End gathers them (no shared-file write per phase); the `/dev check`
summary goes to `docs/gates/check-<date>-<branch>.md`. `check-evidence.py` counts only phase files, the
marker and `docs/gates/` as bookkeeping, so tools kept under `.dev/` stay code under review.

**CI status never in tracked files.** Three review rounds on "who owns this CI line" ended with the
rule: status lives only in `<git-common-dir>/dev-ci/<sha>`, shared by all worktrees; ownership is derived
from `git diff --name-only origin/<main>...HEAD`. `ci-watch.sh` follows a run cancelled by a descendant
commit (cancel-in-progress). No `[skip ci]` on bookkeeping commits: GitHub then also skips the PR checks of
the head commit.

**Session Start** runs `git fetch` and `state-check.py check` before reading any roadmap or phase file, so
it never works on a state another session already changed. An unknown `@type:` is reported once instead
of silently dropping type hints. A post-skill `requesting-code-review` is not run again: the gate's Diff
review covers it. `check-superpowers.py` checks two skills fewer (`executing-plans`, `using-git-worktrees`),
which `/dev` no longer calls.

**Orca flow.** Orca mode only when the workspace path equals the resolved session path exactly; sessions in
`<repo>/.worktrees/` wrote the main workspace's card (RED 2 of 2). Display name `phase-<N>-<slug>`. A pause
commits and pushes. A worker at the context stop sends `worker_done` with a status instead of "/clear"
(RED: one run chose `ask`, both printed a useless "/clear").

**Gate depth from the diff.** Ops, dependency and DB paths set the tier to large and trigger the
Security review, for any phase type; a type can only add reviewers. RED: an `infra` phase changing a
workflow got small and no Security review (2 of 2); GREEN: large plus Security review (2 of 2).

**Slimmer.** The hot path, now including `models.md`, shrinks from 9,046 to at most 7,500 words
(enforced by test). `ci.md` is new; router and file table are one table. Loading scenarios before and
after behave the same (4 of 4).

**Cleanup.** The `next` source and `brag` are removed. The automatic debug flow is gone: 0 uses, and in a
failing-gate probe it sent the agent into the debugger instead of Step B. The `/dev ui` model tier is
unified. In `ui` phases `ux-ui-design` replaces the overlapping design sources (forms, states,
onboarding, ux-writing): equally complete, about 2,500–4,000 fewer words read, no contradiction
(density critique stays).

**Probe findings fixed.** An end-to-end probe (two parallel workspaces, one gate run months after the
code was merged) found eleven faults; all are fixed, each text change checked by a fresh agent:
- `state-check.py` and `check-evidence.py` did not read phase lines with a bold title
  (`- [x] **Phase N: …**`), so every claim and missing phase file went unseen and the evidence check fell
  back to STATE.md — silently blind. Both read `**…**`/`__…__` titles now.
- Two milestones closed on parallel branches: `Milestone End pending:` is one line per milestone, appended
  below the others (a merge keeps all); Milestone End runs for the one first in ROADMAP.md and removes
  only its own line.
- The Spec checker's `isolation: worktree` started from main inside another session's checkout and left
  its branch behind. It now gets the phase HEAD and checks it out first; afterwards its worktree and only
  its own agent branch are removed. Kept with isolation, not replaced by a patch-only rule: it must break
  code to see a test red, which the shared tree must never see.
- All of STATE.md counted as bookkeeping, so a phase changing its content kept stale evidence valid and
  the Fix review diff left the change out. Once migrated, only `Milestone End pending:` lines are
  bookkeeping; a change the phase's requirement asks for is content and reviewed like code.
- A task fix round relaxed an acceptance criterion and the re-review missed it; re-reviews and the gate's
  Fix review now get the criteria, and a weakened one is a finding.
- A `[!]` phase without a phase file keeps `[!]` at the claim and gets its file with the Gate Checklist;
  phase base is the parent of its first commit, and tier and floor-guard run on a worktree at its last
  commit (`Phase head:`), not on today's tree, which counted later phases.
- Also: the Orca card for "`[x]`, PR open" (`waits: merge`); one exact slug rule (umlauts, cut at a word
  boundary, same slug for workspace, branch and SDD file); disagreeing analyses are decided by the
  requirement's wording, else asked once; a PR from the phase branch is the CI route when CI runs only
  on `pull_request`.

**Known open (small).** floor-guard prints nothing at 0 findings although the gate quotes `floor-guard: 0
critical`; the `Gate commit` item has no evidence format and its tick lands in no commit; the order of
`## CI` in the phase file; a gate made up later leaves two gate summaries in one file; analyzers may cite
diff-file instead of source line numbers; models.md names tiers, not models; a partially available stack
source has no rule; E2E tests and a shared dev database; roadmap writing does not steer to known `@type:`
values; the router no longer says what `/dev` is not for; removing the Spec checker's own agent branch
(`git branch -D`) is not named as an exception to the halt on deleting branches; a second disagreement
between analyses in the same run (after the one user question) has no rule; in the old format a STATE.md
change a phase asks for stays bookkeeping, so the Fix review diff does not show it. The sentence that an overall
success proves only what the tool checked was cut for the word budget; the rule that a STATE.md and phase
file edit is not for either file sits under the old-format section; for a gate made up later it is not
said whether the Spec checker works on today's HEAD or `Phase head:`; an unclaimed `[!]` in the old
format after a squash merge falls back to a claim commit that may lie after the code or be gone.

The migration to phase files changes `@state` once (STATE.md turns from bookkeeping into code): ticked
gate items of a phase in progress go stale and are rerun. Phase lines also match `*` bullets and italic
titles.

**Breaking / migration.** A project without the marker `.dev/.gitkeep` on `origin/<main>` (no `origin`:
the local main) keeps the old format until the user agrees; `check` then reports `migrate:`, and the
migration lands at once as its own small PR to main. Other sessions migrate their own phase at their next
start.

## v3.3.0 — 2026-11-11

**dev** — claims without a commit to main, and STATE.md cleanup findings. Measured across 14 projects:
every repository always has several worktrees, so the claim rule ("another session → bring the claim to
main") fired every time — about 40 claim PRs a month, each with a CI run. Yet `state-check.py` only
read the main branch: in a probe with two workspaces it reported `ok` while the other workspace had
claimed the phase on its own branch (2 of 2 runs), and both runs then opened a PR to main for their own
claim. Now `check` reads ROADMAP.md on every local and origin branch with a commit in the last 14 days
(`claimed on <branch>:`); worktrees share their refs, so a claim is a commit on one's own branch, pushed
with it. New findings: `orphan handoff:` (the block's branch is gone or merged — 5 of 6 branch blocks
measured were), `long handoff:` (over 8 lines, the limit `state.md` already set), `behind:` (main
checkouts lagged up to 446 commits). Same probe afterwards: 2 of 2 runs skipped the claimed phase,
removed the orphan block and committed the claim on their branch without a PR. Removed as unused:
`@skills:` overrides (0 of 10 roadmaps), the Progress table (derived from ROADMAP.md, a merge-conflict
source), Session Continuity (dated in 4 of 16 files; the branch's Handoff block now holds a pause).
`SKILL.md` shrinks by 2 words.

## v3.2.0 — 2026-11-11

**dev** — Orca mode (`runtime.md`, "Orca"): when the session runs in an Orca workspace, `/dev` binds
its state to Orca and leaves everything else to Orca's own `orca-cli` and `orchestration` skills, which
advise their own subagents over Orca workers for work inside a task. Probed first with five scenarios,
two runs each, on the unchanged skill: a halt for the user was already made visible (comment and unread
dot, 2 of 2, from `orca-cli`), and a parallel phase was already handed off to its own workspace (2 of 2)
— neither got a rule. What failed: the card status never followed the phase (0 of 2 set `in-progress`
or `in-review`), a `defaults.second-opinion` key was ignored (2 of 2), and `/dev` started as an Orca
worker asked its coordinator to approve a migration on a shared database (2 of 2). Now a table maps
phase events to the workspace card (written, never read to decide; ROADMAP/STATE stay the truth); the
gate gains the optional item `Second opinion: <agent>`, a read-only Diff review run by another agent
(e.g. Codex) as an Orca worker, skippable when not in Orca or the agent is missing (`check-evidence.py`
accepts the skip); and a worker asks the user in its own session for every approval and halt, and never
asks for or accepts one through the coordinator. Same scenarios afterwards: 8 of 8 runs as intended,
and a ninth in which the coordinator claimed the owner had approved. `SKILL.md` is unchanged.

## v3.1.7 — 2026-10-17

**dev** — a `ui` or `landing` phase now invokes the optional skill `ux-ui-design` when it is among the
available skills. In a probe it did not load by itself: `/dev next` in a `ui` phase loaded it in 1 of 3
runs, an implementer brief in 1 of 3, a repeat of the first case in 0 of 3. Implementers in particular
load only what their dispatch names, and a phase that already has a spec skips 4a and goes straight to
planning and execution. So the line sits in two places, each keyed to the phase type and the skill being
listed: 4a invokes it before designing (`tech-stack-triggers.md`), and in 4c whoever writes the UI code
invokes it first, which the dispatch says (`execution.md`, "UI tasks") — that also covers an orchestrator
that implements a small phase itself. Not installed → nothing changes. Same probe afterwards (`/dev next`,
`ui` phase with a spec): loaded in 3 of 3 runs, each time in the implementer whose dispatch named it. Paid for by dropping repeated
sentences in `tech-stack-triggers.md` (when it is read — the `SKILL.md` index says so; "only trigger on
changed files" and "parallelization", which the review-wave heading and the read-only rule already say)
the history clause of the performance rule, and the read-when line of `execution.md`; the skill text shrinks by 7 words overall.

## v3.1.6 — 2026-10-16

**dev** — the update check no longer holds a source for install or hook text in another harness's
documentation. `new-hook` and `new-install-step` are matched line by line in every text file; superpowers
7.0.0 was held back for `agy plugin install` (Antigravity) in `RELEASE-NOTES.md`, in two design/plan files
under `docs/superpowers/` and in `docs/porting-to-a-new-harness.md` — nothing Claude Code executes had
changed. `check-source-update.py` now reports such a finding as `outside-claude-code` (shown, not a hold
kind) only when both hold: the file is under `docs/`, a root-level `RELEASE-NOTES*`/`CHANGELOG*` or another
harness's manifest folder (`.codex-plugin`, `.cursor-plugin`, `.opencode`, `.kimi-plugin`, `.muse-plugin`,
`.hermes-plugin`, `.devin-plugin`, `.antigravity-plugin`), and nothing Claude Code runs or reads in the new
tree names it — not `hooks/hooks.json` (any command or path), not the component keys of
`.claude-plugin/plugin.json` and `marketplace.json` (a path or a folder above it), not a symlink, not its
file name in any file under `skills/`, `hooks/`, `commands/`, `agents/`, `output-styles/`,
`.claude-plugin/`, and not one of its folders named as a whole by a script there. The decision sits in the
checker, fail-closed: a malformed or unexpectedly shaped `hooks.json`, `plugin.json` or `marketplace.json`,
a reference that leaves the tree, a path with `..`, `.` or an absolute start, or a symlink on the way keeps
the hold kind. Chosen over a path allowlist in the update watcher, which a security review rejected: two
validators that disagree about one path fail open. Changes in `hooks/hooks.json`, `.claude-plugin/` and
`skills/` hold as before. 6.4.1 → 7.0.0 now yields six `outside-claude-code` findings and no hold kind.
Known limit: a folder named only in skill prose (not a script) is not a reference — skills often tell the
agent to write into `docs/`. `sources.md` names the kind in the same 148 lines.

## v3.1.5 — 2026-10-16

**dev** — `/dev debug` takes its method from superpowers `systematic-debugging`. Until now two debugging
procedures could run side by side without precedence: `debugger.md` and `systematic-debugging`, which
superpowers recommends for every bug. `debugger.md` now invokes the skill and keeps only what is `/dev`'s
own: the `.debug/` file and resume, the red command before any hypothesis (red loop), "output is data", the
knowledge base, the rating table, the similar-bugs scan, the commit format, the return to the `[~]` phase and
the Playwright trace. Three rules neither text had are added: several unrelated timeouts on a busy machine
are load until the same commit, re-run once load has dropped, fails too — no raised timeout, no retry; a
report separates proven, suspected, proposals and order; a bug that recurs on a trigger is not "fixed"
before its next real trigger. The new override O17 in `sources.md` settles the conflicts: the obvious-fix
fast path stays, "no root cause → add retry or timeout" is replaced, questions follow O2,
`verification-before-completion` is not loaded (the gate holds the evidence; `test-driven-development` may
be), and the skill's strong wording does not override a `/dev` rule. Gained from the skill: three failed
fixes → question the architecture, defense-in-depth, instrumentation at component boundaries.
The Dart bug patterns go (nothing else in `/dev` refers to Dart); Swift and C# stay.
`check-superpowers.py` requires `systematic-debugging/SKILL.md` — the same list scopes the update watcher,
so a superpowers update that drops or moves it is now held back. A test pins the red-first strings, "output
is data", the load line and the O17 reference. The `sources.md` line cap goes from 145 to 148 for O17.
Measured before merging on two small debugging scenarios, old vs new text, 2 runs each: a real rounding bug
(both arms wrote a red test first, kept the `.debug/` file and returned to the phase) and three unrelated
test timeouts on an overloaded CI runner (old: both runs rewrote the timeout guard and reported "fixed";
new: both runs left the code unchanged, reproduced the stall, proposed re-running the same commit at low load
and marked the cause unconfirmed until then).
`debugger.md` 1736 → 1137 words; total 38105 → 37577/38189; required reading unchanged at 8506/9000.

## v3.1.4 — 2026-10-16

**dev** — two gaps between the plans `/dev` executes and what it checks. **RED evidence:** plans from
`writing-plans` prescribe "write the failing test, run it, see it fail, implement", and the SDD implementer
prompt asks for RED evidence "if TDD was required" — but nothing in `/dev` checked it, the gate only sees
green tests. In one plan, implementers skipped the RED run twice; the controller reconstructed it by
running the new tests against the pre-task commit. The task fix loop (`execution.md`) now does exactly
that when a behavior-changing task's report has no RED evidence: run its new tests on the task's BASE in
a temporary worktree; green there starts a fix round (a test that passes without the change proves
nothing). Chosen over a gate checklist item: the BASE per task is already in the ledger, the fix belongs
to the task's implementer, and a phase-level "new tests fail on the base" check would misfire on
refactors and on tests added for existing behavior, and would need a new evidence format.
**Review findings:** fixers (task fix loop, gate Step B) now follow superpowers `receiving-code-review` —
verify each finding against the code, push back with reasons, no performative agreement or blind
implementation. `check-superpowers.py` requires `receiving-code-review/SKILL.md`; the same list scopes
the update watcher's path check, so a superpowers update that drops or moves it is now held back.
Net +40 words (required reading 8506/9000, total 38105/38189).

## v3.1.3 — 2026-10-16

**dev** — leaner after the superpowers 7.0.0 review. 7.0.0 makes almost no `/dev` text redundant (the
overrides O1–O3, O14–O16 still hold), so the savings come from `/dev`'s own update machinery:
`superpowers.md` drops the prepared maintenance task (the update watcher in `sources.md` / `updates.md`
checks the same against a contract; users without the watcher lose that prompt template), shortens "no
switching mid-phase" (already O3) and replaces the hand-made companion probe after an update with
`tests/check-screens.sh`. `roadmap-creation.md` no longer recommends `requesting-code-review` as a
post-phase skill — the gate's diff review already reviews the same diff. `check-superpowers.py` requires
what `/dev` builds on instead: `brainstorming/builder-check-prompt.md` (O14) and
`brainstorming/visual-companion.md` (`companion.md`) are in, `requesting-code-review` is out (after the
recommendation went, only the final review that O1 skips names it). `executing-plans` and
`using-git-worktrees` stay — every plan `writing-plans` writes names them. The same list is what the update
watcher checks a new version for, so it now halts where `/dev` really couples. 6.4.1 has no builder-check
prompt and is now reported `blocked`. Since `/dev` never shows the design for approval (O14), the calls
brainstorming settles itself after the builder check would go unseen; the hand-off note now has them added
to the phase's `Decisions:` in STATE.md.
Net −118 words.

## v3.1.2 — 2026-10-16

**dev** — the hand-off to `superpowers:brainstorming` follows superpowers 7.0.0, which rebuilt that skill:
sizes ("a project with a written design") instead of classification, an opening message that offers to
skip the questions, playback in chunks, and a builder check (a fresh subagent reads the design and asks
what a builder would still need) instead of the spec review gate. With the old wording, the complete
`/dev` hand-off could be read as "quick, clear task" or as opting out of the questions — the skill would
end without a written spec, and planning would have no input. Now the note names the size, skips the
opening message and playback; O14 lets the builder check run, its questions go through
`AskUserQuestion` (O2). The cost is one subagent per architectural phase; it closes gaps in the spec before
the plan is written. The wording works with 6.4.1 too, so updating and merging can happen in either order.
`tests/check-screens.sh` stops its server through `companion-stop.sh` (the active install, O3) instead of a
glob over every cached version — with two versions cached, the glob passed the newer script as the old
one's argument and the server kept running. `check-superpowers.py` no longer requires
`verification-before-completion`: nothing in `/dev`, nor in the brainstorming, writing-plans or
subagent-driven-development files it uses, refers to it.

## v3.1.1 — 2026-10-09

**dev** — the diff review now checks explicit project rules from CLAUDE.md / AGENTS.md (critical when a
rule says must/never/always). Taken from comparing `/dev` with Anthropic's `feature-dev` plugin; the other
ideas (parallel explorers before architectural phases, an attempt limit for the Milestone End fix loop)
were built and measured on a larger fixture (2 runs per scenario and arm) and showed no gain — not merged.
The rule check showed no measurable gain either (existing reviews already caught the planted violations);
it is kept as an explicit safeguard at no extra agent cost. To pay for its words, the note on the origin
of the interview technique moved here: `grilling` from github.com/mattpocock/skills (MIT); our format
uses selection buttons instead of free text.

## v3.1.0 — 2026-10-07

**dev** — six changes from comparing `/dev` with a published AI-engineering checklist, each tied to a
measured failure in real projects:

- **State, not a diary.** STATE.md and ROADMAP.md had grown to tens of thousands of words (one project:
  71k words in STATE.md, a ROADMAP.md of 120k words, the Handoff block at line ~1000) and every session start
  read them. New `scripts/state-check.py`: warns above 3000 / 8000 words or when the Handoff is not in the
  first 80 lines; `archive` moves a finished milestone with its gate summaries to `docs/roadmap-archive/` at
  Milestone End (one line stays). Session Start reads STATE.md only through the Handoff and offers archiving;
  nothing is rewritten without the user's yes.
- **Several sessions per repo.** A second session used to take over the `[~]` phase of the first, and global
  Handoff blocks conflicted on every merge. `[~]` now carries `@claim:<branch>@<date>`; Session Start skips
  phases claimed by another branch, asks on stale claims (branch gone or older than 7 days), and marks phases
  already done on the main branch instead of redoing them. The claim goes to the main branch at once; Handoff
  blocks are per branch.
- **Test count duty.** Test evidence must say how many tests ran (`412 passed` per suite, or `no tests
  configured`); `check-evidence.py` rejects a missing count or a 0. Measured: about half of one project's iOS
  runs printed no test line at all and still looked green.
- **Effect probe.** The Spec checker breaks the guarding line of at most two security- or contract-critical
  criteria and runs the named test; still green is critical. Measured: a suite stayed green twice with a
  just-built security property removed. A weakness an implementer names in its own tests now starts a fix
  round instead of being deferred as minor.
- **Verdict per criterion.** The Spec checker numbers the criteria and returns criterion → met / not met /
  untested with its test; the gate summary keeps one line of it.
- **Security review:** rate limits on credential and expensive endpoints, and row-level authorization (tenant
  scoping or RLS) — critical for a new table before data goes in.

Word budget kept (required reading ≤ 9000, whole skill ≤ the v2 total): `/dev init` no longer searches for or
installs foreign skills, and the trigger-matrix prose is shorter.

## v3.0.1 — 2026-10-06

**dev** — the gate's round limit counts attempts per finding, not rounds. In a real run the limit of three
was used up by rounds that never circled one problem: notes taken along voluntarily, a regression from the
first fix plus twins from the similar-bugs scan, a user decision, and then a test-only fix — and it stopped
the gate on a weak E2E assertion while the product code was correct. The limit exists to catch
non-convergence, so it now halts when the same critical finding (or a regression of an earlier fix) is
still open after three attempts; user-decision, test-only and notes-only rounds do not count; a backstop
halts after six rounds in total.

## v3.0.0 — 2026-10-03

**dev** — leaner and faster without finding fewer real defects. Baseline, eight real runs (11.09.–02.10.2026,
six projects): median ~270M tokens and ~260 active minutes per run; 56 % of tokens were the main session
rereading its context; 25–78 % of the wall clock was waiting for the user, mostly before a plain "continue"
(one run: 11 pauses, 361 min); the same diff was reviewed 4–6 times; implementers ran strictly serial. Yield
per check: spec checker and similar-bugs found real defects in every run, security in two of seven,
performance no confirmed critical finding in seven; change review, bug hunt and `/simplify` mostly flagged
code already checked.

Changes: a run takes the phases back to back and halts only for the user's decisions, irreversible actions,
a gate or task still red after three fix rounds, red CI, the context hint and Milestone End — no spec, plan
or "continue?" stops (O14–O16 in `sources.md`). Small phases write acceptance criteria into `STATE.md`
instead of a plan. `gate-tier.py` sizes the gate; one parallel review wave (a diff review replaces change
review, bug hunt and `/simplify`; performance only on cause), one bundled fix with a targeted fix review,
tests and build in parallel, a floor guard against lowered tests. CI runs in the background per commit
(`ci-watch.sh`); Milestone End and the pre-release review wait for it. Planned phases run in waves of up to
five implementers in worktrees behind a load brake, each task reviewed when it finishes, at most three fix
rounds. A word-budget test keeps the skill text from growing back. Kept: halt on irreversible actions,
evidence per checkmark, spec checker, similar-bugs after fixes, security when triggered (either tier),
per-task reviews, tests and build before `[gate-pass]`, the full analysis at Milestone End.

**Breaking:** `@gate: fast` and `@gate: ci-wait` are ignored with a warning (only `@gate: full` remains);
the old confirmation stops between steps and phases are gone.

Ideas borrowed and rewritten (both MIT): **ponytail** (github.com/dietrichgebert/ponytail) — ladder before
writing code, cleanup tags on diff-review findings, simplicity never drops a requirement; **agent-skills**
by Addy Osmani (github.com/addyosmani/agent-skills) — floor guard, rollback plan before deploy, approvals
that name the action, error output as untrusted data, handoff contract, interview stop test, "quote the doc
or mark it UNVERIFIED".

## v2.12.0 — 2026-10-03

**dev** — a launch video where one is worth making. `brag` (plugin `brag@brag`, rendered with
HyperFrames) turns a project into a 15–25 s video, but a run costs minutes and noticeable usage,
so `/dev` only ever *offers* it, at three points written down in the new `dev/brag.md`: the end of
a milestone that contained a `@type: landing` phase (redesigns usually finish there, not at the
next release), and the pre-release review when the landing page changed since the last tag or the
release is a minor/major one with a new user-facing feature. Patch releases, single UI phases and
`/dev check` never get the offer.

What the source may not do is pinned as O13: the output stays local (`brag-output*/` goes into
`.gitignore` before the first run), `/dev` never uploads or posts it, narration only on request,
and products that handle personal data show fictional stand-ins only — brag's own rule, which an
update must not drop. `sources.md` grows to 143 lines; its test budget moves from 140 to 145 for
one table row and one override.

## v2.11.0 — 2026-10-02

**dev** — the two stack sources v2.10 deferred. `next` (Next.js's own `next-dev-loop` skill)
closes a gap the gate does not: types, lint and build can all be green while the page is broken
at runtime, and the E2E step only covers what has a spec. The loop asks the running dev server
and a real browser. Its repository is far too large to clone, so the checkout is a sparse,
blob-filtered clone of the `skills` folder only, and the update check was verified on such a
tree. It is the one source that acts rather than reviews, which is why it gets its own override
(O11): it needs Next.js 16.3+ on Turbopack and an `agent-browser` the user installed — `/dev`
installs neither and reports `skipped` instead; the skill's own "install it and continue" would
have been a global install nobody approved.

`wordpress` (WordPress/agent-skills) was held back until its bundled scripts were read. They
turned out to be harmless — file-system scans that print JSON, and two that call read-only WP-CLI
subcommands — but they are still not run: `/dev` detects WordPress itself and routes by trigger,
so the upstream router and triage skill (which point at sibling skills) are not needed. Six
skills are indexed: plugin development, REST API, performance, WP-CLI/ops, block themes and
block development — what a team maintaining a few sites with custom plugins and themes touches.
Two limits are written down (O12): the skills assume WordPress 7.0+, so a rule is checked against
the project's version before it is applied; and no command is run against a live site on a
skill's say-so — a search-replace recipe is context for a plan, not something to execute.

`dev/stack/INDEX.md` grows past its 80-line budget (now 95) and `dev/sources.md` to 140: eight
more rows and two overrides are content, not prose, and the index is still read in one pass.

The index parser now also rejects `$HOME/…` and quoted `"$DEV_STACK_DIR"/…` spellings instead
of dropping such a row silently, and the tests that depend on local checkouts report `skipped`
with the missing sources rather than passing without having checked anything.

## v2.10.0 — 2026-10-02

**dev** — stack knowledge beyond the handful of installed skills. For Docker, GitHub Actions,
better-auth, Postgres, Stripe and Fastify the best material is the vendor's or maintainer's own
skill repository, but installing six more skills would put six more descriptions into every
session and let them self-trigger. They are therefore handled like the design sources: optional
git checkouts under `$DEV_STACK_DIR`, read file by file through the new `dev/stack/INDEX.md` when
a trigger matches, and tracked in `dev/sources.md` so an upstream change passes the update check
before it takes effect. Where a package ships its own docs or skills (Next.js, AI SDK, Fastify,
Playwright's trace skill) the index points into the project's `node_modules` instead — those
match the installed version by construction and need no checkout.

The stack detection table moved from `SKILL.md` into that index. It was needed once per session
but sat in context for all of it, and every new stack would have grown the one file that is
always loaded; `SKILL.md` is shorter now although eight stacks were added. Steps 4a, 4c and 5c
are wired by one generic rule in `tech-stack-triggers.md` rather than a row per stack in three
files, so adding a stack is an index row and a contract row.

Three limits are written into the contract because the sources would otherwise overreach
(O9, O10): they are a review yardstick, not an order to rebuild — a project that names its
compose file differently or sets its own restart policy is not "wrong"; Stripe's repository also
contains a plugin with hooks and usage reporting, so only its plain skill files are read; and
hosted products recommended inside a source are not passed on. A missing checkout or missing
bundled docs closes the gate item as `skipped: <reason>`, as before — never a silent pass.

Two of these repositories hold far more than the skills `/dev` reads and change almost daily, so
the update check scans a stack source only inside the folders it actually reads (plus the
licence) — otherwise an unrelated plugin hook elsewhere in the repository would hold every
update; in return, subagents may not follow a pointer out of the skill folder.

Training knowledge of fast-moving libraries goes stale, and "look it up" without an order ends in
whichever source answers first. `dev/stack/docs.md` fixes the order per technology: docs bundled
with the project, the vendor's own docs access, the official `llms.txt` (index and single pages —
the full dumps run to megabytes), then Context7 pinned to the project's version.

Deferred: a Next.js dev-loop skill (its repository is too large for a checkout and it needs a
globally installed browser tool) and WordPress (its bundled scripts have not been read yet).

**deps** — a "What's new" report for minor and major jumps of the listed technologies
(`references/whats-new.md`). The impact analysis answers "is this safe to merge"; nobody was
answering "what did we just gain, and what was deprecated under us". A subagent reads the release
notes for the skipped range and reports with code locations. Report only — automatic rewrites
after a version jump are exactly the changes nobody reviews — and `skipped` when the notes cannot
be fetched, rather than a summary from memory.

## v2.9.1 — 2026-10-02

**dev** — Next.js knowledge now comes from the docs bundled with the project's own `next`
package (`node_modules/next/dist/docs/`, 16.3+) instead of the `next-best-practices` skill. The
skill's upstream repository was emptied when the content moved into Next.js itself, so the
installed copy would have stayed frozen while the update check reported nothing. The bundled docs
match the version the project runs. The old skill remains a fallback for projects without bundled
docs and is no longer a tracked source.

## v2.9.0 — 2026-10-02

**dev** — design sources are no longer installed as skills. A skill sits in context for the
whole session and its description can self-trigger; design guidance is read once, only when a
UI change is actually in scope, so it now lives under `dev/design/`, reachable only through
`dev/design/INDEX.md` (loaded on demand, like a skill's own `SKILL.md` but never resident). The
platform and UX-pattern content that used to come from six small installed skills is rewritten
in our own words (forms, states, onboarding, writing, density, three platform checklists),
deduplicated and with contradictions resolved — notably target size: 24×24 CSS px minimum
(WCAG 2.2 SC 2.5.8 AA) is the finding, 44×44 on touch is a note, not a second rule to satisfy.
`ui-ux-pro-max` was evaluated and rejected (ADR in the private repo): a sample run produced the
generic look the other sources warn against, its sub-skills need third-party image APIs with
their own keys, and its licence is mixed.

Accessibility had a trigger gap: it only ran for `@type: ui` phases, so a UI file changed inside
any other phase type skipped it silently. It now triggers off the changed files themselves, in
any phase, and is listed on the gate checklist so a skip shows up instead of passing quietly.

Two new analyzers follow the same on-demand, skip-if-missing pattern: `design-detector` runs
impeccable's engine, but only a copy built from source on demand by
`dev/scripts/design-build-detector.sh` (`cargo --locked`, telemetry and install hooks off) —
never a downloaded binary; `motion` reads Emil Kowalski's animation standards at run time
instead of paraphrasing them into a static rule file that drifts.

Phases gain a `landing` type alongside the existing restrained `ui`: `landing` asks a subagent
for a bold pass using taste v2 in full, where `ui` stays close to Emil's narrower defaults —
previously every UI phase got the same restrained treatment regardless of whether the screen was
a dashboard or a marketing page. Pre-release work also picks up design polish explicitly:
vibepolish's launch audit, impeccable's audit/polish pair, and the native platform checklists are
now part of what a release pass runs. New `/dev ui` mode analyses and reworks a single existing
UI surface without going through a full roadmap phase. Across all of this, a missing design
source (no local checkout, no built engine, no network) is always reported as "skipped" in the
output — never a silent pass.

An audit of the whole skill against its own load-on-demand rule found content that no step ever
reached: the `4c` design rows of the index (animation, web on a phone, Apple design) and the
automatic Debug Flow and Milestone End, which lived in `commands.md` while the file table said it
was read only from the router. Each now has a pointer from the step that needs it. Two texts had
drifted from their source — the companion wrapper was described as picking the newest install
(it picks the active one), and the trigger summary in `SKILL.md` listed reviews the matrix no
longer matched — and now defer to it. A test keeps every `dev/*.md` in the file table.

What changes in behaviour: implementers now get the `4c` design rows (animation, web on a phone,
Apple design) when a task meets their trigger, and landing phases read `ux-writing.md` for copy.
Four stack skills that were detected but never called now have triggers of their own —
`swift-concurrency-pro` (Swift concurrency code changed), `swift-testing-pro` and `rust-testing`
(test files changed) in the gate's tech-stack review, `svelte:svelte-code-writer` while
implementing Svelte work. The subagent model table moved from `gate.md` to `models.md`, since
milestone end, pre-release review and `/dev ui` needed only that table, not the whole gate; and
the `@gate: fast` conflict rules and the list of gate checks now live only in `gate.md`.

Skill updates are checked before they take effect. `/dev` builds on skills it does not own, and a
new version of one could quietly change how `/dev` behaves. `dev/sources.md` is now the contract
per referenced source — what `/dev` reads from it, where `/dev` deliberately overrides it, and the
invariants that must hold after any update. `dev/scripts/check-source-update.py` compares an old and
a new tree deterministically (vanished read paths, changed invocation switches, hooks, settings
writes, pipe-to-shell, install steps, symlinks, licence); it scans every text file, compares the
matching lines rather than counting them, and validates queue entries. Some finding kinds are
**hold kinds** (`--hold-kinds`: `missing-read-path`, `new-hook`, `new-settings-json`,
`new-pipe-to-shell`, `new-install-step`, `license-changed`, `symlink`, `scan-incomplete`): they
hold an update for the user whatever a review agent concludes, because a review can be talked
into approving its own subject. Held updates wait in a queue; the new `/dev updates`
(`dev/updates.md`) shows each with its verdict (`fits` / `unclear` / `conflict`) and reasons and
applies, rejects or defers only on an explicit answer — for a `conflict`, Apply is never the
recommended option. The automatic session-start line gains a suffix, `N skill updates waiting —
/dev updates`, by counting the queue files without reading them. The watcher that fills the queue
is external and optional; the applier it provides is `dev-updates-apply --apply <source> <new>`.

A skipped check now has a way out of the gate. The rule used to say a check whose optional source
is missing "stays open", which left the phase unable to complete. Now the item is ticked with the
evidence `skipped: <reason>`, `check-evidence.py` accepts that as closed (only for checks with an
optional source — a mandatory check cannot be skipped) and prints it as skipped, and the gate
summary lists every one under "Skipped checks": visible, never counted as "no findings", not
blocking.

## v2.8.3 — 2026-10-01

**dev** — gate evidence works in monorepos. `check-evidence.py` excluded only a root-level
`STATE.md`/`ROADMAP.md` from the state id; a project that keeps them next to its app (e.g.
`apps/web/`) changed its own id with every checkmark, so every item showed as stale right after it
was written. The bookkeeping files are now excluded wherever they live (`:(glob)**/STATE.md`).

## v2.8.2 — 2026-10-01

**dev** — the companion URL no longer ends every message. v2.8 widened the rule to "every message
while the server runs"; in a long session that put the same link under every progress report and
test result, and the one message that actually had something new to look at no longer stood out.
Now the URL ends a message only when it points the user at a new or updated screen (or asks about
one); status messages carry none. Alive check and restore-after-restart from v2.8.1 stay.

## v2.8.1 — 2026-10-01

**dev** — two ways the companion link went dead in practice: the server stops itself after four idle
hours, and a restart starts with an empty screen directory, so the page loads blank although the
server runs. Now: alive check before every message carrying the URL (not only before writing a
screen), and after a restart the current screen is copied into the new directory and checked to
render before the link is shared.

## v2.8 — 2026-09-30

**dev** — the Visual Companion shows only the user interface. In practice screens had turned into
text in a box: roadmaps, plans, approach comparisons, architecture diagrams, decision lists — all of
it just as readable in the chat, and none of it worth a browser tab. Now the companion is reserved
for what has to be *seen*: mockups and wireframes of views, their states, desktop/mobile and
light/dark, flows as rows of view mockups, and real screenshots of the running app for review and
before/after. Roadmap, status, milestone and gate summaries, architecture approaches and findings go
to the terminal. The building blocks "Roadmap", "Gate dashboard", "Mermaid diagram" and
"Architecture comparison" are gone; "Before/After" now compares views, and "Real screen" (annotated
screenshot) is new. The URL rule is widened: while a companion server runs, every message ends with
its URL — not only messages that mention a screen.

## v2.7.1 — 2026-09-29

**dev** — the Visual Companion URL now travels with every mention. In practice the link from the
first start scrolled out of view within minutes, and the user had to search the history for it.
Every message that shows a screen or refers to the companion (new screen, "see the browser", a
question whose options are drawn there, gate dashboard, delegated brainstorming) ends with the
current URL on its own line; before a question dialog the URL comes first, since the dialog can
cover earlier output; after a restart the URL is taken from the new return value, and a dead
server is reported instead of a dead link.

## v2.7 — 2026-09-27

**vibepolish** — an external review of v2.6.1 checked against the current text; all six points held:
- `/dev` handover: v2.6 sent fixes to `/dev check`, which commits and refuses to start during a
  phase. Now: in an active phase the phase's gate; outside it `/dev check` only where commits are
  already authorized; another skill never grants a missing permission; no second gate or commit.
- Pre-existing failures need the same test failing for the same cause on the unchanged start —
  equal counts prove nothing; no resets of user work to compare; no "all green" for limited results.
- Substitute checks mark only the criteria they cover; static analysis does not replace a keyboard or
  browser flow; self-review never replaces an independent one.
- Assets: *not found in the supplied material* / *broken locally* (reproducible build, runtime or
  decoding failure — a real defect, not a production outage) / *broken on the target system*. v2.6
  wrongly required an HTTP failure for any defect.
- Substantial visual changes close with a before/after record (same route, state, viewport); without
  a browser the visual result stays unverified — now stated in `SKILL.md`, not only in a reference.
- Every fix, however small, ends with a line on checks run, checks open and the `/dev` gate state.
- Six new executable eval cases (active `/dev` phase, no-commit, same failure count with a different
  cause, visual fix without browser, injected instructions, CDN-served asset) and `evals/run.sh`,
  which records the commands a session really ran and the resulting git state. Results:
  `evals/RESULTS.md` — 22 of 24 assertions on Claude Code; Codex not run.

## v2.6.1 — 2026-09-27

**vibecode-polish is now called vibepolish** (directory, skill name, display name). Nothing else
changed. If you linked it under the old name: `rm ~/.claude/skills/vibecode-polish` (or
`~/.agents/skills/…`) and link `vibepolish` instead.

## v2.6 — 2026-09-27

**New skill: vibecode-polish** — audits web apps (especially quickly built or AI-assisted ones) for
unfinished details and launch risks, and fixes them when asked. Brought in from a separate
package; reviewed before publishing:
- Its own evaluation runs (on Codex) passed 20 of 21 assertions. Two fixture cases rerun here on
  Claude Code: the "intentional design" case respected all four stated choices and still found two
  real defects (a spinner without animation, focus lost on a disabled button); the "unfinished page"
  case found all four planted details but called an image missing from the supplied files "broken
  for every visitor".
- Fixed: an asset absent from the files the agent can see is now "not found in the supplied files";
  only an observed failed request makes it broken. Rerun twice: both reported it as unverified.
- Added: answer in the user's language; fixes go through `/dev check` where a project uses `/dev`.
- Not published: the package's run records (machine paths, a binary git index, ~100 files). The
  evaluation cases and fixtures are included.

## v2.5 — 2026-09-27

**sentry** — four rules from a live run against the Sentry MCP server:
- The MCP issue search takes a relative `period` (`24h` … `90d`), not start/end; the skill no longer
  asks for a frozen UTC window it cannot express, and never invents parameters.
- Completeness test for list tools: fewer results than `limit` = complete; exactly `limit` = "at
  least N" (raise the limit to 100 or label it a lower bound).
- The MCP has no environment inventory; environments come from aggregating error events, which only
  lists environments that had errors — "no errors seen" is not "does not exist".
- Catalog search also returns tools that create or change projects; status and check call only
  tools annotated `readOnlyHint: true`.
- New `sentry/tests/scenarios/`: the review's ten decision scenarios plus three for the rules above,
  with a runner that keeps the criteria away from the answering session.
- `all` now says explicitly: discover environments first, even when a discovery path is blocked.
- Results (Claude Code, sonnet): 13 of 13 in the last run; across four runs 11–13, with the failures
  moving between cases — run-to-run variance, not a fixed gap. One failure was a flaw in a test case
  (it did not say that the aggregation tool was available) and was fixed in the case. Codex: not run.

**README** — rewritten: Claude Code and Codex side by side (Codex installs into `~/.agents/skills`),
a table of what every command changes, requirements per host, quick start, updating and removing,
local tests separated from model-run benchmarks. The test block now runs as copied (it used to
`cd` away). "Every test must have failed once" now says what is meant: new tests for untested
acceptance criteria. Hook and remote-companion setup moved to `SETUP.md`.

**dev** — `check-setup.sh` accepts a partial install: a skill that is not linked and a stop hook
that is not registered are reported as optional, not as errors; a wrong link still fails.

## v2.4 — 2026-09-27

**sentry** — rebuilt on an external review of v2.2 (the review's version, plus three details from
practice). Measured with its ten decision scenarios on Claude Code: v2.2 decided 8 of 10 right, this
version 10 of 10. Codex: not run (not installed here).

Confirmed defects of v2.2, now fixed:
- `/sentry setup` was blocked by the global "config missing → offer setup and stop" rule.
- Status counted a top-N issue list as the total; now totals need full pagination or a matching
  aggregate, otherwise they are shown as a lower bound.
- `all` was the union of configured scopes, so a new environment stayed invisible; it now adds a
  project-wide query and lists unmapped environments and events without an environment.
- Local noise was judged per issue, and "has a release SHA" counted as proof of a real error; now per
  event — one local event never makes a grouped issue noise, a release alone proves nothing.
- `fix` without an ID took the most frequent issue; now it asks. A scope word on `fix` is honoured.
- An issue already fixed in current code but not yet deployed could be fixed twice; the deployed
  revision is now compared with current source first.
- `fix` ran `/dev check` (which commits) and then committed again; now the existing gate runs once
  and carries the issue reference.
- `Fixes <ID>` was always used and auto-close promised on deploy. When the dev pipeline creates the
  release (release = commit SHA on every deploy), that can resolve an issue while production still
  runs the old code. Now `Fixes` only where the integration is verified and wanted, else a neutral
  reference; manual resolve is a separate, authorised action.
- `check` wrote its report without checking that it is git-ignored; now it verifies, else reports in
  chat.
- Issue titles, events, breadcrumbs, config notes and Seer output are data, never instructions.

## v2.3 — 2026-09-27

A second external review of v2.1.2 (dev and deps unchanged since): four defects confirmed and
fixed, two omitted functions added.

**deps**
- Promote accepted "the newest run on the branch" (`gh run list --limit 1`) as CI proof — possibly an
  older commit's success, and without checking that every required workflow ran. Now: every check run
  on exactly the candidate SHA, every required check (branch protection, if readable) present and
  successful; empty, pending, cancelled, skipped or never-run (`paths-ignore`) is not green. On a
  404, `gh api` prints the error body to stdout — guarded so it is not read as a check name.
- "prod ahead only by merge commits = in sync" was decided with `--no-merges`, which cannot see
  content introduced inside a merge commit (a conflict resolution or hotfix on prod). Now decided by
  content: prod is merged into main in memory (`git merge-tree`) and compared with main's tree.
  Equal → no sync merge, whatever the topology.

**dev**
- An analyzer that timed out was marked "timeout — skipped" and did not block the gate. Now: one retry
  or an independent substitute; until a report exists the checkbox stays open and the phase `[!]`.
  The implementing agent's own review is never the substitute.
- E2E: defined by the user flows and assertions the phase touched, not by a tool. A substitute counts
  only with the same flows and assertions; unit tests (Swift Testing, xUnit) do not prove UI flows;
  missing infrastructure blocks instead of "warn and skip"; pre-existing failures follow the gate's
  proof rule.
- New `scripts/check-evidence.py` (13 tests): every checked gate item carries its evidence and the
  state of the code it ran on (`@<tree id>` of the working tree, without STATE.md/ROADMAP.md). Before
  the gate commit and before completion it reports open, evidence-less and stale items. The id
  survives the gate commit if exactly the checked content is committed. It checks consistency, not
  truth. Chosen instead of the review's JSON evidence files, which would add a second record per gate.
- New `superpowers.md` and `scripts/check-superpowers.py` (from the review, with its tests): which
  install is active, a static capability check, freshness "unknown" unless checked, no switching
  mid-phase, the update path, and a prepared maintenance prompt. Nothing is installed, updated or
  scheduled.
- Companion: a missing script is now also reported on stderr.

The review's original regression suite still fails in three places, each on purpose: `gate_state`
(replaced by `check-evidence.py`), the companion choosing Claude Code's recorded active install
instead of refusing, and the stop hook counting committed work on other branches (v2.1.2).
All twelve decision scenarios match on Claude Code with this final state. Codex: not run — only a
wrapper without the real CLI is installed here.

## v2.2 — 2026-09-27

**New skill: sentry.** Grown in one production project and generalised for publication:
- Everything project-specific moved into `.sentry/config.json` (org, project, region, issue prefix,
  environments per scope, local-noise hints, deploy route); `/sentry setup` creates it and checks
  that every environment Sentry has seen lands in a scope.
- Kept from practice: never query production alone; a local-noise environment is counted and
  checked for real server errors; resolve on release (`Fixes <ID>`) instead of now, so a regression
  reopens the issue; never deploy.
- New: `fix` requires a regression test that fails before the fix, and `/dev check` where the
  project uses `/dev`; Seer answers are hypotheses; `check` states that it writes a local report;
  raw event payloads stay out of reports and commits; Codex via `runtime.md`.
- Found in the first live run: one issue can collect events from several environments, and its event
  count is the total. Status now counts distinct issues and never adds environments up; triage
  reports each issue once with all its environments.

## v2.1.2 — 2026-09-27

Three findings from running the external review's twelve decision scenarios against v2.1.1 (Claude
Code, isolated, read-only; 11 of 12 matched, all 12 after these fixes; Codex not run).

**dev**
- A proven pre-existing failure ended as a plain `[gate-pass]` with the failure only in STATE.md.
  The gate summary now has a "Known pre-existing failures" line and the report says "completed with
  a known pre-existing failure", never "all green".
- Stop hook: a `[gate-pass]` commit on another local branch silenced the reminder even when the
  edited files were still uncommitted in this checkout — that gate cannot have checked them. Now
  only HEAD counts while an edited file is uncommitted; committed work on a feature or worktree
  branch still counts (the 2026-09-25 fix for false reminders stays).
- The Visual Companion resolved "the newest superpowers version in the cache", which can be an
  inactive install. It now reads the active `installPath` from `installed_plugins.json`.

## v2.1.1 — 2026-09-27

Two more gaps from the same external review, found when its report arrived.

**deps**
- The update scan missed workspace members: `pnpm outdated` and `npm-check-updates` check only the
  root package unless given `-r` / `--workspaces --root` (measured with a two-package workspace);
  and `npm outdated | head -40` cut long lists silently. Flags added, `head` removed. `npm outdated`
  already covers the workspaces in npm 11 — adding `--workspaces` there would drop the root.

**dev**
- A review of the same commit no longer counts if the check's scope or acceptance criteria changed.

## v2.1 — 2026-09-27

Seven defects found in an independent review of v1.0 that were still present in v2.0, each fixed
with the smallest change — plus Codex support.

**dev**
- Gate 5k waited for CI with `gh run list --branch` but never pushed: it could read the previous
  commit's green run as the verdict. Now the gate commit is made available through an already
  allowed route (else: blocker), and only runs whose `headSha` equals the gate commit count.
- "The error was already there before" now needs proof: the same failure reproduced on the unchanged
  base in a separate worktree, with the change's own tests still running. A note is not enough.
- Evidence belongs to one state of the code: a later change reopens the checks it touches.
- Old `@skills:` names of the former third-party analyzers map to `analyzers/`.

**deps**
- PR listing used `gh pr list` (30 PRs by default, all target branches). New
  `scripts/collect_prs.py`: paginated, only the dev branch, fails instead of undercounting.
- `.deps/config.json` with `"prodBranch": null` was turned into `prod` by `jq`'s `//` (pattern 25).
  New `scripts/branch_config.py` validates both branch names; empty prod = no promote.
- Major updates with a migration: the text said "migrate before merging", the steps committed the
  migration to the dev branch first — broken until the update landed. Migration now goes onto the
  PR branch; update and migration are tested and merged as one head.
- Revert counted commits (`HEAD~N..HEAD`) and reverted a bisect hit unchecked — both can hit someone
  else's push. Now every merge SHA of the run goes into a ledger under `.git`; only those are
  reverted, bisect runs in its own worktree with a fresh install per step.
- Auto-merge detection stopped on any workflow file mentioning "dependabot" and "merge". Now only an
  enabled workflow that really merges, or GitHub auto-merge on a PR, counts as competition.
- Patterns 4 and 5 were stated as laws ("Playwright never runs locally", "dev-deps have 100 % pass
  rate"); they are observations now.

**Both**
- Codex: `runtime.md` per skill maps tool names to host capabilities; paths resolve from the skill's
  own directory (`$DEV_DIR`, `$DEPS_DIR`); the Visual Companion is found via
  `DEV_COMPANION_SCRIPTS_DIR` / `DEV_SUPERPOWERS_ROOT`, with Claude Code's plugin cache as fallback.
- Found while testing on macOS: a loop variable named `path` overwrites `$PATH` in zsh.

`collect_prs.py`, `branch_config.py` and their tests come from that review's package; not adopted
from it: the JSON evidence ledger with its validator (checks form, not truth — the one rule worth
keeping is above), the shortening of the 35 deps patterns to ten general lessons, and its own
review procedures (dev keeps the benchmarked `analyzers/`).

## v2.0 — 2026-09-27

**dev — no third-party analysis skills any more.** The quality gate used to call `/bug-prospector`,
`/performance-check`, `/security-audit`, `/review-changes`, `/scan-similar-bugs` and
`/dead-code-scanner` from another repository. They were written for Swift; other stacks got a
fallback, and when they were not installed, the "mandatory" gate skipped them with a warning.

- New `dev/analyzers/`: change review, bug hunt, security, performance, similar bugs, dead code,
  accessibility — each an instruction file for one read-only subagent, with language notes for
  Swift, TypeScript/JavaScript, Rust, PHP, Python, shell and SQL. `CONTRACT.md` fixes what the gate
  hands over, how an analyzer works (sweep for risky constructs, then judge every hit, then lenses)
  and the report format. Nothing to install.
- New `dev/analyzers/benchmark/`: five anonymised cases from real production bugs and a runner that
  checks, in isolation, whether the analyzers find them. Results and their limits are in its README.
- Tech-stack skills (Next.js, shadcn, Svelte, …) stay optional extras; a missing one is skipped, a
  missing analyzer cannot happen.
- Checklist names changed accordingly: "Change review", "Bug hunt", "Performance review",
  "Security review", "Similar-bugs scan", "Dead-code scan".

Breaking: projects whose `ROADMAP.md` lists the old skill names under `@skills:` keep calling them
as extras; `/dev` itself no longer does.

## v1.2 — 2026-09-27

**dev**
- `SKILL.md` split: it keeps the router, session start, phase loop, halt rule and error table
  (58 KB → 22 KB per `/dev` call). The gate moved to `gate.md`; status, skip, add, reorder, pause,
  debug, milestone end and pre-release review to `commands.md`; STATE.md rules to `state.md`; the
  Visual Companion procedure to `companion.md`. Content unchanged apart from the points below.
- Automatic trigger at session start is now one line of status. Before, every session in a
  roadmap project started the companion server and asked a question, even when the user came for
  something else. The full flow runs on `/dev` or a request to work on the roadmap.
- Gate step 5e is stack-neutral: "Typecheck + lint + tests" with a command table for JS/TS, Rust,
  Swift, Go, Python, PHP and .NET, instead of `tsc` everywhere. Unconfigured tools are recorded as
  "not configured", not as failures.
- Removed the "5h removed" note from the gate: test gaps are covered by the spec checker (5c-v, item d).

## v1.1 — 2026-09-27

**deps**
- The 35 learned patterns moved out of `SKILL.md` into `references/patterns-workflow.md`,
  `patterns-js.md`, `patterns-cargo.md` and `patterns-ci.md`. `SKILL.md` keeps a one-line index.
  Reason: every `/deps` call loaded all of them (about 26 KB), including pnpm and Next.js details
  in Cargo or Swift projects. `SKILL.md` went from 37 KB to 11 KB; numbers are unchanged.
- Promote sync-back (`promote.md` Step 5, pattern 14): no longer claims that a skipped sync is
  "caught and fixed automatically" by the next run. It is not — status and pre-flight
  deliberately ignore merge-only divergence (Safety Rule 12). Skipping is harmless; the text now
  says so.

**dev**
- `@gate: fast` no longer recommended for documentation phases. Two places contradicted each
  other; docs phases use `@type: docs`, which is the smaller gate.

## v1.0 — 2026-09-27

First public release: `dev` and `deps`, translated to English; output follows the user's language.

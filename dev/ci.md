# CI — background watch and repair

## CI in background

If `.github/workflows/` exists, CI checks the gate commit while `/dev` goes on. A suite no PR workflow runs
(e.g. E2E only after the merge) is not left to it: the gate runs it locally (`gate.md`, "Local or CI").

1. **CI must see the commit** through the route the project already allows (push of the phase
   branch, PR update, workflow dispatch). No authorized route → halt once per run, name the blocker,
   note the answer (a route, or `no CI this run`) under the phase file's (or check file's; old
   format: STATE.md) `## CI` and follow it.
   CI runs only on `pull_request` (the workflows' `on:`) and the project takes PRs → the route is a
   PR from the phase branch to `<main>` (`gh pr create`), opened once, never merged here; later pushes update it. Name its URL in your answer. Never push to a protected or production branch for it. **One push, one CI run per phase:** a
   phase's gate commit goes out together with its completion commit (`SKILL.md` 7.5).
   A CI repair or a `/dev check` round (review findings) goes out once, when its checks are green, never
   commit by commit. `<main>` comes into the branch only on a conflict (`gh pr view <pr> --json mergeable`
   → `CONFLICTING`) or when the merge itself refuses a branch that is behind; `BEHIND` alone is no reason.
   **Bringing in `<main>`** (`git merge origin/<main>`; a pushed branch is never rebased): sources of a
   generated or native artifact changed (native module, codegen) → rebuild it before any test. Gate
   committed and code files that differ from both parents → `/dev check` on them (`dev-check.md`) right
   after the merge commit, before the push and `DONE`; else the merge helper exits 6.
2. After the push start `bash "$DEV_DIR/scripts/ci-watch.sh" <gate sha>` with `run_in_background` (its end wakes
   you; an OpenBot task starts none and finishes with `CI <sha> pending`, `runtime.md`); the gate SHA goes into the phase file right after the gate commit:
   ```markdown
   ## CI
   - <sha>
   ```
   The watcher accepts only runs of exactly this SHA; `cancelled` is not green, a `skipped` run (a job's `if:`
   false) is not red.
   Exception: no run of this SHA yet (pushed with a later commit), or one cancelled by a later push
   → it follows the run of a descendant commit on the branch; the status line then ends in `via <sha>`
   and counts for the gate SHA.
   It writes the status to `$(git rev-parse --git-common-dir)/dev-ci/<sha>`, shared by all
   worktrees; a status never goes into a tracked file.
3. **Read the status** of every listed SHA there when the watcher reports, before each next phase
   and at Milestone End; a status after the SHA (written by earlier /dev versions) is ignored;
   `→ repaired in <sha>` is not a status. No status file, or `pending`, and no watcher
   (`pgrep -f "ci-watch.sh <sha>"`) → start it again (step 2). **Who repairs:** a SHA is **own** if
   the file it stands in (`.dev/phase-<N>.md` or `docs/gates/phase-<N>.md`) appears in
   `git diff --name-only origin/<main>...HEAD`; old format (STATE.md `## CI in background`): a line is
   own if its `Phase N` is claimed by this branch in ROADMAP.md; any other line: report only. The
   session repairs own SHAs, only reports others;
   Milestone End and Pre-Release Review (one session; Milestone End also starts on its own after the
   last phase) repair every `red`/`timeout` SHA of the milestone or release.
   - `green <ids>`, or the line says `→ repaired in` → done.
   - `red …` or `timeout` → the repairer halts after the current step: a Log triage runner
     reads the failing run(s) (`runner.md`: you see its verdict, never the raw log) and you repair (below). A `timeout` from missing `jq` or failing
     `gh` (`gh auth status`) is a tooling problem: report, never repair.
   - `none` → no run of this SHA appeared, or every run was skipped.
     Not a halt and never green: add a line `- CI: none` to `docs/gates/phase-<N>.md`.
   - `pending` → go on between phases; at Milestone End, wait for it.

## Live deploy

After the lead's merge the phase's task deploys live as the project's AGENTS.md says, unasked (CI and gate
green); a live-database migration or data change in it: `QUESTION` first (beyond dev: the lead's card).
The PR's `DONE` names `live` and `rollback` (step 1); without them the lead does not merge.

1. **Rollback** first, in your answer: trigger, steps to today's live version, time to restore.
2. **Deploy** the merge commit the lead names (tag included), unless the merge deploys.
3. **Check** live: core functions clicked through, tracking arrives, no new log errors.
4. Red → roll back, recheck, `DONE from phase-<N>: live rolled back: <why>`; else `DONE from phase-<N>: live <sha> checked`.

## Repairing a red CI SHA

**Repairing a red CI SHA of a phase, closed or not.** A deleted phase file comes back first,
unchanged (`git checkout <gate sha> -- .dev/phase-<N>.md`): its fix reviews, Codex's too, read the requirement there;
the commit closing the repair deletes it again. Open a checklist in
`docs/gates/phase-<N>.md` (in the phase file before completion) and let `check-evidence.py check
<that file> --before-commit --repair` check it like a gate:

```markdown
## Quality Gate — Phase N: <Name> (CI repair)
- [ ] Fix review                 <!-- Diff review on `git diff <red sha>` plus untracked files -->
- [ ] Typecheck + lint + tests
- [ ] Production Build
- [ ] Gate commit
```

Then the `[gate-pass]` commit that closes the repair (and deletes the phase file) is `<new sha>`; after it, its own commit writes
`- <new sha>` and turns the old line into `- <sha> → repaired in <new sha>` — never `--amend` (it changes
the SHA); both go out in one push, the watcher on `<new sha>` (step 2). The repair checklist stays as the record.

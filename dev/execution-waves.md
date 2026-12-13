# Execution — planned phase (waves)

With a plan (`@plan:`); `execution.md` Setup applies.

## Ledger

`<workspace>/progress.md`, first line `# SDD ledger — plan: <plan file>`. Each task transition gets a line:

```
Task 2: dispatched (worktree /abs/path, branch task-2, BASE 3f9c2a1)
Task 2: reviewed (2 findings)          or: reviewed clean
Task 2: fix round 1/5 (1 addressed, 1 open)
Task 2: complete (merged 8e01b7d)
Task 4: interrupted (worktree /abs/path, branch task-4)
Task 2: built (route codex)          or kimi, claude; Codex edits kept: codex
Task 5: built inline — <reason>   (main session; limits: `gate.md` Path; docs-only, generated: name the files)
```

**Resume** reads the ledger, then `git worktree list` and the task branches: `complete` → skip.
`dispatched`, `built`, `reviewed`, `fix round` or `interrupted` with its worktree or branch still there →
continue from that state — review its commits, or redispatch into that same worktree (fix rounds
4–5 below) — never a second fresh dispatch. Worktree and branch gone → dispatch fresh.

## Planned phase — waves

1. Read each task's `**Files:**` block and its "after"/interface notes (a task consuming another's output comes after it) into `<workspace>/tasks.json`:
   `{"tasks": [{"id": "1", "files": ["src/a.ts"], "after": []}, …]}`, in plan order.
2. `python3 "$DEV_DIR/scripts/waves.py" <workspace>/tasks.json > <workspace>/waves.json`. Exit 2 (cycle,
   unknown or duplicate id) → fix the JSON from the plan, never guess the order.
3. Per task: `bash "$SDD/scripts/task-brief" <plan> <N>` writes the brief. The dispatch carries the
   brief path ("read this first — it is your requirements"), interfaces from earlier tasks, your
   rulings and the report path `…/task-<N>-report.md`, all absolute.

**Per wave.** Before it starts, commit the phase's own work (other changes stay untouched). Record the wave's BASE (`git rev-parse HEAD` on the phase branch).

- **More than one task in the wave:** a chain task (its implementer after exit 3 too) builds in its own `git worktree add -b task-<N>` from BASE; dispatch each implementer with `isolation: "worktree"` (an OpenBot task: `runtime.md`, "Subagent worktrees").
  If the worktree does not start from the phase branch's HEAD, the implementer first
  creates its task branch from BASE (given in the dispatch). A
  single-task wave, or a host without worktree isolation, runs serially in the current tree.
- **Load brake** (an OpenBot task: one check, then the wave in one message in the foreground): one Agent call per message, with `bash "$DEV_DIR/scripts/load-ok.sh"` before each. Exit 1 → one background `bash "$DEV_DIR/scripts/load-ok.sh" --wait`
  (polls ≤ 10 min; its end wakes you; no foreground `sleep`); exit 1 again →
  run the rest serially in the current tree; a serial task's BASE is HEAD before its
  dispatch.
- **In a worktree, implementers run only the unit tests their change reaches;** integration and E2E run once on the merged
  state (gate Step D).
- **Ladder before writing** (tell every implementer): the phase or repo already has it, then the
  standard library, a native platform feature, an existing dependency — only then the smallest code
  that meets the acceptance criteria.
- **Framework decisions** quote their doc (`stack/docs.md`) or are marked `UNVERIFIED`.
- **Irreversible steps** (`SKILL.md`, "Halt on Irreversible Actions") are never run by an implementer:
  it reports `BLOCKED` with the step, and the run halts for the user.

**Task review as soon as a task finishes** (commit before every `review-package`):
`bash "$SDD/scripts/review-package" <plan> <BASE> <task branch or HEAD>`, then a reviewer with
`$SDD/task-reviewer-prompt.md`, given the brief, the report, the package and the binding constraints
copied verbatim from the spec. Report statuses (`DONE_WITH_CONCERNS`, `NEEDS_CONTEXT`, `BLOCKED`):
`$SDD/SKILL.md`, "Handle the report".

**Fix loop — at most 5 rounds per task.** Spec ❌ or a Critical/Important finding starts it.
Rounds 1–3 resume the same implementer with the open findings verbatim. Fixers follow
`receiving-code-review`: verify each finding, push back with reasons. Rounds 4–5 dispatch a fresh
implementer one tier up (`models.md`; `description` `Fix agent (attempt 4: Task <N>)`, rounds 4–5) with brief, report and findings — **without** isolation, told
to work only inside the task's existing worktree (its absolute path). After each round, a scoped re-review:
`review-package <plan> <head the last review saw> <new head>` and `$SDD/re-review-prompt.md`, with the
task's acceptance criteria verbatim: a fix that weakens one (a looser value, a dropped case) is a finding.
**Still open after round 5 — rule, don't stall:** stop dispatching for it and rule on each open
finding, spec first: ledger `Task <N>: parked — <finding> — Ruling: <decision> — <why> — <cost if
wrong>`; the task then merges as `complete`. A ruling a later task builds on goes into that task's dispatch. A parked defect is fixed in the gate. The run halts only for a choice `befragung.md` leaves to the user or "Halt on Irreversible Actions". An implementer or
reviewer naming a weakness of the task's own tests (one that cannot fail, tests a parameter instead
of the default) starts a fix round — never `minor`. No RED evidence (new tests failing first) in a
behavior-changing task's report → `base-run.py --base <its BASE>`; a test green there starts one too. Minor findings go to the ledger as `Task <N>: minor (deferred): …`; gate Step B triages them.

**Merge after the wave,** once every task in it is reviewed clean or parked: bring the task branches into the
phase branch one by one in plan order (`git merge --no-ff <task branch>`, or cherry-pick its commits)
and have a Shell runner (`runner.md`) run the merged task's tests after each merge; a task whose merge turns them red goes
back into its fix loop. A conflict → `git merge --abort`, and run that task again serially on top of
the merged state (same brief and review loop). Then remove the task worktrees (`git worktree remove
<path>`) and delete merged task branches with `git branch -d`; an unmerged
branch stays and is named in the ledger.

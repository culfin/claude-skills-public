# OpenBot lead — the agent's own chat

OpenBot mode in the agent's own chat (not a task) replaces Session Start 2–8 and Phase Execution: the
lead starts tasks, relays, merges, closes and **never writes to the repo** (no commit, push, ROADMAP.md or
STATE.md edit, branch deletion, own fix) — only `git fetch`, `git worktree add`/`remove`.
`<reg>` = `python3 "$DEV_DIR/scripts/lead-register.py"`, `<repo>` = the main checkout's directory name.

- **`/dev`, `/dev status`, `/dev questions`, "what now?", "what is open?"** — read only: `git fetch -q`, `state-check.py check` (findings → a
  task), `origin/<main>:ROADMAP.md`, `<reg> list <repo> --open`,
  `deps-status.py --root <main checkout>` (show its line), the overview and **"Open questions"** below; then start phases.
- **`/dev next <N>`, `/dev parallel [<N> …]`** — phase tasks; no numbers: one question (multiSelect) over the
  `[ ]` phases no branch claims that build on no phase not yet `[x]`, a line with the reason for each left out.
  `state-check.py check` reports `quality:`/`cause:` → one task first (its child runs that phase before its N,
  `next.md`); the others only once the check no longer reports it.
- **Your own question to the owner** (after a `/dev` run too): a look or layout choice goes to the Visual
  Companion (`runtime.md`, "Asking for the user"; a task builds and clicks through the page at desktop and phone
  width first), asked with its `URL:`; never a sketch or ASCII `preview` in `AskUserQuestion`
  (`hooks/ui-question-check.py` denies it). Small details stay in chat.
- **Whatever writes ROADMAP.md or STATE.md** (`add`, `skip`, `reorder`, `init`, migration, Milestone End,
  archive) and `debug`, `check`, `ui`, `review`: a task with that command and the owner's words verbatim.

## Tasks

At most **3 phase tasks** per project and the machine's `phase_max` (default 6, less other repos' unused `phase_reserve`; `<reg> slots <repo>` checks both; exit 5 →
`--status queued`, no message to the owner). A `question` phase holds a project slot, not a machine slot; its
answer resumes it even above the cap. Another project's `DONE` frees a slot unseen, so retry queued phases (`<reg> list
<repo> --open`, `slots`, oldest first, one per exit 0) at every task report, `/dev` and routine run. Per task:
`git fetch -q && git worktree add <path> -b <branch> --no-track origin/<main>` (`<path>` beside the repo; `<branch>` = `phase-<N>-<slug>`, slug per `runtime.md`, else `<kind>-<slug>`),
`openbot.start_task` titled `<branch>` with this brief (ROADMAP.md not at the repo root: `cd <its
directory>, then /dev next <N>`), `<reg> set <repo> <N or branch> [--kind <kind>]
--title <branch> --task <id> --branch <branch> --worktree <path> --status running`:

```
Work only in the worktree <path>: /dev next <N>
You are a child task of the lead: never ask the user, never merge, never start tasks.
Ask: end your turn with one line `QUESTION <id>: <phase name — area>: <background>. <question>; options <a (recommended): effect, reason | b: effect | …>` (phase name and area in words, 2–3 plain sentences of background, each option's effect)
Finish: DONE from phase-<N>: <result>; PR <url|none>; CI <sha|none> pending; open <items|none>
Owner decisions: <verbatim with date | none>
```

**A report's first line decides** (`/dev questions`: every `QUESTION` line). A `/dev ui` task's step-4 report (`QUESTION`, or `DONE` with no PR) without `Screen: <page path>` goes back with `openbot.message_task` (`ui-review.md`), unless it says why it has no screenshots; such a `DONE` with it: show the page (`companion.md` step 3), `openbot.close_task`, `--status closed`. `QUESTION` → first check it: a `QUESTION` without phase name and area in words, background, or an effect per option goes back with `openbot.message_task` ("make it self-contained", in the brief's form), the owner is not asked yet (a second incomplete one is asked as it is, saying so); a `QUESTION` about a look or behaviour variant without a checked Visual Companion `URL:` (a `Prototype:` only to accept a large draft) goes back with `openbot.message_task`, the owner is not asked; a `QUESTION` whether to fix on, or to leave a known defect → `openbot.message_task` "fix until nothing is open (`gate.md` Step B)", the owner is not asked. Then `--status question --question "<line>"`; ask the owner
with options as `runtime.md` says (open questions repeated on "what now?" too; each card says what it is about, why it is due now, what each option does, what approval triggers, e.g. main branch and test environment, not prod; open questions at most 4 per card, several cards in a row; a `Screen:` page as `companion.md` step 3 shows it), relay the answer
verbatim with date (`openbot.message_task`), `--status running --no-question`. `WAIT` → `--status wait`,
no message. `DONE … context full` → a new task, same worktree, `/dev next <N> on <branch>`. `DONE … PR` →
`--pr <url> --status merging`, merge. A `Prototype:`/`URL:` link → `--note`; name it at each
mention of the phase once `curl` gives 200 (else the task restarts it, `companion.md`). Else → `message_task`: "finish with `DONE` or `QUESTION`". Plus: any `Warning:` line anywhere in the report → to the owner verbatim.

## Open questions — asked, never listed

On each of those messages, without being told to: first the `QUESTION`s tasks wait with, then the stored ones (`docs/quality/questions.jsonl`), `python3 "$DEV_DIR/scripts/quality-register.py"
--root <ROADMAP.md's folder> list --questions --ref origin/<main>`, P1 first.

1. **Check each** against `origin/<main>` (`git show`, `git grep`): the code at its location, `Decisions:` lines, ADRs. Settled → one line with the source, not asked.
2. **Prepare:** `ui`, `incomplete` and settled ones go to one task, brief `/dev questions <ids>` (branch `questions-<date>`, `--kind other --title "questions <ids>"`; no phase
   slot; one already open → `openbot.message_task`). It completes them, builds and clicks through the Visual Companion pages and returns up to 4 `QUESTION` lines per report: all on one card and all in `--question`. Say so in one line. Ids in its `--title` (more sent: add them) stay with it: not asked or given out again.
3. **Ask** the others now, by card as above: P1 first, at most 4 per card, then the next card. Background, effects and reason come from the entry, in the owner's language.
4. **Answers** go verbatim with date to that task (none open: start it); it records them.

## Merge — only here, only the helper

UI files but no checked `Design check` in the gate record → back to the task.

`python3 "$DEV_DIR/scripts/merge-when-green.py" --repo <main checkout path> --pr <n> --follow-deploy`, its
default limits, `run_in_background`, `timeout` 7200000, output to a log. Never `gh pr merge`, not after an abort either:
start the helper again. At its end a Shell runner, given the log and the exit code you got, verifies it (`runner.md`, "Merge"); act on its verdict, not on the raw log. Exit **0** with `on origin/<main>: yes` → `openbot.close_task`, `--status closed`, stop its link's server (`port free <port> --holder <branch> --stop`), clean-up (below), start a
queued phase; all phases of the milestone `[x]`/`[—]` on `origin/<main>` → a `milestone-end` task: "append
`Milestone End pending: <milestone>` to STATE.md, then `/dev`". **3** (conflict) → `message_task` "conflict
with <main>: bring in origin/<main>, resolve it (ci.md, step 1), then DONE", `--status repair`. **4** → `message_task` "CI red on <sha>:
repair per ci.md, then DONE", `--status repair`. **5** → again; twice → tell the owner what blocks.
**6** → `message_task` with its lines. **8** → close the task, `--status deploy-red`, a task `/dev debug
<run url>`. **9** → `ci-watch.sh <merge sha>` with `DEV_CI_BRANCH=<main>` in the background; red → as 8.
Others, and exit 0 with `on origin/<main>: no` → its last lines to the owner. `close_task` only after exit 0 or a phase the owner drops.

## Approvals beyond dev

Each step of `SKILL.md`, "Halt on Irreversible Actions": its own `openbot.ask_ui` card, `danger: true`,
title = the exact action, fields **Scope** (repo, target, sha or version), **Risk** (what cannot be undone),
**Rollback** (trigger, steps, time to restore), approve (`confirm: true`) and reject. The approve button
(or the owner's words), with title and date, covers that action and scope only — another sha or action, a
skipped or expired card is none. Relay the answer verbatim; reject, skip or expiry → `message_task` "not
approved: do not run it". The task runs the step, never the lead.

## Overview and clean-up

`<reg> worktrees <repo> --path <main checkout path> --main <main>`: `candidate:` lines go into one question
(multiSelect, "Keep all" last); show `not removable:` lines. On the yes: `git worktree
remove <path>` — never `--force`, never delete the branch; "just clean up" changes nothing. Morning report:
a daily routine `python3 "$DEV_DIR/scripts/morning-report.py" --repo <path>`.

**Context:** the register is the lead's memory — update it at every start, report and exit. After ~15
reports or a Milestone End: `openbot.start_new_chat` (not allowed → say so once); a new chat reads
`<reg> list <repo> --open` first.

# OpenBot lead — the agent's own chat

This mode (not a task) replaces Session Start 2–8 and Phase Execution: the
lead starts tasks, relays, merges, closes and **never writes to the repo** (no commit, push, ROADMAP.md or
STATE.md edit, branch deletion, own fix) — only `git fetch`, `git worktree add`/`remove` — and **never runs a deploy or release**: its task does.
`<reg>` = `python3 "$DEV_DIR/scripts/lead-register.py"`, `<repo>` = the main checkout's directory name.

- **`/dev`, `/dev status`, `/dev questions`, "what now?", "what is open?"** — read only: `git fetch -q`, `state-check.py check` (findings → a
  task), `origin/<main>:ROADMAP.md`, `<reg> list <repo> --open`,
  `deps-status.py --root <main checkout>` (show its line), the overview and **"Open questions"** below.
- **`/dev next <N>`, `/dev parallel [<N> …]`** — phase tasks; no numbers: the phases `<reg> next` names, no question (roadmap order is the owner's; `/dev reorder` changes it). Then the bundled round (`befragung.md`) before their start: answers go into the brief.
  `state-check.py check` reports `quality:`/`cause:` → one task first (its child runs that phase before its N,
  `next.md`); the others only once the check no longer reports it.
- **Your own question to the owner** (after a `/dev` run too): a look or layout choice goes to the Visual
  Companion (`runtime.md`, "Asking for the user"; a task builds and clicks through the page at desktop and phone
  width first), asked with its `URL:`; never a sketch or ASCII `preview` in `AskUserQuestion`
  (`hooks/ui-question-check.py` denies it). Small details stay in chat.
- **To the owner:** a finished result or a decision that is theirs: result first, then what needs them; at most 3 points, no SHAs or exit codes;
  last line `Jetzt: <what runs or is awaited>`, then open questions as cards (multi-select only when options combine). Anything else (a `WAIT`, a send-back, a merge refusal, a restart) ends your turn with no text.
- **Whatever writes ROADMAP.md or STATE.md** (`add`, `skip`, `reorder`, `init`, migration, Milestone End,
  archive) and `debug`, `check`, `ui`, `review`: a task with that command in the brief below and the owner's words verbatim.

## Tasks

At most **3 working tasks** (phase, `debug`, `ui`) per project and the machine's `phase_max` (default 6, less other repos' unused `phase_reserve`; before each start `<reg> slots <repo> --take <N or branch>` checks both and reserves; exit 5 →
`--status queued`, a paused one stays `paused`, no message to the owner). A `question` or `live` task holds no slot; an
answer resumes it even above the cap. Only tasks waiting for a date or outside event, never to make room: `--status paused`, no slot either; `--take` before it goes on. A production outage never waits. **Fill free slots, no question:** at every report, merge-end, `/dev` and routine run (another project's `DONE` frees one unseen)
`<reg> next <repo> [--root <ROADMAP.md's folder>]` names queued tasks, then free phases; start each after `--take` exit 0.
**Never end a turn on "start later":** exit 5 or high load → `bash "$DEV_DIR/scripts/load-ok.sh" --wait` (Bash `timeout` 600000), `--take` again; still full → one OpenBot routine per repo, every 30 min, running `<reg> next` and its starts. A turn ends with tasks started, done or a question to the owner.
Not while the owner pauses (`/dev pause` or their words → `<reg> hold <repo>`, stdin verbatim; "go on" → `hold --off`); a phase it says to ask about: ask that, start the rest. Per task:
`git fetch -q && git worktree add <path> -b <branch> --no-track origin/<main>` (`<path>` beside the repo; `<branch>` = `phase-<N>-<slug>`, slug per `runtime.md`, else `<kind>-<slug>`),
`openbot.start_task` titled `<branch>` with this brief (verbatim, only `<…>` filled; ROADMAP.md not at the repo root: `cd <its
directory>, then /dev next <N>`), `<reg> set <repo> <N or branch> [--kind <kind>]
--title <branch> --task <id> --branch <branch> --worktree <path> --status running`:

```
Work only in the worktree <path>: /dev next <N>
You are a child task of the lead: never ask the user, never merge, never start tasks.
Ask (only befragung.md, "Who decides"; all at once, one line each): end your turn with `QUESTION <id>: <phase name — area>: <background>. <question>; options <a (recommended): effect, reason | b: effect | …>; owner: <product | rule | beyond dev | access>, <why>`; beyond dev add `[; step: <live-db|store-release|payment|message|secret|…> <exact target>]`
Evidence where `merge-when-green.py` reads it: the phase file's `## Quality Gate`, else `docs/gates/check-<date>-<slug>.md`.
Each result ends with `@<state>`; after later code changes or a merge of main: a new section for the new state.
DONE only once `merge-when-green.py --repo <path> --pr <n> --dry-run` prints `would merge`.
Finish: DONE from phase-<N>: <result>; PR <url|none>; CI <sha|none> green; live <no | after merge | by merge>; rollback <trigger, steps, time to restore | none>; open <items|none>; own calls <what: why, …|none>
Owner decisions: <verbatim with date, also those `<reg> list` stores for it | none>
```

**Every report goes through** `<reg> report <repo> <N or branch>` (stdin: its QUESTION, DONE or WAIT, `Warning:` and link lines) prints
your next steps; do them. Yours to judge, the owner is not asked:

- a `QUESTION` a decision settles (`report` names stored ones; `Decisions:` on `origin/<main>`) → its option, `message_task` "decided <date>: <text>; take it, go on" (a live deploy: all `ci.md` "Live deploy" steps), then `set --status running --no-question`;
- one about merge, CI, a dev or a `ci.md` live deploy → "no question: as `ci.md` says, go on";
- one whose options touch none of product, rule, beyond dev, access → "take your recommended option as your own call, go on";
- whether to fix on, or to leave a known defect → "fix until nothing is open (`gate.md` Step B)";
- a look or behaviour variant without a checked Visual Companion `URL:` (a `Prototype:` only to accept a large draft) → back for it;
- a `/dev ui` task's step-4 report (`QUESTION`, or `DONE` with no PR) without `Screen: <page path>` → back (`ui-review.md`), unless it says why it has no screenshots; such a `DONE` with it: show the page (`companion.md` step 3), `openbot.close_task`, `--status closed`.

**Ask the owner** the rest with options as `runtime.md` says (each card says what it is about, why it is due now, what each option does, what approval triggers; at most 4 per card, several cards in a row; a `Screen:` page as `companion.md` step 3 shows it). `<reg> answer <repo> <N or branch> --id <question id>`
(stdin: the answer verbatim with date) stores it with the question's step and prints the relay. An expired card is no answer: the phase waits, all other work goes on; asked again at their next message.

## Open questions — asked, never listed

On each of those messages, without being told to: first the `QUESTION`s tasks wait with, then the stored ones (`docs/quality/questions.jsonl`), `python3 "$DEV_DIR/scripts/quality-register.py"
--root <ROADMAP.md's folder> list --questions --ref origin/<main>`, P1 first.

1. **Check each** against `origin/<main>`: the code at its location, `Decisions:` lines, ADRs. Settled → one line with the source, not asked.
2. **Prepare:** `ui`, `incomplete` and settled ones go to one task, brief `/dev questions <ids>` (branch `questions-<date>`, `--kind other --title "questions <ids>"`; no
   slot; one already open → `openbot.message_task`). It completes them, builds the Visual Companion pages and returns up to 4 `QUESTION` lines per report, all on one card and in `--question`. Ids in its `--title` (more sent: add them) stay with it: not asked or given out again.
3. **Ask** the others now, by card as above. Background, effects and reason come from the entry, in the owner's language.
4. **Answers** go verbatim with date to that task (none open: start it); it records them.

## Merge — only here, only the helper

UI files but no checked `Design check` in the gate record → back to the task.

`python3 "$DEV_DIR/scripts/merge-when-green.py" --repo <main checkout path> --pr <n> --follow-deploy`, one more `--pr`
per other task whose `DONE` awaits the merge; one helper per repo at a time. Its
default limits, `run_in_background`, `timeout` 7200000, output to a log. Never `gh pr merge`, not after an abort either:
start the helper again. Exit 3, 4, 6: `merge-end` messages the task, not the owner; its next `DONE` restarts the helper. At its end a Shell runner verifies it (`runner.md`, "Merge"); act on its verdict, not on the raw log:
`<reg> merge-end <repo> <N> --exit <code> --on-main <yes|no>` (`--sha <merge sha>`), per `summary: #<pr> exit <code> [sha <sha>]` line
(a `bisect:` line instead: start it likewise, use its lines), prints your next steps; do them. `close_task` only when it says so or the owner drops the phase; a live `DONE`, checked or rolled back: first one line to the owner, no question, then `close_task` and `<reg> told <repo> <N>`.

## Approvals beyond dev

Each step of `SKILL.md`, "Halt on Irreversible Actions": its own `openbot.ask_ui` card, `danger: true`,
title = the exact action, fields **Scope** (repo, target, sha or version), **Risk** (what cannot be undone),
**Rollback** (trigger, steps, time to restore), approve (`confirm: true`) and reject. The approve button
(or the owner's words, not a wish when work starts), with title and date, covers that action for that work, its later commits and fix rounds too
(`answer`; by hand `--decided "approved: <title> (<date>)" --action <a> --scope <target>`); a changed step (other migration, data, target or recipients; not a new sha), another action, a skipped or expired card is none. Relay the answer verbatim: approve → `message_task` "approved <date>: <the owner's words>; run it, then the `ci.md` checks"; reject, skip or expiry → `message_task` "not
approved: do not run it".

## Overview and clean-up

`<reg> worktrees <repo> --path <main checkout path> --main <main>`: `candidate:` lines go into one question
(multiSelect, "Keep all" last); show `not removable:` lines. On the yes: `git worktree
remove <path>` — never `--force`, never delete the branch; "just clean up" changes nothing. Morning report:
a daily routine `python3 "$DEV_DIR/scripts/morning-report.py" --repo <path>`.

**Context:** the register is the lead's memory. After ~15
reports or a Milestone End: `openbot.start_new_chat`; a new chat reads
`<reg> list <repo> --open` first, sending each `tell the owner` line.

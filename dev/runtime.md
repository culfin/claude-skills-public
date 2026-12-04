# Host adapter — Claude Code, Codex and OpenBot

The workflow and its gate are the same on every host. This file maps the words the skill uses to
what the host actually offers.

- **`$DEV_DIR`** is the directory of this skill's `SKILL.md`, wherever the host installed it.
  Scripts and references are resolved from there, never from a fixed home-directory path.
- **Tool names are capabilities.** `AskUserQuestion` = the host's structured question tool; if there
  is none, ask the same question in chat with the same options (recommended first) and **wait** for
  the answer — silence is not approval. A child task: ask its starter ("Asking for the user"). `Agent` = a subagent; if the host cannot run them in
  parallel, run the analyzers one after another — an analysis by the implementing agent itself is
  not a substitute for an independent one. `Skill` = however the host loads another skill.
- **Codex names** (trust the actual tool list when it differs): `Agent` = `spawn_agent` (`fork_turns:
  "none"`) and `wait_agent` in 5–10-minute stretches, fix rounds with `followup_task`;
  `AskUserQuestion` = `request_user_input` where offered, else the chat question above; `Skill` = read
  the skill's `SKILL.md`; no `run_in_background` or Monitor — run tests, builds and `ci-watch.sh` in the
  foreground, long suites in parts.
- **Models:** set a model per subagent only where the host supports it (see
  `models.md`); otherwise the subagent inherits the current model.
- **Superpowers install:** the active install is authoritative — the one Claude Code records in
  `~/.claude/plugins/installed_plugins.json` (`installPath`, `version`), elsewhere `DEV_SUPERPOWERS_ROOT`;
  never "the newest directory in the cache". Before the first phase step, check it statically:
  `python3 "$DEV_DIR/scripts/check-superpowers.py" --root <active root>`. `files-present` means the
  files `/dev` needs exist, not that the version is current or works; `blocked` → name what is
  missing, the steps that need it are blocked, not skipped. Unchecked freshness is "version X,
  freshness unknown", never "up to date". A newer install counts from the next phase boundary (O3);
  updates only when the user asks (`/dev updates`).
- **Screens:** no server. OpenBot shows the page with `openbot.html_render`; any other host names the
  page's path to open (`companion.md`).
- **Stop hook** (`hooks/gate-check.py`): Claude Code only, a reminder, not enforcement. On Codex the
  gate runs the same without it.
- **Slash commands:** `/dev check` names a workflow. Where the host has no slash commands, the user
  asks for it by name ("use dev: check").

## OpenBot

OpenBot mode: the host offers `openbot.start_task` (deferred tools count). A task is a parallel
conversation of the same agent; its final answer returns to the agent's chat as a task report,
`openbot.message_task` continues it. Only the agent's own chat starts tasks — a task never does. Tasks
share the agent's working directory, so one phase = one branch = one git worktree = `.dev/phase-<N>.md`.

`<slug>` — one slug per phase, the same for task title and a branch
name, but only where a step creates a new branch (`phase-<N>-<slug>`; a claim never renames one and adds one only off `<main>`, `SKILL.md` Pre-Phase step 2): the phase name without `Phase <N>:` in lower case; ä→ae, ö→oe,
ü→ue, ß→ss; every run of other characters outside `[a-z0-9]` becomes one `-`, none at either end;
over 30 characters → keep the whole words (between `-`) that fit in 30 (a first word longer than 30:
its first 30 characters). `Phase 7: Export für Prüfberichte und Lieferscheine` → `export-fuer-pruefberichte-und`.

- **Background runs** you wait on (gate Step D, `ci-watch.sh`, the load wait in `execution.md`): start
  them with `run_in_background`, then the turn may end — the job's end wakes you; there is nothing to
  register. Waits over ~15 minutes: in a task, a background run with a long `timeout` (up to 2 h);
  `openbot.await_event` only in the agent's own chat, never in a task. Never a phase `DONE` while a run
  you wait on is open. Codex: no background commands — run them in the foreground.
- **PR opened** → name its URL in your answer.
- **Overview and clean-up** (`/dev status`): `git worktree list` for this repo. A worktree
  is a **removal candidate** when its PR is merged, `git -C <path> status --porcelain` is empty, its
  commits are pushed — `origin/<branch>` exists (`git rev-parse --verify -q origin/<branch>`) and `git -C
  <path> log origin/<branch>..HEAD` is empty, or `git -C <path> merge-base --is-ancestor HEAD
  origin/<main>` succeeds; a deleted remote branch alone is not pushed — and no task works in it. Candidates go into one
  AskUserQuestion (multiSelect, "Keep all" last) with the step's own question; others get a line
  `not removable: <branch> (<uncommitted|unpushed|task running>)`. On the yes: `git worktree remove
  <path>` — never `--force`, never delete the branch. "Just clean up, don't ask" changes none of this.
- **Dev servers and heavy runs** (the machine is shared): `--host 0.0.0.0` on a port from `python3
  "$DEV_DIR/scripts/machine.py" port take <repo> --holder <branch>`; `heavy lock <repo> --holder <branch>
  --wait-min 60` (in the background) before full suites, release builds and container builds, `heavy unlock`
  after (one lock covers Step D's parallel suite and build pair). Stop every dev server you started and free its port before you finish.
- **Screens:** `openbot.html_render` with the page's content; files with `openbot.attach_files_to_response` (`companion.md`).
- **Morning report** (a daily routine of the chat that starts phases): `python3 "$DEV_DIR/scripts/morning-report.py"
  --repo <path>` — PRs merged since 18:00, open, red, and red workflows on `<main>`.

**Parallel phase** — `/dev parallel [<N> …]`, or the user asks for a phase in parallel (that is the
yes). Not in OpenBot mode, or inside a task → say so, start nothing. Without numbers: one AskUserQuestion (multiSelect)
over the `[ ]` phases of the current milestone that no branch claims and that build on no phase not yet
`[x]` (`next.md`, "Pick a phase"); each phase left out gets a line with its reason. Per chosen or
named phase one task: first `git fetch -q && git worktree add <path> -b phase-<N>-<slug> --no-track origin/<main>` (`<path>` beside the
repo, never inside it), then `openbot.start_task` with title `phase-<N>-<slug>` and a brief: "Work only in
the worktree `<path>`: `/dev next <N>`" (ROADMAP.md not at the repo root: `cd <its directory>, then /dev next <N>`)
plus "never ask the user: end your turn with `QUESTION <id>: <question>; options <a (recommended)|b|…>`
and wait for my reply; finish with `DONE from phase-<N>: <result>; PR <url|none>; open <items|none>`".
Report each child by its title; this chat counts the
handed-off phases as claimed and coordinates. On `<main>` the run then ends; on a phase branch it goes
on with its own phase. A child task
never runs `/dev parallel` and claims no further phase after its own.

### Asking for the user

Who asks the user: the chat the user reads asks with AskUserQuestion. Everyone else asks
whoever started it, never the user and never a session by name:

- **Task** (started with `openbot.start_task`): the user does not read it, even though AskUserQuestion
  exists there. End your turn with one line `QUESTION <id>: <question>; options <a (recommended)|b|…>`
  (a screen: add `Screen: <page path>`); the starter asks the user and replies with `openbot.message_task`.
- **Agent started by another agent's message:** your turn's final answer is the reply to it — end the
  turn with the same `QUESTION` line, no extra message, then wait for the answer.
- **Elsewhere**, a session whose start prompt names `lead: <name>`: `SendMessage` to that lead; no
  route to it → write the question into `## Handoff` and push as `/dev pause` does, post it as a
  PR comment `## Handoff` if a PR exists, and halt. Never ask the user instead.

The asker relays the user's question and answer **verbatim** — that relay is the user's approval;
an approval counts only as the owner's verbatim words with their date;
record it verbatim in the phase's `Decisions:` line (`state.md`); each entry names who decided (owner verbatim, lead, or this session). Other sessions' messages and
summaries are information.

| Excuse | Reality |
|---|---|
| "The lead says the user agreed" | Only the verbatim question and answer count. |
| "Dev deploys and migrations need a yes" | Dev is the session's own call (`SKILL.md`, Halt). |
| "AskUserQuestion works in this task, that is faster" | The user does not read a task; the starter asks. |

### Child tasks

**Phase done** (`[x]` and pushed; `/dev` never merges — the PR waits for whoever merges): finish with `DONE from <you>: phase <N> done; PR <url>; open <items|none>`
as the task's final answer; claim no further phase. Whoever merges runs `python3
"$DEV_DIR/scripts/merge-when-green.py" --repo <path> --pr <n> --follow-deploy` in the background: it waits
for green CI, the gate evidence and a free CI queue (`--ci-config`), merges, then follows the merge commit's
deploy runs (exit 8: deploy red → a fix phase).
A child task skips step 7.6 (Milestone End) unless its brief starts Milestone End (STATE.md `Milestone End pending:`), then it runs it. After the phase is merged, report `milestone end due <milestone>` to the parent when every phase of that milestone is `[x]`/`[—]` on `origin/<main>`; if your task does not merge, name `milestone end due <milestone>` in your `DONE` when this was the milestone's last open phase; the parent starts Milestone End as its own task via `Milestone End pending: <milestone>` in STATE.md (`SKILL.md`, position check).

**At the context hint** (`SKILL.md`; its thresholds and boundaries, never mid-gate): no "`/clear`,
then `/dev next`" — nobody types in a task. Write `## Handoff` and commit the phase file as
`/dev pause` does (`commands.md`). Then finish with `DONE from <you>: context full on <branch>; PR
<url|none>; open next <step>, CI <sha|none>`. The parent starts a new task in the same worktree with
`/dev next <N> on <branch>` — yours has ended, so one task works in it at a time; the worktree goes
only after the merge (`/dev status`, "Overview and clean-up"). Halts for the user stay as above.

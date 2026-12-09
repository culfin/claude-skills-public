# Host adapter — Claude Code, Codex and OpenBot

Workflow and gate are the same on every host; this file maps the skill's words to host tools.

- **`$DEV_DIR`** is this skill's directory, never a fixed path.
- **Tool names are capabilities.** `AskUserQuestion` = the host's structured question tool; if there
  is none, ask the same question in chat with the same options (recommended first) and **wait** for
  the answer — silence is not approval. `Agent` = a subagent; if the host cannot run them in
  parallel, run the analyzers one after another — the implementing agent's own analysis is
  no substitute for an independent one. `Skill` = the host's skill loader.
- **Codex names**: `Agent` = `spawn_agent` (`fork_turns:
  "none"`) and `wait_agent` in 5–10-minute stretches, fix rounds with `followup_task`;
  `AskUserQuestion` = `request_user_input` where offered, else the chat question above; `Skill` = read
  the skill's `SKILL.md`; no `run_in_background` or Monitor — run tests, builds and `ci-watch.sh` in the
  foreground, long suites in parts.
- **Codex review items on a Codex host** (`gate.md`, "Codex"): a fresh Claude subagent gives it
  (same prompt, input, Codex's rule; evidence `substitute: <reason>`, `@…`); none could run →
  `skipped: <reason>`. Exit 3 of `codex-review.sh` stays `skipped: codex failed — …`, never a substitute.
- **Models:** a model per subagent only where the host supports it (`models.md`); else it inherits
  the current model. `effort` likewise: only where the tool has it, else omitted. **Model hook** (`hooks/agent-model-check.py`, `SETUP.md`): denies a Claude Code
  `Agent` call without `model` (except `fork`), and opus/fable for a cheap or standard role named in `description`
  (`models.md`, the Shell runner too, even if it also says security or spec) or for `subagent_type: Explore`; only a Security review, `/dev debug`, a Domain-model spec check, milestone scans and Fix attempt 2+ stay uncapped; fable also needs its reason in `description` (`models.md`: `critical: <reason>`, Fix attempt 3, Domain model, `/dev debug`, Security review in a pre-release scan), else `opus`; denied → repeat with the tier's model.
- **Superpowers install:** the active install is authoritative — the one Claude Code records in
  `~/.claude/plugins/installed_plugins.json` (`installPath`, `version`), else `DEV_SUPERPOWERS_ROOT`;
  never "the newest directory in the cache". Before the first phase step, check it statically:
  `python3 "$DEV_DIR/scripts/check-superpowers.py" --root <active root>`. `blocked` → name what is
  missing; the steps that need it are blocked, not skipped. Its output names what it did not check — never "up to date". A newer install counts from the next phase boundary (O3); updates only on request.
- **Stop hook** (`hooks/gate-check.py`): a reminder, not enforcement, only in Claude Code with the user's
  settings — not on Codex or in OpenBot (not registered there); `check-evidence.py` and the merge helper guard the gate.
- **No slash commands** on the host: the user asks by name ("use dev: check").

## Build chain: Codex, Kimi, Claude

Sol (Codex) and OpenCode Go are flat-rate: unused quota is wasted. **Only the Implementer and the Fix agent** (attempt 1) of a non-sensitive task (not `@type:` `auth`, `security`, `migration`, `data`, SQL, server, deploy files, secrets) use it; reviews, gate verdicts, the Security review, Spec checks, debug, decisions and the Shell runner never do (Codex reviews: `gate.md`).

In the clean task worktree, in the background: `python3 "$DEV_DIR/scripts/build-chain.py" run --brief <file> --head <sha> --out <file>` (monorepo: `--roadmap <path>`). Codex builds while its Sol quota allows (`codex-quota.py`: last 48 h before the weekly reset builds and reviews under 95%, last 12 h 100%; earlier builds under 70%, reviews 85%); else, or failed, Kimi, sandboxed, if `opencode-task.py quota` prints `free` (`tight`, `exhausted`, `unknown`: no). `--owner-waits` for a task the owner waits for: Kimi is ~6× slower, so it is skipped. `--claude-limit` after an `Agent` call failed with the usage limit reached (a 429, overload or timeout is not one: retry as before): Kimi builds anyway; Kimi, then Hy4 (the script's default), only when Kimi reports its Go limit. A project's `defaults.builder: claude`: neither, but Kimi at a Claude limit.

The workers add "no extras beyond the request" and "state your assumptions", and send slow test runs through the load brake. A chain task counts against the task caps like any task. Exit 0 (`route: codex` or `kimi`): changes uncommitted; `open:`, `Assumptions:`, `review-attention:` go to review and gate, never merged unreviewed. Exit 3 or any other exit: Claude does the task at its tier (at its limit: wait). A `codex-hang` (any Codex script) or `sandbox: OFF` line: verbatim as a `Warning:` line in your report. Details: `--help`. The model hook does not apply (no `Agent` call).

## OpenBot

OpenBot mode: the host offers `openbot.start_task` (deferred tools count). A task is a parallel
conversation of the same agent; its final answer returns to the agent's chat as a report; `openbot.message_task` continues it. Only the agent's own chat starts tasks — a task never does. Tasks
share the agent's working directory: one phase = one branch = one git worktree = `.dev/phase-<N>.md`.

`<slug>` — one per phase, for task title and branch
name, only where a step creates a new branch (`phase-<N>-<slug>`; a claim never renames one and adds one only off `<main>`, `SKILL.md` Pre-Phase step 2): the phase name without `Phase <N>:` in lower case; ä→ae, ö→oe,
ü→ue, ß→ss; every run of other characters outside `[a-z0-9]` becomes one `-`, none at either end;
over 30 characters → keep the whole words (between `-`) that fit in 30 (a first word longer than 30:
its first 30 characters). `Phase 7: Export für Prüfberichte und Lieferscheine` → `export-fuer-pruefberichte-und`.

- **Waiting in a task:** each turn end is a task report to the starter; a background run's end starts
  the next turn. So end a turn only with `DONE` or `QUESTION` and wait inside it: subagents in the
  foreground (parallel ones in one message), commands in the foreground with Bash `timeout` up to 600000
  (two at once: `a & b & wait`). A longer wait with nothing else to do (heavy run, long build): in the
  background, `timeout` above its limit, the turn ends with `WAIT <what>, ~<min> min`. Never a `sleep` or
  polling loop or `openbot.await_event` in a task.
- **CI after the push** is the merger's wait: `DONE` right after the push, with `CI <sha> pending`; a
  `full: CI <job>` item (`gate.md`, "Local or CI") does not wait for it. That item names a job the PR's CI
  runs, never `pending`; a suite it does not run (E2E only after the merge) is a local heavy run (below).
- **Subagent worktrees:** `isolation: "worktree"` fails in a task (its directory is not the repo): `git -C
  <phase worktree> worktree add <path beside it> -b <task branch> <base>` (Spec checker: `--detach <sha>`),
  dispatch without `isolation`, naming that absolute path; remove it afterwards.
- **Dev servers and heavy runs** (shared machine): `--host 0.0.0.0` on a port from `python3
  "$DEV_DIR/scripts/machine.py" port take <repo> --holder <branch>`. A heavy run (a full suite, lint or E2E
  run, a release or container build, a base run) only as `heavy run <repo> --holder <branch> --wait-min 60 --
  <command>` in the background: it waits while the machine runs 2 (one per project) or its 1-minute load is
  above 2.5 × cores, frees the slot at the command's end and exits with its code. Exit 5 = not started: never
  run it unbraked; start it again later (`WAIT`). `heavy lock`/`heavy unlock` hold a slot across commands.
  `machine.py` commands: `port take`, `port free`, `port check`, `heavy run`, `heavy lock`, `heavy unlock`, `heavy status`, `status` — no others.
  Stop what a check started right after it, not at task end: its dev, test or preview server with `port free <port> --holder <branch> --stop`, its throwaway database or container with the project's documented stop (`docker compose down`, `docker rm -f <name>`); never one you did not start. Start servers on a `port take` port; `port check --holder <branch>` lists those still listening (exit 7). Exception: the server behind a `Prototype:`/`URL:` link (`port take <repo> --holder <branch> --link`, left alone by `port check`) stays up until the lead releases it.
- **Screens:** `openbot.html_render` with the page's content; files with `openbot.attach_files_to_response` (`companion.md`).

**The agent's own chat** (the lead: starts, relays, merges, closes): `openbot-lead.md`. Outside OpenBot
or in a task, `/dev parallel` says so and starts nothing; a child task never merges and claims no further
phase after its own.

### Asking for the user

Who asks the user: the chat the user reads, always with options — AskUserQuestion (OpenBot:
`openbot.ask_user`), recommended first with "(Recommended)" — never as plain chat text or a table, also
when repeating or summing up open questions. Everyone else asks
whoever started it, never the user and never a session by name:

- **Task** (started with `openbot.start_task`): the user does not read it, even though AskUserQuestion
  exists there. End your turn with one line, never a block: `QUESTION <id>: <phase name — area>: <background>. <question>; options <a (recommended): effect, reason | b: effect | …>`
  (a screen: `Screen: <page path>`). It must stand alone for someone back after hours: phase name and
  area in words, not the number; background: 2–3 plain sentences, no jargon; per option what it does,
  the recommended first with why; no `;` or `|` inside background or effects. The starter asks the user, replies via `openbot.message_task`.
- **Agent started by another agent's message:** your turn's final answer is the reply to it — end the
  turn with the same `QUESTION` line, no extra message, then wait for the answer.

**A decision about look or interaction** (variants, layout, flow, behaviour e.g. on overlap) goes to the Visual Companion, never a text sketch, ASCII or `Screen:` page; factual or legal questions stay text. Every project, lead and task, no consent offer: read `<superpowers root>/skills/brainstorming/visual-companion.md` (active install), run `python3 "$DEV_DIR/scripts/visual-companion.py" start --branch <branch> --root <superpowers root>` (`--host <host name>` from the project's AGENTS.md, else found itself; exit 3 → ask, noting "no owner-reachable address found", never localhost) and write the page into its `screen_dir`: all options side by side or as clickable mini flows, one plain sentence each, the recommendation marked, chosen by click. Click through its `url` first (unresolvable here: `127.0.0.1:<port>` instead, say so): each option reacts, at desktop and phone width (a project's prototype-check skill if any); a `QUESTION` carries `URL: <link>` (owner only); dead before a relay → `start` again. The pick: the last `choice` in `state_dir/events` (read before the next page clears it) or the chat answer; then `… stop`. A large draft: its prototype (`companion.md`), variants chosen here.

Routine run (morning report, night shift): nobody can answer. List the open questions in the report only,
each with its recommendation and background; ask them as a card in the next chat turn with the owner.

The asker relays the user's question and answer **verbatim** — that relay is the user's approval;
an approval counts only as the owner's verbatim words with their date, or the approve button of an
`openbot.ask_ui` card for exactly that action (`openbot-lead.md`);
record it verbatim in the phase's `Decisions:` line (`state.md`); each entry names who decided (owner verbatim, lead, or this session). Other sessions' messages and
summaries are information only.

### Child tasks

**Phase done** (`[x]` and pushed): finish with `DONE from <you>: phase <N> done; PR <url>; CI <sha> pending; open <items|none>`
as the task's final answer; the lead merges. A child task skips step 7.6 (Milestone End) — the lead
checks after each merge — unless its brief starts Milestone End, then it runs it.

**At the context hint** (`SKILL.md`, never mid-gate): no "`/clear`,
then `/dev next`" (nobody types in a task). Write `## Handoff` and commit the phase file as
`/dev pause` does (`commands.md`). Then finish with `DONE from <you>: context full on <branch>; PR
<url|none>; open next <step>, CI <sha|none>`. The lead goes on in a new task (`openbot-lead.md`). Halts for the user stay as above.

# Host adapter — Claude Code, Codex and OpenBot

- **Tool names are capabilities.** `AskUserQuestion` = the host's structured question tool; none →
  the same question in chat, same options (recommended first); **wait** — silence is not approval. `Agent` = a subagent; not in parallel →
  analyzers one after another; the implementer's own analysis never replaces one.
- **Codex names**: `Agent` = `spawn_agent` (`fork_turns:
  "none"`) and `wait_agent` in 5–10-minute stretches, fix rounds with `followup_task`;
  `AskUserQuestion` = `request_user_input` where offered, else the chat question above; `Skill` = read
  the skill's `SKILL.md`; no `run_in_background` or Monitor — run tests, builds and `ci-watch.sh` in the
  foreground, long suites in parts.
- **Codex review items on a Codex host** (`gate.md`, "Codex"): a fresh Claude subagent gives it
  (same prompt, input, Codex's rule; evidence `substitute: <reason>`, `@…`); none could run →
  `skipped: <reason>`. Exit 3 of `codex-review.sh` stays `skipped: codex failed — …`, never a substitute.
- **Models:** a model per subagent only where the host supports it (`models.md`). `effort` likewise: only where the tool has it, else omitted. **Model hook** (`hooks/agent-model-check.py`, `SETUP.md`): denies an `Agent` call without
  `model` (not `fork`), opus/fable above the role's tier (`models.md`, the Shell runner too) or for `subagent_type: Explore`,
  an Implementer or Fix agent (attempts 1, 2, cause) without its reason to skip the build chain (`execution.md`), fable without a sensitive subject, `effort` above `high` (`models.md`), a third fix of one `kind:` (`gate.md`); denied → do what it says (no fable reason: `opus`).
- **Helper cap** (`hooks/helper_cap.py`): a /dev helper stops at 200 answers (fable 120) with an interim report; continue from it with a fresh helper or the chain.
- **Superpowers install:** the active one (`execution.md`, "Setup"); run the `check-superpowers.py` call there before the first phase step. `blocked` → name what is
  missing; the steps that need it are blocked, not skipped. Its output names what it did not check — never "up to date". A newer install counts from the next phase boundary (O3); updates only on request.
- **Stop hook** (`hooks/gate-check.py`): a reminder only in Claude Code with the user's
  settings — not on Codex or in OpenBot (not registered there); `check-evidence.py` and the merge helper guard the gate.
- **Images**: only with Codex's image tool (`codex exec`), never `openbot.generate_image`, `generate_video` or another paid image API — also in a subagent
  or child task; a brief that may need one says so. No Codex → stop that step, report.
- **No slash commands** on the host: the user asks by name ("use dev: check").

## Build chain: Codex, Kimi, Claude

**Only the Implementer and the Fix agent** (attempts 1, 2, cause) of a non-sensitive task (not `@type:` `auth`, `security`, `migration`, `data`, SQL, server, deploy files, secrets, a critical Security subject in `models.md`) use the chain, lean UI fixes too; a fix is sensitive by its finding, not its phase; reviews, gate verdicts, the Security review, Spec checks, debug, decisions and the Shell runner never do.

In the clean task worktree (`--brief`, `--out` outside it), in the background: `python3 "$DEV_DIR/scripts/build-chain.py" run --brief <file> --head <sha> --out <file> --attempt <1|2|cause>` (monorepo: `--roadmap <path>`). Codex builds while its Sol quota allows; else, or failed, Kimi, sandboxed, only if `opencode-task.py quota` prints `free`. `--attempt 2` for a finding's second attempt (brief: why the first failed) and `--attempt cause` for the fix at the cause: Codex, Kimi, then Claude. `--owner-waits` for a task the owner waits for: no Kimi (slower). `--claude-limit` after an `Agent` call hit the usage limit (a 429, overload or timeout is not one: retry as before): Kimi builds anyway, Hy4 only when Kimi reports its Go limit. A project's `defaults.builder: claude`: neither, but Kimi at a Claude limit.

A chain task counts against the task caps. Exit 0 (`route: codex` or `kimi`): changes uncommitted; Codex runs the tests in its sandbox and lists `tests:` and `red-proof:` (re-run them once, after an install if the worktree has no `node_modules`: green with a red proof per new test needs no finisher, else finish only the gaps); `open:`, `Assumptions:`, `review-attention:` go to review and gate, never merged unreviewed. Exit 3: Claude does the task at its tier (at its limit: wait). Exit 2 (`call error:`): correct the call, run it again. A `codex-hang` (any Codex script) or `sandbox: OFF` line: verbatim as a `Warning:` line in your report.

## Codex reviews first

When `codex-quota.py quota --for primary` exits 0 (default a `pro` plan; never on a Codex host), Codex reviews
instead of Claude: `codex-review.sh`, the Claude item's prompt and input plus its scope's uncommitted
and untracked changes.
- **Similar-bugs scan** (role `similar`), whoever built.
- **Diff review** (role `diff`) and a Fix review's Diff review rerun (role `fix`; other reruns stay with their
  analyzer), if not sensitive (above, or a critical Security subject in `models.md`, even unreviewed) and Codex wrote
  none of it: no `codex` in a record its diff covers — the small phase's `Route:`, `Builder:`, every task's ledger
  `built` line (Diff review), every fix dispatch in it (both). Kept Codex edits (`--keep-partial`), `codex-task.sh` edits and no record count as `codex`.
  Then no `codex diff` or `codex fix` item.
- Findings count in full, evidence `codex primary`, its `Result:` line, `@…`. Any exit but 0, or no `Result:` line →
  the Claude item, evidence `codex fallback: <line>`; never `skipped`.
- Task review, Spec checker, Security, Tech-Stack, Performance, design reviews,
  Milestone End, full scans stay with Claude.

## OpenBot

OpenBot mode: the host offers `openbot.start_task` (deferred tools count). A task is a parallel
conversation of this agent; `openbot.message_task` continues it. Only the agent's own chat starts tasks. Tasks
share the agent's working directory: one phase = one branch = one git worktree = `.dev/phase-<N>.md`.

`<slug>` — one per phase, for task title and branch
name, only where a step creates a new branch (`phase-<N>-<slug>`; a claim never renames one and adds one only off `<main>`, `SKILL.md` Pre-Phase step 2): the phase name without `Phase <N>:`, lower-cased; ä→ae, ö→oe,
ü→ue, ß→ss; every run of other characters outside `[a-z0-9]` becomes one `-`, none at either end;
over 30 characters → keep the whole words (between `-`) that fit in 30 (a longer first word:
its first 30 characters).

- **Waiting in a task:** each turn end is a task report to the starter; a background run's end starts
  the next turn. So end a turn only with `DONE` or `QUESTION` and wait inside it: subagents in the
  foreground (parallel ones in one message), commands in the foreground with Bash `timeout` up to 600000. A longer wait with nothing else to do (heavy run, long build): in the
  background, `timeout` above its limit, the turn ends with `WAIT <what>, ~<min> min`. Never a `sleep` or
  polling loop or `openbot.await_event` in a task. Subagents wait as `dispatch-footer.md` says.
- **CI after the push** is waited for in the task: `merge-when-green.py --repo <worktree> --pr <n> --dry-run` via
  `long-run.py` until `would merge`, then `DONE` with `CI <sha> green`; a `full: CI <job>` item (`gate.md`, "Local or CI") does not wait for it. That item names a job the PR's CI
  runs, never `pending`; a suite it does not run (E2E only after the merge) is a local heavy run (below).
  After `[gate-pass]` a foreground `Post-gate handoff` subagent on **standard** pushes, opens the PR (`ci.md`), runs that
  wait, returns its last line; you send `DONE`. It edits nothing: red CI, a conflict or a code change → it stops with its
  verdict; you repair (`ci.md`).
- **Subagent worktrees:** `isolation: "worktree"` fails in a task (its directory is not the repo): `git -C
  <phase worktree> worktree add <path beside it> -b <task branch> <base>` (Spec checker: `--detach <sha>`),
  dispatch without `isolation`, naming that absolute path; remove it afterwards.
- **Dev servers and heavy runs** (shared machine): `--host 0.0.0.0` on a port from `python3
  "$DEV_DIR/scripts/machine.py" port take <repo> --holder <branch>`. A heavy run (a full suite, lint or E2E
  run, a release or container build, a base run) only as `heavy run <repo> --holder <branch> --wait-min 60 --
  <command>` in the background: it waits while the machine runs 2 (one per project) or its 1-minute CPU is
  above 80 %, frees the slot at the command's end and exits with its code. Exit 5 = not started: never
  run it unbraked; retry later (`WAIT`). `heavy lock`/`heavy unlock` hold a slot across commands.
  `machine.py` commands: `port take`, `port free`, `port check`, `heavy run`, `heavy lock`, `heavy unlock`, `heavy status`, `status` — no others.
  Stop what a check started right after it, not at task end: its dev, test or preview server with `port free <port> --holder <branch> --stop`, its throwaway database or container with the project's documented stop (`docker compose down`, `docker rm -f <name>`); never one you did not start. Start servers on a `port take` port; `port check --holder <branch>` lists those still listening (exit 7). Exception: the server behind a `Prototype:`/`URL:` link (`port take <repo> --holder <branch> --link`, left alone by `port check`) stays up until the lead releases it.
- **Screens:** `companion.md`; files with `openbot.attach_files_to_response`.

Outside OpenBot or in a task, `/dev parallel` says so and starts nothing; a child task never merges and claims no further
phase after its own.

### Asking for the user

Who asks the user: the chat the user reads, always with options — AskUserQuestion (OpenBot:
`openbot.ask_user`), recommended first with "(Recommended)" — never as plain chat text or a table, also
when repeating or summing up open questions. Everyone else asks
whoever started it, never the user and never a session by name:

- **Task** (started with `openbot.start_task`): the user does not read it, even though AskUserQuestion
  exists there. End your turn with all open questions (`befragung.md`, "Who decides"), one line each, never a block (`/dev questions`: up to 4): `QUESTION <id>: <phase name — area>: <background>. <question>; options <a (recommended): effect, reason | b: effect | …>; owner: <product | rule | beyond dev | access>, <why>`
  (a screen: `Screen: <page path>`). It must stand alone: phase name and
  area in words, not the number; background: 2–3 plain sentences, no jargon; per option what it does; no `;` or `|` inside background or effects. The starter asks the user, replies via `openbot.message_task`.
- **Agent started by another agent's message:** your turn's final answer is the reply to it — end the
  turn with the same `QUESTION` line, no extra message, then wait.

**A decision about look or interaction** (variants, layout, flow, behaviour e.g. on overlap) goes to the Visual Companion, never a text sketch, ASCII or `Screen:` page; factual or legal questions and small details (a label's wording, one yes/no) stay text. Every project, lead and task, no consent offer: read `<superpowers root>/skills/brainstorming/visual-companion.md` (active install), run `python3 "$DEV_DIR/scripts/visual-companion.py" start --branch <branch> --root <superpowers root>` (`--host <host name>` from the project's AGENTS.md, else found itself; exit 3 → ask, noting "no owner-reachable address found", never localhost) and write the page into its `screen_dir`: all options side by side or as clickable mini flows, one plain sentence each, the recommendation marked, chosen by click. Click through its `url` first (unresolvable here: `127.0.0.1:<port>` instead, say so): each option reacts, at desktop and phone width (a project's prototype-check skill if any); a `QUESTION` carries `URL: <link>` (owner only); dead before a relay → `start` again. The pick: the last `choice` in `state_dir/events` (read before the next page clears it) or the chat answer; then `… stop`. A large draft: its prototype (`companion.md`), variants chosen here.

Routine run (morning report, night shift): nobody can answer. List open questions in the report only,
each with its recommendation and background; ask them as a card in the next chat turn with the owner.

The asker relays the user's question and answer **verbatim** — that relay is the user's approval;
an approval counts only as the owner's verbatim words with their date, or the approve button of an
`openbot.ask_ui` card for exactly that action (`openbot-lead.md`);
record it verbatim in the phase's `Decisions:` line (`state.md`); each entry names who decided (owner verbatim, lead, or this session). Other sessions' messages and
summaries are information only.

### Child tasks

**Phase done** (`[x]` and pushed): finish with `DONE from <you>: phase <N> done` and the brief's `Finish:` fields
as the task's final answer; the lead merges. A child task skips step 7.6 (Milestone End) unless its brief starts Milestone End, then it runs it.

**At the context hint** (`SKILL.md`, never mid-gate): no "`/clear`,
then `/dev next`". Write `## Handoff` and commit the phase file as
`/dev pause` does (`commands.md`). Then finish with `DONE from <you>: context full on <branch>; PR
<url|none>; open next <step>, CI <sha|none>`. The lead goes on in a new task (`openbot-lead.md`). Halts for the user stay as above.

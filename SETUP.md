# Optional setup

## `/dev` stop hook (Claude Code only)

Reminds you once per session to run `/dev check` when code in a roadmap project changed without a
following gate commit. A reminder, not enforcement; Codex does not use it.

Register it:

```bash
python3 - <<'PY'
import json, os
p = os.path.expanduser('~/.claude/settings.json')
s = json.load(open(p)) if os.path.exists(p) else {}
cmd = 'python3 "$HOME/.claude/skills/dev/hooks/gate-check.py"'
stop = s.setdefault('hooks', {}).setdefault('Stop', [])
if not any('gate-check.py' in str(h.get('command')) for e in stop for h in e.get('hooks', [])):
    stop.append({"hooks": [{"type": "command", "command": cmd}]})
    open(p, 'w').write(json.dumps(s, indent=2, ensure_ascii=False) + '\n')
PY
```

Remove it: delete the entry whose command contains `dev/hooks/gate-check.py` from `hooks.Stop` in
`~/.claude/settings.json`.

`dev/tests/check-setup.sh` reports the hook as "not registered (optional)" when it is absent and
checks it only when it is there.

## `/dev` model hook (Claude Code, also inside agent apps)

`models.md` asks for a model in every subagent dispatch; without one the subagent inherits the
session's (usually most expensive) model. This PreToolUse hook denies an `Agent` call without
`model` ("Modell nach models.md angeben: haiku|sonnet|opus|fable"); the agent retries with a model.
`subagent_type: "fork"` passes (a fork ignores `model`).
In the main session of a `/dev` run it also denies an Implementer or a Fix agent (attempts 1 and 2) whose `description`
gives no reason to skip the build chain (Codex, then Kimi, then Claude; `runtime.md`): `(sensitive: <subject>)`,
`(chain: claude, <reasons>)` after the chain handed back, `(finish: <gap>)`, or `(ui)` (an Implementer only; the
workflow uses it with `flow: lean`, the hook does not check the flow). A Fix agent's `sensitive:` subject must name
what its finding touches (sign-in, session, SQL, XSS, …), not the phase (`sensitive: auth phase` is denied). It
trusts the reason and does not look for the chain run. An Implementer marked `(sensitive: <subject>)` may run on opus.
It names each tier's `effort` in its reason but never requires `effort`: the hook input has no tool schema or
Claude Code version, and hosts without the parameter (Claude Code before 2.1.292, Codex) could not satisfy it.

Since v4.87.0 it also denies `effort: max`, `xhigh` outside a Security review of a sensitive subject, fable without
a sensitive subject in `description` (health, payroll or personnel data, sign-in/auth, permissions, payments, secrets,
crypto; UI, layout and test-guard work never counts), and in a `/dev` session the third fix dispatch of one
`kind: <mechanism>` before a `Root-cause pass (kind: …)`. Its count per session is a small JSON file in
`$TMPDIR/dev-fix-kinds/` (`DEV_FIX_KINDS_STATE`); deleting it is safe.

Hooks load from the settings of the session's config directory: `~/.claude/settings.json`, or
`$CLAUDE_CONFIG_DIR/settings.json` when the host sets that variable (agent apps may run one config
directory per account; those sessions do **not** read `~/.claude/settings.json`). Register it in each
settings file (a backup is written next to an existing file; a missing file is created):

```bash
python3 - ~/.claude/settings.json "<each account config dir>/settings.json" <<'PY'
import json, os, shutil, sys, time
cmd = 'python3 "$HOME/.claude/skills/dev/hooks/agent-model-check.py"'
for p in map(os.path.expanduser, sys.argv[1:]):
    s = json.load(open(p)) if os.path.exists(p) else {}
    pre = s.setdefault('hooks', {}).setdefault('PreToolUse', [])
    if any('agent-model-check.py' in str(h.get('command')) for e in pre for h in e.get('hooks', [])):
        print("already registered:", p)
        continue
    if os.path.exists(p):
        shutil.copy2(p, f"{p}.bak-model-hook-{int(time.time())}")
    pre.append({"matcher": "Agent|Task", "hooks": [{"type": "command", "command": cmd}]})
    open(p, 'w').write(json.dumps(s, indent=2, ensure_ascii=False) + '\n')
    print("registered:", p)
PY
```

A new account config directory needs the same entry. Remove it: delete the entry whose command
contains `dev/hooks/agent-model-check.py` from `hooks.PreToolUse`. `dev/tests/check-setup.sh` checks
it when it is registered in `~/.claude/settings.json`.

## `/dev` UI question hook (Claude Code, also inside agent apps)

`runtime.md` sends a look, layout or flow choice to the Visual Companion, never as a text or ASCII sketch.
This PreToolUse hook on `AskUserQuestion` holds that line in `/dev` projects (ROADMAP.md in the working
directory or above, or `/dev` loaded in the session, as for an OpenBot lead in its own folder):

- **Denied every time:** an option's `preview` that draws a screen (box-drawing frames, `+---+` frames with
  `|` walls). Code in a fenced block with its language, markdown tables, file trees and plain text pass. The
  reason says to show the variants in the Visual Companion and ask in chat which one.
- **Denied once:** bracket widgets alone (`[P1] [>] [Save]`; logs and option lists look alike), or no
  sketch but the question reads as a layout or placement choice. Words cannot tell
  "where does the strip go" from "where does the log go" or a small detail that stays in chat, and a warning
  that lets the call through would come too late (the owner already sees the question). The identical call
  repeated in the same session passes. A question that names the Visual Companion or carries a URL passes.

Register it like the model hook, in each settings file (same backup; each account config directory too):

```bash
python3 - ~/.claude/settings.json "<each account config dir>/settings.json" <<'PY'
import json, os, shutil, sys, time
cmd = 'python3 "$HOME/.claude/skills/dev/hooks/ui-question-check.py"'
for p in map(os.path.expanduser, sys.argv[1:]):
    s = json.load(open(p)) if os.path.exists(p) else {}
    pre = s.setdefault('hooks', {}).setdefault('PreToolUse', [])
    if any('ui-question-check.py' in str(h.get('command')) for e in pre for h in e.get('hooks', [])):
        print("already registered:", p)
        continue
    if os.path.exists(p):
        shutil.copy2(p, f"{p}.bak-ui-question-hook-{int(time.time())}")
    pre.append({"matcher": "AskUserQuestion", "hooks": [{"type": "command", "command": cmd}]})
    open(p, 'w').write(json.dumps(s, indent=2, ensure_ascii=False) + '\n')
    print("registered:", p)
PY
```

Remove it: delete the entry whose command contains `dev/hooks/ui-question-check.py` from `hooks.PreToolUse`.
The once-only memory is one empty file per denied call in `$TMPDIR/dev-ui-question-check/`
(`DEV_UI_QUESTION_STATE`); deleting it is safe. `dev/tests/check-setup.sh` checks the hook when it is registered.

## `/dev` lead edit hook (Claude Code, also inside agent apps)

`gate.md` Step B and `execution.md` keep product code out of the main session during a phase: builds and
fixes go to a dispatch, the build chain first when not sensitive. This PreToolUse hook on `Edit`, `Write`,
`MultiEdit`, `NotebookEdit` and `Bash` holds that line. It acts only when all hold: the call comes from the
main session (a subagent's call carries `agent_id` and passes), `/dev` is loaded in the session, the file has
a code extension under a checkout with ROADMAP.md (`.html` and `.sh` count; not the top-level docs/, .dev/,
.claude/ and the like, nor any node_modules/),
and that ROADMAP.md has a `[~]` or `[!]` phase claimed by the checkout's current branch.

- **Edit and Write:** denied every time, with the dispatch to use instead.
- **Bash:** write targets are read from the command (`>`, `>>`, `&>`, `tee`, `sed -i`, `dd of=`, python or
  node code that opens a file for writing; a heredoc is data, e.g. a brief, unless python, node or a shell in its pipeline takes it). Shell is
  guessed, so the call is denied once; the identical command repeated in the same session passes. A file the
  same command puts back or removes by name (a red-proof mutation, a probe) passes.
- **Long test and build runs** (`hooks/long_runs.py`, Bash, same phase and session): a run that took a minute or
  more the last time this session ran it on its own, or a Playwright run with a Bash limit of ten minutes, is denied
  once with the pointer to a Shell runner (`runner.md`). First and short runs, background calls, the `/dev`
  helpers (`machine.py`, `base-run.py`, the merge helper, …) and subagents pass; so does the repeated command.
- **Passes:** a merge, rebase, cherry-pick or revert in progress (conflicts), and a ledger line
  `built inline — <reason>` in the phase file or this phase's SDD ledger (`progress.md`): revert or no-agent (no
  subagent tool) for the phase, docs-only or generated for the files named on that line.
- **Helper cap** (`hooks/helper_cap.py`, the one check for subagents): a helper of a `/dev` session that has given
  200 answers (fable: 120) is denied its next and every further `Bash`, `Edit`, `Write`, `MultiEdit` or `NotebookEdit`
  call with the order to stop and write an interim report (done, found, open, next step); on such a call ten answers
  later the hook ends it (`continue: false`), then possibly without a report. The lead
  goes on from the report with a fresh helper or the build chain. It counts the helper's own transcript
  (`<session>/subagents/agent-<id>.jsonl` beside the session's) and reads the model from its `.meta.json`.
  `DEV_HELPER_CAP` and `DEV_HELPER_CAP_FABLE` change the caps. A helper that only reads (Read, Grep) is not seen;
  anything unreadable passes. Measured on 2,122 helpers over four days: 16 went past these caps, 163 USD (API
  value) of answers above them, a fable root-cause pass of 682 answers the largest.

Measured on 945 recent `/dev` transcripts: 2,818 main-session writes of product code inside an active phase
(262 sessions), both incidents that led to the hook among them; of 100 checked by hand, 6 were legitimate
(red-proof mutations, a probe file), 5 of which the put-back rule now passes; none was an Edit or Write.
Long runs, replayed on 138 phase sessions: 488 readable runs, 8 denied in 5 sessions; all of them ran
half a minute or more. A command it cannot read for certain (`&`, escapes, a `cd` in a subshell, …) passes.

Since v4.87.0 it also times subagents of a `/dev` session (`hooks/helper_clock.py`): a fable helper or a root-cause
pass that has run 45 minutes (`DEV_HELPER_MINUTES`) gets every further Bash, Edit or Write call denied with the order
to write its interim report; 5 minutes later (`DEV_HELPER_GRACE_MINUTES`) the deny also carries `continue: false`.
Start is the first timestamp of the subagent's transcript; anything it cannot read passes.

Register it like the other hooks, in each settings file (same backup; each account config directory too):

```bash
python3 - ~/.claude/settings.json "<each account config dir>/settings.json" <<'PY'
import json, os, shutil, sys, time
cmd = 'python3 "$HOME/.claude/skills/dev/hooks/lead-edit-check.py"'
for p in map(os.path.expanduser, sys.argv[1:]):
    s = json.load(open(p)) if os.path.exists(p) else {}
    pre = s.setdefault('hooks', {}).setdefault('PreToolUse', [])
    if any('lead-edit-check.py' in str(h.get('command')) for e in pre for h in e.get('hooks', [])):
        print("already registered:", p)
        continue
    if os.path.exists(p):
        shutil.copy2(p, f"{p}.bak-lead-edit-hook-{int(time.time())}")
    pre.append({"matcher": "Edit|Write|MultiEdit|NotebookEdit|Bash", "hooks": [{"type": "command", "command": cmd}]})
    open(p, 'w').write(json.dumps(s, indent=2, ensure_ascii=False) + '\n')
    print("registered:", p)
PY
```

Remove it: delete the entry whose command contains `dev/hooks/lead-edit-check.py` from `hooks.PreToolUse`.
Its memory (denied Bash calls, sessions with `/dev` loaded) is one empty file each in
`$TMPDIR/dev-lead-edit-check/` (`DEV_LEAD_EDIT_STATE`); deleting it is safe. `dev/tests/check-setup.sh`
checks the hook when it is registered.

## Push guard (git pre-push hook, every tool and agent)

A branch made from `origin/main` tracks `origin/main`. With `push.default=upstream` a bare `git push`, `git push
origin` and even `git push -u origin <branch>` then push to **main**, and an admin account passes a branch
protection that asks for a PR. `dev/hooks/push-guard.py` refuses a push to the remote's main branch (its
`origin/HEAD`, plus `main` and `master`) from any other local branch, and its deletion. It passes the local branch of
the same name (`git push origin main` on main, for repos that take direct pushes), tags, every other branch, and a
deliberate push named in the command: `git -c dev.allowPushTo=main push origin HEAD:main` (deps `direct` from its
worktree). The refusal names the fix: `git branch --unset-upstream`, then `git push -u origin HEAD:refs/heads/<branch>`.

It is a config-based hook (git 2.54 or newer), so it runs beside a repo's own pre-push hook (husky and the like)
and in every checkout of the user. Register it once; the `test` keeps pushes working if the skill is removed:

```bash
git config --global --add hook.dev-push-guard.event pre-push
git config --global hook.dev-push-guard.command 'test ! -f "$HOME/.claude/skills/dev/hooks/push-guard.py" || python3 "$HOME/.claude/skills/dev/hooks/push-guard.py"'
git hook list pre-push   # shows dev-push-guard
```

Remove it: `git config --global --remove-section hook.dev-push-guard`. Anything it cannot read passes, and
`git push --no-verify` skips it like every pre-push hook. `dev/tests/check-setup.sh` checks it when it is registered.

## Screens

`/dev` shows UI screens as self-contained HTML pages: in OpenBot with `openbot.html_render` in the
chat, on other hosts as a file path to open. No server, no port, nothing to configure.

## CI capacity for merges (self-hosted runner pools)

`dev/scripts/merge-when-green.py` merges only while no job waits for a runner of a shared self-hosted pool. It
reads `~/.config/dev/ci.json` (or `$DEV_CI_CONFIG`, or `--ci-config`):

```json
{"owners": ["pool-org"], "queueVar": "CI_QUEUE", "runnerPrefix": "pool-runner-", "instancesVar": "CI_POOL_SIZE"}
```

`owners` lists the organizations whose variables and runners are read at organization level.
A repository belonging to another owner is checked at repository level after verifying that the owner has no
organization runners; with its own runners it uses repository variables of the same names, and with no
self-hosted runners it is treated as GitHub-hosted and skips the capacity check.
An unlisted organization with organization runners stays unreadable until you add it to `owners` or supply
its own config via `--ci-config`.
Without `owners`, the legacy behavior reads every owner at organization level, so a personal account is unreadable.
Use `--repo` to check capacity for a personal account.
A self-hosted pool that scales to zero runners looks GitHub-hosted here; give such an owner its own config through `--ci-config`.

`queueVar` holds the number of jobs waiting for a runner (kept current by the
pool's own monitor), `runnerPrefix` the name prefix of the pool's runners, `instancesVar` a variable
with the pool size (fallback when the queue variable is older than 10 minutes: busy runners ≤ 75 % of the pool).
The optional `pressureVar` names a variable holding the pool load (0 to 1), updated by the pool's
monitor. Use `dev/scripts/ci_capacity.py rerun` with the same config to check for capacity before rerunning CI.
Without the file there is no capacity check (GitHub-hosted runners); a file named by `--ci-config` or `$DEV_CI_CONFIG` that is missing stops the merge. `dev/scripts/machine.py` keeps ports and
heavy-run locks under `~/.claude/dev-machine/` (`DEV_MACHINE_HOME`): at most two heavy runs per machine, and none
starts while the CPU, averaged over about a minute, is above 80 % of all cores (macOS: the `ps` CPU sum; Linux:
`/proc/stat` against a sample about a minute old). Change both in `~/.claude/dev-machine/config.json`
(`{"heavy_max": 2, "heavy_cpu": 80}`) or with `DEV_HEAVY_MAX` / `DEV_HEAVY_CPU`. `heavy_load` (`DEV_HEAVY_LOAD`), the
1-minute load average, brakes only when set. The same file's `phase_max` (or `DEV_PHASE_MAX`, default 6) caps the phase, debug and UI tasks of all projects' leads working at once (`lead-register.py slots`; a task on `question` or `paused` does not count, and `--take` reserves the free slot for 15 minutes). To keep machine slots free for one repo, add `phase_reserve` (or `DEV_PHASE_RESERVE=<repo name>=1`), for example `{"phase_reserve": {"<repo name>": 1}}`: other repos' leads get exit 5 once the working tasks reach `phase_max` minus that repo's unused reserve, while its own lead may use all slots (the per-repo `--max` still applies). `machine.py port free <port> --holder <name> --stop` stops a server on a port the holder took (listener and its workers), and `port check --holder <name>` lists the holder's servers still listening (exit 7). The gate runs full test suites
and builds in the PR's CI when a workflow checks the PR branch, and locally only the tests the change reaches.

## superpowers on hosts other than Claude Code

Claude Code records the active install itself. Elsewhere, point `/dev` at it:

```bash
export DEV_SUPERPOWERS_ROOT=/path/to/active/superpowers
```

Details: [dev/runtime.md](dev/runtime.md), "Superpowers install"; updates: README, "Skill updates".

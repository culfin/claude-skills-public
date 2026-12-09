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
if not any(cmd in json.dumps(e) for e in stop):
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
It names each tier's `effort` in its reason but never requires `effort`: the hook input has no tool schema or
Claude Code version, and hosts without the parameter (Claude Code before 2.1.292, Codex) could not satisfy it.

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
    if os.path.exists(p):
        shutil.copy2(p, f"{p}.bak-model-hook-{int(time.time())}")
    pre = s.setdefault('hooks', {}).setdefault('PreToolUse', [])
    if not any(cmd in json.dumps(e) for e in pre):
        pre.append({"matcher": "Agent|Task", "hooks": [{"type": "command", "command": cmd}]})
    open(p, 'w').write(json.dumps(s, indent=2, ensure_ascii=False) + '\n')
    print("registered:", p)
PY
```

A new account config directory needs the same entry. Remove it: delete the entry whose command
contains `dev/hooks/agent-model-check.py` from `hooks.PreToolUse`. `dev/tests/check-setup.sh` checks
it when it is registered in `~/.claude/settings.json`.

## Screens

`/dev` shows UI screens as self-contained HTML pages: in OpenBot with `openbot.html_render` in the
chat, on other hosts as a file path to open. No server, no port, nothing to configure.

## CI capacity for merges (self-hosted runner pools)

`dev/scripts/merge-when-green.py` merges only while no job waits for a runner of a shared self-hosted pool. It
reads `~/.config/dev/ci.json` (or `$DEV_CI_CONFIG`, or `--ci-config`):

```json
{"queueVar": "CI_QUEUE", "runnerPrefix": "pool-runner-", "instancesVar": "CI_POOL_SIZE"}
```

`queueVar` is an organization variable holding the number of jobs waiting for a runner (kept current by the
pool's own monitor), `runnerPrefix` the name prefix of the pool's runners, `instancesVar` an organization variable
with the pool size (fallback when the queue variable is older than 10 minutes: busy runners ≤ 75 % of the pool).
Without the file there is no capacity check (GitHub-hosted runners); a file named by `--ci-config` or `$DEV_CI_CONFIG` that is missing stops the merge. `dev/scripts/machine.py` keeps ports and
heavy-run locks under `~/.claude/dev-machine/` (`DEV_MACHINE_HOME`): at most two heavy runs per machine, and none
starts while the 1-minute load average is above 2.5 × cores. Change both in `~/.claude/dev-machine/config.json`
(`{"heavy_max": 2, "heavy_load": 25}`) or with `DEV_HEAVY_MAX` / `DEV_HEAVY_LOAD`. The same file's `phase_max` (or `DEV_PHASE_MAX`, default 6) caps the phase tasks of all projects' leads working at once (`lead-register.py slots`). To keep machine slots free for one repo, add `phase_reserve` (or `DEV_PHASE_RESERVE=<repo name>=1`), for example `{"phase_reserve": {"<repo name>": 1}}`: other repos' leads get exit 5 once the working phases reach `phase_max` minus that repo's unused reserve, while its own lead may use all slots (the per-repo `--max` still applies). `machine.py port free <port> --holder <name> --stop` stops a server on a port the holder took (listener and its workers), and `port check --holder <name>` lists the holder's servers still listening (exit 7). The gate runs full test suites
and builds in the PR's CI when a workflow checks the PR branch, and locally only the tests the change reaches.

## superpowers on hosts other than Claude Code

Claude Code records the active install itself. Elsewhere, point `/dev` at it:

```bash
export DEV_SUPERPOWERS_ROOT=/path/to/active/superpowers
```

Details: [dev/runtime.md](dev/runtime.md), "Superpowers install"; updates: README, "Skill updates".

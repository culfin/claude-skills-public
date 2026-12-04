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
heavy-run locks under `~/.claude/dev-machine/` (`DEV_MACHINE_HOME`); at most two heavy runs per machine
(`DEV_HEAVY_MAX`).

## superpowers on hosts other than Claude Code

Claude Code records the active install itself. Elsewhere, point `/dev` at it:

```bash
export DEV_SUPERPOWERS_ROOT=/path/to/active/superpowers
```

Details: [dev/runtime.md](dev/runtime.md), "Superpowers install"; updates: README, "Skill updates".

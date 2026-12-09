# Shell runner — commands out, verdict back

A step that is only a command and its outcome goes to a **Shell runner** (cheap, `models.md`): test, lint, typecheck, build, E2E, base run, floor-guard, tests after a task merge, a merge's outcome. You keep what decides: gate verdicts, reading a failure to pick the fix, scope.

**Prompt** (description `Shell runner (<what>)`, then `dispatch-footer.md`): "In <abs dir> run in the foreground, in order: <commands verbatim>. Nothing else: edit nothing, fix nothing, never rerun to see whether it passes. Bash `timeout` 600000. Send each output to <abs log>, read each exit code without a pipe in between. Reply with only: `VERDICT: pass|fail|blocked`; `STATE: <id before → after>` (`python3 "$DEV_DIR/scripts/check-evidence.py" id`; outside a gate `git rev-parse --short=12 HEAD`); `CMD <n>: exit <code>; <counts as the tool prints them (base-run.py: first line, floor-guard.py: last line, on fail every finding line)>; <seconds>`, after a failed command `CMD <n>: not run`; `FAILED:` test ids, at most 30, then `+N more`; `ERRORS:` per failing command its first error block per distinct failing file verbatim, first failure line to its file:line (lint, typecheck: `file:line: message`), at most 40 lines; `LOG: <abs log>`."
`blocked`: a command did not start (tool missing, `heavy run` exit 5, Bash timeout). A background run that has ended: give log and exit code instead of commands; the runner only reads.

**Log triage** (standard): a failing CI run (`gh run view <id> --log-failed`) or long log; same reply, naming job and step.

**Merge:** the helper runs in the background as before; the runner never merges. At its end it gets log and your exit code and adds `MERGE: PR <n> <state>; commit <sha>; on origin/<main>: yes|no` (`git fetch -q`, `gh pr view <n> --json state,mergeCommit`, `git merge-base --is-ancestor`); exit ≠ 0: the log's last 15 lines.

**Servers:** a check that started a server or throwaway container ends with its stop (`runtime.md`) and `port check --holder <branch>` last; a port it lists → `fail`, naming it.

**You:** act on the verdict, never rerun the same step to read why it failed. Test command without counts, `pass` without `STATE`, or a `STATE` that is not your `check-evidence.py id` now: no evidence, dispatch again. ERRORS too thin to pick a fix: `Read` a window of `LOG`. The fix dispatch gets `FAILED` and `ERRORS` verbatim.

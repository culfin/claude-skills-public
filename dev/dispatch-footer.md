Never stop or signal a process you did not start in this session; to clean up, stop only PIDs you recorded at start.
Delete only files and directories you created in this session and recorded (e.g. the path `mktemp` returned); never use globs or wildcards on shared locations such as /tmp, /var/folders, $TMPDIR, or a worktree you did not create.
A command that may take over 4 minutes: `python3 "$DEV_DIR/scripts/long-run.py" -- '<command>'` (Bash `timeout` 300000), then the `wait` call it prints until it says `exit`. No wait loop of your own.

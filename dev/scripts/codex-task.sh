#!/usr/bin/env bash
# codex-task.sh — hands one bounded, mechanical task to Codex instead of a Claude subagent.
#
#   codex-task.sh --brief <file> --head <sha> --out <file> --allow <glob>... [--timeout-min 60]
#                 [--keep-partial]
#
# For work a fixed rule decides: triage or sorting by given rules (report only, no file changes),
# the same edit across many files (translation files, test locators, renames), mechanical
# adjustments after a dependency update. The caller must never ask for work on sign-in, sessions,
# permissions, secrets, crypto, payments, migrations, seeds or data. The script refuses paths
# that look sensitive (in /dev's own repository it may change exactly dev/scripts/xcrun-seed.sh
# and dev/tests/test_xcrun_seed.py, within --allow). Run from a clean worktree at --head (never the
# main checkout); --brief holds the rules and the input, --allow the globs Codex may change (`*` crosses `/`).
# Same preflight (codex-hang), sandbox, checks, sweep and exit codes as codex-build.sh (it runs it with --task): only the
# worktree and a scratch dir are writable, no network, no commit, no push. Exit 0 = changes left
# uncommitted in the worktree, --out = `worker: codex-task`, model, files and Codex's report (its
# `open:` lists cases the rules did not decide). The caller always reviews the diff (Diff review
# by Claude) before committing. Exit 3 = `fallback: <reason>`, worktree reset unless
# --keep-partial; then do the task with a Claude subagent.
# Model and effort: codex-config.py, kind task.
main() {
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
exec bash "$here/codex-build.sh" --task "$@"
}
main "$@"; exit $?

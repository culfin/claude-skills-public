# Merge method and own commits — what the repo allows

Read before the first merge or push of a run (`merge`, `audit`, `setup`, `promote`). A repo may allow only one
merge method, or take changes on the dev branch only by pull request.

## Settle once per run (from the repo, never ask the user)

```bash
OWNER_REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
METHOD=$(python3 "$DEPS_DIR/scripts/repo_rules.py" method --repo "$OWNER_REPO" --base "$DEV_BRANCH") || exit 1
LAND=$(python3 "$DEPS_DIR/scripts/repo_rules.py" push --repo "$OWNER_REPO" --base "$DEV_BRANCH") || exit 1
echo "merge method: $METHOD, own commits: $LAND"
```

- **`METHOD`** is `squash` where allowed, else `merge`, else `rebase`. A written project rule (`AGENTS.md`,
  `CLAUDE.md`, `CONTRIBUTING.md`) goes first: add `--prefer <method>`. The script fails when GitHub does not
  allow that method → STOP and show the conflict; do not pick another one.
- **`LAND`** is `direct` or `pr`. A written project rule that own changes go through a PR also means `pr`.
- The answers come from the repo's settings and written rules, not from the user: do not ask which method to use.
- Follow what the script prints on stderr. With a merge queue its command replaces every merge-helper line of this
  skill; record and clean up only once the PR is `MERGED`.
- Shell calls do not share variables: in a later call write the two answers out or ask again.
- **Never test this with a push.** GitHub lets an admin's push through although the branch asks for a PR, so a
  push that works proves nothing. With `pr`, never push to the dev branch, and never merge with `--admin`.

## Land own commits

Every commit this skill makes itself — lockfile, updates beyond Dependabot, tests, warning fixes, overrides,
reverts, setup files, prod → main — reaches the dev branch this way.

**`direct`:** `git push origin $DEV_BRANCH`, then record it: `ledger.py commit HEAD "<label>"` (merge runs).

**`pr`:** one branch and one PR per purpose.

```bash
TOPIC="deps/lockfile-$(date +%Y%m%d-%H%M)"         # or overrides, revert-PACKAGE, setup, sync-prod
git switch -c "$TOPIC"                             # before committing
# Already committed on the local dev branch? The commits are now on $TOPIC too; put the local pointer back:
#   git branch -f "$DEV_BRANCH" "origin/$DEV_BRANCH"
git push -u origin "HEAD:refs/heads/$TOPIC"     # never a bare push: it may go to $DEV_BRANCH
gh pr create --base "$DEV_BRANCH" --head "$TOPIC" --title "<commit subject>" --body "<what and why>"
```

1. Merge with the dev skill's merge helper. It waits until every required check is green on the PR's head (none
   reported yet is not green), waits for a free runner pool, and merges exactly that head with exactly this method:
   `python3 "$DEV_SCRIPTS/merge-when-green.py" --repo . --pr <N> --method $METHOD --head <sha>` (the SHA you pushed). Exit 4 = red → fix on the branch
   and run it again; exit 1 with "not allowed" = the method is refused, STOP and show it. A sync of prod into the
   dev branch uses `--method merge` where GitHub and the project rule allow it: squashed, git forgets the link and
   the next promote conflicts again. Without the dev skill: the same checks by hand, then
   `gh pr merge <N> --match-head-commit <sha>` with the method flag.
2. The helper keeps the branch: `git push origin --delete "$TOPIC"`.
3. `git switch "$DEV_BRANCH" && git pull --ff-only origin "$DEV_BRANCH"`, then `ledger.py pr <N> "<label>" --method $METHOD` (merge runs).

**GitHub wants a review** (`gh pr view <N> --json reviewDecision` → `REVIEW_REQUIRED`): leave the PR open, name it in
the report as "waiting for review: <url>", and treat the steps that need it (final CI, promote) as not done.

**During a merge run** own commits wait for the last PR merge anyway (pattern 28). With `pr` they go on one branch
made then. A revert does not wait: its own PR, at once. Until it is merged the dev branch stays broken: say so.

## After each merge: the ledger

```bash
python3 "$DEPS_DIR/scripts/ledger.py" pr <N> "<package>" --method $METHOD   # after `git pull`; records what landed
python3 "$DEPS_DIR/scripts/ledger.py" find <sha>           # whose commit is this? exit 1 = not this run's
python3 "$DEPS_DIR/scripts/ledger.py" revert <sha>         # reverts that entry locally, then land it as above
```

`revert` looks at the commit, not at the settings: a merge commit needs `git revert -m 1`, a rebase merge has several
commits. A plain `git revert <sha>` is right only for a squash.

# /deps promote — Detailed Instructions

Creates a PR to promote dependency updates from main to prod, merges it itself once green, checks live, and
syncs branches after the merge. Only a change to the live database or another owner matter (`SKILL.md`, "Who
decides") stops at an approval card.

## Pre-flight

**All checks must pass. If any fails → STOP.**

1. **Read branch config:**
   ```bash
   DEV_BRANCH=$(python3 "$DEPS_DIR/scripts/branch_config.py" devBranch) || exit 1
   PROD_BRANCH=$(python3 "$DEPS_DIR/scripts/branch_config.py" prodBranch) || exit 1   # empty = single-trunk repo, no promote
   [ -n "$PROD_BRANCH" ] || { echo "prodBranch is null: single-trunk repo, nothing to promote"; exit 0; }
   ```
2. **Pull latest dev branch:** `git checkout $DEV_BRANCH && git pull origin $DEV_BRANCH`
3. **Does prod hold content main lacks?** (content, not commit topology — see Safety Rule 14)
   ```bash
   git fetch origin $PROD_BRANCH
   # Does prod hold content that main lacks? Merge prod into main *in memory* (nothing is written
   # to the working tree or any branch) and compare the result with main's tree. Equal = main already
   # contains everything; merge-only topology is fine. Unlike counting --no-merges commits, this also
   # catches content introduced INSIDE a merge commit (a conflict resolution or hotfix on prod).
   # Needs git >= 2.38. A conflict (non-zero exit) counts as "prod has own content".
   MERGED=$(git merge-tree --write-tree origin/$DEV_BRANCH origin/$PROD_BRANCH 2>/dev/null | head -1) || MERGED=conflict
   if [ "$MERGED" = "$(git rev-parse origin/$DEV_BRANCH^{tree})" ]; then PROD_OWN_CONTENT=0; else PROD_OWN_CONTENT=1; fi
   ```
   - `PROD_OWN_CONTENT == 1` → a hotfix or a conflict resolution landed on prod. Merge prod into the
     dev branch first, push, and let CI run on the new dev head (step 4 then checks that SHA):
     ```bash
     git merge origin/$PROD_BRANCH --no-edit
     ```
     Land it by `own-commits.md`: pushed, or as a PR where the dev branch asks for one.
   - `PROD_OWN_CONTENT == 0` → **do nothing**, even if prod is ahead by promote merge commits. main
     already contains everything; a sync merge would only move merge nodes around.
4. **Candidate CI — every required check green on exactly the commit you promote:**
   ```bash
   OWNER_REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
   CANDIDATE=$(git rev-parse origin/$DEV_BRANCH)          # the commit the promote PR will carry
   # Every check run on exactly this commit (not "the newest run on the branch"):
   gh api "repos/$OWNER_REPO/commits/$CANDIDATE/check-runs" --paginate \
     --jq '.check_runs[] | "\(.name)\t\(.status)\t\(.conclusion)"'
   # Which checks are required: branch protection, if readable (404/403 = not readable →
   # the required set is every workflow that runs on a push to $DEV_BRANCH):
   REQUIRED=$(gh api "repos/$OWNER_REPO/branches/$DEV_BRANCH/protection/required_status_checks" \
     --jq '.checks[].context' 2>/dev/null) || REQUIRED=""   # on 404/403 gh prints the error body to stdout
   ```
   Green means: at least one run exists for `CANDIDATE`, **every required check is present** in that
   list, and each is `completed` / `success`. An empty list is "not started", not green. `queued`,
   `in_progress`, `cancelled`, `timed_out` or `skipped` on a required check is not green. A required check that
   never ran because its workflow skips such commits (`paths-ignore`) is not green either — the candidate
   is unverified; say so instead of promoting. A green run
   of an *older* commit proves nothing about this one — after any merge, rebase or conflict
   resolution the candidate SHA changes and this step starts over. Not green → STOP:
   "CI on $CANDIDATE is not green (<check>: <state>). Wait or fix before promoting."
5. **Check report exists:** `.deps/last-report.md`
   - If not → warn: "No merge report found. Showing diff instead."

## Steps

### 1. Load report

Read `.deps/last-report.md` for PR body content.

### 2. Show diff

```bash
git log --oneline origin/$PROD_BRANCH..origin/$DEV_BRANCH
```

Display summary: "N commits will be promoted to prod" with the list.

If no diff → "main and prod are already in sync. Nothing to promote."

### 3. Create PR

```bash
# Check for existing PR first
EXISTING_PR=$(gh pr list --base $PROD_BRANCH --head $DEV_BRANCH --state open --json url --jq '.[0].url' 2>/dev/null)

if [ -n "$EXISTING_PR" ]; then
  echo "PR already exists: $EXISTING_PR"
else
  DATE=$(date +%Y-%m-%d)
  gh pr create \
    --base $PROD_BRANCH \
    --head $DEV_BRANCH \
    --title "chore(deps): promote dependency updates ($DATE)" \
    --body "$(cat .deps/last-report.md)"
fi
```

### 3a. Handle PR conflicts (if any)

If the promote PR shows conflicts (e.g., `changelog.json`, `pnpm-lock.yaml`):

**NEVER resolve conflicts by pushing directly to prod.** This violates Safety Rule #2 and causes prod to diverge from main.

**Correct workflow:**
1. Close the conflicting PR: `gh pr close <number>`
2. Merge prod into main to pick up any prod-only commits:
   ```bash
   git checkout $DEV_BRANCH && git pull origin $DEV_BRANCH
   git fetch origin $PROD_BRANCH
   git merge origin/$PROD_BRANCH --no-edit
   # Resolve any conflicts here — on main, not on prod
   ```
   Land it by `own-commits.md`: pushed, or as a PR where the dev branch asks for one.
3. Recreate the promote PR (go back to Step 3)

This ensures all conflict resolution happens on main, and prod only ever receives clean merges via PR.

### 4. Merge it yourself, unless the owner must decide

**a) What prod allows:** `METHOD=$(python3 "$DEPS_DIR/scripts/repo_rules.py" method --repo "$OWNER_REPO" --base "$PROD_BRANCH" --prefer merge)`.
The promote needs a merge commit (a rebase gives prod new SHAs, the branches diverge). Exit 1, or a method other
than `merge` → no merge; report the conflict, changing the setting is the owner's call. A merge queue, or a
`reviewDecision` of `REVIEW_REQUIRED` or `CHANGES_REQUESTED` (`gh pr view <N> --json reviewDecision`) → that is the
repo's limit: report the PR as waiting for it, never work around it (also not with rights that could bypass it).
Note the PR's head: `HEAD_SHA=$(gh pr view <N> --json headRefOid -q .headRefOid)`; steps b to d hold for that head
only.

**b) Owner decision?** Read what the promote ships: `git diff --stat origin/$PROD_BRANCH...origin/$DEV_BRANCH` and
the diff of anything that looks like one of these:

| Ships … | Signs in the diff |
|---|---|
| a live-database change | `migrations/`, `migrate/`, `*.sql`, `schema.prisma`, drizzle / alembic / Flyway / Liquibase files, seed or backfill scripts that run on deploy |
| secrets | `.env*`, keys, a changed secret name in a deploy workflow |
| payments | payment provider code or config, prices |
| messages to real people | mail / SMS / push senders, newsletter jobs that a deploy starts |
| a store release | app store / Play upload steps, version bumps of a mobile app |

One hit → **do not merge**. Ask with an approval card (`openbot.ask_ui` confirm; from a `/dev` task: `QUESTION`)
carrying scope (PR, what it ships, the hit), risk (what cannot be taken back, e.g. a migration that drops data)
and rollback (step c). Merge only after the owner approved exactly this PR at this head; a new head is a new card.
A dependency update counts as a hit only when its release notes say the new version changes the database itself
on deploy (its own schema migrations, data rewrites at start-up). No hit → go on, unasked.

**c) Rollback first.** Write into your answer, before merging: the live version now (`git rev-parse
origin/$PROD_BRANCH`), the way back (a PR to `$PROD_BRANCH` reverting the promote merge commit,
`git revert -m 1 <merge sha>`, merged the same way, or the project's own rollback if its AGENTS.md names one) and
how long it takes.

**d) Merge** with the dev skill's merge helper: it waits for green CI and a free runner pool, merges with exactly
this method and only at the checked head, and with `--follow-deploy` waits for the deploy run that the merge starts:

```bash
python3 "$DEV_SCRIPTS/merge-when-green.py" --repo . --pr <N> --method merge --head "$HEAD_SHA" --follow-deploy
```

| Exit | Means | Next |
|---|---|---|
| 0 | merged, deploy green or none | step e |
| 8 | merged, deploy red | step c's rollback, then step e |
| 9 | merged, deploy still running at the limit | wait for that run, then step e |
| 1 with "--head" | the PR has a new head (main moved) | back to pre-flight step 4 on the new head; with a card: a new card |
| other | no merge | report it with the helper's last line |

Without the dev skill: the same checks by hand (pre-flight step 4 on `HEAD_SHA`, a pool with free runners), then
`gh pr merge <N> --match-head-commit "$HEAD_SHA"` with the merge-commit flag, and watch the deploy run it starts.

**e) Check live** as the project's AGENTS.md says; without such a rule: the live version is the merge commit (the
deploy run's commit, or the version the site reports), the live URL answers, the core functions
work (clicked through, not just a 200), tracking arrives, and the error tracker and logs show no new errors since
the merge (`/sentry check` where the project has it). Red → roll back at once by step c, check again, and report
"promote rolled back: <why>". Green → report "promote <sha> live, checked", then step 5.

If the project's written rules keep production merges manual, stop after step a and report the PR instead.

### 5. Sync-back after merge (tidiness, not correctness)

**Right after the promote merge (step 4)**, without asking, prod has a merge commit that main doesn't know about. Syncing it back keeps `origin/main..origin/prod` at zero, so any later count there means real drift at a glance. Skipping it is harmless: a promote merge node is merge-only divergence, which Safety Rule 14 explicitly does not treat as drift.

> **Scope:** this runs only when `/deps promote` itself created the PR and it was merged — here the sync-back deliberately pulls back `/deps`'s *own* fresh promote merge commit (so it uses the raw `PROD_AHEAD`, unlike the Step 3 pre-flight, which compares content). If this repo promotes via a different workflow that intentionally skips sync-back (e.g. a project's own prod-release command, leaving prod ahead by merge nodes by design), `/deps promote` is not the promote path and this step does not run — do not retrofit a sync-back onto that workflow.

**`LAND=pr` (`own-commits.md`) → skip this step**: the dev branch takes PRs only, and a PR for a merge node alone is not worth it.

**Option A: Automatic (same run, the normal case)**

```bash
git fetch origin $PROD_BRANCH $DEV_BRANCH
LAND=$(python3 "$DEPS_DIR/scripts/repo_rules.py" push --repo "$OWNER_REPO" --base "$DEV_BRANCH")
PROD_AHEAD=$(git rev-list --count origin/$DEV_BRANCH..origin/$PROD_BRANCH)

if [ "$LAND" != direct ]; then
  echo "Sync-back skipped: $DEV_BRANCH takes pull requests only."
elif [ "$PROD_AHEAD" -gt 0 ]; then
  git checkout $DEV_BRANCH
  git pull origin $DEV_BRANCH
  git merge origin/$PROD_BRANCH --no-edit
  git push origin $DEV_BRANCH
  echo "✅ Branches synchronized. prod is no longer ahead."
else
  echo "✅ Branches are already in sync."
fi
```

**Option B: The merge was not this run's (a repo limit, an owner card)**

Nothing picks it up later — and nothing needs to. `/deps` status and the Step 3 pre-flight compare content, and a promote merge node adds none (Safety Rule 14). prod simply stays ahead by merge-only commits; the next promote PR works the same either way.

A later `/deps promote` or status run that finds prod ahead only by merge nodes needs no sync: nothing breaks,
it is not drift.

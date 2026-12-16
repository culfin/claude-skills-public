# Who decides, and deps in a /dev project

Read at the start of every run that may change something (`merge`, `audit`, `promote`, `setup`, `close`).

## Who decides

deps decides and acts by itself: merge method and landing way (from the repo's rules, never a question), merging green
PRs, reverts, sync-back, **the promote to prod and its merge**, and code suggestions. A merge whose deploy migrates a
dev or staging database is deps' own call too, a shared one included: before the merge, announce it (migration, database,
who shares it) in the PR comment and to the lead or the other sessions; the promote of that migration to live still
needs the card. Only the owner decides (approval
card: scope, risk, rollback; `promote.md` step 4): a change to the **live database** (a migration or data change that
the promote deploys), payments, secrets, messages to real people, store releases. What the repo reserves for a person
(a required review, a merge queue) is a limit, never worked around. A written project rule that production merges stay
manual wins.

## In a /dev project (ROADMAP.md in the repo root)

There only a task the project lead started changes code. A deps run that changes anything (`merge`, `audit`, `promote`,
`setup`, `close`, a sync of prod into main) runs as such a task: the lead records it (`$DEV_SCRIPTS/lead-register.py
set <repo> deps-<command> --kind other --task <id> --branch <branch> --worktree <path>`; `other` takes no phase slot)
and starts it with the brief `/deps <command>`; the lead itself runs none of it.

- **Worktree:** its own, from a fresh `origin/$DEV_BRANCH` (`git worktree add <path> -b deps-<command>-<date> --no-track
  origin/$DEV_BRANCH`; a branch that tracks the dev branch pushes to it), never the main checkout. There
  `git checkout $DEV_BRANCH && git pull` means `git pull --ff-only origin $DEV_BRANCH`, and a push to the dev branch
  (`direct` only) is `git -c dev.allowPushTo=$DEV_BRANCH push origin HEAD:$DEV_BRANCH` (the push guard, SETUP.md).
- **Heavy runs** (installs, type checks, test suites) take the machine's heavy slot:
  `python3 "$DEV_SCRIPTS/machine.py" heavy run <project> --holder <branch> -- <command>`.
- **End:** `DONE` or `QUESTION` as `/dev` tasks do. deps merges its own PRs, so the `DONE` line carries no PR link
  (the lead would merge it): `DONE from deps-<command>: <result>`; a PR left for the owner goes into a `QUESTION`,
  one held by a repo limit into the report below.

`check` and the status view only read and run anywhere; there the status reports prod content that main lacks and
leaves the sync to the next deps task.

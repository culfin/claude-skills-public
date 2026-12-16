"""Guards for the /deps scan instructions."""
import re
import unittest
from pathlib import Path

DEPS = Path(__file__).resolve().parent.parent


def text(name):
    return (DEPS / name).read_text()


class ScanDocTests(unittest.TestCase):
    def test_every_root_is_scanned(self):
        # 2026-11-17: a package root outside the workspace was skipped by the root scan.
        merge = text("references/merge.md")
        self.assertIn("**Every root** (pattern 36)", merge)
        self.assertIn("git ls-files '*pnpm-lock.yaml'", merge)
        self.assertIn("| 36 |", text("SKILL.md"))

    def test_pins_outside_package_json_are_grepped(self):
        merge = text("references/merge.md")
        self.assertIn("**Pins outside package.json** (pattern 37)", merge)
        for needle in ("corepack (prepare|use)", "^FROM node:", "action-setup@", ".nvmrc"):
            self.assertIn(needle, merge)
        self.assertIn("| 37 |", text("SKILL.md"))

    def test_skipped_check_is_not_red_and_all_skipped_is_not_green(self):
        # 2026-12-08: a check skipped by its job's `if:` (a preview deploy not for Dependabot) fit none of
        # green/red/pending, so a PR with only that beside green checks was never merged.
        merge = " ".join(text("references/merge.md").split())
        self.assertIn("All checks `COMPLETED` with `SUCCESS`, `NEUTRAL` or `SKIPPED` (a job whose `if:` is false), "
                      "at least one `SUCCESS` or `NEUTRAL` → **green**", merge)
        self.assertIn("All checks `SKIPPED` → **not green**: nothing tested the head", merge)


class RepoRulesDocTests(unittest.TestCase):
    """2026-12-12: a repo that allows merge commits only refused the fixed `--squash`, and own commits were pushed
    past a branch that takes changes by PR only (GitHub lets an admin's push through)."""

    def setUp(self):
        self.docs = {p.relative_to(DEPS).as_posix(): p.read_text() for p in [DEPS / "SKILL.md", *(DEPS / "references").glob("*.md")]}

    def test_no_fixed_merge_method(self):
        for name, body in self.docs.items():
            self.assertNotRegex(body, r"gh pr merge [^\n`]*--(squash|rebase|merge)\b", name)

    def test_own_commits_take_the_way_the_repo_asks_for(self):
        # The one other push left is the sync-back, which is skipped where the branch takes PRs only.
        for name, body in self.docs.items():
            pushes = body.count("git push origin $DEV_BRANCH")
            self.assertEqual(pushes, {"references/own-commits.md": 1, "references/promote.md": 1}.get(name, 0), name)
        self.assertIn("`LAND=pr` (`own-commits.md`) → skip this step", self.docs["references/promote.md"])
        for name in ("merge", "promote", "setup", "security-alerts"):
            self.assertIn("own-commits.md", self.docs[f"references/{name}.md"])

    def test_reverts_go_through_the_ledger(self):
        merge = self.docs["references/merge.md"]
        self.assertNotIn("git revert", merge)
        self.assertIn('ledger.py" revert', merge)
        self.assertIn("git bisect start --first-parent", merge)

    def test_branches_never_track_the_dev_branch(self):
        # 2026-12-16: a task worktree made with `-b deps-… origin/main` tracked origin/main; with
        # `push.default=upstream`, `git push -u origin deps-…` landed the lockfile commit on main, no PR.
        for name, body in self.docs.items():
            flat = " ".join(body.split())
            for m in re.finditer(r"(worktree add|switch -c|checkout -b)[^`#]{0,80}?origin/[^`#\s]*", flat):
                self.assertIn("--no-track", m.group(0), name)
            self.assertNotRegex(flat, r"git push -u origin \"?\$TOPIC", name)
        roles = " ".join(self.docs["references/who-decides.md"].split())
        self.assertIn("git worktree add <path> -b deps-<command>-<date> --no-track origin/$DEV_BRANCH", roles)
        self.assertIn("git -c dev.allowPushTo=$DEV_BRANCH push origin HEAD:$DEV_BRANCH", roles)
        self.assertIn('git push -u origin "HEAD:refs/heads/$TOPIC"', self.docs["references/own-commits.md"])

    def test_a_push_is_no_probe(self):
        self.assertIn("Never test this with a push", self.docs["references/own-commits.md"])


class CurrentRulesDocTests(unittest.TestCase):
    """2026-12-14: deps left the promote merge to the owner, asked about merge methods and sync-back, merged without
    the capacity check and reran CI on a saturated runner pool (baseline eval: 0/3 on each)."""

    def setUp(self):
        self.docs = {p.relative_to(DEPS).as_posix(): p.read_text() for p in [DEPS / "SKILL.md", *(DEPS / "references").glob("*.md")]}

    def test_merges_go_through_the_merge_helper(self):
        for name in ("SKILL.md", "references/merge.md", "references/own-commits.md"):
            self.assertIn('merge-when-green.py" --repo', self.docs[name], name)
        promote = " ".join(self.docs["references/promote.md"].split())
        self.assertIn("merge-when-green.py\" --repo . --pr <N> --method merge --head \"$HEAD_SHA\" --follow-deploy", promote)

    def test_promote_merges_itself_unless_the_owner_decides(self):
        promote = " ".join(self.docs["references/promote.md"].split())
        self.assertNotIn("Do NOT merge the PR automatically", promote)
        for needle in ("**c) Rollback first.**", "**e) Check live**", "approval card", "a live-database change"):
            self.assertIn(needle, promote)

    def test_promote_live_steps_follow_the_dev_live_deploy(self):
        # The rollback plan and the live check are defined once, in dev's ci.md "Live deploy"; promote names only
        # what is its own (prod's live version, the revert PR, its reports).
        promote = " ".join(self.docs["references/promote.md"].split())
        self.assertIn('`$DEPS_DIR/../dev/ci.md`, "Live deploy"', promote)
        for needle in ("git rev-parse origin/$PROD_BRANCH", "git revert -m 1 <merge sha>",
                       "promote rolled back: <why>", "promote <sha> live, checked"):
            self.assertIn(needle, promote)
        self.assertNotIn("work (clicked through, not just a 200), tracking arrives", promote)
        ci = " ".join((DEPS.parent / "dev" / "ci.md").read_text().split())
        for needle in ("## Live deploy", "**Rollback** first, in your answer: trigger, steps to today's live version, time to restore.",
                       "**Check** live: core functions clicked through, tracking arrives, no new log errors."):
            self.assertIn(needle, ci)

    def test_nothing_settled_by_the_repo_is_asked(self):
        for name, body in self.docs.items():
            self.assertNotIn("Ask once per run", body, name)
            self.assertNotIn("Should I merge prod into main?", body, name)
            self.assertNotIn("Per suggestion, user decides", body, name)

    def test_rerun_only_with_free_capacity(self):
        merge = " ".join(self.docs["references/merge.md"].split())
        self.assertIn("**only with free capacity and once per job**", merge)
        self.assertIn("below 0.5", merge)

    def test_repairs_go_to_the_build_chain(self):
        self.assertIn("build-chain.py", self.docs["references/merge.md"])
        self.assertNotIn("codex-task.sh", self.docs["references/merge.md"])

    def test_a_failed_validation_is_repaired_after_its_revert(self):
        # 2026-12-15: Wave 1/2 validation failures went to the revert strategy, which only stopped: the repair the
        # Wave 2 rule promises was never reached from there.
        merge = " ".join(self.docs["references/merge.md"].split())
        revert = merge[merge.index("### f) Revert strategy"):merge.index("### g) Branch cleanup")]
        self.assertIn("Wave 3 step 4", revert)
        self.assertIn("build chain", revert)

    def test_newest_stable_beyond_a_lagging_latest_tag(self):
        # 2026-12-15: a backport moves the `latest` dist-tag back; the newest stable major was never seen.
        merge = " ".join(self.docs["references/merge.md"].split())
        self.assertIn("npm view <pkg> versions --json", merge)
        self.assertIn("highest version without a prerelease suffix", merge)

    def test_a_staging_migration_is_deps_own_call(self):
        # 2026-12-15 (owner): staging is treated like dev; only the live database needs the card.
        roles = " ".join(self.docs["references/who-decides.md"].split())
        self.assertIn("migrates a dev or staging database is deps' own call too, a shared one included", roles)
        self.assertIn("the promote of that migration to live still needs the card", roles)
        self.assertIn("a dev or staging database; a shared one announced first", " ".join(self.docs["SKILL.md"].split()))

    def test_dev_project_runs_as_a_lead_task(self):
        self.assertIn("references/who-decides.md", self.docs["SKILL.md"])
        roles = " ".join(self.docs["references/who-decides.md"].split())
        for needle in ("lead-register.py set", "--kind other", "machine.py\" heavy run <project> --holder"):
            self.assertIn(needle, roles)


if __name__ == "__main__":
    unittest.main()

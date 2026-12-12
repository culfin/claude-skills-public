"""Guards for the /deps scan instructions."""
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

    def test_a_push_is_no_probe(self):
        self.assertIn("Never test this with a push", self.docs["references/own-commits.md"])


if __name__ == "__main__":
    unittest.main()

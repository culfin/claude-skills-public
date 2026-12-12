import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest

spec = importlib.util.spec_from_file_location("repo_rules", Path(__file__).resolve().parents[1] / "scripts/repo_rules.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

CLASSIC = {"enabled": True, "required_status_checks": {"contexts": [], "enforcement_level": "off"}}
NONE = {"enabled": False, "required_status_checks": {"contexts": [], "enforcement_level": "off"}}


def fake(squash=True, merge=True, rebase=True, rules=(), seen=NONE, full=None, calls=None, queue=None,
         origin="git@github.com:o/r.git", names=None):
    """gh stand-in. An str answer is an error text."""
    def run(cmd, **_):
        if cmd[0] == "git":
            urls = origin if "--all" in cmd else origin.split("\n")[0]
            return subprocess.CompletedProcess(cmd, 0 if origin else 2, f"{urls}\n", "")
        path = cmd[2]
        if calls is not None:
            calls.append(cmd)
        if path == "graphql":
            answer = {"data": {"repository": {"squashMergeAllowed": squash, "mergeCommitAllowed": merge,
                                              "rebaseMergeAllowed": rebase, "mergeQueue": queue}}}
        elif path.count("/") == 2:
            answer = {"full_name": (names or {}).get(path[6:], path[6:])}
        elif "/rules/branches/" in path:
            answer = rules if isinstance(rules, str) else [list(rules)]
        elif path.endswith("/protection"):
            answer = full if full is not None else "Not Found (HTTP 404)"
        else:
            answer = seen if isinstance(seen, str) else {"protected": True} if seen is None else {"protection": seen}
        if isinstance(answer, str):
            return subprocess.CompletedProcess(cmd, 1, "", answer)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(answer), "")
    return run


def quiet(fn, *args, **kw):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        return fn(*args, **kw), err.getvalue()


class MethodTests(unittest.TestCase):
    def method(self, prefer=None, **kw):
        return quiet(module.method, "o/r", "main", prefer, run=fake(**kw))[0]

    def test_squash_stays_the_default(self):
        self.assertEqual(self.method(), "squash")

    def test_merge_commit_only_repo(self):
        self.assertEqual(self.method(squash=False, rebase=False), "merge")

    def test_rebase_only_repo(self):
        self.assertEqual(self.method(squash=False, merge=False), "rebase")

    def test_project_rule_goes_first(self):
        self.assertEqual(self.method("merge"), "merge")

    def test_project_rule_github_refuses_fails(self):
        with self.assertRaisesRegex(module.Unreadable, "wants `squash`, GitHub allows on main: merge"):
            self.method("squash", squash=False, rebase=False)

    def test_ruleset_narrows_the_repo_settings(self):
        rule = {"type": "pull_request", "parameters": {"allowed_merge_methods": ["merge"]}}
        self.assertEqual(self.method(rules=[rule]), "merge")

    def test_a_merge_queue_sets_the_method(self):
        for kw in ({"queue": {"configuration": {"mergeMethod": "REBASE"}}},  # classic protection: only GraphQL shows it
                   {"rules": [{"type": "merge_queue", "parameters": {"merge_method": "REBASE"}}]}):
            answer, err = quiet(module.method, "o/r", "main", None, run=fake(**kw))
            self.assertEqual(answer, "rebase", kw)
            self.assertIn("without --delete-branch", err)
            with self.assertRaisesRegex(module.Unreadable, "the project rule wants `merge`.*queue"):
                self.method("merge", **kw)
        answer, err = quiet(module.method, "o/r", "main", None, run=fake(queue={"configuration": None}))
        self.assertEqual(answer, "squash")
        self.assertIn("merge queue", err)
        self.assertIn("--match-head-commit", err)
        self.assertIn("leave --method out", err)

    def test_unreadable_protection_is_said(self):
        self.assertIn("not readable", quiet(module.method, "o/r", "main", None, run=fake(squash=False, seen=CLASSIC))[1])

    def test_linear_history_excludes_merge_commits(self):
        self.assertEqual(self.method(squash=False, rules=[{"type": "required_linear_history"}]), "rebase")
        self.assertEqual(self.method(squash=False, seen=CLASSIC,
                                     full={"required_linear_history": {"enabled": True}}), "rebase")

    def test_nothing_allowed_fails(self):
        with self.assertRaises(module.Unreadable):
            self.method(squash=False, rebase=False, rules=[{"type": "required_linear_history"}])

    def test_merge_queue_is_named(self):
        _, err = quiet(module.method, "o/r", "main", run=fake(rules=[{"type": "merge_queue"}]))
        self.assertIn("without a method flag", err)

    def test_unreadable_settings_fail(self):
        def run(cmd, **_):
            return subprocess.CompletedProcess(cmd, 1, "", "HTTP 502")
        with self.assertRaises(module.Unreadable):
            module.method("o/r", "main", run=run)


class PushTests(unittest.TestCase):
    def push(self, **kw):
        return module.push("o/r", "main", run=fake(**kw))[0]

    def test_open_branch(self):
        self.assertEqual(self.push(), "direct")

    def test_ruleset_asks_for_pr_or_checks(self):
        for kind in ("pull_request", "required_status_checks", "merge_queue"):
            self.assertEqual(self.push(rules=[{"type": kind}]), "pr", kind)

    def test_rules_that_do_not_stop_a_push(self):
        self.assertEqual(self.push(rules=[{"type": "deletion"}, {"type": "non_fast_forward"}]), "direct")

    def test_classic_protection_without_enforced_admins(self):
        # An admin's push passes here; the rule still asks for a PR.
        full = {"required_pull_request_reviews": {"required_approving_review_count": 0}, "enforce_admins": {"enabled": False}}
        self.assertEqual(self.push(seen=CLASSIC, full=full), "pr")

    def test_classic_protection_that_asks_for_neither(self):
        self.assertEqual(self.push(seen=CLASSIC, full={"allow_deletions": {"enabled": False},
                                                       "lock_branch": {"enabled": False}}), "direct")

    def test_required_checks_readable_without_admin(self):
        seen = {"enabled": True, "required_status_checks": {"contexts": ["ci"]}}
        self.assertEqual(self.push(seen=seen), "pr")

    def test_unreadable_rules_mean_pr(self):
        self.assertEqual(self.push(seen=CLASSIC), "pr")
        self.assertEqual(self.push(rules="HTTP 403: Resource not accessible"), "pr")

    def test_protected_without_a_summary_is_looked_up(self):
        self.assertEqual(self.push(seen=None, full="Resource not accessible (HTTP 403)"), "pr")
        self.assertEqual(self.push(seen=None, full={"required_pull_request_reviews": {"x": 1}}), "pr")
        self.assertEqual(self.push(seen=None, full="Branch not protected (HTTP 404)"), "direct")

    def test_plan_without_rulesets(self):
        self.assertEqual(self.push(rules="Upgrade to GitHub Pro or make this repository public (HTTP 403)"), "direct")

    def test_missing_branch_fails(self):
        with self.assertRaises(module.Unreadable):
            self.push(seen="Branch not found (HTTP 404)")

    def test_branch_with_slash_is_encoded(self):
        calls = []
        module.push("o/r", "release/dev", run=fake(calls=calls))
        self.assertIn("repos/o/r/branches/release%2Fdev", [c[2] for c in calls])

    def test_reads_only(self):
        calls = []
        quiet(module.method, "o/r", "main", run=fake(calls=calls))
        module.push("o/r", "main", run=fake(seen=CLASSIC, calls=calls))
        for c in calls:
            self.assertFalse({"-X", "--method", "-F", "--input"} & set(c), c)
            self.assertTrue(c[2] == "graphql" or "-f" not in c, c)


class OriginTests(unittest.TestCase):
    """Rules are read from --repo, pushes go to origin: both must be the same repo."""
    def push(self, **kw):
        return quiet(module.push, "o/r", "main", run=fake(**kw))[0][0]

    def test_same_repo_in_every_spelling(self):
        for url in ("git@github.com:o/r.git", "https://github.com/O/R", "ssh://git@host-alias/o/r.git/", "git@work:o/r"):
            self.assertEqual(self.push(origin=url), "direct", url)

    def test_fork_checkout_stops(self):
        with self.assertRaisesRegex(module.Unreadable, "origin is me/r, not o/r"):
            self.push(origin="git@github.com:me/r.git")

    def test_every_push_url_counts(self):
        with self.assertRaisesRegex(module.Unreadable, "origin is me/r, not o/r"):
            self.push(origin="git@github.com:o/r.git\ngit@github.com:me/r.git")

    def test_a_local_mirror_says_nothing_about_the_repo(self):
        for url in ("../remote.git", "/srv/git/me/r.git", "file:///srv/git/me/r.git"):
            self.assertEqual(self.push(origin=url), "direct", url)

    def test_renamed_repo_is_the_same(self):
        self.assertEqual(self.push(origin="https://github.com/o/old-name.git", names={"o/old-name": "o/r"}), "direct")

    def test_outside_a_checkout_nothing_is_pushed_from_here(self):
        self.assertEqual(self.push(origin=""), "direct")


if __name__ == "__main__":
    unittest.main()

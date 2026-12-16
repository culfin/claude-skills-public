# dev/hooks/test_push_guard.py
"""push-guard.py as a git pre-push hook: another branch never lands on the remote's main branch by accident.

Origin 2026-12-16: four commits reached a protected main without a PR. Each came from a branch made from
origin/main (so it tracked origin/main) in a checkout with `push.default=upstream`; there even
`git push -u origin <branch>` pushes to main, and an admin account passes the branch protection.
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "push-guard.py"
SETUP = Path(__file__).resolve().parents[2] / "SETUP.md"


def git_has_config_hooks():
    r = subprocess.run(["git", "hook", "list", "pre-push"], capture_output=True, text=True,
                       cwd=tempfile.gettempdir())
    return r.returncode != 129  # older git: `list` is an unknown subcommand (usage, 129)


@unittest.skipUnless(git_has_config_hooks(), "git without config-based hooks (`git hook list`, git 2.54+)")
class PushGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(os.path.realpath(self.tmp.name))
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": str(base / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        (base / "gitconfig").write_text("")
        self.remote = base / "remote.git"
        self.git(base, "init", "-q", "--bare", "-b", "main", str(self.remote))
        self.repo = base / "repo"
        self.git(base, "clone", "-q", str(self.remote), str(self.repo))
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")
        self.git(self.repo, "push", "-q", "origin", "HEAD:refs/heads/main")
        self.git(self.repo, "remote", "set-head", "origin", "main")
        self.git(self.repo, "config", "push.default", "upstream")
        self.git(self.repo, "config", "hook.dev-push-guard.event", "pre-push")
        self.git(self.repo, "config", "hook.dev-push-guard.command", f'python3 "{HOOK}"')
        self.base = base

    def git(self, cwd, *args, check=True):
        r = subprocess.run(["git", *args], cwd=cwd, env=self.env, capture_output=True, text=True)
        if check and r.returncode:
            raise AssertionError(f"git {' '.join(args)}: {r.stderr}")
        return r

    def remote_sha(self, branch):
        out = self.git(self.repo, "ls-remote", "origin", f"refs/heads/{branch}").stdout.split()
        return out[0] if out else None

    def tracking_branch(self, name="feat"):
        wt = self.base / name
        self.git(self.repo, "fetch", "-q", "origin")
        self.git(self.repo, "worktree", "add", "-q", str(wt), "-b", name, "origin/main")
        self.git(wt, "commit", "-q", "--allow-empty", "-m", name)
        return wt

    def test_tracking_branch_push_to_main_is_refused(self):
        wt = self.tracking_branch()
        main = self.remote_sha("main")
        for cmd in (["push"], ["push", "-u", "origin", "feat"], ["push", "origin"]):
            r = self.git(wt, *cmd, check=False)
            self.assertNotEqual(r.returncode, 0, cmd)
            self.assertEqual(self.remote_sha("main"), main, cmd)
            self.assertIn("git push -u origin HEAD:refs/heads/feat", r.stderr)
            self.assertIn("git branch --unset-upstream", r.stderr)

    def test_explicit_refspec_passes(self):
        wt = self.tracking_branch()
        main = self.remote_sha("main")
        self.git(wt, "push", "-q", "-u", "origin", "HEAD:refs/heads/feat")
        self.assertEqual(self.remote_sha("feat"), self.git(wt, "rev-parse", "HEAD").stdout.strip())
        self.assertEqual(self.remote_sha("main"), main)

    def test_main_to_main_passes(self):
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "direct")
        self.git(self.repo, "push", "-q", "origin", "main")
        self.assertEqual(self.remote_sha("main"), self.git(self.repo, "rev-parse", "HEAD").stdout.strip())

    def test_other_branch_to_main_needs_the_opt_in(self):
        wt = self.tracking_branch("deps-merge")
        r = self.git(wt, "push", "origin", "HEAD:main", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("git -c dev.allowPushTo=main push", r.stderr)
        self.git(wt, "-c", "dev.allowPushTo=main", "push", "-q", "origin", "HEAD:main")
        self.assertEqual(self.remote_sha("main"), self.git(wt, "rev-parse", "HEAD").stdout.strip())

    def test_deleting_main_is_refused(self):
        self.git(self.repo, "push", "-q", "origin", "HEAD:refs/heads/keep")
        r = self.git(self.repo, "push", "origin", "--delete", "main", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIsNotNone(self.remote_sha("main"))

    def test_remote_default_branch_other_than_main_is_guarded(self):
        self.git(self.repo, "push", "-q", "origin", "HEAD:refs/heads/trunk")
        self.git(self.repo, "fetch", "-q", "origin")
        self.git(self.repo, "remote", "set-head", "origin", "trunk")
        wt = self.base / "f2"
        self.git(self.repo, "worktree", "add", "-q", str(wt), "-b", "f2", "origin/trunk")
        self.git(wt, "commit", "-q", "--allow-empty", "-m", "f2")
        trunk = self.remote_sha("trunk")
        self.assertNotEqual(self.git(wt, "push", "-u", "origin", "f2", check=False).returncode, 0)
        self.assertEqual(self.remote_sha("trunk"), trunk)

    def test_tags_and_other_branches_pass(self):
        self.git(self.repo, "tag", "v1")
        self.git(self.repo, "push", "-q", "origin", "v1", "HEAD:refs/heads/other")
        self.assertIsNotNone(self.remote_sha("other"))

    def test_setup_registers_it_as_a_global_pre_push_hook(self):
        setup = SETUP.read_text()
        self.assertIn("git config --global --add hook.dev-push-guard.event pre-push", setup)
        self.assertIn('hook.dev-push-guard.command \'test ! -f "$HOME/.claude/skills/dev/hooks/push-guard.py" || '
                      'python3 "$HOME/.claude/skills/dev/hooks/push-guard.py"\'', setup)


if __name__ == "__main__":
    unittest.main()

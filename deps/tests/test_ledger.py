"""Recording and reverting merges of all three kinds, in a real git repo."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LEDGER = Path(__file__).resolve().parents[1] / "scripts/ledger.py"


class LedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.bin = Path(tmp.name) / "bin"
        self.repo.mkdir()
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text('#!/bin/sh\ncat "$GH_ANSWER"\n')
        gh.chmod(0o755)
        self.answer = Path(tmp.name) / "pr.json"
        self.env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "GH_ANSWER": str(self.answer),
                    "TZ": "UTC", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")
        self.dates = {}
        self.commit("base", "base")
        self.run_ledger("start")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, name, subject):
        (self.repo / name).write_text(subject)
        self.git("add", "-A")
        self.git("commit", "-qm", subject)
        return self.git("rev-parse", "HEAD")

    def run_ledger(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(LEDGER), *args], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0 if ok else 1, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def files(self):
        return set(self.git("ls-files").split())

    def branch(self, *names):
        """A PR branch with one commit per file; main moves on meanwhile."""
        self.git("switch", "-qc", "pr")
        shas = [self.commit(n, f"bump {n}") for n in names]
        self.dates = {f"bump {n}": self.git("log", "-1", "--date=format-local:%Y-%m-%dT%H:%M:%SZ", "--format=%ad", s)
                      for n, s in zip(names, shas)}
        self.git("switch", "-q", "main")
        self.commit("other", "someone else")
        return shas

    def merged(self, names, state="MERGED"):
        oid = self.git("rev-parse", "HEAD")
        self.answer.write_text(json.dumps({"state": state, "mergeCommit": {"oid": oid},
                                           "commits": [{"messageHeadline": f"bump {n}", "authoredDate": self.dates.get(
                                               f"bump {n}", "2001-01-01T00:00:00Z")} for n in names]}))
        return oid

    def test_merge_commit(self):
        inner = self.branch("a", "b")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #7", "pr")
        tip = self.merged(["a", "b"])
        self.run_ledger("pr", "7", "pkg")
        self.commit("later", "later")
        self.assertIn("#7 pkg", self.run_ledger("find", inner[0]))  # a commit inside the merge is this run's too
        plain = subprocess.run(["git", "-C", str(self.repo), "revert", "--no-edit", tip], env=self.env, capture_output=True)
        self.assertNotEqual(plain.returncode, 0)  # why ledger.py exists
        self.run_ledger("revert", tip)
        self.assertEqual(self.files(), {"base", "other", "later"})

    def test_squash(self):
        self.branch("a", "b")
        self.git("merge", "-q", "--squash", "pr")
        self.git("commit", "-qm", "bump a and b (#7)")
        tip = self.merged(["a", "b"])
        self.assertIn("--method", self.run_ledger("pr", "7", "pkg", ok=False))  # squash or rebase: not guessed
        self.run_ledger("pr", "7", "pkg", "--method", "squash")
        self.run_ledger("revert", tip[:10])
        self.assertEqual(self.files(), {"base", "other"})

    def test_squash_never_takes_a_neighbour_with_the_same_subject(self):
        self.branch("a", "b")
        self.commit("foreign", "bump a")  # someone else's commit right below
        self.git("merge", "-q", "--squash", "pr")
        self.git("commit", "-qm", "bump b")
        tip = self.merged(["a", "b"])
        self.run_ledger("pr", "7", "pkg", "--method", "squash")
        self.run_ledger("revert", tip)
        self.assertEqual(self.files(), {"base", "other", "foreign"})

    def test_rebase_that_cannot_be_attributed_is_refused(self):
        self.branch("a", "b")
        self.git("cherry-pick", "main..pr")
        self.merged(["a", "other name"])
        self.assertIn("by hand", self.run_ledger("pr", "7", "pkg", "--method", "rebase", ok=False))

    def test_rebase_never_takes_a_neighbour_with_the_same_subject(self):
        self.branch("a", "b")
        (self.repo / "foreign").write_text("x")
        self.git("add", "-A")
        self.git("commit", "-qm", "bump a", "--date", "2020-02-02T02:02:02Z")  # the PR's own "bump a" did not land
        self.git("cherry-pick", "pr")
        self.merged(["a", "b"])
        self.assertIn("by hand", self.run_ledger("pr", "7", "pkg", "--method", "rebase", ok=False))

    def test_rebase_with_a_subject_github_shortens(self):
        long = "bump " + "x" * 90
        self.branch("a", "b")
        self.git("cherry-pick", "pr~1")
        self.git("cherry-pick", "pr")
        self.git("commit", "-q", "--amend", "-m", long)
        self.merged(["a", "b"])
        pr = json.loads(self.answer.read_text())
        pr["commits"][1]["messageHeadline"] = long[:69] + "…"
        self.answer.write_text(json.dumps(pr))
        self.run_ledger("pr", "7", "pkg", "--method", "rebase")

    def test_rebase_with_several_commits(self):
        self.branch("a", "b")
        self.git("cherry-pick", "main..pr")
        self.merged(["a", "b"])
        first = self.git("rev-parse", "HEAD~1")
        self.run_ledger("pr", "7", "pkg", "--method", "rebase")
        self.run_ledger("revert", first)
        self.assertEqual(self.files(), {"base", "other"})

    def test_foreign_commit_is_refused(self):
        self.branch("a")
        foreign = self.git("rev-parse", "HEAD")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #7", "pr")
        self.merged(["a"])
        self.run_ledger("pr", "7", "pkg")
        self.assertIn("Not from this run", self.run_ledger("revert", foreign, ok=False))
        self.assertIn("a", self.files())

    def test_own_commit(self):
        sha = self.commit("lock", "chore: lockfile")
        self.run_ledger("commit", "HEAD", "lockfile")
        self.run_ledger("revert", sha)
        self.assertNotIn("lock", self.files())

    def test_open_pr_is_not_recorded(self):
        self.merged(["a"], state="OPEN")
        self.assertIn("not merged", self.run_ledger("pr", "7", "pkg", ok=False))

    def test_start_empties_and_tree_stays_clean(self):
        self.run_ledger("commit", "HEAD", "x")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.run_ledger("start")
        self.run_ledger("find", "HEAD", ok=False)


if __name__ == "__main__":
    unittest.main()

"""codex-task.sh refuses paths that look sensitive (codex-build-util.py SENSITIVE, used by `scope`).

A path heuristic, fail closed: `seed` stays refused everywhere (database seeds, key and wallet seeds, random seeds
a seeder may use). The only exception is /dev's own xcrun cache seed at its exact repository paths
(`dev/scripts/xcrun-seed.sh` and its test), and only in /dev's own repository (same git common directory
as the running checker, so linked worktrees count): a /dev run there must be able to change them. A copy of the
checker vendored in another repository changes nothing while /dev runs its own checker. The same paths
in another repository, and the same name anywhere else, are refused. `auth` keeps matching inside `author`: an author role can own sign-in code,
and spelling cannot tell the two apart. Every path refused before for auth, sessions, secrets, crypto,
permissions, migrations, payments, SQL or `.env` still is.
"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

UTIL = Path(__file__).resolve().parents[1] / "scripts" / "codex-build-util.py"
_spec = importlib.util.spec_from_file_location("codex_build_util", UTIL)
util = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(util)

SEEDS = [
    "db/seeds.rb", "db/seeds/users.rb", "seeds/001_users.js", "prisma/seed.ts", "supabase/seed.sql",
    "db/demo_seed.rb", "database/seeders/DatabaseSeeder.php", "app/UserSeeder.php", "src/database/seeds/x.ts",
    "priv/repo/seeds.exs", "src/db/seed.ts", "scripts/seed-db.js", "scripts/seedDatabase.ts", "cmd/seed/main.go",
    "data/initial-seed.json", "config/initial_seed.yaml", "fixtures/seed_users.csv", "src/users.seed.ts",
    "scripts/db-seed.js", "scripts/dbseed.ts", "db/test_seeds/a.rb", "SEEDS/A.RB", "seed_data.json",
    "migrations/0001_seed.sql", "lib/seeding/run.ts", "scripts/run-seeds.ts", "scripts/run_seed.ts",
    "scripts/demo_seed.rb", "lib/tasks/initial-seed.exs", "src/test_seed.ts",
    # seed entry points outside data dirs, joined to any word (review, round 1)
    "lib/tasks/initialSeed.rake", "users/management/commands/loadseed.py", "src/bootstrap/InitialUserSeed.ts",
    "priv/repo/prodseed.exs", "cmd/demoseed/main.go", "scripts/mongooseSeed.ts",
    # random data a seeder inserts, and key or wallet seeds (crypto)
    "scripts/bootstrap/20260101000000-random-seed.js", "ml/random_seed.py", "src/rng-seed.rs",
    "wallet/mnemonicSeed.ts", "wallet/bip39Seed.ts", "src/linseed_oil.ts",
    # the tool exception is the exact path: the same name elsewhere, or another word next to it, is refused
    # (review, round 2)
    "scripts/xcrun-seed.sh", "xcrun_seed.py", "tools/XCRUN-SEED.SH", "prisma/xcrun-seed.ts", "prisma/xcrun_seed.ts",
    "db/fixtures/20261215-xcrun-seed.json", "wallet/xcrun-seed-backup.json", "scripts/2xcrun-seed.sh",
    "a/dev/scripts/xcrun-seed.sh", "dev/scripts/xcrun-seed.sh.bak", "dev/scripts/xcrun-seeds.sh",
    "dev/scripts/notxcrun-seed.sh", "dev/tests/test_xcrun_seed.py.orig", "dev/scripts/xcrun-seed.shx",
    "dev/scripts/xcrun-seed.sh/../../../prisma/seed.ts",
    # case-only variants of the exact paths (review, round 3)
    "Dev/scripts/xcrun-seed.sh", "dev/scripts/Xcrun-seed.sh", "dev/scripts/xcrun-seed.SH",
    "DEV/TESTS/TEST_XCRUN_SEED.PY", "dev/tests/test_xcrun_seed.Py",
]
NOT_SEEDS = ["dev/scripts/xcrun-seed.sh", "dev/tests/test_xcrun_seed.py"]
STILL_SENSITIVE = [
    # auth and sign-in, including what starts with "author" but means access control
    "src/auth/login.py", "src/authorization/policy.ts", "src/authorize.ts", "src/authorise.py",
    "src/authority.ts", "lib/oauth.ts", "src/authors_auth.py", "src/author/login.ts", "src/jwt.ts",
    "src/passwords.py", "app/session_store.rb", "src/credentials.ts", "src/permissions.ts", "src/rbac.py",
    "src/acl.py", "lib/crypto.ts", "lib/decrypt.go",
    # "author" stays refused: an author role can own sign-in code (review, rounds 1 and 2)
    "src/access/AuthOrGuest.ts", "src/authOrApiKey.ts", "src/AuthOr.ts", "src/AUTHORIZE.ts", "src/AuthorBio.tsx",
    "src/author/sign-in.ts", "src/AUTHOR_2FA.ts", "src/checkauthor.ts", "AUTHORS", "content/authors/jane.md",
    # secrets and env
    "config/secrets.yml", ".env", ".env.local", "web/.env.production",
    # migrations, schema, SQL
    "db/migrate/2024_add.rb", "migrations/0001_init.py", "src/migration.ts", "prisma/schema.prisma",
    "db/structure.sql", "queries/report.SQL",
    # payments
    "src/payment.ts", "src/billing/plan.ts", "lib/stripe.ts",
]


class SensitivePattern(unittest.TestCase):
    def test_database_seeds_are_refused(self):
        for own in (False, True):
            missed = [p for p in SEEDS if not util.sensitive(p, own_repo=own)]
            self.assertEqual(missed, [], f"own_repo={own}")

    def test_the_xcrun_seed_passes_only_in_the_own_repository(self):
        self.assertEqual([p for p in NOT_SEEDS if util.sensitive(p, own_repo=True)], [])
        self.assertEqual([p for p in NOT_SEEDS if not util.sensitive(p, own_repo=False)], [])
        self.assertEqual([p for p in NOT_SEEDS if not util.SENSITIVE.search(p)], [])

    def test_exception_is_exact_string_equality(self):
        for p in ("dev/scripts/xcrun-seed.sh\n", "dev/scripts/xcrun-seed.sh ", "./dev/scripts/xcrun-seed.sh",
                  "dev//scripts/xcrun-seed.sh", "dev/scripts/xcrun-seed.sh\u2028bak"):
            self.assertTrue(util.sensitive(p, own_repo=True), repr(p))

    def test_other_kinds_stay_refused(self):
        for own in (False, True):
            missed = [p for p in STILL_SENSITIVE if not util.sensitive(p, own_repo=own)]
            self.assertEqual(missed, [], f"own_repo={own}")


def git(cwd, *args):
    env = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "HOME": str(cwd), "PATH": "/usr/bin:/bin",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


class ScopeCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def repo(self, own, worktree_only=False):
        """A git worktree whose committed HEAD holds a copy of the checker when own (or vendored) is set.

        own: the scope check runs that copy, so the worktree is the checker's own repository.
        Otherwise the scope check runs the checker of this checkout, a different repository."""
        top = self.root / ("own" if own else "other")
        (top / "dev" / "scripts").mkdir(parents=True)
        git(top, "init", "-q")
        (top / "README.md").write_text("x\n")
        git(top, "add", "README.md")
        checker = top / "dev" / "scripts" / "codex-build-util.py"
        if own:
            checker.write_text(UTIL.read_text())
            git(top, "add", "dev/scripts/codex-build-util.py")
        git(top, "commit", "-q", "-m", "base")
        if worktree_only:                     # a worker that writes the checker cannot make the repo "own"
            checker.write_text(UTIL.read_text())
        return top

    def scope(self, files, top=None, raw=None, checker=None):
        report = self.root / "report"
        report.write_text(raw if raw is not None else "files:\n" + "".join(f"- {f}\n" for f in files))
        if checker is None:                   # the checker of the worktree's own repo when it holds one, else ours
            own = top / "dev" / "scripts" / "codex-build-util.py" if top else None
            checker = own if own and own.exists() and top.name == "own" else UTIL
        args = [sys.executable, str(checker), "scope", "--report", str(report), "--allow", "*"]
        if top is not None:
            args += ["--top", str(top)]
        r = subprocess.run(args, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_xcrun_seed_passes_in_the_own_repository(self):
        top = self.repo(own=True)
        self.assertEqual(self.scope(["dev/scripts/xcrun-seed.sh", "dev/tests/test_xcrun_seed.py"], top), (0, ""))

    def test_xcrun_seed_is_refused_in_another_repository(self):
        for top in (self.repo(own=False), None):
            rc, out = self.scope(["dev/scripts/xcrun-seed.sh"], top)
            self.assertEqual(rc, 3, out)
            self.assertIn("task touched a sensitive path: dev/scripts/xcrun-seed.sh", out)

    def test_a_linked_worktree_of_the_own_repository_counts(self):
        top = self.repo(own=True)
        wt = self.root / "wt"
        git(top, "worktree", "add", "-q", "-b", "phase", str(wt))
        checker = top / "dev" / "scripts" / "codex-build-util.py"
        self.assertEqual(self.scope(["dev/scripts/xcrun-seed.sh"], wt, checker=checker), (0, ""))

    def test_the_exception_stays_within_the_allow_list(self):
        top = self.repo(own=True)
        report = self.root / "report"
        report.write_text("files:\n- dev/scripts/xcrun-seed.sh\n")
        r = subprocess.run([sys.executable, str(top / "dev" / "scripts" / "codex-build-util.py"), "scope",
                            "--report", str(report), "--allow", "README.md", "--top", str(top)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("outside --allow", r.stdout)

    def test_a_repository_that_vendors_the_checker_is_not_the_own_repository(self):
        top = self.repo(own=True)             # HEAD holds a copy, but the running checker lives elsewhere
        rc, out = self.scope(["dev/scripts/xcrun-seed.sh"], top, checker=UTIL)
        self.assertEqual(rc, 3, out)

    def test_checker_files_written_into_another_repository_do_not_count(self):
        top = self.repo(own=False, worktree_only=True)
        self.assertEqual(self.scope(["dev/scripts/xcrun-seed.sh"], top)[0], 3)

    def test_a_unicode_line_separator_does_not_split_a_path(self):
        top = self.repo(own=True)
        rc, out = self.scope(None, top, raw="files:\n- dev/scripts/xcrun-seed.sh\u2028bak\n")
        self.assertEqual(rc, 3, out)

    def test_a_line_separator_does_not_hide_a_sensitive_suffix(self):
        top = self.repo(own=True)
        for raw in ("db/structure.sql\u2028", "config\u2028.env", "dev/scripts/xcrun-seed.sh\u2028.env",
                    "deploy/config\u2028- .env.production", "a\u2028- db/seeds.rb"):
            rc, out = self.scope(None, top, raw=f"files:\n- {raw}\n")
            self.assertEqual(rc, 3, (raw, out))

    def checkout(self, name, gitdir=None, own=True):
        """A repository at root/name (its git directory at root/gitdir when given), with the checker
        committed when own. Returns (top, checker inside it or None)."""
        top = self.root / name
        top.mkdir()
        git(top, "init", "-q", *(["--separate-git-dir", str(self.root / gitdir)] if gitdir else []))
        (top / "README.md").write_text("x\n")
        git(top, "add", "README.md")
        checker = None
        if own:
            checker = top / "dev" / "scripts" / "codex-build-util.py"
            checker.parent.mkdir(parents=True)
            checker.write_text(UTIL.read_text())
            git(top, "add", "dev/scripts/codex-build-util.py")
        git(top, "commit", "-q", "-m", "base")
        return top, checker

    # Names that differ from a neighbour only by white space or a line break at an edge: the match is by inode,
    # so the name must reach git and stat() byte for byte (no strip(), no lost trailing newline).
    EDGE_NAMES = ("repo ", " repo", "repo\n", "\nrepo", "re po", "repo\t")

    def test_own_repository_whose_folder_name_has_edge_white_space(self):
        for name in self.EDGE_NAMES:
            with self.subTest(name=name):
                top, checker = self.checkout(name)
                self.assertEqual(self.scope(["dev/scripts/xcrun-seed.sh"], top, checker=checker), (0, ""))

    # git trims the end of the `gitdir:` line in a `.git` file, so a git dir whose name ends in a line break
    # cannot be reached through one (git refuses that repository; the checker then fails closed).
    GIT_DIR_NAMES = tuple(n for n in EDGE_NAMES if not n.endswith("\n"))

    def test_own_repository_whose_git_dir_name_has_edge_white_space(self):
        for i, name in enumerate(self.GIT_DIR_NAMES):
            with self.subTest(gitdir=name):
                top, checker = self.checkout(f"top{i}", gitdir=name)
                self.assertEqual(self.scope(["dev/scripts/xcrun-seed.sh"], top, checker=checker), (0, ""))

    def test_a_git_dir_that_differs_from_the_own_one_only_by_edge_white_space_is_another_repository(self):
        # own: git dir "gd"; the other repository's git dir is "gd" with white space or a line break added.
        _, checker = self.checkout("own", gitdir="gd")
        for i, other in enumerate(("gd ", " gd", "\ngd", "gd\t", "g d")):
            with self.subTest(gitdir=other):
                top, _ = self.checkout(f"other{i}", gitdir=other, own=False)
                rc, out = self.scope(["dev/scripts/xcrun-seed.sh"], top, checker=checker)
                self.assertEqual(rc, 3, out)

    def test_a_folder_that_differs_from_the_own_one_only_by_edge_white_space_is_another_repository(self):
        _, checker = self.checkout("own")
        for i, other in enumerate(("own ", " own", "own\n", "own\t")):
            with self.subTest(top=other):
                top, _ = self.checkout(other, own=False)
                rc, out = self.scope(["dev/scripts/xcrun-seed.sh"], top, checker=checker)
                self.assertEqual(rc, 3, out)

    def test_a_symlink_to_the_own_repository_counts_and_one_to_another_does_not(self):
        top, checker = self.checkout("own ")
        other, _ = self.checkout("other", own=False)
        (self.root / "to-own").symlink_to(top)
        (self.root / "to-other ").symlink_to(other)
        self.assertEqual(self.scope(["dev/scripts/xcrun-seed.sh"], self.root / "to-own", checker=checker), (0, ""))
        rc, out = self.scope(["dev/scripts/xcrun-seed.sh"], self.root / "to-other ", checker=checker)
        self.assertEqual(rc, 3, out)

    def test_the_checker_started_through_a_symlink_still_finds_its_own_repository(self):
        top, checker = self.checkout("own")
        link = self.root / "bin " / "codex-build-util.py"
        link.parent.mkdir()
        link.symlink_to(checker)
        self.assertEqual(self.scope(["dev/scripts/xcrun-seed.sh"], top, checker=link), (0, ""))
        other, _ = self.checkout("other", own=False)
        self.assertEqual(self.scope(["dev/scripts/xcrun-seed.sh"], other, checker=link)[0], 3)

    def test_a_seed_file_is_refused(self):
        rc, out = self.scope(["README.md", "prisma/seed.ts"], self.repo(own=True))
        self.assertEqual(rc, 3, out)
        self.assertIn("task touched a sensitive path: prisma/seed.ts", out)


if __name__ == "__main__":
    unittest.main()

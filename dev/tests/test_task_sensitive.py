"""codex-task.sh refuses paths that look sensitive (codex-build-util.py SENSITIVE, used by `scope`).

A path heuristic, fail closed: `seed` stays refused everywhere (database seeds, key and wallet seeds, random seeds
a seeder may use). The only exception is /dev's own xcrun cache seed at its exact repository paths
(`dev/scripts/xcrun-seed.sh` and its test), which a /dev run on this repository must be able to change; the
same name anywhere else is refused. `auth` keeps matching inside `author`: an author role can own sign-in code,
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
        missed = [p for p in SEEDS if not util.SENSITIVE.search(p)]
        self.assertEqual(missed, [])

    def test_seed_in_a_name_alone_is_not_refused(self):
        hit = [p for p in NOT_SEEDS if util.SENSITIVE.search(p)]
        self.assertEqual(hit, [])

    def test_other_kinds_stay_refused(self):
        missed = [p for p in STILL_SENSITIVE if not util.SENSITIVE.search(p)]
        self.assertEqual(missed, [])


class ScopeCommand(unittest.TestCase):
    def scope(self, *files):
        with tempfile.TemporaryDirectory() as d:
            report = Path(d) / "report"
            report.write_text("files:\n" + "".join(f"- {f}\n" for f in files))
            r = subprocess.run([sys.executable, str(UTIL), "scope", "--report", str(report), "--allow", "*"],
                               capture_output=True, text=True)
            return r.returncode, r.stdout + r.stderr

    def test_xcrun_seed_script_passes(self):
        self.assertEqual(self.scope("dev/scripts/xcrun-seed.sh"), (0, ""))

    def test_a_seed_file_is_refused(self):
        rc, out = self.scope("README.md", "prisma/seed.ts")
        self.assertEqual(rc, 3, out)
        self.assertIn("task touched a sensitive path: prisma/seed.ts", out)


if __name__ == "__main__":
    unittest.main()

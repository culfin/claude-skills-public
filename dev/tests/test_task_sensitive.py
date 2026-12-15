"""codex-task.sh refuses sensitive paths (codex-build-util.py SENSITIVE, used by `scope`).

`seed` stays refused everywhere (database seeds, but also key and wallet seeds, random seeds a seeder may use),
except the one tool cache seed /dev itself keeps (`xcrun-seed.sh`). "author" as a writer (blog authors, AUTHORS)
is not "auth"; `AuthOr...` (auth OR guest) still is. No other sensitive kind gets weaker: every path that was
refused before for auth, sessions, secrets, crypto, permissions, migrations, payments, SQL or `.env` still is.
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
    # the tool exception is exact: another word before or after it is not the tool cache seed
    "scripts/notxcrun-seed.sh", "db/xcrun-seed.sql", "scripts/xcrun-seeds.rb", "xcrun-seed/../seed.ts",
]
NOT_SEEDS = ["dev/scripts/xcrun-seed.sh", "scripts/xcrun-seed.sh", "xcrun_seed.py", "tools/XCRUN-SEED.SH"]
AUTHORS = ["AUTHORS", "content/authors/jane.md", "src/components/author-card.tsx", "src/authored.ts",
           "docs/authorship.md", "Author.md", "src/author_list.py"]
STILL_SENSITIVE = [
    # auth and sign-in, including what starts with "author" but means access control
    "src/auth/login.py", "src/authorization/policy.ts", "src/authorize.ts", "src/authorise.py",
    "src/authority.ts", "lib/oauth.ts", "src/authors_auth.py", "src/author/login.ts", "src/jwt.ts",
    "src/passwords.py", "app/session_store.rb", "src/credentials.ts", "src/permissions.ts", "src/rbac.py",
    "src/acl.py", "lib/crypto.ts", "lib/decrypt.go",
    # "Auth" followed by "Or": auth OR something (review, round 1); a letter after "author" stays refused
    "src/access/AuthOrGuest.ts", "src/authOrApiKey.ts", "src/AuthOr.ts", "src/AUTHORIZE.ts", "src/AuthorBio.tsx",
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

    def test_author_is_not_auth(self):
        hit = [p for p in AUTHORS if util.SENSITIVE.search(p)]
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

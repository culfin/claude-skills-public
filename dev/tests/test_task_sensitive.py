"""codex-task.sh refuses sensitive paths (codex-build-util.py SENSITIVE, used by `scope`).

Database seeds stay refused; a file that only has "seed" somewhere in its name (xcrun-seed.sh, a random seed)
does not. Same for "author" (blog authors, AUTHORS), which is not "auth". No other sensitive kind gets weaker:
every path that was refused before for auth, sessions, secrets, crypto, permissions, migrations, payments, SQL
or `.env` is still refused.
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
]
NOT_SEEDS = [
    # "seed" after a separator counts as a database seed (fail closed) unless a random-number or tool word
    # names it; no separator before it (linseed) is a word of its own
    "dev/scripts/xcrun-seed.sh", "scripts/xcrun-seed.sh", "ml/random_seed.py", "src/rng-seed.rs",
    "src/prng_seed.c", "lib/hash-seed.go", "gen/noise_seed.ts", "src/linseed_oil.ts",
]
AUTHORS = ["AUTHORS", "content/authors/jane.md", "src/components/author-card.tsx", "src/AuthorBio.tsx",
           "src/authored.ts", "docs/authorship.md"]
STILL_SENSITIVE = [
    # auth and sign-in, including what starts with "author" but means access control
    "src/auth/login.py", "src/authorization/policy.ts", "src/authorize.ts", "src/authorise.py",
    "src/authority.ts", "lib/oauth.ts", "src/authors_auth.py", "src/author/login.ts", "src/jwt.ts",
    "src/passwords.py", "app/session_store.rb", "src/credentials.ts", "src/permissions.ts", "src/rbac.py",
    "src/acl.py", "lib/crypto.ts", "lib/decrypt.go",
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

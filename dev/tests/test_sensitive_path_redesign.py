"""Regression checks for the sensitive-path exceptions and caller guidance."""
import runpy
import unittest
from itertools import takewhile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
UTIL = SCRIPTS / "codex-build-util.py"
PATTERNS = runpy.run_path(str(UTIL))
SENSITIVE = PATTERNS["SENSITIVE"]


def header(name):
    lines = (SCRIPTS / name).read_text().splitlines()
    comments = takewhile(lambda line: line.startswith("#"), lines[1:])
    return " ".join(line[1:].strip() for line in comments)


class SensitivePathRedesign(unittest.TestCase):
    def test_seed_is_refused_except_for_the_exact_xcrun_token(self):
        allowed = ("tools/_xcrun.seed2.sh", "xcrun_SEED.py", "XCRUN-SEED.SH")
        refused = ("script/loadseed.rb", "random-seed.js", "9xcrun-seed.sh", "notxcrun_seed.py",
                   "xcrun.seedling.sh", "xcrun--seed.sh", "xcrun-seed/seed.py", "xcrun-seed.sql")
        for path in allowed:
            self.assertIsNone(SENSITIVE.search(path), path)
        for path in refused:
            self.assertIsNotNone(SENSITIVE.search(path), path)

    def test_auth_is_refused_except_for_writer_forms(self):
        allowed = ("Author.md", "author2.py", "AUTHORED.md", "Authorship.md", "content/authors/jane.md")
        refused = ("AuthOr.ts", "authOrApiKey.ts", "AuthorBio.ts", "authorsClub.md", "AuthorED.md",
                   "AUTHor.md", "AUTHORSPlus.md", "oauth/author.md")
        for path in allowed:
            self.assertIsNone(SENSITIVE.search(path), path)
        for path in refused:
            self.assertIsNotNone(SENSITIVE.search(path), path)

    def test_sensitive_comment_and_other_alternatives(self):
        auth, seed = PATTERNS["_AUTH"], PATTERNS["_SEED"]
        self.assertEqual(
            SENSITIVE.pattern,
            rf"({auth}|login|passw|secret|credential|crypt|permission|rbac|\bacl\b|session|oauth|jwt|"
            rf"migrat|{seed}|payment|billing|stripe|schema\.prisma|\.sql$|(^|/)\.env)",
        )
        before_pattern = UTIL.read_text().split("\nSENSITIVE = re.compile(", 1)[0]
        self.assertIn("exceptions above", before_pattern.splitlines()[-1])

    def test_headers_distinguish_the_caller_rule_from_the_path_check(self):
        task = header("codex-task.sh")
        self.assertIn("The caller must never ask for work on sign-in, sessions, permissions, secrets, "
                      "crypto, payments, migrations, seeds or data.", task)
        self.assertIn("The script refuses paths that look sensitive.", task)
        self.assertIn("migrations, seeds, SQL", header("codex-build.sh"))
        self.assertIsNone(SENSITIVE.search("data/export.csv"))

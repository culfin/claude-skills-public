"""codex-value.py counts what the Codex second opinion found, from gate records in git history."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "codex-value.py"


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


class CodexValueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, files, when):
        for name, text in files.items():
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        git(self.root, "add", "-A")
        env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "x"], check=True, env=env,
                       capture_output=True)

    def run_value(self, *extra):
        p = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(self.root), "--json", *extra],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_counts_newest_item_per_phase_and_codex_criticals(self):
        # Phase 1: the fix item is rewritten; only the newest version counts.
        self.commit({".dev/phase-1.md": "- [x] Second opinion: codex diff — Result: 2 critical, 1 note, codex @a\n"
                                        "- [x] Second opinion: codex fix — round 1: 1 critical @b\n"},
                    "2026-12-01T10:00:00")
        self.commit({".dev/phase-1.md": "- [x] Second opinion: codex diff — Result: 2 critical, 1 note, codex @a\n"
                                        "- [x] Second opinion: codex fix — round 1: 1 critical (fixed in round 2); "
                                        "round 2: no findings @c\n",
                     "docs/gates/phase-1.md": "- Criticals: Diff review — x; Codex — wrong total (fixed); "
                                              "Codex fix r2 — lost update (fixed); Codex — edge case (note); "
                                              "Codex + Fix review — shared\n"},
                    "2026-12-01T12:00:00")
        # Phase 2 in a monorepo app: Codex failed; phase 3: Codex built the phase.
        self.commit({"apps/web/.dev/phase-2.md": "- [x] Second opinion: codex fix — skipped: codex failed — "
                                                 "fallback: quota\n",
                     ".dev/phase-3.md": "- [x] Second opinion: codex diff — skipped: Builder: codex (lean.md)\n"},
                    "2026-12-02T10:00:00")
        d = self.run_value()
        t = d["total"]
        self.assertEqual((t["diff"]["items"], t["diff"]["runs"], t["diff"]["builder"]), (2, 1, 1))
        self.assertEqual((t["diff"]["raw"], t["diff"]["notes"], t["diff"]["real"]), (2, 1, 1))
        self.assertEqual((t["fix"]["items"], t["fix"]["runs"], t["fix"]["failed"]), (2, 2, 1))
        self.assertEqual((t["fix"]["raw"], t["fix"]["fixed"], t["fix"]["real"]), (1, 1, 1))
        self.assertEqual(d["decision"], "too little data")

    def test_decision_rule(self):
        lines = "".join(f"- [x] Second opinion: codex fix — 0 critical, codex @{i}\n" for i in range(3))
        files = {f".dev/phase-{i}.md": lines.splitlines()[0] + "\n" for i in range(60)}
        self.commit(files, "2026-12-01T10:00:00")
        d = self.run_value()
        self.assertEqual(d["total"]["fix"]["runs"], 60)
        self.assertEqual(d["decision"], "reduce")
        self.commit({"docs/gates/phase-1.md": "- Criticals: Codex fix — a; Codex fix — b\n"}, "2026-12-01T11:00:00")
        self.assertEqual(self.run_value()["decision"], "keep")              # 2/60 >= 1/50
        self.assertEqual(self.run_value("--min-runs", "100")["decision"], "too little data")

    def test_substitute_is_no_codex_run(self):
        self.commit({".dev/phase-1.md": "- [x] Second opinion: codex fix — substitute: codex exit 3; Claude "
                                        "subagent Result: 0 critical, 2 notes\n"}, "2026-12-01T10:00:00")
        t = self.run_value()["total"]["fix"]
        self.assertEqual((t["runs"], t["failed"]), (0, 1))

    def test_not_a_repository_is_exit_2(self):
        p = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(self.root / "nope")], capture_output=True)
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()

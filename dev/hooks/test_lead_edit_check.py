# dev/hooks/test_lead_edit_check.py
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead-edit-check.py")
DEV_LINE = json.dumps({"type": "user", "message": {"content": "<command-name>/dev</command-name> next 3"}})


def sh(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class LeadEditCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = os.path.realpath(self.tmp.name)
        self.repo = os.path.join(base, "repo")
        os.makedirs(os.path.join(self.repo, "src"))
        os.makedirs(os.path.join(self.repo, ".dev"))
        sh("git", "init", "-q", "-b", "phase-3", cwd=self.repo)
        self.roadmap("- [!] Phase 3 — Stats @type:ui @claim:phase-3@2026-12-10")
        with open(os.path.join(self.repo, ".dev", "phase-3.md"), "w") as fh:
            fh.write("# Phase 3\nBranch: phase-3\n## Position\n")
        self.transcript = os.path.join(base, "t.jsonl")
        with open(self.transcript, "w") as fh:
            fh.write(DEV_LINE + "\n")
        self.state = os.path.join(base, "state")

    def roadmap(self, line):
        with open(os.path.join(self.repo, "ROADMAP.md"), "w") as fh:
            fh.write("# Roadmap\n\n## M1\n" + line + "\n- [ ] Phase 4 — Next\n")

    def run_hook(self, tool, inp, **extra):
        data = {"tool_name": tool, "tool_input": inp, "cwd": self.repo, "session_id": "s1",
                "transcript_path": self.transcript, **extra}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(data), capture_output=True, text=True,
                             env={**os.environ, "DEV_LEAD_EDIT_STATE": self.state})
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if out.stdout.strip() else None

    def edit(self, rel, **extra):
        return self.run_hook("Edit", {"file_path": os.path.join(self.repo, rel), "old_string": "a",
                                      "new_string": "b"}, **extra)

    def test_main_session_edit_of_code_in_gate_is_denied_every_time(self):
        for _ in range(2):
            r = self.edit("src/LineChart.tsx")
            self.assertIn("DEV-LEAD-EDIT", r)
            self.assertIn("build-chain.py", r)
            self.assertIn("src/LineChart.tsx", r)

    def test_write_and_build_phase(self):
        self.roadmap("- [~] Phase 3 — Stats @type:ui @plan:docs/plans/p3.md @claim:phase-3@2026-12-10")
        self.assertIn("[~] build", self.run_hook("Write", {"file_path": "src/theme.js", "content": "x"}))

    def test_subagent_passes(self):
        self.assertIsNone(self.edit("src/LineChart.tsx", agent_id="a1", agent_type="general-purpose"))

    def test_exempt_files_pass(self):
        for rel in ("ROADMAP.md", "STATE.md", ".dev/phase-3.md", "docs/gates/phase-3.md", "src/notes.md",
                    ".superpowers/mock.html", ".claude/x.py", "node_modules/a/index.js", "brief.txt"):
            with self.subTest(rel=rel):
                self.assertIsNone(self.edit(rel))

    def test_no_dev_in_transcript_passes(self):
        with open(self.transcript, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "fix the chart"}}) + "\n")
        self.assertIsNone(self.edit("src/LineChart.tsx"))

    def test_no_active_phase_or_other_branch_passes(self):
        self.roadmap("- [x] Phase 3 — Stats @type:ui")
        self.assertIsNone(self.edit("src/LineChart.tsx"))
        self.roadmap("- [!] Phase 3 — Stats @type:ui @claim:other-branch@2026-12-10")
        self.assertIsNone(self.edit("src/LineChart.tsx"))

    def test_file_outside_repo_passes(self):
        self.assertIsNone(self.run_hook("Write", {"file_path": "/tmp/scratch-x/a.py", "content": "x"}))

    def test_inline_ledger_reason_passes_only_for_allowed_reasons(self):
        p = os.path.join(self.repo, ".dev", "phase-3.md")
        with open(p, "a") as fh:
            fh.write("Task 2: built inline — small and obvious\n")
        self.assertIsNotNone(self.edit("src/LineChart.tsx"))
        with open(p, "a") as fh:
            fh.write("Task 3: built inline — no-agent: no subagent tool in this host\n")
        self.assertIsNone(self.edit("src/LineChart.tsx"))

    def test_merge_in_progress_passes(self):
        gitdir = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=self.repo, capture_output=True,
                                text=True).stdout.strip()
        open(os.path.join(gitdir, "MERGE_HEAD"), "w").close()
        self.assertIsNone(self.edit("src/LineChart.tsx"))

    def test_bash_writes_are_denied_once(self):
        cmds = [
            "cat > src/chart.ts <<'EOF'\nexport const a = 1\nEOF",
            "sed -i '' 's/y - 4/Math.max(12, y - 4)/' src/LineChart.tsx",
            "cd src && echo 'x' >> util.js",
            "python3 - <<'PY'\nfrom pathlib import Path\np = Path('src/LineChart.tsx')\n"
            "p.write_text(p.read_text().replace('a', 'b'))\nPY",
            "printf 'x' | tee src/a.css",
            "python3 - <<'EOF'\ndef rep(p, a, b):\n    s = open(p).read()\n    open(p, 'w').write(s.replace(a, b))\n"
            "rep('src/c.ts', 'x', 'y')\nEOF",
            f"node -e \"require('fs').writeFileSync('{self.repo}/src/b.js', 'x')\"",
        ]
        for cmd in cmds:
            with self.subTest(cmd=cmd):
                self.assertIn("Repeat this exact call", self.run_hook("Bash", {"command": cmd}))
                self.assertIsNone(self.run_hook("Bash", {"command": cmd}))

    def test_bash_reads_and_non_code_writes_pass(self):
        for cmd in ("git diff > /tmp/d.diff", "npx vitest run src/LineChart.test.tsx 2>&1 | tail -20",
                    "cat src/LineChart.tsx", "echo done > .dev/log.txt", "ls src > /dev/null 2>&1",
                    "python3 \"$DEV_DIR/scripts/build-chain.py\" run --brief .dev/fix-1.md --head abc --out .dev/o.json",
                    "grep -n 'y - 4' src/LineChart.tsx", "node scripts/x.mjs => out", "git checkout -- src/a.ts",
                    "python3 -c \"print(open('src/a.py').read())\"",
                    "cp src/a.rs /tmp/a.bak && python3 - <<'EOF'\np='src/a.rs'\ns=open(p).read()\n"
                    "open(p,'w').write(s.replace('<', '<='))\nEOF\ncargo test -q; cp /tmp/a.bak src/a.rs",
                    "cat > src/_probe.test.ts <<'EOF'\nx\nEOF\nnpx vitest run src/_probe.test.ts; rm src/_probe.test.ts",
                    "sed -i '' 's/</<=/' src/b.ts && npm test; git checkout -- src/b.ts",
                    "cat > t3.json <<'EOF'\n{\"setup\": \"node scripts/clear.mjs\"}\nEOF",
                    "python3 - <<'EOF'\nimport json\nd = json.load(open('src/a.json'))\n"
                    "open('/tmp/out.txt', 'w').write(str(d) + 'src/b.ts')\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.run_hook("Bash", {"command": cmd}))

    def test_bad_input_passes(self):
        out = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
        self.assertEqual((out.returncode, out.stdout), (0, ""))
        self.assertIsNone(self.run_hook("Read", {"file_path": os.path.join(self.repo, "src/a.ts")}))


if __name__ == "__main__":
    unittest.main()

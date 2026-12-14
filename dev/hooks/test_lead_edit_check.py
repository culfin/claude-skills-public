# dev/hooks/test_lead_edit_check.py
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead-edit-check.py")
DEV_LINE = json.dumps({"type": "user", "message": {"content": "<command-name>/dev</command-name> next 3"}})


def sh(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class HookCase(unittest.TestCase):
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


class LeadEditCheck(HookCase):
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
                self.assertIn("Repeat this exact command", self.run_hook("Bash", {"command": cmd}))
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

    def test_sdd_workspace_ledger_counts(self):
        # SDD workspace ledger counts as well as the phase file (review C2)
        ws = os.path.join(self.repo, ".superpowers", "sdd", "phase-3-abc1234")
        os.makedirs(ws)
        with open(os.path.join(ws, "progress.md"), "w") as fh:
            fh.write("# SDD ledger — plan: x\nTask 1: built inline — revert of task 1\n")
        self.assertIsNone(self.edit("src/LineChart.tsx"))

    def test_docs_only_and_generated_cover_only_the_named_files(self):
        # review M1: one docs-only/generated line must not open the whole phase
        with open(os.path.join(self.repo, ".dev", "phase-3.md"), "a") as fh:
            fh.write("Task 2: built inline — generated (src/api/client.ts from openapi)\n")
        self.assertIsNone(self.edit("src/api/client.ts"))
        self.assertIsNotNone(self.edit("src/LineChart.tsx"))
        self.assertIsNotNone(self.edit("src/api/client.tsx"))

    def test_exempt_dirs_only_at_top_level(self):
        # review M3: app/docs/[slug]/page.tsx is product code
        self.assertIsNotNone(self.edit("app/docs/[slug]/page.tsx"))
        self.assertIsNone(self.edit("docs/snippets/example.ts"))
        self.assertIsNone(self.edit("packages/ui/node_modules/x/index.js"))

    def test_undo_must_name_the_same_path(self):
        # review M2: an unrelated restore/stash list does not undo the write
        for cmd in ("sed -i '' 's/a/b/' src/a.ts && npm test; git restore --staged src/a.ts",
                    "sed -i '' 's/a/b/' src/a.ts && npm test; git stash list",
                    "sed -i '' 's/a/b/' src/a.ts && npm test; git checkout -- src/other.ts",
                    "echo x > src/a.ts; cp /tmp/bak src/b.ts"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.run_hook("Bash", {"command": cmd}))
        for cmd in ("sed -i '' 's/a/b/' src/a.ts && npm test; git restore src/a.ts",
                    "sed -i '' 's/a/b/' src/a.ts && npm test; git checkout HEAD -- src",
                    "sed -i '' 's/a/b/' src/a.ts && npm test; git stash"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.run_hook("Bash", {"command": cmd}))

    def test_heredoc_bodies_are_data_unless_code_or_shell(self):
        # review M5: writing a brief that quotes shell commands passes
        brief = ("cat > .dev/fix-1.md <<'EOF'\nFix: run sed -i '' 's/a/b/' src/a.ts, then\n"
                 "echo x > src/b.ts and cd src && tee c.ts\nEOF")
        self.assertIsNone(self.run_hook("Bash", {"command": brief}))
        self.assertIsNotNone(self.run_hook("Bash", {"command": "bash <<'EOF'\necho x > src/b.ts\nEOF"}))

    def test_retry_key_is_the_command_and_more_write_forms(self):
        # review M6, L1, L2
        cmd = "echo x &> src/log.ts"
        self.assertIsNotNone(self.run_hook("Bash", {"command": cmd, "description": "one"}))
        self.assertIsNone(self.run_hook("Bash", {"command": cmd, "description": "two"}))
        self.assertIsNotNone(self.run_hook("Bash", {"command": "dd if=/tmp/x of=src/a.js"}))
        self.assertIsNotNone(self.run_hook("Bash", {"command": "sed --in-place 's/a/b/' src/q.ts"}))
        self.assertIsNone(self.run_hook("Bash", {"command": "perl -Ilib -ne 'print' src/a.py"}))

    def test_fix_review_write_forms(self):
        # fix review M1, M2, L6: in-place clusters, heredocs piped to an interpreter, here-strings
        for cmd in ("perl -0pi -e 's/a/b/' src/a.ts", "sed -ibak 's/a/b/' src/b.ts", "sed -ie 's/a/b/' src/c.ts",
                    "perl -pie 's/a/b/' src/d.ts", "ruby -i -pe 'gsub(/a/,\"b\")' src/e.rb",
                    "cat <<'EOF' | python3\nopen('src/f.py', 'w').write('x')\nEOF",
                    "cat <<'EOF' | bash\necho x > src/g.ts\nEOF",
                    "grep -c x <<< \"$v\"; echo x > src/h.ts",
                    "echo $((1<<4)); echo x > src/i.ts",
                    "cat > .dev/n.md <<'A'; bash <<'B'\nnote\nA\necho x > src/j.ts\nB"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.run_hook("Bash", {"command": cmd}))
        for cmd in ("cat docs/python-fix.md > /tmp/x.txt\necho 'open(\"src/a.py\", \"w\")'",
                    "cat > .dev/brief.md <<'EOF'\nrun: python3 -c \"open('src/a.py','w')\"\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.run_hook("Bash", {"command": cmd}))

    def test_fix_review_stale_workspace_restore_s_and_dot_slash(self):
        # fix review M3: a workspace of another phase does not exempt this one
        ws = os.path.join(self.repo, ".superpowers", "sdd", "phase-2-def5678")
        os.makedirs(ws)
        with open(os.path.join(ws, "progress.md"), "w") as fh:
            fh.write("Task 1: built inline — revert of task 1\n")
        self.assertIsNotNone(self.edit("src/LineChart.tsx"))
        # @plan: stem names the workspace of a planned phase
        self.roadmap("- [!] Phase 3 — Stats @plan:docs/plans/stats-v2.md @claim:phase-3@2026-12-10")
        ws = os.path.join(self.repo, ".superpowers", "sdd", "stats-v2")
        os.makedirs(ws)
        with open(os.path.join(ws, "progress.md"), "w") as fh:
            fh.write("Task 4: built inline — generated (./src/api/gen.ts)\n")
        self.assertIsNone(self.edit("src/api/gen.ts"))
        # fix review L5: -S is staged only
        self.assertIsNotNone(self.run_hook("Bash", {"command": "sed -i '' 's/a/b/' src/k.ts; git restore -S src/k.ts"}))
        self.assertIsNone(self.run_hook("Bash", {"command": "sed -i '' 's/a/b/' src/l.ts; git restore -SW src/l.ts"}))

    def test_fix_review_long_command_is_fast(self):
        # fix review L4: bounded repeats (was 42 s; a regression shows as a slow suite, not a wall-clock assert)
        self.assertIsNone(self.run_hook("Bash", {"command": "sed " * 45000}))

    def test_bad_input_passes(self):
        out = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
        self.assertEqual((out.returncode, out.stdout), (0, ""))
        self.assertIsNone(self.run_hook("Read", {"file_path": os.path.join(self.repo, "src/a.ts")}))


class LongRunCheck(HookCase):
    """Long test and build runs of the main session go to a Shell runner; short ones never stumble."""

    def ran(self, cmd, seconds, at=0, **inp):
        """Append a Bash call that took `seconds` to the transcript."""
        with open(self.transcript) as fh:
            n = sum(1 for _ in fh)
        stamp = "2026-12-10T10:%02d:%02d.000Z"
        ts = lambda t: stamp % divmod(at + t, 60)
        use = {"type": "assistant", "timestamp": ts(0), "cwd": self.repo, "message": {"content": [
            {"type": "tool_use", "id": f"t{n}", "name": "Bash", "input": {"command": cmd, **inp}}]}}
        res = {"type": "user", "timestamp": ts(seconds), "cwd": self.repo, "message": {"content": [
            {"type": "tool_result", "tool_use_id": f"t{n}", "content": "ok"}]}}
        with open(self.transcript, "a") as fh:
            fh.write(json.dumps(use) + "\n" + json.dumps(res) + "\n")

    def bash(self, cmd, inp=None, **extra):
        return self.run_hook("Bash", {"command": cmd, **(inp or {})}, **extra)

    def test_run_that_was_long_goes_to_the_runner_once(self):
        self.ran("npm run test:ci 2>&1 | tail -30", 126)
        r = self.bash("CI=1 npm run test:ci > /tmp/t.log 2>&1; echo $?")
        self.assertIn("DEV-LONG-RUN", r)
        self.assertIn("126 s", r)
        self.assertIn("npm run test:ci", r)
        self.assertIn("runner.md", r)
        self.assertIsNone(self.bash("CI=1 npm run test:ci > /tmp/t.log 2>&1; echo $?"))

    def test_long_run_among_several_and_through_wrappers(self):
        self.ran("pnpm exec tsc --noEmit", 90)
        self.assertIsNotNone(self.bash("git status --short && npx tsc --noEmit | head"))

    def test_first_run_short_run_and_other_run_pass(self):
        self.assertIsNone(self.bash("pnpm test"))
        self.ran("pnpm test", 59)
        self.assertIsNone(self.bash("pnpm test | tail"))
        self.ran("pnpm vitest run", 200)
        self.assertIsNone(self.bash("pnpm vitest run src/a.test.ts"))
        self.assertIsNone(self.bash("pnpm vitest run -t 'one case'"))
        self.ran("pnpm vitest run -t 'smoke|all'", 200)
        self.assertIsNone(self.bash("pnpm vitest run -t 'smoke_all'"))
        self.assertIn("-t 'smoke|all'`", self.bash("pnpm vitest run -t 'smoke|all'"))

    def test_last_duration_counts(self):
        self.ran("cargo test", 200)
        self.ran("cargo test", 6, at=300)
        self.assertIsNone(self.bash("cargo test -q"))

    def test_same_run_in_another_package_passes(self):
        os.makedirs(os.path.join(self.repo, "b"))
        self.ran("pnpm test", 200)
        self.assertIsNone(self.bash("cd b && pnpm test"))
        self.ran("pnpm test", 5)
        self.ran("cd $(git rev-parse --show-toplevel) && pnpm test", 200)
        self.ran("cd \"$ROOT\" && pnpm test", 200)
        self.ran("cd \"$PACKAGE\" && cd .. && pnpm test", 200)
        self.assertIsNone(self.bash("pnpm test"))

    def test_directory_that_is_not_certain_passes(self):
        # A `cd` in a subshell, a pipe or a branch does not (always) reach the run after it.
        os.makedirs(os.path.join(self.repo, "web"))
        self.ran("cd web && pnpm test", 90)
        self.assertIsNotNone(self.bash("cd web; pnpm test"))
        for cmd in ("(cd web; true); pnpm test", "(cd web && true) && pnpm test", "( cd web ); pnpm test",
                    "pushd web; popd; pnpm test", "cd web; pushd ..; pnpm test", "pushd web; pnpm test",
                    "echo $(cd web; pwd); pnpm test", "{ cd web; } | cat; pnpm test", "cd web | cat; pnpm test",
                    "true | cd web; pnpm test", "false && cd web; pnpm test", "true || cd web; pnpm test",
                    "if false; then cd web; fi; pnpm test", "for d in $X; do cd web; done; pnpm test",
                    "(true; cd web); pnpm test", "cd web; cd -; cd ..; cd web; cd - >/dev/null; pnpm test",
                    "command cd ..; cd web; builtin cd ..; pnpm test", "A=1 cd ..; cd web; A=1 cd ..; pnpm test",
                    f"cd .. || cd {self.repo}/web && pnpm test", "cd web; time -p cd ..; pnpm test", "cd web; 'cd' ..; pnpm test",
                    "cd web; time -p 'cd' ..; pnpm test",
                    "time -p pushd web; pnpm test"):
            with self.subTest(cmd):
                self.assertIsNone(self.bash(cmd))
                self.ran(cmd, 90)
                self.assertIsNone(self.bash("pnpm test"))
                self.ran("pnpm test", 5)
                self.ran("cd web && pnpm test", 90)
        for cmd in ("git status && cd web && pnpm test --silent", "cd web || exit 1; pnpm test --color",
                    "cd web; (pnpm test --quiet)"):
            with self.subTest(cmd):
                self.assertIsNotNone(self.bash(cmd))

    def test_definition_or_case_branch_is_no_run(self):
        self.ran("pnpm test", 200)
        for cmd in ("f() { pnpm test; }", "f () { pnpm test; }; git status", "function f { pnpm test; }",
                    "f()\n{\n  pnpm test\n}", "case $1 in a) pnpm test;; esac", "case $1 in\n  a)\n    pnpm test\n    ;;\nesac",
                    "time -p function f { pnpm test; }", "time -p case x in a) pnpm test;; esac",
                    "if true; then case x in a) pnpm test;; esac; fi"):
            with self.subTest(cmd):
                self.assertIsNone(self.bash(cmd))
        self.assertIsNotNone(self.bash("echo 'f() { case'; pnpm test"))

    def test_run_named_by_a_variable_is_no_evidence(self):
        # `vitest run $F` is another run each time
        self.ran("F=src/a.test.ts; pnpm vitest run $F", 200)
        self.assertIsNone(self.bash("F=src/b.test.ts; pnpm vitest run $F"))

    def test_batch_says_nothing_about_one_run(self):
        self.ran("pnpm lint; pnpm test", 200)
        self.assertIsNone(self.bash("pnpm lint"))

    def test_playwright_with_a_ten_minute_limit_goes_to_the_runner(self):
        r = self.bash("pnpm exec playwright test tests/e2e/a.spec.ts", {"timeout": 600000})
        self.assertIn("DEV-LONG-RUN", r)
        self.assertIn("ten-minute", r)
        self.assertIsNotNone(self.bash("cd \"$W\" && npx playwright test a.spec.ts", {"timeout": 600000}))
        for cmd, inp in (("pnpm exec playwright test tests/e2e/b.spec.ts", {"timeout": 300000}),
                         ("pnpm exec playwright test tests/e2e/b.spec.ts", {}),
                         ("pnpm exec playwright test --list", {"timeout": 600000}),
                         ("npx playwright install chromium", {"timeout": 600000}),
                         ("TEST_LABEL=run\\ playwright test x", {"timeout": 600000}),
                         ("npx playwright test ${ARGS:---list}", {"timeout": 600000}),
                         ("npm -w playwright test", {"timeout": 600000}),
                         ("pnpm --filter test playwright install chromium", {"timeout": 600000}),
                         ("TEST_LABEL='run playwright test' pnpm test smoke", {"timeout": 600000}),
                         ("pnpm exec vitest run src/a.test.ts", {"timeout": 600000})):
            with self.subTest(cmd=cmd, inp=inp):
                self.assertIsNone(self.bash(cmd, inp))

    def test_background_and_dev_helpers_pass(self):
        self.ran("pnpm test", 200)
        self.assertIsNone(self.bash("pnpm test > /tmp/a.log", {"run_in_background": True}))
        for cmd in ('python3 "$DEV_DIR/scripts/machine.py" heavy run -- pnpm test',
                    'python3 "$DEV_DIR/scripts/base-run.py" --cmd "pnpm test"; pnpm test',
                    'python3 "$DEV_DIR/scripts/merge-when-green.py" --pr 3'):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))

    def test_background_run_is_no_evidence(self):
        self.ran("pnpm test", 200, run_in_background=True)
        self.assertIsNone(self.bash("pnpm test"))

    def test_backgrounded_with_an_ampersand_passes(self):
        self.ran("pnpm test", 200)
        for cmd in ("pnpm test > /tmp/a.log 2>&1 &", "cd . && pnpm test | tee /tmp/a.log & echo started",
                    "(pnpm test; echo $? > /tmp/rc) > /tmp/a.log 2>&1 &", "( (pnpm test); : ) &",
                    "{ pnpm test; } &", "for i in 1 2; do pnpm test; done &", "cd . &&\n  pnpm test &",
                    "if true; then pnpm test; fi > /tmp/a.log &", "( case x in x) pnpm test ;; esac ) &",
                    "if : && pnpm test; then :; fi &"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))
        self.assertIsNone(self.bash("npx playwright test &", {"timeout": 600000}))
        self.assertIsNotNone(self.bash("cd . && pnpm test &> /tmp/a.log 2>&1 | tail"))

    def test_comment_is_no_run(self):
        self.ran("pnpm test", 200)
        self.assertIsNone(self.bash("# don't start it yet; pnpm test\ngit status  # then: pnpm test; done"))
        self.assertIsNone(self.bash("(:)# comment; pnpm test"))
        self.assertIsNotNone(self.bash("# it's the full run\npnpm test"))

    def test_time_of_other_work_in_the_call_is_no_evidence(self):
        for other in ("sleep 65; pnpm test", "docker compose up -d --wait && pnpm test", "pnpm test; pnpm test",
                      "for i in 1 2 3; do pnpm test; done", "echo \"$(sleep 65)\"; pnpm test",
                      "python3 - <<'PY'\nimport time; time.sleep(65)\nPY\npnpm test", ". ./wait.sh; pnpm test",
                      "cd \"$(. ./wait.sh; printf .)\"; pnpm test", "pnpm test --reporter=\"$(sleep 99; printf dot)\"",
                      "pnpm test --reporter=`sleep 99`"):
            self.ran(other, 100)
            with self.subTest(other):
                self.assertIsNone(self.bash("pnpm test"))
        self.ran("cd . && export A=1; git status --short; pnpm test 2>&1 | tail -5; echo \"exit ${PIPESTATUS[0]}\" ${PIPESTATUS[0]}", 100)
        self.assertIsNotNone(self.bash("A=1 pnpm test"))

    def test_file_written_before_the_run_keeps_the_evidence(self):
        self.ran("cat > /tmp/a <<'EOF'\nx\nEOF\nF=1 G=2\ngit add a && pnpm test", 100)
        self.assertIsNotNone(self.bash("pnpm test"))

    def test_port_and_path_do_not_make_another_run(self):
        self.ran("PATH=/opt/n/bin:$PATH PLAYWRIGHT_PORT=3008 pnpm e2e", 100)
        self.assertIsNotNone(self.bash("PLAYWRIGHT_PORT=3010 pnpm e2e"))

    def test_variables_set_for_a_run_name_it(self):
        self.ran("TEST_SUITE=full pnpm test", 200)
        self.assertIsNone(self.bash("TEST_SUITE=small pnpm test"))
        self.assertIsNone(self.bash("pnpm test"))
        for change in ("unset TEST_SUITE", "unset \"TEST_SUITE\"", "export \"TEST_SUITE=small\"", "eval $X", ". ./env.sh", "TEST_SUITE=small",
                       "TEST_SUITE=small; export TEST_SUITE", "declare -x TEST_SUITE=small"):
            with self.subTest(change):
                self.assertIsNone(self.bash(f"export TEST_SUITE=full; {change}; pnpm test"))
        self.assertIsNotNone(self.bash("export TEST_SUITE=full; CI=1 pnpm test"))
        self.ran("export TEST_SUITE=a; export TEST_SUITE=b; pnpm e2e", 200)
        self.assertIsNone(self.bash("export TEST_SUITE=b; export TEST_SUITE=a; pnpm e2e"))
        self.ran("TEST_SUPPORT=full pnpm e2e", 200)
        self.assertIsNone(self.bash("TEST_SUPPORT=small pnpm e2e"))

    def test_run_over_several_lines_is_one_run(self):
        self.ran("pnpm vitest run \\\n  src/a.test.ts", 200)
        self.assertIsNone(self.bash("pnpm vitest run \\\n  src/b.test.ts"))
        self.assertIsNotNone(self.bash("pnpm vitest run src/a.test.ts"))

    def test_mentions_are_not_runs(self):
        self.ran("pnpm test", 200)
        for cmd in ("git commit -m 'Gate round 2\npnpm test\n'", "cat > .dev/b.md <<'EOF'\npnpm test\nEOF",
                    "pgrep -f \"x.*(pnpm test|vitest)\"", "grep -rn 'pnpm test' docs", "echo pnpm test"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))

    def test_subagent_no_dev_and_no_phase_pass(self):
        self.ran("pnpm test", 200)
        self.assertIsNone(self.bash("pnpm test", agent_id="a1", agent_type="general-purpose"))
        self.roadmap("- [x] Phase 3 — Stats @type:ui")
        self.assertIsNone(self.bash("pnpm test"))
        self.roadmap("- [!] Phase 3 — Stats @type:ui @claim:phase-3@2026-12-10")
        with open(self.transcript) as fh:
            rest = fh.read().replace(DEV_LINE + "\n", "")
        with open(self.transcript, "w") as fh:
            fh.write(rest)
        self.assertIsNone(self.bash("pnpm test"))

    def test_host_without_subagents_passes(self):
        self.ran("pnpm test", 200)
        with open(os.path.join(self.repo, ".dev", "phase-3.md"), "a") as fh:
            fh.write("Task 1: built inline — no-agent: no subagent tool\n")
        self.assertIsNone(self.bash("pnpm test"))

    def test_unusual_commands_are_parsed_in_linear_time(self):
        for cmd in ("A=" + "xB=" * 3000 + "x :; pnpm test", "(" * 3000 + "pnpm test", "a=" * 3000 + "&" * 3000,
                    "npx playwright " + "a " * 20000, "'\"" * 3000, "# " * 5000 + "\n" * 5000,
                    "echo " + "\\\"" * 10000, "export" + " X=1" * 24990 + "; unset" + " X" * 49990 + "; pnpm test",
                    "export A=1; " * 1500 + "pnpm test; " * 300):
            with self.subTest(cmd[:20]):
                start = time.monotonic()
                self.bash(cmd, {"timeout": 600000})
                self.assertLess(time.monotonic() - start, 5)

    def test_long_commands_in_the_transcript_are_read_fast(self):
        for _ in range(40):
            self.ran("export A=1; " * 1500 + "unset A; pnpm test", 5)
        start = time.monotonic()
        self.bash("pnpm test")
        self.assertLess(time.monotonic() - start, 4)

    def test_broken_transcript_lines_pass(self):
        with open(self.transcript, "a") as fh:
            fh.write('{"tool_use_id": broken\n')
            fh.write(json.dumps({"message": {"content": [{"type": "tool_use", "name": "Bash", "id": "x"}]}}) + "\n")
        self.ran("pnpm test", 200)
        self.assertIsNotNone(self.bash("pnpm test"))


if __name__ == "__main__":
    unittest.main()

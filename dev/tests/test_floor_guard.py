"""floor-guard.py reports ways a change lowers the quality floor to get green."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "floor-guard.py"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


class FloorGuardTests(unittest.TestCase):
    def setUp(self):
        self.fresh()

    def fresh(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")

    def put(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit_base(self, **files):
        for rel, text in files.items():
            self.put(rel.replace("__", "/"), text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        self.base = git(self.root, "rev-parse", "HEAD").strip()

    def run_guard(self, base=None):
        out = subprocess.run([sys.executable, str(SCRIPT), "--base", base or self.base, "--root", str(self.root)],
                             capture_output=True, text=True)
        return out.returncode, [l for l in out.stdout.splitlines() if not l.startswith("floor-guard: ")]

    def test_clean_change_prints_zero_critical(self):
        self.commit_base(a__py="x = 1\n")
        self.put("a.py", "x = 2\n")
        out = subprocess.run([sys.executable, str(SCRIPT), "--base", self.base, "--root", str(self.root)],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0)
        self.assertIn("floor-guard: 0 critical", out.stdout.splitlines())

    def kinds(self, lines):
        return [l.split(": ", 3)[2] for l in lines]

    def check_kind(self, kind, line, path="src/a.js", neutral="x = 1\n", severity="critical"):
        """The line triggers when added, and does not when it was already there at base."""
        self.fresh()
        self.commit_base(**{path.replace("/", "__"): neutral + line + "\n"})
        self.assertEqual(self.run_guard(), (0, []))
        self.put(path, neutral + line + "\n" + line + "\n")
        rc, out = self.run_guard()
        self.assertEqual(rc, 1 if severity == "critical" else 0)
        self.assertEqual(self.kinds(out), [kind])
        self.assertTrue(out[0].startswith(f"{path}:3: {severity}: {kind}: "), out[0])

    def test_skipped_test(self):
        for line in ["it.skip('a', f)", "describe.skip('a', f)", "xit('a', f)", "xdescribe('a', f)"]:
            with self.subTest(line=line):
                self.check_kind("skipped-test", line, path="src/a.test.js")
        for line in ["@pytest.mark.skip", "@unittest.skip('x')"]:
            with self.subTest(line=line):
                self.check_kind("skipped-test", line, path="tests/test_a.py")
        self.check_kind("skipped-test", "#[ignore]", path="src/lib.rs")
        self.check_kind("skipped-test", "t.Skip(\"x\")", path="a_test.go")
        self.check_kind("skipped-test", "test.skip('a', f)", path="src/b.spec.ts")

    def test_type_suppression(self):
        self.check_kind("type-suppression", severity="note", line="// @ts-ignore", path="src/a.ts")
        self.check_kind("type-suppression", severity="note", line="x = y  # type: ignore", path="a.py")
        self.check_kind("type-suppression", severity="note", line="// @ts-nocheck", path="src/a.ts")

    def test_ts_expect_error_needs_comment_text(self):
        self.commit_base(**{"a.ts": "x\n"})
        self.put("a.ts", "x\n// @ts-expect-error legacy API returns any\ny\n")
        self.assertEqual(self.run_guard(), (0, []))
        self.put("a.ts", "x\n// @ts-expect-error\ny\n")
        rc, out = self.run_guard()
        self.assertEqual((rc, self.kinds(out)), (0, ["type-suppression"]))

    def test_lint_suppression(self):
        self.check_kind("lint-suppression", severity="note", line="// eslint-disable-next-line no-x", path="src/a.js")
        self.check_kind("lint-suppression", severity="note", line="import x  # noqa", path="a.py")
        self.check_kind("lint-suppression", severity="note", line="#[allow(dead_code)]", path="src/lib.rs")
        self.check_kind("lint-suppression", severity="note", line="x() // nolint", path="a.go")
        self.check_kind("lint-suppression", severity="note", line="@SuppressWarnings(\"unchecked\")", path="A.java")

    def test_ci_bypass(self):
        self.check_kind("ci-bypass", "        continue-on-error: true", path=".github/workflows/ci.yml")
        self.check_kind("ci-bypass", "      - run: pnpm test || true", path=".github/workflows/ci.yml")
        self.check_kind("ci-bypass", "git commit --no-verify", path="scripts/x.sh")

    def test_or_true_outside_workflows_is_not_ci_bypass(self):
        self.commit_base(**{"a.sh": "x\n"})
        self.put("a.sh", "x\nrm f || true\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_clean_diff_exits_0(self):
        self.commit_base(**{"a.py": "x = 1\n"})
        self.put("a.py", "x = 2\ny = 3\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_removed_assertion(self):
        self.commit_base(**{"t_test.py": "assert a\nassert b\nx = 1\n", "app.py": "assert a\nassert b\n"})
        self.put("t_test.py", "assert a\nx = 1\n")
        rc, out = self.run_guard()
        self.assertEqual((rc, self.kinds(out)), (1, ["removed-assertion"]))

    def test_removed_assertion_only_in_test_files(self):
        self.commit_base(**{"app.py": "assert a\nassert b\n"})
        self.put("app.py", "assert a\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_replaced_assertion_is_not_removed(self):
        self.commit_base(**{"a.test.js": "expect(a).toBe(1)\n"})
        self.put("a.test.js", "expect(a).toBe(2)\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_lowered_threshold_detected_raised_not(self):
        self.commit_base(**{"cfg.toml": "fail_under = 90\nnote = 5\n"})
        self.put("cfg.toml", "fail_under = 80\nnote = 5\n")
        rc, out = self.run_guard()
        self.assertEqual((rc, self.kinds(out)), (1, ["lowered-threshold"]))
        self.put("cfg.toml", "fail_under = 95\nnote = 5\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_max_warnings_raised_is_reported(self):
        self.commit_base(**{"package.json": '{"lint": "eslint . --max-warnings 0"}\n'})
        self.put("package.json", '{"lint": "eslint . --max-warnings 50"}\n')
        rc, out = self.run_guard()
        self.assertEqual((rc, self.kinds(out)), (1, ["lowered-threshold"]))

    def test_allow_file_suppresses_with_reason(self):
        self.commit_base(**{"a.ts": "x\n"})
        self.put("a.ts", "x\n// @ts-ignore\n")
        self.put(".floor-guard-allow", "a.ts type-suppression # vendor typing bug, issue 12\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_allow_without_reason_reported(self):
        self.commit_base(**{"a.ts": "x\n"})
        self.put("a.ts", "x\n// @ts-ignore\n")
        self.put(".floor-guard-allow", "a.ts type-suppression\n")
        rc, out = self.run_guard()
        self.assertEqual(rc, 1)
        self.assertIn("allow-without-reason", self.kinds(out))
        self.assertIn("type-suppression", self.kinds(out))

    def test_untracked_file_scanned(self):
        self.commit_base(**{"a.py": "x\n"})
        self.put("new_test.py", "import pytest\n@pytest.mark.skip\ndef test_a(): pass\n")
        rc, out = self.run_guard()
        self.assertEqual(rc, 1)
        self.assertTrue(out[0].startswith("new_test.py:2: critical: skipped-test: "), out[0])

    def test_bad_base_exits_2(self):
        self.commit_base(**{"a.py": "x\n"})
        rc, out = self.run_guard(base="does-not-exist")
        self.assertEqual((rc, out), (2, []))
        err = subprocess.run([sys.executable, str(SCRIPT), "--base", "nope", "--root", str(self.root)],
                             capture_output=True, text=True).stderr
        self.assertIn("unknown base ref", err)

    def test_notes_alone_exit_0_but_print(self):
        self.commit_base(**{"a.py": "x\n"})
        self.put("a.py", "x\nimport y  # noqa: F401\n")
        rc, out = self.run_guard()
        self.assertEqual((rc, self.kinds(out)), (0, ["lint-suppression"]))
        self.assertIn(": note: ", out[0])

    def test_generic_skip_only_in_test_paths(self):
        self.commit_base(**{"a.py": "x\n", "latest.py": "x\n"})
        self.put("a.py", "x\ncur = db.cursor.skip(10)\n")
        self.put("latest.py", "x\nit.skip(3)\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_markers_flagged_outside_test_paths(self):
        self.commit_base(**{"src/lib.rs": "x\n"})
        self.put("src/lib.rs", "x\n#[ignore]\n")
        self.assertEqual(self.run_guard()[0], 1)

    def test_version_raise_not_lowered(self):
        self.commit_base(**{"cfg.json": '{"minimum_version": "1.9"}\n'})
        self.put("cfg.json", '{"minimum_version": "1.10"}\n')
        self.assertEqual(self.run_guard(), (0, []))
        self.put("cfg.json", '{"minimum_version": "1.8"}\n')
        self.assertEqual(self.run_guard()[0], 1)

    def test_unrelated_lines_not_paired_for_threshold(self):
        self.commit_base(**{"cfg.json": '{"version": "1.9"}\n'})
        self.put("cfg.json", '{"version": "1.10", "coverage": 5}\n')
        self.assertEqual(self.run_guard(), (0, []))

    def test_renamed_test_file_is_not_a_removed_assertion(self):
        self.commit_base(**{"old_test.py": "assert a\nassert b\n"})
        git(self.root, "mv", "old_test.py", "new_test.py")
        self.assertEqual(self.run_guard(), (0, []))

    def test_latest_py_is_not_a_test_path(self):
        self.commit_base(**{"latest.py": "assert a\nassert b\n"})
        self.put("latest.py", "assert a\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_tools_own_files_and_markdown_not_scanned(self):
        self.commit_base(**{"a.py": "x\n"})
        self.put("dev/scripts/floor-guard.py", "# @ts-ignore\nit.skip(1)\n#[ignore]\n")
        self.put("dev/tests/test_floor_guard.py", "#[ignore]\n")
        self.put("NOTES.md", "use `git commit --no-verify` and @ts-ignore\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_removed_dashes_line_does_not_skew_counts(self):
        self.commit_base(**{"a_test.py": "---\nassert a\n"})
        self.put("a_test.py", "assert a\n")
        self.assertEqual(self.run_guard(), (0, []))

    # A guard test reads source files and fails on a forbidden pattern. Without a planted violation it
    # reports, and with a hand-kept file list, it stays green while the pattern spreads (register:
    # 14 open guard-test findings across projects, 2026-12-08).
    GUARD_TS = ("import { readFileSync } from 'node:fs'\n"
                "it('no console.log in src', () => {\n"
                "  const text = readFileSync('src/app.ts', 'utf8')\n"
                "  expect(text).not.toMatch(/console\\.log/)\n"
                "})\n")

    def test_guard_test_without_self_test_is_critical(self):
        self.commit_base(**{"src__app.ts": "x\n"})
        self.put("tests/no-console.test.ts", self.GUARD_TS)
        rc, out = self.run_guard()
        self.assertEqual(rc, 1)
        self.assertEqual(self.kinds(out), ["guard-without-self-test"])
        self.assertTrue(out[0].startswith("tests/no-console.test.ts:3: critical: guard-without-self-test: "), out[0])

    def test_guard_test_with_self_test_passes(self):
        self.commit_base(**{"src__app.ts": "x\n"})
        self.put("tests/no-console.test.ts", self.GUARD_TS +
                 "it('self-test: reports a planted console.log', () => {\n"
                 "  expect(findConsole('console.log(1)')).toHaveLength(1)\n})\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_guard_test_with_hand_list_is_critical(self):
        self.commit_base(**{"src__app.ts": "x\n"})
        self.put("tests/no-console.test.ts",
                 "it('self-test: planted', () => {})\nconst FILES = ['src/a.ts', 'src/b.ts', './src/c.tsx']\n"
                 "for (const f of FILES) readFileSync(f, 'utf8')\n")
        rc, out = self.run_guard()
        self.assertEqual((rc, self.kinds(out)), (1, ["guard-hand-list"]))
        self.put("tests/no-console.test.ts",
                 "it('self-test: planted', () => {})\nconst FILES = globSync('src/**/*.{ts,tsx}')\n"
                 "for (const f of FILES) readFileSync(f, 'utf8')\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_guard_test_in_other_stacks(self):
        cases = {
            "tests/test_no_print.py": "from pathlib import Path\n\ndef test_x():\n    assert 'print(' not in Path('src/app.py').read_text()\n",
            "tests/guard.rs": "#[test]\nfn no_unwrap() {\n    let s = std::fs::read_to_string(\"src/main.rs\").unwrap();\n}\n",
            "src/lib.rs": "#[cfg(test)]\nmod t {\n    const SRC: &str = include_str!(\"../src/main.rs\");\n}\n",
            "tests/guard.sh": "#!/bin/sh\n! grep -rn 'console.log' src/\n",
        }
        for path, text in cases.items():
            with self.subTest(path=path):
                self.fresh()
                self.commit_base(**{"README.txt": "x\n"})
                self.put(path, text)
                rc, out = self.run_guard()
                self.assertEqual((rc, self.kinds(out)), (1, ["guard-without-self-test"]), out)

    def test_fixture_reading_test_and_unchanged_guard_are_not_guards(self):
        self.commit_base(**{"tests__old.test.ts": self.GUARD_TS})
        self.put("tests/parse.test.ts", "const data = readFileSync('tests/fixtures/a.json', 'utf8')\n")
        self.put("src/app.ts", "readFileSync('src/config.json')\n")
        self.put("tests/load.test.ts", "import { load } from '../src/load'\nvi.mock('../src/db')\n"
                 "const raw = readFileSync(join(__dirname, 'fixtures', 'a.json'), 'utf8')\n")
        self.assertEqual(self.run_guard(), (0, []))
        self.put("tests/split.test.ts", "const dir = join(__dirname, '../src')\nconst text = readFileSync(join(dir, 'a.ts'))\n")
        self.assertEqual(self.kinds(self.run_guard()[1]), ["guard-without-self-test"])
        self.put("tests/split.test.ts", "const dir = mkdtempSync('g')\n"
                 "for (const f of ['src/a.ts', 'src/b.ts', 'src/c.ts']) writeFileSync(join(dir, f), 'x')\n"
                 "readFileSync(join(dir, 'src/a.ts'))\n")
        self.put("tests/app.test.ts", "it('opens', () => open('server'))\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_guard_finding_can_be_allowed_with_reason(self):
        self.commit_base(**{"src__app.ts": "x\n"})
        self.put("tests/no-console.test.ts", self.GUARD_TS)
        self.put(".floor-guard-allow", "tests/no-console.test.ts guard-without-self-test # owner approved 2026-12-08\n")
        self.assertEqual(self.run_guard(), (0, []))

    def test_guard_review_cases(self):
        # Review 2026-12-08: a comment is no self-test; data files and self-built trees are no guards;
        # shell, monorepo and variable spellings are; a word in a title does not enumerate.
        guard = "tests/g.test.ts"
        cases = [
            ("// TODO add self-test\nfor (const f of readdirSync('src')) readFileSync(f)\n", ["guard-without-self-test"]),
            ("const de = readFileSync('src/locales/de.json')\n", []),
            ("import json\ndef test_x(tmp_path):\n    p = tmp_path / 'src' / 'a.py'\n    p.write_text('x')\n"
             "    assert p.read_text() == 'x'\n", []),
            ("const t = readFileSync(`${ROOT}/apps/web/src/a.ts`)\n", ["guard-without-self-test"]),
            ("const t = readFileSync('apps/web/src/a.ts')\n", ["guard-without-self-test"]),
            ("it('uses glob', () => {})\nit('self-test', () => {})\n"
             "const F = ['src/a.ts', 'src/b.ts', 'src/c.ts']\nF.map((f) => readFileSync(f))\n", ["guard-hand-list"]),
        ]
        shell = [("tests/g.sh", "if grep -rn 'x' src/; then exit 1; fi\n"),
                 ("tests/g.sh", "git grep -n x -- src && exit 1\n"),
                 ("tests/g.sh", "grep -rn x \"$ROOT/src\" && exit 1\n"),
                 ("tests/test_g.py", "FILES = ['src/a.py', 'src/b.py', 'src/c.py']\n\ndef test_x():\n"
                                     "    for f in FILES:\n        assert 'print(' not in open(f).read()\n")]
        for path, text, kinds in [(guard, t, k) for t, k in cases] + [(p, t, ["guard-without-self-test"]) for p, t in shell]:
            with self.subTest(path=path, text=text[:40]):
                self.fresh()
                self.commit_base(**{"README.txt": "x\n"})
                self.put(path, text)
                self.assertEqual(sorted(self.kinds(self.run_guard()[1])), sorted(kinds + (
                    ["guard-hand-list"] if path.endswith(".py") else [])))

    def test_rust_inline_tests_checked_only_inside_the_test_module(self):
        self.commit_base(**{"README.txt": "x\n"})
        self.put("src/lib.rs", 'pub fn load() -> String { std::fs::read_to_string("src/data.rs").unwrap() }\n'
                               "#[cfg(test)]\nmod t {\n    #[test]\n    fn x() {}\n}\n")
        self.assertEqual(self.run_guard(), (0, []))


if __name__ == "__main__":
    unittest.main()

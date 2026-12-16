"""base-run.py runs the phase's new tests on the phase base's code; a test green there cannot fail."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pytest_support import pytest_python  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "base-run.py"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


# Stands in for vitest: a test file that names `feature` fails to load while src/feature.ts is missing
# (the base); every `it('…')` otherwise passes, except one whose title says "fails".
FAKE_VITEST = textwrap.dedent("""\
    #!{python}
    import json, os, re, sys, time
    args = sys.argv[1:]
    if os.environ.get("FAKE_SLEEP"):
        time.sleep(int(os.environ["FAKE_SLEEP"]))
    out = next(a.split("=", 1)[1] for a in args if a.startswith("--outputFile="))
    files = [a for a in args[1:] if not a.startswith("--")]
    # Config: --config=<file>, else vitest.config.ts if present. "include: nativeTests" keeps only the files
    # tests/native-scope.ts lists, "exclude: nativeTests" drops them, "include: []" keeps none; a file that says
    # needsNative fails to load unless its config says "native: true".
    cfg = next((a.split("=", 1)[1] for a in args if a.startswith("--config=")), None)
    if cfg is None and os.path.exists("vitest.config.ts"):
        cfg = "vitest.config.ts"
    cfg_text = ""
    if cfg:
        if not os.path.exists(cfg):
            sys.stderr.write("Error: Cannot find config " + cfg + "\\n")
            sys.exit(1)
        cfg_text = open(cfg).read()
    scope = re.findall(r"'([^']+)'", open("tests/native-scope.ts").read()) if os.path.exists("tests/native-scope.ts") else []
    if "include: nativeTests" in cfg_text:
        files = [f for f in files if f in scope]
    elif "exclude: nativeTests" in cfg_text:
        files = [f for f in files if f not in scope]
    elif "include: []" in cfg_text:
        files = []
    results = []
    for f in files:
        path = os.path.abspath(f)
        text = open(path).read()
        if "feature" in text and not os.path.exists("src/feature.ts"):
            results.append({{"name": path, "status": "failed", "assertionResults": [],
                            "message": "Failed to load url ../src/feature (resolved id: ../src/feature)"}})
            continue
        if "needsNative" in text and "native: true" not in cfg_text:
            results.append({{"name": path, "status": "failed", "assertionResults": [],
                            "message": "Error: native binding not loaded"}})
            continue
        if "needsBuild" in text and not os.path.exists("native/addon.node"):
            results.append({{"name": path, "status": "failed", "assertionResults": [],
                            "message": "Error: Cannot find module './native/addon.node'"}})
            continue
        cases = []
        for title in re.findall(r"it\\('([^']+)'", text):
            bad = "fails" in title
            cases.append({{"ancestorTitles": [], "title": title, "status": "failed" if bad else "passed",
                          "failureMessages": ["AssertionError: expected 1 to be 2"] if bad else []}})
        results.append({{"name": path, "status": "failed" if any(c["status"] == "failed" for c in cases) else "passed",
                        "assertionResults": cases, "message": ""}})
    json.dump({{"testResults": results}}, open(out, "w"))
    sys.exit(1 if any(r["status"] == "failed" for r in results) else 0)
    """)

FAKE_CARGO = textwrap.dedent("""\
    #!/bin/sh
    if [ -f src/mul.rs ]; then echo "test adds ... ok"; echo "test muls ... ok"; exit 0; fi
    echo "test adds ... ok"
    echo "test muls ... FAILED"
    echo ""
    echo "failures:"
    echo ""
    echo "---- muls stdout ----"
    echo "thread 'muls' panicked at tests/m.rs:3:5:"
    echo "assertion \\`left == right\\` failed"
    echo ""
    exit 101
    """)


class BaseRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        self.bin = Path(tmp.name) / "bin"
        self.bin.mkdir()

    def put(self, rel, text, mode=None):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        if mode:
            p.chmod(p.stat().st_mode | stat.S_IEXEC)

    def commit(self, msg="base"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", msg)
        return git(self.root, "rev-parse", "HEAD").strip()

    def run_script(self, base, *extra, env=None):
        e = dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", **(env or {}))
        r = subprocess.run([sys.executable, str(SCRIPT), "--base", base, "--root", str(self.root), *extra],
                           capture_output=True, text=True, env=e, timeout=300)
        return r.returncode, r.stdout.splitlines(), r.stderr

    def python_phase(self):
        self.put("src/calc.py", "def add(a, b):\n    return a + b\n")
        self.put("tests/test_old.py", "from calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n")
        base = self.commit()
        # The phase: add rounds to 2 places, a new mul, and their tests.
        self.put("src/calc.py", "def add(a, b):\n    return round(a + b, 2)\n\ndef mul(a, b):\n    return a * b\n")
        self.put("tests/test_old.py", "from calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n\n"
                                      "def test_add_rounds():\n    assert add(0.1, 0.2) == 0.3\n")
        self.put("tests/test_mul.py", "from calc import mul\n\ndef test_mul():\n    assert mul(2, 3) == 6\n")
        self.commit("phase")
        self.put("tests/test_weak.py", "from calc import add\n\ndef test_add_still_adds():\n    assert add(2, 2) == 4\n")
        return base

    def test_pytest_red_and_green_on_base(self):
        base = self.python_phase()
        status = git(self.root, "status", "--porcelain")
        code, out, err = self.run_script(base, env={"BASE_RUN_PYTHON": pytest_python()})
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 3 new, 2 red (1 assertion, 1 missing, 0 error), 1 green-on-base "
                                 "[tests/test_weak.py::test_add_still_adds]", out)
        self.assertTrue(any(l.startswith("red (assertion): tests/test_old.py::test_add_rounds — ") for l in out), out)
        self.assertTrue(any(l.startswith("red (missing): tests/test_mul.py::(file) — ") for l in out), out)
        # The existing test_add in the changed file is not judged; the tree and worktrees are untouched.
        self.assertFalse(any("::test_add" == l.rsplit("::", 1)[-1] and "test_old" in l for l in out[1:]
                             if l.endswith("::test_add")), out)
        self.assertIn("note: 1 existing tests in changed files not judged (same name on the base)", out)
        self.assertEqual(git(self.root, "status", "--porcelain"), status)
        self.assertEqual(len(git(self.root, "worktree", "list").splitlines()), 1)

    def test_no_green_on_base_exits_zero(self):
        base = self.python_phase()
        (self.root / "tests" / "test_weak.py").unlink()
        code, out, _ = self.run_script(base, env={"BASE_RUN_PYTHON": pytest_python()})
        self.assertEqual(code, 0, out)
        self.assertEqual(out[0], "base-run: 2 new, 2 red (1 assertion, 1 missing, 0 error), 0 green-on-base")

    def test_nothing_new(self):
        self.put("src/a.py", "x = 1\n")
        base = self.commit()
        self.put("src/a.py", "x = 2\n")
        self.assertEqual(self.run_script(base)[:2], (0, ["base-run: 0 new, 0 red (0 assertion, 0 missing, 0 error), "
                                                         "0 green-on-base"]))

    def vitest_project(self):
        self.put("package.json", json.dumps({"devDependencies": {"vitest": "^4.0.0"}}))
        self.put("node_modules/.bin/vitest", FAKE_VITEST.format(python=sys.executable), mode=True)
        self.put(".gitignore", "node_modules\n")
        self.put("src/a.ts", "export const a = 1\n")
        self.put("src/old.test.ts", "it('old', () => {})\n")
        base = self.commit()
        self.put("src/feature.ts", "export const feature = () => 2\n")
        self.put("src/feature.test.ts", "import { feature } from './feature'\nit('returns 2', () => {})\n")
        self.put("src/a.test.ts", "it('keeps a', () => {})\nit('fails on purpose', () => {})\n")
        self.put("e2e/checkout.spec.ts", "import { test } from '@playwright/test'\ntest('buys', async () => {})\n")
        return base

    def test_vitest_adapter_and_e2e_is_ci_only(self):
        base = self.vitest_project()
        code, out, err = self.run_script(base)
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 3 new, 2 red (1 assertion, 1 missing, 0 error), 1 green-on-base "
                                 "[src/a.test.ts::keeps a]", out)
        self.assertIn("red (missing): src/feature.test.ts::(file) — Failed to load url ../src/feature (resolved id: ../src/feature)", out)
        self.assertIn("ci-only: e2e/checkout.spec.ts", out)
        self.assertFalse((self.root / "node_modules").is_symlink())

    def node_test_project(self):
        """A package that names vitest, with guards on node's own test runner (`node --test`); vitest must never
        get them: the stand-in fails when called."""
        self.put("package.json", json.dumps({"devDependencies": {"vitest": "^4.0.0"}}))
        self.put("node_modules/.bin/vitest", "#!/bin/sh\necho vitest was called >&2\nexit 1\n", mode=True)
        self.put(".gitignore", "node_modules\n")
        self.put("src/calc.mjs", "export const add = (a, b) => a + b\n")
        self.put("scripts/old.test.mjs", "import { describe, it } from 'node:test'\nimport assert from 'node:assert/strict'\n"
                                         "import { add } from '../src/calc.mjs'\n\n"
                                         "describe('calc', () => {\n  it('adds', () => assert.equal(add(1, 2), 3))\n})\n")
        base = self.commit()
        self.put("src/calc.mjs", "export const add = (a, b) => Math.round((a + b) * 100) / 100\n"
                                 "export const mul = (a, b) => a * b\n")
        self.put("scripts/old.test.mjs", "import { describe, it } from 'node:test'\nimport assert from 'node:assert/strict'\n"
                                         "import { add } from '../src/calc.mjs'\n\n"
                                         "describe('calc', () => {\n  it('adds', () => assert.equal(add(1, 2), 3))\n"
                                         "  it('rounds', () => assert.equal(add(0.1, 0.2), 0.3))\n"
                                         "  it('still adds', () => assert.equal(add(2, 2), 4))\n"
                                         "  it.skip('later', () => {})\n})\n")
        self.put("scripts/mul.test.mjs", "import test from \"node:test\"\nimport { mul } from '../src/calc.mjs'\n\n"
                                         "test('muls', () => { if (mul(2, 3) !== 6) throw new Error('bad') })\n")
        self.put("scripts/guard.test.cjs", "const { test } = require('node:test')\n\ntest('guard holds', () => {})\n")
        return base

    def test_node_test_files_run_with_node_not_vitest(self):
        # 2026-12-16: a `node:test` guard under a package that names vitest went to vitest, which cannot run it; every
        # base run ended in `error: vitest did not run …` and the gate blocked the merge.
        base = self.node_test_project()
        code, out, err = self.run_script(base)
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 4 new, 2 red (1 assertion, 1 missing, 0 error), 2 green-on-base "
                                 "[scripts/guard.test.cjs::guard holds, scripts/old.test.mjs::calc > still adds]", out)
        self.assertIn("red (assertion): scripts/old.test.mjs::calc > rounds — AssertionError: Expected values to be "
                      "strictly equal:", out)
        self.assertTrue(any(l.startswith("red (missing): scripts/mul.test.mjs::(file) — SyntaxError: The requested "
                                         "module '../src/calc.mjs' does not provide an export named 'mul'") for l in out),
                        out)
        self.assertIn("note: skipped on base: scripts/old.test.mjs::calc > later", out)
        self.assertIn("note: 1 existing tests in changed files not judged (same name on the base)", out)
        self.assertFalse(any(l.startswith("error:") or "vitest" in l for l in out), out)

    def test_node_test_file_that_throws_is_red_never_green(self):
        self.put("src/a.mjs", "export const a = 1\n")
        base = self.commit()
        self.put("scripts/boom.test.mjs", "import { test } from 'node:test'\nthrow new Error('boom at load')\n"
                                          "test('never runs', () => {})\n")
        code, out, err = self.run_script(base)
        self.assertEqual(code, 0, (out, err))
        self.assertEqual(out[0], "base-run: 1 new, 1 red (0 assertion, 0 missing, 1 error), 0 green-on-base", out)
        self.assertIn("red (error): scripts/boom.test.mjs::(file) — Error: boom at load", out)

    def test_node_test_without_node_is_not_run_not_an_error(self):
        self.put("src/a.mjs", "export const a = 1\n")
        base = self.commit()
        self.put("scripts/a.test.mjs", "import { test } from 'node:test'\ntest('a', () => {})\n")
        code, out, err = self.run_script(base, env={"BASE_RUN_NODE": str(self.bin / "no-node")})
        self.assertEqual(code, 0, (out, err))
        self.assertEqual(out[0], "base-run: 0 new, 0 red (0 assertion, 0 missing, 0 error), 0 green-on-base", out)
        self.assertIn("not run: node not found (node --test): scripts/a.test.mjs", out)

    def test_runner_timeout_is_an_error_not_red(self):
        base = self.vitest_project()
        code, out, _ = self.run_script(base, "--timeout", "2", env={"FAKE_SLEEP": "30"})
        self.assertEqual(code, 1)
        self.assertTrue(out[0].endswith("0 green-on-base; error: vitest timed out after 2s on src/a.test.ts, "
                                        "src/feature.test.ts"), out[0])
        self.assertEqual(len(git(self.root, "worktree", "list").splitlines()), 1)

    def test_cargo_adapter_and_inline_rust_tests(self):
        self.put("Cargo.toml", "[package]\nname = \"m\"\n")
        self.put("src/lib.rs", "pub fn add(a: i32, b: i32) -> i32 { a + b }\n")
        base = self.commit()
        self.put("src/mul.rs", "pub fn mul() {}\n")
        self.put("tests/m.rs", "#[test]\nfn adds() {}\n#[test]\nfn muls() {}\n")
        self.put("src/lib.rs", "pub fn add(a: i32, b: i32) -> i32 { a + b }\n#[cfg(test)]\nmod t {\n#[test]\nfn x() {}\n}\n")
        cargo = self.bin / "cargo"
        cargo.write_text(FAKE_CARGO)
        cargo.chmod(0o755)
        code, out, err = self.run_script(base, env={"CARGO_TARGET_DIR": str(self.root.parent / "target")})
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 2 new, 1 red (1 assertion, 0 missing, 0 error), 1 green-on-base "
                                 "[tests/m.rs::adds]", out)
        self.assertIn("not run: inline Rust tests are not separable from the code: src/lib.rs", out)

    def test_broken_runner_is_an_error_not_red(self):
        base = self.vitest_project()
        self.put("node_modules/.bin/vitest", "#!/bin/sh\necho 'Error: Cannot find module vitest.mjs' >&2\nexit 1\n", mode=True)
        code, out, _ = self.run_script(base)
        self.assertEqual(code, 1)
        self.assertTrue(out[0].startswith("base-run: 0 new, 0 red (0 assertion, 0 missing, 0 error), 0 green-on-base; "
                                          "error: vitest ran no test file (runner or config broken, not red)"), out)

    def test_renamed_test_file_keeps_its_existing_tests(self):
        base = self.python_phase()
        git(self.root, "mv", "tests/test_old.py", "tests/test_renamed.py")
        (self.root / "tests" / "test_weak.py").unlink()
        code, out, _ = self.run_script(base, env={"BASE_RUN_PYTHON": pytest_python()})
        self.assertEqual(out[0], "base-run: 2 new, 2 red (1 assertion, 1 missing, 0 error), 0 green-on-base", out)

    def test_helpers_are_copied_not_run(self):
        self.put("src/calc.py", "def add(a, b):\n    return a + b\n")
        self.put("tests/conftest.py", "")
        base = self.commit()
        self.put("tests/conftest.py", "import pytest\n")
        self.put("tests/helpers.py", "def two():\n    return 2\n")
        self.put("tests/test_two.py", "from helpers import two\n\ndef test_two():\n    assert two() == 3\n")
        code, out, _ = self.run_script(base, env={"BASE_RUN_PYTHON": pytest_python(),
                                                  "PYTHONPATH": str(self.root / "tests")})
        self.assertEqual(out[0], "base-run: 1 new, 1 red (1 assertion, 0 missing, 0 error), 0 green-on-base", out)

    def test_same_name_in_two_classes_is_two_tests(self):
        self.put("src/calc.py", "def add(a, b):\n    return a + b\n")
        self.put("tests/test_c.py", "class TestA:\n    def test_x(self):\n        assert True\n")
        base = self.commit()
        self.put("tests/test_c.py", "class TestA:\n    def test_x(self):\n        assert True\n\n"
                                   "class TestB:\n    def test_x(self):\n        assert True\n")
        code, out, _ = self.run_script(base, env={"BASE_RUN_PYTHON": pytest_python()})
        self.assertEqual(out[0], "base-run: 1 new, 0 red (0 assertion, 0 missing, 0 error), 1 green-on-base "
                                 "[tests/test_c.py::TestB::test_x]", out)

    def test_runner_reports_another_file_or_skips_one(self):
        base = self.vitest_project()
        # A runner filter that also matches an unchanged file: that file is not the phase's and not counted.
        fake = self.root / "node_modules" / ".bin" / "vitest"
        fake.write_text(fake.read_text().replace('files = [a for a in args[1:] if not a.startswith("--")]',
                                                 'files = [a for a in args[1:] if not a.startswith("--")] + '
                                                 '(["src/old.test.ts"] if os.path.exists("src/old.test.ts") else [])'))
        code, out, _ = self.run_script(base)
        self.assertNotIn("old", out[0])
        # A requested file the runner never reports is an error, never green.
        fake.write_text(fake.read_text().replace('for f in files:', 'for f in [x for x in files if "a.test" not in x]:'))
        code, out, _ = self.run_script(base)
        self.assertIn("; error: vitest did not run src/a.test.ts", out[0])
        self.assertNotIn("a.test.ts::keeps a", out[0])

    def two_config_project(self, native_config_on_base=True, native_name="vitest.native.config.ts", pre="",
                           broad=False):
        """A package with two vitest configs: vitest.config.ts runs everything but the files tests/native-scope.ts
        lists, vitest.native.config.ts runs only those (with the native module loaded)."""
        self.put(pre + "package.json", json.dumps({"devDependencies": {"vitest": "^4.0.0"}}))
        self.put(pre + "node_modules/.bin/vitest", FAKE_VITEST.format(python=sys.executable), mode=True)
        self.put(pre + ".gitignore", "node_modules\n")
        self.put(pre + "src/a.ts", "export const a = 1\n")
        self.put(pre + "tests/old.test.ts", "it('old', () => {})\n")
        default = ("import { nativeTests } from './tests/native-scope'\n"
                   "export default { test: { exclude: nativeTests } }\n")
        native = ("import { nativeTests } from './tests/native-scope'\n"
                  "export default { test: { include: nativeTests, native: true } }\n")
        if native_config_on_base:
            self.put(pre + "tests/native-scope.ts", "export const nativeTests = ['tests/native/old.test.ts']\n")
            self.put(pre + "tests/native/old.test.ts", "// needsNative\nit('old native', () => {})\n")
            self.put(pre + "vitest.config.ts", default)
            self.put(pre + native_name, native)
        else:
            self.put(pre + "vitest.config.ts", "export default { test: {} }\n")
        if broad:  # a config whose include takes every file, named before the native one
            self.put(pre + "vitest.base.config.ts", "export default { test: {} }\n")
        base = self.commit()
        # The phase: a feature, native tests for it (one cannot fail), a plain test; the scope lists the new ones.
        self.put(pre + "src/feature.ts", "export const feature = () => 2\n")
        self.put(pre + "tests/native/feature.test.ts", "// needsNative\nimport { feature } from '../../src/feature'\n"
                                                 "it('returns 2', () => {})\n")
        self.put(pre + "tests/native/weak.test.ts", "// needsNative\nit('still adds', () => {})\n")
        self.put(pre + "tests/plain.test.ts", "it('fails on purpose', () => {})\n")
        self.put(pre + "tests/native-scope.ts", "export const nativeTests = ['tests/native/old.test.ts', "
                                          "'tests/native/feature.test.ts', 'tests/native/weak.test.ts']\n")
        if not native_config_on_base:
            self.put(pre + "vitest.config.ts", default)
            self.put(pre + "vitest.native.config.ts", native)
        return base

    def test_second_vitest_config_runs_what_the_default_skips(self):
        base = self.two_config_project()
        status = git(self.root, "status", "--porcelain")
        code, out, err = self.run_script(base)
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 3 new, 2 red (1 assertion, 1 missing, 0 error), 1 green-on-base "
                                 "[tests/native/weak.test.ts::still adds]", out)
        self.assertIn("red (missing): tests/native/feature.test.ts::(file) — Failed to load url ../src/feature "
                      "(resolved id: ../src/feature)", out)
        self.assertFalse([l for l in out if l.startswith("error:")], out)
        self.assertEqual(git(self.root, "status", "--porcelain"), status)

    def test_vitest_config_the_phase_adds_comes_from_the_working_tree(self):
        base = self.two_config_project(native_config_on_base=False)
        code, out, err = self.run_script(base)
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 3 new, 2 red (1 assertion, 1 missing, 0 error), 1 green-on-base "
                                 "[tests/native/weak.test.ts::still adds]", out)
        self.assertIn("note: vitest config from the working tree (added or changed by the phase): "
                      "vitest.config.ts, vitest.native.config.ts", out)

    def test_file_no_vitest_config_runs_is_still_an_error(self):
        base = self.two_config_project()
        self.put("vitest.native.config.ts", "export default { test: { include: [] } }\n")
        code, out, _ = self.run_script(base)
        self.assertEqual(code, 1)
        self.assertIn("; error: vitest did not run tests/native/feature.test.ts, tests/native/weak.test.ts "
                      "(configs tried: vitest.config.ts, vitest.native.config.ts", out[0])
        self.assertNotIn("weak.test.ts::still adds]", out[0])

    def test_hand_config_for_an_unusual_name(self):
        # A config name the search does not know: --config names it (relative to --root).
        base = self.two_config_project(native_name="native-tests.vitest.ts")
        code, out, err = self.run_script(base)
        self.assertIn("; error: vitest did not run tests/native/feature.test.ts", out[0])
        code, out, err = self.run_script(base, "--config", "native-tests.vitest.ts")
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 3 new, 2 red (1 assertion, 1 missing, 0 error), 1 green-on-base "
                                 "[tests/native/weak.test.ts::still adds]", out)

    def test_two_further_configs_claiming_a_file_is_an_error(self):
        # Review: the first further config by name must not decide; a broad vitest.base.config.ts also takes the
        # native files (without the native module) and would make a test that cannot fail red.
        base = self.two_config_project(broad=True)
        code, out, _ = self.run_script(base)
        self.assertEqual(code, 1)
        self.assertIn("; error: vitest: more than one config runs tests/native/feature.test.ts, "
                      "tests/native/weak.test.ts (vitest.base.config.ts, vitest.native.config.ts); name the right one "
                      "with --config", out[0])
        self.assertFalse([l for l in out if l.startswith("red (")], out)
        # --config: only the configs named are tried, no search.
        code, out, err = self.run_script(base, "--config", "vitest.native.config.ts")
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 3 new, 2 red (1 assertion, 1 missing, 0 error), 1 green-on-base "
                                 "[tests/native/weak.test.ts::still adds]", out)

    def test_hand_config_paths(self):
        base = self.two_config_project(native_name="native-tests.vitest.ts")
        # An absolute path inside --root works like the relative one.
        code, out, err = self.run_script(base, "--config", str(self.root / "native-tests.vitest.ts"))
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 3 new, 2 red (1 assertion, 1 missing, 0 error), 1 green-on-base "
                                 "[tests/native/weak.test.ts::still adds]", out)
        # Outside --root: a usage error.
        outside = self.root.parent / "elsewhere.vitest.ts"
        outside.write_text("export default {}\n")
        code, out, err = self.run_script(base, "--config", str(outside))
        self.assertEqual((code, out), (2, []))
        self.assertIn("base-run: --config", err)
        # Missing in the working tree: named in a note and not used (also not the base's copy).
        (self.root / "native-tests.vitest.ts").unlink()
        code, out, _ = self.run_script(base, "--config", "native-tests.vitest.ts")
        self.assertIn("note: --config native-tests.vitest.ts does not exist in the working tree; ignored", out)
        self.assertIn("; error: vitest did not run tests/native/feature.test.ts", out[0])

    def test_hand_config_outside_the_package_is_named(self):
        base = self.two_config_project(native_name="native-tests.vitest.ts", pre="web/")
        self.put("tools/native.vitest.ts", "export default {}\n")
        code, out, _ = self.run_script(base, "--config", "tools/native.vitest.ts")
        self.assertIn("note: --config tools/native.vitest.ts lies outside the package of the tests it was for (web); "
                      "not used", out)

    def native_project(self, scripts=None, lock=None, extra=None):
        """A vitest package whose tests load a native addon (native/addon.node) that a build step makes; the build
        output is git-ignored, so the base worktree has none until --prepare builds it there."""
        pkg = {"devDependencies": {"vitest": "^4.0.0"}, **({"scripts": scripts} if scripts else {}), **(extra or {})}
        self.put("package.json", json.dumps(pkg))
        if lock:
            self.put(lock, "\n")
        self.put("node_modules/.bin/vitest", FAKE_VITEST.format(python=sys.executable), mode=True)
        self.put(".gitignore", "node_modules\nnative/*.node\n")
        self.put("src/a.ts", "export const a = 1\n")
        base = self.commit()
        self.put("native/addon.node", "built from the working tree\n")  # the working tree's own build
        self.put("tests/addon.test.ts", "// needsBuild\nit('fails on purpose', () => {})\n")
        self.put("tests/weak.test.ts", "// needsBuild\nit('still adds', () => {})\n")
        return base

    def test_prepare_builds_the_native_module_in_the_base_tree(self):
        base = self.native_project(scripts={"build:native": "napi build --platform native"})
        status = git(self.root, "status", "--porcelain", "--ignored")
        # Without a build in the base tree every native test fails to load: wrong red, and a note names the script.
        code, out, err = self.run_script(base)
        self.assertEqual(out[0], "base-run: 2 new, 2 red (0 assertion, 2 missing, 0 error), 0 green-on-base", out)
        self.assertIn('note: package.json has a native build script (build:native) — the base tree has no native '
                      'module until it is built there: --prepare "npm run build:native"', out)
        # --prepare runs in the base tree, in order, before the tests: real red and green.
        seen = self.root.parent / "prepare-env"
        code, out, err = self.run_script(
            base, "--prepare", "mkdir -p native", "--prepare",
            f'touch native/addon.node && pwd > "{seen}" && echo "$CARGO_TARGET_DIR" >> "{seen}"')
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out[0], "base-run: 2 new, 1 red (1 assertion, 0 missing, 0 error), 1 green-on-base "
                                 "[tests/weak.test.ts::still adds]", out)
        self.assertFalse([l for l in out if "native build script" in l], out)
        cwd, target = seen.read_text().splitlines()
        tmp = Path(tempfile.gettempdir()).resolve()
        self.assertTrue(Path(cwd).resolve().is_relative_to(tmp) and Path(cwd).name == "wt", cwd)
        # Cargo output of the build goes to a target directory of the run's own, never the working tree's.
        self.assertTrue(Path(target).is_relative_to(Path(cwd).parent) and not Path(target).exists(), target)
        self.assertEqual((self.root / "native" / "addon.node").read_text(), "built from the working tree\n")
        self.assertEqual(git(self.root, "status", "--porcelain", "--ignored"), status)
        self.assertEqual(len(git(self.root, "worktree", "list").splitlines()), 1)

    def test_prepare_failure_is_an_error_never_red_or_green(self):
        base = self.native_project()
        never = self.root.parent / "never-runs"
        code, out, _ = self.run_script(base, "--prepare", "echo cargo: linker failed >&2; exit 3",
                                       "--prepare", f'touch "{never}"')
        self.assertEqual(code, 1)
        self.assertEqual(out[0], "base-run: 0 new, 0 red (0 assertion, 0 missing, 0 error), 0 green-on-base; "
                                 "error: --prepare `echo cargo: linker failed >&2; exit 3` failed: cargo: linker "
                                 "failed — no test ran (not red, not green)", out)
        self.assertFalse([l for l in out if l.startswith(("red (", "green-on-base"))], out)
        self.assertFalse(never.exists())  # the commands after a failed one do not run
        self.assertEqual(len(git(self.root, "worktree", "list").splitlines()), 1)
        code, out, _ = self.run_script(base, "--prepare", "sleep 30", "--prepare-timeout", "1")
        self.assertEqual(code, 1)
        self.assertTrue(out[0].endswith("; error: --prepare `sleep 30` timed out after 1s — no test ran (not red, "
                                        "not green)"), out)

    def test_native_build_hint_names_the_package_manager_and_the_napi_field(self):
        base = self.native_project(scripts={"build": "tsc", "build:napi": "napi build --release"},
                                   lock="pnpm-lock.yaml")
        code, out, _ = self.run_script(base)
        self.assertIn('note: package.json has a native build script (build:napi) — the base tree has no native module '
                      'until it is built there: --prepare "pnpm run build:napi"', out)
        # A napi package without a script that says so: the field alone is named.
        self.put("package.json", json.dumps({"devDependencies": {"vitest": "^4.0.0"}, "napi": {"binaryName": "x"},
                                             "scripts": {"build": "tsc"}}))
        code, out, _ = self.run_script(base)
        self.assertIn('note: package.json has a "napi" field — the base tree has no native module until it is built '
                      'there: --prepare "<build command>"', out)
        # Never run on its own: nothing was built, the native tests stay unjudged-by-build.
        self.assertEqual(out[0], "base-run: 2 new, 2 red (0 assertion, 2 missing, 0 error), 0 green-on-base", out)

    def test_native_hint_prefers_a_build_script_and_never_proposes_dev_or_test(self):
        # Review: a script that runs cargo build and then a dev server or the suite must not become the --prepare.
        base = self.native_project(scripts={"dev": "cargo build && vite", "test": "cargo build && vitest",
                                            "build:native": "napi build --platform native"})
        code, out, _ = self.run_script(base)
        self.assertIn('note: package.json has a native build script (build:native) — the base tree has no native '
                      'module until it is built there: --prepare "npm run build:native"', out)
        self.put("package.json", json.dumps({"devDependencies": {"vitest": "^4.0.0"},
                                             "scripts": {"dev": "cargo build && vite"}}))
        code, out, _ = self.run_script(base)
        self.assertFalse([l for l in out if "--prepare" in l], out)

    def test_prepare_with_linked_node_modules_warns(self):
        # Review: a prepare such as `prisma generate` writes into node_modules, which link into the working tree's.
        base = self.native_project()
        code, out, _ = self.run_script(base, "--prepare", "mkdir -p native && touch native/addon.node")
        self.assertIn("note: --prepare with linked node_modules — a build that writes into node_modules writes into "
                      "the working tree's; use --install", out)

    def test_prepare_runs_before_the_base_pass_of_changed_tests(self):
        # The changed test file's base version needs the build too: without it its existing test would not load,
        # the base pass would fail and the existing test would count as new.
        self.put("package.json", json.dumps({"devDependencies": {"vitest": "^4.0.0"}}))
        self.put("node_modules/.bin/vitest", FAKE_VITEST.format(python=sys.executable), mode=True)
        self.put(".gitignore", "node_modules\nnative/*.node\n")
        self.put("tests/addon.test.ts", "// needsBuild\nit('old', () => {})\n")
        base = self.commit()
        self.put("tests/addon.test.ts", "// needsBuild\nit('old', () => {})\nit('fails on purpose', () => {})\n")
        code, out, err = self.run_script(base, "--prepare", "mkdir -p native && touch native/addon.node")
        self.assertEqual(out[0], "base-run: 1 new, 1 red (1 assertion, 0 missing, 0 error), 0 green-on-base", (out, err))
        self.assertIn("note: 1 existing tests in changed files not judged (same name on the base)", out)

    def test_prepare_that_leaves_a_daemon_does_not_hang(self):
        # Review: a build tool daemon in its own session keeps the output pipe open; the run must not wait for it.
        base = self.native_project()
        daemon = (f"{sys.executable} -c 'import os, time\nif os.fork() == 0:\n    os.setsid(); time.sleep(20)'"
                  " && mkdir -p native && touch native/addon.node")
        import time
        start = time.monotonic()
        code, out, err = self.run_script(base, "--prepare", daemon, "--prepare-timeout", "60")
        self.assertLess(time.monotonic() - start, 15, out)
        self.assertEqual(out[0], "base-run: 2 new, 1 red (1 assertion, 0 missing, 0 error), 1 green-on-base "
                                 "[tests/weak.test.ts::still adds]", (out, err))

    def test_sigterm_cleans_up(self):
        base = self.vitest_project()
        tmp = self.root.parent / "tmp"  # its own: other tests' runs (pytest -n) leave theirs in the shared one
        tmp.mkdir()
        e = dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", FAKE_SLEEP="60", TMPDIR=str(tmp))
        p = subprocess.Popen([sys.executable, str(SCRIPT), "--base", base, "--root", str(self.root)], env=e,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(100):
            if len(git(self.root, "worktree", "list").splitlines()) > 1:
                break
            p.wait(timeout=0.1) if p.poll() is not None else subprocess.run(["true"])
            import time
            time.sleep(0.1)
        time.sleep(1)
        p.terminate()
        p.wait(timeout=30)
        self.assertEqual(len(git(self.root, "worktree", "list").splitlines()), 1)
        self.assertEqual(list(tmp.glob("base-run-*")), [])

    def test_rereview_cases(self):
        # Re-review 2026-12-08: vitest helpers under __tests__, Rust unit-test modules in src/tests/, an
        # unstaged rename, "unexpected keyword" is a missing API, data files named *_test.json.
        spec = __import__("importlib.util").util.spec_from_file_location("br", SCRIPT)
        br = __import__("importlib.util").util.module_from_spec(spec)
        spec.loader.exec_module(br)
        self.put("package.json", json.dumps({"devDependencies": {"vitest": "^4.0.0"}}))
        self.put("src/__tests__/helpers.ts", "export const h = 1\n")
        self.put("src/__tests__/a.test.ts", "it('a', () => {})\n")
        self.put("src/tests/mod.rs", "#[cfg(test)]\nmod t { #[test] fn x() {} }\n")
        self.put("crate/Cargo.toml", "[package]\nname='c'\n")
        self.put("crate/tests/it.rs", "#[test]\nfn x() {}\n")
        self.assertFalse(br.is_test_file(self.root, "src/__tests__/helpers.ts"))
        self.assertTrue(br.is_test_file(self.root, "src/__tests__/a.test.ts"))
        self.assertEqual(br.kind_of(self.root, "src/tests/mod.rs"),
                         "not run: inline Rust tests are not separable from the code")
        self.assertEqual(br.kind_of(self.root, "crate/tests/it.rs"), "cargo")
        self.assertFalse(br.is_test_file(self.root, "data/fixture_test.json"))
        self.assertEqual(br.classify("TypeError: f() got an unexpected keyword argument 'b'"), "missing")
        self.put("package.json", json.dumps({"devDependencies": {"jest": "^30.0.0"}}))
        self.assertTrue(br.is_test_file(self.root, "src/__tests__/helpers.ts"))  # jest runs every file there

    def test_vitest_config_names(self):
        spec = __import__("importlib.util").util.spec_from_file_location("br", SCRIPT)
        br = __import__("importlib.util").util.module_from_spec(spec)
        spec.loader.exec_module(br)
        for name in ("vitest.config.ts", "vitest.config.mts", "vitest.native.config.ts", "vitest-native.config.mjs",
                     "vitest.config.native.cts", "vitest.unit.config.js", "vitest.workspace.ts", "vitest.workspace.json"):
            self.put(name, "export default {}\n")
        self.put("vite.config.ts", "export default {}\n")
        self.put("vitest.setup.ts", "\n")
        self.assertEqual([p.name for p in br.vitest_configs(self.root)],
                         ["vitest-native.config.mjs", "vitest.config.native.cts", "vitest.native.config.ts",
                          "vitest.unit.config.js"])
        self.assertTrue(all(br.VITEST_FILE.match(n) for n in ("vitest.config.ts", "vitest.workspace.json",
                                                              "vitest.native.config.ts")))
        self.assertFalse(any(br.VITEST_FILE.match(n) for n in ("vite.config.ts", "vitest.setup.ts")))

    def test_unstaged_rename_keeps_existing_tests(self):
        base = self.python_phase()
        os.rename(self.root / "tests" / "test_old.py", self.root / "tests" / "test_moved.py")
        (self.root / "tests" / "test_weak.py").unlink()
        status = git(self.root, "status", "--porcelain")
        code, out, _ = self.run_script(base, env={"BASE_RUN_PYTHON": pytest_python()})
        self.assertEqual(out[0], "base-run: 2 new, 2 red (1 assertion, 1 missing, 0 error), 0 green-on-base", out)
        self.assertEqual(git(self.root, "status", "--porcelain"), status)  # the real index is untouched

    def rust_project(self, tests):
        """A real crate with `add`; TESTS is tests/m.rs on the base."""
        self.put("Cargo.toml", "[package]\nname = \"c\"\nversion = \"0.1.0\"\nedition = \"2021\"\n")
        self.put(".gitignore", "target\nCargo.lock\n")
        self.put("src/lib.rs", "pub fn add(a: i32, b: i32) -> i32 { a + b }\n")
        self.put("tests/m.rs", tests)
        return self.commit()

    def age(self, rel, seconds=3600):
        """The file was edited SECONDS before the run, as in every real phase."""
        t = time.time() - seconds
        os.utime(self.root / rel, (t, t))

    OLD_RS = "#[test]\nfn adds() { assert_eq!(c::add(1, 2), 3); }\n"

    @unittest.skipUnless(shutil.which("cargo"), "needs cargo")
    def test_cargo_rebuilds_a_changed_test_file_edited_before_the_run(self):
        # Field report: the copy kept its old date, cargo took the base pass's binary for fresh: 0 new, no error.
        base = self.rust_project(self.OLD_RS)
        self.put("tests/m.rs", self.OLD_RS + "#[test]\nfn weak() { assert_eq!(c::add(2, 2), 4); }\n"
                                             "#[test]\nfn rounds() { assert_eq!(c::add(2, 2), 5); }\n")
        self.age("tests/m.rs")
        code, out, err = self.run_script(base, env={"CARGO_TARGET_DIR": str(self.root / "target")})
        self.assertEqual(out[0], "base-run: 2 new, 1 red (1 assertion, 0 missing, 0 error), 1 green-on-base "
                                 "[tests/m.rs::weak]", (out, err))
        self.assertIn("note: 1 existing tests in changed files not judged (same name on the base)", out)

    @unittest.skipUnless(shutil.which("cargo"), "needs cargo")
    def test_cargo_should_panic_tests_count(self):
        # libtest prints them as `test x - should panic ... ok`.
        base = self.rust_project(self.OLD_RS)
        self.put("tests/p.rs", "#[test]\n#[should_panic]\nfn boom() { panic!() }\n")
        code, out, err = self.run_script(base)
        self.assertEqual(out[0], "base-run: 1 new, 0 red (0 assertion, 0 missing, 0 error), 1 green-on-base "
                                 "[tests/p.rs::boom]", (out, err))

    def fake_cargo(self, *lines):
        p = self.bin / "cargo"
        p.write_text("#!/bin/sh\n" + "".join(f"echo '{l}'\n" for l in lines))
        p.chmod(0o755)

    def test_cargo_new_test_that_did_not_run_is_an_error(self):
        # Whatever the cause (a stale binary): a new test the run does not report is never a silent 0 new.
        base = self.rust_project(self.OLD_RS)
        self.fake_cargo("test adds ... ok")
        self.put("tests/m.rs", self.OLD_RS + "#[tokio::test(flavor = \"multi_thread\")]\n#[ignore = \"x\"]\n"
                                             "/// doc\npub async fn rounds() {}\n// #[test]\n// fn gone() {}\n")
        code, out, _ = self.run_script(base)
        self.assertEqual(code, 1, out)
        self.assertEqual(out[0], "base-run: 0 new, 0 red (0 assertion, 0 missing, 0 error), 0 green-on-base; error: "
                                 "cargo test did not report tests/m.rs::rounds (not red, not green)", out)
        # An existing test edited in place is no new test: still no error.
        self.put("tests/m.rs", self.OLD_RS.replace("3", "1 + 2"))
        code, out, _ = self.run_script(base)
        self.assertEqual((code, out[0]), (0, "base-run: 0 new, 0 red (0 assertion, 0 missing, 0 error), "
                                             "0 green-on-base"), out)
        # A test behind #[cfg(…)] may be off on this machine: named, not an error.
        self.put("tests/m.rs", self.OLD_RS + "#[cfg(target_os = \"plan9\")]\n#[test]\nfn rounds() {}\n")
        code, out, _ = self.run_script(base)
        self.assertEqual(code, 0, out)
        self.assertIn("note: not reported, the file has #[cfg(…)]: tests/m.rs::rounds", out)

    def test_cargo_parametrized_tests_are_matched_by_their_function(self):
        base = self.rust_project(self.OLD_RS)
        self.fake_cargo("test sums::case_1 ... ok", "test t::inner ... ok")
        self.put("tests/r.rs", "#[rstest]\n#[case(1)]\nfn sums(#[case] a: i32) {}\nmod t { #[test] fn inner() {} }\n")
        code, out, _ = self.run_script(base)
        self.assertEqual(out[0], "base-run: 2 new, 0 red (0 assertion, 0 missing, 0 error), 2 green-on-base "
                                 "[tests/r.rs::sums::case_1, tests/r.rs::t::inner]", out)

    def test_rust_test_attributes(self):
        # Field report: a file with only #[tokio::test] was skipped without a word.
        spec = __import__("importlib.util").util.spec_from_file_location("br", SCRIPT)
        br = __import__("importlib.util").util.module_from_spec(spec)
        spec.loader.exec_module(br)
        for attr in ("#[test]", "#[tokio::test]", "#[tokio::test(flavor = \"multi_thread\")]", "#[sqlx::test]",
                     "#[test_log::test(tokio::test)]", "#[actix_web::test]", "#[rstest]", "#[test_case(1; \"one\")]",
                     "#[cfg(test)]", "#[ test ]"):
            self.put("tests/a.rs", f"{attr}\nasync fn x() {{}}\n")
            self.assertTrue(br.is_test_file(self.root, "tests/a.rs"), attr)
        for text in ("pub fn helper() {}\n", "#[derive(Debug)]\nstruct Test;\n", "#[cfg(feature = \"test\")]\nfn x() {}\n"):
            self.put("tests/a.rs", text)
            self.assertFalse(br.is_test_file(self.root, "tests/a.rs"), text)
        code = br.rust_code('let a = "src/*"; let q = \'"\'; let j = r#"{"u": "http://x"}"#; // c "\n'
                            '#[test]\nfn one() {}\n/* #[test]\nfn two() {} */\nconst G: &str = "*/";\n#[test]\nfn three() {}\n')
        self.assertEqual(br.RUST_FN.findall(code), ["one", "three"], code)

    def test_a_rust_test_target_without_a_known_attribute_is_named(self):
        base = self.rust_project(self.OLD_RS)
        self.put("tests/odd.rs", "my_tests! { a, b }\n")
        self.put("tests/common/mod.rs", "pub fn h() {}\n")  # a helper module, no target of its own
        code, out, _ = self.run_script(base)
        self.assertIn("note: no test attribute found, copied as a helper, not run: tests/odd.rs", out)
        self.assertFalse([l for l in out if "common" in l], out)

    def test_bad_base_is_usage_error(self):
        self.put("a.py", "x\n")
        self.commit()
        code, out, err = self.run_script("nope")
        self.assertEqual((code, out), (2, []))
        self.assertIn("base-run:", err)


if __name__ == "__main__":
    unittest.main()

"""Runs the pytest-style test modules under `python -m unittest discover`.

Modules written as plain `def test_...` functions (and the ones that import pytest) are invisible or fail to
load under unittest. Each runs here as one unittest test, through `<python with pytest> -m pytest <module>`;
a failure carries pytest's own output. Under pytest this file collects nothing: the TestCase is built inside
`load_tests`, which only unittest calls, so no module is run twice.
"""
import ast
import atexit
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pytest_support import pytest_python  # noqa: E402
import git_isolation  # noqa: E402


def _is_testcase(cls):
    return any((isinstance(b, ast.Name) and b.id == "TestCase") or (isinstance(b, ast.Attribute) and b.attr == "TestCase")
               for b in cls.bases)


def pytest_style_modules():
    """Test modules (also in subfolders) with a top-level `test_` function or a `Test…` class that is no
    `unittest.TestCase`: unittest finds nothing in those."""
    found = []
    for path in sorted(HERE.rglob("test_*.py")):
        if path.name == Path(__file__).name or "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if any((isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_"))
               or (isinstance(n, ast.ClassDef) and n.name.startswith("Test") and not _is_testcase(n))
               for n in tree.body):
            found.append(path)
    return found


def make_test(path):
    def run(self):
        # No PYTEST_ADDOPTS: `--collect-only` or `-k` there would pass without running the tests.
        env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
        # `-p no:unittest` only at the top: unittest runs a module's TestCase classes itself there, not twice;
        # it never sees a subfolder without `__init__.py`, so pytest runs those classes there.
        top = ["-p", "no:unittest"] if path.parent == HERE else []
        r = subprocess.run([pytest_python(), "-m", "pytest", "-q", "-p", "no:cacheprovider", *top, str(path)],
                           cwd=HERE.parents[1], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, f"pytest failed for {path.name}:\n{r.stdout}\n{r.stderr}")
    return run


def load_tests(loader, standard_tests, pattern):
    # unittest runs every test after discovery, so this also keeps the machine's git config from the
    # TestCase modules of this run (under pytest, conftest.py does it).
    atexit.register(git_isolation.isolate())
    members = {}
    for p in pytest_style_modules():
        name = "test_" + p.relative_to(HERE).with_suffix("").as_posix().replace("/", "__") + "_under_pytest"
        if name in members:
            raise RuntimeError(f"two modules map to {name}; rename one")  # never drop a module silently
        members[name] = make_test(p)
    cls = type("PytestModules", (unittest.TestCase,), members)
    cls.__module__ = __name__
    return unittest.TestSuite([loader.loadTestsFromTestCase(cls)])

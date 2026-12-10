"""Runs the pytest-style test modules under `python -m unittest discover`.

Modules written as plain `def test_...` functions (and the ones that import pytest) are invisible or fail to
load under unittest. Each runs here as one unittest test, through `<python with pytest> -m pytest <module>`;
a failure carries pytest's own output. Under pytest this file collects nothing: the TestCase is built inside
`load_tests`, which only unittest calls, so no module is run twice.
"""
import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pytest_support import pytest_python  # noqa: E402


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
        # `-p no:unittest`: a module's TestCase classes already run under unittest itself, not twice.
        # No PYTEST_ADDOPTS: `--collect-only` or `-k` there would pass without running the tests.
        env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
        r = subprocess.run([pytest_python(), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:unittest",
                            str(path)], cwd=HERE.parents[1], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, f"pytest failed for {path.name}:\n{r.stdout}\n{r.stderr}")
    return run


def load_tests(loader, standard_tests, pattern):
    members = {f"test_{p.relative_to(HERE).with_suffix('').as_posix().replace('/', '_')}_under_pytest": make_test(p) for p in pytest_style_modules()}
    cls = type("PytestModules", (unittest.TestCase,), members)
    cls.__module__ = __name__
    return unittest.TestSuite([loader.loadTestsFromTestCase(cls)])

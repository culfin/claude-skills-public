"""Runs the pytest-style test modules under `python -m unittest discover`.

Modules written as plain `def test_...` functions (and the ones that import pytest) are invisible or fail to
load under unittest. Each runs here as one unittest test, through `<python with pytest> -m pytest <module>`;
a failure carries pytest's own output. Under pytest this file collects nothing: the TestCase is built inside
`load_tests`, which only unittest calls, so no module is run twice.
"""
import ast
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pytest_support import pytest_python  # noqa: E402


def pytest_style_modules():
    """Test modules with a top-level `test_` function: unittest finds nothing in those."""
    found = []
    for path in sorted(HERE.glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
               for n in tree.body):
            found.append(path)
    return found


def make_test(path):
    def run(self):
        r = subprocess.run([pytest_python(), "-m", "pytest", "-q", "-p", "no:cacheprovider", str(path)],
                           cwd=HERE.parents[1], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, f"pytest failed for {path.name}:\n{r.stdout}\n{r.stderr}")
    return run


def load_tests(loader, standard_tests, pattern):
    members = {f"test_{p.stem}_under_pytest": make_test(p) for p in pytest_style_modules()}
    cls = type("PytestModules", (unittest.TestCase,), members)
    cls.__module__ = __name__
    return unittest.TestSuite([loader.loadTestsFromTestCase(cls)])

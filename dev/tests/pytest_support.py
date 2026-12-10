"""Finds a python that has pytest, for tests that need one but run where the current python has none.

The runner's python3 is a bare system python. `uv` builds a throwaway venv with pytest (from its cache, no
install into the system); the venv is removed when the test process exits.
"""
import atexit
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

if "pytest" in sys.modules or importlib.util.find_spec("pytest") is not None:   # find_spec fails on a loaded stub
    import pytest  # an installed but broken pytest fails here, not later
else:
    class _NoPytest:
        """Stands in where this python has no pytest, so unittest can still import a pytest-style module.

        unittest never runs those modules' functions (test_pytest_modules.py runs them with a real pytest);
        calling anything that needs a real pytest fails.
        """
        class mark:
            @staticmethod
            def parametrize(*args, **kwargs):
                return lambda fn: fn

        def __getattr__(self, name):
            raise RuntimeError(f"pytest.{name} needs pytest, which this python lacks")

    pytest = _NoPytest()

_cached = []


def _fail(why):
    _cached.append(RuntimeError(f"no python with pytest: this python lacks it and a uv venv with pytest failed: {why}"))
    raise _cached[-1]


def pytest_python():
    """Path of a python that can import pytest: this one, else one from a temporary uv venv.

    Raises RuntimeError (a failure, never a skip) when neither is possible; a failed setup is not retried.
    The venv takes pytest from uv's cache, or from the package index on a cold cache.
    """
    if _cached:
        if isinstance(_cached[0], Exception):
            raise _cached[0]
        return _cached[0]
    if "pytest" in sys.modules or importlib.util.find_spec("pytest") is not None:   # find_spec fails on a loaded stub
        found = sys.executable
    else:
        venv = Path(tempfile.mkdtemp(prefix="dev-tests-pytest-"))
        atexit.register(shutil.rmtree, venv, ignore_errors=True)
        try:
            for cmd in (["uv", "venv", "-q", str(venv)],
                        ["uv", "pip", "install", "-q", "--python", str(venv / "bin" / "python"), "pytest"]):
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
                if r.returncode != 0:
                    _fail(f"`{' '.join(cmd[:3])}` exited {r.returncode}:\n{r.stderr}")
        except (OSError, subprocess.TimeoutExpired) as e:
            _fail(str(e))
        found = str(venv / "bin" / "python")
    _cached.append(found)
    return found

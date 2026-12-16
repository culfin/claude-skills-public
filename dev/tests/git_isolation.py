"""Run git in tests without the machine's global or system config.

A global config can carry hooks (the dev push guard refuses a work branch pushed to `main`), `push.default`,
aliases or a missing identity, and so decide whether a test passes. `isolate()` points GIT_CONFIG_GLOBAL at an
own file and sets GIT_CONFIG_NOSYSTEM; every git a test starts inherits both. The file holds what the tests may
rely on: a test identity and `init.defaultBranch = main` (fixtures run `git init` without `-b`; Apple's git sets
it in its system config, other gits default to `master`). A test that needs its own config still sets these
variables for its subprocess (dev/hooks/test_push_guard.py).
"""
import os
import shutil
import tempfile
from pathlib import Path

CONFIG = "[user]\n\tname = Test\n\temail = test@example.invalid\n[init]\n\tdefaultBranch = main\n"


def isolate():
    """Set the variables for this process and its children; returns a function that undoes it."""
    before = {k: os.environ.get(k) for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}
    base = Path(tempfile.mkdtemp(prefix="git-isolation-"))
    (base / "gitconfig").write_text(CONFIG)
    os.environ["GIT_CONFIG_GLOBAL"] = str(base / "gitconfig")
    os.environ["GIT_CONFIG_NOSYSTEM"] = "1"

    def undo():
        for k, v in before.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(base, ignore_errors=True)
    return undo

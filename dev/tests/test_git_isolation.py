"""The suite runs git with its own empty global config and no system config.

Origin 2026-12-16: once the dev push guard was registered in the global git config, 18 tests failed whose
fixtures push a work branch to `main` of a throwaway remote. A machine's global config (hooks, `push.default`,
identity, aliases) must not decide whether the suite passes.
"""
import os
import subprocess
from pathlib import Path


def test_git_sees_only_the_suites_own_global_config():
    path = os.environ.get("GIT_CONFIG_GLOBAL", "")
    assert path and Path(path).resolve() != (Path.home() / ".gitconfig").resolve(), path
    assert os.environ.get("GIT_CONFIG_NOSYSTEM") == "1"
    r = subprocess.run(["git", "config", "--show-origin", "--list"], capture_output=True, text=True,
                       cwd=Path(path).parent)
    origins = {line.split("\t", 1)[0] for line in r.stdout.splitlines()}
    assert origins <= {f"file:{path}"}, r.stdout


def test_no_pre_push_hook_reaches_the_suite():
    r = subprocess.run(["git", "config", "--get-regexp", r"^hook\."], capture_output=True, text=True,
                       cwd=Path(os.environ["GIT_CONFIG_GLOBAL"]).parent)
    assert r.stdout == "", r.stdout

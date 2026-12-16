# Every pytest run of this repository (also one file, also an xdist worker) runs git without the machine's
# global or system config: dev/tests/git_isolation.py. pytest.ini makes this the rootdir, so it always loads.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "dev" / "tests"))
import git_isolation  # noqa: E402

_undo = git_isolation.isolate()


def pytest_unconfigure(config):
    _undo()

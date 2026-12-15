"""Git paths read by the failure log: exact bytes, only git's final line break removed."""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


class CommonDirWithEdgeWhiteSpace(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        (self.base / "meta").mkdir()              # the neighbour a strip() would land on

    def tearDown(self):
        self.tmp.cleanup()

    def repo(self, meta):
        top = self.base / f"top-{len(list(self.base.iterdir()))}"
        subprocess.run(["git", "init", "-q", f"--separate-git-dir={self.base / meta}", str(top)], check=True)
        return top

    def test_failure_log_finds_the_exact_common_dir(self):
        failures = load("codex_failures_paths", "codex-failures.py")
        for meta in ("meta ", " meta", "meta\t"):
            with self.subTest(repr(meta)):
                top = self.repo(meta)
                self.assertEqual(failures.common_dir(str(top)), str(self.base / meta))

    def test_failure_log_refuses_a_common_dir_with_a_line_break(self):
        failures = load("codex_failures_cr", "codex-failures.py")
        for meta in ("me\nta", "me\rta"):        # git trims a line break only at the end of its gitdir line
            with self.subTest(repr(meta)):
                top = self.repo(meta)
                self.assertIsNone(failures.common_dir(str(top)))

    def test_build_chain_records_its_failure_for_the_exact_common_dir(self):
        chain = load("build_chain_paths", "build-chain.py")
        top = self.repo("meta ")
        seen = []
        real_run = subprocess.run

        def run(cmd, *a, **k):
            if any(str(x).endswith("codex-failures.py") for x in cmd):
                seen.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return real_run(cmd, *a, **k)
        chain.subprocess.run = run
        old = os.getcwd()
        try:
            os.chdir(top)
            chain.record_failure("codex-hang - test")
        finally:
            os.chdir(old)
            chain.subprocess.run = real_run
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][seen[0].index("--repo") + 1], str(self.base / "meta "))


if __name__ == "__main__":
    unittest.main()

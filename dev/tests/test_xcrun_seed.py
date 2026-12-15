"""Exercise the shared lookup cache with the macOS xcrun shims."""

import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "xcrun-seed.sh"
TOOLS = ("/usr/bin/git", "/usr/bin/python3", "/usr/bin/make")


@unittest.skipUnless(sys.platform == "darwin" and os.path.exists("/usr/bin/xcrun"), "macOS xcrun")
class XcrunSeedTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = base / "home"
        self.cache = base / "cache"
        self.seed = self.cache / "dev-codex" / "xcrun-db"

    def run_seed(self):
        p = subprocess.run([str(SCRIPT), str(self.home)], capture_output=True, text=True,
                           env=dict(os.environ, XDG_CACHE_HOME=str(self.cache)), timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def build_seed(self):
        self.seed.parent.mkdir(parents=True)
        for tool in TOOLS:
            subprocess.run([tool, "--version"], env=dict(os.environ, xcrun_db=str(self.seed)),
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        self.assert_complete(self.seed)

    def assert_complete(self, path):
        data = path.read_bytes()
        for tool in TOOLS:
            self.assertRegex(data, re.escape(tool.encode()) + rb"(?![\w.-])")

    def assert_published(self):
        self.assertEqual(self.run_seed(), f"{self.seed}\n")
        self.assert_complete(self.seed)

    def test_fresh_seed_is_kept(self):
        self.build_seed()
        before = self.seed.stat()
        self.assert_published()
        after = self.seed.stat()
        self.assertEqual((after.st_mtime_ns, after.st_ino), (before.st_mtime_ns, before.st_ino))

    def test_stale_seed_is_atomically_renewed(self):
        self.build_seed()
        old = time.time() - 3 * 86400
        os.utime(self.seed, (old, old))
        with self.seed.open("rb") as previous:
            self.assert_published()
            self.assertNotEqual(self.seed.stat().st_ino, os.fstat(previous.fileno()).st_ino)
        self.assertGreater(self.seed.stat().st_mtime, time.time() - 600)

    def test_missing_seed_is_built(self):
        self.assert_published()
        self.assertEqual(self.seed.parent.stat().st_mode & 0o777, 0o700)

    def test_four_concurrent_runs_publish_complete_seeds(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            runs = [pool.submit(self.assert_published) for _ in range(4)]
            for run in runs:
                run.result()
        self.assertEqual(list(self.seed.parent.iterdir()), [self.seed])

    def test_unwritable_cache_produces_no_seed(self):
        self.cache.touch()
        self.assertEqual(self.run_seed(), "")

    def test_a_refresh_removes_temp_dirs_a_killed_run_left(self):
        self.seed.parent.mkdir(parents=True)
        old, new = self.seed.parent / "xcrun-AAAAAA", self.seed.parent / "xcrun-BBBBBB"
        for d in (old, new):
            d.mkdir()
            (d / "xcrun-db").write_text("partial\n")
        past = time.time() - 3 * 86400
        os.utime(old, (past, past))
        self.assert_published()
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())       # may belong to a run that is still building


if __name__ == "__main__":
    unittest.main()

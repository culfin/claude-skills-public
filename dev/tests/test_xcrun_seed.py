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

    # Stand-in shims (DEV_XCRUN_SHIMS): each writes its entry the way xcrun does, unless told not to.
    SHIM = """#!/bin/sh
case "${SHIM_BROKEN:-}" in
  "${0##*/}") exit 0 ;;                       # exits 0 without writing the cache
  "hang-${0##*/}") exec sleep 30 ;;
  "alone") printf '/usr/bin/%s\\n' "${0##*/}" > "$xcrun_db"; exit 0 ;;   # drops the earlier entries
esac
{ [ -f "$xcrun_db" ] && cat "$xcrun_db"; printf '/usr/bin/%s\\n' "${0##*/}"; } > "$xcrun_db.new"
mv -f "$xcrun_db.new" "$xcrun_db"
"""

    def run_shims(self, broken):
        shims = self.home / "shims"
        shims.mkdir(parents=True)
        for tool in TOOLS:
            (shims / Path(tool).name).write_text(self.SHIM)
            (shims / Path(tool).name).chmod(0o755)
        t0 = time.monotonic()
        p = subprocess.run([str(SCRIPT), str(self.home)], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, XDG_CACHE_HOME=str(self.cache), DEV_XCRUN_SHIMS=str(shims),
                                    DEV_XCRUN_TIMEOUT_SEC="1", SHIM_BROKEN=broken))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout, time.monotonic() - t0

    def test_the_stand_in_shims_publish_a_complete_seed(self):
        out, _ = self.run_shims("")
        self.assertEqual(out, f"{self.seed}\n")
        self.assert_complete(self.seed)

    def test_a_lookup_that_writes_no_entry_publishes_nothing(self):
        # A shim can exit 0 although it could not write its cache (a full disk).
        out, _ = self.run_shims("make")
        self.assertEqual(out, "")
        self.assertEqual(list(self.seed.parent.iterdir()), [])

    def test_a_lookup_that_drops_earlier_entries_publishes_nothing(self):
        out, _ = self.run_shims("alone")
        self.assertEqual(out, "")
        self.assertEqual(list(self.seed.parent.iterdir()), [])

    def test_a_failed_lookup_keeps_the_old_seed(self):
        self.build_seed()
        before = self.seed.read_bytes()
        old = time.time() - 3 * 86400
        os.utime(self.seed, (old, old))
        out, _ = self.run_shims("python3")
        self.assertEqual(out, f"{self.seed}\n")            # a stale complete seed beats none
        self.assertEqual(self.seed.read_bytes(), before)

    def test_a_hanging_lookup_is_cut_off(self):
        out, secs = self.run_shims("hang-python3")
        self.assertEqual(out, "")
        self.assertLess(secs, 15)                            # 1 s bound per lookup, not the shim's 30 s
        self.assertEqual(list(self.seed.parent.iterdir()), [])


if __name__ == "__main__":
    unittest.main()

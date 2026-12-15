"""Shell scripts survive an edit of their own file while they run.

bash reads a script while it runs, a piece at a time, and seeks back to where it stopped. A file
rewritten in place (an editor, Codex, `git apply`) moves that position: the rest of the run executes
torn lines (v4.95.0: a /dev run that changed /dev crashed its own build script with a syntax error).
Every script therefore keeps its body in `main() { ... }` and ends with `main "$@"; exit $?` on one
line: bash parses the whole function before it runs it, and the last line ends the run before bash
reads the file again. The behaviour is tested here for ci-watch.sh and in test_codex_build.py and
test_codex_review.py for the build and review scripts; the guard below holds every entry script to it.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEV = REPO / "dev"
LAST = 'main "$@"; exit $?'


def entry_scripts():
    """Every tracked shell script that is run, not sourced; benchmark case code is test data."""
    out = subprocess.run(["git", "-C", str(REPO), "ls-files", "*.sh"], capture_output=True, text=True,
                         check=True).stdout.split()
    return sorted(REPO / p for p in out if not re.match(r"benchmarks/[^/]+/cases/", p))


def rewrite_in_place(path):
    """What an editor does: the same file (inode) gets new contents, here one line more in front."""
    text = Path(path).read_text()
    with open(path, "w") as fh:
        fh.write("# changed while it ran\n" + text)


class SelfEditGuard(unittest.TestCase):
    def test_every_entry_script_runs_its_body_from_one_parsed_main(self):
        scripts = entry_scripts()
        self.assertTrue(any(p.name == "codex-build.sh" for p in scripts), scripts)
        for path in scripts:
            with self.subTest(script=str(path.relative_to(REPO))):
                lines = path.read_text().rstrip("\n").split("\n")
                self.assertEqual(lines[-1], LAST, "last line")
                self.assertEqual(lines[-2], "}", "the line before closes main")
                head = [l for l in lines if l.strip() and not l.lstrip().startswith("#")]
                self.assertEqual(head[0], "main() {", "first command defines main")
                self.assertEqual(lines.count("main() {"), 1)
                ok = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
                self.assertEqual(ok.returncode, 0, ok.stderr)


class CiWatchSelfEdit(unittest.TestCase):
    def test_ci_watch_survives_an_edit_of_its_own_file(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t).resolve()
            script = base / "scripts" / "ci-watch.sh"
            script.parent.mkdir()
            shutil.copy(DEV / "scripts" / "ci-watch.sh", script)
            bindir = base / "bin"
            bindir.mkdir()
            calls = base / "calls"
            gh = bindir / "gh"
            # First query: the script is edited while it waits, no run yet. Later: one green run.
            gh.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "c = os.environ['GH_CALLS']\n"
                "n = int(open(c).read()) if os.path.exists(c) else 0\n"
                "open(c, 'w').write(str(n + 1))\n"
                "if n == 0:\n"
                "    p = os.environ['SELF']; t = open(p).read()\n"
                "    open(p, 'w').write('# changed while it ran\\n' + t)\n"
                "    print('[]')\n"
                "else:\n"
                "    print('[{\"databaseId\": 7, \"status\": \"completed\", \"conclusion\": \"success\", \"name\": \"ci\"}]')\n")
            gh.chmod(0o755)
            status = base / "status"
            env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", GH_CALLS=str(calls), SELF=str(script),
                       DEV_CI_INTERVAL="0.2", DEV_CI_SETTLE="0", DEV_CI_NONE_AFTER="60", DEV_CI_MAX="60",
                       DEV_CI_BRANCH="", LC_ALL="C")
            p = subprocess.run(["bash", str(script), "a" * 40, str(status)], cwd=base, capture_output=True,
                               text=True, env=env, timeout=60)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(p.stderr, "")
            self.assertEqual(status.read_text(), "green 7\n")


if __name__ == "__main__":
    unittest.main()

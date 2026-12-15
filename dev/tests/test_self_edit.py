"""Shell scripts survive an edit of their own file while they run.

bash reads a script while it runs, a piece at a time, and seeks back to where it stopped. A file
rewritten in place (an editor, Codex) moves that position: the rest of the run executes
torn lines (v4.95.0: a /dev run that changed /dev crashed its own build script with a syntax error).
Every script therefore keeps its body in `main() { ... }` and ends with `main "$@"; exit $?` on one
line: bash parses the whole function before it runs it, and the last line ends the run before bash
reads the file again. The ci-watch.sh test edits the running file during git rev-parse, before the
polling loop, and repeats the scenario on the same script without its wrapper as a negative control.
test_codex_build.py and test_codex_review.py cover the build and review scripts. The Bash guard
parses each entry script without running it to check that it defines only main before the final invocation.
"""
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEV = REPO / "dev"
LAST = 'main "$@"; exit $?'
EDIT = b"# changed while it ran\n"


def entry_scripts():
    """Every tracked shell script that is run, not sourced; benchmark case code is test data."""
    out = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "*.sh"],
                         capture_output=True, check=True).stdout
    return sorted(REPO / p for p in os.fsdecode(out).split("\0")
                  if p and not re.match(r"benchmarks/[^/]+/cases/", p))


class SelfEditGuard(unittest.TestCase):
    def assert_entry_script(self, path):
        lines = path.read_bytes().removesuffix(b"\n").split(b"\n")
        self.assertEqual(lines[-1], LAST.encode(), "last line")
        self.assertEqual(lines[-2:-1], [b"}"], "top-level structure")
        main_start = next(i for i, line in enumerate(lines)
                          if line.strip(b" \t") and not line.lstrip(b" \t").startswith(b"#"))
        self.assertEqual(lines[main_start], b"main() {", "top-level structure")

        body = b"\n".join(lines[main_start + 1:-2]) + b"\n"
        body_syntax = subprocess.run(["bash", "-n"], input=body, capture_output=True,
                                     timeout=30)
        self.assertEqual(body_syntax.returncode, 0,
                         f"top-level structure: {body_syntax.stderr.decode(errors='replace')}")
        syntax = subprocess.run(["bash", "-n", str(path)], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=30)
        self.assertEqual(syntax.returncode, 0, syntax.stderr.decode(errors="replace"))

    def test_every_entry_script_runs_its_body_from_one_parsed_main(self):
        scripts = entry_scripts()
        self.assertTrue(any(p.name == "codex-build.sh" for p in scripts), scripts)
        for path in scripts:
            with self.subTest(script=str(path.relative_to(REPO))):
                self.assert_entry_script(path)

    def test_guard_rejects_top_level_commands_and_extra_functions(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "script.sh"
            marker = Path(t) / "marker"
            good = "main() {\n:\n}\n"
            samples = {
                "command before helper": "main() {\necho main; }\nsleep 60\nhelper() {\necho h\n}\n",
                "conditional command": good + f"if true; then touch {shlex.quote(str(marker))}; fi\n",
                "nbsp comment": f"\u00a0# setup; touch {shlex.quote(str(marker))}\n" + good,
                "redirected group": good + f"{{ sleep 60; touch {shlex.quote(str(marker))}; }} >/dev/null 2>&1\n",
                "extra function": good + "helper() {\n:\n}\n",
                "loop": good + "while :; do break; done\n",
                "trap off": good + "trap - DEBUG\nsleep 0\n",
                "grouped main": f"{{ main() {{ :; }}; }} > {shlex.quote(str(marker))}\n",
                "trailing helper": "main() {\n:\n}\nsleep 1\nx() {\n:\n}\n",
            }
            path.write_bytes((good + LAST + "\n").encode("utf-8"))
            self.assert_entry_script(path)
            for name, body in samples.items():
                with self.subTest(sample=name):
                    path.write_bytes((body + LAST + "\n").encode("utf-8"))
                    with self.assertRaises(AssertionError) as error:
                        self.assert_entry_script(path)
                    expected_error = "top-level structure" if name == "nbsp comment" else "top-level structure|last line"
                    self.assertRegex(str(error.exception), expected_error)
                    self.assertFalse(marker.exists())


@unittest.skipUnless(shutil.which("jq"), "ci-watch.sh needs jq")
class CiWatchSelfEdit(unittest.TestCase):
    def run_ci_watch_during_edit(self, source: bytes):
        real_git = shutil.which("git")
        self.assertIsNotNone(real_git)
        with tempfile.TemporaryDirectory() as t:
            base = Path(t).resolve()
            script = base / "scripts" / "ci-watch.sh"
            script.parent.mkdir()
            script.write_bytes(source)
            bindir = base / "bin"
            bindir.mkdir()
            git = bindir / "git"
            git.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "from pathlib import Path\n"
                "calls = Path(os.environ['GIT_CALLS'])\n"
                "if not calls.exists():\n"
                "    calls.touch()\n"
                "    script = Path(os.environ['SELF'])\n"
                f"    script.write_bytes({EDIT!r} + script.read_bytes())\n"
                "os.execv(os.environ['REAL_GIT'], [os.environ['REAL_GIT'], *sys.argv[1:]])\n")
            git.chmod(0o755)
            gh = bindir / "gh"
            # First query finds no run yet. Later queries find one green run.
            gh.write_text(
                "#!/usr/bin/env python3\n"
                "import os\n"
                "c = os.environ['GH_CALLS']\n"
                "n = int(open(c).read()) if os.path.exists(c) else 0\n"
                "open(c, 'w').write(str(n + 1))\n"
                "if n == 0:\n"
                "    print('[]')\n"
                "else:\n"
                "    print('[{\"databaseId\": 7, \"status\": \"completed\", \"conclusion\": \"success\", \"name\": \"ci\"}]')\n")
            gh.chmod(0o755)
            status = base / "status"
            env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", GH_CALLS=str(base / "gh-calls"),
                       GIT_CALLS=str(base / "git-calls"), SELF=str(script), REAL_GIT=real_git,
                       DEV_CI_INTERVAL="0.2", DEV_CI_SETTLE="0", DEV_CI_NONE_AFTER="60", DEV_CI_MAX="60",
                       DEV_CI_BRANCH="", LC_ALL="C")
            p = subprocess.run(["bash", str(script), "a" * 40, str(status)], cwd=base, capture_output=True,
                               text=True, env=env, timeout=60)
            self.assertTrue(script.read_bytes().startswith(EDIT))
            return p, status.read_text() if status.exists() else None

    def test_ci_watch_survives_an_edit_of_its_own_file(self):
        result, status = self.run_ci_watch_during_edit((DEV / "scripts" / "ci-watch.sh").read_bytes())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(status, "green 7\n")

    def test_unwrapped_ci_watch_breaks_when_edited(self):
        # Negative control: the same script without its main wrapper (the code before v4.96.0).
        lines = (DEV / "scripts" / "ci-watch.sh").read_bytes().rstrip(b"\n").split(b"\n")
        self.assertEqual(lines[-2:], [b"}", LAST.encode()])
        unwrapped = [l for l in lines[:-2] if l != b"main() {"]
        self.assertEqual(len(unwrapped), len(lines) - 3)
        result, status = self.run_ci_watch_during_edit(b"\n".join(unwrapped) + b"\n")
        self.assertNotEqual((status, result.stderr), ("green 7\n", ""))


if __name__ == "__main__":
    unittest.main()

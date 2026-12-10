"""$DEV_DESIGN_DIR and $DEV_STACK_DIR unset or empty mean their defaults under $HOME.

An OpenBot task had DEV_DESIGN_DIR empty: `$DEV_DESIGN_DIR/emil/...` became `/emil/...` and the design
pass reported impeccable, emil and taste as skipped."""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

DEV = pathlib.Path(__file__).resolve().parent.parent
TESTS = DEV / "tests"
DEFAULTS = {"DEV_DESIGN_DIR": "~/.claude/dev-design", "DEV_STACK_DIR": "~/.claude/dev-stack"}


class SourceDirDefaults(unittest.TestCase):
    def test_the_index_tests_find_the_sources_with_an_empty_or_unset_variable(self):
        for module, var, attr in (("test_design_index", "DEV_DESIGN_DIR", "VENDOR"),
                                  ("test_stack_index", "DEV_STACK_DIR", "CHECKOUTS")):
            with tempfile.TemporaryDirectory() as home:
                want = os.path.join(home, DEFAULTS[var].removeprefix("~/"))
                for value in ("", None):
                    env = {k: v for k, v in os.environ.items() if k != var}
                    env["HOME"] = home
                    if value is not None:
                        env[var] = value
                    probe = ("import sys, types; sys.modules.setdefault('pytest', types.ModuleType('pytest')); "
                             f"import {module} as m; print(m.{attr})")   # pytest is only used inside the tests
                    out = subprocess.run([sys.executable, "-c", probe],
                                         cwd=TESTS, env=env, capture_output=True, text=True)
                    self.assertEqual(out.returncode, 0, out.stderr)
                    self.assertEqual(out.stdout.strip(), want, (module, value))

    def test_scripts_read_the_variables_only_with_their_default(self):
        bare = re.compile(r"\$\{?(DEV_DESIGN_DIR|DEV_STACK_DIR)(?!:-|[A-Za-z_])")   # `${VAR-x}` keeps an empty value
        for f in sorted((DEV / "scripts").iterdir()) + sorted((DEV / "hooks").iterdir()) + [TESTS / "check-setup.sh"]:
            if f.suffix not in (".sh", ".py") or not f.is_file():
                continue
            defaulted = set()
            for n, line in enumerate(f.read_text().splitlines(), 1):
                if f.suffix == ".py":
                    self.assertNotRegex(line, r"(environ(\.get)?|getenv)\(\s*['\"]DEV_(DESIGN|STACK)_DIR['\"]\s*,",
                                        f"{f.name}:{n}: use `os.environ.get(VAR) or default` (empty = default)")
                    continue
                code = line.split("#", 1)[0]
                m = re.match(r'\s*(DEV_DESIGN_DIR|DEV_STACK_DIR)="\$\{\1:-\$HOME/', code)
                if m:
                    defaulted.add(m.group(1))
                    continue
                for use in bare.finditer(code):
                    self.assertIn(use.group(1), defaulted, f"{f.name}:{n}: ${use.group(1)} read without its default")


if __name__ == "__main__":
    unittest.main()

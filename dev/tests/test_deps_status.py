"""deps-status.py: one read-only line on alerts and overdue updates; what it could not read is said, never "none"."""
import datetime
import importlib.util
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deps-status.py"
spec = importlib.util.spec_from_file_location("deps_status", SCRIPT)
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)
NOW = datetime.datetime(2026, 12, 12, 12, tzinfo=datetime.timezone.utc)


def alert(severity):
    return {"security_advisory": {"severity": severity}}


def pr(n, days):
    return {"number": n, "createdAt": (NOW - datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")}


class DepsStatusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".github").mkdir()
        (self.root / ".github" / "dependabot.yml").write_text("version: 2\n")
        self.calls = []

    def line(self, alerts=(), prs=(), days=None, installed=True, repo="o/r", top=None):
        """The printed line; a str instead of a list is gh's error text, an exception is raised."""
        def run(cmd, **kw):
            self.calls.append(cmd)
            if cmd[0] == "git":
                return subprocess.CompletedProcess(cmd, 0, f"{top or self.root}\n", "")
            answer = repo if cmd[1] == "repo" else alerts if cmd[1] == "api" else prs
            if isinstance(answer, BaseException):
                raise answer
            if cmd[1] == "repo" and "/" in answer:
                return subprocess.CompletedProcess(cmd, 0, answer + "\n", "")
            if isinstance(answer, dict):  # {"raw": …}: gh's output as it is
                return subprocess.CompletedProcess(cmd, 0, answer["raw"], "")
            if isinstance(answer, str):
                return subprocess.CompletedProcess(cmd, 1, "", answer)
            pages = [list(answer)] if cmd[1] == "api" else list(answer)
            return subprocess.CompletedProcess(cmd, 0, json.dumps(pages), "")
        out = io.StringIO()
        with redirect_stdout(out):
            code = ds.main(["--root", str(self.root)] + (["--days", str(days)] if days is not None else []),
                           run=run, now=NOW, installed=lambda: installed)
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().count("\n"), 1)
        return out.getvalue().strip()

    def test_counts_alerts_by_severity_and_names_overdue_prs(self):
        self.assertEqual(self.line([alert("high"), alert("critical"), alert("high"), alert("low")],
                                   [pr(12, 48), pr(15, 31), pr(20, 30), pr(21, 2)]),
                         "Dependencies: alerts: 1 critical, 2 high, 1 low — details: /deps check; "
                         "updates: 4 PRs open, 2 older than 30 days (#12 48d, #15 31d) — /deps")

    def test_nothing_open(self):
        self.assertEqual(self.line(), "Dependencies: alerts: none open; updates: no Dependabot PR open")
        self.assertEqual(self.line([], [pr(3, 4)]),
                         "Dependencies: alerts: none open; updates: 1 PR open, none older than 30 days")

    def test_what_is_not_readable_is_never_none(self):
        for err, why in (("Dependabot alerts are disabled for this repository. (HTTP 403)", "alerts are off in this repo"),
                         ("You are not authorized to perform this operation. (HTTP 403)", "no access to the alerts"),
                         ("gh: Not Found (HTTP 404)", "no access to the alerts"),
                         ("something odd\nsecond line", "something odd"),
                         (subprocess.TimeoutExpired("gh", 20), "GitHub did not answer in time")):
            out = self.line(err, [pr(12, 48)])
            self.assertIn(f"alerts: not checked: {why}", out)
            self.assertNotIn("none open", out)
            self.assertIn("#12 48d", out)  # the other half still reports
        out = self.line([alert("high")], "HTTP 502")
        self.assertIn("alerts: 1 high", out)
        self.assertIn("updates: not checked: HTTP 502", out)

    def test_an_answer_in_another_shape_is_never_none(self):
        for raw in ("{}", "null", "[{}]", "[null]", "", "42"):
            out = self.line({"raw": raw}, {"raw": raw})
            self.assertEqual(out.count("not checked: GitHub's answer is not readable"), 2, (raw, out))
        for bad in (UnicodeDecodeError("utf-8", b"x", 0, 1, "bad"), PermissionError(13, "denied")):
            self.assertIn("Dependencies: not checked: ", self.line(repo=bad))

    def test_a_capped_list_is_never_complete(self):
        self.assertIn("updates: not checked: 500 or more update PRs open", self.line([], [pr(n, 1) for n in range(500)]))

    def test_without_dependabot_config_no_prs_proves_nothing(self):
        (self.root / ".github" / "dependabot.yml").unlink()
        self.assertIn("updates: not checked: no .github/dependabot.yml", self.line())
        self.assertIn("1 PR open", self.line([], [pr(3, 4)]))  # security updates come without one
        (self.root / ".github" / "dependabot.yaml").write_text("version: 2\n")
        sub = self.root / "app"
        sub.mkdir()
        top, self.root = self.root, sub  # ROADMAP.md below the git top level
        self.assertIn("no Dependabot PR open", self.line(top=top))

    def test_missing_deps_gh_or_repo_is_one_reason(self):
        self.assertEqual(self.line(installed=False), "Dependencies: not checked: the /deps skill is not installed")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.line(repo=FileNotFoundError("gh")), "Dependencies: not checked: gh is not installed")
        self.assertEqual(self.line(repo="none of the git remotes configured for this repository point to a known GitHub host"),
                         "Dependencies: not checked: no GitHub repo here")
        self.assertEqual(self.line(repo="To get started with GitHub CLI, please run:  gh auth login"),
                         "Dependencies: not checked: gh is not signed in")

    def test_the_project_sets_when_an_update_is_overdue(self):
        road = self.root / "ROADMAP.md"
        road.write_text("---\ndefaults:\n  deps-overdue-days: 14   # project rule\n---\n# R\n")
        self.assertIn("1 older than 14 days (#7 15d)", self.line([], [pr(7, 15), pr(8, 14)]))
        self.assertIn("none older than 60 days", self.line([], [pr(7, 15)], days=60))
        road.write_text("---\ndefaults:\n  deps-overdue-days: 0\n---\n# R\n")
        self.assertIn("1 older than 0 days (#7 1d)", self.line([], [pr(7, 1)]))
        self.assertIn("1 older than 0 days", self.line([], [pr(7, 1)], days=0))
        road.write_text("---\ndefaults:\n  x: 1\n---\ndeps-overdue-days: 1\n")  # only the frontmatter counts
        self.assertIn("none older than 30 days", self.line([], [pr(7, 15)]))

    def test_a_part_of_a_day_counts(self):
        self.assertIn("1 older than 30 days (#7 30d)", self.line([], [pr(7, 30.9)]))

    def test_a_long_list_is_cut(self):
        self.assertIn("5 older than 30 days (#5 95d, #4 94d, #3 93d, +2)",
                      self.line([], [pr(n, 90 + n) for n in range(1, 6)]))

    def test_read_only(self):
        self.line([alert("high")], [pr(1, 50)])
        for cmd in self.calls:
            self.assertFalse({"-X", "--method", "-f", "-F", "merge", "push"} & set(cmd), cmd)


if __name__ == "__main__":
    unittest.main()

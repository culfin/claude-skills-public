"""codex-quota.py: the Sol (Codex) weekly quota from Codex's session logs, the build/review gate and the run log.

Session logs are fixtures in a temp dir (DEV_CODEX_SESSIONS); no test reads the real ~/.codex.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "codex-quota.py"
WEEK = 10080
NOW = 1_800_000_000          # a fixed "now" (--now) so the reset arithmetic is exact


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def event(t, used, resets, reached=None, limit_id="codex", window=WEEK):
    return {"timestamp": iso(t), "type": "event_msg", "payload": {
        "type": "token_count", "info": None,
        "rate_limits": {"limit_id": limit_id, "primary": {"used_percent": used, "window_minutes": window,
                                                          "resets_at": resets},
                        "secondary": None, "plan_type": "prolite", "rate_limit_reached_type": reached}}}


def two(t, short_used, short_resets, week_used, week_resets, reached=None):
    """Codex's real shape: primary = the 5-hour window, secondary = the weekly one."""
    e = event(t, short_used, short_resets, reached=reached, window=300)
    e["payload"]["rate_limits"]["secondary"] = {"used_percent": week_used, "window_minutes": WEEK,
                                                "resets_at": week_resets}
    return e


class CodexQuotaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.sessions = t / "sessions"
        self.state = t / "state"
        self.cfg = t / "codex.json"
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(t / "home"),
                    "DEV_CODEX_SESSIONS": str(self.sessions), "DEV_CODEX_STATE": str(self.state),
                    "DEV_CODEX_CONFIG": str(self.cfg)}
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, *events, day="2027/01/15", mtime=None):
        self.n += 1
        d = self.sessions / day
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"rollout-{self.n:03d}.jsonl"
        lines = [json.dumps({"timestamp": iso(NOW - 999), "type": "session_meta", "payload": {}})]
        lines += [json.dumps(e) for e in events]
        f.write_text("\n".join(lines) + "\n")
        if mtime:
            os.utime(f, (mtime, mtime))
        return f

    def run_q(self, *args, env=None):
        e = dict(self.env, **(env or {}))
        return subprocess.run([sys.executable, str(SCRIPT), *args, "--now", str(NOW)] if args[0] != "usage" else
                              [sys.executable, str(SCRIPT), *args], env=e, capture_output=True, text=True,
                              timeout=60)

    def status(self, *extra, env=None):
        r = self.run_q("quota", "--json", "--no-log", *extra, env=env)
        return r.returncode, json.loads(r.stdout)

    # ---- reading the newest rate_limits event ----------------------------------------------------------------------

    def test_free_below_build_threshold(self):
        self.session(event(NOW - 600, 12.0, NOW + 4 * 86400))
        rc, s = self.status()
        self.assertEqual((rc, s["status"], s["weekly"]), (0, "free", 12.0))
        self.assertFalse(s["estimated"])
        self.assertEqual(s["plan"], "prolite")
        r = self.run_q("quota", "--no-log")
        self.assertTrue(r.stdout.startswith("free weekly 12%"), r.stdout)

    def test_newest_reading_wins_across_files_and_within_a_file(self):
        old = self.session(event(NOW - 9000, 50.0, NOW + 4 * 86400), mtime=NOW - 9000)
        self.session(event(NOW - 3000, 20.0, NOW + 4 * 86400), event(NOW - 2000, 30.0, NOW + 4 * 86400),
                     mtime=NOW - 2000)
        self.assertTrue(old.exists())
        self.assertEqual(self.status()[1]["weekly"], 30.0)

    def test_tight_between_70_and_85_allows_review_only(self):
        self.session(event(NOW - 60, 78.0, NOW + 3 * 86400))
        rc, s = self.status()
        self.assertEqual((rc, s["status"]), (1, "tight"))
        self.assertEqual(self.status("--for", "build")[0], 1)
        self.assertEqual(self.status("--for", "review")[0], 0)

    def test_exhausted_at_85_mid_week_blocks_review_too(self):
        self.session(event(NOW - 60, 90.0, NOW + 3 * 86400))
        rc, s = self.status()
        self.assertEqual((rc, s["status"]), (1, "exhausted"))
        self.assertEqual(self.status("--for", "review")[0], 1)
        self.assertIn("reserve", self.run_q("quota", "--no-log").stdout)

    def test_burn_in_last_24h_before_reset(self):
        self.session(event(NOW - 60, 90.0, NOW + 10 * 3600))
        rc, s = self.status()
        self.assertEqual((rc, s["status"]), (0, "burn"))
        self.assertEqual(self.status("--for", "build")[0], 0)
        self.assertEqual(self.status("--for", "review")[0], 0)

    def test_burn_stops_at_100_or_when_codex_reports_the_limit(self):
        self.session(event(NOW - 60, 100.0, NOW + 10 * 3600))
        self.assertEqual(self.status()[1]["status"], "exhausted")
        self.session(event(NOW - 30, 40.0, NOW + 3 * 86400, reached="primary"))
        self.assertEqual(self.status()[1]["status"], "exhausted")

    def test_a_full_5_hour_window_blocks_only_until_its_own_reset(self):
        # review High 2026-12-09: a 5-hour limit hit locked Codex out until the weekly reset
        self.session(two(NOW - 2 * 3600, 100.0, NOW - 3600, 30.0, NOW + 4 * 86400, reached="primary"))
        rc, s = self.status("--for", "build")
        self.assertEqual((rc, s["status"]), (0, "free"))
        self.session(two(NOW - 60, 100.0, NOW + 3600, 30.0, NOW + 4 * 86400, reached="primary"))
        rc, s = self.status("--for", "build")
        self.assertEqual((rc, s["status"]), (1, "exhausted"))

    def test_a_reading_without_a_weekly_window_is_unknown(self):
        self.session(event(NOW - 60, 95.0, NOW + 3600, window=300))
        rc, s = self.status("--for", "build")
        self.assertEqual((rc, s["status"]), (1, "unknown"))

    def test_exact_threshold_boundaries(self):
        for used, want in ((69.9, "free"), (70.0, "tight"), (84.9, "tight"), (85.0, "exhausted")):
            with self.subTest(used=used):
                self.session(event(NOW - 60 + self.n, used, NOW + 3 * 86400))
                self.assertEqual(self.status()[1]["status"], want)
        self.session(event(NOW - 1, 90.0, NOW + 24 * 3600))
        self.assertEqual(self.status()[1]["status"], "burn")
        self.session(event(NOW, 90.0, NOW + 24 * 3600 + 60))
        self.assertEqual(self.status()[1]["status"], "exhausted")

    def test_reset_since_reading_is_estimated_zero(self):
        # read at 60% a week ago; the window reset 2 days ago → 0%, estimated, next reset one window later
        self.session(event(NOW - 7 * 86400, 60.0, NOW - 2 * 86400))
        rc, s = self.status()
        self.assertEqual((rc, s["status"], s["weekly"]), (0, "free", 0.0))
        self.assertTrue(s["estimated"])
        self.assertEqual(s["resets_at"], NOW - 2 * 86400 + WEEK * 60)
        self.assertIn("estimated", self.run_q("quota", "--no-log").stdout)

    def test_unknown_without_reading_is_never_free(self):
        rc, s = self.status()
        self.assertEqual((rc, s["status"]), (1, "unknown"))
        self.assertEqual(self.status("--for", "build")[0], 1)
        # review is allowed: it is how a fresh reading gets written at all
        self.assertEqual(self.status("--for", "review")[0], 0)
        self.session(json.loads('{"timestamp": "x", "payload": {"rate_limits": {"primary": "bad"}}}'))
        (self.sessions / "2027/01/15" / "rollout-999.jsonl").write_text("{not json\n")
        self.assertEqual(self.status()[1]["status"], "unknown")

    def test_other_limit_ids_are_ignored(self):
        self.session(event(NOW - 60, 10.0, NOW + 3 * 86400), event(NOW - 30, 99.0, NOW + 3 * 86400,
                                                                     limit_id="other-model"))
        self.assertEqual(self.status()[1]["weekly"], 10.0)

    def test_archived_sessions_count(self):
        arch = Path(self.tmp.name) / "archived_sessions"
        arch.mkdir()
        (arch / "rollout-a.jsonl").write_text(json.dumps(event(NOW - 60, 33.0, NOW + 3 * 86400)) + "\n")
        self.assertEqual(self.status()[1]["weekly"], 33.0)

    # ---- thresholds: config file and environment -------------------------------------------------------------------

    def test_thresholds_from_config_and_env(self):
        self.session(event(NOW - 60, 60.0, NOW + 30 * 3600))
        self.assertEqual(self.status()[1]["status"], "free")
        self.cfg.write_text(json.dumps({"max_build": 50, "max_review": 80, "burn_hours": 12}))
        self.assertEqual(self.status()[1]["status"], "tight")
        self.assertEqual(self.status(env={"DEV_CODEX_MAX_REVIEW": "55"})[1]["status"], "exhausted")
        self.assertEqual(self.status(env={"DEV_CODEX_BURN_HOURS": "36"})[1]["status"], "burn")
        self.assertEqual(self.status(env={"DEV_CODEX_MAX_BUILD": "nonsense"})[1]["status"], "tight")

    def test_help_names_defaults(self):
        h = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True).stdout
        for s in ("free", "tight", "exhausted", "burn", "unknown", "70", "85", "24", "DEV_CODEX_MAX_BUILD",
                  "rate_limits", "usage --days"):
            self.assertIn(s, h)

    # ---- the run log --------------------------------------------------------------------------------------------------

    def test_quota_reading_is_logged_unless_no_log(self):
        self.session(event(NOW - 60, 12.0, NOW + 4 * 86400))
        self.run_q("quota", "--no-log")
        self.assertFalse((self.state / "quota.jsonl").exists())
        self.run_q("quota")
        (line,) = (self.state / "quota.jsonl").read_text().splitlines()
        self.assertEqual(json.loads(line)["weekly"], 12.0)

    def test_record_and_usage_report(self):
        self.session(event(time.time() - 60, 41.0, time.time() + 4 * 86400))
        for kind, result, rc in (("build", "done", 0), ("build", "fallback: codex exit 1", 3), ("review", "done", 0)):
            r = subprocess.run([sys.executable, str(SCRIPT), "record", "--repo", "/x/.git", "--kind", kind,
                                "--minutes", "4.5", "--exit", str(rc), "--result", result],
                               env=self.env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        lines = [json.loads(x) for x in (self.state / "usage.jsonl").read_text().splitlines()]
        self.assertEqual(len(lines), 3)
        for k in ("t", "iso", "repo", "kind", "minutes", "exit", "result", "quota"):
            self.assertIn(k, lines[0])
        self.assertEqual(lines[0]["quota"]["weekly"], 41.0)
        self.assertEqual(lines[1]["exit"], 3)
        r = self.run_q("usage", "--days", "7")
        self.assertEqual(r.returncode, 0)
        self.assertIn("build: 2 runs", r.stdout)
        self.assertIn("review: 1 runs", r.stdout)
        self.assertIn("week peak 41", r.stdout)
        j = json.loads(self.run_q("usage", "--days", "7", "--json").stdout)
        self.assertEqual(j["kinds"]["build"]["results"], {"done": 1, "fallback": 1})

    def test_record_never_fails_its_caller(self):
        self.state.parent.mkdir(exist_ok=True)
        self.state.write_text("a file, not a dir")
        r = subprocess.run([sys.executable, str(SCRIPT), "record", "--repo", "r", "--kind", "build",
                            "--minutes", "x", "--exit", "", "--result", "done"], env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_usage_empty(self):
        r = self.run_q("usage", "--days", "3")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "no runs in the last 3 days"))


if __name__ == "__main__":
    unittest.main()

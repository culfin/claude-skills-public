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


def event(t, used, resets, reached=None, limit_id="codex", window=WEEK, plan="prolite"):
    return {"timestamp": iso(t), "type": "event_msg", "payload": {
        "type": "token_count", "info": None,
        "rate_limits": {"limit_id": limit_id, "primary": {"used_percent": used, "window_minutes": window,
                                                          "resets_at": resets},
                        "secondary": None, "plan_type": plan, "rate_limit_reached_type": reached}}}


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

    def test_final_stage_in_last_12h_before_reset(self):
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
        self.session(event(NOW - 1, 90.0, NOW + 48 * 3600))
        self.assertEqual(self.status()[1]["status"], "burn")
        self.session(event(NOW, 90.0, NOW + 48 * 3600 + 60))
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
        self.session(event(NOW - 60, 60.0, NOW + 60 * 3600))
        self.assertEqual(self.status()[1]["status"], "free")
        self.cfg.write_text(json.dumps({"max_build": 50, "max_review": 80, "burn_hours": 12}))
        self.assertEqual(self.status()[1]["status"], "tight")
        self.assertEqual(self.status(env={"DEV_CODEX_MAX_REVIEW": "55"})[1]["status"], "exhausted")
        self.assertEqual(self.status(env={"DEV_CODEX_BURN_HOURS": "72"})[1]["status"], "burn")
        self.assertEqual(self.status(env={"DEV_CODEX_MAX_BUILD": "nonsense"})[1]["status"], "tight")

    def test_help_names_defaults(self):
        h = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True).stdout
        for s in ("free", "tight", "exhausted", "burn", "unknown", "70", "85", "48", "12", "95", "DEV_CODEX_MAX_BUILD",
                  "DEV_CODEX_BURN_MAX", "DEV_CODEX_FINAL_HOURS", "rate_limits", "usage --days", "burn-plan",
                  "nudge", "review", "none", "DEV_CODEX_NUDGE_MIN_LEFT", "DEV_CODEX_REVIEW_HOURS",
                  "DEV_CODEX_REVIEW_MIN_LEFT", "DEV_CODEX_PROJECTS_ROOT", "~/Projekte", "builder: claude"):
            self.assertIn(s, h)

    # ---- Codex reviews first (owner 2026-12-13): only on a plan in primary_plans (default pro) ----------------------

    def test_primary_needs_a_primary_plan(self):
        self.session(event(NOW - 60, 12.0, NOW + 4 * 86400, plan="pro"))
        self.assertEqual(self.status("--for", "primary")[0], 0)
        self.tearDown(); self.setUp()
        self.session(event(NOW - 60, 12.0, NOW + 4 * 86400, plan="prolite"))
        self.assertEqual(self.status("--for", "primary")[0], 1)
        self.assertEqual(self.status("--for", "review")[0], 0)

    def test_primary_follows_the_review_ceiling(self):
        self.session(event(NOW - 60, 78.0, NOW + 3 * 86400, plan="pro"))
        self.assertEqual(self.status("--for", "primary")[0], 0)          # tight: reviews still run
        self.tearDown(); self.setUp()
        self.session(event(NOW - 60, 90.0, NOW + 3 * 86400, plan="pro"))
        self.assertEqual(self.status("--for", "primary")[0], 1)          # exhausted

    def test_primary_is_never_allowed_without_a_reading(self):
        self.assertEqual(self.status("--for", "review")[0], 0)
        self.assertEqual(self.status("--for", "primary")[0], 1)

    def test_primary_plans_from_config_and_env(self):
        self.session(event(NOW - 60, 12.0, NOW + 4 * 86400, plan="prolite"))
        self.cfg.write_text(json.dumps({"primary_plans": ["prolite", "pro"]}))
        self.assertEqual(self.status("--for", "primary")[0], 0)
        self.assertEqual(self.status("--for", "primary", env={"DEV_CODEX_PRIMARY_PLANS": "pro"})[0], 1)
        self.assertEqual(self.status("--for", "primary", env={"DEV_CODEX_PRIMARY_PLANS": " prolite , pro "})[0], 0)
        self.assertTrue(self.status()[1]["primary"])

    def test_empty_primary_plans_env_turns_primary_off(self):
        # A set but empty variable is an empty list, not "unset" (review finding 2026-12-13).
        self.session(event(NOW - 60, 12.0, NOW + 4 * 86400, plan="pro"))
        for env in ("", " ", ","):
            with self.subTest(env=repr(env)):
                self.assertEqual(self.status("--for", "primary", env={"DEV_CODEX_PRIMARY_PLANS": env})[0], 1)

    def test_tight_primary_line_says_reviews_not_second_opinion_only(self):
        self.session(event(NOW - 60, 78.0, NOW + 72 * 3600, plan="pro"))
        self.assertEqual(self.status("--for", "primary")[0], 0)
        line = self.run_q("quota", "--no-log").stdout
        self.assertIn("no Codex builds", line)
        self.assertIn("Codex reviews first", line)
        self.assertNotIn("second opinion only", line)

    def test_json_and_line_name_primary(self):
        self.session(event(NOW - 60, 12.0, NOW + 4 * 86400, plan="pro"))
        self.assertTrue(self.status()[1]["primary"])
        self.assertIn("Codex reviews first", self.run_q("quota", "--no-log").stdout)
        h = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True).stdout
        for s in ("--for build|review|primary", "primary_plans", "DEV_CODEX_PRIMARY_PLANS"):
            self.assertIn(s, h)

    # ---- the sliding reserve (owner 2026-12-09): last 48 h up to 95%, last 12 h up to 100% ---------------------------

    def test_burn_stage_builds_and_reviews_up_to_95_in_the_last_48h(self):
        self.session(event(NOW - 60, 90.0, NOW + 30 * 3600))
        rc, s = self.status()
        self.assertEqual((rc, s["status"], s["stage"], s["cap"], s["left"]), (0, "burn", "burn", 95.0, 5.0))
        self.assertEqual(self.status("--for", "review")[0], 0)
        line = self.run_q("quota", "--no-log").stdout
        self.assertTrue(line.startswith("burn weekly 90%"), line)
        self.assertIn("stage burn", line)
        self.assertIn("5% left", line)

    def test_burn_stage_keeps_the_5_percent_image_reserve(self):
        for used in (95.0, 97.0, 99.9):
            with self.subTest(used=used):
                self.session(event(NOW - 60 + self.n, used, NOW + 30 * 3600))
                rc, s = self.status()
                self.assertEqual((rc, s["status"], s["stage"], s["left"]), (1, "exhausted", "burn", 0.0))
                self.assertEqual(self.status("--for", "review")[0], 1)
        line = self.run_q("quota", "--no-log").stdout
        self.assertIn("stage burn", line)
        self.assertIn("reserve", line)
        self.session(event(NOW, 94.9, NOW + 30 * 3600))
        self.assertEqual(self.status()[1]["status"], "burn")

    def test_mid_week_unchanged_more_than_48h_before_the_reset(self):
        for used, want in ((60.0, "free"), (80.0, "tight"), (90.0, "exhausted")):
            with self.subTest(used=used):
                self.session(event(NOW - 60 + self.n, used, NOW + 60 * 3600))
                rc, s = self.status()
                self.assertEqual((s["status"], s["stage"], s["cap"]), (want, "normal", 85.0))
                self.assertEqual(s["left"], max(0.0, round(85.0 - used, 1)))
        self.assertIn("stage normal", self.run_q("quota", "--no-log").stdout)

    def test_final_stage_burns_up_to_100_in_the_last_12h(self):
        self.session(event(NOW - 60, 97.0, NOW + 10 * 3600))
        rc, s = self.status()
        self.assertEqual((rc, s["status"], s["stage"], s["cap"], s["left"]), (0, "burn", "final", 100.0, 3.0))
        line = self.run_q("quota", "--no-log").stdout
        self.assertIn("stage final", line)
        self.assertIn("3% left", line)
        self.session(event(NOW, 100.0, NOW + 10 * 3600))
        self.assertEqual(self.status()[1]["status"], "exhausted")

    def test_stage_hour_boundaries(self):
        for hours, want in ((12 * 3600, "burn"), (12 * 3600 + 60, "exhausted")):
            with self.subTest(hours=hours):
                self.session(event(NOW - 60 + self.n, 97.0, NOW + hours))
                self.assertEqual(self.status()[1]["status"], want)

    def test_sliding_reserve_from_config_and_env(self):
        self.session(event(NOW - 60, 92.0, NOW + 30 * 3600))
        self.assertEqual(self.status()[1]["status"], "burn")
        self.cfg.write_text(json.dumps({"burn_max": 90}))
        self.assertEqual(self.status()[1]["status"], "exhausted")
        self.assertEqual(self.status(env={"DEV_CODEX_BURN_MAX": "93"})[1]["status"], "burn")
        self.assertEqual(self.status(env={"DEV_CODEX_FINAL_HOURS": "36"})[1]["stage"], "final")
        self.assertEqual(self.status(env={"DEV_CODEX_BURN_HOURS": "24"})[1]["stage"], "normal")
        self.assertEqual(self.status(env={"DEV_CODEX_FINAL_HOURS": "x"})[1]["stage"], "burn")

    def test_exhausted_has_nothing_left_and_the_line_leads_with_the_stage(self):
        self.session(two(NOW - 60, 100.0, NOW + 3600, 30.0, NOW + 30 * 3600, reached="primary"))
        s = self.status()[1]
        self.assertEqual((s["status"], s["left"]), ("exhausted", 0.0))
        line = self.run_q("quota", "--no-log").stdout
        self.assertLess(line.index("stage burn"), line.index("(read"))

    def test_cap_never_above_100(self):
        self.cfg.write_text(json.dumps({"burn_max": 120}))
        self.session(event(NOW - 60, 99.0, NOW + 30 * 3600))
        s = self.status()[1]
        self.assertEqual((s["status"], s["cap"], s["left"]), ("burn", 100.0, 1.0))

    def test_reset_exactly_one_window_ago_moves_a_full_window_on(self):
        self.session(event(NOW - WEEK * 60 - 60, 60.0, NOW - WEEK * 60))
        s = self.status()[1]
        self.assertEqual((s["resets_at"], s["hours_left"], s["stage"]), (NOW + WEEK * 60, 168.0, "normal"))

    # ---- burn-plan: what a routine should do with the rest of the week ---------------------------------------------

    def git(self, cwd, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *args],
                       cwd=cwd, check=True, capture_output=True)

    def project(self, name, open_n, done_n=1, builder=None, git=True):
        root = Path(self.tmp.name) / "projects"
        d = root / name
        d.mkdir(parents=True)
        front = "---\ndefaults:\n  flow: lean\n" + (f"  builder: {builder}\n" if builder else "") + "---\n"
        marks = ["x"] * done_n + ["~", "!"] + [" "] * open_n        # only `[ ]` is open for a build
        body = "".join((f"- [{m}] Phase {i + 1}: Thing {i + 1}" if i % 2 else f"- [{m}] Thing {i + 1} @type:ui")
                       + "\n  - [ ] a criterion, not a phase\n" for i, m in enumerate(marks))
        body += "\n```markdown\n- [ ] an example in a code fence\n```\n"
        (d / "ROADMAP.md").write_text(front + "# Roadmap\n\n" + body)
        if git:
            self.git(d, "init", "-q")
            self.git(d, "add", "ROADMAP.md")
            self.git(d, "commit", "-qm", "x")
        return d

    def plan(self, *extra, env=None):
        root = str(Path(self.tmp.name) / "projects")
        r = self.run_q("burn-plan", "--json", *extra, env=dict({"DEV_CODEX_PROJECTS_ROOT": root}, **(env or {})))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_burn_plan_nudges_with_candidates_sorted_by_open_items(self):
        a = self.project("alpha", 2)
        b = self.project("beta", 5)
        self.project("gamma", 3, builder="claude")
        self.project("delta", 0, done_n=3)
        self.project("eps", 4, git=False)
        c = self.project("zeta", 2, builder="codex")
        self.git(a, "worktree", "add", "-q", str(a.parent / "alpha-wt"), "-b", "wt")
        (a.parent / "alpha-link").symlink_to(a)                         # one repo, listed once
        self.session(event(NOW - 60, 80.0, NOW + 30 * 3600))
        p = self.plan()
        self.assertEqual((p["decision"], p["hours_left"], p["left"], p["stage"]), ("nudge", 30.0, 15.0, "burn"))
        self.assertEqual([(Path(x["path"]).name, x["open"]) for x in p["candidates"]],
                         [("beta", 5), ("alpha", 2), ("zeta", 2)])
        self.assertEqual(Path(p["candidates"][0]["path"]), b.resolve())
        self.assertTrue(c.exists())
        r = self.run_q("burn-plan", env={"DEV_CODEX_PROJECTS_ROOT": str(a.parent)})
        lines = r.stdout.splitlines()
        self.assertTrue(lines[0].startswith("nudge "), r.stdout)
        for k in ("hours_left=30", "left=15", "stage=burn", "weekly=80"):
            self.assertIn(k, lines[0])
        self.assertEqual(lines[1].split()[:2], ["candidate", "5"])

    def test_burn_plan_none_on_an_estimated_reading(self):
        # review Medium: a reading from before the last reset guesses 0% used; never nudge on a guess
        self.session(event(NOW - 6 * 86400, 60.0, NOW - 5 * 86400 - 30 * 3600))   # next reset in 18 h
        p = self.plan()
        self.assertTrue(p["estimated"])
        self.assertEqual((p["status"], p["decision"]), ("burn", "none"))
        self.assertIn("read_at", p)

    def test_burn_plan_decides_on_unrounded_values(self):
        self.session(event(NOW - 60, 85.04, NOW + 30 * 3600))        # 9.96% left, shown as 10
        self.assertEqual(self.plan()["decision"], "none")
        self.session(event(NOW - 30, 90.0, NOW + int(3.96 * 3600)))  # 3.96 h, shown as 4.0
        self.assertEqual(self.plan()["decision"], "review")

    def test_burn_plan_root_flag_and_config(self):
        self.project("alpha", 1)
        self.session(event(NOW - 60, 50.0, NOW + 30 * 3600))
        root = str(Path(self.tmp.name) / "projects")
        self.assertEqual(len(self.plan("--root", root, env={"DEV_CODEX_PROJECTS_ROOT": "/nonexistent"})["candidates"]), 1)
        self.cfg.write_text(json.dumps({"projects_root": root}))
        r = self.run_q("burn-plan", "--json")
        self.assertEqual(len(json.loads(r.stdout)["candidates"]), 1)
        self.assertEqual(self.plan(env={"DEV_CODEX_PROJECTS_ROOT": "/nonexistent"})["candidates"], [])

    def test_burn_plan_none_unless_burn_with_enough_left(self):
        for used, hours, why in ((50.0, 60 * 3600, "normal"), (86.0, 30 * 3600, "9% left"),
                                 (96.0, 30 * 3600, "reserve")):
            with self.subTest(used=used, hours=hours):
                self.session(event(NOW - 60 + self.n, used, NOW + hours))
                p = self.plan()
                self.assertEqual((p["decision"], p["candidates"]), ("none", []), why)
        self.project("alpha", 1)
        self.session(event(NOW, 85.0, NOW + 30 * 3600))
        self.assertEqual(self.plan()["decision"], "nudge")              # exactly 10% left (with a candidate)

    def test_burn_plan_review_in_the_last_4h(self):
        self.project("alpha", 2)
        for used, hours, want in ((90.0, 3.9, "review"), (95.0, 3.9, "review"), (96.0, 3.9, "none"),
                                  (90.0, 4.0, "nudge"), (91.0, 4.0, "none")):
            with self.subTest(used=used, hours=hours):
                self.session(event(NOW - 60 + self.n, used, NOW + hours * 3600))
                p = self.plan()
                self.assertEqual(p["decision"], want)
                self.assertEqual(p["hours_left"], hours)
                if want == "review":
                    self.assertEqual(p["candidates"], [])

    def test_burn_plan_thresholds_from_config_and_env(self):
        self.project("alpha", 1)
        self.session(event(NOW - 60, 88.0, NOW + 30 * 3600))
        self.assertEqual(self.plan()["decision"], "none")
        self.assertEqual(self.plan(env={"DEV_CODEX_NUDGE_MIN_LEFT": "5"})["decision"], "nudge")
        self.cfg.write_text(json.dumps({"review_hours": 40, "review_min_left": 7}))
        self.assertEqual(self.plan()["decision"], "review")
        self.assertEqual(self.plan(env={"DEV_CODEX_REVIEW_MIN_LEFT": "8"})["decision"], "none")
        self.assertEqual(self.plan(env={"DEV_CODEX_REVIEW_HOURS": "20"})["decision"], "none")

    def test_burn_plan_skips_paused_projects(self):
        # a paused project is not asked to build: a line in STATE.md or ROADMAP.md, German or English, any case
        markers = {"de-state": ("STATE.md", "Projekt pausiert seit 2026-12-01 (Kunde wartet)\n"),
                   "de-bold": ("ROADMAP.md", "**Pausiert** bis auf Weiteres\n"),
                   "en-state": ("STATE.md", "Paused since 2026-12-01: waiting for the customer\n"),
                   "en-bold": ("ROADMAP.md", "> **PAUSED**: no builds\n"),
                   "de-label": ("STATE.md", "Status: pausiert  seit 1.12. (Budget)\n"),
                   "en-heading": ("STATE.md", "## Paused since 2026-12-01\n")}
        for name, (f, line) in markers.items():
            d = self.project(name, 3)
            p = d / f
            p.write_text((p.read_text() if p.exists() else "# State\n\n") + line)
        self.project("live", 1)
        fenced = self.project("fenced", 2)                          # an example in a code fence is no marker
        (fenced / "STATE.md").write_text("# State\n\n```\n**pausiert** seit 2026-01-01\n```\n")
        word = self.project("wording", 2)                           # "pausiert" alone is not the marker
        (word / "STATE.md").write_text("# State\n\nPhase 3 war pausiert, läuft wieder.\n")
        # review Medium: the marker starts its line; history in prose, "unpaused" and inline code are no marker
        prose = self.project("prose", 2)
        (prose / "STATE.md").write_text("# State\n\nPhase 3 was paused since the outage, resumed 2026-11-02.\n"
                                        "Unpaused since Monday. Not **paused** anymore.\n")
        code = self.project("code", 1)
        (code / "ROADMAP.md").write_text((code / "ROADMAP.md").read_text() + "- [x] Fix `**pausiert` parsing\n")
        self.session(event(NOW - 60, 80.0, NOW + 30 * 3600))
        p = self.plan()
        self.assertEqual(p["decision"], "nudge")
        self.assertEqual(sorted(Path(c["path"]).name for c in p["candidates"]), ["code", "fenced", "live", "prose", "wording"])
        self.assertEqual(sorted((Path(x["path"]).name, x["reason"]) for x in p["skipped"]),
                         [(n, "paused") for n in sorted(markers)])
        r = self.run_q("burn-plan", env={"DEV_CODEX_PROJECTS_ROOT": str(Path(self.tmp.name) / "projects")})
        self.assertIn(f"skipped paused {(Path(self.tmp.name) / 'projects' / 'de-bold').resolve()}",
                      r.stdout.splitlines())

    def test_burn_plan_skip_list_from_config_and_env(self):
        a = self.project("alpha", 3)
        self.project("beta", 2)
        g = self.project("gamma", 1)
        self.session(event(NOW - 60, 80.0, NOW + 30 * 3600))
        self.cfg.write_text(json.dumps({"burn_skip": ["alpha", str(g)]}))  # a directory name or a path
        p = self.plan()
        self.assertEqual([Path(c["path"]).name for c in p["candidates"]], ["beta"])
        self.assertEqual(sorted((Path(x["path"]).name, x["reason"]) for x in p["skipped"]),
                         [("alpha", "skip-list"), ("gamma", "skip-list")])
        p = self.plan(env={"DEV_CODEX_BURN_SKIP": os.pathsep.join(["beta", "~/nowhere"])})   # env wins
        self.assertEqual(sorted(Path(c["path"]).name for c in p["candidates"]), ["alpha", "gamma"])
        # review Medium: a path relative to the projects root, a trailing slash; the skip list wins over a pause
        (a / "STATE.md").write_text("Pausiert seit 2026-12-01\n")
        self.cfg.write_text(json.dumps({"burn_skip": ["./alpha", str(g) + "/"]}))
        p = self.plan()
        self.assertEqual([Path(c["path"]).name for c in p["candidates"]], ["beta"])
        self.assertEqual(sorted((Path(x["path"]).name, x["reason"]) for x in p["skipped"]),
                         [("alpha", "skip-list"), ("gamma", "skip-list")])
        self.cfg.write_text(json.dumps({"burn_skip": os.pathsep.join(["gamma", "beta"])}))   # one string
        self.assertEqual([Path(c["path"]).name for c in self.plan()["candidates"]], [])

    def test_burn_plan_none_when_no_candidate_is_left(self):
        # nobody to ask: `none`, not a nudge to an empty list; the skipped ones still show why
        d = self.project("alpha", 2)
        (d / "STATE.md").write_text("**Paused** since 2026-12-01\n")
        self.project("beta", 1, builder="claude")
        self.session(event(NOW - 60, 80.0, NOW + 30 * 3600))
        p = self.plan()
        self.assertEqual((p["decision"], p["status"], p["candidates"]), ("none", "burn", []))
        self.assertEqual([x["reason"] for x in p["skipped"]], ["paused"])
        out = self.run_q("burn-plan", env={"DEV_CODEX_PROJECTS_ROOT": str(d.parent)}).stdout.splitlines()
        self.assertTrue(out[0].startswith("none "), out)
        self.assertEqual(out[1].split()[:2], ["skipped", "paused"])
        self.assertEqual(self.plan(env={"DEV_CODEX_PROJECTS_ROOT": "/nonexistent"})["decision"], "none")

    def test_burn_plan_none_when_exhausted_or_unknown(self):
        p = self.plan()
        self.assertEqual((p["decision"], p["status"], p["hours_left"], p["left"]), ("none", "unknown", None, None))
        self.assertTrue(self.run_q("burn-plan").stdout.startswith("none "))
        self.session(two(NOW - 60, 100.0, NOW + 3600, 50.0, NOW + 30 * 3600, reached="primary"))
        p = self.plan()
        self.assertEqual((p["decision"], p["status"]), ("none", "exhausted"))
        self.assertFalse((self.state / "quota.jsonl").exists())            # burn-plan never logs a reading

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

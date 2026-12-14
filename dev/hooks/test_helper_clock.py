# dev/hooks/test_helper_clock.py
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helper_clock  # noqa: E402

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead-edit-check.py")
DEV_LINE = json.dumps({"type": "user", "message": {"content": "<command-name>/dev</command-name> next 3"}})
UTC = datetime.timezone.utc
START = datetime.datetime(2026, 12, 14, 3, 0, tzinfo=UTC)


class Clock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)
        self.parent = os.path.join(self.base, "s1.jsonl")
        with open(self.parent, "w") as fh:
            fh.write(DEV_LINE + "\n")
        for name in ("DEV_HELPER_MINUTES", "DEV_HELPER_GRACE_MINUTES"):
            old = os.environ.pop(name, None)
            if old is not None:
                self.addCleanup(os.environ.__setitem__, name, old)

    def helper(self, model, desc, agent="a1", start=START, first_line=None):
        sub = os.path.join(self.base, "s1", "subagents")
        os.makedirs(sub, exist_ok=True)
        with open(os.path.join(sub, "agent-%s.meta.json" % agent), "w") as fh:
            json.dump({"model": model, "description": desc}, fh)
        with open(os.path.join(sub, "agent-%s.jsonl" % agent), "w") as fh:
            if first_line is not None:
                fh.write(first_line + "\n")
            fh.write(json.dumps({"type": "user", "timestamp": start.isoformat().replace("+00:00", "Z")}) + "\n")
        return {"agent_id": agent, "session_id": "s1", "transcript_path": self.parent}

    def at(self, data, minutes, dev=True):
        return helper_clock.verdict(data, lambda _d: dev, now=START + datetime.timedelta(minutes=minutes))

    def test_fable_helper_and_root_cause_pass_are_timed(self):
        for model, desc in (("claude-fable-5-2", "Security review (critical: health data)"),
                            ("claude-opus-5-5", "Root-cause pass (kind: tap-overlap)"),
                            ("claude-opus-5-5", "Ursachensuche Tippflächen")):
            data = self.helper(model, desc)
            self.assertIsNone(self.at(data, 44), desc)
            reason, end = self.at(data, 45)
            self.assertIn("DEV-HELPER-TIME", reason)
            self.assertIn("interim report", reason)
            self.assertFalse(end)
            self.assertTrue(self.at(data, 50)[1])

    def test_other_helpers_and_sessions_without_dev_are_not_timed(self):
        data = self.helper("claude-opus-5-5", "Fix agent (attempt 1: F3)")
        self.assertIsNone(self.at(data, 300))
        data = self.helper("claude-fable-5-2", "Security review (critical: payments)", agent="a2")
        self.assertIsNone(self.at(data, 300, dev=False))

    def test_limit_from_the_environment(self):
        os.environ["DEV_HELPER_MINUTES"] = "10"
        os.environ["DEV_HELPER_GRACE_MINUTES"] = "2"
        self.addCleanup(os.environ.pop, "DEV_HELPER_MINUTES", None)
        self.addCleanup(os.environ.pop, "DEV_HELPER_GRACE_MINUTES", None)
        data = self.helper("fable", "x")
        self.assertIsNone(self.at(data, 9))
        self.assertEqual(self.at(data, 11)[1], False)
        self.assertEqual(self.at(data, 12)[1], True)

    def test_start_skips_lines_without_a_timestamp(self):
        data = self.helper("fable", "x", first_line='{"type":"summary"}')
        self.assertIsNotNone(self.at(data, 46))

    def test_a_naive_timestamp_counts_as_utc(self):
        data = self.helper("fable", "x", first_line=json.dumps({"timestamp": START.replace(tzinfo=None).isoformat()}))
        self.assertIsNone(self.at(data, 44))
        self.assertIsNotNone(self.at(data, 46))

    def test_fail_open(self):
        self.assertIsNone(self.at({"agent_id": "a1", "session_id": "s1", "transcript_path": self.parent}, 300))
        self.assertIsNone(self.at({"agent_id": "../x", "session_id": "s1", "transcript_path": self.parent}, 300))
        self.assertIsNone(self.at({}, 300))
        data = self.helper("fable", "x")
        with open(os.path.join(self.base, "s1", "subagents", "agent-a1.meta.json"), "w") as fh:
            fh.write("not json")
        self.assertIsNone(self.at(data, 300))

    def test_lead_edit_check_denies_and_ends_an_overdue_helper(self):
        old = datetime.datetime.now(UTC) - datetime.timedelta(minutes=60)
        data = self.helper("claude-fable-5-2", "Root-cause pass (critical: sign-in)", start=old)
        payload = {**data, "tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": self.base}
        env = {**os.environ, "DEV_LEAD_EDIT_STATE": os.path.join(self.base, "state")}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertEqual(got["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("DEV-HELPER-TIME", got["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIs(got["continue"], False)
        fresh = self.helper("claude-fable-5-2", "Root-cause pass (critical: sign-in)", agent="a3",
                            start=datetime.datetime.now(UTC))
        out = subprocess.run([sys.executable, HOOK], input=json.dumps({**payload, **fresh}), capture_output=True,
                             text=True, env=env)
        self.assertEqual(out.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()

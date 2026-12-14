# dev/hooks/test_helper_cap.py
"""helper_cap.py through lead-edit-check.py: a subagent of a /dev session stops at its answer cap (v4.86.0)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead-edit-check.py")
DEV_LINE = json.dumps({"type": "user", "message": {"content": "<command-name>/dev</command-name> next 3"}})


class HelperCap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)
        self.parent = os.path.join(self.base, "s1.jsonl")              # the hook gets the parent's transcript
        with open(self.parent, "w") as fh:
            fh.write(DEV_LINE + "\n")
        self.sub = os.path.join(self.base, "s1", "subagents")
        os.makedirs(self.sub)

    def helper(self, answers, model="sonnet", meta=True, agent="a1"):
        with open(os.path.join(self.sub, f"agent-{agent}.jsonl"), "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "brief"}}) + "\n")
            for i in range(answers):
                for _ in range(2):                                     # one answer, two content lines
                    fh.write(json.dumps({"type": "assistant", "message": {"id": f"msg_{i}", "model": f"claude-{model}-5-5",
                                                                           "content": [{"type": "text", "text": "x"}]}}) + "\n")
                fh.write(json.dumps({"type": "user", "message": {"content": "tool result"}}) + "\n")
        if meta:
            with open(os.path.join(self.sub, f"agent-{agent}.meta.json"), "w") as fh:
                json.dump({"agentType": "general-purpose", "description": "Fix agent", "model": model}, fh)

    def run_hook(self, tool="Bash", agent="a1", env=None, **extra):
        data = {"tool_name": tool, "tool_input": {"command": "ls"}, "cwd": self.base, "session_id": "s1",
                "transcript_path": self.parent, "agent_id": agent, "agent_type": "general-purpose", **extra}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(data), capture_output=True, text=True,
                             env={**os.environ, "DEV_LEAD_EDIT_STATE": os.path.join(self.base, "state"), **(env or {})})
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout) if out.stdout.strip() else None

    def reason(self, out):
        return out["hookSpecificOutput"]["permissionDecisionReason"]

    def test_under_the_cap_passes(self):
        self.helper(199)
        self.assertIsNone(self.run_hook())
        self.helper(119, model="fable")
        self.assertIsNone(self.run_hook())

    def test_at_the_cap_the_helper_stops_with_an_interim_report(self):
        self.helper(200)
        out = self.run_hook()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        r = self.reason(out)
        for word in ("DEV-HELPER-CAP", "200", "interim report", "no more tool calls", "next step"):
            self.assertIn(word, r)
        self.assertNotIn("continue", out)

    def test_fable_has_the_lower_cap(self):
        self.helper(120, model="fable")
        self.assertIn("120", self.reason(self.run_hook()))
        self.helper(120, model="opus")
        self.assertIsNone(self.run_hook())

    def test_the_meta_model_wins_over_the_effort_model(self):
        # real meta files: a sonnet helper of an opus lead carries `pickedEffortModel: claude-opus-…`
        self.helper(150, model="fable")                               # the transcript alone would give the fable cap
        with open(os.path.join(self.sub, "agent-a1.meta.json"), "w") as fh:
            json.dump({"model": "sonnet", "pickedEffortModel": "claude-fable-5-5"}, fh)
        self.assertIsNone(self.run_hook())

    def test_the_model_comes_from_the_transcript_without_meta(self):
        self.helper(125, model="fable", meta=False)
        self.assertIn("DEV-HELPER-CAP", self.reason(self.run_hook()))

    def test_ten_answers_past_the_cap_the_helper_is_ended(self):
        self.helper(210)
        out = self.run_hook()
        self.assertIs(out["continue"], False)
        self.assertIn("DEV-HELPER-CAP", out["stopReason"])
        # `continue: false` alone let the tool call run (probe, Claude Code 2.1.330): the deny stays
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_every_tool_the_hook_sees_is_capped(self):
        self.helper(200)
        for tool in ("Bash", "Edit", "Write"):
            self.assertIsNotNone(self.run_hook(tool=tool), tool)

    def test_env_overrides(self):
        self.helper(60)
        self.assertIsNotNone(self.run_hook(env={"DEV_HELPER_CAP": "50"}))
        self.helper(60, model="fable")
        self.assertIsNotNone(self.run_hook(env={"DEV_HELPER_CAP_FABLE": "50"}))
        self.assertIsNone(self.run_hook(env={"DEV_HELPER_CAP_FABLE": "junk"}))

    def test_only_dev_sessions(self):
        self.helper(300)
        with open(self.parent, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "hello"}}) + "\n")
        self.assertIsNone(self.run_hook())

    def test_the_main_session_is_never_capped(self):
        self.helper(300)
        data = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": self.base, "session_id": "s1",
                "transcript_path": self.parent}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(data), capture_output=True, text=True,
                             env={**os.environ, "DEV_LEAD_EDIT_STATE": os.path.join(self.base, "state")})
        self.assertEqual((out.returncode, out.stdout.strip()), (0, ""), out.stderr)

    def test_only_answers_with_an_id_count(self):
        # Codex review: an ID-less or malformed line neither counts nor hides the answers that are there
        self.helper(205)
        with open(os.path.join(self.sub, "agent-a1.jsonl"), "a") as fh:
            for bad in ({"id": {"x": 1}, "model": ["fable"]}, {"model": 5}, {"id": "", "model": None}):
                fh.write(json.dumps({"type": "assistant", "message": bad}) + "\n")
        self.assertIn("205 answers", self.reason(self.run_hook()))
        self.helper(195)
        with open(os.path.join(self.sub, "agent-a1.jsonl"), "a") as fh:
            for _ in range(20):
                fh.write(json.dumps({"type": "assistant", "message": {"model": "claude-sonnet-5-5"}}) + "\n")
        self.assertIsNone(self.run_hook())

    def test_fail_open(self):
        self.assertIsNone(self.run_hook(agent="missing"))                # no transcript yet
        self.helper(300, agent="a2")
        self.assertIsNone(self.run_hook(agent="../a2"))                  # no path outside subagents/
        self.assertIsNone(self.run_hook(session_id=None))
        with open(os.path.join(self.sub, "agent-a3.jsonl"), "w") as fh:
            fh.write("not json\n" * 500)
        self.assertIsNone(self.run_hook(agent="a3"))


if __name__ == "__main__":
    unittest.main()

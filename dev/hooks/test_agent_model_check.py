# dev/hooks/test_agent_model_check.py
import json
import os
import subprocess
import sys
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-model-check.py")


def run(payload):
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    p = subprocess.run([sys.executable, HOOK], input=raw, capture_output=True, text=True)
    out = json.loads(p.stdout) if p.stdout.strip() else None
    return p.returncode, out


def call(tool="Agent", **inp):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": inp}


class AgentModelCheck(unittest.TestCase):
    def assertDenied(self, payload):
        code, out = run(payload)
        self.assertEqual(code, 0)
        spec = out["hookSpecificOutput"]
        self.assertEqual(spec["permissionDecision"], "deny")
        self.assertIn("models.md", spec["permissionDecisionReason"])
        self.assertIn("haiku|sonnet|opus|fable", spec["permissionDecisionReason"])
        self.assertIn("critical = fable", spec["permissionDecisionReason"])
        # v4.48.0: the retry also names the tier's effort, only where the tool has the parameter.
        self.assertIn("critical = fable/xhigh", spec["permissionDecisionReason"])
        self.assertIn("`effort` where the tool has it", spec["permissionDecisionReason"])

    def assertAllowed(self, payload):
        code, out = run(payload)
        self.assertEqual(code, 0)
        self.assertIsNone(out)

    def test_missing_model_is_denied(self):
        self.assertDenied(call(description="Fix review round 2", prompt="x", subagent_type="general-purpose"))

    def test_empty_model_is_denied(self):
        self.assertDenied(call(description="d", prompt="x", model="  "))

    def test_old_tool_name_task_is_checked(self):
        self.assertDenied(call(tool="Task", description="d", prompt="x"))

    def test_named_model_passes(self):
        for m in ("haiku", "sonnet", "opus", "fable"):
            self.assertAllowed(call(description="d", prompt="x", subagent_type="Explore", model=m))

    def test_missing_effort_is_not_enforced(self):
        # The hook input carries no tool schema or host version: older Claude Code and other hosts have no
        # `effort`, so requiring it would block every dispatch there.
        self.assertAllowed(call(description="d", prompt="x", model="sonnet"))

    def test_fork_is_exempt(self):
        # A fork always runs on the parent's model and ignores `model`.
        self.assertAllowed(call(description="d", prompt="x", subagent_type="fork"))

    def test_other_tools_pass(self):
        self.assertAllowed(call(tool="Bash", command="ls"))

    def test_broken_input_fails_open(self):
        self.assertAllowed("not json")
        self.assertAllowed({"tool_name": "Agent"})


if __name__ == "__main__":
    unittest.main()

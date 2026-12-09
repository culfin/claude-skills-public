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

    # v4.54.0: roles whose tier in models.md is at most standard may not run on opus/fable.
    def assertCapped(self, payload):
        code, out = run(payload)
        self.assertEqual(code, 0)
        spec = out["hookSpecificOutput"]
        self.assertEqual(spec["permissionDecision"], "deny")
        self.assertIn("standard = sonnet/medium", spec["permissionDecisionReason"])
        self.assertIn("models.md", spec["permissionDecisionReason"])

    def test_standard_roles_on_opus_or_fable_are_denied(self):
        for d in ("Implement Phase 507.4 part 1", "Implement Task 4: paths", "4.4 Implement waves W1-W2",
                  "Fix round 1 Phase 183", "Gate fix round 2 (4.10)", "4.10 gate fix round 1",
                  "Fix round 1 for 507.4 gate", "Fix review round 5", "Similar-bugs scan round 3",
                  "Triage timeprime web chunk 3", "Classify findings chunk 2", "Gate-Fixrunde 1 Phase 4",
                  "Polish review phase 12", "Accessibility review phase 3.1", "Independent review of diff",
                  "Diff review Phase 183", "Dedupe findings part 2", "Review fix round 1"):
            for m in ("opus", "fable", "claude-opus-5-5", "claude-fable-5-2"):
                with self.subTest(d=d, m=m):
                    self.assertCapped(call(description=d, prompt="x", subagent_type="general-purpose", model=m))

    def test_standard_roles_on_sonnet_or_haiku_pass(self):
        for d in ("Implement Phase 507.4", "Gate fix round 1", "Fix review round 2", "Triage LC chunk 1"):
            for m in ("sonnet", "haiku", "claude-sonnet-5-5"):
                with self.subTest(d=d, m=m):
                    self.assertAllowed(call(description=d, prompt="x", model=m))

    def test_capable_and_critical_roles_keep_opus_and_fable(self):
        # Fix agent: capable from round 3, critical from round 4; security, debug, spec checks, milestone scans.
        for d in ("Gate fix round 3 Phase 183", "Fix round 4 (4.10)", "Fix round 12", "Gate: Security review",
                  "Security review of implement auth", "/dev debug triage of crash", "Spec checker domain model",
                  "Milestone End full scan", "Plan phase 12", "M3 performance review full",
                  "Gate-Fixrunde 3 Phase 4", "Gate: Security fix review 2", "Write Phase 9 implementation plan"):
            for m in ("opus", "fable"):
                with self.subTest(d=d, m=m):
                    self.assertAllowed(call(description=d, prompt="x", model=m))

    def test_other_tools_pass(self):
        self.assertAllowed(call(tool="Bash", command="ls"))

    def test_broken_input_fails_open(self):
        self.assertAllowed("not json")
        self.assertAllowed({"tool_name": "Agent"})


if __name__ == "__main__":
    unittest.main()

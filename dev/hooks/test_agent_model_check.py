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
        for m in ("haiku", "sonnet", "opus"):
            self.assertAllowed(call(description="d", prompt="x", subagent_type="general-purpose", model=m))
        self.assertAllowed(call(description="Security review (critical: sign-in)", prompt="x", model="fable"))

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
                  "Fix agent (attempt 1: F2)", "Fix agent (attempt 1: F7)", "Gate fix agent (attempt 1: F1, F4)",
                  "Fix agent (F2)", "Fix round 5 (F7)", "Gate fix round 12", "Gate-Fixrunde 1 Phase 4",
                  "Fix review round 5", "Similar-bugs scan round 3",
                  "Triage timeprime web chunk 3", "Classify findings chunk 2",
                  "Polish review phase 12", "Accessibility review phase 3.1", "Independent review of diff",
                  "Diff review Phase 183", "Dedupe findings part 2", "Review fix round 1"):
            for m in ("opus", "fable", "claude-opus-5-5", "claude-fable-5-2"):
                with self.subTest(d=d, m=m):
                    self.assertCapped(call(description=d, prompt="x", subagent_type="general-purpose", model=m))

    def test_standard_roles_stay_capped_when_they_name_security_spec_milestone_or_full(self):
        # v4.55.0: 7.6 M opus tokens went to standard roles whose description merely said "security" or "spec check".
        for d in ("Fix review (security finding)", "Gate: Security fix review 2", "Fix review (critical: sign-in)",
                  "Similar-bugs scan (security)", "Task review M3 full", "Diff review (security)",
                  "Diff review pre-release", "Explore security surface of auth", "Explore full repo layout",
                  "Research milestone checklist", "Spec checker phase 4", "Spec check (security)",
                  "Triage security findings", "Implement M3 migration", "Fix agent (attempt 1: F2, security)",
                  "Fix review (attempt 2: F3)",
                  # review points: exempt words next to a Fix agent, Domain model outside a spec check, debug as a
                  # mere word, spellings of Fix agent and Fix review
                  "Fix agent (attempt 1: F2) after security review", "Fix agent (attempt 1: F3 - debug output)",
                  "Fix agent (attempt 1: F2, Spec checker domain model finding)", "Diff review (Domain model check)",
                  "Task review (Domain model)", "Explore Domain model", "Triage debug crash", "Explore debug logs",
                  "Research debug", "Implement debug logging", "Fix F2 (attempt 1)", "Fixing F2", "Fix F2",
                  "Task fix (attempt 1)", "Fix-review (security)", "Fixreview round 2", "Fix reviewer",
                  "Security review of fix diff", "Security review of the fix"):
            for m in ("opus", "fable"):
                with self.subTest(d=d, m=m):
                    self.assertCapped(call(description=d, prompt="x", subagent_type="general-purpose", model=m))

    def test_fix_agent_denial_names_the_attempt_wording(self):
        code, out = run(call(description="Fix agent (attempt 1: F2)", prompt="x", model="fable"))
        self.assertIn("attempt 2", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_standard_roles_on_sonnet_or_haiku_pass(self):
        for d in ("Implement Phase 507.4", "Fix agent (attempt 1: F2)", "Fix review (security finding)",
                  "Triage LC chunk 1", "Explore auth", "Spec checker phase 4"):
            for m in ("sonnet", "haiku", "claude-sonnet-5-5"):
                with self.subTest(d=d, m=m):
                    self.assertAllowed(call(description=d, prompt="x", model=m))

    # v4.58.0: shell work the main session hands off (runner.md) is cheap tier, log triage standard.
    RUNNERS = ("Shell runner (full suite)", "Shell runner (merge PR 12)", "Suite runner", "Test runner (Phase 4 gate)",
               "CI runner (log of run 123)", "Merge runner (PR 12)", "4.4 Shell runner (lint, build)",
               "shell-runner (base run)",
               # exempt words next to the role never lift the cap: a re-run after a fix is no Fix agent attempt 2
               "Shell runner (attempt 2: re-run after fix)", "Shell runner (fix round 2 tests)",
               "Shell runner (security review of the diff: run its tests)", "Shell runner (milestone full suite)",
               "Merge runner (critical: sign-in phase)", "Shell runner (debug logs)",
               # a prefix a model adds, spacing, plural, the other runner kinds (review of v4.58.0)
               "Phase 4: Shell runner (gate)", "Gate Step D: Shell runner", "Step 3 Shell runner (lint)",
               "Shell  runner (x)", "Shell runners (lint, build)", "Lint runner (phase 4)", "E2E runner (full suite)",
               "Build runner (production build)", "Phase 5 - Shell runner (CI run 9)")

    def test_runner_roles_on_opus_or_fable_are_denied_with_haiku_as_the_way_out(self):
        for d in self.RUNNERS:
            for m in ("opus", "fable", "claude-opus-5-5"):
                with self.subTest(d=d, m=m):
                    code, out = run(call(description=d, prompt="x", subagent_type="general-purpose", model=m))
                    spec = out["hookSpecificOutput"]
                    self.assertEqual(spec["permissionDecision"], "deny")
                    why = spec["permissionDecisionReason"]
                    self.assertIn("models.md", why)
                    self.assertIn("cheap = haiku/low", why)
                    self.assertIn("`model: haiku`", why)
                    self.assertIn("Shell runner", why)
                    self.assertNotIn("critical: <reason>", why)  # not the Fable-reason message

    def test_runner_roles_on_haiku_or_sonnet_pass(self):
        for d in self.RUNNERS:
            for m in ("haiku", "sonnet", "claude-haiku-5-1"):
                with self.subTest(d=d, m=m):
                    self.assertAllowed(call(description=d, prompt="x", model=m))

    def test_log_triage_is_standard(self):
        for d in ("Log triage (CI run 123)", "Log triage (failing job: build)", "Log triage (security finding)",
                  # exempt words never lift it (review of v4.58.0)
                  "Log triage (CI run 9, fix attempt 2)", "Log triage (security scan of CI log)",
                  "Phase 4: Log triage (CI run 9)", "Log-triage (milestone full run)"):
            for m in ("opus", "fable"):
                with self.subTest(d=d, m=m):
                    self.assertCapped(call(description=d, prompt="x", model=m))
            for m in ("sonnet", "haiku"):
                with self.subTest(d=d, m=m):
                    self.assertAllowed(call(description=d, prompt="x", model=m))

    def test_a_runner_word_elsewhere_in_the_description_is_no_runner(self):
        # Only a description that starts with the role is a runner: a capable role may mention a CI runner.
        for d in ("Security review of the CI runner config", "Security review (critical: self-hosted runner)",
                  "Plan phase 12: shell runner for the gate", "Spec checker with Domain model (merge runner)"):
            with self.subTest(d=d):
                self.assertAllowed(call(description=d, prompt="x", model="opus"))

    def test_capable_roles_keep_opus(self):
        # Fix agent: capable at attempt 2, critical at attempt 3 (v4.55.0, was round 3 / round 4); the security
        # review itself, debug, spec check with a domain model, milestone and pre-release scans, plans.
        for d in ("Fix agent (attempt 2: F3)", "Gate fix agent (attempt 3: F3)", "Fix agent (attempt 2: F3, F7)",
                  "Fix agent (attempt 1: F7; attempt 2: F3)", "Fix agent (Versuch 2: F3)",
                  "Fix agent (2nd attempt: F3)", "Fix agent (attempt #2: F3)", "Fix agent (attempt: 2, F3)",
                  "Fix agent (attempt-2: F3)", "Spec checker with Domain-model", "Fix (attempt 4: Task 3)",
                  "Debug the crash (critical: cause unproven)",
                  "Gate: Security review", "Security review (critical: payments)",
                  "Security review of implement auth", "Security review (capable: api change)",
                  "/dev debug triage of crash", "Debug (critical: cause unproven)",
                  "Spec checker (critical: Domain model)", "Spec checker domain model",
                  "Milestone End full scan", "M3 performance review full", "Pre-release full scan",
                  "Plan phase 12", "Write Phase 9 implementation plan",
                  "Pre-release Security review (fixes)", "Milestone End Security review (bug fixes)"):
            with self.subTest(d=d):
                self.assertAllowed(call(description=d, prompt="x", model="opus"))

    # v4.57.0: critical tier (fable) must name its reason in `description`, as models.md says.
    def assertNoReason(self, payload):
        code, out = run(payload)
        self.assertEqual(code, 0)
        spec = out["hookSpecificOutput"]
        self.assertEqual(spec["permissionDecision"], "deny")
        why = spec["permissionDecisionReason"]
        self.assertIn("models.md", why)
        self.assertIn("critical = fable/xhigh", why)
        # the deny names the accepted wording and the way out (opus)
        for wording in ("critical: <reason>", "Security review (critical: sign-in)", "Fix agent (attempt 3: F3)",
                        "Domain model", "dev debug", "Security review in a pre-release scan", "Milestone End", "`model: opus`"):
            self.assertIn(wording, why)

    def test_fable_without_a_named_reason_is_denied(self):
        for d in ("Security review", "Gate: Security review", "Security review phase 12", "Security review of implement auth",
                  "Fix agent (attempt 2: F3)", "Fix agent (attempt 2: F3, F7)", "Fix agent (attempt 1: F7; attempt 2: F3)",
                  "Fix agent (Versuch 2: F3)", "Fix agent (2nd attempt: F3)", "Fix agent (attempt 2: F3) milestone",
                  "Plan phase 12", "Write Phase 9 implementation plan",
                  "Review the auth module", "Analyze the crash", "d", "", "Security review (capable: api change)",
                  "Critical review of auth", "Security review (critical)", "Security review (critical: )",
                  # review points: a dishonest or loose marker or scope word is not a reason
                  "Security review (non-critical: docs only)", "Security review (not critical: docs)",
                  "Security review (non critical: docs)", "M3 performance review full",
                  "Milestone End Performance review (full)", "Analyze milestone report", "Review full diff",
                  "Plan phase 12 pre-release", "Review the whole thing, full audit",
                  # v4.57.1 (models.md:9 and :14): Milestone End scans and non-security pre-release scans are capable
                  "Milestone End full scan", "Pre-release full scan", "Mandatory full scan", "Milestone M3 scan",
                  "Security review milestone full scan", "Security review (full, milestone M3)",
                  "Milestone End Security review (bug fixes)", "Bug hunt full scan",
                  # a bare "full" is the Milestone End Security review's "full mode" too (commands.md): capable
                  "Security review (full mode)", "Security review (full)", "Security review of full diff, phase 3",
                  "Security review full scan of the codebase", "Security review (full mode, entire codebase)", "Performance review pre-release scan"):
            for m in ("fable", "claude-fable-5-2"):
                with self.subTest(d=d, m=m):
                    self.assertNoReason(call(description=d, prompt="x", model=m))

    def test_fable_without_a_description_is_denied(self):
        self.assertNoReason(call(prompt="x", model="fable"))
        self.assertNoReason(call(description=123, prompt="x", model="fable"))

    def test_task_tool_name_is_checked_for_the_reason_too(self):
        self.assertNoReason(call(tool="Task", description="Security review", prompt="x", model="fable"))
        self.assertAllowed(call(tool="Task", description="Security review (critical: sign-in)", prompt="x", model="fable"))

    def test_fable_with_a_documented_reason_passes(self):
        # Every critical-tier role of models.md / gate.md / commands.md / execution-waves.md with its wording.
        for d in ("Security review (critical: sign-in)", "Security review (critical: payments, secrets)",
                  "Gate: Security review (critical: personal data)", "Security review (critical:sign-in)",
                  "Fix agent (attempt 3: F3)", "Gate fix agent (attempt 3: F3)", "Fix agent (attempt 3: F3, F9)",
                  "Fix agent (attempt 1: F9; attempt 3: F3)", "Fix agent (Versuch 3: F3)", "Fix agent (3rd attempt: F3)",
                  "Fix agent (attempt #3: F3)", "Fix (attempt 4: Task 3)", "Fix agent (attempt 2: F3, critical: cause unproven)",
                  "Spec checker with Domain model", "Spec checker (Domain-model)", "Spec check domain model",
                  "Spec checker phase 4 (Domain model: Invoice)",
                  "/dev debug", "Debug the crash", "dev debug: cause unproven", "Debug (critical: cause unproven)",
                  # models.md: only a Security review in a pre-release full scan is critical (v4.57.1)
                  "Security review (pre-release)", "Pre-release Security review (full scan)",
                  "Pre-release Security review (fixes)", "Security review pre-release full scan",
                  "Review (critical: payments)", "Gate: Security review (critical: secrets)",
                  "Milestone End full scan (critical: payments)"):
            for m in ("fable", "claude-fable-5-2"):
                with self.subTest(d=d, m=m):
                    self.assertAllowed(call(description=d, prompt="x", model=m))

    def test_reason_rule_does_not_touch_opus_sonnet_haiku(self):
        for d in ("Security review", "Plan phase 12", "Fix agent (attempt 2: F3)", "d"):
            for m in ("opus", "sonnet", "haiku", "claude-opus-5-5"):
                with self.subTest(d=d, m=m):
                    self.assertAllowed(call(description=d, prompt="x", model=m))

    def test_ceiling_still_wins_over_a_named_reason_on_fable(self):
        # A standard role on fable gets the ceiling deny (retry with sonnet), not the reason deny.
        for d in ("Fix review (critical: sign-in)", "Implement Phase 4 (critical: sign-in)", "Explore auth (critical: sign-in)"):
            with self.subTest(d=d):
                self.assertCapped(call(description=d, prompt="x", model="fable"))

    # v4.57.0: the Explore agent type is standard whatever its description says.
    def test_explore_subagent_type_is_capped_at_sonnet(self):
        for d in ("Find the auth flow", "Security review (critical: sign-in)", "Debug the crash", "Milestone End full scan",
                  "Spec checker with Domain model", "Plan phase 12", "d", ""):
            for t in ("Explore", "explore"):
                for m in ("opus", "fable", "claude-opus-5-5"):
                    with self.subTest(d=d, t=t, m=m):
                        self.assertCapped(call(description=d, prompt="x", subagent_type=t, model=m))

    def test_explore_deny_names_the_subagent_type_not_the_description(self):
        # Review point: the generic ceiling text told an agent that had already named its reason to name it again.
        code, out = run(call(description="Security review (critical: sign-in)", prompt="x", subagent_type="Explore",
                             model="fable"))
        why = out["hookSpecificOutput"]["permissionDecisionReason"]
        for part in ("subagent_type: Explore", "`model: sonnet`", "general-purpose", "standard = sonnet/medium", "models.md"):
            self.assertIn(part, why)

    def test_explore_with_plugin_prefix_or_padding_is_capped(self):
        for t in ("plugin:Explore", " Explore ", "EXPLORE", "agents:explore"):
            with self.subTest(t=t):
                self.assertCapped(call(description="Find it", prompt="x", subagent_type=t, model="opus"))

    def test_non_string_subagent_type_fails_open(self):
        for t in (["Explore"], 7, None, {"a": 1}):
            with self.subTest(t=t):
                self.assertAllowed(call(description="Find it", prompt="x", subagent_type=t, model="opus"))

    def test_explore_subagent_type_without_description_is_capped(self):
        self.assertCapped(call(prompt="x", subagent_type="Explore", model="opus"))

    def test_explore_subagent_type_on_sonnet_or_haiku_passes(self):
        for m in ("sonnet", "haiku", "claude-sonnet-5-5"):
            with self.subTest(m=m):
                self.assertAllowed(call(description="Find the auth flow", prompt="x", subagent_type="Explore", model=m))

    def test_other_subagent_types_are_not_capped_as_explore(self):
        for t in ("general-purpose", "feature-dev:code-explorer", "Plan", "feature-dev:code-reviewer"):
            with self.subTest(t=t):
                self.assertAllowed(call(description="Plan phase 12", prompt="x", subagent_type=t, model="opus"))

    def test_other_tools_pass(self):
        self.assertAllowed(call(tool="Bash", command="ls"))

    def test_broken_input_fails_open(self):
        self.assertAllowed("not json")
        self.assertAllowed({"tool_name": "Agent"})


if __name__ == "__main__":
    unittest.main()

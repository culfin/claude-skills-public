# dev/hooks/test_agent_model_check.py
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-model-check.py")


def run(payload):
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    p = subprocess.run([sys.executable, HOOK], input=raw, capture_output=True, text=True)
    out = json.loads(p.stdout) if p.stdout.strip() else None
    return p.returncode, out


def call(tool="Agent", **inp):
    if "fable" in str(inp.get("model", "")).lower() and "effort" not in inp:
        inp["effort"] = "high"  # v4.87.0: a fable call names its effort; tests of that rule pass effort=None
    if inp.get("effort") is None:
        inp.pop("effort", None)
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
        self.assertIn("critical = fable/high", spec["permissionDecisionReason"])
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
        self.assertIn("attempts 2 and 3 capable (opus)", out["hookSpecificOutput"]["permissionDecisionReason"])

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
        self.assertIn("critical = fable/high", why)
        # the deny names the accepted wording and the way out (opus)
        for wording in ("health, payroll or personnel data, sign-in/auth, payments, secrets/crypto",
                        "Security review (critical: health data)", "Fix agent (attempt 3, sensitive: payments: F3)",
                        "Domain model", "dev debug", "never sensitive", "`model: opus`"):
            self.assertIn(wording, why)

    def test_fable_without_a_named_reason_is_denied(self):
        for d in ("Security review", "Gate: Security review", "Security review phase 12", "Security review of implement auth",
                  "Fix agent (attempt 2: F3)", "Fix agent (attempt 2: F3, F7)", "Fix agent (attempt 1: F7; attempt 2: F3)",
                  "Fix agent (Versuch 2: F3)", "Fix agent (2nd attempt: F3)", "Fix agent (attempt 2: F3) milestone",
                  # v4.78.0: the attempt number alone is no reason; only a sensitive finding's third attempt is critical
                  "Fix agent (attempt 3: F3)", "Gate fix agent (attempt 3: F3)", "Fix agent (attempt 1: F9; attempt 3: F3)",
                  "Fix agent (Versuch 3: F3)", "Fix agent (3rd attempt: F3)", "Fix (attempt 4: Task 3)",
                  "Fix agent (attempt 2, sensitive: payments: F3)", "Fix agent (attempt 3, not sensitive: F3)",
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
                  "Security review full scan of the codebase", "Security review (full mode, entire codebase)", "Performance review pre-release scan",
                  # v4.87.0 (owner 2026-12-14): fable only for health, payroll/personnel, auth, payments, secrets/crypto
                  "Gate: Security review (critical: personal data)", "Gate fix agent (attempt 3: F3, sensitive: SQL)",
                  "Fix agent (attempt 2: F3, critical: cause unproven)", "Root-cause pass (critical: F3 open after 3 attempts)",
                  "Spec checker with Domain model", "Spec checker (Domain-model)", "Spec check domain model",
                  "Spec checker phase 4 (Domain model: Invoice)", "/dev debug", "Debug the crash", "dev debug: cause unproven",
                  "Debug (critical: cause unproven)", "Security review (pre-release)", "Pre-release Security review (full scan)",
                  "Pre-release Security review (fixes)", "Security review pre-release full scan",
                  "Spec checker with Domain model (critical: statutory breaks)", "Security review (critical: account dump)",
                  # real descriptions of 12-14.12.2026: severity, UI, layout and test guards are never sensitive
                  "Root-cause pass on hint tap areas (critical: third round, same kind)",
                  "Fix agent (attempt 3, critical tier: clipped focus rings, menu overlap)",
                  "Fix agent (attempt 3: row height, focus, names) (ui)",
                  "Fix agent round 9 (critical: menu overlap, attempt 3)",
                  "Fix agent (attempt 3, sensitive: sign-in files in phase; leftover breakpoint overlaps)",
                  "Fix agent (attempt 3: C6-Wächter übersieht Fälle) (sensitive: Deploy-Dateien, Auth-Einrichtung)",
                  "Fix agent (attempt 3, critical: login form layout)", "Design token cleanup (critical: tokens)",
                  # Codex review 14.12.2026: a Security review names a sensitive subject but the work is UI
                  "Security review (critical: health data; tap targets of the consent form)",
                  "Security review (critical: sign-in form layout)", "Security review (critical: payment form padding)"):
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
                  "Gate: Security review (critical: health data)", "Security review (critical:sign-in)",
                  "Fix agent (attempt 3, sensitive: payments: F3)", "Gate fix agent (attempt 3: F3, sensitive: secrets)",
                  "Fix agent (attempt 1: F9; attempt 3, sensitive: sign-in: F3)", "Fix agent (Versuch 3, sensibel: Zahlungen: F3)",
                  "Fix agent (attempt 3: F3, critical: payments)", "Fix agent (attempt 2: F3, critical: crypto)",
                  "Root-cause pass (critical: sign-in, F3 open after 3 attempts)", "Root-cause pass (critical: auth guard bypass)",
                  "Spec checker with Domain model (critical: payroll)", "Spec checker phase 4 (Domain model: patient records)",
                  "/dev debug (critical: sign-in)", "Debug the crash in the login flow", "dev debug: password reset",
                  "Security review (pre-release, critical: health data)", "Security review (critical: personal working-time data)",
                  "Review (critical: payments)", "Gate: Security review (critical: secrets)",
                  "Milestone End full scan (critical: payments)", "Fix agent (attempt 3, sensitive: Gehaltsabrechnung: F2)"):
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


class BuildChainFirst(unittest.TestCase):
    """v4.75.0: in a /dev session a Claude Implementer or Fix agent (attempt 1) names why the build chain does not build."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.transcript = os.path.join(self.tmp.name, "s.jsonl")
        with open(self.transcript, "w") as fh:
            fh.write(json.dumps({"type": "user"}) + "\n")
            fh.write('{"name":"Skill","input":{"skill":"dev","args":"next 4"}}\n')
        old = os.environ.get("DEV_LEAD_EDIT_STATE")
        os.environ["DEV_LEAD_EDIT_STATE"] = os.path.join(self.tmp.name, "state")
        self.addCleanup(lambda: os.environ.pop("DEV_LEAD_EDIT_STATE") if old is None
                        else os.environ.__setitem__("DEV_LEAD_EDIT_STATE", old))

    def reason(self, d, m="sonnet", **extra):
        code, out = run({**call(description=d, prompt="x", model=m), "transcript_path": self.transcript, **extra})
        self.assertEqual(code, 0)
        return out["hookSpecificOutput"]["permissionDecisionReason"] if out else None

    def test_builder_without_reason_is_sent_to_the_chain(self):
        for d in ("Implement Phase 4.1", "Implementer: three failing export tests", "4.4 Implement waves W1-W2",
                  "Implement Task 1: price table", "Fix agent (attempt 1: F1-F6)", "Fix agent round 4 (test mocks)",
                  "Gate fix round 2", "Gate-Fixrunde 1 Phase 4", "Fix dispatch 2 for phase 3", "Fix weak tests of phase 3",
                  "Implementer fix round 1 (phase 5)", "Fix round 7 attempt 1: export snapshot", "Implement Phase 6 (capable tier)",
                  "Implement Task 3 (capable: long text)", "Implementer (sensitive phase)"):
            for m in ("haiku", "sonnet", "opus"):
                got = self.reason(d, m)
                self.assertIsNotNone(got, (d, m))
                self.assertIn("build-chain.py", got)
                self.assertIn("run --brief <file> --head <sha> --out <file>", got)

    def test_named_reason_passes(self):
        for d in ("Implement Phase 3 (sensitive: deploy)", "Implementer 3 (capable: touches auth and CI files)",
                  "Implement Task 1 (sensitive: migration 0042)", "Implement Phase 4.1 (chain: claude, codex quota tight)",
                  "Implement Phase 4.1 (chain: claude (codex quota tight; kimi quota tight))",
                  "Implementer 4.1 (finish: two red tests Codex left)", "Implement Phase 5 (ui)", "Implement Phase 5 (UI, lean)",
                  "Fix agent (attempt 1, sensitive: SQL: F2)", "Fix agent (attempt 1: F2; chain: claude, timeout)",
                  "Fix agent (attempt 2: F3; chain: claude, codex quota tight)", "Fix agent (attempt 2, sensitive: SQL: F3)",
                  "Fix agent (attempt 2: F3; finish: one red test)", "Fix agent (attempt 3: F3)",
                  "Fix round 3 (attempt 1: F9, attempt 3: F3)"):
            later = any(f"attempt {n}" in d for n in (2, 3, 4))
            self.assertIsNone(self.reason(d, "opus" if later else "sonnet"), d)

    def test_second_attempt_goes_to_the_chain_first(self):
        # v4.78.0 (owner 2026-12-14): "2. Versuch Codex, solange dort Platz ist, 3. Versuch Opus".
        for d in ("Fix agent (attempt 2: F3)", "Fix round 3 (attempt 1: F9, attempt 2: F3)", "Fix round 7, second attempt",
                  "Fix agent (2. Versuch: F3)", "Fix agent (zweiter Versuch: F3)", "Fix agent (attempt 1: F9; 2nd attempt: F3)"):
            for m in ("sonnet", "opus"):
                got = self.reason(d, m)
                self.assertIsNotNone(got, (d, m))
                self.assertIn("--attempt <1|2|cause>", got)

    def test_other_roles_need_no_reason(self):
        for d in ("Fix review round 2", "Fix-Review Runde 3", "Similar-bugs scan round 3", "Diff review fix round 9",
                  "Task review 3", "Suite runner: fix build", "Log triage CI", "Security review", "Explore fixtures",
                  "Research fix options", "Verify fix in staging", "Fix check round 2", "fix-header-jump review",
                  "Fix verification", "Spec check phase 4"):
            self.assertIsNone(self.reason(d), d)

    def test_any_sensitive_subject_counts(self):
        for x in ("billing", "password reset", "RLS policies", "nginx config", "Patientendaten", "Verschlüsselung"):
            self.assertIsNone(self.reason(f"Implement Phase 4 (sensitive: {x})"), x)
            self.assertIsNone(self.reason(f"Implement Phase 4 (sensitive: {x})", "opus"), x)
        self.assertIsNone(self.reason("Implementiere Phase 4 (sensibel: Zahlungen)"))
        for d in ("Implement Phase 4 (nicht sensibel: Daten unberührt)", "Implement Phase 4 (not-sensitive: data)",
                  "Implement Phase 4 (sensitive: )", "Fix agent (attempt 1: F2, UI texts)", "Fix agent (UI texts)"):
            self.assertIsNotNone(self.reason(d), d)

    def test_reviews_research_and_conflicts_are_no_builds(self):
        for d in ("Fix round 2: Diff review", "Gate fix round 2: Spec checker", "Fix round 2 re-review", "Fix-Runde 2 Prüfung",
                  "Fix options research", "Implementation review phase 4", "Implementierung prüfen", "Implementation plan phase 4",
                  "Fix merge conflict with main (phase 4)", "Fix security review (critical: sign-in)"):
            self.assertIsNone(self.reason(d), d)
        for d in ("Fix Task 1 review findings", "Fix review findings F1-F4 of phase 4", "Fix agent (attempt 1: review findings)",
                  "Implement Phase 4 after review", "Implementation of phase 4", "Implement Task 1: Adressprüfung"):
            self.assertIsNotNone(self.reason(d), d)

    def test_build_names_after_a_task_or_wave(self):
        for d in ("Task 3: implement parser", "Wave 1: Implement Task 2", "Phase 4.7 umsetzen", "Task 3 fix round 2"):
            self.assertIsNotNone(self.reason(d), d)

    def test_later_attempts_however_worded(self):
        for d in ("Fix round 7, third attempt", "Fix agent (3. Versuch: F3)", "Fix agent (dritter Versuch: F3)",
                  "Fix agent (attempt 1: F9; 3rd attempt: F3)", "Fix agent (third attempt: F3)"):
            self.assertIsNone(self.reason(d, "opus"), d)
        self.assertIn("(attempt 3: <finding>)", self.reason("Fix agent (F3)"))

    def test_the_fix_at_the_cause_goes_to_the_chain_first(self):
        # v4.85.0 (owner 2026-12-14: "Fable sucht, Codex repariert"): the root-cause pass only searches and writes the
        # brief; the one fix at the cause goes to the build chain first, whatever attempt number it carries. Real
        # descriptions of 13.12.2026 put pass and fix into one fable dispatch.
        for d in ("Fix agent (cause: F1)", "Fix agent (attempt 4: guard gap F1), root-cause pass",
                  "Fix agent (critical: root cause, domain guard without heuristics)",
                  "Fix agent (attempt 4: host names missed, root cause)", "Gate fix agent (Ursache: F2)",
                  "Fix agent (root-cause fix: K1, K2)"):
            for m in ("sonnet", "opus", "fable"):
                got = self.reason(d, m)
                self.assertIsNotNone(got, (d, m))
                self.assertIn("--attempt <1|2|cause>", got)

    def test_the_fix_at_the_cause_after_the_chain_or_sensitive(self):
        for d in ("Fix agent (cause: F1; chain: claude, codex fallback)", "Fix agent (cause: F1; finish: two red tests)"):
            for m in ("sonnet", "opus"):
                self.assertIsNone(self.reason(d, m), (d, m))
            self.assertIn("Fable", self.reason(d, "fable"))            # not sensitive: capable (opus) at most
        for d in ("Fix agent (cause, sensitive: sign-in: F1)", "Fix agent (root cause: F1, critical: payments)",
                  "Fix agent (Ursache, sensibel: Gesundheitsdaten: F1)"):
            for m in ("opus", "fable"):
                self.assertIsNone(self.reason(d, m), (d, m))
        # the pass itself searches only: no build; fable only on a sensitive subject (v4.87.0), else opus
        self.assertIsNone(self.reason("Root-cause pass (critical: sign-in; kind: token-after-signout)", "fable"))
        for d in ("Root-cause pass (critical: F3 open after 3 attempts)", "Root-cause pass on hint tap areas (critical: third round, same kind)"):
            self.assertIn("Fable", self.reason(d, "fable"), d)
            self.assertIsNone(self.reason(d, "opus"), d)
        # Codex review: a negated mark is not sensitive; a review that mentions the fixer is no fix
        d = "Fix agent (cause: tooltip; non-critical: payment fixture name)"
        self.assertIn("--attempt", self.reason(d, "sonnet"))
        self.assertIn("Fable", self.reason(d + "; chain: claude", "fable"))
        self.assertIsNone(self.reason("Pre-release Security review (critical: payments; root cause from Fix agent)", "fable"))

    def test_a_ui_mark_lifts_the_chain_only_for_the_implementer(self):
        # v4.86.0 (owner 2026-12-14, "Mehr an Codex/Kimi"): lean UI phases sent every fix round to Claude with `(ui)`
        # (weak tests, flaky tests, title size; rounds up to 9). The UI Implementer stays Claude; its fixes go to the chain.
        self.assertIsNone(self.reason("Implement Phase 5 (ui)"))
        for d in ("Fix agent (attempt 1: F2; ui)", "Fix agent (ui, attempt 1: weak tests)", "Fix round 4 (ui)",
                  "Fix agent (attempt 2: title size) (ui)", "Implementer fix round 1 (ui)"):
            got = self.reason(d, "opus" if "attempt 2" in d else "sonnet")
            self.assertIsNotNone(got, d)
            self.assertIn("build-chain.py", got)

    def test_a_fix_is_sensitive_by_its_finding_not_by_the_phase(self):
        # v4.86.0: fixes in a sign-in phase for toast wrap or a breakpoint carried "sensitive: sign-in files in phase".
        for d in ("Fix agent (attempt 1: toast wrap; sensitive: sign-in files in phase)",
                  "Fix agent (attempt 1, sensitive: phase is auth)", "Fix round 2 (sensitive phase: login)",
                  "Fix agent (attempt 1: F2, sensitive: E2E test for the whole-day break)",
                  "Fix agent (cause: F1; sensitive: layout in the payments phase)"):
            got = self.reason(d)
            self.assertIsNotNone(got, d)
            self.assertIn("finding", got)
        for d in ("Fix agent (attempt 1, sensitive: SQL: F2)", "Fix agent (attempt 1: F4; sensitive: session cookie flags)",
                  "Fix agent (attempt 2, sensitive: password reset token)", "Fix agent (attempt 1, sensibel: Gesundheitsdaten)",
                  "Fix agent (cause, sensitive: sign-in: F1)"):
            self.assertIsNone(self.reason(d, "opus" if "attempt 2" in d or "cause" in d else "sonnet"), d)
        # the Implementer of a sensitive phase keeps any subject (lean.md)
        self.assertIsNone(self.reason("Implement Phase 4 (sensitive: working time rules in phase)", "opus"))

    def test_a_sensitive_finding_keeps_claude_however_it_is_worded(self):
        # Codex review of v4.86.0: web security subjects, a numbered phase, and the subject ends at the next field.
        for d in ("Fix agent (attempt 1, sensitive: XSS in comment renderer)", "Fix agent (attempt 1, sensitive: CSRF on invite flow)",
                  "Fix agent (attempt 1, sensitive: OAuth callback in phase 4)", "Fix agent (attempt 1, sensitive: passkey check)",
                  "Fix agent (attempt 1, sensitive: SQL injection, F2)"):
            self.assertIsNone(self.reason(d), d)
        for d in ("Fix agent (attempt 1, sensitive: toast color, attempt 1: payment fixture label)",
                  "Fix agent (cause: F1, critical: root cause in the auth phase)"):
            self.assertIsNotNone(self.reason(d, "opus" if "cause" in d else "sonnet"), d)

    def test_chain_route_wording(self):
        self.assertIsNone(self.reason("Fix agent (attempt 1: F2; build chain route: claude)"))

    def test_without_an_active_phase_only_phase_work_counts(self):
        repo = os.path.join(self.tmp.name, "repo")
        subprocess.run(["git", "init", "-q", "-b", "phase-4", repo], check=True)
        def roadmap(line):
            with open(os.path.join(repo, "ROADMAP.md"), "w") as fh:
                fh.write(line + "\n")
        roadmap("- [ ] Phase 4 — Export")
        self.assertIsNone(self.reason("Implement the CSV export", cwd=repo))
        self.assertIsNone(self.reason("Fix typo in README", cwd=repo))
        self.assertIsNotNone(self.reason("Implement Phase 4: CSV export", cwd=repo))
        roadmap("- [~] Phase 4 — Export @claim:phase-4@2026-01-01")
        self.assertIsNotNone(self.reason("Implement the CSV export", cwd=repo))

    def test_runner_and_triage_stay_free(self):
        for d in ("Test runner: implement phase 4 suite", "Log triage phase 4: fix round 2"):
            self.assertIsNone(self.reason(d, "haiku"), d)

    def test_broken_helper_keeps_the_model_rule(self):
        alone = os.path.join(self.tmp.name, "agent-model-check.py")
        shutil.copy(HOOK, alone)
        out = subprocess.run([sys.executable, alone], input=json.dumps({**call(description="Implement Phase 4", prompt="x"),
                             "transcript_path": self.transcript}), capture_output=True, text=True)
        self.assertIn("haiku|sonnet|opus|fable", out.stdout)

    def test_only_dev_sessions_and_the_main_session(self):
        plain = os.path.join(self.tmp.name, "plain.jsonl")
        with open(plain, "w") as fh:
            fh.write('{"type":"user","message":"read /skills/dev-tools"}\n')
        self.assertIsNone(self.reason("Implement Phase 4", transcript_path=plain))
        self.assertIsNone(self.reason("Implement Phase 4", transcript_path="/nonexistent"))
        self.assertIsNone(self.reason("Implement Phase 4", agent_id="a1"))

    def test_missing_model_and_missing_reason_come_in_one_answer(self):
        got = self.reason("Implement Phase 4", m="")
        self.assertIn("haiku|sonnet|opus|fable", got)
        self.assertIn("build-chain.py", got)


class SensitiveImplementer(unittest.TestCase):
    """v4.75.0: lean.md builds a sensitive phase on the capable tier; the hook denied opus there."""

    def denied(self, d, m):
        return run(call(description=d, prompt="x", model=m))[1] is not None

    def test_opus_with_a_named_sensitive_subject(self):
        for d in ("Implement Phase 3 (sensitive: deploy)", "Implementer 3 (capable: touches auth and CI files)",
                  "Implement Phase 3.2 (capable: SQL over personal data)", "Implement password fix (sensitive: auth)"):
            self.assertFalse(self.denied(d, "opus"), d)
            self.assertTrue(self.denied(d, "fable"), d)

    def test_opus_without_one_stays_denied(self):
        for d in ("Implement Phase 4", "Implement Phase 4 (capable tier)", "Implementer (sensitive phase)",
                  "Implement Task 3 (capable: long text)", "Implement M3 migration",
                  "Implement Phase 4 (not sensitive: auth untouched)",
                  "Fix agent (attempt 1, sensitive: SQL: F2)", "Implementer fix round 1 (sensitive: auth)",
                  # "7 attempt 1" was read as a seventh attempt
                  "Fix round 7 attempt 1: export snapshot", "Fix round 4, 3.2-10 attempt 1",
                  "Fix review (sensitive: auth)"):
            self.assertTrue(self.denied(d, "opus"), d)


class FableBrake(unittest.TestCase):
    """v4.87.0 (owner 2026-12-14, "Fable nur für Heikles + Limit"): effort at most high, xhigh only for a Security
    review of a sensitive subject; the third fix dispatch of one `kind:` waits for a root-cause pass."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.transcript = os.path.join(self.tmp.name, "s.jsonl")
        with open(self.transcript, "w") as fh:
            fh.write('{"name":"Skill","input":{"skill":"dev","args":"next 4"}}\n')
        for name, sub in (("DEV_LEAD_EDIT_STATE", "state"), ("DEV_FIX_KINDS_STATE", "kinds")):
            old = os.environ.get(name)
            os.environ[name] = os.path.join(self.tmp.name, sub)
            self.addCleanup(lambda n=name, o=old: os.environ.pop(n) if o is None else os.environ.__setitem__(n, o))

    def reason(self, d, m="opus", session="s1", **inp):
        code, out = run({**call(description=d, prompt="x", model=m, **inp), "transcript_path": self.transcript,
                         "session_id": session})
        self.assertEqual(code, 0)
        return out["hookSpecificOutput"]["permissionDecisionReason"] if out else None

    def test_effort_max_is_always_denied(self):
        for d, m in (("Security review (critical: health data)", "fable"), ("Plan phase 3", "opus"), ("d", "sonnet")):
            self.assertIn("Effort at most `high`", self.reason(d, m, effort="max"))

    def test_xhigh_only_for_a_security_review_of_a_sensitive_subject(self):
        for d in ("Security review (critical: health data)", "Gate: Security review (critical: sign-in)",
                  "Security review (critical: payroll and personnel data)"):
            for m in ("fable", "opus"):
                self.assertIsNone(self.reason(d, m, effort="xhigh"), (d, m))
        for d, m in (("Root-cause pass (critical: sign-in)", "fable"), ("Root-cause pass on hint tap areas", "opus"),
                     ("Fix agent (attempt 3, sensitive: payments: F3)", "fable"), ("Security review (critical: UI)", "fable"),
                     ("Spec checker with Domain model (critical: payroll)", "fable"), ("Security review", "opus")):
            self.assertIn("Effort at most `high`", self.reason(d, m, effort="xhigh"), (d, m))
        for e in ("high", "medium", None):
            extra = {"effort": e} if e else {}
            self.assertIsNone(self.reason("Root-cause pass (critical: sign-in)", "fable", **extra))

    def test_codex_review_findings(self):
        # numbered or phased Security review of a sensitive subject keeps xhigh
        for d in ("4.4 Security review (critical: sign-in)", "Phase 7 Security review (critical: payments)"):
            self.assertIsNone(self.reason(d, "fable", effort="xhigh"), d)
        # session-cookie vocabulary and an auth-guard bypass are sign-in subjects
        for d in ("Security review (critical: session cookie rotation)", "Root-cause pass (critical: auth-guard bypass)"):
            self.assertIsNone(self.reason(d, "fable"), d)
        # a fable call without its own effort inherits the session's: denied
        self.assertIn("names its `effort`", self.reason("Security review (critical: sign-in)", "fable", effort=None))

    def test_kind_marker_counting_edges(self):
        # F-ids are not part of the kind; a fix "after root-cause pass" is the cause fix: neither counted nor a reset;
        # "continued failures" is a new dispatch, only a trailing ", continued" is not
        self.assertIsNone(self.reason("Fix agent (attempt 1, sensitive: sign-in: F1; kind: utc-dates — F7)", "sonnet"))
        self.assertIsNone(self.reason("Fix agent (attempt 1, sensitive: sign-in: F2; kind: utc-dates — F8)", "sonnet"))
        self.assertIsNone(self.reason("Fix agent (sensitive: sign-in: F2, after root-cause pass; kind: utc-dates)", "opus"))
        self.assertIn("DEV-SAME-KIND", self.reason("Fix agent (attempt 1, sensitive: sign-in: F3; kind: utc-dates, continued failures)", "sonnet"))

    def test_third_fix_dispatch_of_one_kind_needs_a_root_cause_pass(self):
        first = "Fix agent (attempt 1, sensitive: sign-in: F1; kind: tap-overlap)"
        self.assertIsNone(self.reason(first, "sonnet"))
        self.assertIsNone(self.reason("Fix agent (attempt 1, sensitive: sign-in: F4; kind: Tap overlap)", "sonnet"))
        got = self.reason("Fix agent (attempt 1, sensitive: sign-in: F7; kind: tap overlap)", "sonnet")
        self.assertIn("DEV-SAME-KIND", got)
        self.assertIn("Root-cause pass (kind: tap-overlap)", got)
        # another kind, another session: their own counts
        self.assertIsNone(self.reason("Fix agent (attempt 1, sensitive: sign-in: F8; kind: utc-dates)", "sonnet"))
        self.assertIsNone(self.reason("Fix agent (attempt 1, sensitive: sign-in: F7; kind: tap-overlap)", "sonnet", session="s2"))
        # the pass resets its kind; the fix at the cause and a continued dispatch are not counted
        self.assertIsNone(self.reason("Root-cause pass (kind: tap-overlap)", "opus"))
        self.assertIsNone(self.reason("Fix agent (cause, sensitive: sign-in: F7; kind: tap-overlap)", "opus"))
        self.assertIsNone(self.reason("Fix agent (attempt 1, sensitive: sign-in: F9; kind: tap-overlap)", "sonnet"))
        self.assertIsNone(self.reason("Fix agent (attempt 2, sensitive: sign-in: F9; kind: tap-overlap), continued", "opus"))
        self.assertIsNone(self.reason("Fix agent (attempt 1, sensitive: sign-in: F10; kind: tap-overlap)", "sonnet"))
        self.assertIn("DEV-SAME-KIND", self.reason("Fix agent (attempt 1, sensitive: sign-in: F11; kind: tap-overlap)", "sonnet"))

    def test_kind_is_counted_only_for_fix_dispatches_of_a_dev_phase(self):
        for _ in range(4):
            self.assertIsNone(self.reason("Fix review round 2 (kind: tap-overlap)", "sonnet"))
            self.assertIsNone(self.reason("Security review (critical: sign-in; kind: token-leak)", "fable"))
        self.transcript = os.path.join(self.tmp.name, "plain.jsonl")      # no /dev in this session: nothing is counted
        with open(self.transcript, "w") as fh:
            fh.write('{"name":"Read","input":{}}\n')
        for _ in range(4):
            self.assertIsNone(self.reason("Fix agent (attempt 3: F3; kind: utc)", "opus", session="s3"))


class PrueflastBrake(unittest.TestCase):
    """v4.100.0: real runs of 2026-12-16 kept patching past attempt 3 (descriptions `Fix agent (attempt 4)` up to
    `(attempt 8)`, the round number used as the attempt) and dispatched review sweeps as forks, which inherit the
    session model (fable) and its full context."""

    setUp = BuildChainFirst.setUp
    reason = BuildChainFirst.reason

    def test_a_fourth_attempt_goes_to_the_root_cause_pass(self):
        for d in ("Fix agent (attempt 4) Phase 43.1 round 4 (sensitive: SQL)",
                  "Fix agent (attempt 8) Phase 43.1 round 8 kind: queue-collision (sensitive: SQL)",
                  "Fix agent (attempt 4: F2 EXPLAIN test checker) round 6", "Fix agent (5th attempt: F2; sensitive: SQL)"):
            for m in ("sonnet", "opus"):
                got = self.reason(d, m)
                self.assertIsNotNone(got, (d, m))
                self.assertIn("DEV-ATTEMPT-4", got)
                self.assertIn("Root-cause pass", got)
                self.assertIn("a new finding is attempt 1", got)

    def test_attempts_up_to_three_and_the_cause_fix_pass(self):
        for d, m in (("Fix agent (attempt 3: F3; sensitive: SQL)", "opus"), ("Fix agent (attempt 2, sensitive: SQL: F3)", "opus"),
                     ("Fix round 11 (attempt 3: source guards re-opened thrice)", "opus"),
                     ("Fix agent (cause, sensitive: SQL: F7; attempt 4)", "opus"),
                     ("Fix review round 5 (attempt 4 of F2)", "sonnet"), ("Root-cause pass (critical: health data, F2 after attempt 4)", "fable")):
            got = self.reason(d, m)
            self.assertTrue(got is None or "DEV-ATTEMPT-4" not in got, (d, got))

    def test_a_fourth_attempt_outside_dev_is_not_judged(self):
        self.transcript = os.path.join(self.tmp.name, "plain.jsonl")
        with open(self.transcript, "w") as fh:
            fh.write('{"name":"Read","input":{}}\n')
        self.assertIsNone(self.reason("Fix agent (attempt 4: F3)", "opus"))

    def test_a_fork_in_a_dev_session_is_denied(self):
        for d in ("Server actions authz sweep", "Infra and CI security sweep", "Fix review round 2"):
            code, out = run({**call(description=d, prompt="x", subagent_type="fork"), "transcript_path": self.transcript})
            self.assertEqual(code, 0)
            got = out["hookSpecificOutput"]["permissionDecisionReason"]
            self.assertIn("DEV-FORK", got)
            self.assertIn("general-purpose", got)

    def test_a_fork_elsewhere_passes(self):
        plain = os.path.join(self.tmp.name, "plain.jsonl")
        with open(plain, "w") as fh:
            fh.write('{"name":"Read","input":{}}\n')
        for extra in ({"transcript_path": plain}, {}, {"transcript_path": self.transcript, "agent_id": "a1"}):
            code, out = run({**call(description="sweep", prompt="x", subagent_type="fork"), **extra})
            self.assertEqual((code, out), (0, None), extra)


class SparModus(unittest.TestCase):
    """v4.107.0 (owner 2026-12-17, "Fable-Sicherheitsprüfung, Hauptsitzungen auf Sonnet"): a Security review in a fix
    round is capable (opus) even for a sensitive subject; fable only at Step A and once as `Security review — final`.
    The post-gate handoff (push, PR, CI wait) is standard tier."""

    def reason(self, d, m):
        code, out = run(call(description=d, prompt="x", model=m))
        self.assertEqual(code, 0)
        return out["hookSpecificOutput"]["permissionDecisionReason"] if out else None

    def test_fable_security_review_in_a_fix_round_is_denied(self):
        for d in ("Security review (round 3, critical: health data)", "Security review (fix round 2, critical: sign-in)",
                  "Gate: Security review (round 7, sensitive: payments)", "Security review (Fixrunde 4, critical: health data)"):
            got = self.reason(d, "fable")
            self.assertIn("DEV-SECURITY-ROUND", got or "", d)

    def test_opus_security_review_in_a_fix_round_passes(self):
        for d in ("Security review (round 3, capable: health data)", "Security review (fix round 2, capable: sign-in)"):
            self.assertIsNone(self.reason(d, "opus"), d)

    def test_step_a_and_final_security_review_keep_fable(self):
        for d in ("Security review (critical: health data)", "Security review — final (critical: health data)",
                  "Security review final (critical: sign-in)"):
            self.assertIsNone(self.reason(d, "fable"), d)

    def test_post_gate_handoff_is_standard(self):
        for m in ("opus", "fable"):
            self.assertIn("models.md", self.reason("Post-gate handoff (phase 9)", m) or "")
        self.assertIsNone(self.reason("Post-gate handoff (phase 9)", "sonnet"))


if __name__ == "__main__":
    unittest.main()

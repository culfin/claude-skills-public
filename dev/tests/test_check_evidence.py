"""Tests for scripts/check-evidence.py — stale or missing gate evidence must be caught.

    cd dev/tests && python3 -m unittest test_check_evidence
"""
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("check_evidence", HERE.parent / "scripts" / "check-evidence.py")
ce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ce)


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        (self.root / "a.txt").write_text("one\n")
        git(self.root, "add", "a.txt")
        git(self.root, "commit", "-qm", "init")
        (self.root / "a.txt").write_text("two\n")          # the phase's change, uncommitted

    def tearDown(self):
        self.tmp.cleanup()

    def state(self, lines):
        (self.root / "STATE.md").write_text(
            "# State\n\n## Quality Gate — Phase 3: Login\n" + "\n".join(lines) + "\n\n## Context\n- [x] unrelated\n")

    def run_check(self, before_commit=False):
        return ce.check(self.root, self.root / "STATE.md", before_commit=before_commit)

    def sid(self):
        return ce.state_id(self.root)

    def summary(self, found, criticals, criteria="C1 met (t1)"):
        (self.root / ".dev").mkdir(exist_ok=True)
        (self.root / "docs" / "gates").mkdir(parents=True, exist_ok=True)
        phase = self.root / ".dev" / "phase-31.md"
        phase.write_text(f"# Phase 31\n\n## Quality Gate — Phase 31: x\n- [x] Diff review — 0 critical @{self.sid()}\n")
        (self.root / "docs" / "gates" / "phase-31.md").write_text(
            f"## Gate summary — Phase 31: x\n- Tier: small — 3 files\n- Found: {found}\n- Criteria: {criteria}\n"
            f"- Criticals: {criticals}\n")
        return phase

    def test_gate_summary_counts_every_critical(self):
        # v4.18.0 RED: 174 gate summaries; Spec checker test gaps were often written as "0 critical" or notes.
        ok = self.summary("2 critical + 1 notes (Diff review: 1, Spec checker: 1)",
                          "Diff review — race in save; Spec checker — C2 untested",
                          "C1 met (t1); C2 untested → test added")
        self.assertEqual(ce.summary_problems(ok), [])
        short = self.summary("1 critical + 0 notes", "Diff review — race in save; Spec checker — C2 untested")
        self.assertTrue(any("Found says 1 critical, Criticals lists 2" in p for p in ce.summary_problems(short)))
        gap = self.summary("0 critical + 1 notes (Spec checker: test gap as note)", "none",
                           "C1 met (t1); C2 untested → test added")
        self.assertTrue(any("untested" in p and "Spec checker" in p for p in ce.summary_problems(gap)))
        self.assertTrue(any("gate summary" in p for p in ce.check(self.root, gap)))

    def test_gate_summary_entries_split_only_between_findings(self):
        # Final review: a `;` inside an entry or "None — 0" were miscounted.
        semi = self.summary("1 critical + 0 notes", "Diff review — save() drops rows; see a.py:3; b.py:4")
        self.assertEqual(ce.summary_problems(semi), [])
        none = self.summary("0 critical + 2 notes", "None — 0 criticals")
        self.assertEqual(ce.summary_problems(none), [])
        step_d = self.summary("2 critical (Step D too) + 0 notes", "Diff review — race; Step D — e2e red on login")
        self.assertEqual(ce.summary_problems(step_d), [])

    def test_quality_register_is_bookkeeping_and_checked_when_present(self):
        # Step B writes the register after Step A ticked its items: that must not make them stale.
        phase = self.summary("0 critical + 1 notes", "none")
        before = self.sid()
        reg = self.root / "docs" / "quality" / "register.jsonl"
        reg.parent.mkdir(parents=True)
        entry = {"id": "31-1", "key": "form-a11y-wiring", "class": "F", "priority": "P1", "at": ["src/a.tsx:3"],
                 "text": "error not announced", "seen": [{"by": "phase 31", "date": "2026-12-05"}], "status": "open"}
        reg.write_text(json.dumps(entry) + "\n")
        self.assertEqual(self.sid(), before)
        self.assertEqual(ce.register_problems(phase), [])
        self.assertEqual(ce.check(self.root, phase), [])
        reg.write_text(json.dumps(dict(entry, priority="P3")) + "\n")
        self.assertEqual(ce.register_problems(phase),
                         ["register: 31-1: priority P3 but class F is P1 (quality-register.py check)"])
        # No register (every project before it): nothing to check.
        reg.unlink()
        self.assertEqual(ce.register_problems(phase), [])

    def test_legacy_design_and_motion_items_still_close(self):
        # v4.18.0 removed both from the gate; checklists written before keep them and must still pass.
        i = self.sid()
        self.state([f"- [x] Diff review — 0 critical @{i}",
                    "- [x] Design detector — skipped: engine not built",
                    "- [x] Motion review — 0 critical @0123456789ab",
                    f"- [x] Fix review — 0 critical @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_old_gate_summary_without_criticals_line_is_not_checked(self):
        phase = self.summary("0 critical", "none")
        g = self.root / "docs" / "gates" / "phase-31.md"
        g.write_text("\n".join(l for l in g.read_text().splitlines() if not l.startswith("- Criticals:")) + "\n")
        self.assertEqual(ce.summary_problems(phase), [])

    def test_all_checked_with_current_id_passes(self):
        i = self.sid()
        self.state([f"- [x] Diff review — 0 critical @{i}", f"- [x] Typecheck + lint + tests — 412 passed @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_test_item_without_a_count_is_rejected(self):
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — all green @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1)
        self.assertIn("no test count: Typecheck + lint + tests", problems[0])

    def test_zero_tests_is_not_green(self):
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 0 errors, 0 passed @{i}",
                    f"- [x] E2E Tests — unit 12 passed, e2e 0 tests passed @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("no test count" in p for p in problems))

    def test_counts_per_suite_and_no_tests_configured_pass(self):
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 0 errors, vitest 412 passed, pytest 9 tests passed @{i}",
                    f"- [x] E2E Tests — no tests configured @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_count_rule_applies_only_to_test_items(self):
        i = self.sid()
        self.state([f"- [x] Production Build — ok @{i}", f"- [x] Diff review — 0 critical @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_change_after_check_makes_it_stale(self):
        i = self.sid()
        self.state([f"- [x] Diff review — 0 critical @{i}"])
        (self.root / "a.txt").write_text("three\n")
        problems = self.run_check()
        self.assertEqual(len(problems), 1)
        self.assertIn("stale", problems[0])

    def test_new_untracked_file_changes_the_state(self):
        i = self.sid()
        (self.root / "b.txt").write_text("new\n")
        self.assertNotEqual(i, self.sid())

    def test_ignored_files_do_not_change_the_state(self):
        (self.root / ".gitignore").write_text("build/\n")
        i = self.sid()
        (self.root / "build").mkdir()
        (self.root / "build" / "out.js").write_text("x")
        self.assertEqual(i, self.sid())

    def test_committing_the_checked_content_keeps_the_id(self):
        i = self.sid()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "chore: quality gate — Phase 3 [gate-pass]")
        self.assertEqual(i, self.sid())

    def test_writing_the_checklist_does_not_change_the_state(self):
        i = self.sid()
        self.state([f"- [x] Diff review — 0 critical @{i}"])
        (self.root / "ROADMAP.md").write_text("- [x] Phase 3\n")
        self.assertEqual(i, self.sid())

    def test_bookkeeping_files_in_a_subdirectory_do_not_change_the_state(self):
        # Monorepo: the app keeps STATE.md/ROADMAP.md next to its own code, not at the root.
        (self.root / "apps" / "web").mkdir(parents=True)
        (self.root / "apps" / "web" / "STATE.md").write_text("# State\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "add app state")
        i = self.sid()
        (self.root / "apps" / "web" / "STATE.md").write_text("# State\n\n- [x] Diff review\n")
        (self.root / "apps" / "web" / "ROADMAP.md").write_text("- [!] Phase 3\n")
        self.assertEqual(i, self.sid())

    def test_state_id_leaves_the_index_alone(self):
        before = git(self.root, "status", "--porcelain")
        self.sid()
        self.assertEqual(before, git(self.root, "status", "--porcelain"))

    def test_missing_id_is_reported(self):
        self.state(["- [x] Diff review — 0 critical"])
        self.assertIn("no @state", self.run_check()[0])

    def test_missing_evidence_is_reported(self):
        self.state([f"- [x] Diff review @{self.sid()}"])
        self.assertIn("no evidence", self.run_check()[0])

    def test_open_item_blocks_completion(self):
        i = self.sid()
        self.state([f"- [x] Diff review — 0 critical @{i}", "- [ ] E2E Tests"])
        self.assertIn("open", self.run_check()[0])

    def test_before_commit_allows_only_the_gate_commit_open(self):
        i = self.sid()
        self.state([f"- [x] Diff review — 0 critical @{i}", "- [ ] Gate commit"])
        self.assertEqual(self.run_check(before_commit=True), [])
        self.assertEqual(self.run_check(before_commit=False), ["open: Gate commit"])

    def v2_checklist(self, i):
        # A `[!]` phase written by /dev v2: items v3 has no step for, CI status check still open.
        return ["- [x] /simplify — 2 edits @" + i, "- [x] Change review — 0 critical @" + i,
                "- [ ] Bug hunt (phase scope)", f"- [x] Performance review (phase scope) — ok @{i}",
                f"- [x] Spec checker (5c-v) — 0 gaps @{i}", f"- [x] Typecheck + lint + tests — 412 passed @{i}",
                f"- [x] Production Build — ok @{i}", "- [ ] Gate summary (STATE.md)", "- [ ] Gate commit",
                "- [ ] CI status check"]

    def test_v2_checklist_is_reported_for_rebuild(self):
        self.state(self.v2_checklist(self.sid()))
        for before_commit in (True, False):
            with self.subTest(before_commit=before_commit):
                old = [x for x in self.run_check(before_commit) if x.startswith("pre-v3 item:")]
                self.assertEqual(len(old), 4, old)
                for name in ("/simplify", "Change review", "Bug hunt", "CI status check"):
                    self.assertTrue(any(name in x for x in old), name)
                self.assertTrue(all("write the checklist anew per gate.md" in x and "rerun its checked items" in x
                                    for x in old))

    def test_rebuilt_v2_checklist_passes(self):
        # A checklist written anew per gate.md "Gate Checklist" passes once its items carry evidence.
        i = self.sid()
        rebuilt = ["- [ ] Diff review", f"- [x] Spec checker — 0 gaps @{i}",
                   f"- [x] Typecheck + lint + tests — 412 passed @{i}", f"- [x] Production Build — ok @{i}",
                   "- [ ] Gate summary (STATE.md)", "- [ ] Gate commit"]
        self.state(rebuilt)
        self.assertEqual(self.run_check(before_commit=True), ["open: Diff review", "open: Gate summary (STATE.md)"])
        rebuilt[0] = f"- [x] Diff review — 0 critical @{i}"
        rebuilt[4] = f"- [x] Gate summary (STATE.md) — written @{i}"
        self.state(rebuilt)
        self.assertEqual(self.run_check(before_commit=True), [])
        rebuilt[5] = f"- [x] Gate commit — abc1234 @{i}"
        self.state(rebuilt)
        self.assertEqual(self.run_check(), [])

    def test_phase_check_ignores_a_ci_repair_checklist(self):
        # A CI repair of Phase 2 lands while Phase 3 is in its gate: each check reads its own section.
        i = self.sid()
        (self.root / "STATE.md").write_text(
            "## Quality Gate — Phase 3: Login\n"
            f"- [x] Diff review — 0 critical @{i}\n- [ ] Gate commit\n\n"
            "## Quality Gate — Phase 2: Signup (CI repair)\n- [ ] Fix review\n- [ ] Production Build\n")
        self.assertEqual(self.run_check(before_commit=True), [])
        self.assertEqual(ce.check(self.root, self.root / "STATE.md", before_commit=True, repair=True),
                         ["open: Fix review", "open: Production Build"])

    def test_repair_without_repair_checklist_is_reported(self):
        self.state([f"- [x] Diff review — 0 critical @{self.sid()}"])
        problems = ce.check(self.root, self.root / "STATE.md", repair=True)
        self.assertEqual(len(problems), 1)
        self.assertIn("no CI-repair checklist", problems[0])

    def test_items_outside_the_gate_section_are_ignored(self):
        self.state([f"- [x] Diff review — ok @{self.sid()}"])
        self.assertEqual(self.run_check(), [])

    def test_skipped_optional_check_is_closed_and_reported_as_skipped(self):
        i = self.sid()
        self.state([f"- [x] Diff review — 0 critical @{i}",
                    "- [x] Polish review — skipped: vibepolish not installed",
                    f"- [x] UX review — skipped: ux-ui-design not installed @{i}",
                    "- [x] Tech-Stack Review: shadcn — skipped: skill not installed",
                    "- [x] Second opinion: codex diff — skipped: quota-exhausted"])
        self.assertEqual(self.run_check(), [])
        self.assertEqual(ce.skipped(self.root / "STATE.md"),
                         [("Polish review", "vibepolish not installed"),
                          ("UX review", "ux-ui-design not installed"),
                          ("Tech-Stack Review: shadcn", "skill not installed"),
                          ("Second opinion: codex diff", "quota-exhausted")])

    def test_skipped_item_survives_a_later_code_change(self):
        self.state(["- [x] Polish review — skipped: vibepolish not installed"])
        (self.root / "a.txt").write_text("three\n")
        self.assertEqual(self.run_check(), [])

    def test_mandatory_check_cannot_be_skipped(self):
        self.state(["- [x] Typecheck + lint + tests — skipped: took too long"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1)
        self.assertIn("not skippable", problems[0])
        self.assertEqual(ce.skipped(self.root / "STATE.md"), [])

    def test_skip_without_reason_is_reported(self):
        self.state(["- [x] Polish review — skipped:"])
        self.assertIn("no reason", self.run_check()[0])

    def test_open_skipped_item_still_blocks(self):
        self.state(["- [ ] Polish review — skipped: vibepolish not installed"])
        self.assertIn("open", self.run_check()[0])

    def test_cli_prints_skipped_not_passed(self):
        self.state([f"- [x] Diff review — 0 critical @{self.sid()}",
                    "- [x] Polish review — skipped: vibepolish not installed"])
        run = subprocess.run(["python3", str(HERE.parent / "scripts" / "check-evidence.py"), "check", "STATE.md"],
                             cwd=self.root, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("skipped: Polish review — vibepolish not installed", run.stdout)
        self.assertIn("1 skipped, not passed", run.stdout)

    def test_ux_and_polish_review_can_be_skipped(self):
        self.state(["- [x] UX review — skipped: skill not installed",
                    "- [x] Polish review — skipped: skill not installed"])
        self.assertEqual(self.run_check(), [])

    def test_skippable_list_matches_gate_md(self):
        text = (HERE.parent / "gate.md").read_text()
        rule = text.split("**Skipped is closed, never passed.** Only", 1)[1].split("may be closed as", 1)[0]
        names = [n.strip().lower() for n in rule.replace(" and ", ", ").replace("items", "").split(",") if n.strip()]
        self.assertIn("ux review", names)
        for name in names:
            self.assertIn(name, ce.SKIPPABLE, name)

    def test_review_items_are_the_step_a_analyses(self):
        text = (HERE.parent / "gate.md").read_text()
        step_a = text.split("<!-- Step A, always -->", 1)[1].split("<!-- Steps B and C", 1)[0]
        items = [line.split("]", 1)[1].split("<!--")[0].strip().lower()
                 for line in step_a.splitlines() if line.startswith("- [ ]")]
        items = ["tech-stack review" if i.startswith("tech-stack review") else i for i in items]
        self.assertEqual(sorted(set(items)), sorted(set(ce.REVIEW_ITEMS) - set(ce.LEGACY) - set(ce.SLIM_REVIEW)))

    CI_YML = ("name: CI\non:\n  pull_request:\n  push:\n    branches: [main]\njobs:\n  test:\n    runs-on: x\n"
              "    steps: [{run: pnpm test}]\n  build:\n    name: Production build\n    runs-on: x\n")

    def workflow(self, text=None, name="ci.yml"):
        (self.root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        (self.root / ".github" / "workflows" / name).write_text(text or self.CI_YML)

    def test_full_run_in_ci_is_valid_test_evidence(self):
        # Owner 2026-12-08 (shared machine overloaded): full suites and builds run in the PR's CI, locally only
        # what the diff reaches; the evidence names the CI job, the merge waits for it green.
        self.workflow()
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI test @{i}",
                    f"- [x] Production Build — full: CI Production build @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_full_run_in_ci_of_an_old_gate_names_a_sha(self):
        self.workflow()
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI 1a2b3c4 @{i}"])
        try:
            ce.AS_OF = "2026-12-08"
            self.assertEqual(self.run_check(), [])
        finally:
            ce.AS_OF = None
        self.assertTrue(any("1a2b3c4" in p for p in self.run_check()))  # a new gate names the job

    def test_full_run_in_ci_names_the_check_run_name(self):
        # A job with `name:` reports its check run under that name; the merge helper looks for it there.
        self.workflow()
        i = self.sid()
        self.state([f"- [x] Production Build — full: CI build @{i}"])
        self.assertTrue(any("build" in p and "Production build" in p for p in self.run_check()))
        self.workflow("on: [pull_request]\njobs:\n  b:\n    name: Build (release)\n    runs-on: x\n")
        i = self.sid()
        for job in ("Build (release)", "Build"):
            self.state([f"- [x] Production Build — full: CI {job}, 0 warnings @{i}"])
            self.assertEqual(self.run_check(), [], job)

    def test_workflow_forms(self):
        ok = ("on: [push, pull_request]\n", "on:\n  - push\n  - pull_request\n",
              "on:\n  push:\n    branches: ['**']\n", "on:\n  pull_request:\n    types: [opened, synchronize]\n",
              "on: {pull_request: {}}\n")
        ok += ("on:\n  pull_request:\n    branches:\n      - main\n", "on:\n  push:\n    branches:\n      - '**'\n",
               "on:\n  pull_request:\n    types:\n      - opened\n")
        bad = ("on:\n  pull_request_review:\n", "on:\n  pull_request_target:\n",
               "on:\n  push:\n    branches: [main]\n    paths: ['src/**']\n", "on:\n  push:\n    branches: ['feature/**']\n",
               "on:\n  pull_request:\n    types:\n      - closed\n",
               "on:\n  pull_request:\n    types: [closed]\n", "on: {push: {branches: [main]}}\n",
               "on:\n  workflow_dispatch:\n")
        for text in ok:
            self.assertTrue(ce.checks_branches(text), text)
        for text in bad:
            self.assertFalse(ce.checks_branches(text), text)

    def test_a_matrix_name_without_parentheses_is_not_a_run_name(self):
        # `name: Test ${{ matrix.os }}` reports runs as `Test ubuntu-latest`: `Test` alone matches none of them.
        self.assertEqual(ce.ci_jobs("jobs:\n  t:\n    name: Test ${{ matrix.os }}\n    runs-on: x\n"), set())
        self.assertEqual(ce.ci_jobs("jobs:\n  t:\n    name: Test (${{ matrix.os }})\n    runs-on: x\n"),
                         {"Test (${{ matrix.os }})", "Test"})

    def test_no_ci_this_run_rules_out_a_ci_full_run(self):
        self.workflow()
        i = self.sid()
        (self.root / "STATE.md").write_text(
            "# State\n\n## Quality Gate — Phase 3: Login\n"
            f"- [x] Typecheck + lint + tests — 37 passed; full: CI test @{i}\n\n## CI\n- no CI this run\n")
        self.assertTrue(any("no CI this run" in p for p in self.run_check()))

    def test_full_run_in_ci_needs_a_workflow(self):
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI test @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("no workflow", problems[0])
        self.assertIn("heavy run", problems[0])

    def test_full_run_in_ci_needs_a_job_that_exists(self):
        self.workflow()
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI unit-tests @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("unit-tests", problems[0])
        self.assertIn("jobs that do: Production build, test", problems[0])  # names the jobs that run on a PR

    def test_full_run_in_ci_needs_a_workflow_that_checks_the_branch(self):
        # A workflow that runs only after the merge (push to main, a schedule) proves nothing before it.
        self.workflow("on:\n  push:\n    branches: [main]\n  schedule: [{cron: '0 3 * * *'}]\njobs:\n  test:\n"
                      "    runs-on: x\n")
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI test @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("pull request", problems[0])

    def test_push_without_branch_filter_checks_the_branch(self):
        self.workflow("on: [push]\njobs:\n  test:\n    runs-on: x\n")
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI test @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_no_related_tests_counts_only_with_a_ci_run(self):
        self.workflow()
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 0 errors; no related tests; full: CI test @{i}"])
        self.assertEqual(self.run_check(), [])
        self.state([f"- [x] Typecheck + lint + tests — 0 errors; no related tests @{i}"])
        self.assertTrue(any("no test count" in p for p in self.run_check()))

    def test_no_related_tests_needs_the_ci_rule(self):
        # before the rule's date a test item still needs its count: the exemption came with the CI-job check
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 0 errors; no related tests; full: CI x @{i}"])
        try:
            ce.AS_OF = "2026-12-01"
            self.assertTrue(any("no test count" in p for p in self.run_check()))
        finally:
            ce.AS_OF = None

    def test_ci_evidence_rule_not_applied_to_older_gates(self):
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI 1a2b3c4 @{i}"])
        try:
            ce.AS_OF = "2026-12-01"
            self.assertEqual(self.run_check(), [])
        finally:
            ce.AS_OF = None

    # v4.53.3: a project's phase wrote `full: CI pending` for its E2E suite; its PR workflow runs only `test` and
    # `build` (E2E runs in the deploy chain after the merge). The gate passed it and the merge helper stopped later.
    PR_YML = "name: CI\non:\n  pull_request:\njobs:\n  test:\n    runs-on: x\n  build:\n    runs-on: x\n"
    AFTER_MERGE_YML = "name: Deploy\non:\n  push:\n    branches: [main]\njobs:\n  e2e:\n    runs-on: x\n"
    HEAVY_HINT = "machine.py heavy run <repo> --holder <branch> --wait-min 60 -- <command>"

    def gate_dates(self):
        """Today's gate (no --as-of) and the merge helper's check of a gate committed on v4.53.0's release day."""
        for as_of in (None, "2026-12-08"):
            ce.AS_OF = as_of
            try:
                yield as_of, self.run_check()
            finally:
                ce.AS_OF = None

    def test_reported_case_full_ci_pending_is_rejected_and_names_the_pr_jobs(self):
        self.workflow(self.PR_YML)
        self.workflow(self.AFTER_MERGE_YML, "deploy.yml")
        i = self.sid()
        self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI pending @{i}"])
        for as_of, problems in self.gate_dates():
            self.assertEqual(problems, [
                "E2E Tests: 'full: CI pending' is a placeholder, not a CI job — jobs that run on a pull request here: "
                "build, test. Name one only if it runs this suite; a suite the PR's CI does not run (e.g. E2E only "
                f"after the merge) runs locally under {self.HEAVY_HINT}, and its evidence is that run's count, "
                "never 'full: CI' (gate.md, \"Local or CI\")"], as_of)

    def test_empty_or_placeholder_ci_job_is_rejected(self):
        self.workflow(self.PR_YML)
        i = self.sid()
        for ev in ("full: CI", "full: CI;", "full: CI tbd", "full: CI TODO", "full: CI ?", "full: CI …",
                   "full: CI <job>", "full: CI: pending", "full: CI pending (after merge)", "Full: CI pending"):
            self.state([f"- [x] Typecheck + lint + tests — 37 passed; {ev} @{i}"])
            problems = self.run_check()  # an older gate: test_older_gates_keep_the_rules_of_their_date
            self.assertEqual(len(problems), 1, (ev, problems))
            self.assertIn("placeholder", problems[0], ev)
            self.assertIn("build, test", problems[0], ev)

    def test_ci_job_spelled_differently_is_rejected(self):
        # The merge helper waits only for `full: CI <job>` as written; another spelling would go unwaited.
        self.workflow(self.PR_YML)
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; Full: CI test @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("write it as 'full: CI test'", problems[0])

    def test_ci_job_that_runs_only_after_the_merge_is_rejected(self):
        self.workflow(self.PR_YML)
        self.workflow(self.AFTER_MERGE_YML, "deploy.yml")
        i = self.sid()
        self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI e2e @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("'full: CI e2e' is no job that runs on a pull request — jobs that do: build, test", problems[0])
        self.assertIn(self.HEAVY_HINT, problems[0])

    def test_ci_job_whose_if_excludes_pull_requests_is_rejected(self):
        # Same workflow, but the job (or the job it needs) runs only on main: no PR ever runs it.
        for job in ("  e2e:\n    if: github.ref == 'refs/heads/main'\n    runs-on: x\n",
                    "  e2e:\n    if: ${{ github.event_name == 'push' && success() }}\n    runs-on: x\n",
                    "  deploy:\n    if: github.ref_name == 'main'\n    runs-on: x\n"
                    "  e2e:\n    needs: [build, deploy]\n    runs-on: x\n",
                    "  deploy:\n    if: startsWith(github.ref, 'refs/tags/')\n    runs-on: x\n"
                    "  e2e:\n    needs:\n      - deploy\n    runs-on: x\n"):
            self.workflow("on:\n  pull_request:\n  push:\n    branches: [main]\njobs:\n  test:\n    runs-on: x\n"
                          "  build:\n    runs-on: x\n" + job)
            i = self.sid()
            self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI e2e @{i}"])
            problems = self.run_check()
            self.assertEqual(len(problems), 1, (job, problems))
            self.assertIn("jobs that do: build, test", problems[0], job)
        # A condition that can hold on a pull request keeps the job; so does a push to any branch.
        for wf in ("on: [pull_request]\njobs:\n  e2e:\n    if: github.event_name == 'pull_request' || "
                   "github.ref == 'refs/heads/main'\n    runs-on: x\n",
                   "on: [push]\njobs:\n  e2e:\n    if: github.event_name == 'push'\n    runs-on: x\n",
                   "on: [pull_request]\njobs:\n  d:\n    if: github.ref == 'refs/heads/main'\n    runs-on: x\n"
                   "  e2e:\n    needs: d\n    if: always()\n    runs-on: x\n"):
            self.workflow(wf)
            i = self.sid()
            self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI e2e @{i}"])
            self.assertEqual(self.run_check(), [], wf)

    def test_valid_ci_job_is_accepted(self):
        self.workflow(self.PR_YML)
        self.workflow(self.AFTER_MERGE_YML, "deploy.yml")
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI test @{i}",
                    f"- [x] Production Build — full: CI build @{i}"])
        for as_of, problems in self.gate_dates():
            self.assertEqual(problems, [], as_of)

    def test_every_ci_job_of_an_item_is_checked(self):
        self.workflow(self.PR_YML)
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — unit 3 passed; full: CI test; e2e 2 passed; full: CI e2e @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("'full: CI e2e'", problems[0])

    def test_reusable_workflow_jobs_count_under_their_check_run_name(self):
        # A caller job `e2e` with `uses:` reports `e2e / <callee job>`; both forms are what the merge helper waits for.
        self.workflow("on: [pull_request]\njobs:\n  e2e:\n    uses: ./.github/workflows/e2e-suite.yml\n")
        self.workflow("on:\n  workflow_call:\njobs:\n  run:\n    name: Playwright\n    runs-on: x\n", "e2e-suite.yml")
        i = self.sid()
        for job in ("e2e", "e2e / Playwright"):
            self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI {job} @{i}"])
            self.assertEqual(self.run_check(), [], job)
        self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI Playwright @{i}"])
        self.assertTrue(any("e2e / Playwright" in p for p in self.run_check()))

    def test_repo_without_workflows_rejects_full_ci_with_the_heavy_run_hint(self):
        i = self.sid()
        # today any job; an older gate (--as-of before the rule) only a placeholder the merge would wait for in vain
        for as_of, ev in ((None, "full: CI e2e"), ("2026-12-08", "full: CI pending")):
            self.state([f"- [x] E2E Tests — e2e 18 passed; {ev} @{i}"])
            ce.AS_OF = as_of
            try:
                problems = self.run_check()
            finally:
                ce.AS_OF = None
            self.assertEqual(len(problems), 1, (as_of, problems))
            self.assertIn("no workflow under .github/workflows/", problems[0])
            self.assertIn(self.HEAVY_HINT, problems[0])

    # --- review of v4.53.3 ---

    def test_a_name_ended_by_at_is_still_checked(self):
        # The merge helper stops the name at `@` too; `pending @ merge` must not slip past unchecked.
        self.workflow(self.PR_YML)
        i = self.sid()
        for ev, needle in (("full: CI pending @ merge", "placeholder"), ("full: CI e2e @main", "'full: CI e2e' is no job")):
            self.state([f"- [x] E2E Tests — e2e 18 passed; {ev} @{i}"])
            problems = self.run_check()
            self.assertEqual(len(problems), 1, (ev, problems))
            self.assertIn(needle, problems[0], ev)

    def e2e_job(self, cond, on="on:\n  pull_request:\n  push:\n    branches: [main]\n"):
        self.workflow(on + "jobs:\n  test:\n    runs-on: x\n  e2e:\n" + cond + "    runs-on: x\n")
        i = self.sid()
        self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI e2e @{i}"])
        return self.run_check()

    def test_if_forms_that_exclude_pull_requests(self):
        for cond in ("    if: github.event_name == 'push'\n", "    if: \"github.event_name == 'push'\"\n",
                     "    if: 'github.ref == ''refs/heads/main'''\n", "    if: ${{ github.event_name == 'push' }}\n",
                     "    if: 'refs/heads/main' == github.ref\n", "    if: ${{ 'push' == github.event_name }}\n",
                     "    if: >-\n      github.event_name == 'push' &&\n      github.actor != 'bot'\n",
                     "    if: |\n      github.ref == 'refs/heads/main'\n"):
            problems = self.e2e_job(cond)
            self.assertEqual(len(problems), 1, (cond, problems))
            self.assertIn("jobs that do: test", problems[0], cond)

    def test_if_forms_that_can_hold_on_a_pull_request(self):
        for cond in ("    if: \"!startsWith(github.ref, 'refs/tags/')\"\n",
                     "    if: ${{ !startsWith(github.ref, 'refs/tags/') }}\n",
                     "    if: ${{ ! (github.ref == 'refs/heads/main') }}\n", "    if: github.event_name != 'push'\n",
                     "    if: >-\n      github.event_name == 'pull_request' ||\n      github.ref == 'refs/heads/main'\n"):
            self.assertEqual(self.e2e_job(cond), [], cond)

    def test_real_job_names_are_never_placeholders(self):
        for name in ("✅ Test", "[e2e] tests", "Pending checks", "Unknown linter", "NA"):
            self.workflow(f"on: [pull_request]\njobs:\n  j:\n    name: \"{name}\"\n    runs-on: x\n")
            i = self.sid()
            self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI {name} @{i}"])
            for as_of, problems in self.gate_dates():
                self.assertEqual(problems, [], (name, as_of))

    def test_a_space_before_the_separator_is_fine(self):
        self.workflow(self.PR_YML)
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 37 passed; full: CI test ; lint ok @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_nested_reusable_workflows_are_expanded(self):
        self.workflow("on: [pull_request]\njobs:\n  a:\n    uses: ./.github/workflows/b.yml\n")
        self.workflow("on: [workflow_call]\njobs:\n  b:\n    uses: ./.github/workflows/c.yml\n", "b.yml")
        self.workflow("on: [workflow_call]\njobs:\n  c:\n    name: Playwright\n    runs-on: x\n", "c.yml")
        i = self.sid()
        for job in ("a", "a / b", "a / b / Playwright"):
            self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI {job} @{i}"])
            self.assertEqual(self.run_check(), [], job)
        # a workflow that calls itself ends at the depth limit instead of recursing forever
        self.workflow("on: [pull_request, workflow_call]\njobs:\n  loop:\n    uses: ./.github/workflows/ci.yml\n")
        self.assertIn("loop / loop", ce.ci_jobs((self.root / ".github/workflows/ci.yml").read_text(), self.root))

    def test_older_gates_keep_the_rules_of_their_date(self):
        # Before the "ci job" rule (2026-12-09) the merge helper merged what it did not collect (other spellings) and
        # nothing checked `no CI this run`; only a placeholder the merge helper would wait for in vain is refused.
        self.workflow(self.PR_YML)
        self.workflow(self.AFTER_MERGE_YML, "deploy.yml")
        i = self.sid()
        ce.AS_OF = "2026-12-08"
        try:
            for ev in ("Full: CI pending", "full:CI test", "full: CI", "full: CI e2e", "full: CI 1a2b3c4",
                       "full: CI: pending"):
                self.state([f"- [x] E2E Tests — e2e 18 passed; {ev} @{i}"])
                self.assertEqual(self.run_check(), [], ev)
            (self.root / "STATE.md").write_text("# State\n\n## Quality Gate — Phase 3: Login\n"
                                                f"- [x] E2E Tests — e2e 18 passed; full: CI test @{i}\n\n## CI\n"
                                                "- no CI this run\n")
            self.assertEqual(self.run_check(), [])
            for ev in ("full: CI pending", "full: CI TBD", "full: CI ?", "full: CI pending @ merge"):
                self.state([f"- [x] E2E Tests — e2e 18 passed; {ev} @{i}"])
                problems = self.run_check()
                self.assertEqual(len(problems), 1, (ev, problems))
                self.assertIn("placeholder", problems[0], ev)
        finally:
            ce.AS_OF = None
        for ev in ("Full: CI pending", "full:CI test", "full: CI e2e", "full: CI: pending"):  # today: refused
            self.state([f"- [x] E2E Tests — e2e 18 passed; {ev} @{i}"])
            self.assertEqual(len(self.run_check()), 1, ev)

    # --- second review of v4.53.3 ---

    def test_a_multi_line_if_keeps_its_continuation(self):
        # pyyaml reads a plain or quoted scalar over several lines as one string: the `||` on line 2 counts.
        for cond in ("    if: github.ref == 'refs/heads/main'\n      || github.event_name == 'pull_request'\n",
                     "    if: \"github.ref == 'refs/heads/main'\n      || github.event_name == 'pull_request'\"\n",
                     "    if: ${{ github.ref == 'refs/heads/main'\n      || github.event_name == 'pull_request' }}\n"):
            self.assertEqual(self.e2e_job(cond), [], cond)
        problems = self.e2e_job("    if: github.ref == 'refs/heads/main'\n      && github.actor != 'bot'\n")
        self.assertEqual(len(problems), 1, problems)

    def test_a_real_job_after_the_merge_is_no_placeholder(self):
        self.workflow(self.PR_YML)
        self.workflow("on:\n  push:\n    branches: [main]\njobs:\n  d:\n    name: Pending deploy\n    runs-on: x\n",
                      "deploy.yml")
        i = self.sid()
        self.state([f"- [x] E2E Tests — e2e 18 passed; full: CI Pending deploy @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("'full: CI Pending deploy' is no job that runs on a pull request — jobs that do: build, test",
                      problems[0])

    def test_no_related_tests_with_a_name_ended_by_at(self):
        self.workflow(self.PR_YML)
        i = self.sid()
        self.state([f"- [x] Typecheck + lint + tests — 0 errors; no related tests; full: CI test @ run 12 @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_a_self_calling_workflow_is_expanded_once(self):
        import time
        jobs = "".join(f"  j{k}:\n    uses: ./.github/workflows/ci.yml\n" for k in range(4))
        self.workflow("on: [pull_request, workflow_call]\njobs:\n" + jobs)
        start = time.monotonic()
        names = ce.ci_jobs((self.root / ".github/workflows/ci.yml").read_text(), self.root)
        self.assertLess(time.monotonic() - start, 2)
        self.assertIn("j0 / j1", names)
        self.assertFalse([n for n in names if n.count(" / ") > 1], sorted(names)[:5])

    def test_a_bang_inside_a_string_does_not_stop_judging(self):
        problems = self.e2e_job("    if: contains(github.event.head_commit.message, 'go!') && "
                                "github.ref == 'refs/heads/main'\n")
        self.assertEqual(len(problems), 1, problems)
        self.assertEqual(self.e2e_job("    if: contains(github.ref, 'x') && !contains(github.ref, 'refs/heads/main')\n"),
                         [])

    OLD = "0123456789ab"

    def test_review_items_valid_with_current_fix_review(self):
        i = self.sid()
        self.state([f"- [x] Diff review — 0 findings @{self.OLD}", f"- [x] Spec checker — ok @{self.OLD}",
                    f"- [x] Fix review — fix diff clean @{i}", f"- [x] Typecheck + lint + tests — 412 passed @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_review_items_stale_without_fix_review(self):
        i = self.sid()
        self.state([f"- [x] Diff review — 0 findings @{self.OLD}", f"- [x] Spec checker — ok @{self.OLD}",
                    f"- [x] Typecheck + lint + tests — 412 passed @{i}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("Diff review" in x for x in problems))
        self.assertTrue(any("Spec checker" in x for x in problems))

    def test_fix_review_must_be_current(self):
        self.state([f"- [x] Diff review — 0 findings @{self.OLD}", f"- [x] Spec checker — ok @{self.OLD}",
                    f"- [x] Fix review — fix diff clean @{self.OLD}"])
        problems = self.run_check()
        # v4.18.3 RED: a stale Fix review listed every Step A item as "rerun it" (23 of 27 such
        # outputs in a 3-day sample); the sessions reran all analyses instead of the Fix review.
        self.assertEqual(len(problems), 2)
        self.assertTrue(problems[0].startswith("stale: Fix review"))
        self.assertTrue(problems[1].startswith("covered: Diff review, Spec checker"))
        self.assertIn("rerun only the Fix review", problems[1])

    def test_open_fix_review_covers_the_review_items(self):
        self.state([f"- [x] Diff review — 0 findings @{self.OLD}", "- [ ] Fix review"])
        problems = self.run_check()
        self.assertEqual(problems[0], "open: Fix review")
        self.assertTrue(problems[1].startswith("covered: Diff review"))
        self.assertEqual(len(problems), 2)

    def test_covered_never_hides_tests_or_similar_bugs(self):
        self.state([f"- [x] Fix review — clean @{self.OLD}", f"- [x] Similar-bugs scan — none @{self.OLD}",
                    f"- [x] Typecheck + lint + tests — 412 passed @{self.OLD}"])
        problems = self.run_check()
        self.assertEqual([x.split(" was")[0] for x in problems],
                         ["stale: Fix review", "stale: Similar-bugs scan", "stale: Typecheck + lint + tests"])

    def test_mark_ticks_one_item_with_the_current_id(self):
        # v4.18.3 RED: agents ticked items with `sed -i` on the phase file (383 edits in 137 sessions
        # of a 3-day sample), often retrying the regex.
        self.state(["- [ ] Diff review", "- [ ] Typecheck + lint + tests", "- [ ] Polish review"])
        f = self.root / "STATE.md"
        line = ce.mark(self.root, f, "typecheck", "0 errors, 412 passed")
        self.assertEqual(line, f"- [x] Typecheck + lint + tests — 0 errors, 412 passed @{self.sid()}")
        ce.mark(self.root, f, "Diff review", "0 critical")
        ce.mark(self.root, f, "Polish review", "skipped: vibepolish not installed")
        self.assertEqual(self.run_check(), [])
        self.assertIn("- [x] unrelated", f.read_text())

    def test_mark_overwrites_a_ticked_item_and_rejects_ambiguity(self):
        self.state([f"- [x] Diff review — 1 critical @{self.OLD}", "- [ ] Second opinion: codex diff"])
        f = self.root / "STATE.md"
        ce.mark(self.root, f, "diff review", "0 critical")
        self.assertIn(f"- [x] Diff review — 0 critical @{self.sid()}", f.read_text())
        with self.assertRaises(ValueError):
            ce.mark(self.root, f, "", "x")
        with self.assertRaises(ValueError):
            ce.mark(self.root, f, "unknown", "x")
        with self.assertRaises(ValueError):
            ce.mark(self.root, f, "second", "  ")

    def test_mark_cli(self):
        self.state(["- [ ] Diff review"])
        script = HERE.parent / "scripts" / "check-evidence.py"
        r = subprocess.run(["python3", str(script), "mark", "Diff", "0 critical", "STATE.md"],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run(["python3", str(script), "mark", "Nope", "x", "STATE.md"],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("matches 0 gate items", r.stderr)
        h = subprocess.run(["python3", str(script), "--help"], capture_output=True, text=True).stdout
        self.assertIn("check-evidence.py mark 'Typecheck + lint + tests'", h)

    def test_tests_item_never_inherits(self):
        i = self.sid()
        self.state([f"- [x] Fix review — fix diff clean @{i}", f"- [x] Typecheck + lint + tests — 412 passed @{self.OLD}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1)
        self.assertIn("Typecheck", problems[0])

    def test_similar_bugs_never_inherits(self):
        i = self.sid()
        self.state([f"- [x] Fix review — fix diff clean @{i}", f"- [x] Similar-bugs scan — none @{self.OLD}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 1)
        self.assertIn("Similar-bugs", problems[0])

    def test_codex_fix_and_similar_never_inherit(self):
        # Review fix round 1 (I-2): the Codex items of Steps B/C rerun on the final state like
        # their Claude items; only the Step A Codex items may keep the wave's state.
        i = self.sid()
        self.state([f"- [x] Fix review — fix diff clean @{i}",
                    f"- [x] Second opinion: codex diff — 0 critical @{self.OLD}",
                    f"- [x] Second opinion: codex fix — 0 critical @{self.OLD}",
                    f"- [x] Second opinion: codex similar — none @{self.OLD}"])
        problems = self.run_check()
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(any("codex fix" in x for x in problems), problems)
        self.assertTrue(any("codex similar" in x for x in problems), problems)

    def test_missing_gate_section_is_reported(self):
        (self.root / "STATE.md").write_text("# State\n\nno gate here\n")
        self.assertIn("no gate checklist", self.run_check()[0])

    # --- phase file (.dev/phase-<N>.md) instead of STATE.md ---

    def phase_file(self, base, phase, lines):
        d = Path(base) / ".dev"
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"phase-{phase}.md"
        f.write_text(f"# Phase {phase}\n\n## Quality Gate \u2014 Phase {phase}: Login\n" + "\n".join(lines)
                     + "\n\n## Context\n- [x] unrelated\n")
        return f

    def claim(self, base, phase, mark="!"):
        branch = git(self.root, "branch", "--show-current").strip()
        Path(base).mkdir(parents=True, exist_ok=True)
        (Path(base) / "ROADMAP.md").write_text(
            f"# Roadmap\n\n- [x] Phase 1: Setup\n- [{mark}] Phase {phase}: Login @claim:{branch}@2026-11-11\n"
            "- [ ] Phase 4: Later\n")

    def test_phase_file_checklist_is_read(self):
        i = self.sid()
        f = self.phase_file(self.root, "3", [f"- [x] Diff review \u2014 0 critical @{i}"])
        # the phase file is bookkeeping: writing it must not have staled the id
        self.assertEqual(ce.state_id(self.root), i)
        self.assertEqual(ce.check(self.root, f), [])

    def test_default_finds_phase_file_of_claimed_phase(self):
        self.claim(self.root, "3")
        f = self.phase_file(self.root, "3", ["- [ ] Diff review"])
        self.phase_file(self.root, "4", ["- [ ] Diff review"])
        self.assertEqual(ce.default_file(self.root).resolve(), f.resolve())

    def test_default_handles_dotted_and_lettered_phase_ids(self):
        self.claim(self.root, "6a", mark="~")
        f = self.phase_file(self.root, "6a", ["- [ ] x"])
        self.assertEqual(ce.default_file(self.root).resolve(), f.resolve())
        self.claim(self.root, "4.1")
        f = self.phase_file(self.root, "4.1", ["- [ ] x"])
        self.assertEqual(ce.default_file(self.root).resolve(), f.resolve())

    def test_default_ignores_claim_on_another_branch(self):
        (self.root / "ROADMAP.md").write_text("- [!] Phase 3: Login @claim:other-branch@2026-11-11\n")
        self.phase_file(self.root, "3", ["- [ ] x"])
        self.state(["- [ ] x"])
        self.assertEqual(ce.default_file(self.root).resolve(), (self.root / "STATE.md").resolve())

    def test_legacy_state_checklist_still_works(self):
        i = self.sid()
        self.state([f"- [x] Diff review \u2014 0 critical @{i}"])
        self.assertEqual(ce.default_file(self.root).resolve(), (self.root / "STATE.md").resolve())
        self.assertEqual(self.run_check(), [])

    def test_bookkeeping_phase_and_gate_files_do_not_change_state(self):
        before = self.sid()
        self.phase_file(self.root, "3", ["- [ ] Diff review"])
        (self.root / "docs" / "gates").mkdir(parents=True)
        (self.root / "docs" / "gates" / "phase-3.md").write_text("gate record\n")
        self.assertEqual(self.sid(), before)

    def test_code_under_dev_is_not_bookkeeping(self):
        # Only phase files, the marker and gate records are bookkeeping; tools a project keeps in
        # .dev/ are code under review.
        before = self.sid()
        (self.root / ".dev").mkdir()
        (self.root / ".dev" / ".gitkeep").write_text("")
        self.assertEqual(self.sid(), before)
        (self.root / ".dev" / "tools").mkdir()
        (self.root / ".dev" / "tools" / "x.sh").write_text("echo hi\n")
        self.assertNotEqual(self.sid(), before)

    def test_bold_phase_line_finds_the_phase_file(self):
        branch = git(self.root, "branch", "--show-current").strip()
        (self.root / "ROADMAP.md").write_text(
            f"# Roadmap\n\n- [x] **Phase 1: Setup**\n- [!] **Phase 3: Login** @claim:{branch}@2026-11-11\n")
        f = self.phase_file(self.root, "3", ["- [ ] Diff review"])
        self.assertEqual(ce.default_file(self.root).resolve(), f.resolve())
        (self.root / "ROADMAP.md").write_text(f"- [~] __Phase 3: Login__ @claim:{branch}@2026-11-11\n")
        self.assertEqual(ce.default_file(self.root).resolve(), f.resolve())

    def test_italic_title_and_star_bullet_find_the_phase_file(self):
        branch = git(self.root, "branch", "--show-current").strip()
        f = self.phase_file(self.root, "3", ["- [ ] Diff review"])
        for line in (f"- [!] *Phase 3: Login* @claim:{branch}@2026-11-11", f"* [!] Phase 3: Login @claim:{branch}@2026-11-11"):
            (self.root / "ROADMAP.md").write_text(line + "\n")
            self.assertEqual(ce.default_file(self.root).resolve(), f.resolve(), line)

    def migrated_state(self, text):
        (self.root / ".dev").mkdir(exist_ok=True)
        (self.root / ".dev" / ".gitkeep").write_text("")
        (self.root / "STATE.md").write_text(text)

    def test_milestone_end_pending_line_is_bookkeeping(self):
        self.migrated_state("# State\n\n## Blockers & Risks\n- none\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "migrated")
        before = self.sid()
        self.migrated_state("# State\n\n## Blockers & Risks\n- none\nMilestone End pending: Milestone 2: Next\n"
                            "Milestone End pending: Milestone 3: Later\n")
        self.assertEqual(self.sid(), before)

    def test_content_change_in_migrated_state_is_code(self):
        # A phase that changes STATE.md content (a trap, a constraint) changes the reviewed state,
        # so its evidence goes stale and the Fix review diff shows the change.
        self.migrated_state("# State\n\n## Constraints\n- pnpm 12.x\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "migrated")
        before = self.sid()
        self.migrated_state("# State\n\n## Constraints\n- pnpm 12.7.0\n")
        after = self.sid()
        self.assertNotEqual(after, before)
        diff = git(self.root, "diff", before, after)
        self.assertIn("pnpm 12.7.0", diff)

    def test_migration_makes_ticked_items_stale(self):
        # Old format: STATE.md holds the checklist and is bookkeeping. The marker turns STATE.md into
        # code, so the migration changes @state without a code change; commands.md (`migrate:`) tells
        # the session to rerun the ticked items of its phase.
        (self.root / "STATE.md").write_text("# State\n\n## Constraints\n- x\n\n## Quality Gate — Phase 3: Login\n- [x] Diff review\n")
        before = self.sid()
        (self.root / ".dev").mkdir()
        (self.root / ".dev" / ".gitkeep").write_text("")
        (self.root / "STATE.md").write_text("# State\n\n## Constraints\n- x\n")
        self.assertNotEqual(self.sid(), before)

    def test_old_format_state_stays_bookkeeping(self):
        # Before the migration the gate checklist itself lives in STATE.md.
        before = self.sid()
        (self.root / "STATE.md").write_text("# State\n\n## Constraints\n- anything\n")
        self.assertEqual(self.sid(), before)

    def test_monorepo_subdir(self):
        app = self.root / "apps" / "web"
        self.claim(app, "3")
        i = self.sid()
        f = self.phase_file(app, "3", [f"- [x] Diff review \u2014 0 critical @{i}"])
        (app / "docs" / "gates").mkdir(parents=True)
        (app / "docs" / "gates" / "phase-3.md").write_text("gate record\n")
        self.assertEqual(self.sid(), i)
        self.assertEqual(ce.default_file(app).resolve(), f.resolve())
        self.assertEqual(ce.check(self.root, ce.default_file(app)), [])


    def test_slim_gate_lists_only_triggered_items(self):
        # Opt-in `defaults.gate: slim` (gate-slim.md): one Spec checker plus the specialists whose trigger fired;
        # untriggered specialists are simply absent, as in the default gate.
        i = self.sid()
        self.state(["<!-- gate: slim; tier: small -->", f"- [x] Spec checker — 0 critical @{i}",
                    f"- [x] Security review — 0 critical @{i}",
                    f"- [x] Typecheck + lint + tests — 0 errors, 12 passed @{i}",
                    f"- [x] Production Build — ok @{i}", "- [ ] Gate commit"])
        self.assertEqual(self.run_check(before_commit=True), [])
        self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 0 critical @{i}",
                    f"- [x] Typecheck + lint + tests — 0 errors, 12 passed @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_slim_gate_still_catches_stale_evidence(self):
        old = self.sid()
        self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 0 critical @{old}",
                    f"- [x] Typecheck + lint + tests — 0 errors, 12 passed @{old}"])
        (self.root / "a.txt").write_text("three\n")
        problems = self.run_check()
        self.assertTrue(any(p.startswith("stale: Spec checker") for p in problems), problems)
        self.assertTrue(any(p.startswith("stale: Typecheck") for p in problems), problems)
        # A current Fix review still covers the review items in the slim gate.
        i = self.sid()
        self.state(["<!-- gate: slim -->", f"- [x] Code review — 1 finding @{old}",
                    f"- [x] Fix review — round 1: 0 critical; criticals: none @{i}",
                    f"- [x] Typecheck + lint + tests — 0 errors, 12 passed @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_slim_gate_refuses_a_third_fix_round(self):
        i = self.sid()
        self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 1 critical @{i}",
                    f"- [x] Fix review — round 3: 0 critical @{i}"])
        problems = self.run_check()
        self.assertTrue(any("at most 2 fix rounds" in p for p in problems), problems)
        self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 1 critical @{i}",
                    f"- [x] Fix review — 0 critical @{i}"])
        self.assertTrue(any("name its round" in p for p in self.run_check()))
        self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 1 critical @{i}", "- [ ] Fix review"])
        f = self.root / "STATE.md"
        with self.assertRaises(ValueError) as e:
            ce.mark(self.root, f, "Fix review", "round 3: 0 critical")
        self.assertIn("at most 2 fix rounds", str(e.exception))
        self.assertIn("round 2: 0 critical", ce.mark(self.root, f, "Fix review", "round 2: 0 critical; criticals: C1 fixed"))

    def test_slim_round_names_every_critical_with_its_state(self):
        # Owner 28.11.2026: a replay fixed one of two criticals in round 1 and never said why the other stayed out.
        i = self.sid()
        self.state(["<!-- gate: slim -->", f"- [x] Fix review — round 1: C1 fixed @{i}"])
        self.assertTrue(any("must name every critical" in p for p in self.run_check()))
        self.state(["<!-- gate: slim -->", f"- [x] Fix review — round 1: 0 new; criticals: C1 fixed, C2 open @{i}"])
        self.assertTrue(any("needs its reason" in p for p in self.run_check()))
        self.state(["<!-- gate: slim -->", "- [ ] Fix review"])
        f = self.root / "STATE.md"
        for bad in ("round 1: 0 new", "round 1: 0 new; criticals:", "round 1: 0 new; criticals: C2 open"):
            with self.assertRaises(ValueError):
                ce.mark(self.root, f, "Fix review", bad)
        ok = "round 1: 0 new; criticals: C1 fixed, C2 open: needs the create hook, in round 2"
        self.assertIn("C2 open: needs", ce.mark(self.root, f, "Fix review", ok))
        self.assertEqual(self.run_check(), [])

    def test_slim_round_never_says_none_after_criticals(self):
        # Replay 28.11.2026: round 2 ticked `criticals: none` after the Security review had found 3 criticals.
        i = self.sid()
        self.state(["<!-- gate: slim -->", f"- [x] Security review — Result: 3 critical, 1 note @{i}",
                    f"- [x] Fix review — round 2: 0 critical; criticals: none @{i}"])
        self.assertTrue(any("but the gate found 3 critical" in p for p in self.run_check()))
        self.state(["<!-- gate: slim -->", f"- [x] Security review — Result: 3 critical @{i}", "- [ ] Fix review"])
        f = self.root / "STATE.md"
        with self.assertRaises(ValueError):
            ce.mark(self.root, f, "Fix review", "round 2: 0 critical; criticals: none")
        ce.mark(self.root, f, "Fix review", "round 2: 0 critical; criticals: S1 fixed, S2 fixed, S3 fixed")
        self.assertEqual(self.run_check(), [])
        # No item found a critical: `none` stays valid.
        self.state(["<!-- gate: slim -->", f"- [x] Code review — 0 critical, 2 notes @{i}",
                    f"- [x] Fix review — round 1: 0 critical; criticals: none @{i}"])
        self.assertEqual(self.run_check(), [])

    def test_rules_apply_only_from_their_release_date(self):
        # A merge helper checks a gate written on 2026-11-27 with today's checker: rules released later
        # (round-tick criticals, the slim Criticals line, the Path line) must not fail it.
        dev = self.root / ".dev"; dev.mkdir(exist_ok=True)
        gates = self.root / "docs" / "gates"; gates.mkdir(parents=True, exist_ok=True)
        i = self.sid()
        (dev / "phase-9.md").write_text("## Quality Gate\n<!-- gate: slim -->\n"
                                        f"- [x] Security review — Result: 2 critical @{i}\n"
                                        f"- [x] Fix review — round 1: 0 critical @{i}\n", encoding="utf-8")
        (gates / "phase-9.md").write_text("## Gate summary\n- Tier: large — sensitive files\n"
                                          "- Gate: slim — triggers: security; rounds: 1\n- Open: none\n", encoding="utf-8")
        try:
            ce.AS_OF = None
            today = ce.check(self.root, dev / "phase-9.md")
            self.assertTrue(any("criticals" in p.lower() for p in today), today)
            self.assertTrue(any("Path:" in p for p in today), today)
            ce.AS_OF = "2026-11-27"
            self.assertEqual(ce.check(self.root, dev / "phase-9.md"), [])
            ce.AS_OF = "2026-11-29"   # round criticals and the Criticals line apply, the Path line not yet
            mid = ce.check(self.root, dev / "phase-9.md")
            self.assertTrue(mid and not any("Path:" in p for p in mid), mid)
        finally:
            ce.AS_OF = None

    def test_large_phase_builds_inline_only_for_allowed_reasons(self):
        # Owner 30.11.2026: large or security phases dispatch every planned task; inline only for listed reasons.
        dev = self.root / ".dev"; dev.mkdir(exist_ok=True)
        gates = self.root / "docs" / "gates"; gates.mkdir(parents=True, exist_ok=True)
        i = self.sid()
        (dev / "phase-8.md").write_text(f"## Quality Gate\n- [x] Diff review — 0 critical @{i}\n", encoding="utf-8")
        def summary(tier, path):
            (gates / "phase-8.md").write_text(f"## Gate summary\n- Tier: {tier} — x\n" + (f"- Path: {path}\n" if path else "")
                                              + "- Criticals: none\n", encoding="utf-8")
            return [p for p in ce.check(self.root, dev / "phase-8.md") if "Path" in p or "built inline" in p]
        self.assertTrue(summary("large", "1 dispatched, 1 built inline (task 2: small, context loaded)"))
        self.assertTrue(summary("large", "1 dispatched, 2 built inline (docs-only)"))           # one reason for two tasks
        self.assertTrue(summary("large", None))                                                  # the line is required
        self.assertTrue(summary("large", "0 dispatched, 1 built inline (no-agent)"))            # must name the missing tool
        self.assertEqual(summary("large", "1 dispatched, 2 built inline (docs-only; task 3: generated)"), [])
        self.assertEqual(summary("large", "0 dispatched, 1 built inline (no-agent: no subagent tool on this host)"), [])
        self.assertEqual(summary("large", "3 dispatched, 0 built inline"), [])
        # v4.66.0: small phases too (a lead built and fixed a phase itself; the rule now holds for every tier)
        self.assertTrue(summary("small", "0 dispatched, 2 built inline (two small edits)"))
        self.assertEqual(summary("small", "0 dispatched, 1 built inline (generated)"), [])
        self.assertEqual(summary("small", None), [])                                            # line optional below large
        try:
            ce.AS_OF = "2026-12-05"   # a small gate written before v4.66.0 still passes
            self.assertEqual(summary("small", "0 dispatched, 2 built inline (two small edits)"), [])
            self.assertTrue(summary("large", "1 dispatched, 1 built inline (task 2: small, context loaded)"))
        finally:
            ce.AS_OF = None

    def test_slim_gate_summary_needs_a_criticals_line(self):
        dev = self.root / ".dev"; dev.mkdir(exist_ok=True)
        gates = self.root / "docs" / "gates"; gates.mkdir(parents=True, exist_ok=True)
        i = self.sid()
        (dev / "phase-7.md").write_text("## Quality Gate\n<!-- gate: slim -->\n"
                                        f"- [x] Code review — 0 critical @{i}\n", encoding="utf-8")
        (gates / "phase-7.md").write_text("## Gate summary\n- Gate: slim — triggers: none; rounds: 0\n- Open: none\n",
                                          encoding="utf-8")
        problems = ce.check(self.root, dev / "phase-7.md")
        self.assertTrue(any("has no 'Criticals:' line" in p for p in problems), problems)
        (gates / "phase-7.md").write_text("## Gate summary\n- Gate: slim — triggers: none; rounds: 0\n- Criticals: none\n",
                                          encoding="utf-8")
        self.assertFalse(any("Criticals" in p for p in ce.check(self.root, dev / "phase-7.md")))

    def test_slim_gate_extra_round_with_owner_approval(self):
        # 2026-12-06 RED (real run): the owner approved a third round, but `mark` refused it, so no @state
        # gate commit and no evidence for merge-when-green. Each round past 2 needs its own approval:
        # the owner's words with date, or the approve button of an `openbot.ask_ui` card with date.
        i = self.sid()
        f = self.root / "STATE.md"
        ok3 = 'round 3: 0 critical; criticals: C1 fixed; approved round 3: "ja, noch eine Runde" 2026-12-06'
        self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 1 critical @{i}", "- [ ] Fix review"])
        self.assertIn("round 3", ce.mark(self.root, f, "Fix review", ok3))
        self.assertEqual(self.run_check(), [])
        card4 = (ok3.replace("round 3: 0", "round 4: 0", 1)
                 + '; approved round 4: card "Slim gate: fourth fix round, phase 7" 2026-12-07')
        self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 1 critical @{i}", f"- [x] Fix review — {card4} @{i}"])
        self.assertEqual(self.run_check(), [])
        # Without its own approval the limit stays: round 4 with only round 3's approval, a wrong round number,
        # no date, an empty quote, a bad date.
        for bad in (ok3.replace("round 3: 0", "round 4: 0", 1),
                    'round 3: 0 critical; criticals: C1 fixed; approved round 4: "ja" 2026-12-06',
                    'round 3: 0 critical; criticals: C1 fixed; approved round 3: "ja"',
                    'round 3: 0 critical; criticals: C1 fixed; approved round 3: "" 2026-12-06',
                    'round 3: 0 critical; criticals: C1 fixed; approved round 3: "ja" 2026-13-40'):
            self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 1 critical @{i}", f"- [x] Fix review — {bad} @{i}"])
            problems = self.run_check()
            self.assertTrue(any("at most 2 fix rounds" in p for p in problems), (bad, problems))
            self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 1 critical @{i}", "- [ ] Fix review"])
            with self.assertRaises(ValueError) as e:
                ce.mark(self.root, f, "Fix review", bad)
            self.assertIn("approved round", str(e.exception))
        # The approved round still has to name every critical.
        self.state(["<!-- gate: slim -->", f"- [x] Spec checker — 1 critical @{i}", "- [ ] Fix review"])
        with self.assertRaises(ValueError) as e:
            ce.mark(self.root, f, "Fix review", 'round 3: 0 critical; approved round 3: "ja" 2026-12-06')
        self.assertIn("criticals", str(e.exception))

    def test_default_gate_has_no_round_limit_in_the_script(self):
        # Without the slim marker nothing changes: rounds are counted per finding by gate.md, not here.
        i = self.sid()
        self.state([f"- [x] Diff review — 1 critical @{i}", f"- [x] Fix review — round 3: 0 critical @{i}",
                    f"- [x] Fix review — 0 critical @{i}"])
        self.assertEqual(self.run_check(), [])
        self.assertIn("round 3", ce.mark(self.root, self.root / "STATE.md", "Diff review", "round 3: x"))

class BaseRunEvidenceTests(unittest.TestCase):
    """The gate's `Base run` item (base-run.py): a phase that changes code must show its new tests red on the
    phase base; a test green there blocks unless marked `guard <name>: <why>` (owner 2026-12-08)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        (self.root / "README.md").write_text("x\n")
        (self.root / "src.py").write_text("x = 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.base = git(self.root, "rev-parse", "HEAD").strip()
        (self.root / ".dev").mkdir()
        self.phase = self.root / ".dev" / "phase-4.md"

    def tearDown(self):
        self.tmp.cleanup()

    def gate(self, *items, code=True):
        if code:
            (self.root / "src.py").write_text("x = 2\n")
        else:
            (self.root / "src.py").write_text("x = 1\n")
            (self.root / "README.md").write_text("y\n")
        sid = ce.state_id(self.root)
        lines = [f"- [x] Typecheck + lint + tests — unit 3 passed @{sid}"]
        lines += [f"- [x] Base run — {ev} @{sid}" for ev in items]
        self.phase.write_text(f"Branch: b\n\n## Position\n\nPhase base: {self.base}\n\n"
                              "## Quality Gate — Phase 4: x\n" + "\n".join(lines) + "\n")
        return [p for p in ce.check(self.root, self.phase) if "base run" in p.lower() or "base-run" in p.lower()]

    def test_code_phase_needs_the_base_run_item(self):
        self.assertTrue(any("missing: Base run" in p for p in self.gate()), self.gate())
        self.assertEqual(self.gate(code=False), [])  # *.md only: no behaviour change

    def test_all_red_passes(self):
        self.assertEqual(self.gate("base-run: 3 new, 3 red (2 assertion, 1 missing, 0 error), 0 green-on-base"), [])
        self.assertEqual(self.gate("base-run: 0 new, 0 red (0 assertion, 0 missing, 0 error), 0 green-on-base; "
                                   "ci-only: e2e/a.spec.ts"), [])

    def test_green_on_base_blocks_without_guard(self):
        line = ("base-run: 3 new, 1 red (1 assertion, 0 missing, 0 error), 2 green-on-base "
                "[tests/a.test.ts::keeps total, tests/b.test.ts::adds, with tax]")
        problems = self.gate(line)
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(all("cannot fail" in p and "guard" in p for p in problems), problems)
        one = self.gate(line + "; guard tests/a.test.ts::keeps total: pins the old total the change must keep")
        self.assertEqual(len(one), 1, one)
        self.assertIn("tests/b.test.ts::adds, with tax", one[0])
        both = self.gate(line + "; guard tests/a.test.ts::keeps total: pins the old total; "
                         "guard tests/b.test.ts::adds, with tax: tax path unchanged by design")
        self.assertEqual(both, [])
        self.assertTrue(self.gate(line + "; guard tests/a.test.ts::keeps total:"), "a guard needs its reason")

    def test_evidence_must_be_the_script_line(self):
        self.assertTrue(any("base-run.py" in p for p in self.gate("all tests red on the base")))
        self.assertTrue(any("error" in p for p in self.gate(
            "base-run: 1 new, 0 red (0 assertion, 0 missing, 0 error), 0 green-on-base; error: vitest timed out")))

    def test_green_names_with_brackets_and_count_must_match(self):
        line = ("base-run: 3 new, 1 red (1 assertion, 0 missing, 0 error), 2 green-on-base "
                "[tests/test_b.py::test_p[1], tests/test_b.py::test_x]")
        problems = self.gate(line)
        self.assertEqual(len(problems), 2, problems)
        self.assertEqual(self.gate(line + "; guard tests/test_b.py::test_p[1]: pins the old rounding; "
                                          "guard tests/test_b.py::test_x: pins the old total"), [])
        self.assertTrue(self.gate("base-run: 3 new, 1 red (1 assertion, 0 missing, 0 error), 2 green-on-base"))
        self.assertTrue(self.gate("base-run: 3 new, 1 red (1 assertion, 0 missing, 0 error), 2 green-on-base "
                                  "[tests/a.py::x]; guard tests/a.py::x: why"))

    def test_rule_starts_the_day_after_release(self):
        ce.AS_OF = "2026-12-08"
        try:
            self.assertEqual(self.gate(), [])
        finally:
            ce.AS_OF = None

    def test_monorepo_counts_only_changes_under_the_app(self):
        app = self.root / "apps" / "web"
        (app / ".dev").mkdir(parents=True)
        (self.root / "src.py").write_text("x = 3\n")  # a sibling change, outside the app
        phase = app / ".dev" / "phase-2.md"
        phase.write_text(f"Phase base: {self.base}\n\n## Quality Gate — Phase 2: x\n- [ ] Gate commit\n")
        self.assertFalse(ce.changes_code(app, phase))
        (app / "page.ts").write_text("x\n")
        self.assertTrue(ce.changes_code(app, phase))

    def test_old_gates_are_not_held_to_the_new_rule(self):
        ce.AS_OF = "2026-12-01"
        try:
            self.assertEqual(self.gate(), [])
        finally:
            ce.AS_OF = None


if __name__ == "__main__":
    unittest.main()

"""state-check.py: size limits, handoff position, phase claims, main-branch reconcile, archive,
phase files (.dev/phase-<N>.md) and migrate."""
import contextlib
import datetime
import io
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "state-check.py"
spec = importlib.util.spec_from_file_location("state_check", SCRIPT)
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)
TODAY = datetime.date(2026, 10, 7)

ROADMAP = """---
project: demo
defaults:
  second-opinion: codex
  flow: lean
  builder: codex
---
# Roadmap

## Milestone 1: Base
Goal: the base
- [x] Phase 1 — Database @type:backend
- [—] Phase 2 — Old idea @type:ui

## Milestone 2: Next
- [~] Phase 3 — Login @type:auth {claim3}
- [ ] Phase 4 — Export @type:backend
"""


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


class StateCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        self.write(claim3="@claim:main@2026-10-06")
        (self.root / "STATE.md").write_text("# State\n\n## Handoff — main\nNext: Phase 3\n")
        self.phase_file("3", "main")
        (self.root / ".dev" / ".gitkeep").write_text("")  # marker: the project is migrated
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, claim3="", roadmap=None):
        (self.root / "ROADMAP.md").write_text((roadmap or ROADMAP).format(claim3=claim3))
        # The phase file lives in the checkout of the claiming branch: only a claim by main keeps it here.
        if "@claim:main@" not in claim3:
            (self.root / ".dev" / "phase-3.md").unlink(missing_ok=True)

    def phase_file(self, pid, branch, body="", root=None):
        d = (root or self.root) / ".dev"
        d.mkdir(parents=True, exist_ok=True)
        head = f"Branch: {branch}\n" if branch is not None else ""
        (d / f"phase-{pid}.md").write_text(head + body)

    def migrate(self, root=None, dry_run=False, branch=None):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sc.migrate(root or self.root, dry_run=dry_run, today=TODAY, branch=branch)
        return rc, buf.getvalue().splitlines()

    def check(self, branch="main", main=None):
        return sc.check(self.root, main=main, branch=branch, today=TODAY)

    def test_clean_project_has_no_findings(self):
        self.assertEqual(self.check(), [])

    def test_large_state_is_reported_with_its_largest_sections(self):
        (self.root / "STATE.md").write_text("## Handoff\nx\n\n## Diary\n" + "word " * 3100 + "\n")
        found = self.check()
        self.assertEqual(len(found), 1)
        self.assertIn("size: STATE.md has", found[0])
        self.assertIn("## Diary", found[0])

    def test_large_roadmap_lists_completed_milestones_as_archivable(self):
        self.write(claim3="@claim:main@2026-10-06", roadmap=ROADMAP + "\n## Notes\n" + "word " * 5100)
        found = self.check()
        self.assertTrue(any(f.startswith("size: ROADMAP.md") for f in found))
        arch = [f for f in found if f.startswith("archivable:")]
        self.assertEqual(len(arch), 1)
        self.assertIn("1 completed milestones", arch[0])
        self.assertIn("Milestone 1: Base", arch[0])
        self.assertNotIn("Milestone 2", arch[0])

    def test_handoff_far_down_is_reported(self):
        (self.root / "STATE.md").write_text("# State\n" + "line\n" * 100 + "## Handoff\nNext: x\n")
        found = self.check()
        self.assertEqual(len(found), 1)
        self.assertIn("handoff:", found[0])
        self.assertIn("line 102", found[0])

    def test_phase_claimed_by_another_branch_is_reported(self):
        git(self.root, "branch", "session/b")
        self.write(claim3="@claim:session/b@2026-10-06")
        found = self.check(branch="main")
        self.assertEqual(found, ["claimed: Phase 3 by session/b since 2026-10-06 — skip unless the user picks it"])

    def test_own_claim_is_silent(self):
        self.assertEqual(self.check(branch="main"), [])

    def test_claim_of_a_gone_branch_is_stale(self):
        self.write(claim3="@claim:feature/gone@2026-10-06")
        found = self.check()
        self.assertEqual(len(found), 1)
        self.assertIn("stale claim: Phase 3 by feature/gone — branch gone", found[0])

    def test_old_foreign_claim_is_stale(self):
        git(self.root, "branch", "other")
        self.write(claim3="@claim:other@2026-09-20")
        found = self.check()
        self.assertEqual(len(found), 1)
        self.assertIn("stale claim: Phase 3 by other since 2026-09-20 (17 days)", found[0])

    def test_active_phase_without_claim_is_reported(self):
        self.write(claim3="")
        self.assertEqual(self.check(), ["unclaimed: Phase 3 [~] — claim it before resuming"])

    def test_phase_done_on_main_is_reported(self):
        git(self.root, "checkout", "-qb", "work")
        git(self.root, "checkout", "-q", "main")
        self.write(claim3="@claim:main@2026-10-06")
        (self.root / "ROADMAP.md").write_text(
            (self.root / "ROADMAP.md").read_text().replace("- [ ] Phase 4", "- [x] Phase 4"))
        git(self.root, "commit", "-qam", "roadmap: complete Phase 4")
        git(self.root, "checkout", "-q", "work")
        found = self.check(branch="work", main="main")
        self.assertIn("done on main: Phase 4 [x] — mark it here, do not redo it", found)

    def test_claim_on_main_for_an_open_phase_is_reported(self):
        git(self.root, "checkout", "-qb", "work")
        git(self.root, "checkout", "-q", "main")
        (self.root / "ROADMAP.md").write_text(
            (self.root / "ROADMAP.md").read_text().replace("- [ ] Phase 4 — Export @type:backend",
                                                           "- [~] Phase 4 — Export @type:backend @claim:other@2026-10-07"))
        git(self.root, "commit", "-qam", "roadmap: claim Phase 4")
        git(self.root, "checkout", "-q", "work")
        found = self.check(branch="work", main="main")
        self.assertIn("claimed on main: Phase 4 by other since 2026-10-07 — skip unless the user picks it", found)

    def claim_on(self, branch, phase="4", who="other", when="2026-10-07", date=None):
        """Commit a claim for `phase` on `branch` (created from main), then return to main."""
        git(self.root, "checkout", "-qb", branch, "main")
        (self.root / "ROADMAP.md").write_text(
            (self.root / "ROADMAP.md").read_text().replace(
                f"- [ ] Phase {phase} — Export @type:backend",
                f"- [~] Phase {phase} — Export @type:backend @claim:{who}@{when}"))
        env = None
        if date:
            import os
            env = {**os.environ, "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date}
        subprocess.run(["git", "-C", str(self.root), "commit", "-qam", f"claim {phase}"],
                       check=True, capture_output=True, env=env)
        git(self.root, "checkout", "-q", "main")

    def test_claim_on_another_branch_is_reported(self):
        self.claim_on("session/b", who="session/b", when="2026-10-06", date="2026-10-06T10:00:00")
        found = self.check(branch="main", main="main")
        self.assertIn("claimed on session/b: Phase 4 by session/b since 2026-10-06 — skip unless the user picks it",
                      found)

    def test_claim_on_a_branch_is_seen_from_a_second_worktree(self):
        self.claim_on("session/b", who="session/b", when="2026-10-06", date="2026-10-06T10:00:00")
        wt = self.root / ".worktrees" / "c"
        git(self.root, "worktree", "add", "-q", "-b", "session/c", str(wt), "main")
        found = sc.check(wt, main="main", branch="session/c", today=TODAY)
        self.assertIn("claimed on session/b: Phase 4 by session/b since 2026-10-06 — skip unless the user picks it",
                      found)

    def test_claim_on_a_branch_older_than_scan_days_is_ignored(self):
        self.claim_on("session/old", who="session/old", when="2026-09-01", date="2026-09-01T10:00:00")
        found = self.check(branch="main", main="main")
        self.assertFalse(any(f.startswith("claimed on") for f in found), found)

    def test_own_branch_and_own_claims_are_not_reported(self):
        self.claim_on("work", who="work", date="2026-10-06T10:00:00")
        self.claim_on("session/x", who="work", date="2026-10-06T10:00:00")
        found = self.check(branch="work", main="main")
        self.assertFalse(any(f.startswith("claimed on") for f in found), found)

    def test_claim_is_reported_once_main_first(self):
        git(self.root, "checkout", "-qb", "work")
        git(self.root, "checkout", "-q", "main")
        (self.root / "ROADMAP.md").write_text(
            (self.root / "ROADMAP.md").read_text().replace("- [ ] Phase 4 — Export @type:backend",
                                                           "- [~] Phase 4 — Export @type:backend @claim:other@2026-10-07"))
        git(self.root, "commit", "-qam", "roadmap: claim Phase 4")
        git(self.root, "branch", "copy")
        git(self.root, "checkout", "-q", "work")
        found = [f for f in self.check(branch="work", main="main") if f.startswith("claimed on")]
        self.assertEqual(found, ["claimed on main: Phase 4 by other since 2026-10-07 — skip unless the user picks it"])

    def test_handoff_of_a_gone_branch_is_orphan(self):
        (self.root / "STATE.md").write_text("# State\n\n## Handoff — `feature/gone`\nNext: x\n")
        found = self.check(main="main")
        self.assertEqual(found, ["orphan handoff: '## Handoff — `feature/gone`' — branch feature/gone is gone "
                                 "or merged; remove the block"])

    def test_handoff_of_a_merged_branch_is_orphan(self):
        git(self.root, "checkout", "-qb", "done")
        (self.root / "x.txt").write_text("x\n")
        git(self.root, "add", "x.txt")
        git(self.root, "commit", "-qm", "work")
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge", "done")
        git(self.root, "checkout", "-qb", "work")
        (self.root / "STATE.md").write_text("# State\n\n### Handoff: done (Phase 3)\nNext: x\n")
        found = self.check(branch="work", main="main")
        self.assertIn("orphan handoff: '### Handoff: done (Phase 3)' — branch done is gone or merged; "
                      "remove the block", found)

    def test_handoff_of_a_live_branch_or_without_name_is_silent(self):
        git(self.root, "checkout", "-qb", "live")
        (self.root / "x.txt").write_text("x\n")
        git(self.root, "add", "x.txt")
        git(self.root, "commit", "-qm", "work")
        git(self.root, "checkout", "-q", "main")
        (self.root / "STATE.md").write_text("# State\n\n## Handoff - live\nNext: x\n\n## Handoff\nNext: y\n")
        self.assertEqual(self.check(main="main"), [])

    def test_long_handoff_limit(self):
        for n, expect in ((8, False), (9, True)):
            body = "".join(f"- line {i}\n\n" for i in range(n))
            (self.root / "STATE.md").write_text(f"# State\n\n## Handoff — main\n{body}### Sub\nmore\n\n## Next\nz\n")
            found = [f for f in self.check() if f.startswith("long handoff:")]
            if n == 8:
                # the ### Sub section belongs to the handoff: 8 + heading + 1 line = 10
                self.assertEqual(found, ["long handoff: '## Handoff — main' has 10 lines (limit 8) — "
                                         "keep only position, next step, open points"])
            body = "".join(f"- line {i}\n" for i in range(n))
            (self.root / "STATE.md").write_text(f"# State\n\n## Handoff — main\n{body}\n## Next\nz\n")
            found = [f for f in self.check() if f.startswith("long handoff:")]
            self.assertEqual(bool(found), expect, found)
            if expect:
                self.assertEqual(found, [f"long handoff: '## Handoff — main' has {n} lines (limit 8) — "
                                         "keep only position, next step, open points"])

    def test_checkout_behind_its_upstream_is_reported(self):
        remote = self.root.parent / (self.root.name + "-remote.git")
        git(self.root, "init", "-q", "--bare", str(remote))
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(remote)]))
        git(self.root, "remote", "add", "origin", str(remote))
        git(self.root, "push", "-q", "-u", "origin", "main")
        self.assertEqual(self.check(main="origin/main"), [])
        (self.root / "x.txt").write_text("x\n")
        git(self.root, "add", "x.txt")
        git(self.root, "commit", "-qm", "a")
        (self.root / "y.txt").write_text("y\n")
        git(self.root, "add", "y.txt")
        git(self.root, "commit", "-qm", "b")
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "reset", "-q", "--hard", "HEAD~2")
        found = self.check(main="origin/main")
        self.assertIn("behind: main is 2 commits behind origin/main — pull before trusting ROADMAP/STATE here",
                      found)

    def test_branch_tracking_another_branch_is_reported(self):
        # A worktree branch created from origin/main tracks it; with push.default=upstream a bare
        # `git push` then pushed a phase commit straight onto main.
        remote = self.root.parent / (self.root.name + "-remote.git")
        git(self.root, "init", "-q", "--bare", str(remote))
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(remote)]))
        git(self.root, "remote", "add", "origin", str(remote))
        git(self.root, "push", "-q", "-u", "origin", "main")
        self.assertFalse(any(f.startswith("upstream:") for f in self.check(main="origin/main")))
        git(self.root, "switch", "-q", "-c", "phase-4-export", "--track", "origin/main")
        found = [f for f in self.check(main="origin/main", branch="phase-4-export") if f.startswith("upstream:")]
        self.assertEqual(found, ["upstream: phase-4-export tracks origin/main — a bare `git push` can land there: "
                                 "`git branch --unset-upstream`, then push only as "
                                 "`git push -u origin HEAD:refs/heads/phase-4-export`"])
        git(self.root, "push", "-q", "-u", "origin", "HEAD:refs/heads/phase-4-export")
        self.assertFalse(any(f.startswith("upstream:") for f in self.check(main="origin/main")))

    def test_no_upstream_is_silent(self):
        self.assertFalse(any(f.startswith("behind:") for f in self.check()))

    def test_archive_moves_milestone_and_its_gate_summaries(self):
        (self.root / "STATE.md").write_text(
            "# State\n\n## Handoff\nNext: Phase 3\n\n### Gate summary — Phase 1: Database\n- Tier: small\n\n"
            "### Gate summary — Phase 3: Login\n- Tier: large\n\n## Blockers & Risks\nNone.\n")
        self.assertEqual(sc.archive(self.root, "Milestone 1", today=TODAY), 0)
        road = (self.root / "ROADMAP.md").read_text()
        self.assertIn("## Milestone 1: Base\n\nDone: 2 phases (Phase 1 – Phase 2) — details in "
                      "`docs/roadmap-archive/milestone-1-base.md`", road)
        self.assertNotIn("Phase 1 — Database", road)
        self.assertIn("- [~] Phase 3", road)
        arch = (self.root / "docs/roadmap-archive/milestone-1-base.md").read_text()
        self.assertIn("- [x] Phase 1 — Database", arch)
        self.assertIn("### Gate summary — Phase 1: Database", arch)
        state = (self.root / "STATE.md").read_text()
        self.assertNotIn("Phase 1: Database", state)
        self.assertIn("### Gate summary — Phase 3: Login", state)
        self.assertIn("## Blockers & Risks", state)

    def test_second_archive_of_a_milestone_merges_the_stub(self):
        self.assertEqual(sc.archive(self.root, "Milestone 1", today=TODAY), 0)
        road = (self.root / "ROADMAP.md").read_text()
        road = road.replace("details in `docs/roadmap-archive/milestone-1-base.md`\n",
                            "details in `docs/roadmap-archive/milestone-1-base.md`\n- [x] Phase 7 — Late fix @type:backend\n")
        (self.root / "ROADMAP.md").write_text(road)
        self.assertEqual(sc.archive(self.root, "Milestone 1", today=TODAY), 0)
        road = (self.root / "ROADMAP.md").read_text()
        self.assertIn("## Milestone 1: Base\n\nDone: 3 phases (Phase 1 – Phase 2, Phase 7) — details in "
                      "`docs/roadmap-archive/milestone-1-base.md`", road)
        self.assertEqual(road.count("Done: "), 1)
        arch = (self.root / "docs/roadmap-archive/milestone-1-base.md").read_text()
        self.assertIn("- [x] Phase 7 — Late fix", arch)
        self.assertNotIn("Done: 2 phases", arch.split("# Milestone 1: Base", 2)[-1].split("- [x] Phase 7")[0])

    def test_archive_refuses_a_milestone_with_open_phases(self):
        before = (self.root / "ROADMAP.md").read_text()
        self.assertEqual(sc.archive(self.root, "Milestone 2", today=TODAY), 2)
        self.assertEqual((self.root / "ROADMAP.md").read_text(), before)

    def test_archive_keeps_gate_summaries_when_numbers_repeat(self):
        self.write(claim3="@claim:main@2026-10-06",
                   roadmap=ROADMAP.replace("Phase 3 — Login", "Phase 1 — Login"))
        (self.root / "STATE.md").write_text("## Handoff\nx\n\n### Gate summary — Phase 1: Database\n- Tier: small\n")
        self.assertEqual(sc.archive(self.root, "Milestone 1", today=TODAY), 0)
        self.assertIn("Gate summary — Phase 1", (self.root / "STATE.md").read_text())

    def test_dry_run_writes_nothing(self):
        before = (self.root / "ROADMAP.md").read_text()
        self.assertEqual(sc.archive(self.root, "Milestone 1", dry_run=True, today=TODAY), 0)
        self.assertEqual((self.root / "ROADMAP.md").read_text(), before)
        self.assertFalse((self.root / "docs").exists())

    def test_cli_exit_codes(self):
        run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), *a, "--root", str(self.root)],
                                        capture_output=True, text=True)
        self.assertEqual(run("check", "--branch", "main", "--main", "main").returncode, 0)
        self.write(claim3="")
        r = run("check", "--branch", "main", "--main", "main")
        self.assertEqual(r.returncode, 1)
        self.assertIn("unclaimed: Phase 3", r.stdout)
        (self.root / "ROADMAP.md").unlink()
        self.assertEqual(run("check").returncode, 2)

    # --- phase files (.dev/phase-<N>.md) ---

    def test_phase_file_parsed(self):
        self.phase_file("6a", "feat/x", "\n## Quality Gate — Phase 6a: Export\n- [ ] a\n\n## Handoff\nNext: b\n")
        files = sc.phase_files(self.root)
        self.assertEqual(files["6a"], {"path": ".dev/phase-6a.md", "branch": "feat/x",
                                       "sections": ["## Quality Gate — Phase 6a: Export", "## Handoff"]})
        self.assertEqual(files["3"]["branch"], "main")
        self.assertEqual(sorted(files), ["3", "6a"])

    def test_phase_file_without_branch_line_is_invalid(self):
        self.phase_file("3", None, "## Quality Gate — Phase 3: Login\n")
        self.assertIsNone(sc.phase_files(self.root)["3"]["branch"])
        self.assertIn("phase file invalid: .dev/phase-3.md has no 'Branch:' first line", self.check())

    def test_orphan_phase_file_branch_gone(self):
        self.phase_file("4", "feature/gone")
        self.assertIn("orphan phase file: .dev/phase-4.md — branch feature/gone is gone or Phase 4 is done "
                      "on main; save its Handoff and Traps (older: Minor) sections to docs/gates/phase-4.md, "
                      "then delete it (an abandoned phase: ask the user first)", self.check(main="main"))

    def test_orphan_phase_file_done_on_main_after_squash(self):
        git(self.root, "checkout", "-qb", "work")
        road = self.root / "ROADMAP.md"
        road.write_text(road.read_text().replace("- [ ] Phase 4 — Export @type:backend",
                                                 "- [~] Phase 4 — Export @type:backend @claim:work@2026-10-06"))
        self.phase_file("4", "work", "\n## Quality Gate — Phase 4: Export\n")
        (self.root / "export.txt").write_text("x\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "phase 4")
        git(self.root, "checkout", "-q", "main")
        # squash merge: the content arrives on main as a new commit, work is no ancestor of main
        git(self.root, "merge", "-q", "--squash", "work")
        road.write_text(road.read_text().replace("- [~] Phase 4 — Export @type:backend @claim:work@2026-10-06",
                                                 "- [x] Phase 4 — Export @type:backend"))
        (self.root / ".dev" / "phase-4.md").unlink()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "Phase 4 (squash)")
        git(self.root, "checkout", "-q", "work")
        self.assertFalse(sc.is_ancestor(self.root, "work", "main"))
        found = self.check(branch="work", main="main")
        self.assertIn("orphan phase file: .dev/phase-4.md — branch work is gone or Phase 4 is done on main; "
                      "save its Handoff and Traps (older: Minor) sections to docs/gates/phase-4.md, then delete it "
                      "(an abandoned phase: ask the user first)", found)
        self.assertFalse(any(f.startswith("phase file missing") for f in found), found)

    def test_phase_id_with_letter_is_exact(self):
        self.write(claim3="@claim:main@2026-10-06",
                   roadmap=ROADMAP.replace("- [ ] Phase 4 — Export", "- [~] Phase 312a — Export @claim:main@2026-10-06"))
        self.phase_file("312", "main")
        self.assertNotIn("312a", sc.phase_files(self.root))
        self.assertIn("phase file missing: Phase 312a [~] claimed by this branch has no .dev/phase-312a.md",
                      self.check())
        self.phase_file("312a", "main")
        self.phase_file("312a-old", "main")  # not a phase id: '-' is outside [0-9A-Za-z.]
        files = sc.phase_files(self.root)
        self.assertEqual(sorted(files), ["3", "312", "312a"])
        self.assertEqual(files["312a"]["path"], ".dev/phase-312a.md")
        self.assertFalse(any("312a" in f for f in self.check()), self.check())

    def test_missing_phase_file_for_own_claim(self):
        (self.root / ".dev" / "phase-3.md").unlink()
        self.assertEqual(self.check(), ["phase file missing: Phase 3 [~] claimed by this branch has no .dev/phase-3.md"])
        git(self.root, "branch", "session/b")
        self.write(claim3="@claim:session/b@2026-10-06")
        self.assertFalse(any(f.startswith("phase file missing") for f in self.check()))

    def test_bold_phase_lines_are_read(self):
        # Roadmaps often write the phase title in bold; the checks must not go blind on them.
        bold = ROADMAP.replace("- [~] Phase 3 — Login @type:auth {claim3}",
                               "- [!] **Phase 3: Login** @type:auth {claim3}") \
                      .replace("- [ ] Phase 4 — Export", "- [~] __Phase 4: Export__")
        self.write(claim3="", roadmap=bold)
        self.assertEqual(self.check(), ["unclaimed: Phase 3 [!] — claim it before resuming",
                                        "unclaimed: Phase 4 [~] — claim it before resuming"])
        self.assertEqual(sorted(sc.phases(bold.format(claim3=""))), ["1", "2", "3", "4"])
        (self.root / ".dev" / "phase-3.md").unlink(missing_ok=True)
        self.write(claim3="@claim:main@2026-10-06", roadmap=bold)
        (self.root / ".dev" / "phase-3.md").unlink(missing_ok=True)
        self.assertIn("phase file missing: Phase 3 [!] claimed by this branch has no .dev/phase-3.md",
                      self.check())

    def test_italic_titles_and_star_bullets_are_read(self):
        text = "- [!] *Phase 3: Login*\n* [~] Phase 4: Export\n- [x] _Phase 5: Done_\n"
        self.assertEqual({k: v[0] for k, v in sc.phases(text).items()}, {"3": "!", "4": "~", "5": "x"})

    def test_several_milestone_end_pending_lines_are_accepted(self):
        # Parallel workspaces close milestones at the same time: one line per milestone.
        (self.root / "STATE.md").write_text(
            "# State\n\n## Handoff — main\nNext: Phase 3\n\n## Blockers & Risks\n"
            "Milestone End pending: Milestone 1: Base\nMilestone End pending: Milestone 2: Next\n")
        self.assertEqual(self.check(), [])
        rc, out = self.migrate(dry_run=True)
        self.assertFalse(any("Milestone End" in line for line in out), out)

    def test_branch_mismatch(self):
        git(self.root, "branch", "other")
        self.phase_file("3", "other")
        self.assertEqual(self.check(), ["branch mismatch: .dev/phase-3.md says other, claim says main"])

    # --- migrate ---

    LEGACY = ("# State\n\n## Current Position\nPhase 3 gate pending.\n\n## Progress\n- Phase 1 done.\n\n"
              "## Phases\n\n### Phase 3: Login\nNotes on login.\n\n### Phase 4: Export\nNot started.\n\n"
              "## Quality Gate — Phase 3: Login\n- [x] Step A — 5 passed @abc1234\n\n"
              "## CI in background\n- 1a2b3c4 — Phase 3 Login: in_progress\n- 9f8e7d6 — Phase 1 Database: success\n\n"
              "### Gate summary — Phase 1: Database\n- Tier: small\n\n## Blockers & Risks\nNone.\n\n"
              "## Session Continuity\nStopped at Step B.\n")

    def tree(self):
        return {str(p.relative_to(self.root)): p.read_text() for p in self.root.rglob("*")
                if p.is_file() and ".git" not in p.parts}

    def test_migrate_dry_run_writes_nothing(self):
        (self.root / "STATE.md").write_text(self.LEGACY)
        before = self.tree()
        rc, out = self.migrate(dry_run=True)
        self.assertEqual(rc, 0)
        self.assertEqual(self.tree(), before)
        self.assertTrue(any("Quality Gate — Phase 3" in l and ".dev/phase-3.md" in l for l in out), out)

    def test_migrate_moves_sections_and_keeps_words(self):
        (self.root / "STATE.md").write_text(self.LEGACY)
        targets = [".dev/phase-3.md", "docs/gates/phase-1.md", "docs/roadmap-archive/state-2026-10-07.md"]
        count = lambda: sum(sc.words((self.root / p).read_text()) for p in ["STATE.md", *targets]
                            if (self.root / p).is_file())
        before = count()
        rc, out = self.migrate()
        self.assertEqual(rc, 0)
        self.assertGreaterEqual(count(), before)
        phase = (self.root / ".dev/phase-3.md").read_text()
        self.assertEqual(phase.splitlines()[0], "Branch: main")
        self.assertEqual(phase.count("Branch:"), 1)  # existing target is extended, not overwritten
        for part in ("## Quality Gate — Phase 3: Login", "### Phase 3: Login", "- 1a2b3c4 — Phase 3 Login: in_progress"):
            self.assertIn(part, phase)
        gate = (self.root / "docs/gates/phase-1.md").read_text()
        self.assertIn("## Gate summary — Phase 1: Database\n- Tier: small", gate)  # heading normalized
        self.assertIn("- 9f8e7d6 — Phase 1 Database: success", gate)
        arch = (self.root / "docs/roadmap-archive/state-2026-10-07.md").read_text()
        for part in ("## Current Position", "## Progress", "## Session Continuity", "Stopped at Step B."):
            self.assertIn(part, arch)
        state = (self.root / "STATE.md").read_text()
        for part in ("## Blockers & Risks", "### Phase 4: Export", "## CI in background"):
            self.assertIn(part, state)
        for part in ("Quality Gate", "Gate summary", "### Phase 3", "1a2b3c4", "Current Position", "Session Continuity"):
            self.assertNotIn(part, state)
        self.assertIn("kept: '### Phase 4: Export' (no claimed phase)", out)
        self.assertFalse(any(f.startswith("migrate:") for f in self.check()), self.check())
        # a second run extends nothing twice
        rc, out = self.migrate()
        self.assertEqual((self.root / ".dev/phase-3.md").read_text(), phase)

    def test_migrate_moves_old_ci_lines_without_status(self):
        # Old format since v4: `- <sha> — Phase N <name>` under `## CI in background`, no `: status`.
        (self.root / "STATE.md").write_text("# State\n\n## CI in background\n- 1a2b3c4 — Phase 3 Login\n"
                                            "- 9f8e7d6 — Phase 1 Database\n\n## Blockers & Risks\nNone.\n")
        self.assertTrue(any(f.startswith("migrate:") for f in self.check()), self.check())
        rc, out = self.migrate()
        self.assertEqual(rc, 0)
        self.assertIn("- 1a2b3c4 — Phase 3 Login", (self.root / ".dev/phase-3.md").read_text())
        self.assertIn("- 9f8e7d6 — Phase 1 Database", (self.root / "docs/gates/phase-1.md").read_text())
        state = (self.root / "STATE.md").read_text()
        self.assertNotIn("1a2b3c4", state)
        self.assertNotIn("9f8e7d6", state)

    def test_migrate_nested_gate_summary_keeps_its_target(self):
        (self.root / "STATE.md").write_text("# State\n\n## Quality Gate — Phase 3: Login\n- [ ] a\n\n"
                                            "### Gate summary — Phase 1: Database\n- Tier: small\n\n"
                                            "#### Gate summary — Phase 1: Database (old)\n- Tier: tiny\n\n"
                                            "## Blockers & Risks\nNone.\n")
        self.migrate()
        self.assertIn("- [ ] a", (self.root / ".dev/phase-3.md").read_text())
        gate = (self.root / "docs/gates/phase-1.md").read_text()
        self.assertIn("- Tier: small", gate)
        self.assertIn("- Tier: tiny", gate)
        self.assertNotIn("Gate summary", (self.root / ".dev/phase-3.md").read_text())
        self.assertEqual((self.root / "STATE.md").read_text(), "# State\n\n## Blockers & Risks\nNone.\n")

    def test_legacy_project_without_dev_dir_has_no_missing_finding(self):
        import shutil
        shutil.rmtree(self.root / ".dev")
        (self.root / "STATE.md").write_text("# State\n\n## Handoff — main\nNext: x\n\n"
                                            "## Quality Gate — Phase 3: Login\n- [ ] a\n")
        self.assertEqual(self.check(), ["migrate: STATE.md holds 1 phase sections — run state-check.py migrate --dry-run"])

    def test_migrate_creates_phase_file_for_own_claim_without_parts(self):
        import shutil
        shutil.rmtree(self.root / ".dev")
        (self.root / "STATE.md").write_text("# State\n\n## Blockers & Risks\nNone.\n")
        rc, out = self.migrate(dry_run=True)
        self.assertFalse((self.root / ".dev").exists())
        self.assertIn("would create: .dev/phase-3.md (Branch: main)", out)
        rc, out = self.migrate()
        self.assertEqual(rc, 0)
        self.assertEqual((self.root / ".dev/phase-3.md").read_text(), "Branch: main\n")
        self.assertIn("created: .dev/phase-3.md (Branch: main)", out)
        self.assertEqual(self.check(), [])
        # an existing phase file is left as it is
        (self.root / ".dev/phase-3.md").write_text("Branch: main\n\n## Handoff\nNext: z\n")
        self.migrate()
        self.assertEqual((self.root / ".dev/phase-3.md").read_text(), "Branch: main\n\n## Handoff\nNext: z\n")

    def test_migrate_create_with_other_moves_keeps_own_branch(self):
        import shutil
        shutil.rmtree(self.root / ".dev")
        (self.root / "STATE.md").write_text("# State\n\n### Gate summary — Phase 1: Database\n- Tier: small\n")
        rc, out = self.migrate()
        self.assertEqual(rc, 0)
        self.assertIn("created: .dev/phase-3.md (Branch: main)", out)
        self.assertEqual((self.root / ".dev/phase-3.md").read_text().splitlines()[0], "Branch: main")
        self.assertTrue((self.root / "docs/gates/phase-1.md").is_file())
        found = self.check()
        self.assertFalse(any(f.startswith(("phase file invalid", "phase file missing")) for f in found), found)

    def test_migrate_leaves_foreign_claims_in_state(self):
        git(self.root, "branch", "session/b")
        self.write(claim3="@claim:session/b@2026-10-06")
        legacy = ("# State\n\n## Handoff — session/b\nNext: Step B.\n\n"
                  "## Quality Gate — Phase 3: Login\n- [ ] a\n\n"
                  "## CI in background\n- 1a2b3c4 — Phase 3 Login: in_progress\n- 9f8e7d6 — Phase 1 Database: success\n\n"
                  "### Gate summary — Phase 1: Database\n- Tier: small\n")
        (self.root / "STATE.md").write_text(legacy)
        rc, out = self.migrate(branch="main")
        self.assertEqual(rc, 0)
        self.assertFalse((self.root / ".dev/phase-3.md").exists())
        state = (self.root / "STATE.md").read_text()
        for part in ("## Handoff — session/b", "## Quality Gate — Phase 3: Login", "- 1a2b3c4 — Phase 3 Login"):
            self.assertIn(part, state)
        self.assertNotIn("Gate summary", state)
        self.assertNotIn("9f8e7d6", state)
        gate = (self.root / "docs/gates/phase-1.md").read_text()
        self.assertIn("- 9f8e7d6 — Phase 1 Database: success", gate)
        for head in ("## Handoff — session/b", "## Quality Gate — Phase 3: Login",
                     "- 1a2b3c4 — Phase 3 Login: in_progress"):
            self.assertIn(f"kept: '{head}' (claimed by session/b)", out)
        # check on main does not push the foreign phase's parts into migrate:
        self.assertFalse(any(f.startswith("migrate:") for f in self.check()), self.check())

    def test_migrate_handoff_follows_claim(self):
        git(self.root, "branch", "session/b")
        self.write(claim3="@claim:session/b@2026-10-06")
        (self.root / "STATE.md").write_text("# State\n\n## Handoff — session/b\nNext: Step B.\n\n"
                                            "## Handoff — feature/none\nNext: y.\n")
        rc, out = self.migrate(branch="session/b")
        self.assertEqual(rc, 0)
        phase = (self.root / ".dev/phase-3.md").read_text()
        self.assertEqual(phase.splitlines()[0], "Branch: session/b")
        self.assertIn("## Handoff — session/b\nNext: Step B.", phase)
        state = (self.root / "STATE.md").read_text()
        self.assertNotIn("session/b", state)
        self.assertIn("## Handoff — feature/none", state)
        self.assertIn("kept: '## Handoff — feature/none' (no claimed phase)", out)

    def test_check_reports_migrate_for_legacy_state(self):
        (self.root / "STATE.md").write_text("# State\n\n## Handoff — main\nNext: x\n\n"
                                            "## Quality Gate — Phase 3: Login\n- [ ] a\n\n"
                                            "### Gate summary — Phase 1: Database\n- Tier: small\n")
        self.assertEqual(self.check(), ["migrate: STATE.md holds 2 phase sections — run state-check.py migrate --dry-run"])

    def test_monorepo_subdir(self):
        app = self.root / "apps" / "web"
        app.mkdir(parents=True)
        (app / "ROADMAP.md").write_text(ROADMAP.format(claim3="@claim:main@2026-10-06"))
        self.phase_file("3", "main", root=app)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "app")
        git(self.root, "checkout", "-qb", "work")
        road = app / "ROADMAP.md"
        road.write_text(road.read_text().replace("- [ ] Phase 4 — Export @type:backend",
                                                 "- [~] Phase 4 — Export @type:backend @claim:work@2026-10-06"))
        self.phase_file("4", "work", root=app)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "claim 4")
        git(self.root, "checkout", "-q", "main")
        road.write_text(road.read_text().replace("- [ ] Phase 4", "- [x] Phase 4"))
        git(self.root, "commit", "-qam", "Phase 4 done")
        git(self.root, "checkout", "-q", "work")
        self.assertEqual(sorted(sc.phase_files(app)), ["3", "4"])
        found = sc.check(app, main="main", branch="work", today=TODAY)
        self.assertIn("orphan phase file: .dev/phase-4.md — branch work is gone or Phase 4 is done on main; "
                      "save its Handoff and Traps (older: Minor) sections to docs/gates/phase-4.md, then delete it "
                      "(an abandoned phase: ask the user first)", found)
        (app / "STATE.md").write_text("# State\n\n### Gate summary — Phase 1: Database\n- Tier: small\n")
        self.assertEqual(sc.migrate(app, today=TODAY), 0)
        self.assertTrue((app / "docs/gates/phase-1.md").is_file())
        self.assertFalse((self.root / "docs").exists())

    # --- marker .dev/.gitkeep (migrated <=> on <main>) ---

    def test_migrate_always_creates_the_marker(self):
        import shutil
        shutil.rmtree(self.root / ".dev")
        self.write(claim3="")  # no claim, nothing to move
        (self.root / "STATE.md").write_text("# State\n\n## Blockers & Risks\nNone.\n")
        rc, out = self.migrate(dry_run=True)
        self.assertFalse((self.root / ".dev").exists())
        rc, out = self.migrate()
        self.assertEqual(rc, 0)
        self.assertEqual((self.root / ".dev/.gitkeep").read_text(), "")
        self.assertIn("created: .dev/.gitkeep", out)

    def test_marker_decides_phase_file_missing(self):
        (self.root / ".dev" / "phase-3.md").unlink()
        (self.root / ".dev" / ".gitkeep").unlink()
        self.assertFalse(any(f.startswith("phase file missing") for f in self.check()), self.check())
        (self.root / ".dev" / ".gitkeep").write_text("")
        self.assertIn("phase file missing: Phase 3 [~] claimed by this branch has no .dev/phase-3.md", self.check())

    def test_migrate_finding_counts_unclaimed_parts_until_the_marker_exists(self):
        import shutil
        shutil.rmtree(self.root / ".dev")
        (self.root / "STATE.md").write_text("# State\n\n## Phases\n\n### Phase 4: Export\nNot started.\n\n"
                                            "## Handoff — feature/none\nNext: y.\n")
        # Phase 4 is unclaimed (kept by migrate); the handoff is left to `orphan handoff:`
        self.assertIn("migrate: STATE.md holds 1 phase sections — run state-check.py migrate --dry-run", self.check())
        # the marker on <main> alone counts as migrated
        (self.root / ".dev").mkdir()
        (self.root / ".dev" / ".gitkeep").write_text("")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "marker")
        git(self.root, "checkout", "-qb", "work")
        git(self.root, "rm", "-q", ".dev/.gitkeep")
        git(self.root, "commit", "-qm", "drop marker here")
        found = sc.check(self.root, main="main", branch="work", today=TODAY)
        self.assertFalse(any(f.startswith("migrate:") for f in found), found)

    def test_migrate_twice_after_rebase_conflict_adds_nothing_twice(self):
        (self.root / "STATE.md").write_text(self.LEGACY)
        self.migrate()
        files = {p: (self.root / p).read_text() for p in
                 (".dev/phase-3.md", "docs/gates/phase-1.md", "docs/roadmap-archive/state-2026-10-07.md")}
        state = (self.root / "STATE.md").read_text()
        # STATE.md conflict: <main>'s old STATE.md is taken, migrate runs again
        (self.root / "STATE.md").write_text(self.LEGACY)
        rc, out = self.migrate()
        self.assertEqual(rc, 0)
        for p, before in files.items():
            self.assertEqual((self.root / p).read_text(), before, p)
        self.assertEqual((self.root / "STATE.md").read_text(), state)

    # Old projects started their phase numbers again in every milestone (`Phase 4 (M2)`, `Phase 4 (M3)`),
    # wrote `Gate-Summary` and German section names.
    RESTART = ("# Stand\n\n## Gate-Summary — Phase 4 (M3): Audit-Ansicht\n- Tier: large\n- M3 vier\n\n"
               "## Gate-Summary — Phase 2.1 (M3): Datenquelle\n- M3 zwei-eins\n\n## Blocker & Risiken\nKeine.\n\n"
               "## Gate-Summary — Phase 4 (M2): Kassenexport (+ 4a Hebung)\n- M2 vier\n\n"
               "### Unterabschnitt\n- gehört zu M2 vier\n")

    def moved_to(self, out, head, target):
        return any(l.startswith(f"{p}: '{head}' → {target} (") for l in out for p in ("moved", "would move"))

    def test_migrate_recurring_phase_number_gets_one_gate_file_per_milestone(self):
        (self.root / "STATE.md").write_text(self.RESTART)
        rc, out = self.migrate()
        self.assertEqual(rc, 0)
        gates = self.root / "docs/gates"
        self.assertFalse((gates / "phase-4.md").exists(), out)
        m3, m2 = (gates / "phase-4-m3.md").read_text(), (gates / "phase-4-m2.md").read_text()
        self.assertIn("- M3 vier", m3)
        self.assertNotIn("M2 vier", m3)
        for part in ("- M2 vier", "### Unterabschnitt", "- gehört zu M2 vier"):
            self.assertIn(part, m2)
        self.assertNotIn("M3 vier", m2)
        # a number that occurs once keeps the plain name
        self.assertIn("- M3 zwei-eins", (gates / "phase-2.1.md").read_text())
        self.assertTrue(self.moved_to(out, "## Gate-Summary — Phase 4 (M2): Kassenexport (+ 4a Hebung)",
                                      "docs/gates/phase-4-m2.md"), out)
        self.assertEqual((self.root / "STATE.md").read_text(), "# Stand\n\n## Blocker & Risiken\nKeine.\n")
        # a rerun (STATE.md conflict, old STATE.md taken) picks the same files and adds nothing twice
        files = {p: p.read_text() for p in gates.iterdir()}
        (self.root / "STATE.md").write_text(self.RESTART)
        self.migrate()
        self.assertEqual({p: p.read_text() for p in gates.iterdir()}, files)
        self.assertEqual((self.root / "STATE.md").read_text(), "# Stand\n\n## Blocker & Risiken\nKeine.\n")

    def test_migrate_gate_heading_is_normalized_and_keeps_its_details(self):
        (self.root / "STATE.md").write_text(
            self.RESTART + "\n## Context\n\n### Gate-Summary — Phase 15: Solar + Farbe\n- Tier: small\n\n"
            "## Ältere\n\n#### Gate-Summary (Re-Gate) — Phase 16: Export\n- Tier: small\n")
        self.migrate()
        gates = self.root / "docs/gates"
        self.assertEqual((gates / "phase-15.md").read_text(),
                         "## Gate summary — Phase 15: Solar + Farbe\n- Tier: small\n")
        self.assertTrue((gates / "phase-4-m2.md").read_text().startswith(
            "## Gate summary — Phase 4 (M2): Kassenexport (+ 4a Hebung)\n- M2 vier\n"))
        self.assertTrue((gates / "phase-4-m3.md").read_text().startswith(
            "## Gate summary — Phase 4 (M3): Audit-Ansicht\n"))
        # text between "Gate-Summary" and "Phase" is kept: the old heading follows verbatim
        self.assertEqual((gates / "phase-16.md").read_text(),
                         "## Gate summary — Phase 16: Export\nOld heading: Gate-Summary (Re-Gate) — Phase 16: Export\n"
                         "- Tier: small\n")
        # an already standard heading stays as it is
        (self.root / "STATE.md").write_text("# State\n\n## Gate summary — Phase 1: Database\n- Tier: small\n")
        self.migrate()
        self.assertIn("## Gate summary — Phase 1: Database\n- Tier: small",
                      (gates / "phase-1.md").read_text())

    def test_migrate_untagged_recurring_gate_summaries_are_named(self):
        (self.root / "STATE.md").write_text(
            "# State\n\n## Gate-Summary — Phase 4: Erste\n- a\n\n## Gate-Summary — Phase 4: Zweite\n- b\n\n"
            "## Gate-Summary — Phase 4 (M2): Dritte\n- c\n")
        rc, out = self.migrate()
        gates = self.root / "docs/gates"
        plain = (gates / "phase-4.md").read_text()
        self.assertIn("- a", plain)
        self.assertIn("- b", plain)
        self.assertNotIn("- c", plain)
        self.assertIn("- c", (gates / "phase-4-m2.md").read_text())
        self.assertIn("note: 2 gate summaries of Phase 4 name no milestone → both in docs/gates/phase-4.md; "
                      "check whether they belong to different milestones", out)

    def test_migrate_never_appends_silently_to_an_existing_gate_file(self):
        gates = self.root / "docs/gates"
        gates.mkdir(parents=True)
        (gates / "phase-4.md").write_text("## Gate summary — Phase 4: Neu\n- current milestone\n")
        (gates / "phase-5.md").write_text("## Gate summary — Phase 5: Neu\n- current milestone\n")
        (self.root / "STATE.md").write_text(
            "# State\n\n## Gate-Summary — Phase 4 (M2): Alt\n- old m2\n\n## Gate-Summary — Phase 5: Alt\n- old\n")
        rc, out = self.migrate(dry_run=True)
        self.assertTrue(self.moved_to(out, "## Gate-Summary — Phase 4 (M2): Alt", "docs/gates/phase-4-m2.md"), out)
        five = [l for l in out if "Phase 5: Alt" in l]
        self.assertEqual(len(five), 1, out)
        self.assertTrue(five[0].startswith("would move: '## Gate-Summary — Phase 5: Alt' → docs/gates/phase-5.md (")
                        and five[0].endswith("words; appended to the existing file)"), five)
        self.migrate()
        self.assertEqual((gates / "phase-4.md").read_text(), "## Gate summary — Phase 4: Neu\n- current milestone\n")
        self.assertIn("- old m2", (gates / "phase-4-m2.md").read_text())
        five = (gates / "phase-5.md").read_text()
        self.assertTrue(five.startswith("## Gate summary — Phase 5: Neu\n- current milestone\n"), five)
        self.assertIn("## Gate summary — Phase 5: Alt\n- old", five)

    def test_migrate_archives_german_section_names(self):
        (self.root / "STATE.md").write_text(
            "# Stand\n\n## Aktuelle Position\nPhase 3.\n\n## Fortschritt\n- 1 von 4\n\n## Kernziel\nBleibt.\n\n"
            "## Fortschrittsbericht\nBleibt auch.\n\n## Aktuelle Positionierung\nBleibt.\n\n"
            "## Session-Kontinuität\nZuletzt: Schritt B.\n\n## Sitzungs-Kontinuität\nAlt.\n\n"
            "## Sitzungskontinuität\nNoch älter.\n")
        rc, out = self.migrate()
        arch = (self.root / "docs/roadmap-archive/state-2026-10-07.md").read_text()
        for part in ("## Aktuelle Position\nPhase 3.", "## Fortschritt\n- 1 von 4", "## Session-Kontinuität\nZuletzt",
                     "## Sitzungs-Kontinuität\nAlt.", "## Sitzungskontinuität\nNoch älter."):
            self.assertIn(part, arch)
        self.assertEqual((self.root / "STATE.md").read_text(),
                         "# Stand\n\n## Kernziel\nBleibt.\n\n## Fortschrittsbericht\nBleibt auch.\n\n"
                         "## Aktuelle Positionierung\nBleibt.\n")

    def test_migrate_parts_of_a_reused_phase_number_follow_their_milestone_or_stay(self):
        # ROADMAP lists Phase 3 twice (numbers restarted); the old M1 record must not reach the live .dev/phase-3.md
        self.write(claim3="@claim:main@2026-10-06", roadmap=ROADMAP.replace(
            "- [—] Phase 2 — Old idea @type:ui", "- [—] Phase 2 — Old idea @type:ui\n- [x] Phase 3 — Old login"))
        (self.root / "STATE.md").write_text(
            "# State\n\n## Gate-Summary — Phase 1 (M 1): A\n- a\n\n## Gate-Summary — Phase 1 (Meilenstein 2): B\n- b\n\n"
            "## Quality Gate — Phase 1 (M1): A\n- [x] qa\n\n## Quality Gate — Phase 1 (M2): B\n- [x] qb\n\n"
            "## Quality Gate — Phase 1: ohne\n- [x] q0\n\n## Quality Gate — Phase 3 (M1): Old login\n- [x] q3\n\n"
            "## CI\n- 1a2b3c4 — Phase 3 Login: success\n")
        before = (self.root / ".dev/phase-3.md").read_text()
        rc, out = self.migrate()
        gates = self.root / "docs/gates"
        m1, m2 = (gates / "phase-1-m1.md").read_text(), (gates / "phase-1-m2.md").read_text()
        self.assertIn("- a", m1)
        self.assertIn("- [x] qa", m1)
        self.assertIn("- b", m2)
        self.assertIn("- [x] qb", m2)
        self.assertFalse((gates / "phase-1.md").exists())
        self.assertEqual((self.root / ".dev/phase-3.md").read_text(), before)
        state = (self.root / "STATE.md").read_text()
        for part in ("## Quality Gate — Phase 1: ohne", "## Quality Gate — Phase 3 (M1): Old login",
                     "- 1a2b3c4 — Phase 3 Login: success"):
            self.assertIn(part, state)
            self.assertIn(f"kept: '{part}' (phase number used in several milestones — move it by hand)", out)

    def test_migrate_part_naming_an_archived_milestone_stays(self):
        # ROADMAP lists Phase 3 once (Milestone 2, claimed here); M1's Phase 3 was archived long ago
        (self.root / "STATE.md").write_text("# State\n\n## Quality Gate — Phase 3 (M1): Old three\n- [x] old\n\n"
                                            "## Quality Gate — Phase 3 (M2): Login\n- [ ] now\n")
        before = (self.root / ".dev/phase-3.md").read_text()
        rc, out = self.migrate()
        phase = (self.root / ".dev/phase-3.md").read_text()
        self.assertNotIn("- [x] old", phase)
        self.assertIn("- [ ] now", phase)
        self.assertIn("kept: '## Quality Gate — Phase 3 (M1): Old three' (phase number used in several milestones "
                      "— move it by hand)", out)
        self.assertIn("- [x] old", (self.root / "STATE.md").read_text())

    # After a STATE.md merge conflict an older STATE.md comes back and migrate runs again — on another day,
    # or after the gate files were split by milestone. A part whose text is already in a gate or archive file
    # is only removed from STATE.md; a different version of it stays there.

    def test_migrate_rerun_on_a_later_day_archives_nothing_twice(self):
        (self.root / "STATE.md").write_text(self.LEGACY)
        self.migrate()
        state = (self.root / "STATE.md").read_text()
        (self.root / "STATE.md").write_text(self.LEGACY)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sc.migrate(self.root, dry_run=True, today=datetime.date(2026, 10, 9), branch="main")
        out = buf.getvalue().splitlines()
        self.assertIn("already in docs/roadmap-archive/state-2026-10-07.md: '## Current Position' "
                      "(would be removed from STATE.md, not appended again)", out)
        with contextlib.redirect_stdout(io.StringIO()):
            sc.migrate(self.root, today=datetime.date(2026, 10, 9), branch="main")
        self.assertFalse((self.root / "docs/roadmap-archive/state-2026-10-09.md").exists())
        self.assertEqual((self.root / "STATE.md").read_text(), state)

    def test_migrate_rerun_after_a_milestone_split_adds_no_second_gate_file(self):
        (self.root / "STATE.md").write_text(self.RESTART)
        self.migrate()
        gates = self.root / "docs/gates"
        files = {p.name: p.read_text() for p in gates.iterdir()}
        # the restored STATE.md holds only M3's summary of Phase 4: the number now occurs once
        (self.root / "STATE.md").write_text("# Stand\n\n## Gate-Summary — Phase 4 (M3): Audit-Ansicht\n- Tier: large\n"
                                            "- M3 vier\n\n## Blocker & Risiken\nKeine.\n")
        rc, out = self.migrate()
        self.assertEqual({p.name: p.read_text() for p in gates.iterdir()}, files)
        self.assertIn("already in docs/gates/phase-4-m3.md: '## Gate-Summary — Phase 4 (M3): Audit-Ansicht' "
                      "(removed from STATE.md, not appended again)", out)
        self.assertEqual((self.root / "STATE.md").read_text(), "# Stand\n\n## Blocker & Risiken\nKeine.\n")

    def test_migrate_rerun_with_a_new_milestone_does_not_copy_the_old_record(self):
        # first migration: Phase 4 occurred once (M2) -> phase-4.md; later STATE.md holds M3 too, and M2 again
        (self.root / "STATE.md").write_text("# Stand\n\n## Gate-Summary — Phase 4 (M2): Alt\n- M2 vier\n")
        self.migrate()
        gates = self.root / "docs/gates"
        two = (gates / "phase-4.md").read_text()
        (self.root / "STATE.md").write_text("# Stand\n\n## Gate-Summary — Phase 4 (M2): Alt\n- M2 vier\n\n"
                                            "## Gate-Summary — Phase 4 (M3): Neu\n- M3 vier\n")
        rc, out = self.migrate()
        self.assertEqual((gates / "phase-4.md").read_text(), two)
        self.assertFalse((gates / "phase-4-m2.md").exists(), out)
        self.assertIn("- M3 vier", (gates / "phase-4-m3.md").read_text())
        self.assertIn("already in docs/gates/phase-4.md: '## Gate-Summary — Phase 4 (M2): Alt' "
                      "(removed from STATE.md, not appended again)", out)
        self.assertEqual((self.root / "STATE.md").read_text(), "# Stand\n")

    def test_migrate_gate_summary_already_in_a_milestone_archive_stays_out_of_docs_gates(self):
        # `archive` moved it verbatim (old heading) into the milestone's archive file
        arch = self.root / "docs/roadmap-archive"
        arch.mkdir(parents=True)
        (arch / "milestone-1-base.md").write_text(
            "# Milestone 1: Base — archived\n\n### Gate summary — Phase 1: Database\n- Tier: small\n")
        (self.root / "STATE.md").write_text("# State\n\n### Gate summary — Phase 1: Database\n- Tier: small\n\n"
                                            "## Blockers\nNone.\n")
        rc, out = self.migrate()
        self.assertFalse((self.root / "docs/gates/phase-1.md").exists(), out)
        self.assertIn("already in docs/roadmap-archive/milestone-1-base.md: '### Gate summary — Phase 1: Database' "
                      "(removed from STATE.md, not appended again)", out)
        self.assertEqual((self.root / "STATE.md").read_text(), "# State\n\n## Blockers\nNone.\n")

    def test_migrate_different_version_of_a_moved_part_stays_in_state(self):
        (self.root / "STATE.md").write_text(self.RESTART)
        self.migrate()
        gates = self.root / "docs/gates"
        files = {p.name: p.read_text() for p in gates.iterdir()}
        # an older STATE.md whose M2 summary was written differently (an earlier gate run)
        old = "## Gate-Summary — Phase 4 (M2): Kassenexport (+ 4a Hebung)\n- M2 vier, erster Lauf\n"
        (self.root / "STATE.md").write_text("# Stand\n\n" + old)
        rc, out = self.migrate()
        self.assertEqual({p.name: p.read_text() for p in gates.iterdir()}, files)
        self.assertIn("kept: '## Gate-Summary — Phase 4 (M2): Kassenexport (+ 4a Hebung)' (a different version is in "
                      "docs/gates/phase-4-m2.md — compare them and merge by hand)", out)
        self.assertEqual((self.root / "STATE.md").read_text(), "# Stand\n\n" + old)

    def test_migrate_already_there_means_whole_lines(self):
        # the characters occur in a record, but not as the lines STATE.md has: not "already there"
        gates = self.root / "docs/gates"
        gates.mkdir(parents=True)
        (gates / "phase-10.md").write_text("## Quality Gate — Phase 1: A\n- Result: passed only after 3 reruns\n"
                                           "- 1a2b3c4 — Phase 1 A: success? no: failure on rerun\n")
        state = ("# State\n\n## Quality Gate — Phase 1: A\n- Result: pass\n\n## CI\n"
                 "- 1a2b3c4 — Phase 1 A: success\n")
        (self.root / "STATE.md").write_text(state)
        rc, out = self.migrate()
        self.assertFalse(any(l.startswith("already in") for l in out), out)
        one = (gates / "phase-1.md").read_text()
        self.assertIn("## Quality Gate — Phase 1: A\n- Result: pass\n", one)
        self.assertIn("- 1a2b3c4 — Phase 1 A: success\n", one)
        # trailing blanks do not hide a whole-line match
        (self.root / "STATE.md").write_text("# State\n\n## Quality Gate — Phase 1: A  \n- Result: pass\n")
        rc, out = self.migrate()
        self.assertIn("already in docs/gates/phase-1.md: '## Quality Gate — Phase 1: A' "
                      "(removed from STATE.md, not appended again)", out)

    def test_migrate_substring_in_the_target_itself_is_appended_not_dropped(self):
        gates = self.root / "docs/gates"
        gates.mkdir(parents=True)
        (gates / "phase-1.md").write_text("- 1a2b3c4 — Phase 1 A: success? no: failure on rerun\n")
        (self.root / "STATE.md").write_text("# S\n\n- 1a2b3c4 — Phase 1 A: success\n")
        rc, out = self.migrate()
        self.assertIn("moved: '- 1a2b3c4 — Phase 1 A: success' → docs/gates/phase-1.md (7 words; appended to the "
                      "existing file)", out)
        self.assertEqual((gates / "phase-1.md").read_text(), "- 1a2b3c4 — Phase 1 A: success? no: failure on rerun\n\n"
                         "- 1a2b3c4 — Phase 1 A: success\n")
        self.assertEqual((self.root / "STATE.md").read_text(), "# S\n")

    def test_migrate_untagged_note_counts_parts_already_there(self):
        (self.root / "STATE.md").write_text("# State\n\n## Gate-Summary — Phase 4: Erste\n- a\n")
        self.migrate()
        (self.root / "STATE.md").write_text(
            "# State\n\n## Gate-Summary — Phase 4: Erste\n- a\n\n## Gate-Summary — Phase 4: Zweite\n- b\n")
        rc, out = self.migrate()
        self.assertIn("note: 2 gate summaries of Phase 4 name no milestone → both in docs/gates/phase-4.md; "
                      "check whether they belong to different milestones", out)

    def test_german_session_continuity_counts_as_handoff(self):
        (self.root / "STATE.md").write_text("# Stand\n" + "x\n" * 90 + "## Session-Kontinuität\nWeiter mit Phase 3.\n")
        self.assertIn("handoff: '## Session-Kontinuität' at line 92 — move it into the first 80 lines", self.check())

    def test_cli_migrate_dry_run(self):
        (self.root / "STATE.md").write_text(self.LEGACY)
        r = subprocess.run([sys.executable, str(SCRIPT), "migrate", "--root", str(self.root), "--dry-run",
                            "--branch", "main"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(".dev/phase-3.md", r.stdout)
        self.assertEqual((self.root / "STATE.md").read_text(), self.LEGACY)

    # --- standard frontmatter, size and `align` (one layout for every project) ---

    OLD_FM = ("---\nproject: shop\ngoal: Opticians reorder lenses in two clicks\n"
              "phase-types:\n  backend: [scan-similar-bugs, requesting-code-review]\n  ui:\n"
              "    - requesting-code-review\n    - playwright-cli   # browser checks\n"
              "skills:\n  pre-release: [security-audit]\n"
              "defaults:\n  second-opinion: codex\n  # slim since the pilot\n  gate: slim\n  builder: claude\n"
              "commands:\n  test: pnpm vitest run\n---\n")

    def body(self, claim3="@claim:main@2026-10-06"):
        return ROADMAP.split("---\n", 2)[2].format(claim3=claim3)

    def align(self, dry_run=False):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sc.align(self.root, dry_run=dry_run, today=TODAY)
        return rc, buf.getvalue()

    def test_standard_frontmatter_is_silent(self):
        self.assertFalse(any(f.startswith("frontmatter:") for f in self.check()))

    def test_non_standard_frontmatter_is_reported(self):
        (self.root / "ROADMAP.md").write_text(self.OLD_FM + self.body())
        found = [f for f in self.check() if f.startswith("frontmatter:")]
        self.assertEqual(len(found), 1, found)
        for item in ("flow: missing", "builder: claude", "gate: slim", "top-level phase-types",
                     "top-level skills", "goal: in frontmatter", "phase-types.backend: plain list",
                     "/dev init align"):
            self.assertIn(item, found[0])
        self.assertNotIn("second-opinion", found[0])

    def test_missing_frontmatter_is_reported(self):
        (self.root / "ROADMAP.md").write_text(self.body())
        self.assertIn("frontmatter: not the /dev standard (no frontmatter) — run /dev init align", self.check())

    def test_roadmap_limit_is_5000_words(self):
        self.assertEqual(sc.ROADMAP_LIMIT, 5000)
        self.write(claim3="@claim:main@2026-10-06", roadmap=ROADMAP + "\n## Notes\n" + "word " * 4960)
        self.assertTrue(any(f.startswith("size: ROADMAP.md") for f in self.check()))

    def test_align_sets_the_standard_and_keeps_other_settings(self):
        (self.root / "ROADMAP.md").write_text(self.OLD_FM + self.body())
        (self.root / "STATE.md").write_text("# demo — Project State\n## Core Value\n## Constraints\n")
        rc, out = self.align()
        self.assertEqual(rc, 0, out)
        road = (self.root / "ROADMAP.md").read_text()
        fm = road.split("---\n")[1]
        self.assertEqual(fm, "project: shop\n"
                             "defaults:\n  second-opinion: codex\n  flow: lean\n  builder: codex\n"
                             "  phase-types:\n"
                             "    backend: { pre: [], post: [scan-similar-bugs, requesting-code-review] }\n"
                             "    ui: { pre: [], post: [requesting-code-review, playwright-cli] }  # browser checks\n"
                             "  skills:\n    pre-release: [security-audit]\n"
                             "commands:\n  test: pnpm vitest run\n")
        self.assertIn("## Core Value\nOpticians reorder lenses in two clicks\n",
                      (self.root / "STATE.md").read_text())
        self.assertEqual(sc.frontmatter_issues(road), [])
        self.assertIn("# shop — Roadmap\n", road)
        self.assertIn("- [~] Phase 3 — Login @type:auth @claim:main@2026-10-06", road)

    def test_align_twice_changes_nothing(self):
        (self.root / "ROADMAP.md").write_text(self.OLD_FM + self.body())
        self.align()
        files = {p: (self.root / p).read_text() for p in ("ROADMAP.md", "STATE.md")}
        rc, out = self.align()
        self.assertEqual(rc, 0)
        for p, before in files.items():
            self.assertEqual((self.root / p).read_text(), before, p)
        self.assertIn("align: nothing to change", out)

    def test_align_without_frontmatter_writes_the_standard(self):
        (self.root / "ROADMAP.md").write_text(self.body())
        self.assertEqual(self.align()[0], 0)
        road = (self.root / "ROADMAP.md").read_text()
        self.assertTrue(road.startswith("---\ndefaults:\n  second-opinion: codex\n  flow: lean\n  builder: codex\n---\n"))
        self.assertEqual(sc.frontmatter_issues(road), [])

    def test_align_dry_run_writes_nothing(self):
        (self.root / "ROADMAP.md").write_text(self.OLD_FM + self.body() + "\n## Notes\n" + "word " * 5100)
        before = (self.root / "ROADMAP.md").read_text()
        rc, out = self.align(dry_run=True)
        self.assertEqual(rc, 0)
        self.assertEqual((self.root / "ROADMAP.md").read_text(), before)
        self.assertFalse((self.root / "docs").exists())
        self.assertIn("dry run", out)

    BIG = """---
project: shop
defaults:
  second-opinion: codex
  flow: lean
  builder: claude
  gate: slim
---
# Roadmap

Intro line.

## Milestone 1: Catalog
Goal: browse
- [x] Phase 1 — List @type:ui
  - Decisions: {d1}
- [—] Phase 2 — Old idea @type:ui

## Milestone 2: Accounts
Goal: sign in
Done when: a user signs in
- [x] Phase 3 — Login @type:auth
  - Decisions: {d3}
  - Criteria:
    - Given a user, When they sign in, Then they see the start page
- [~] Phase 4 — Addresses @type:backend @claim:phase-4-addresses@2026-10-06
- [x] Phase 5 — Logout @type:auth
- [ ] Phase 6 — Delete account @type:auth
"""

    def big(self):
        return self.BIG.format(d1="alpha " * 600, d3="beta " * 5200)

    def test_align_archives_a_large_roadmap_verbatim_and_keeps_phase_state(self):
        text = self.big()
        (self.root / "ROADMAP.md").write_text(text)
        rc, out = self.align()
        self.assertEqual(rc, 0, out)
        road = (self.root / "ROADMAP.md").read_text()
        self.assertLessEqual(sc.words(road), sc.ROADMAP_LIMIT)
        m1 = (self.root / "docs/roadmap-archive/milestone-1-catalog.md").read_text()
        m2 = (self.root / "docs/roadmap-archive/milestone-2-accounts.md").read_text()
        for line in text.split("---\n", 2)[2].splitlines()[4:]:
            if line.strip() and line not in road:
                self.assertTrue(line in m1 or line in m2, line)   # every moved line is in an archive, verbatim
        self.assertIn("## Milestone 1: Catalog\n\nDone: 2 phases (Phase 1 – Phase 2) — details in "
                      "`docs/roadmap-archive/milestone-1-catalog.md`", road)
        self.assertIn("Done when: a user signs in\nDone: 2 phases (Phase 3, Phase 5) — details in "
                      "`docs/roadmap-archive/milestone-2-accounts.md`\n"
                      "- [~] Phase 4 — Addresses @type:backend @claim:phase-4-addresses@2026-10-06\n"
                      "- [ ] Phase 6 — Delete account @type:auth\n", road)
        self.assertIn("# shop — Roadmap\nArchive: finished milestones and phases, verbatim, in `docs/roadmap-archive/`.\n", road)
        self.assertNotIn("gate:", road.split("---\n")[1])
        self.assertIn("builder: codex", road)
        self.assertIn("phases: 2 open unchanged, 4 done archived verbatim", out)
        # the milestone closes later: the stub merges as before
        road = road.replace("- [~] Phase 4 — Addresses @type:backend @claim:phase-4-addresses@2026-10-06",
                            "- [x] Phase 4 — Addresses @type:backend").replace("- [ ] Phase 6", "- [x] Phase 6")
        (self.root / "ROADMAP.md").write_text(road)
        self.assertEqual(sc.archive(self.root, "Milestone 2: Accounts", today=TODAY), 0)
        self.assertIn("Done: 4 phases (Phase 3, Phase 5, Phase 4 – Phase 6) — details in",
                      (self.root / "ROADMAP.md").read_text())

    def test_align_small_roadmap_archives_nothing(self):
        (self.root / "ROADMAP.md").write_text(self.BIG.format(d1="a", d3="b"))
        rc, out = self.align()
        self.assertEqual(rc, 0)
        self.assertFalse((self.root / "docs").exists())
        self.assertIn("- [x] Phase 1 — List", (self.root / "ROADMAP.md").read_text())

    def test_align_refuses_two_phase_type_blocks(self):
        (self.root / "ROADMAP.md").write_text("---\nphase-types:\n  ui: [a]\ndefaults:\n  phase-types:\n"
                                              "    backend: [b]\n---\n" + self.body())
        before = (self.root / "ROADMAP.md").read_text()
        rc, out = self.align()
        self.assertEqual(rc, 2)
        self.assertIn("by hand", out)
        self.assertEqual((self.root / "ROADMAP.md").read_text(), before)

    def test_cli_align(self):
        (self.root / "ROADMAP.md").write_text(self.OLD_FM + self.body())
        r = subprocess.run([sys.executable, str(SCRIPT), "align", "--root", str(self.root)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("builder: codex", (self.root / "ROADMAP.md").read_text())

    # --- project archive settings (defaults.archive), guards, STATE.md left to migrate ---

    KEEP_FM = ("---\nproject: shop\ndefaults:\n  second-opinion: codex\n  flow: lean\n  builder: codex\n"
               "  archive:\n    keep:\n      - '[—]'   # the guard test reads them\n      - '-core'\n---\n")

    def guard(self, name="tests/roadmap-guard.test.ts", text="readFileSync('ROADMAP.md')"):
        f = self.root / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "guard")

    def archive_out(self, name):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sc.archive(self.root, name, today=TODAY)
        return rc, buf.getvalue()

    def test_archive_settings_are_read_from_the_frontmatter(self):
        fm = self.KEEP_FM.replace("---\n", "", 1).split("---\n")[0].split("\n")
        self.assertEqual(sc.archive_settings(fm), ({"keep": ["[—]", "-core"], "prefix": ""}, None))
        self.assertEqual(sc.archive_settings(["defaults:", "  archive:", "    prefix: roadmap-erledigt-"]),
                         ({"keep": [], "prefix": "roadmap-erledigt-"}, None))
        self.assertEqual(sc.archive_settings(["defaults:", "  archive:", "    keep: ['[—]', '-core']"])[0]["keep"],
                         ["[—]", "-core"])
        self.assertIsNotNone(sc.archive_settings(["defaults:", "  archive: { keep: [x] }"])[1])
        doc = (SCRIPT.parents[1] / "roadmap-creation.md").read_text()
        example = doc.split("```yaml\n")[-1].split("```")[0].split("\n")
        self.assertEqual(sc.archive_settings([l[3:] for l in example])[0],
                         {"keep": ["[—]", "-core"], "prefix": "roadmap-erledigt-"})

    def test_archive_leaves_kept_phases_in_the_roadmap(self):
        (self.root / "ROADMAP.md").write_text(self.KEEP_FM + self.body())
        rc, out = self.archive_out("Milestone 1")
        self.assertEqual(rc, 0, out)
        road = (self.root / "ROADMAP.md").read_text()
        self.assertIn("## Milestone 1: Base\n\nDone: 1 phase (Phase 1) — details in "
                      "`docs/roadmap-archive/milestone-1-base.md`\n\n- [—] Phase 2 — Old idea @type:ui\n", road)
        arch = (self.root / "docs/roadmap-archive/milestone-1-base.md").read_text()
        self.assertIn("- [x] Phase 1 — Database", arch)
        self.assertNotIn("Phase 2", arch)
        self.assertIn("kept: 1 phase", out)
        # a second run has nothing left to move and changes nothing
        before = road, arch
        rc, out = self.archive_out("Milestone 1")
        self.assertEqual(rc, 0)
        self.assertEqual(((self.root / "ROADMAP.md").read_text(),
                          (self.root / "docs/roadmap-archive/milestone-1-base.md").read_text()), before)

    def test_align_keeps_guarded_phases_and_a_rerun_changes_nothing(self):
        text = self.big().replace("  builder: claude\n  gate: slim\n", "  builder: codex\n  archive:\n"
                                  "    keep: ['[—]', '-core']\n").replace("Phase 3 — Login", "Phase 3 — Login-core")
        (self.root / "ROADMAP.md").write_text(text)
        rc, out = self.align()
        self.assertEqual(rc, 0, out)
        road = (self.root / "ROADMAP.md").read_text()
        self.assertIn("- [—] Phase 2 — Old idea @type:ui", road)
        self.assertIn("- [x] Phase 3 — Login-core @type:auth", road)
        self.assertNotIn("- [x] Phase 1 — List", road)
        self.assertNotIn("- [x] Phase 5 — Logout", road)
        files = {p: p.read_text() for p in self.root.rglob("*.md")}
        rc, out = self.align()
        self.assertEqual(rc, 0)
        self.assertIn("align: nothing to change", out)
        self.assertEqual({p: p.read_text() for p in self.root.rglob("*.md")}, files)

    def test_archive_names_use_the_prefix_from_the_frontmatter(self):
        (self.root / "ROADMAP.md").write_text(self.KEEP_FM.replace("    keep:\n      - '[—]'   # the guard test reads them\n"
                                                                   "      - '-core'\n", "    prefix: roadmap-erledigt-\n")
                                              + self.body())
        self.assertEqual(self.archive_out("Milestone 1")[0], 0)
        self.assertTrue((self.root / "docs/roadmap-archive/roadmap-erledigt-milestone-1-base.md").is_file())
        self.assertIn("`docs/roadmap-archive/roadmap-erledigt-milestone-1-base.md`", (self.root / "ROADMAP.md").read_text())

    def test_archive_names_follow_the_existing_archive_files(self):
        arch = self.root / "docs/roadmap-archive"
        arch.mkdir(parents=True)
        (arch / "roadmap-erledigt-milestone-0-setup.md").write_text("# Milestone 0: Setup — archived 2026-09-01\n\n- [x] Phase 0 — Repo\n")
        (arch / "state-2026-09-01.md").write_text("# STATE.md — archived 2026-09-01\n")
        self.assertEqual(self.archive_out("Milestone 1")[0], 0)
        self.assertTrue((arch / "roadmap-erledigt-milestone-1-base.md").is_file())
        self.assertFalse((arch / "milestone-1-base.md").exists())

    def test_archive_names_follow_the_stub_lines(self):
        road = ROADMAP.replace("## Milestone 2: Next", "## Milestone 0: Setup\n\nDone: 1 phase (Phase 0) — details in "
                               "`docs/roadmap-archive/erledigt-milestone-0-setup.md`\n\n## Milestone 2: Next")
        self.write(claim3="@claim:main@2026-10-06", roadmap=road)
        self.assertEqual(self.archive_out("Milestone 1")[0], 0)
        self.assertTrue((self.root / "docs/roadmap-archive/erledigt-milestone-1-base.md").is_file())

    def test_plain_names_stay_plain(self):
        arch = self.root / "docs/roadmap-archive"
        arch.mkdir(parents=True)
        (arch / "milestone-0-setup.md").write_text("# Milestone 0: Setup — archived 2026-09-01\n")
        (arch / "milestone-00-tools.md").write_text("# Milestone 00: Tools — archived 2026-09-01\n")
        self.assertEqual(self.archive_out("Milestone 1")[0], 0)
        self.assertTrue((arch / "milestone-1-base.md").is_file())

    def test_a_second_archive_keeps_the_file_its_stub_names(self):
        road = ROADMAP.replace("## Milestone 1: Base\n", "## Milestone 1: Base\n\nDone: 1 phase (Phase 0) — details in "
                               "`docs/roadmap-archive/m1.md`\n\n")
        self.write(claim3="@claim:main@2026-10-06", roadmap=road)
        self.assertEqual(self.archive_out("Milestone 1")[0], 0)
        self.assertIn("- [x] Phase 1 — Database", (self.root / "docs/roadmap-archive/m1.md").read_text())
        self.assertIn("Done: 3 phases (Phase 0, Phase 1 – Phase 2) — details in `docs/roadmap-archive/m1.md`",
                      (self.root / "ROADMAP.md").read_text())

    def linked(self, name, head="# Milestone 2: Accounts — erledigte Phasen, archived 2026-11-22"):
        arch = self.root / "docs/roadmap-archive"
        arch.mkdir(parents=True, exist_ok=True)
        (arch / name).write_text(head + "\n\n- [x] Phase 0 — Setup @type:auth\n")
        return arch / name

    def test_align_appends_to_the_archive_file_the_milestone_links(self):
        own = self.linked("m2-erledigte-phasen.md")
        text = self.big().replace("Done when: a user signs in\n", "Done when: a user signs in\n"
                                  "Erledigte Phasen (Decisions): `docs/roadmap-archive/m2-erledigte-phasen.md`\n"
                                  "Older notes: `docs/archive/notes.md`\n")
        (self.root / "ROADMAP.md").write_text(text)
        rc, out = self.align()
        self.assertEqual(rc, 0, out)
        self.assertFalse((self.root / "docs/roadmap-archive/milestone-2-accounts.md").exists())
        self.assertIn("- [x] Phase 3 — Login @type:auth", own.read_text())
        self.assertTrue(own.read_text().startswith("# Milestone 2: Accounts — erledigte Phasen"))
        self.assertIn("Done: 2 phases (Phase 3, Phase 5) — details in `docs/roadmap-archive/m2-erledigte-phasen.md`",
                      (self.root / "ROADMAP.md").read_text())
        self.assertEqual(self.align()[1].count("milestone-2"), 0)

    def test_archive_appends_to_a_markdown_linked_archive_file(self):
        own = self.linked("old-base.md", "# Milestone 1: Base — archived 2026-09-01")
        self.write(claim3="@claim:main@2026-10-06", roadmap=ROADMAP.replace(
            "## Milestone 1: Base\n", "## Milestone 1: Base\nSee [earlier phases](./docs/roadmap-archive/old-base.md).\n"))
        self.assertEqual(self.archive_out("Milestone 1")[0], 0)
        self.assertFalse((self.root / "docs/roadmap-archive/milestone-1-base.md").exists())
        self.assertIn("- [x] Phase 1 — Database", own.read_text())
        self.assertIn("details in `docs/roadmap-archive/old-base.md`", (self.root / "ROADMAP.md").read_text())

    def test_links_to_other_archive_files_do_not_count(self):
        self.linked("key-decisions.md", "# Key decisions — archived 2026-09-01")
        self.linked("desktop-roadmap.md", "<!-- ROADMAP.md of the desktop branch -->")
        own = self.linked("m2-done.md")
        text = self.big().replace("Done when: a user signs in\n", "Done when: a user signs in\n"
                                  "Rules: `docs/roadmap-archive/key-decisions.md`, done: `docs/roadmap-archive/m2-done.md`\n"
                                  "<!-- desktop: `docs/roadmap-archive/desktop-roadmap.md` -->\n")
        (self.root / "ROADMAP.md").write_text(text)
        self.assertEqual(self.align()[0], 0)
        self.assertIn("- [x] Phase 3 — Login @type:auth", own.read_text())
        for name in ("key-decisions.md", "desktop-roadmap.md"):
            self.assertNotIn("Phase 3", (self.root / "docs/roadmap-archive" / name).read_text())
        (self.root / "ROADMAP.md").write_text(self.big().replace(
            "Done when: a user signs in\n", "Done when: a user signs in\nRules: `docs/roadmap-archive/key-decisions.md`\n"))
        self.assertEqual(self.align()[0], 0)
        self.assertIn("- [x] Phase 3 — Login", (self.root / "docs/roadmap-archive/milestone-2-accounts.md").read_text())

    def test_two_own_archive_files_stop_archive_and_align_without_a_new_file(self):
        self.linked("a.md")
        self.linked("b-milestone-2-accounts.md", "# old notes")
        line = "Links: `docs/roadmap-archive/a.md`, `docs/roadmap-archive/b-milestone-2-accounts.md`\n"
        text = self.big().replace("Done when: a user signs in\n", "Done when: a user signs in\n" + line)
        (self.root / "ROADMAP.md").write_text(text)
        before = sorted(p.name for p in (self.root / "docs/roadmap-archive").iterdir())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc, out = self.align()
        self.assertEqual(rc, 2, out)
        self.assertIn("nothing written", out)
        self.assertIn("b-milestone-2-accounts.md", out + err.getvalue())
        self.assertEqual((self.root / "ROADMAP.md").read_text(), text)
        self.assertEqual(sorted(p.name for p in (self.root / "docs/roadmap-archive").iterdir()), before)
        self.linked("m1.md", "# Milestone 1: Base — archived 2026-09-01")
        self.linked("m1-old.md", "# Milestone 1: Base")
        self.write(claim3="@claim:main@2026-10-06", roadmap=ROADMAP.replace("## Milestone 1: Base\n",
                   "## Milestone 1: Base\nSee `docs/roadmap-archive/m1.md` and [old](docs/roadmap-archive/m1-old.md)\n"))
        with contextlib.redirect_stderr(err):
            self.assertEqual(self.archive_out("Milestone 1")[0], 2)
        self.assertIn("m1-old.md", err.getvalue())
        self.assertFalse((self.root / "docs/roadmap-archive/milestone-1-base.md").exists())

    def test_a_link_to_a_missing_file_does_not_count(self):
        self.write(claim3="@claim:main@2026-10-06", roadmap=ROADMAP.replace(
            "## Milestone 1: Base\n", "## Milestone 1: Base\nOld: `docs/roadmap-archive/gone.md`\n"))
        self.assertEqual(self.archive_out("Milestone 1")[0], 0)
        self.assertTrue((self.root / "docs/roadmap-archive/milestone-1-base.md").is_file())

    def test_check_names_two_archive_files_of_one_milestone(self):
        self.linked("m1-erledigte-phasen.md", "# Milestone 1: Base — erledigte Phasen, archived 2026-11-22")
        self.linked("milestone-1-base.md", "# Milestone 1: Base — done phases, archived 2026-12-07")
        self.linked("key-decisions.md", "# Key decisions — archived 2026-09-01")
        road = ROADMAP.replace("## Milestone 1: Base\n", "## Milestone 1: Base\n"
                               "Done: 1 phase (Phase 0) — details in `docs/roadmap-archive/milestone-1-base.md`\n"
                               "Erledigte Phasen: `docs/roadmap-archive/m1-erledigte-phasen.md`\n"
                               "Rules: `docs/roadmap-archive/key-decisions.md`\n")
        self.write(claim3="@claim:main@2026-10-06", roadmap=road)
        found = [f for f in self.check() if f.startswith("archive files:")]
        self.assertEqual(found, ["archive files: Milestone 1: Base has 2 (docs/roadmap-archive/milestone-1-base.md, "
                                 "docs/roadmap-archive/m1-erledigte-phasen.md) — merge them verbatim into one, "
                                 "keep one link"])
        self.write(claim3="@claim:main@2026-10-06", roadmap=road.replace(
            "Erledigte Phasen: `docs/roadmap-archive/m1-erledigte-phasen.md`\n", ""))
        self.assertFalse(any(f.startswith("archive files:") for f in self.check()))

    def test_guards_are_the_tests_that_read_roadmap_or_archive(self):
        self.guard()
        self.guard("tests/test_archive.py", "glob('docs/roadmap-archive/*.md')")
        self.guard("tests/api.test.ts", "fetch('/api')")
        self.guard("scripts/build.sh", "cat ROADMAP.md")
        self.assertEqual(sc.guards(self.root), ["tests/roadmap-guard.test.ts", "tests/test_archive.py"])

    def test_archive_and_align_name_the_guards(self):
        self.guard()
        rc, out = self.archive_out("Milestone 1")
        self.assertIn("guards: tests/roadmap-guard.test.ts", out)
        git(self.root, "checkout", "-q", "--", "ROADMAP.md")
        (self.root / "ROADMAP.md").write_text(self.big())
        rc, out = self.align()
        self.assertIn("guards: tests/roadmap-guard.test.ts", out)

    def test_no_guards_no_guard_line(self):
        rc, out = self.archive_out("Milestone 1")
        self.assertNotIn("guards:", out)

    def test_align_points_a_large_state_to_migrate(self):
        (self.root / "STATE.md").write_text("# State\n\n## Diary\n" + "word " * 3100 + "\n")
        (self.root / "ROADMAP.md").write_text(self.OLD_FM + self.body())
        rc, out = self.align()
        self.assertEqual(rc, 0, out)
        self.assertIn("left: STATE.md has 31", out)
        self.assertIn("state-check.py migrate", out)
        found = [f for f in self.check() if f.startswith("size: STATE.md")]
        self.assertIn("align leaves STATE.md alone", found[0])

    def test_large_state_names_text_above_the_first_section(self):
        (self.root / "STATE.md").write_text("# State\n" + "word " * 3100 + "\n\n## Handoff\nx\n")
        self.assertIn("(above the first ##) (3102)", [f for f in self.check() if f.startswith("size:")][0])

    def test_completed_milestone_of_kept_phases_only_is_not_archivable(self):
        (self.root / "ROADMAP.md").write_text(self.KEEP_FM.replace("'-core'", "'Phase 1 —'") + self.body()
                                              + "\n## Notes\n" + "word " * 5100)
        self.assertFalse(any(f.startswith("archivable:") for f in self.check()))


REG_ROADMAP = """---
project: demo
---
# Roadmap

## Milestone 1: Base
- [x] Phase 1 — Database @type:backend

## Milestone 2: Export
{extra_top}- [ ] Phase 2 — PDF export @type:ui
{decisions}- [ ] Phase 3 — CSV export @type:backend
{extra_end}"""


class RegisterFindingTests(unittest.TestCase):
    """`quality:` and `cause:` — open P1 entries or a cause-rule key with no Quality/Cause phase ahead of the
    features: the rule existed as prose only and was not followed (0 planned P1 in 11 of 12 projects)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        (self.root / ".dev").mkdir()
        (self.root / ".dev" / ".gitkeep").write_text("")
        self.roadmap()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def roadmap(self, extra_top="", decisions="", extra_end=""):
        (self.root / "ROADMAP.md").write_text(REG_ROADMAP.format(extra_top=extra_top, decisions=decisions,
                                                                  extra_end=extra_end))

    def register(self, *entries):
        import json
        d = self.root / "docs" / "quality"
        d.mkdir(parents=True, exist_ok=True)
        lines = []
        for i, (cls, key, status, seen) in enumerate(entries, 1):
            prio = {"F": "P1", "R-reachable": "P1", "R-latent": "P2"}.get(cls, "P3")
            lines.append(json.dumps({"id": f"1-{i}", "key": key, "class": cls, "priority": prio,
                                     "at": [f"src/m{i}.ts:{i}"], "text": f"finding {i}",
                                     "seen": [{"by": f"phase {n}", "date": "2026-10-01"} for n in range(seen)],
                                     "status": status}))
        (d / "register.jsonl").write_text("\n".join(lines) + "\n")

    def found(self, prefix, branch="main", main=None):
        return [f for f in sc.check(self.root, main=main, branch=branch, today=TODAY) if f.startswith(prefix)]

    def test_open_p1_without_a_quality_phase_is_reported(self):
        self.register(("F", "invoice-rounding", "open", 1), ("R-reachable", "tenant-from-body", "open", 1),
                      ("W", "dupes", "open", 1))
        found = self.found("quality:")
        self.assertEqual(len(found), 1, found)
        self.assertIn("2 open P1 not planned (1-1, 1-2)", found[0])
        self.assertIn("Milestone 2: Export", found[0])
        self.assertIn("Phase 2", found[0])
        self.assertIn('next.md, "State findings"', found[0])

    def test_no_register_or_no_open_p1_is_silent(self):
        self.assertEqual(self.found("quality:") + self.found("cause:"), [])
        self.register(("F", "a", "planned: phase 3", 1), ("F", "b", "fixed: abc1234", 1), ("R-latent", "c", "open", 1),
                      ("F", "d", "dropped: code removed", 1))
        self.assertEqual(self.found("quality:"), [])

    def test_quality_phase_next_is_silent(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.roadmap(extra_top="- [ ] Phase 4: Quality: invoice-rounding @type:refactor\n")
        self.assertEqual(self.found("quality:"), [])

    def test_quality_phase_behind_a_feature_is_reported(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.roadmap(extra_end="- [ ] Phase 4: Quality: invoice-rounding @type:refactor\n")
        found = self.found("quality:")
        self.assertEqual(len(found), 1, found)
        self.assertIn("Phase 4 (Quality) is not next", found[0])

    def test_one_quality_phase_per_milestone(self):
        # Running or done in this milestone (here or on another branch): no second one.
        self.register(("F", "invoice-rounding", "open", 1))
        for line in ("- [x] Phase 4: Quality: older @type:refactor\n",
                     "- [~] Phase 4: Quality: older @type:refactor @claim:phase-4-quality@2026-10-06\n"):
            self.roadmap(extra_top=line)
            self.assertEqual(self.found("quality:"), [], line)
        self.roadmap()
        git(self.root, "checkout", "-qb", "phase-4-quality")
        self.roadmap(extra_top="- [~] Phase 4: Quality: invoice-rounding @type:refactor @claim:phase-4-quality@2026-10-07\n")
        git(self.root, "commit", "-qam", "roadmap: claim Phase 4")
        git(self.root, "checkout", "-q", "main")
        self.assertEqual(self.found("quality:", main="main"), [])

    def test_quality_phase_of_another_milestone_does_not_count(self):
        self.register(("F", "invoice-rounding", "open", 1))
        (self.root / "ROADMAP.md").write_text(REG_ROADMAP.format(extra_top="", decisions="", extra_end="").replace(
            "- [x] Phase 1 — Database @type:backend", "- [x] Phase 1 — Database @type:backend\n- [x] Phase 0: Quality: x"))
        self.assertEqual(len(self.found("quality:")), 1)

    def test_owner_approval_lets_a_feature_go_first(self):
        self.register(("F", "invoice-rounding", "open", 1), ("W", "k", "open", 3))
        ok = ('  - Decisions: feature first: "Erst der PDF-Export, die Befunde danach" 2026-10-07 (2026-10-07)\n',
              '  - Decisions: feature first: card "PDF export before the quality phase" 2026-10-07\n')
        for line in ok:
            (self.root / "ROADMAP.md").write_text(REG_ROADMAP.format(extra_top="", decisions="", extra_end="").replace(
                "@type:ui\n", "@type:ui\n" + line))
            self.assertEqual(self.found("quality:") + self.found("cause:"), [], line)
        bad = ('  - Decisions: feature first (2026-10-07)\n', '  - Decisions: feature first: "" 2026-10-07\n',
               '  - Decisions: feature first: "ok" (no date)\n', '  - Decisions: feature first: "ok" 2026-13-45\n')
        for line in bad:
            (self.root / "ROADMAP.md").write_text(REG_ROADMAP.format(extra_top="", decisions="", extra_end="").replace(
                "@type:ui\n", "@type:ui\n" + line))
            self.assertEqual(len(self.found("quality:")), 1, line)
        # The approval covers only the phase it stands under.
        self.roadmap(extra_end='  - Decisions: feature first: "nur Phase 3" 2026-10-07\n')
        self.assertEqual(len(self.found("quality:")), 1)

    def test_cause_rule_key_without_cause_phase_is_reported(self):
        self.register(("W", "form-label-wiring", "open", 2), ("W", "form-label-wiring", "open", 1),
                      ("S", "naming", "open", 2))
        found = self.found("cause:")
        self.assertEqual(len(found), 1, found)
        self.assertIn("form-label-wiring (3x)", found[0])
        self.assertNotIn("naming", found[0])
        self.assertEqual(self.found("quality:"), [])  # no P1 open

    def test_open_cause_phase_takes_the_key(self):
        self.register(("W", "form-label-wiring", "open", 3))
        self.roadmap(extra_end="- [ ] Phase 5: Cause: form-label-wiring @type:refactor\n")
        self.assertEqual(self.found("cause:"), [])
        git(self.root, "checkout", "-qb", "phase-5-cause")
        self.roadmap(extra_top="- [~] Phase 5: Cause: form-label-wiring @type:refactor @claim:phase-5-cause@2026-10-07\n")
        git(self.root, "commit", "-qam", "roadmap: claim Phase 5")
        git(self.root, "checkout", "-q", "main")
        self.roadmap()
        self.assertEqual(self.found("cause:", main="main"), [])

    def test_only_a_running_or_done_quality_phase_counts(self):
        # Review of v4.49.0: a skipped one, or one only added (`[ ]`) on another branch, silenced the finding.
        self.register(("F", "invoice-rounding", "open", 1))
        self.roadmap(extra_top="- [—] Phase 4: Quality: older @type:refactor\n")
        self.assertEqual(len(self.found("quality:")), 1)
        self.roadmap()
        git(self.root, "checkout", "-qb", "phase-4-quality")
        self.roadmap(extra_top="- [ ] Phase 4: Quality: invoice-rounding @type:refactor\n")
        git(self.root, "commit", "-qam", "roadmap: add Phase 4")
        git(self.root, "checkout", "-q", "main")
        self.roadmap()
        self.assertEqual(len(self.found("quality:", main="main")), 1)

    def test_running_on_another_branch_beats_an_open_one_here(self):
        self.register(("F", "invoice-rounding", "open", 1))
        git(self.root, "checkout", "-qb", "phase-4-quality")
        self.roadmap(extra_top="- [~] Phase 4: Quality: invoice-rounding @type:refactor @claim:phase-4-quality@2026-10-07\n")
        git(self.root, "commit", "-qam", "roadmap: claim Phase 4")
        git(self.root, "checkout", "-q", "main")
        self.roadmap(extra_end="- [ ] Phase 4: Quality: invoice-rounding @type:refactor\n")
        self.assertEqual(self.found("quality:", main="main"), [])

    def test_bold_titles_are_read(self):
        self.register(("F", "invoice-rounding", "open", 1), ("W", "k", "open", 3))
        for top in ("- [ ] **Phase 4**: Quality: invoice-rounding @type:refactor\n",
                    "- [ ] Phase 4 — **Quality:** invoice-rounding @type:refactor\n"):
            self.roadmap(extra_top=top)
            self.assertEqual(self.found("quality:"), [], top)
        self.roadmap(extra_end="- [ ] Phase 5 — **Cause:** k @type:refactor\n")
        self.assertEqual(self.found("cause:"), [])

    def test_a_milestone_with_the_same_heading_does_not_count(self):
        self.register(("F", "invoice-rounding", "open", 1))
        (self.root / "ROADMAP.md").write_text(REG_ROADMAP.format(extra_top="", decisions="", extra_end="").replace(
            "## Milestone 1: Base\n- [x] Phase 1 — Database @type:backend",
            "## Milestone 2: Export\n- [x] Phase 1 — Database @type:backend\n- [x] Phase 0: Quality: x"))
        self.assertEqual(len(self.found("quality:")), 1)

    # A done Quality phase covers only the entries it could plan: those in the register when it was closed.
    QDONE = "- [x] Phase 4: Quality: invoice-rounding @type:refactor\n"

    def commit(self, msg):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", msg)

    def test_done_quality_phase_does_not_cover_a_later_p1(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.roadmap(extra_top=self.QDONE)
        self.commit("phase 4: close")
        self.assertEqual(self.found("quality:"), [])  # its own entry, left open at closing: covered
        self.register(("F", "invoice-rounding", "open", 1), ("R-reachable", "tenant-from-body", "open", 1))
        found = self.found("quality:")
        self.assertEqual(len(found), 1, found)
        self.assertIn("1 open P1 not planned (1-2)", found[0])
        self.assertIn("Phase 4 (Quality) closed before", found[0])
        self.commit("phase 5: gate adds a P1")  # committed later the same day: still after the closing
        self.assertEqual(len(self.found("quality:")), 1)

    def test_quality_phase_closed_in_the_working_tree_covers_every_entry(self):
        self.register(("F", "invoice-rounding", "open", 1), ("F", "b", "open", 1))
        self.roadmap(extra_top=self.QDONE)  # not committed: it closes now
        self.assertEqual(self.found("quality:"), [])

    def test_done_quality_phase_on_main_covers_only_what_main_had_then(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        git(self.root, "checkout", "-qb", "phase-3-csv")
        self.register(("F", "invoice-rounding", "open", 1), ("F", "csv-quoting", "open", 1))
        self.commit("phase 3: gate adds a P1")
        git(self.root, "checkout", "-q", "main")
        self.roadmap(extra_top=self.QDONE)
        self.commit("phase 4: close")
        git(self.root, "checkout", "-q", "phase-3-csv")
        found = self.found("quality:", branch="phase-3-csv", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-2)", found[0])

    # Milestones on another branch are matched by number or shared phases, not by the heading's words.
    def other_branch(self, heading, top=QDONE, keep_phases=True):
        git(self.root, "checkout", "-qb", "phase-4-quality")
        text = REG_ROADMAP.format(extra_top=top, decisions="", extra_end="").replace("## Milestone 2: Export", heading)
        if not keep_phases:
            text = text.replace("PDF export", "Print view").replace("CSV export", "Spreadsheet download")
        (self.root / "ROADMAP.md").write_text(text)
        self.commit("phase 4: close")
        git(self.root, "checkout", "-q", "main")

    def test_renamed_milestone_on_another_branch_still_counts(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        for heading, keep in (("## Milestone 2: Export and reports", False), ("## Exports", True)):
            if heading == "## Exports":
                self.roadmap()
                (self.root / "ROADMAP.md").write_text((self.root / "ROADMAP.md").read_text()
                                                      .replace("## Milestone 2: Export", "## Export"))
                self.commit("heading without number here")
            self.other_branch(heading, keep_phases=keep)
            self.assertEqual(self.found("quality:", main="main"), [], heading)
            git(self.root, "branch", "-qD", "phase-4-quality")

    def test_other_milestone_number_on_another_branch_does_not_count(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        self.other_branch("## Milestone 3: Export", keep_phases=False)
        self.assertEqual(len(self.found("quality:", main="main")), 1)

    def test_unmatched_milestone_with_a_quality_phase_is_named(self):
        self.register(("F", "invoice-rounding", "open", 1))
        (self.root / "ROADMAP.md").write_text((self.root / "ROADMAP.md").read_text()
                                              .replace("## Milestone 2: Export", "## Export"))
        self.commit("register")
        self.other_branch("## Downloads", keep_phases=False)
        found = self.found("quality:", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertIn('phase-4-quality has Quality Phase 4 [x] under "Downloads"', found[0])
        self.assertIn("matches no milestone here", found[0])

    def test_no_hint_for_an_earlier_milestone(self):
        # Milestone 2 exists only here; the other branch's done Quality phase belongs to Milestone 1, also here.
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        git(self.root, "checkout", "-qb", "phase-0-quality")
        (self.root / "ROADMAP.md").write_text(REG_ROADMAP.format(extra_top="", decisions="", extra_end="").split(
            "## Milestone 2")[0].replace("@type:backend", "@type:backend\n- [x] Phase 0: Quality: x"))
        self.commit("phase 0: close")
        git(self.root, "checkout", "-q", "main")
        found = self.found("quality:", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertNotIn("matches no milestone", found[0])

    # Review of v4.53.2: merges, squash merges, a subdirectory, an inserted milestone, reopened entries.
    def test_branch_that_merges_main_still_reports_its_own_later_p1(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        git(self.root, "checkout", "-qb", "phase-3-csv")
        self.register(("F", "invoice-rounding", "open", 1), ("F", "csv-quoting", "open", 1))
        self.commit("phase 3: gate adds a P1")
        git(self.root, "checkout", "-q", "main")
        self.roadmap(extra_top=self.QDONE)
        self.commit("phase 4: close")
        git(self.root, "checkout", "-q", "phase-3-csv")
        git(self.root, "merge", "-q", "--no-edit", "main")
        found = self.found("quality:", branch="phase-3-csv", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-2)", found[0])
        git(self.root, "checkout", "-qb", "phase-5-new", "main")  # a fresh branch: the merged one must not cover 1-2
        self.register(("F", "invoice-rounding", "open", 1), ("F", "csv-quoting", "open", 1))
        found = self.found("quality:", branch="phase-5-new", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-2)", found[0])

    def test_squash_after_a_parallel_landing_does_not_cover_it(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        git(self.root, "checkout", "-qb", "phase-4-quality")
        self.roadmap(extra_top=self.QDONE)
        self.commit("phase 4: close")  # closed on its branch
        git(self.root, "checkout", "-q", "main")
        self.register(("F", "invoice-rounding", "open", 1), ("F", "csv-quoting", "open", 1))
        self.commit("phase 3 lands: a P1")
        git(self.root, "merge", "-q", "--squash", "phase-4-quality")
        self.commit("Phase 4 (#12)")  # squash: one parent, its register holds 1-2 too
        found = self.found("quality:", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-2)", found[0])

    def test_roadmap_in_a_subdirectory(self):
        sub = self.root / "app"
        sub.mkdir()
        for name in ("ROADMAP.md", ".dev"):
            (self.root / name).rename(sub / name)
        self.commit("move into app/")
        self.root = sub
        self.register(("F", "invoice-rounding", "open", 1))
        self.roadmap(extra_top=self.QDONE)
        self.commit("phase 4: close")
        self.assertEqual(self.found("quality:"), [])
        self.register(("F", "invoice-rounding", "open", 1), ("F", "csv-quoting", "open", 1))
        found = self.found("quality:")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-2)", found[0])

    def test_inserted_milestone_takes_the_number_but_not_the_match(self):
        # Another branch inserts "Milestone 2: Hotfixes" (Quality done) and renumbers Export to 3.
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        git(self.root, "checkout", "-qb", "hotfixes")
        text = REG_ROADMAP.format(extra_top="", decisions="", extra_end="").replace(
            "## Milestone 2: Export", "## Milestone 2: Hotfixes\n- [x] Phase 7 — Login fix @type:backend\n"
            "- [x] Phase 8: Quality: login @type:refactor\n\n## Milestone 3: Export")
        (self.root / "ROADMAP.md").write_text(text)
        self.commit("insert hotfix milestone")
        git(self.root, "checkout", "-q", "main")
        self.assertEqual(len(self.found("quality:", main="main")), 1)

    def test_entry_reopened_after_the_closing_is_reported(self):
        self.register(("F", "invoice-rounding", "fixed: abc1234", 1))
        self.roadmap(extra_top=self.QDONE)
        self.commit("phase 4: close")
        self.register(("F", "invoice-rounding", "open", 1))  # the fix did not hold
        found = self.found("quality:")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-1)", found[0])

    def test_no_hint_for_an_archived_milestone(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        git(self.root, "checkout", "-qb", "old")
        (self.root / "ROADMAP.md").write_text(REG_ROADMAP.format(extra_top="", decisions="", extra_end="").split(
            "## Milestone 2")[0].replace("@type:backend", "@type:backend\n- [x] Phase 0: Quality: x"))
        self.commit("old branch")
        git(self.root, "checkout", "-q", "main")
        (self.root / "ROADMAP.md").write_text((self.root / "ROADMAP.md").read_text().replace(
            "- [x] Phase 1 — Database @type:backend", "Archived: docs/roadmap-archive/milestone-1-base.md"))
        found = self.found("quality:", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertNotIn("matches no milestone", found[0])

    # Second review of v4.53.2.
    def test_milestone_inserted_here_does_not_take_mains_match(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.roadmap(extra_top="- [~] Phase 4: Quality: invoice-rounding @type:refactor @claim:main@2026-10-06\n")
        self.commit("phase 4 running on main")
        git(self.root, "checkout", "-qb", "hotfix")
        (self.root / "ROADMAP.md").write_text((self.root / "ROADMAP.md").read_text().replace(
            "## Milestone 2: Export", "## Milestone 2: Hotfix\n- [ ] Phase 9 — Login fix @type:backend\n\n"
            "## Milestone 3: Export"))
        self.commit("insert hotfix milestone")
        self.assertEqual(len(self.found("quality:", branch="hotfix", main="main")), 1)

    def test_bare_number_headings_follow_the_phases(self):
        self.register(("F", "invoice-rounding", "open", 1))
        (self.root / "ROADMAP.md").write_text((self.root / "ROADMAP.md").read_text().replace(
            "## Milestone 2: Export", "## Milestone 2"))
        self.commit("bare headings")
        git(self.root, "checkout", "-qb", "renumber")
        (self.root / "ROADMAP.md").write_text((self.root / "ROADMAP.md").read_text().replace(
            "## Milestone 2\n", "## Milestone 2\n- [x] Phase 7 — Login fix @type:backend\n"
            "- [x] Phase 8: Quality: login @type:refactor\n\n## Milestone 3\n"))
        self.commit("insert a milestone 2")
        git(self.root, "checkout", "-q", "main")
        self.assertEqual(len(self.found("quality:", main="main")), 1)

    def test_a_stale_running_view_does_not_beat_a_done_one(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        git(self.root, "checkout", "-qb", "phase-4-quality")
        self.roadmap(extra_top="- [~] Phase 4: Quality: invoice-rounding @type:refactor @claim:phase-4-quality@2026-10-06\n")
        self.commit("roadmap: claim Phase 4")
        git(self.root, "checkout", "-q", "main")
        self.roadmap(extra_top=self.QDONE)
        self.commit("Phase 4 (#12)")
        self.register(("F", "invoice-rounding", "open", 1), ("F", "csv-quoting", "open", 1))
        found = self.found("quality:", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-2)", found[0])

    def test_true_merge_after_a_parallel_landing_with_the_branch_gone(self):
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        git(self.root, "checkout", "-qb", "phase-4-quality")
        self.roadmap(extra_top=self.QDONE)
        self.commit("phase 4: close")
        git(self.root, "checkout", "-q", "main")
        self.register(("F", "invoice-rounding", "open", 1), ("F", "csv-quoting", "open", 1))
        self.commit("phase 3 lands: a P1")
        git(self.root, "merge", "-q", "--no-ff", "--no-edit", "phase-4-quality")
        git(self.root, "branch", "-qD", "phase-4-quality")
        found = self.found("quality:", main="main")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-2)", found[0])

    def test_closing_found_by_bisection_far_back(self):
        # gallop probes 1, 3, 7 (done, done, not): only the bisection between 3 and 7 finds the closing at 5;
        # stopping at 3 would take the register of a commit that already holds 1-2
        self.register(("F", "invoice-rounding", "open", 1))
        self.commit("register")
        self.roadmap(extra_top=self.QDONE)
        self.commit("phase 4: close")
        self.register(("F", "invoice-rounding", "open", 1), ("F", "csv-quoting", "open", 1))
        self.commit("phase 5: gate adds a P1")
        for i in range(4):
            (self.root / f"f{i}.txt").write_text(str(i))
            self.commit(f"later {i}")
        found = self.found("quality:")
        self.assertEqual(len(found), 1, found)
        self.assertIn("(1-2)", found[0])

    def test_milestone_numbers(self):
        k = {("2", "pdf export")}
        same = sc.same_milestone
        self.assertTrue(same(("Milestone 2: Export", set()), ("M2 — Export and reports", set())))
        self.assertTrue(same(("v1.2 Export", set()), ("v1.2: Exports", set())))
        self.assertTrue(same(("2. Export", set()), ("Meilenstein 2: Export", set())))
        self.assertFalse(same(("v1.2 Export", set()), ("v1.3 Export", k)))
        self.assertFalse(same(("Milestone 2: Export", set()), ("Milestone 3: Export", k)))
        self.assertTrue(same(("Milestone 2: Export", k), ("Milestone 3: Export", k)))  # renumbered, same phases
        # a year is no milestone number: the shared phase decides
        self.assertFalse(same(("2026 Q1 goals", set()), ("2026 Q2 goals", set())))
        self.assertIsNone(sc.milestone_no("2-factor auth"))
        self.assertEqual(sc.milestone_no("2 — Export"), "2")
        for heading in ("2.5 Export", "2.1 Hotfix", "1.1 Polish"):
            self.assertIsNone(sc.milestone_no(heading), heading)
        self.assertTrue(same(("2026 Q1 goals", k), ("Q1 goals", k)))

    def test_complete_roadmap_is_silent(self):
        self.register(("F", "invoice-rounding", "open", 1), ("W", "k", "open", 3))
        (self.root / "ROADMAP.md").write_text(REG_ROADMAP.format(extra_top="", decisions="", extra_end="")
                                              .replace("- [ ]", "- [x]"))
        self.assertEqual(self.found("quality:") + self.found("cause:"), [])


if __name__ == "__main__":
    unittest.main()

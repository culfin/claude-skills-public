"""build-chain.py: routes one Implementer or Fix agent task Codex (Sol) -> Kimi (OpenCode Go) -> Claude.

Fakes stand in for codex-build.sh and opencode-task.py (DEV_CHAIN_CODEX, DEV_CHAIN_OPENCODE): they log their
arguments and answer as the test says. No test starts Codex or opencode.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build-chain.py"

FAKE = r'''#!/usr/bin/env python3
import json, os, signal, sys, time
who = os.environ["FAKE_WHO"]
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({"who": who, "args": args, "effort": os.environ.get("DEV_CODEX_EFFORT")}) + "\n")
mode = os.environ.get("FAKE_" + who + "_" + (args[0] if who == "kimi" else "build"), "ok")
if mode == "hang":
    time.sleep(60)
if mode == "hang_trap":                 # cleans up on SIGTERM, as codex-build.sh's trap does, but needs a moment
    def bye(*_):
        time.sleep(1)
        open(os.environ["FAKE_CLEANED"], "w").write("cleaned")
        sys.exit(3)
    signal.signal(signal.SIGTERM, bye)
    time.sleep(60)
if os.environ.get("FAKE_SANDBOX_OFF") and args and args[0] == "run":
    print("sandbox: OFF - sandbox-exec not found (platform); the model ran with your full rights", file=sys.stderr)
if args and args[0] == "quota":
    print(mode)
    sys.exit(0 if mode == "free" else 1)
out = args[args.index("--out") + 1]
if mode == "ok":
    open(out, "w").write(f"worker: {who}\nfiles: a.py\n")
    print(f"ok: {who}")
    sys.exit(0)
if mode == "usage":
    print("usage: worktree is not at --head", file=sys.stderr)
    sys.exit(2)
if os.environ.get("FAKE_DIRTY"):
    open("partial.py", "w").write("x = 1\n")
open(out, "w").write(f"fallback: {mode}\n" + ("partial: not touched\n" if os.environ.get("FAKE_UNTOUCHED") else ""))
print(f"fallback: {mode}")
sys.exit(3)
'''


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


class BuildChainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name).resolve()
        self.t = t
        self.repo = t / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.roadmap("---\ndefaults:\n  flow: lean\n---\n# Roadmap\n")
        self.log = t / "log.jsonl"
        self.codexbin = t / "bin" / "codex"         # the preflight's `codex --version`: answers at once
        self.codexbin.parent.mkdir()
        self.codexbin.write_text("#!/bin/sh\necho codex-cli 0.0.0-fake\n")
        self.codexbin.chmod(0o755)
        for who in ("codex", "kimi"):
            f = t / who
            f.write_text(FAKE.replace('os.environ["FAKE_WHO"]', repr(who)))
            f.chmod(0o755)
        self.brief = t / "brief.md"
        self.brief.write_text("Add sub(a, b).\n")
        self.out = t / "out.txt"

    def tearDown(self):
        self.tmp.cleanup()

    def roadmap(self, text, path="ROADMAP.md"):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "roadmap")
        self.head = git(self.repo, "rev-parse", "HEAD").strip()

    def run_chain(self, *extra, **env):
        e = dict(os.environ, DEV_CHAIN_CODEX=str(self.t / "codex"), DEV_CHAIN_OPENCODE=str(self.t / "kimi"),
                 FAKE_LOG=str(self.log), FAKE_kimi_quota="free", DEV_CODEX_BIN=str(self.codexbin),
                 DEV_CODEX_FAILLOG=str(self.t / "failures.jsonl"), TMPDIR=str(self.t))
        e.update(env)
        p = subprocess.run([sys.executable, str(SCRIPT), "run", "--brief", str(self.brief), "--head", self.head,
                            "--out", str(self.out), *extra], cwd=self.repo, capture_output=True, text=True, env=e,
                           timeout=60)
        return p.returncode, p.stdout, p.stderr

    def calls(self):
        if not self.log.exists():
            return []
        return [(c["who"], c["args"][0] if c["who"] == "kimi" else "build")
                for c in map(json.loads, self.log.read_text().splitlines())]

    def last_line(self, out):
        return out.strip().splitlines()[-1]

    def test_codex_builds_when_it_can(self):
        rc, out, err = self.run_chain()
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.last_line(out), "route: codex")
        self.assertEqual(self.calls(), [("codex", "build")])
        self.assertIn("worker: codex", self.out.read_text())

    def test_codex_fails_then_kimi_builds(self):
        rc, out, err = self.run_chain(FAKE_codex_build="codex exit 1")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.last_line(out), "route: kimi")
        self.assertEqual(self.calls(), [("codex", "build"), ("kimi", "quota"), ("kimi", "run")])
        kimi = json.loads(self.log.read_text().splitlines()[-1])["args"]
        self.assertEqual(kimi[kimi.index("--models") + 1], "kimi")
        self.assertIn("codex: fallback: codex exit 1", out)
        self.assertIn("worker: kimi", self.out.read_text())

    def test_both_fail_then_claude(self):
        rc, out, err = self.run_chain(FAKE_codex_build="sol quota tight", FAKE_kimi_run="timeout")
        self.assertEqual(rc, 3, out + err)
        self.assertTrue(self.last_line(out).startswith("route: claude"), out)
        self.assertIn("sol quota tight", out)
        self.assertIn("kimi: fallback: timeout", out)
        self.assertIn("route: claude", self.out.read_text())

    def test_kimi_quota_not_free_skips_kimi(self):
        for status in ("tight", "exhausted", "unknown (no key)"):
            with self.subTest(status=status):
                self.log.unlink(missing_ok=True)
                rc, out, err = self.run_chain(FAKE_codex_build="crash", FAKE_kimi_quota=status)
                self.assertEqual(rc, 3, out + err)
                self.assertEqual(self.calls(), [("codex", "build"), ("kimi", "quota")])
                self.assertIn(f"kimi: skipped (quota {status})", out)

    def test_owner_waits_skips_only_kimi(self):
        rc, out, err = self.run_chain("--owner-waits")
        self.assertEqual((rc, self.last_line(out)), (0, "route: codex"), out + err)
        self.log.unlink()
        rc, out, err = self.run_chain("--owner-waits", FAKE_codex_build="crash")
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(self.calls(), [("codex", "build")])
        self.assertIn("kimi: skipped (the owner waits", out)

    def test_claude_limit_lets_kimi_build_even_when_the_owner_waits_or_its_quota_is_not_free(self):
        rc, out, err = self.run_chain("--owner-waits", "--claude-limit", FAKE_codex_build="crash",
                                      FAKE_kimi_quota="tight")
        self.assertEqual((rc, self.last_line(out)), (0, "route: kimi"), out + err)

    def test_project_builder_claude_is_respected(self):
        self.roadmap("---\ndefaults:\n  flow: lean\n  builder: claude   # we build ourselves\n---\n")
        rc, out, err = self.run_chain()
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(self.calls(), [])
        self.assertIn("defaults.builder: claude", self.last_line(out))
        # at a Claude usage limit Kimi still may build (the rule before this chain)
        rc, out, err = self.run_chain("--claude-limit")
        self.assertEqual((rc, self.last_line(out)), (0, "route: kimi"), out + err)
        self.assertEqual(self.calls(), [("kimi", "quota"), ("kimi", "run")])

    def test_roadmap_option_reaches_codex_build_and_sets_the_builder(self):
        self.roadmap("---\ndefaults:\n  builder: claude\n---\n", "apps/web/ROADMAP.md")
        rc, out, err = self.run_chain("--roadmap", "apps/web/ROADMAP.md")
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(self.calls(), [])
        rc, out, err = self.run_chain("--roadmap", "ROADMAP.md")
        self.assertEqual(rc, 0, out + err)
        args = json.loads(self.log.read_text().splitlines()[0])["args"]
        self.assertEqual(args[args.index("--roadmap") + 1], "ROADMAP.md")

    def test_a_hanging_codex_is_killed_and_kimi_builds(self):
        rc, out, err = self.run_chain("--timeout-min", "1", FAKE_codex_build="hang", DEV_CHAIN_GRACE_SEC="0",
                                      DEV_CHAIN_TIMEOUT_SEC="2")
        self.assertEqual((rc, self.last_line(out)), (0, "route: kimi"), out + err)
        self.assertIn("codex: fallback: timeout", out)

    def test_a_timeout_gives_the_worker_time_to_clean_up_before_the_kill(self):
        # review Medium 2026-12-09: TERM and KILL back to back skipped codex-build.sh's cleanup trap
        cleaned = self.t / "cleaned"
        rc, out, err = self.run_chain("--timeout-min", "1", FAKE_codex_build="hang_trap", DEV_CHAIN_GRACE_SEC="0",
                                      DEV_CHAIN_TIMEOUT_SEC="2", FAKE_CLEANED=str(cleaned))
        self.assertTrue(cleaned.exists(), out + err)
        self.assertIn("codex: fallback: timeout", out)

    def test_a_worktree_codex_left_untouched_gets_no_kimi(self):
        # review Medium 2026-12-09: `partial: not touched` (processes left, git state changed) on a clean tree
        rc, out, err = self.run_chain(FAKE_codex_build="codex left processes running", FAKE_UNTOUCHED="1")
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(self.calls(), [("codex", "build")])
        self.assertIn("kimi: skipped (Codex left the worktree untouched", out)

    def test_an_unsandboxed_kimi_run_is_named_in_the_chain_output(self):
        # review Medium 2026-12-09: the `sandbox: OFF` warning went to the swallowed stderr
        rc, out, err = self.run_chain(FAKE_codex_build="crash", FAKE_SANDBOX_OFF="1")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("kimi: sandbox: OFF - sandbox-exec not found", out)

    def test_an_empty_builder_key_is_a_choice_like_in_codex_build(self):
        self.roadmap("---\ndefaults:\n  builder:\n---\n")
        rc, out, err = self.run_chain()
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(self.calls(), [])

    def test_keep_partial_reaches_codex_and_a_dirty_worktree_skips_kimi(self):
        rc, out, err = self.run_chain("--keep-partial", FAKE_codex_build="crash", FAKE_DIRTY="1")
        self.assertEqual(rc, 3, out + err)
        args = json.loads(self.log.read_text().splitlines()[0])["args"]
        self.assertIn("--keep-partial", args)
        self.assertEqual(self.calls(), [("codex", "build")])
        self.assertIn("kimi: skipped (the worktree is not clean", out)

    def test_kimi_only_unless_claude_is_at_its_limit(self):
        self.run_chain(FAKE_codex_build="crash")
        self.run_chain("--claude-limit", FAKE_codex_build="crash")
        runs = [c["args"] for c in map(json.loads, self.log.read_text().splitlines()) if c["args"][0] == "run"]
        self.assertEqual([r[r.index("--models") + 1] for r in runs], ["kimi", "kimi,hy4"])

    def efforts(self):
        return [json.loads(l)["effort"] for l in self.log.read_text().splitlines()]

    def test_second_attempt_runs_codex_at_high_effort(self):
        rc, out, err = self.run_chain("--attempt", "2", DEV_CODEX_EFFORT="")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.efforts(), ["high"])
        self.log.unlink()
        self.run_chain("--attempt", "2", DEV_CODEX_EFFORT="xhigh")      # the user's own setting wins
        self.run_chain("--attempt", "1", DEV_CODEX_EFFORT="")
        self.assertEqual(self.efforts(), ["xhigh", ""])

    def test_second_attempt_goes_codex_then_kimi_then_claude(self):
        # v4.86.0 (owner 2026-12-14, "Mehr an Codex/Kimi"): fix rounds 1-2 go to Codex, then Kimi; Claude only after both.
        rc, out, err = self.run_chain("--attempt", "2", FAKE_codex_build="codex quota tight")
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("kimi: skipped", out)
        self.assertEqual(self.calls(), [("codex", "build"), ("kimi", "quota"), ("kimi", "run")])
        self.assertEqual(self.last_line(out), "route: kimi")
        self.log.unlink()
        rc, out, err = self.run_chain("--attempt", "2", FAKE_codex_build="crash", FAKE_kimi_run="timeout")
        self.assertEqual(rc, 3, out + err)
        self.assertIn("route: claude (codex crash", self.last_line(out))
        self.assertEqual(self.calls(), [("codex", "build"), ("kimi", "quota"), ("kimi", "run")])   # Kimi tried, failed
        self.assertIn("kimi", self.last_line(out).split("codex crash", 1)[1])
        rc, out, err = self.run_chain("--attempt", "2", "--owner-waits", FAKE_codex_build="crash")
        self.assertIn("kimi: skipped (the owner waits", out)             # an owner who waits still skips Kimi

    def test_the_fix_at_the_cause_runs_codex_high_then_kimi_then_claude(self):
        # v4.85.0 (owner 2026-12-14): after the root-cause pass the one fix at the cause goes Codex, Kimi, then Claude.
        rc, out, err = self.run_chain("--attempt", "cause", DEV_CODEX_EFFORT="")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.efforts(), ["high"])
        self.log.unlink()
        rc, out, err = self.run_chain("--attempt", "cause", FAKE_codex_build="crash")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.calls()[-1], ("kimi", "run"))
        self.assertIn("route: kimi", self.last_line(out))

    def test_a_third_attempt_is_refused(self):
        rc, out, err = self.run_chain("--attempt", "3")
        self.assertEqual(rc, 2)
        self.assertEqual(self.calls(), [])

    def test_a_wrong_call_is_an_error_to_correct_and_never_routes_to_claude(self):
        # 2026-12-14: 25 of 35 "route: claude" in five days were a dirty worktree or --out inside it, not a failed build
        rc, out, err = self.run_chain(FAKE_codex_build="usage")
        self.assertEqual(rc, 2, out + err)
        self.assertNotIn("route:", out)
        self.assertEqual(self.calls(), [("codex", "build")])
        self.assertIn("call error: usage: worktree is not at --head", self.last_line(out))
        self.assertIn("run the chain again", self.last_line(out))

    def test_a_wrong_call_reported_by_kimi_is_an_error_too(self):
        rc, out, err = self.run_chain(FAKE_codex_build="crash", FAKE_kimi_run="usage")
        self.assertEqual(rc, 2, out + err)
        self.assertNotIn("route:", out)
        self.assertIn("call error:", self.last_line(out))

    def test_help_names_the_order_and_the_exceptions(self):
        p = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True)
        for phrase in ("Codex", "Kimi", "Claude", "--owner-waits", "--claude-limit", "builder: claude",
                       "sensitive"):
            self.assertIn(phrase, p.stdout)


if __name__ == "__main__":
    unittest.main()

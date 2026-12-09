"""codex-preflight.py: a bounded `codex --version` before any Codex call, and the loud `codex-hang` class.

Dec 2026: the Homebrew cask's Codex binary carried com.apple.quarantine; Gatekeeper's first-launch check waited
headless, every Codex call hung before main, the scripts fell back silently for three days. Fakes: a codex that
sleeps on --version, an xattr that reports (or does not report) the quarantine attribute.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

DEV = Path(__file__).resolve().parents[1]
SCRIPTS = DEV / "scripts"
PREFLIGHT = SCRIPTS / "codex-preflight.py"
FIX = 'xattr -d com.apple.quarantine "$(readlink -f "$(command -v codex)")"'

CODEX = r'''#!/usr/bin/env python3
import json, os, sys, time
with open(os.environ["FAKE_CODEX_LOG"], "a") as fh:
    fh.write(json.dumps({"argv": sys.argv[1:], "pid": os.getpid()}) + "\n")
if os.environ.get("FAKE_CODEX_HANG"):
    time.sleep(60)
if sys.argv[1:] == ["--version"]:
    print("codex-cli 9.9.9")
    sys.exit(0)
if sys.argv[1:] == ["debug", "models"]:
    print(json.dumps({"models": [{"slug": "gpt-6.2-sol", "supported_reasoning_levels": [{"effort": "high"}]}]}))
    sys.exit(0)
sys.exit(9)
'''

XATTR = r'''#!/bin/sh
# fake xattr: `xattr -p com.apple.quarantine <file>`
echo "$@" >>"$FAKE_XATTR_LOG"
if [ -n "$FAKE_QUARANTINED" ]; then echo "0081;675a1b2c;Homebrew\x20Cask;"; exit 0; fi
echo "xattr: $3: No such xattr: com.apple.quarantine" >&2
exit 1
'''


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def kill_fakes(log):
    """Never leave a hung fake behind; kill only a pid that still runs this test's fake (pids get reused)."""
    if not log.exists():
        return
    for line in log.read_text().splitlines():
        pid = json.loads(line)["pid"]
        cmd = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
        if str(log.parent) in cmd:
            try:
                os.kill(pid, 9)
            except OSError:
                pass


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name).resolve()
        self.bin = self.t / "bin" / "codex"
        self.bin.parent.mkdir()
        self.bin.write_text(CODEX)
        self.bin.chmod(0o755)
        self.xattr = self.t / "xattr"
        self.xattr.write_text(XATTR)
        self.xattr.chmod(0o755)
        self.log = self.t / "codex.log"
        self.tmpdir = self.t / "tmpdir"
        self.tmpdir.mkdir()

    def tearDown(self):
        kill_fakes(self.log)
        self.tmp.cleanup()

    def env(self, **extra):
        e = dict(os.environ, FAKE_CODEX_LOG=str(self.log), DEV_CODEX_XATTR=str(self.xattr), TMPDIR=str(self.tmpdir),
                 PATH=f"{self.bin.parent}{os.pathsep}{os.environ['PATH']}",
                 FAKE_XATTR_LOG=str(self.t / "xattr.log"), DEV_CODEX_PREFLIGHT_TIMEOUT_SEC="1")
        for k in ("FAKE_CODEX_HANG", "FAKE_QUARANTINED", "DEV_CODEX_PREFLIGHT_TTL_SEC"):
            e.pop(k, None)
        e.update(extra)
        return e

    def run_preflight(self, **extra):
        p = subprocess.run([sys.executable, str(PREFLIGHT), "--bin", str(self.bin)], capture_output=True,
                           text=True, env=self.env(**extra), timeout=30)
        return p.returncode, p.stdout.strip(), p.stderr

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_healthy_codex_prints_its_version(self):
        self.assertEqual(self.run_preflight()[:2], (0, "codex-cli 9.9.9"))

    def test_a_pass_is_cached_per_binary_path_and_mtime(self):
        self.run_preflight()
        self.assertEqual(self.run_preflight()[:2], (0, "codex-cli 9.9.9"))
        self.assertEqual(len(self.calls()), 1)
        st = self.bin.stat()
        os.utime(self.bin, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))  # brew upgrade: new mtime
        self.run_preflight()
        self.assertEqual(len(self.calls()), 2)
        self.run_preflight(DEV_CODEX_PREFLIGHT_TTL_SEC="0")
        self.assertEqual(len(self.calls()), 3)

    def test_a_hang_on_quarantine_names_the_cause_and_the_fix(self):
        start = time.monotonic()
        rc, out, err = self.run_preflight(FAKE_CODEX_HANG="1", FAKE_QUARANTINED="1")
        self.assertLess(time.monotonic() - start, 15)
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(len(out.splitlines()), 1, out)
        self.assertTrue(out.startswith("fallback: codex-hang - "), out)
        self.assertIn("com.apple.quarantine", out)
        self.assertIn("Gatekeeper", out)
        self.assertIn(str(self.bin), out)
        self.assertIn("verify the signature", out)
        self.assertTrue(out.endswith(FIX), out)
        self.assertIn("-p com.apple.quarantine " + str(self.bin), (self.t / "xattr.log").read_text())
        self.assertIn("codex-hang", err)                     # loud on stderr too

    def test_a_binary_off_path_gets_the_fix_with_its_own_path(self):
        env = self.env(FAKE_CODEX_HANG="1", FAKE_QUARANTINED="1", PATH=os.defpath)
        p = subprocess.run([sys.executable, str(PREFLIGHT), "--bin", str(self.bin)], capture_output=True,
                           text=True, env=env, timeout=30)
        self.assertTrue(p.stdout.strip().endswith(f'xattr -d com.apple.quarantine "$(readlink -f {self.bin})"'),
                        p.stdout)

    def test_a_hung_codex_is_killed(self):
        self.run_preflight(FAKE_CODEX_HANG="1")
        pid = self.calls()[0]["pid"]
        time.sleep(0.2)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_a_hang_without_quarantine_says_the_cause_is_unknown(self):
        rc, out, _ = self.run_preflight(FAKE_CODEX_HANG="1")
        self.assertEqual(rc, 3)
        self.assertTrue(out.startswith("fallback: codex-hang - "), out)
        self.assertIn("no com.apple.quarantine", out)
        self.assertNotIn("xattr -d", out)

    def test_the_attribute_is_never_removed(self):
        self.run_preflight(FAKE_CODEX_HANG="1", FAKE_QUARANTINED="1")
        self.assertNotIn("-d", (self.t / "xattr.log").read_text().split())

    def test_a_hang_is_not_cached(self):
        self.assertEqual(self.run_preflight(FAKE_CODEX_HANG="1")[0], 3)
        self.assertEqual(self.run_preflight()[:2], (0, "codex-cli 9.9.9"))   # fixed by the owner: works at once

    def test_a_missing_binary_is_a_plain_fallback(self):
        p = subprocess.run([sys.executable, str(PREFLIGHT), "--bin", str(self.t / "nope")], capture_output=True,
                           text=True, env=self.env(), timeout=30)
        self.assertEqual((p.returncode, p.stdout.strip()), (3, f"fallback: codex not found ({self.t / 'nope'})"))

    def test_any_answer_passes_only_a_hang_fails(self):
        # codex --version exiting non-zero is not a hang: the later steps name that cause
        self.bin.write_text("#!/bin/sh\nexit 4\n")
        self.assertEqual(self.run_preflight()[:2], (0, ""))

    def test_a_background_child_holding_stdout_is_not_a_hang(self):
        # review finding: waiting for pipe EOF made a healthy codex with a lingering child look hung
        self.bin.write_text("#!/bin/sh\n(sleep 30) &\necho 'codex-cli 9.9.9'\nexit 0\n")
        start = time.monotonic()
        self.assertEqual(self.run_preflight(DEV_CODEX_PREFLIGHT_TIMEOUT_SEC="5")[:2], (0, "codex-cli 9.9.9"))
        self.assertLess(time.monotonic() - start, 4)

    def test_non_utf8_output_passes(self):
        self.bin.write_text("#!/bin/sh\nprintf 'codex \\377\\n'\n")
        rc, out, _ = self.run_preflight()
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("codex "), out)

    def test_an_internal_error_still_gives_a_reason(self):
        pf = load("pf", "codex-preflight.py")
        orig = pf._cache_file
        pf._cache_file = lambda real: 1 / 0
        try:
            ok, line = pf.check(str(self.bin))
        finally:
            pf._cache_file = orig
        self.assertEqual((ok, line), (False, "fallback: codex preflight failed (ZeroDivisionError)"))

    def test_codex_config_runs_the_preflight_first(self):
        p = subprocess.run([sys.executable, str(SCRIPTS / "codex-config.py"), "--kind", "review", "--bin",
                            str(self.bin)], capture_output=True, text=True, timeout=30,
                           env=self.env(FAKE_CODEX_HANG="1", FAKE_QUARANTINED="1"))
        self.assertEqual(p.returncode, 3)
        self.assertTrue(p.stdout.startswith("fallback: codex-hang - "), p.stdout)
        self.assertEqual([c["argv"] for c in self.calls()], [["--version"]])   # never `debug models` (120 s)

    def test_codex_hang_is_its_own_failure_class(self):
        cf = load("cf", "codex-failures.py")
        self.assertEqual(cf.reason_class("codex-hang - codex --version gave no answer in 15 s; timeout"),
                         "codex-hang")


class CallersTests(unittest.TestCase):
    """codex-review.sh, codex-build.sh (and codex-task.sh through it) and build-chain.py stop at a hang."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name).resolve()
        self.repo = self.t / "repo"
        self.repo.mkdir()
        for args in (("init", "-q"), ("config", "user.email", "t@example.com"), ("config", "user.name", "t")):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True)
        (self.repo / "ROADMAP.md").write_text("---\ndefaults:\n  flow: lean\n---\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", "x"], check=True)
        self.head = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"], capture_output=True,
                                   text=True, check=True).stdout.strip()
        self.bin = self.t / "bin" / "codex"
        self.bin.parent.mkdir()
        self.bin.write_text(CODEX)
        self.bin.chmod(0o755)
        self.xattr = self.t / "xattr"
        self.xattr.write_text(XATTR)
        self.xattr.chmod(0o755)
        self.log = self.t / "codex.log"
        self.faillog = self.t / "failures.jsonl"
        self.tmpdir = self.t / "tmpdir"
        self.tmpdir.mkdir()
        for name, text in (("brief.md", "Add sub.\n"), ("prompt.md", "Review.\n"), ("diff.txt", "x\n")):
            (self.t / name).write_text(text)

    def tearDown(self):
        kill_fakes(self.log)
        self.tmp.cleanup()

    def env(self, **extra):
        e = dict(os.environ, FAKE_CODEX_LOG=str(self.log), DEV_CODEX_XATTR=str(self.xattr),
                 PATH=f"{self.bin.parent}{os.pathsep}{os.environ['PATH']}", FAKE_XATTR_LOG=str(self.t / "xattr.log"), DEV_CODEX_PREFLIGHT_TIMEOUT_SEC="1",
                 DEV_CODEX_BIN=str(self.bin), TMPDIR=str(self.tmpdir), DEV_CODEX_FAILLOG=str(self.faillog),
                 FAKE_CODEX_HANG="1", FAKE_QUARANTINED="1", DEV_CODEX_STATE=str(self.t / "state"),
                 DEV_CODEX_SESSIONS=str(self.t / "no-sessions"), DEV_CODEX_CONFIG=str(self.t / "none.json"))
        e.update(extra)
        return e

    def sh(self, cmd, **extra):
        p = subprocess.run(cmd, cwd=self.repo, capture_output=True, text=True, env=self.env(**extra), timeout=60)
        return p.returncode, p.stdout, p.stderr

    def failures(self):
        cf = load("cf", "codex-failures.py")
        return [(r["kind"], cf.reason_class(r["reason"])) for r in map(json.loads, self.faillog.read_text().splitlines())]

    def assert_hang(self, rc, out, err):
        self.assertEqual(rc, 3, out + err)
        line = [l for l in out.splitlines() if "codex-hang" in l]
        self.assertTrue(line, out + err)
        self.assertIn("com.apple.quarantine", line[0])
        self.assertTrue(line[0].endswith(FIX), line[0])

    def test_codex_review_falls_back_with_codex_hang_and_logs_it(self):
        rc, out, err = self.sh(["bash", str(SCRIPTS / "codex-review.sh"), "--role", "diff", "--prompt",
                                 str(self.t / "prompt.md"), "--input", str(self.t / "diff.txt"), "--head", self.head,
                                 "--out", str(self.t / "review.out")])
        self.assert_hang(rc, out, err)
        self.assertTrue(out.startswith("fallback: codex-hang - "), out)
        self.assertEqual(self.failures(), [("review", "codex-hang")])

    def test_codex_build_and_task_fall_back_with_codex_hang_even_when_the_quota_is_unknown(self):
        # no session logs: Sol quota `unknown`, which ends a build early; the hang must still be named
        rc, out, err = self.sh(["bash", str(SCRIPTS / "codex-build.sh"), "--brief", str(self.t / "brief.md"),
                                 "--head", self.head, "--out", str(self.t / "build.out")])
        self.assert_hang(rc, out, err)
        self.assertIn("codex-hang", (self.t / "build.out").read_text())
        rc, out, err = self.sh(["bash", str(SCRIPTS / "codex-task.sh"), "--brief", str(self.t / "brief.md"),
                                 "--head", self.head, "--out", str(self.t / "task.out"), "--allow", "*.md"])
        self.assert_hang(rc, out, err)
        self.assertEqual(self.failures(), [("build", "codex-hang"), ("task", "codex-hang")])

    def test_build_chain_names_the_hang_and_still_builds_with_kimi(self):
        kimi = self.t / "kimi.py"
        kimi.write_text("import sys\nargs = sys.argv[1:]\nif args[0] == 'quota':\n    print('free'); sys.exit(0)\n"
                        "open(args[args.index('--out') + 1], 'w').write('worker: opencode-task\\n')\nprint('ok')\n")
        never = self.t / "codex-build-fake.py"
        never.write_text("open(__file__ + '.ran', 'w').write('x')\nprint('fallback: should not run')\n"
                         "raise SystemExit(3)\n")
        rc, out, err = self.sh([sys.executable, str(SCRIPTS / "build-chain.py"), "run", "--brief",
                                 str(self.t / "brief.md"), "--head", self.head, "--out", str(self.t / "chain.out")],
                                DEV_CHAIN_CODEX=str(never), DEV_CHAIN_OPENCODE=str(kimi))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(out.strip().splitlines()[-1], "route: kimi")
        line = next(l for l in out.splitlines() if l.startswith("codex: "))
        self.assertTrue(line.startswith("codex: fallback: codex-hang - "), out)
        self.assertTrue(line.endswith(FIX), line)
        self.assertFalse(Path(str(never) + ".ran").exists())   # no 15 s twice: codex-build.sh is not started
        self.assertEqual(self.failures(), [("build", "codex-hang")])

    def test_build_chain_survives_a_broken_preflight(self):
        bc = load("bc", "build-chain.py")
        bc.HERE = str(self.t)                                    # no codex-preflight.py there
        ok, line = bc.preflight()
        self.assertFalse(ok)
        self.assertTrue(line.startswith("fallback: codex preflight failed ("), line)

    def test_build_chain_with_a_healthy_codex_says_nothing_about_a_hang(self):
        build = self.t / "codex-build-fake.py"
        build.write_text("import sys\nargs = sys.argv[1:]\nopen(args[args.index('--out') + 1], 'w').write('builder: codex\\n')\n")
        rc, out, err = self.sh([sys.executable, str(SCRIPTS / "build-chain.py"), "run", "--brief",
                                 str(self.t / "brief.md"), "--head", self.head, "--out", str(self.t / "chain.out")],
                                DEV_CHAIN_CODEX=str(build), FAKE_CODEX_HANG="", FAKE_QUARANTINED="")
        self.assertEqual((rc, out.strip().splitlines()), (0, ["codex: ok", "route: codex"]), err)
        self.assertNotIn("codex-hang", out + err)


if __name__ == "__main__":
    unittest.main()

"""codex-config.py fixes Codex model and effort per kind; codex-failures.py logs fallbacks."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

DEV = Path(__file__).resolve().parents[1]
CONFIG = DEV / "scripts" / "codex-config.py"
FAILURES = DEV / "scripts" / "codex-failures.py"

STUB = r'''#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:] != ["debug", "models"]:
    sys.exit(9)
if os.environ.get("STUB_MODELS") == "garbage":
    print("not json"); sys.exit(0)
if os.environ.get("STUB_MODELS") == "fail":
    sys.exit(1)
lv = [{"effort": e} for e in ("low", "medium", "high")]
print(json.dumps({"models": [{"slug": "gpt-6.2-sol", "supported_reasoning_levels": lv},
                             {"slug": "tiny", "supported_reasoning_levels": lv[:1]}]}))
'''


class CodexConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.stub = Path(self.tmp.name) / "codex"
        self.stub.write_text(STUB)
        self.stub.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def run_config(self, kind, **env):
        e = {k: v for k, v in os.environ.items() if k not in ("DEV_CODEX_MODEL", "DEV_CODEX_EFFORT")}
        e.update(env)
        p = subprocess.run([sys.executable, str(CONFIG), "--kind", kind, "--bin", str(self.stub)],
                           capture_output=True, text=True, env=e, timeout=30)
        return p.returncode, p.stdout.strip(), p.stderr

    def test_defaults_per_kind(self):
        self.assertEqual(self.run_config("review")[:2], (0, "gpt-6.2-sol high"))
        self.assertEqual(self.run_config("build")[:2], (0, "gpt-6.2-sol medium"))
        self.assertEqual(self.run_config("task")[:2], (0, "gpt-6.2-sol medium"))

    def test_environment_overrides(self):
        self.assertEqual(self.run_config("review", DEV_CODEX_EFFORT="low")[:2], (0, "gpt-6.2-sol low"))
        self.assertEqual(self.run_config("task", DEV_CODEX_MODEL="tiny", DEV_CODEX_EFFORT="low")[:2],
                         (0, "tiny low"))

    def test_unknown_or_unsupported_is_exit_3_with_reason(self):
        cases = ((dict(DEV_CODEX_MODEL="gpt-7"), "fallback: unknown codex model gpt-7"),
                 (dict(DEV_CODEX_MODEL="tiny"), "fallback: effort high not supported by tiny (low)"),
                 (dict(DEV_CODEX_EFFORT="ultra"), "fallback: effort ultra not supported by gpt-6.2-sol"),
                 (dict(DEV_CODEX_MODEL="a b"), "fallback: invalid codex model name"),
                 (dict(STUB_MODELS="fail"), "fallback: model check failed (codex debug models exit 1)"),
                 (dict(STUB_MODELS="garbage"), "fallback: model check failed (unreadable model catalog)"))
        for env, want in cases:
            with self.subTest(env=env):
                rc, out, _ = self.run_config("review", **env)
                self.assertEqual(rc, 3)
                self.assertTrue(out.startswith(want), out)

    def test_missing_binary_is_exit_3(self):
        p = subprocess.run([sys.executable, str(CONFIG), "--kind", "review", "--bin", "/nonexistent/codex"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 3)
        self.assertEqual(p.stdout, "fallback: codex not found (/nonexistent/codex)\n")   # the preflight, v4.62.1

    def test_default_model_is_documented(self):
        # models.md names where model and effort live; the script names how MODEL was looked up.
        text = CONFIG.read_text()
        self.assertIn("codex debug models", text)
        self.assertIn("codex-config.py", (DEV / "models.md").read_text())
        self.assertNotIn("Codex's default", (DEV / "models.md").read_text())

    def test_routine_work_goes_to_codex_task_but_never_sensitive(self):
        # v4.45.0: rule-decided work (triage, mass edits) → codex-task.sh, then Claude's Diff review.
        models = " ".join((DEV / "models.md").read_text().split())
        self.assertIn("Rule-decided work: triage or sorting by given rules; one edit across many files "
                      "(translations, locators, renames) | Codex installed: `scripts/codex-task.sh`, then "
                      "Claude's Diff review; never auth, secrets, migrations, data.", models)
        merge = " ".join((DEV.parent / "deps" / "references" / "merge.md").read_text().split())
        # v4.88.0: deps hands migrations and repairs to the build chain (Codex, Kimi, then Claude) instead.
        self.assertIn('build-chain.py" run --brief <file> --head <sha>', merge)
        self.assertIn("exit 3 → apply them yourself. Review every diff it leaves yourself before d).", merge)
        self.assertIn("Never through the chain: auth, secrets, payments, migrations or data", merge)


class CodexFailuresTests(unittest.TestCase):
    def test_record_appends_prunes_and_never_fails(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "sub" / "f.jsonl"
            old = {"t": time.time() - 9 * 86400, "repo": "/r", "kind": "review", "role": "diff", "reason": "x"}
            log.parent.mkdir()
            log.write_text(json.dumps(old) + "\n")
            env = dict(os.environ, DEV_CODEX_FAILLOG=str(log))
            p = subprocess.run([sys.executable, str(FAILURES), "record", "--repo", "/r", "--kind", "review",
                                "--role", "fix", "--reason", "timeout after 900 s"], env=env)
            self.assertEqual(p.returncode, 0)
            recs = [json.loads(line) for line in log.read_text().splitlines()]
            self.assertEqual([r["reason"] for r in recs], ["timeout after 900 s"])
            env["DEV_CODEX_FAILLOG"] = "/nonexistent-dir/x/f.jsonl"
            p = subprocess.run([sys.executable, str(FAILURES), "record", "--repo", "/r", "--kind", "review",
                                "--reason", "quota"], env=env, capture_output=True)
            self.assertEqual(p.returncode, 0)

    def test_reason_classes(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("cf", FAILURES)
        cf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cf)
        self.assertEqual(cf.reason_class("quota"), "quota")
        self.assertEqual(cf.reason_class("timeout after 900 s"), "timeout")
        self.assertEqual(cf.reason_class("deny-check timeout after 60 s"), "timeout")
        self.assertEqual(cf.reason_class("unknown codex model x"), "model")
        self.assertEqual(cf.reason_class("permission profile not enforced"), "sandbox")
        # Paket K: every exit-3 reason of codex-review.sh lands in a class that says what to fix.
        for reason, cls in (("codex exit 1: ERROR: stream disconnected", "codex error"),
                            ("quota (Try again at 1:11 PM)", "quota"),
                            ("write-rule-not-enforced", "sandbox"), ("write check failed: x", "sandbox"),
                            ("deny-check inconclusive: I will not", "sandbox"),
                            ('codex could not check ("sandbox denied access"): The sandbox denied access to /t',
                             "unreadable"),
                            ("codex could not check: requirement /x/req.md unreadable", "unreadable"),
                            ("codex could not check: the diff is empty", "blocked"),
                            ('codex could not check ("tool attempts timed out"): x', "timeout"),
                            ("answer is not JSON: Sorry", "answer"), ("empty answer (codex: x)", "answer"),
                            ("codex read no files", "answer"), ("finding outside checkout: /etc/x", "answer"),
                            ("clone of the repository failed: fatal: x", "setup"),
                            ("input unreadable: /x", "setup"), ("codex not found (codex)", "setup"),
                            ("codex committed", "other: codex committed")):
            with self.subTest(reason):
                self.assertEqual(cf.reason_class(reason), cls)


if __name__ == "__main__":
    unittest.main()

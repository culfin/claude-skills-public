"""Tests for scripts/quality-register.py — the project's findings register (gate.md, Step B).

    cd dev/tests && python3 -m unittest test_quality_register
"""
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "quality-register.py"
spec = importlib.util.spec_from_file_location("quality_register", SCRIPT)
qr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qr)


class RegisterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.file = self.root / "docs" / "quality" / "register.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = qr.main(["--root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def entries(self):
        return [json.loads(l) for l in self.file.read_text().splitlines() if l.strip()]

    def add(self, *extra, cls="F", key="form-a11y-wiring", at=("src/forms/rate-form.tsx:88",), by="phase 14",
            date="2026-12-01", text="error text not linked to its input"):
        args = ["add", "--class", cls, "--key", key, "--by", by, "--text", text, "--date", date, *extra]
        for a in at:
            args += ["--at", a]
        return self.run_cli(*args)

    def test_add_creates_register_with_union_merge_and_derived_priority(self):
        code, out, _ = self.add("--source", "diff review")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "new: 14-1 P1 F form-a11y-wiring — src/forms/rate-form.tsx:88")
        [e] = self.entries()
        self.assertEqual(e, {"id": "14-1", "key": "form-a11y-wiring", "class": "F", "priority": "P1",
                             "at": ["src/forms/rate-form.tsx:88"], "text": "error text not linked to its input",
                             "seen": [{"by": "phase 14", "date": "2026-12-01"}], "status": "open",
                             "source": "diff review"})
        self.assertIn("register.jsonl merge=union", (self.file.parent / ".gitattributes").read_text())
        for cls, prio in (("R-reachable", "P1"), ("R-latent", "P2"), ("W", "P3"), ("W-test", "P3"), ("S", "P3")):
            self.add(cls=cls, key=f"k-{cls.lower()}", at=(f"src/{cls}.ts:1",))
        self.assertEqual([e["priority"] for e in self.entries()], ["P1", "P1", "P2", "P3", "P3", "P3"])
        self.assertEqual([e["id"] for e in self.entries()], ["14-1", "14-2", "14-3", "14-4", "14-5", "14-6"])

    def test_same_key_and_file_counts_a_repeat_instead_of_a_new_entry(self):
        self.add()
        code, out, _ = self.add(at=("src/forms/rate-form.tsx:91",), by="phase 17", date="2026-12-05")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("repeat: 14-1 (seen 2x) P1 F form-a11y-wiring"), out)
        [e] = self.entries()
        self.assertEqual(e["at"], ["src/forms/rate-form.tsx:88", "src/forms/rate-form.tsx:91"])
        self.assertEqual([s["by"] for s in e["seen"]], ["phase 14", "phase 17"])
        # The same phase reporting it again (wave and fix review) is one report.
        _, out, _ = self.add(at=("src/forms/rate-form.tsx:91",), by="phase 17", date="2026-12-05")
        self.assertIn("(seen 2x)", out)
        # Same key, other file, or same file, other key: different findings.
        self.add(at=("src/forms/dose-form.tsx:12",), by="phase 17")
        self.add(key="form-state-reset", by="phase 17")
        self.assertEqual(len(self.entries()), 3)

    def test_closed_entries_do_not_absorb_a_new_report(self):
        self.add()
        self.assertEqual(self.run_cli("set", "14-1", "--status", "fixed: 3f9c2a1")[0], 0)
        _, out, _ = self.add(by="phase 20")
        self.assertEqual(out.strip(), "new: 20-1 P1 F form-a11y-wiring — src/forms/rate-form.tsx:88 (closed before: 14-1)")

    def test_twins_are_one_entry_with_every_location(self):
        code, out, _ = self.add(key="hand-made-announcement", by="phase 22",
                                at=("src/calc/chart-form.tsx:188", "src/calc/chart-form.tsx:295",
                                    "src/calc/table-form.tsx:410"))
        self.assertEqual(code, 0, out)
        [e] = self.entries()
        self.assertEqual(len(e["at"]), 3)
        # A later twin in one of those files joins the entry.
        self.add(key="hand-made-announcement", by="phase 23", at=("src/calc/table-form.tsx:420",))
        [e] = self.entries()
        self.assertEqual(len(e["at"]), 4)

    def test_refuses_fp_q_unknown_class_bad_key_and_missing_location(self):
        for kwargs, needle in ((dict(cls="FP"), "gate summary"), (dict(cls="Q"), "owner"),
                               (dict(cls="X"), "unknown class"), (dict(key="Form A11y"), "kebab-case"),
                               (dict(at=("src/forms/rate-form.tsx",)), "path:line")):
            code, _, err = self.add(**kwargs)
            self.assertEqual(code, 1, kwargs)
            self.assertIn(needle, err, kwargs)
        self.assertFalse(self.file.exists())

    def test_other_origins_get_their_own_ids(self):
        self.add(by="check 2026-12-05")
        self.add(by="milestone 3", key="other-key")
        self.add(by="phase 6a", key="third-key")
        self.assertEqual([e["id"] for e in self.entries()], ["check-2026-12-05-1", "milestone-3-1", "6a-1"])

    def test_set_status_and_list_filters(self):
        self.add()
        self.add(cls="W", key="dup-rounding", at=("src/orders/discount.ts:44", "src/invoices/totals.ts:18"))
        self.add(cls="R-latent", key="parse-infinity", at=("src/orders/discount.ts:31",))
        self.assertEqual(self.run_cli("set", "14-2", "--status", "planned: phase 23")[0], 0)
        self.assertEqual(self.run_cli("set", "14-3", "--status", "dropped: helper removed")[0], 0)
        self.assertEqual(self.run_cli("set", "14-9", "--status", "open")[0], 1)
        self.assertEqual(self.run_cli("set", "14-1", "--status", "done")[0], 1)
        _, out, _ = self.run_cli("list")
        lines = out.strip().splitlines()
        self.assertEqual([l.split()[2] for l in lines], ["14-1", "14-2"])
        self.assertIn("[planned: phase 23]", lines[1])
        self.assertEqual(self.run_cli("list", "--all", "--count")[1].strip(), "3")
        self.assertEqual(self.run_cli("list", "--priority", "P1", "--count")[1].strip(), "1")
        self.assertEqual(self.run_cli("list", "--file", "src/invoices/totals.ts", "--count")[1].strip(), "1")
        rows = json.loads(self.run_cli("list", "--json")[1])
        self.assertEqual([r["id"] for r in rows], ["14-1", "14-2"])

    def test_group_by_key_counts_open_entries_most_first(self):
        for n, f in enumerate(("a", "b", "c")):
            self.add(cls="R-reachable", key="shell-pipe-status", at=(f"ci/{f}.sh:{n + 1}",), by=f"phase {n + 1}")
        self.add(cls="W", key="dup-rounding", at=("src/x.ts:1",))
        _, out, _ = self.run_cli("list", "--group", "key")
        self.assertEqual(out.strip().splitlines(),
                         ["shell-pipe-status: 3 (P1 3) — 1-1, 2-1, 3-1 [cause rule]", "dup-rounding: 1 (P3 1) — 14-1"])

    def test_cause_rule_fires_once_a_key_is_reported_three_times(self):
        # Owner 05.12.2026 (D2): a milestone of ~60 phases each patched a few spellings of one hand-written reader.
        _, out, _ = self.add(cls="W", key="guard-shell-reader", at=("ci/read-env.sh:9",), by="phase 41")
        self.assertNotIn("cause rule", out)
        _, out, _ = self.add(cls="W", key="guard-shell-reader", at=("ci/read-yaml.sh:31",), by="phase 44")
        self.assertNotIn("cause rule", out)
        # Third open entry of the key.
        _, out, _ = self.add(cls="F", key="guard-shell-reader", at=("ci/read-toml.sh:22",), by="phase 47")
        first, rule = out.strip().splitlines()
        self.assertEqual(first, "new: 47-1 P1 F guard-shell-reader — ci/read-toml.sh:22")
        self.assertTrue(rule.startswith("cause rule: guard-shell-reader reported 3x (41-1, 44-1, 47-1)"), rule)
        self.assertIn("one cause phase", rule)
        self.assertIn("[cause rule]", self.run_cli("list", "--group", "key")[1])
        # Planned entries no longer count: the cause phase has them.
        for i in ("41-1", "44-1", "47-1"):
            self.run_cli("set", i, "--status", "planned: phase 48")
        _, out, _ = self.add(cls="W", key="guard-shell-reader", at=("ci/read-ini.sh:3",), by="phase 48")
        self.assertNotIn("cause rule", out)
        # One entry reported a third time, and a repeat in the same file as a second entry's report.
        self.add(key="form-a11y-wiring", by="phase 14")
        self.add(key="form-a11y-wiring", by="phase 15")
        _, out, _ = self.add(key="form-a11y-wiring", by="phase 16")
        self.assertIn("cause rule: form-a11y-wiring reported 3x (14-1)", out)
        self.add(key="env-reader", at=("ci/a.sh:9",), by="phase 41")
        self.add(key="env-reader", at=("ci/b.sh:31",), by="phase 44")
        _, out, _ = self.add(key="env-reader", at=("ci/a.sh:22",), by="phase 47")
        self.assertTrue(out.startswith("repeat: 41-2 (seen 2x)"), out)
        self.assertIn("cause rule: env-reader reported 3x (41-2, 44-2)", out)

    def test_verify_drops_entries_whose_code_is_gone_and_flags_fixed_patterns(self):
        src = self.root / "src"
        src.mkdir()
        (src / "totals.ts").write_text("export const t = (x) => x.toFixed(2)\n" * 3)
        (src / "form.tsx").write_text("<input aria-describedby={id} />\n")
        self.add(cls="W", key="legacy-import", at=("src/legacy/import.ts:5",), text="importer swallows errors")
        self.add(cls="F", key="ui-rounding", at=("src/totals.ts:2",), text="rounds with `toFixed(2)` in the UI")
        self.add(cls="F", key="form-a11y-wiring", at=("src/form.tsx:1",), text="`aria-invalid` missing on the input")
        self.add(cls="S", key="naming", at=("src/totals.ts:40",), text="mixed naming")
        self.add(cls="W", key="dead-code", at=("src/old.ts:1",), text="unused", by="phase 15")
        self.run_cli("set", "15-1", "--status", "fixed: 3f9c2a1")
        code, out, _ = self.run_cli("verify")
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertIn("gone: 14-1 legacy-import — src/legacy/import.ts no longer exist (--apply sets dropped: code removed)", lines)
        self.assertIn("check: 14-3 form-a11y-wiring — quoted `aria-invalid` no longer in src/form.tsx", lines)
        self.assertIn("check: 14-4 naming — src/totals.ts has 3 lines, not 40", lines)
        self.assertEqual(lines[-1], "verify: 4 checked — 1 gone, 2 to check, 1 still in the code")
        self.assertEqual(self.entries()[0]["status"], "open")  # without --apply nothing changes
        self.run_cli("verify", "--apply")
        self.assertEqual([e["status"] for e in self.entries()],
                         ["dropped: code removed", "open", "open", "open", "fixed: 3f9c2a1"])
        self.assertEqual(self.run_cli("check")[0], 0)

    def test_check_reports_bad_entries_and_merges_union_duplicates(self):
        self.assertEqual(self.run_cli("check")[1].strip(), "register ok: no entries")
        self.add()
        base = self.entries()[0]
        ours = dict(base, at=base["at"] + ["src/forms/rate-form.tsx:91"],
                    seen=base["seen"] + [{"by": "phase 17", "date": "2026-12-05"}])
        theirs = dict(base, status="fixed: 3f9c2a1", seen=base["seen"] + [{"by": "phase 18", "date": "2026-12-04"}])
        bad = {"id": "14-7", "key": "Bad Key", "class": "Q", "priority": "P1", "at": ["nowhere"], "text": "",
               "seen": [], "status": "later"}
        self.file.write_text("\n".join(json.dumps(e) for e in (ours, theirs, bad)) + "\nnot json\n")
        code, out, _ = self.run_cli("check")
        self.assertEqual(code, 1)
        for needle in ("line 4: not JSON", "14-7: class Q", "14-7: key 'Bad Key'", "14-7: location 'nowhere'",
                       "14-7: empty text", "14-7: 'seen' needs", "14-7: status 'later'", "14-1: id used 2 times"):
            self.assertIn(needle, out)
        self.file.write_text("\n".join(json.dumps(e) for e in (ours, theirs)) + "\n")
        code, out, _ = self.run_cli("check", "--fix")
        self.assertEqual(code, 0, out)
        [e] = self.entries()
        self.assertEqual(e["status"], "fixed: 3f9c2a1")
        self.assertEqual([s["by"] for s in e["seen"]], ["phase 14", "phase 18", "phase 17"])
        self.assertEqual(e["at"], ["src/forms/rate-form.tsx:88", "src/forms/rate-form.tsx:91"])

    def test_priority_must_match_class(self):
        self.add()
        e = self.entries()[0]
        self.file.write_text(json.dumps(dict(e, priority="P3")) + "\n")
        code, out, _ = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("priority P3 but class F is P1", out)

    def test_git_union_merge_keeps_both_branches_additions(self):
        def git(*a):
            return subprocess.run(["git", "-C", str(self.root), *a], check=True, capture_output=True, text=True).stdout
        git("init", "-q", "-b", "main")
        git("config", "user.email", "t@example.invalid")
        git("config", "user.name", "t")
        self.add()
        git("add", "-A")
        git("commit", "-qm", "phase 14")
        git("switch", "-qc", "phase-15")
        self.add(cls="W", key="dup-rounding", at=("src/a.ts:1",), by="phase 15")
        git("commit", "-qam", "phase 15")
        git("switch", "-q", "main")
        git("switch", "-qc", "phase-16")
        self.add(cls="S", key="naming-mixed-case", at=("src/b.ts:2",), by="phase 16")
        self.add(at=("src/forms/rate-form.tsx:90",), by="phase 16")
        git("commit", "-qam", "phase 16")
        git("switch", "-q", "main")
        git("merge", "-q", "--no-edit", "phase-15")
        git("merge", "-q", "--no-edit", "phase-16")
        # No conflict; 14-1, changed on phase-16 next to phase-15's new line, now exists in both versions.
        code, out, _ = self.run_cli("check")
        self.assertEqual(code, 0, out)
        self.assertIn("note: 14-1: id used 2 times", out)
        self.assertEqual(self.run_cli("list", "--count")[1].strip(), "3")
        self.run_cli("check", "--fix")
        self.assertEqual(sorted(e["id"] for e in self.entries()), ["14-1", "15-1", "16-1"])
        e = next(e for e in self.entries() if e["id"] == "14-1")
        self.assertEqual(len(e["seen"]), 2)
        self.assertEqual(e["at"], ["src/forms/rate-form.tsx:88", "src/forms/rate-form.tsx:90"])

    def test_cli_runs_as_a_script(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True)
        self.assertIn("merge=union", r.stdout)


if __name__ == "__main__":
    unittest.main()

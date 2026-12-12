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

    def add(self, *extra, cls="F", key="form-error-wiring", at=("src/forms/rate-form.tsx:88",), by="phase 14",
            date="2026-12-01", text="error text not linked to its input"):
        args = ["add", "--class", cls, "--key", key, "--by", by, "--text", text, "--date", date, *extra]
        for a in at:
            args += ["--at", a]
        return self.run_cli(*args)

    def test_add_creates_register_with_union_merge_and_derived_priority(self):
        code, out, _ = self.add("--source", "diff review")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "new: 14-1 P1 F form-error-wiring — src/forms/rate-form.tsx:88")
        [e] = self.entries()
        self.assertEqual(e, {"id": "14-1", "key": "form-error-wiring", "class": "F", "priority": "P1",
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
        self.assertTrue(out.startswith("repeat: 14-1 (seen 2x) P1 F form-error-wiring"), out)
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

    def test_a_new_finding_at_a_new_location_keeps_its_text(self):
        # Report 06.12.2026: same key and file, other line and text — the new finding was lost.
        self.add()
        code, out, _ = self.add(at=("src/forms/rate-form.tsx:120",), by="phase 17", date="2026-12-05",
                                text="submit button has no busy state")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("repeat: 14-1 (seen 2x)"), out)
        self.assertIn("text added", out)
        [e] = self.entries()
        self.assertEqual(e["at"], ["src/forms/rate-form.tsx:88", "src/forms/rate-form.tsx:120"])
        self.assertEqual(e["text"], "error text not linked to its input — also src/forms/rate-form.tsx:120: "
                                    "submit button has no busy state")
        # The same location again only counts, whatever the wording.
        _, out, _ = self.add(at=("src/forms/rate-form.tsx:120",), by="phase 18", text="busy state missing")
        self.assertNotIn("text added", out)
        self.assertIn("(seen 3x)", out)
        self.assertNotIn("busy state missing", self.entries()[0]["text"])
        # The same text at a new location only joins the location.
        self.add(at=("src/forms/rate-form.tsx:130",), by="phase 19")
        [e] = self.entries()
        self.assertEqual(e["text"].count("error text not linked"), 1)
        self.assertEqual(len(e["at"]), 3)

    def test_a_union_merge_keeps_both_branches_added_texts(self):
        self.add()
        base = self.entries()[0]
        ours = dict(base, at=base["at"] + ["src/forms/rate-form.tsx:120"],
                    text=base["text"] + " — also src/forms/rate-form.tsx:120: no busy state")
        theirs = dict(base, at=base["at"] + ["src/forms/rate-form.tsx:140"],
                      text=base["text"] + " — also src/forms/rate-form.tsx:140: focus lost after submit")
        self.file.write_text("\n".join(json.dumps(e) for e in (ours, theirs)) + "\n")
        self.assertEqual(self.run_cli("check", "--fix")[0], 0)
        [e] = self.entries()
        self.assertEqual(e["text"], "error text not linked to its input — also src/forms/rate-form.tsx:120: no busy "
                                    "state — also src/forms/rate-form.tsx:140: focus lost after submit")

    def test_list_planned_filters_a_phases_entries(self):
        self.add()
        self.add(cls="W", key="dup-rounding", at=("src/x.ts:1",))
        self.add(cls="S", key="naming-style", at=("src/y.ts:1",))
        self.run_cli("set", "14-2", "--status", "planned: phase 23")
        self.run_cli("set", "14-3", "--status", "planned: phase 230")
        _, out, _ = self.run_cli("list", "--planned", "23")
        self.assertEqual([l.split()[2] for l in out.strip().splitlines()], ["14-2"])
        self.assertEqual(self.run_cli("list", "--planned", "phase 230", "--count")[1].strip(), "1")
        # A fixed entry is no longer planned.
        self.run_cli("set", "14-2", "--status", "fixed: 3f9c2a1")
        self.assertEqual(self.run_cli("list", "--planned", "23", "--count")[1].strip(), "0")

    def test_closed_entries_do_not_absorb_a_new_report(self):
        self.add()
        self.assertEqual(self.run_cli("set", "14-1", "--status", "fixed: 3f9c2a1")[0], 0)
        _, out, _ = self.add(by="phase 20")
        self.assertEqual(out.strip(), "new: 20-1 P1 F form-error-wiring — src/forms/rate-form.tsx:88 (closed before: 14-1)")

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
        for kwargs, needle in ((dict(cls="FP"), "gate summary"),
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
        ids = [e["id"] for e in self.entries()]
        self.assertRegex(ids[0], r"^check-2026-12-05-[0-9a-f]{4}$")
        self.assertRegex(ids[1], r"^milestone-3-[0-9a-f]{4}$")
        self.assertEqual(ids[2], "6a-1")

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
        self.add(key="form-error-wiring", by="phase 14")
        self.add(key="form-error-wiring", by="phase 15")
        _, out, _ = self.add(key="form-error-wiring", by="phase 16")
        self.assertIn("cause rule: form-error-wiring reported 3x (14-1)", out)
        self.add(key="env-reader", at=("ci/a.sh:9",), by="phase 41")
        self.add(key="env-reader", at=("ci/b.sh:31",), by="phase 44")
        _, out, _ = self.add(key="env-reader", at=("ci/a.sh:22",), by="phase 47")
        self.assertTrue(out.startswith("repeat: 41-2 (seen 2x)"), out)
        self.assertIn("cause rule: env-reader reported 3x (41-2, 44-2)", out)

    def test_a_planned_entry_of_the_reporting_phase_or_another_priority_absorbs_no_report(self):
        # A quality phase's gate added its notes to the P1 entries it was fixing: their texts were lost, and
        # closing the phase would have set the notes `fixed` with the entries (first quality phase, 2026-12-06).
        self.add()
        self.run_cli("set", "14-1", "--status", "planned: phase 31")
        _, out, _ = self.add(cls="W", at=("src/forms/rate-form.tsx:95",), by="phase 31",
                             text="helper text duplicated in two places")
        self.assertEqual(out.strip(), "new: 31-1 P3 W form-error-wiring — src/forms/rate-form.tsx:95 (same key and file: 14-1)")
        # The phase's own planned entry stays out even for a report of the same priority.
        _, out, _ = self.add(at=("src/forms/rate-form.tsx:99",), by="phase 31", text="second field not linked either")
        self.assertTrue(out.startswith("new: 31-2 P1 F"), out)
        planned = [e for e in self.entries() if e["id"] == "14-1"][0]
        self.assertEqual(planned["at"], ["src/forms/rate-form.tsx:88"])
        self.assertEqual([s["by"] for s in planned["seen"]], ["phase 14"])
        # Another phase reporting the same priority in that file is still a repeat of the planned entry,
        # but a note of another priority is not: it would hide behind (or raise) the P1 entry.
        _, out, _ = self.add(at=("src/forms/rate-form.tsx:88",), by="phase 33")
        self.assertTrue(out.startswith("repeat: 14-1 (seen 2x)"), out)
        _, out, _ = self.add(cls="S", key="form-error-wiring", at=("src/forms/dose-form.tsx:3",), by="phase 33")
        _, out, _ = self.add(cls="R-latent", at=("src/forms/rate-form.tsx:120",), by="phase 34")
        self.assertTrue(out.startswith("new: 34-1 P2 R-latent"), out)

    def test_cause_rule_names_an_open_cause_phase_instead_of_asking_for_one(self):
        # The rule fired again and again while the roadmap already held the key's cause phase (2026-12-06).
        (self.root / "ROADMAP.md").write_text(
            "## Milestone 9: Causes\n"
            "- [ ] Phase 57: Cause: price-rounding @type:refactor\n"
            "- [ ] Phase 58: Cause: form-label-wiring @type:refactor\n"
            "  - Decisions: cause phase — entries 29-1\n")
        for n, f in enumerate(("address", "billing", "gift")):
            _, out, _ = self.add(cls="W", key="form-label-wiring", at=(f"src/forms/{f}-form.tsx:{n + 1}",), by="phase 52")
        self.assertNotIn("cause rule", out)
        self.assertIn('\ncause phase: Phase 58 (Cause: form-label-wiring) is planned — set 52-1, 52-2, 52-3 '
                      '"planned: phase 58"; no new cause phase', out)
        self.assertIn("form-label-wiring: 3 (P3 3) — 52-1, 52-2, 52-3 [cause phase 58]",
                      self.run_cli("list", "--group", "key")[1])
        # Planned there, nothing is left to say.
        for i in ("52-1", "52-2", "52-3"):
            self.run_cli("set", i, "--status", "planned: phase 58")
        _, out, _ = self.add(cls="W", key="form-label-wiring", at=("src/forms/address-form.tsx:9",), by="phase 53")
        self.assertTrue(out.startswith("repeat: 52-1"), out)
        self.assertNotIn("cause", out)
        # A finished cause phase no longer silences the rule: the key came back.
        road = self.root / "ROADMAP.md"
        road.write_text(road.read_text().replace("- [ ] Phase 58", "- [x] Phase 58"))
        for i in ("52-1", "52-2", "52-3"):
            self.run_cli("set", i, "--status", "fixed: 3f9c2a1")
        for n, f in enumerate(("a", "b", "c")):
            _, out, _ = self.add(cls="W", key="form-label-wiring", at=(f"src/x/{f}.tsx:{n + 1}",), by=f"phase {60 + n}")
        self.assertIn("cause rule: form-label-wiring reported 3x", out)
        # No ROADMAP.md (register outside a /dev project): the rule as before.
        road.unlink()
        self.assertIn("[cause rule]", self.run_cli("list", "--group", "key")[1])

    def test_verify_drops_entries_whose_code_is_gone_and_flags_fixed_patterns(self):
        src = self.root / "src"
        src.mkdir()
        (src / "totals.ts").write_text("export const t = (x) => x.toFixed(2)\n" * 3)
        (src / "form.tsx").write_text("<input aria-describedby={id} />\n")
        self.add(cls="W", key="legacy-import", at=("src/legacy/import.ts:5",), text="importer swallows errors")
        self.add(cls="F", key="ui-rounding", at=("src/totals.ts:2",), text="rounds with `toFixed(2)` in the UI")
        self.add(cls="F", key="form-error-wiring", at=("src/form.tsx:1",), text="`aria-invalid` missing on the input")
        self.add(cls="S", key="naming", at=("src/totals.ts:40",), text="mixed naming")
        self.add(cls="W", key="dead-code", at=("src/old.ts:1",), text="unused", by="phase 15")
        self.run_cli("set", "15-1", "--status", "fixed: 3f9c2a1")
        code, out, _ = self.run_cli("verify")
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertIn("gone: 14-1 legacy-import — src/legacy/import.ts no longer exist (--apply sets dropped: code removed)", lines)
        self.assertIn("check: 14-3 form-error-wiring — quoted `aria-invalid` no longer in src/form.tsx", lines)
        self.assertIn("check: 14-4 naming — src/totals.ts has 3 lines, not 40", lines)
        self.assertEqual(lines[-1], "verify: 4 checked — 1 gone, 0 moved, 0 elsewhere, 2 to check, 1 still in the code")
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
        self.add()  # reported on main, not on phase 14's branch: a hash id
        first = self.entries()[0]["id"]
        self.assertRegex(first, r"^14-[0-9a-f]{4}$")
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
        self.assertIn(f"note: {first}: id used 2 times", out)
        self.assertEqual(self.run_cli("list", "--count")[1].strip(), "3")
        self.run_cli("check", "--fix")
        self.assertEqual(sorted(e["id"] for e in self.entries()), [first, "15-1", "16-1"])
        e = next(e for e in self.entries() if e["id"] == first)
        self.assertEqual(len(e["seen"]), 2)
        self.assertEqual(e["at"], ["src/forms/rate-form.tsx:88", "src/forms/rate-form.tsx:90"])

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.root), *a], check=True, capture_output=True, text=True).stdout

    def init_git(self, branch="main"):
        self.git("init", "-q", "-b", branch)
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")

    def test_new_keys_take_no_digits_but_existing_ones_still_count(self):
        # gitleaks' generic-api-key rule reads `"key": "a11y-…"` as a token: a value with a digit and enough entropy.
        code, _, err = self.add(key="a11y-dialog-focus")
        self.assertEqual(code, 1)
        self.assertIn("letters only", err)
        self.assertFalse(self.file.exists())
        old = {"id": "3-1", "key": "a11y-contrast", "class": "F", "priority": "P1", "at": ["src/a.tsx:1"],
               "text": "low contrast", "seen": [{"by": "phase 3", "date": "2026-11-01"}], "status": "open"}
        self.file.parent.mkdir(parents=True)
        self.file.write_text(json.dumps(old) + "\n")
        code, out, err = self.add(key="a11y-contrast", at=("src/a.tsx:9",))
        self.assertEqual(code, 0, err)
        self.assertTrue(out.startswith("repeat: 3-1 (seen 2x)"), out)
        self.assertEqual(self.run_cli("check")[0], 0)

    def test_ids_of_other_origins_carry_a_content_hash(self):
        # Two branches with the same origin ("check 2026-12-05", an import) must not invent one id for two findings.
        self.add(by="check 2026-12-05")
        self.add(by="check 2026-12-05", key="other-key")
        ids = [e["id"] for e in self.entries()]
        self.assertRegex(ids[0], r"^check-2026-12-05-[0-9a-f]{4}$")
        self.assertNotEqual(ids[0], ids[1])
        # The same finding gets the same id anywhere, so a union merge of two branches merges it.
        other = RegisterTests("run")
        other.root = Path(tempfile.mkdtemp())
        other.file = other.root / "docs" / "quality" / "register.jsonl"
        other.add(by="check 2026-12-05")
        self.assertEqual(other.entries()[0]["id"], ids[0])

    def test_a_phase_report_from_a_foreign_branch_gets_a_hash_id(self):
        # The migration had to import findings of old phases as "migration-…": "30-1" collides with a running phase 30.
        self.init_git("chore/register-import")
        self.add(by="phase 30")
        [e] = self.entries()
        self.assertRegex(e["id"], r"^30-[0-9a-f]{4}$")
        self.assertEqual(e["seen"][0]["by"], "phase 30")
        # On the phase's own branch (its phase file names it, or the branch is phase-<N>-…) the counter stays.
        self.git("switch", "-qc", "dev/phase-31-reports")
        (self.root / ".dev").mkdir()
        (self.root / ".dev" / "phase-31.md").write_text("Branch: dev/phase-31-reports\n")
        self.add(by="phase 31", key="other-key")
        self.git("switch", "-qc", "phase-32-export")
        self.add(by="phase 32", key="third-key")
        self.assertEqual([e["id"] for e in self.entries()][1:], ["31-1", "32-1"])

    def test_add_reports_a_register_git_ignores(self):
        self.init_git("phase-14-x")
        (self.root / ".gitignore").write_text("node_modules/\ndocs/*\n")
        code, out, err = self.add()
        self.assertEqual(code, 1)
        self.assertIn("new: 14-1", out)
        self.assertIn("ignored by git", err)
        self.assertIn(".gitignore:2:docs/*", err)
        code, out, _ = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("ignored by git", out)
        (self.root / ".gitignore").write_text("node_modules/\ndocs/*\n!docs/quality/\n")
        self.assertEqual(self.add(by="phase 15", key="other-key")[0], 0)
        self.assertEqual(self.run_cli("check")[0], 0)

    ASKABLE = ("--kind", "fact", "--background", "Every CI job gets a token that may write to the repo today.",
               "--option", "read only: a job that writes needs its own right", "--option", "as it is: every job can write",
               "--why", "least rights")

    def ask(self, *extra, text="Restrict the default token rights to read?", by="phase 27", at=(), key="ci-token-rights"):
        return self.add(*self.ASKABLE, *extra, cls="Q", key=key, at=at, by=by, text=text)

    def questions(self):
        return [json.loads(l) for l in (self.file.parent / "questions.jsonl").read_text().splitlines()]

    def old_questions(self, *texts):
        """Entries as they were stored before 4.71: a bare sentence."""
        f = self.file.parent / "questions.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("".join(json.dumps({"id": f"q9-{n}", "priority": "P2", "text": t, "status": "open",
                                         "seen": [{"by": "phase 9", "date": "2026-12-01"}]}) + "\n"
                             for n, t in enumerate(texts, 1)))

    def test_a_question_is_stored_ready_to_ask(self):
        # 2026-12-12: stored questions were notes ("export csv sep ; vs ,?") nobody could put to the owner.
        for drop, name in (("--kind", "--kind"), ("--background", "--background"), ("--why", "--why")):
            args = list(self.ASKABLE)
            i = args.index(drop)
            code, _, err = self.add(*args[:i], *args[i + 2:], cls="Q", at=(), text="Read only?")
            self.assertEqual(code, 1, drop)
            self.assertIn(name, err)
            self.assertIn("look it up", err)
        one = [a for n, a in enumerate(self.ASKABLE) if n not in (6, 7)]
        self.assertIn("--option", self.add(*one, cls="Q", at=(), text="Read only?")[2])
        for bad in (("--option", "no effect named"), ("--option", "c: x", "--option", "d: y", "--option", "e: z"),
                    ("--kind", "colour")):
            self.assertEqual(self.ask(*bad)[0], 1, bad)
        self.assertFalse((self.file.parent / "questions.jsonl").exists())
        self.assertEqual(self.ask()[0], 0)
        [q] = self.questions()
        self.assertEqual((q["kind"], q["why"], q["options"]),
                         ("fact", "least rights", ["read only: a job that writes needs its own right",
                                                   "as it is: every job can write"]))
        self.assertTrue(q["background"].startswith("Every CI job"))
        self.assertEqual(self.add("--kind", "ui")[0], 1)  # a finding has none of these
        self.assertEqual(self.run_cli("check")[0], 0)

    def test_list_questions_says_what_can_be_asked_now(self):
        self.old_questions("export csv sep?")
        self.ask("--priority", "P1")
        self.ask("--kind", "ui", text="Filters above or beside the table?", key="filter-place")
        code, out, _ = self.run_cli("list", "--questions")
        self.assertEqual(code, 0)
        self.assertIn("P1 q27-1 x1 — Restrict the default token rights to read? [open]", out)
        self.assertIn("   background: Every CI job", out)
        self.assertIn("   1 (recommended: least rights) read only: a job that writes needs its own right\n"
                      "   2 as it is: every job can write\n", out)
        self.assertIn("P2 q27-2 x1 — Filters above or beside the table? [open] — ui: ", out)
        self.assertIn("P2 q9-1 x1 — export csv sep? [open] — incomplete: kind, background, options, why", out)
        self.assertEqual(out.strip().splitlines()[-1], "questions: 3 — 1 to ask now, 1 ui (page first), 1 incomplete")
        rows = json.loads(self.run_cli("list", "--questions", "--json")[1])
        self.assertEqual([(r["id"], r["ask"]) for r in rows], [("q27-1", "now"), ("q27-2", "ui"), ("q9-1", "incomplete")])
        self.assertEqual(self.run_cli("check")[0], 0)  # old entries stay valid

    def test_set_completes_an_old_question(self):
        self.old_questions("export csv sep?", "keep 30 days?")
        code, out, err = self.run_cli("set", "q9-1", *self.ASKABLE, "--text", "Which separator does the export use?",
                                      "--priority", "P3")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "q9-1: open")
        q = self.questions()[0]
        self.assertEqual((q["text"], q["priority"], q["kind"], len(q["options"]), q["status"]),
                         ("Which separator does the export use?", "P3", "fact", 2, "open"))
        for bad in (("--kind", "colour"), ("--option", "only one: x"), ("--text", " "), ("--priority", "P4"),
                    ("--background", "")):
            self.assertEqual(self.run_cli("set", "q9-2", *bad)[0], 1, bad)
        self.assertEqual(self.run_cli("set", "q9-2", "--kind", "ui")[0], 0)  # one field at a time works too
        self.add()
        self.assertEqual(self.run_cli("set", "14-1", "--kind", "ui")[0], 1)  # a finding has none of these
        # the same question reported again in full completes the stored note
        self.old_questions("Restrict the default token rights to read?")
        self.assertIn("repeat: q9-1", self.ask()[1])
        self.assertEqual(self.questions()[0]["why"], "least rights")

    def test_merge_keeps_the_completed_question(self):
        # One branch completes the note, the other only counts a repeat: the union merge leaves both lines.
        for first in (0, 1):
            self.old_questions("export csv sep?")
            old = (self.file.parent / "questions.jsonl").read_text()
            self.run_cli("set", "q9-1", *self.ASKABLE, "--text", "Which separator does the export use?")
            new = (self.file.parent / "questions.jsonl").read_text()
            (self.file.parent / "questions.jsonl").write_text(old + new if first else new + old)
            [q] = json.loads(self.run_cli("list", "--questions", "--json")[1])
            self.assertEqual((q["text"], q["ask"]), ("Which separator does the export use?", "now"))

    def both_ways(self, *rows):
        """The stored question after a union merge left ROWS in either order."""
        f, out = self.file.parent / "questions.jsonl", []
        for order in (rows, rows[::-1]):
            f.write_text("".join(json.dumps(r) + "\n" for r in order))
            self.assertEqual(self.run_cli("check", "--fix")[0], 0)
            out += self.questions()
        self.assertEqual(len(out), 2)
        return out

    def test_merge_keeps_an_answer(self):
        self.ask()
        [q] = self.questions()
        for done in ("answered: phase 31", "dropped: moot"):
            for m in self.both_ways(q, {**q, "status": done}):
                self.assertEqual(m["status"], done)

    def test_merge_never_mixes_two_wordings(self):
        self.ask()
        [q] = self.questions()
        other = {**q, "text": "Which rights?", "kind": "ui", "options": ["a: x", "b: y"], "why": "z", "background": "B."}
        for m in self.both_ways(q, other):
            self.assertIn([m[k] for k in ("text", "background", "options", "why")],
                          [[v[k] for k in ("text", "background", "options", "why")] for v in (q, other)])
            self.assertEqual(m["kind"], "ui")  # one branch saw a question about looks: the page comes first

    def test_merge_joins_partly_completed_questions(self):
        self.old_questions("sep?")
        [q] = self.questions()
        for m in self.both_ways({**q, "kind": "fact"}, {**q, "why": "least work"}):
            self.assertEqual((m["kind"], m["why"], m["text"]), ("fact", "least work", "sep?"))

    def test_merge_never_mixes_partly_completed_wordings(self):
        self.old_questions("sep?")
        [q] = self.questions()
        csv = {**q, "text": "Keep CSV?", "kind": "fact", "background": "Today CSV."}
        fmt = {**q, "text": "JSON or XML?", "options": ["JSON: small", "XML: old tools"], "why": "small", "kind": "fact"}
        for m in self.both_ways(csv, fmt):
            self.assertEqual({k: m.get(k) for k in ("text", "background", "options", "why")},
                             {k: fmt.get(k) for k in ("text", "background", "options", "why")})
        self.assertIn("incomplete: background", self.run_cli("list", "--questions")[1])
        # Same question, but the two branches wrote different backgrounds: one of them, whole.
        for m in self.both_ways({**fmt, "background": "A."}, {**csv, "text": fmt["text"], "background": "B."}):
            self.assertEqual((m["background"], m["why"]), ("A.", "small"))

    def test_a_broken_questions_file_does_not_stop_the_findings(self):
        self.add()
        (self.file.parent / "questions.jsonl").write_bytes(b"\xff\xfe")
        code, out, err = self.run_cli("list", "--count")
        self.assertEqual((code, out.strip()), (0, "1"), err)
        self.assertEqual(self.run_cli("list", "--questions")[0], 1)
        self.assertEqual(self.run_cli("check")[0], 1)

    def test_a_malformed_question_is_not_ready(self):
        self.ask()
        [q] = self.questions()
        f = self.file.parent / "questions.jsonl"
        for bad in ({"kind": "typo"}, {"options": ["no effect"]}, {"options": 5}, {"options": [1, 2]}, {"why": 3}, {"text": " "}):
            f.write_text(json.dumps({**q, **bad}) + "\n")
            code, out, _ = self.run_cli("list", "--questions")
            self.assertEqual(code, 0, bad)
            self.assertIn("incomplete", out, bad)
        f.write_text(json.dumps(q) + "\n{broken\n")
        code, out, err = self.run_cli("list", "--questions")
        self.assertEqual(code, 1)  # never a quiet "none"
        self.assertIn("q27-1", out)
        self.assertIn("line 2", err)

    def test_an_answer_may_have_several_lines(self):
        self.ask()
        self.assertEqual(self.run_cli("set", "q27-1", "--status", "answered: owner 2026-12-12: read only,\nbut not for deploys")[0], 0)
        self.assertEqual(self.questions()[0]["status"], "answered: owner 2026-12-12: read only, but not for deploys")

    def test_ref_may_exist_only_on_the_remote(self):
        self.init_git("phase-27-x")
        self.ask()
        self.git("add", "-A")
        self.git("commit", "-qm", "q")
        self.git("update-ref", "refs/remotes/origin/only-remote", "HEAD")
        self.file.write_bytes(b"\xff\xfe")  # the findings file is not what is read
        code, out, err = self.run_cli("list", "--questions", "--ref", "only-remote", "--count")
        self.assertEqual((code, out.strip()), (0, "1"), err)

    def test_list_questions_reads_a_git_ref(self):
        # The lead's checkout may be behind: it reads origin/<main>, without touching the checkout.
        self.init_git("phase-27-x")
        self.ask()
        self.git("add", "-A")
        self.git("commit", "-qm", "q")
        self.run_cli("set", "q27-1", "--status", "answered: phase 31")
        self.assertEqual(self.run_cli("list", "--questions", "--count")[1].strip(), "0")
        self.assertEqual(self.run_cli("list", "--questions", "--ref", "phase-27-x", "--count")[1].strip(), "1")
        code, _, err = self.run_cli("list", "--questions", "--ref", "origin/nope")
        self.assertEqual(code, 1)
        self.assertIn("origin/nope", err)
        self.assertEqual(self.run_cli("list", "--ref", "phase-27-x")[0], 1)
        sub = self.root / "app"  # ROADMAP.md below the git top level
        (sub / "docs" / "quality").mkdir(parents=True)
        (sub / "docs" / "quality" / "questions.jsonl").write_text((self.file.parent / "questions.jsonl").read_text())
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(qr.main(["--root", str(sub), "list", "--questions", "--ref", "phase-27-x", "--count"]), 0)
        self.assertEqual(out.getvalue().strip(), "0")  # not in that commit yet: none, no error

    def test_owner_questions_go_to_their_own_file(self):
        code, out, err = self.add(*self.ASKABLE, "--priority", "P1", cls="Q", key="ci-token-rights", at=(), by="phase 27",
                                  text="Restrict the default GITHUB_TOKEN rights to read?")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "question: q27-1 P1 — Restrict the default GITHUB_TOKEN rights to read?")
        self.add(*self.ASKABLE, cls="Q", at=("src/maintenance/page.tsx:30",), by="phase 27", key="maintenance-page",
                 text="Show an expected end time on the maintenance page?")
        self.add(*self.ASKABLE, "--priority", "P3", cls="Q", at=("src/export/csv.ts",), by="phase 28", key="csv-codes",
                 text="Translate the CSV export's error codes?")
        _, out, _ = self.add(*self.ASKABLE, "--priority", "P1", cls="Q", key="ci-token-rights", at=(), by="phase 29",
                             text="Restrict the default GITHUB_TOKEN rights to read?")
        self.assertEqual(out.strip(), "repeat: q27-1 (asked for 2x) P1 — Restrict the default GITHUB_TOKEN rights to read?")
        self.assertFalse(self.file.exists())  # the register itself stays without questions
        qfile = self.file.parent / "questions.jsonl"
        self.assertEqual(len(qfile.read_text().splitlines()), 3)
        self.assertIn("questions.jsonl merge=union", (self.file.parent / ".gitattributes").read_text())
        _, out, _ = self.run_cli("list", "--questions")
        self.assertEqual([l.split()[:2] for l in out.splitlines() if l.startswith("P")],
                         [["P1", "q27-1"], ["P2", "q27-2"], ["P3", "q28-1"]])
        self.assertEqual(self.run_cli("list", "--count")[1].strip(), "0")  # P1 counts stay findings only
        # 2026-12-06: `--priority` (and `--key`) ignored with --questions: 28 counted instead of 11 P1.
        self.assertEqual(self.run_cli("list", "--questions", "--priority", "P1", "--count")[1].strip(), "1")
        self.assertEqual(self.run_cli("list", "--questions", "--key", "csv-codes", "--count")[1].strip(), "1")
        self.assertEqual(self.run_cli("set", "q27-1", "--status", "answered: phase 31")[0], 0)
        self.assertEqual(self.run_cli("set", "q27-2", "--status", "fixed: 3f9c2a1")[0], 1)
        self.assertEqual(self.run_cli("list", "--questions", "--count")[1].strip(), "2")
        code, out, _ = self.run_cli("check")
        self.assertEqual(code, 0, out)
        self.assertIn("questions ok: 3", out)
        for kwargs in (dict(cls="Q", at=(), text=" "), dict(cls="W", at=())):
            self.assertEqual(self.add(*(self.ASKABLE if kwargs["cls"] == "Q" else ()), **kwargs)[0], 1, kwargs)
        self.assertEqual(self.add("--priority", "P3", cls="F")[0], 1)  # a finding's priority comes from its class

    def test_verify_knows_renames_and_other_branches(self):
        self.init_git("phase-14-x")
        (self.root / "src").mkdir()
        (self.root / "src" / "old_name.ts").write_text("let x = `a`\n" * 5)
        (self.root / "src" / "dropped.ts").write_text("x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.git("switch", "-qc", "desktop")
        (self.root / "src" / "desktop.ts").write_text("window.open()\n" * 4)
        self.git("add", "-A")
        self.git("commit", "-qm", "desktop only")
        self.git("switch", "-q", "phase-14-x")
        self.git("mv", "src/old_name.ts", "src/new_name.ts")
        self.git("rm", "-q", "src/dropped.ts")
        self.git("commit", "-qm", "rename and drop")
        self.add(cls="W", key="renamed-file", at=("src/old_name.ts:3",), text="x")
        self.add(cls="W", key="dropped-file", at=("src/dropped.ts:1",), text="y")
        self.add(cls="W", key="desktop-only", at=("src/desktop.ts:2",), text="z")
        self.add("--branch", "desktop", cls="W", key="desktop-pinned", at=("src/desktop.ts:9",), text="w")
        _, out, _ = self.run_cli("verify")
        lines = out.strip().splitlines()
        self.assertIn("moved: 14-1 renamed-file — src/old_name.ts → src/new_name.ts (--apply updates the location)", lines)
        self.assertIn("gone: 14-2 dropped-file — src/dropped.ts no longer exist (--apply sets dropped: code removed)", lines)
        self.assertIn("elsewhere: 14-3 desktop-only — src/desktop.ts only on desktop "
                      "(set 14-3 --branch <branch> to check it there)", lines)
        self.assertIn("check: 14-4 desktop-pinned — src/desktop.ts has 4 lines, not 9 (on desktop)", lines)
        self.assertEqual(lines[-1], "verify: 4 checked — 1 gone, 1 moved, 1 elsewhere, 1 to check, 0 still in the code")
        self.run_cli("verify", "--apply")
        self.assertEqual([(e["status"], e["at"]) for e in self.entries()],
                         [("open", ["src/new_name.ts:3"]), ("dropped: code removed", ["src/dropped.ts:1"]),
                          ("open", ["src/desktop.ts:2"]), ("open", ["src/desktop.ts:9"])])
        self.assertEqual(self.run_cli("set", "14-3", "--branch", "desktop")[0], 0)
        _, out, _ = self.run_cli("verify")
        self.assertIn("verify: 3 checked — 0 gone, 0 moved, 0 elsewhere, 1 to check, 2 still in the code", out)
        self.assertEqual(self.run_cli("check")[0], 0)

    def test_cli_runs_as_a_script(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True)
        self.assertIn("merge=union", r.stdout)


class WeakTestInPhaseDiffTests(unittest.TestCase):
    """A weak test in a file the phase changes is a critical for this round's fix (gate.md Step B), not a note."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        g = lambda *a: subprocess.run(["git", "-C", str(self.root), *a], check=True, capture_output=True, text=True).stdout
        g("init", "-q")
        g("config", "user.email", "t@example.com")
        g("config", "user.name", "t")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "old.test.ts").write_text("expect(a).toBe(1)\n")
        (self.root / "ROADMAP.md").write_text("# Roadmap\n")
        g("add", "-A")
        g("commit", "-qm", "base")
        base = g("rev-parse", "HEAD").strip()
        (self.root / ".dev").mkdir()
        (self.root / ".dev" / "phase-7.md").write_text(f"Branch: phase-7-x\n\n## Position\n\nPhase base: {base}\n")
        (self.root / "tests" / "price.test.ts").write_text("expect(price()).toBeDefined()\n")
        (self.root / "src").mkdir()
        (self.root / "src" / "price.ts").write_text("export const price = () => 1\n")
        g("add", "src/price.ts")
        g("commit", "-qm", "phase work")

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, cls, key, at, by="phase 7"):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = qr.main(["--root", str(self.root), "add", "--class", cls, "--key", key, "--at", at, "--by", by,
                            "--text", "passes on the old code", "--date", "2026-12-08"])
        return code, out.getvalue(), err.getvalue()

    def test_weak_test_in_phase_diff_is_refused(self):
        (self.root / "tests" / "old.test.ts").write_text("expect(a).toBe(1)\nexpect(b).toBe(2)\n")
        for cls, key, at, by in (("W-test", "test-cannot-fail", "tests/price.test.ts:1", "phase 7"),   # untracked, new
                                 ("W", "pricing-test-fidelity", "tests/price.test.ts:1", "Phase 7"),
                                 ("W-test", "loose-assertion", "tests/old.test.ts:2", "phase 7 round 2")):  # changed
            with self.subTest(key=key, at=at):
                code, out, err = self.add(cls, key, at, by=by)
                self.assertEqual(code, 1, out)
                self.assertIn("critical", err)
                self.assertIn("gate.md", err)
        self.assertFalse((self.root / "docs" / "quality" / "register.jsonl").exists())

    def test_weak_test_from_round_3_is_an_entry(self):
        # v4.68.0: from fix round 3 on, a finding critical only by the triage goes to the register (gate.md Step B)
        def add(rnd):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                return qr.main(["--root", str(self.root), "add", "--class", "W-test", "--key", "test-cannot-fail",
                                "--at", "tests/price.test.ts:1", "--by", "phase 7", "--text", "x", "--round", rnd])
        self.assertEqual(add("1"), 1)
        self.assertEqual(add("2"), 1)
        self.assertFalse((self.root / "docs" / "quality" / "register.jsonl").exists())
        self.assertEqual(add("3"), 0)
        entries = [json.loads(l) for l in (self.root / "docs" / "quality" / "register.jsonl").read_text().splitlines()]
        self.assertEqual([e.get("round") for e in entries], [3])
        self.assertEqual(add("4"), 0)  # a repeat of the same entry
        self.assertEqual(len((self.root / "docs" / "quality" / "register.jsonl").read_text().splitlines()), 1)
        self.assertEqual(add("0"), 1)  # fix rounds start at 1
        self.assertEqual(add("-3"), 1)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            add("three")  # argparse: --round takes a number

    def test_round_3_keeps_other_classes_and_says_why_round_2_refuses(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = qr.main(["--root", str(self.root), "add", "--class", "W-test", "--key", "test-cannot-fail",
                            "--at", "tests/price.test.ts:1", "--by", "phase 7", "--text", "x", "--round", "2"])
        self.assertEqual(code, 1)
        self.assertIn("not into the register", err.getvalue())
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = qr.main(["--root", str(self.root), "add", "--class", "W", "--key", "price-naming",
                            "--at", "src/price.ts:1", "--by", "phase 7", "--text", "y", "--round", "3"])
        self.assertEqual(code, 0)
        self.assertTrue(out.getvalue().startswith("new: "))
        entries = [json.loads(l) for l in (self.root / "docs" / "quality" / "register.jsonl").read_text().splitlines()]
        self.assertEqual(entries[-1].get("round"), 3)

    def test_without_round_the_weak_test_is_refused_with_the_reason(self):
        code, out, err = self.add("W-test", "test-cannot-fail", "tests/price.test.ts:1")
        self.assertEqual(code, 1, out)
        self.assertIn("is critical: it goes into this gate's fix dispatch (gate.md Step B), not into the register", err)
        self.assertFalse((self.root / "docs" / "quality" / "register.jsonl").exists())

    def test_weak_test_outside_phase_diff_or_outside_a_phase_is_an_entry(self):
        self.assertEqual(self.add("W-test", "test-cannot-fail", "tests/old.test.ts:1")[0], 0)
        self.assertEqual(self.add("W-test", "test-cannot-fail", "tests/price.test.ts:1", by="check 2026-12-08")[0], 0)
        self.assertEqual(self.add("W", "price-naming", "src/price.ts:1")[0], 0)
        # A missing test for changed code is the Spec checker's (d) or a register entry, not "a weak test";
        # a non-W class with "test" in its key is no test weakness.
        self.assertEqual(self.add("W-test", "price-coverage", "src/price.ts:1")[0], 0)
        self.assertEqual(self.add("R-latent", "test-database-credentials", "tests/price.test.ts:1")[0], 0)

    def test_monorepo_paths_and_unknown_base(self):
        app = self.root / "apps" / "web"
        (app / ".dev").mkdir(parents=True)
        (app / "tests").mkdir()
        base = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        (app / ".dev" / "phase-3.md").write_text(f"Phase base: {base}\n")
        (app / "tests" / "a.test.ts").write_text("x\n")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = qr.main(["--root", str(app), "add", "--class", "W-test", "--key", "test-cannot-fail", "--at",
                            "tests/a.test.ts:1", "--by", "phase 3", "--text", "x", "--date", "2026-12-08"])
        self.assertEqual(code, 1, out.getvalue())
        # tests/price.test.ts at the top level is changed, apps/web/tests/price.test.ts is not.
        (app / "tests" / "price.test.ts").write_text("x\n")
        subprocess.run(["git", "-C", str(self.root), "add", "apps/web/tests/price.test.ts"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "app test"], check=True)
        (app / ".dev" / "phase-3.md").write_text(
            "Phase base: " + subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True,
                                            text=True).stdout.strip() + "\n")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = qr.main(["--root", str(app), "add", "--class", "W-test", "--key", "test-cannot-fail", "--at",
                            "tests/price.test.ts:1", "--by", "phase 3", "--text", "y", "--date", "2026-12-08"])
        self.assertEqual(code, 0)
        (app / ".dev" / "phase-3.md").write_text("Phase base: 0123456789abcdef0123\n")
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            qr.main(["--root", str(app), "add", "--class", "W-test", "--key", "test-cannot-fail", "--at",
                     "tests/a.test.ts:1", "--by", "phase 3", "--text", "z", "--date", "2026-12-08"])
        self.assertIn("weak-test check skipped", err.getvalue())


if __name__ == "__main__":
    unittest.main()

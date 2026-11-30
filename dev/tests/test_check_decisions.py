import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("cd", Path(__file__).parent.parent / "scripts" / "check-decisions.py")
cd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cd)

SPEC = """## Decisions from the interview
- **D-01:** Admins read and export after the end.
- **D-02:** A second organization never restarts a test period.
- D-03: Only the server sets plan and test start.
- **D-04 [delegated]:** Internal error code name.
- **D-05 [later]:** CSV import of old records.
"""


class CheckDecisionsTests(unittest.TestCase):
    # Owner 30.11.2026 (P4): the plan cites every non-delegated, non-later interview decision.
    def test_missing_ids_are_listed_and_tags_are_skipped(self):
        miss = cd.missing(SPEC, "Task 1 (D-01, D-03): read guard.")
        self.assertEqual(list(miss), ["D-02"])
        self.assertEqual(cd.missing(SPEC, "D-01 D-02 D-03"), {})

    def test_exit_codes_and_plan_dirs(self):
        with tempfile.TemporaryDirectory() as t:
            s = Path(t, "spec.md"); s.write_text(SPEC)
            d = Path(t, "plan"); d.mkdir(); (d / "t1.md").write_text("covers D-01 and D-02")
            self.assertEqual(cd.main(["x", str(s), str(d)]), 1)
            (d / "t2.md").write_text("covers D-03")
            self.assertEqual(cd.main(["x", str(s), str(d)]), 0)
            empty = Path(t, "empty.md"); empty.write_text("no ids")
            self.assertEqual(cd.main(["x", str(empty), str(d)]), 2)


if __name__ == "__main__":
    unittest.main()

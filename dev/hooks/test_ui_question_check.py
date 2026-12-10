# dev/hooks/test_ui_question_check.py
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui-question-check.py")

# Real-world shapes (reworded): the 2026-12-10 incident asked where a photo strip goes, with ASCII previews.
ASCII_VIEWER = """+----------------------------+
|        Live video          |
+----------------------------+
| [P1][P2][P3][P4]  Photos   |
+----------------------------+
| Type an instruction... [>] |
+----------------------------+"""
ASCII_SIDEBAR = """+--------------------+------+
|                    | [P1] |
|    Live video      | [P2] |
+--------------------+------+
| Type an instruction... [>] |
+----------------------------+"""
BOX_CARDS = """┌ Profile ────────────┐ ┌ Address ────────────┐
│ Name   Email  Phone  │ │ Street  City  Zip    │
│ [____] [____] [____] │ │ [____]  [___] [___]  │
└─────────────────────┘ └─────────────────────┘
[Calculate] [Reset]"""
NAV_RULE_ONLY = """  Catalog     v
  │   Shoes
  │  [Jackets]
  │   Bags"""
TAB_ROW = """Jane Example

Overview  Master data  Contract  Working hours  Time account
                       ─────────────
[ Tab content ]"""
STATUS_PANEL = """Agents · shop                     06:42
3 running · 1 waits for you

> T-3 Rate limits          ████░░ 2/3
  ✓ T-12 Duplicate headers    merged
CI ██████░░ 6/8 · 3 merged today"""
DROPDOWN_WIDGETS = """Screen width
[ 122 cm · 55in diagonal  v ]

  [TV] 122 cm
       55in diagonal
  [TV] 128 cm"""
CODE_FENCED = """```python
def save(order):
    if not order.items:
        raise ValueError("empty")
    db.add(order)  # | --- |
```"""
CODE_SHELL = """# backup (done)
gh api .../rulesets/123 > ruleset-before.json

# 1. set the ruleset
gh api -X PUT repos/org/app/rulesets/123 --input ruleset-put.json
#   allowed_merge_methods: ["squash"]
node scripts/check-ruleset.mjs   # expected: no difference"""
CODE_TS = """const strip = photos.map((p) => p.thumb);
if (strip.length > 4) {
  layout = 'grid';
}"""
EMAIL = """Hello Sam,

since 17.11. your export endpoint answers with HTTP 502,
from prod and from dev. Could you take a look?

Best regards"""
MD_TABLE = """| Option | Cost | Risk |
|--------|------|------|
| A      | low  | high |
| B      | high | low  |"""
DIR_TREE = """src/
├── viewer/
│   ├── PhotoStrip.tsx
│   └── Viewer.tsx
└── api/
    └── photos.ts"""
PLAN = """Milestone 25: follow-ups

Phase 92  Price data integrity
  - price field shows a wrong value after two saves
Phase 93  Accessibility & layout
  - 3 places: a message shifts the layout"""
BARE_FENCE_MOCKUP = "```\n" + ASCII_VIEWER + "\n```"
# Text that is not a screen (review 2026-12-10): brackets, rules and tree glyphs without a drawn screen.
NOT_SCREENS = {
    "toml": '[server]\nport = 80\n[db]\nhost = "x"\n[cache]\nttl = 5',
    "log": "[INFO] started\n[WARN] slow query\n[ERROR] failed to connect",
    "pytest": "tests/test_a.py ....  [ 33%]\ntests/test_b.py ....  [ 66%]\ntests/test_c.py ....  [100%]",
    "short table": "| a | b |\n|--|--|\n| 1 | 2 |",
    "aligned table": "| a | b |\n|:--|--:|\n| c | d |",
    "mail with rules": "Subject: Export 502\n────────────\nHi Sam,\nthe export fails since Monday.\n────────────\nBest",
    "short tree": "├─ a.ts\n├─ b.ts\n└─ c.ts",
    "npm ls": "app@1.0.0\n├─┬ react@19.0.0\n│ └── scheduler@0.25.0\n│\n└── zod@4.1.0",
    "yaml lists": "jobs:\n  test:\n    runs-on: [self-hosted, linux]\n    needs: [build, lint]\n    steps: [checkout, test]",
    "python lists": "names = [alice, bob]\nroles = [admin, viewer]\nteams = [core, web]",
    "shell tests": "[ -f a ] && echo a\n[ -f b ] && echo b\n[ -d c ] || mkdir c",
}


def opt(label, preview=None, description="d"):
    o = {"label": label, "description": description}
    if preview is not None:
        o["preview"] = preview
    return o


def ask(question, options, header="Choice"):
    return {"questions": [{"question": question, "header": header, "multiSelect": False, "options": options}]}


class UiQuestionCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "state")
        self.project = os.path.join(self.tmp.name, "project")
        os.makedirs(os.path.join(self.project, ".git"))
        open(os.path.join(self.project, "ROADMAP.md"), "w").write("# Roadmap\n")
        self.plain = os.path.join(self.tmp.name, "plain")
        os.makedirs(os.path.join(self.plain, ".git"))
        self.transcript = os.path.join(self.tmp.name, "t.jsonl")
        open(self.transcript, "w").write("")

    def run_hook(self, tool_input, cwd=None, tool="AskUserQuestion", session="s1", raw=None):
        payload = raw if raw is not None else json.dumps({
            "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
            "cwd": cwd or self.project, "session_id": session, "transcript_path": self.transcript})
        env = dict(os.environ, DEV_UI_QUESTION_STATE=self.state)
        p = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True, text=True,
                           cwd=self.tmp.name, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else None

    def reason(self, out):
        self.assertIsNotNone(out, "expected a deny")
        spec = out["hookSpecificOutput"]
        self.assertEqual(spec["hookEventName"], "PreToolUse")
        self.assertEqual(spec["permissionDecision"], "deny")
        return spec["permissionDecisionReason"]

    def assertSketchDenied(self, tool_input, **kw):
        r = self.reason(self.run_hook(tool_input, **kw))
        self.assertIn("Visual Companion", r)
        self.assertIn("runtime.md", r)
        self.assertIn("ask in chat which one", r)
        self.assertNotIn("repeat this exact call", r)
        return r

    def assertPasses(self, tool_input, **kw):
        self.assertIsNone(self.run_hook(tool_input, **kw))

    # --- sketches in a /dev project: always denied ---------------------------------------------------
    def test_incident_ascii_layout_previews_are_denied(self):
        q = ask("Photo strip in the viewer: the instruction field covers the thumbnails. Where should the strip go?",
                [opt("Above the instruction field (Recommended)", ASCII_VIEWER), opt("Sidebar right", ASCII_SIDEBAR)])
        r = self.assertSketchDenied(q)
        self.assertIn("Do not just drop the previews", r)

    def test_sketch_denied_even_if_the_question_names_the_companion(self):
        q = ask("Which of the four variants? The pictures are in the Visual Companion http://x.test/p",
                [opt("A (Recommended)", BOX_CARDS), opt("B", "plain")])
        self.assertSketchDenied(q)

    def test_box_drawing_mockups_are_denied(self):
        for preview in (BOX_CARDS, NAV_RULE_ONLY, TAB_ROW, STATUS_PANEL, BARE_FENCE_MOCKUP):
            with self.subTest(preview=preview[:30]):
                self.assertSketchDenied(ask("Which one should I build?", [opt("A", preview), opt("B")]))

    def test_sketch_in_a_neutral_question_is_denied(self):
        # The preview alone decides; the question text need not say "layout".
        self.assertSketchDenied(ask("Which one do you prefer?", [opt("One", ASCII_VIEWER), opt("Two")]))

    # --- code, text and plain questions pass ---------------------------------------------------------
    def test_code_snippet_previews_pass(self):
        for preview in (CODE_FENCED, CODE_SHELL, CODE_TS):
            with self.subTest(preview=preview[:30]):
                self.assertPasses(ask("Which implementation should the fix use?",
                                      [opt("This one (Recommended)", preview), opt("Other", "x = 1")]))

    def test_text_previews_pass(self):
        for preview in (EMAIL, MD_TABLE, DIR_TREE, PLAN):
            with self.subTest(preview=preview[:30]):
                self.assertPasses(ask("Do you approve this?", [opt("Yes (Recommended)", preview), opt("No")]))

    def test_text_that_is_not_a_screen_passes(self):
        for name, preview in NOT_SCREENS.items():
            with self.subTest(preview=name):
                self.assertPasses(ask("Which one?", [opt("This (Recommended)", preview), opt("Other")]))

    def test_bracket_widgets_alone_are_denied_once(self):
        # Brackets alone are a weak signal ([TV] rows of a dropdown, but also an option list or log lines).
        for i, preview in enumerate((DROPDOWN_WIDGETS, "[A] Keep as is\n[B] Drop it\n[C] Merge both")):
            with self.subTest(preview=preview[:20]):
                q = ask("Which one should I build?", [opt("A", preview), opt("B")])
                r = self.reason(self.run_hook(q, session=f"w{i}"))
                self.assertIn("Visual Companion", r)
                self.assertIn("fenced block with its language", r)
                self.assertIn("repeat this exact call", r)
                self.assertIsNone(self.run_hook(q, session=f"w{i}"))

    def test_large_preview_passes_quickly(self):
        import time
        for preview in (" \n" * 40000, "|" + "-- |" * 20000, "+" + "-" * 30000 + "x", "f(" + "x" * 30000):
            t = time.monotonic()
            self.assertPasses(ask("Which one?", [opt("A", preview), opt("B")]))
            self.assertLess(time.monotonic() - t, 3)

    def test_plain_option_question_passes(self):
        self.assertPasses(ask("Which database for the audit log?",
                              [opt("Postgres (Recommended)"), opt("SQLite"), opt("You decide")]))

    def test_small_label_question_passes(self):
        # Small things stay in chat: a wording or a yes/no on one detail.
        self.assertPasses(ask("Button text on the order form: 'Save' or 'Store'?",
                              [opt("Save (Recommended)"), opt("Store")]))
        self.assertPasses(ask("Keep the confirmation toast after saving?", [opt("Yes (Recommended)"), opt("No")]))

    # --- layout wording without a sketch: denied once, the identical retry passes ---------------------
    def test_layout_wording_denied_once_then_passes(self):
        q = ask("Where should the photo strip go in the viewer?",
                [opt("Above the instruction field (Recommended)"), opt("Sidebar right"), opt("Collapsible on top")])
        r = self.reason(self.run_hook(q))
        self.assertIn("Visual Companion", r)
        self.assertIn("repeat this exact call", r)
        self.assertIsNone(self.run_hook(q))
        # another session asks again
        self.assertIsNotNone(self.run_hook(q, session="s2"))

    def test_wording_cost_is_one_retry(self):
        # Words over-match ("database layout", "Left branch / Right branch"); the cost is one identical retry.
        for i, q in enumerate((ask("Which database layout for the audit log?", [opt("One table"), opt("Two")]),
                               ask("Which branch first?", [opt("Left branch"), opt("Right branch")]))):
            with self.subTest(i=i):
                self.reason(self.run_hook(q, session=f"c{i}"))
                self.assertIsNone(self.run_hook(q, session=f"c{i}"))

    def test_without_session_id_the_transcript_keys_the_retry(self):
        q = ask("Where should the photo strip go in the viewer?", [opt("A"), opt("B")])
        self.reason(self.run_hook(q, session=None))
        self.assertIsNone(self.run_hook(q, session=None))

    def test_german_layout_wording_and_position_options(self):
        self.reason(self.run_hook(ask("Wohin soll der Fotostreifen im Viewer?",
                                      [opt("Über dem Anweisungsfeld (Empfohlen)"), opt("Seitenleiste rechts")])))
        self.reason(self.run_hook(ask("How should the graphics sit in the three boxes?",
                                      [opt("Illustration on top (Recommended)"), opt("Illustration right of the text")]),
                                  session="s3"))

    def test_layout_question_with_companion_url_passes(self):
        self.assertPasses(ask("Which placement do you pick? The page: https://host.test:5123/ (click to compare)",
                              [opt("A: above the field (Recommended)"), opt("B: sidebar"), opt("C: collapsible")]))
        self.assertPasses(ask("Which layout? Shown in the Visual Companion.", [opt("A (Recommended)"), opt("B")]))

    # --- scope ---------------------------------------------------------------------------------------
    def test_outside_a_dev_project_passes(self):
        q = ask("Where should the strip go?", [opt("A", ASCII_VIEWER), opt("B", ASCII_SIDEBAR)])
        self.assertPasses(q, cwd=self.plain)

    def test_lead_chat_without_roadmap_counts_after_a_dev_run(self):
        # The lead's cwd is its own agent folder; /dev was loaded in the session (Skill call or skill base dir).
        q = ask("Where should the strip go?", [opt("A", ASCII_VIEWER), opt("B", ASCII_SIDEBAR)])
        for line in ('{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Skill",'
                     '"input":{"skill":"agents:dev","args":"status"}}]}}',
                     '{"type":"user","isMeta":true,"message":{"content":[{"type":"text","text":'
                     '"Base directory for this skill: /x/skills/dev\\n\\n# dev"}]}}',
                     '{"type":"user","message":{"content":"<command-name>/dev</command-name>"}}'):
            with self.subTest(line=line[:60]):
                open(self.transcript, "w").write(line + "\n")
                self.assertSketchDenied(q, cwd=self.plain)

    def test_other_skills_do_not_count_as_dev(self):
        open(self.transcript, "w").write(
            '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Skill",'
            '"input":{"skill":"dev-updates"}}]}}\n'
            '{"type":"user","isMeta":true,"message":{"content":[{"type":"text","text":'
            '"Base directory for this skill: /x/skills/dev-updates\\n"}]}}\n')
        self.assertPasses(ask("Where?", [opt("A", ASCII_VIEWER), opt("B")]), cwd=self.plain)

    def test_other_tools_and_bad_input_pass(self):
        self.assertPasses({"description": "x", "prompt": ASCII_VIEWER}, tool="Agent")
        self.assertIsNone(self.run_hook(None, raw="not json"))
        self.assertIsNone(self.run_hook(None, raw=json.dumps({"tool_name": "AskUserQuestion", "tool_input": "x"})))
        self.assertPasses({"questions": "nope"})


if __name__ == "__main__":
    unittest.main()

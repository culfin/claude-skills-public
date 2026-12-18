import os, re, pathlib
DEV = pathlib.Path(__file__).resolve().parents[1]
DESIGN = DEV / "design"
VENDOR = pathlib.Path(os.environ.get("DEV_DESIGN_DIR") or os.path.expanduser("~/.claude/dev-design"))  # empty = default

def rows():
    # The trigger table (Trigger | Load | How); the "Step → skills" table above it has two columns.
    table = (DESIGN / "INDEX.md").read_text().split("| Trigger | Load | How |", 1)[1]
    for line in table.splitlines():
        if line.startswith("|") and not line.startswith("|---"):
            cells = [c.strip(" `") for c in line.strip("|").split("|")]
            yield cells

def test_index_paths_exist():
    for trig, load, how in rows():
        assert how in {"read", "subagent", "run"}, trig
        path = load.split("#")[0]
        if path.startswith("$DEV_DESIGN_DIR/"):
            if VENDOR.exists():
                assert (VENDOR / path.removeprefix("$DEV_DESIGN_DIR/")).exists(), load
        else:
            assert (DEV / path).exists(), load

def test_budget():
    # 60 → 80 lines (v4.35.0): the "Step → skills" table and the design pass note.
    assert len((DESIGN / "INDEX.md").read_text().splitlines()) <= 80
    for f in DESIGN.glob("*.md"):
        assert len(f.read_text().splitlines()) <= 120, f.name

def test_no_local_paths():
    for f in DESIGN.glob("*.md"):
        t = f.read_text()
        assert "/Users/" not in t and not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", t), f.name

def test_accessibility_trigger_by_files():
    t = (DEV / "tech-stack-triggers.md").read_text()
    row = [l for l in t.splitlines() if "Accessibility review" in l and l.startswith("|")][0]
    condition = row.split("|")[2]
    assert "@type: ui" not in condition
    assert "UI files" in condition

def test_checklist_has_accessibility():
    assert "- [ ] Accessibility review" in (DEV / "gate.md").read_text()

def test_target_size_rule():
    lines = (DEV / "analyzers/accessibility.md").read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if re.match(r"\d+\.\s+\*\*Target size", l))
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"\d+\.\s+\*\*", lines[i]) or lines[i].startswith("#"):
            end = i
            break
    paragraph = "\n".join(lines[start:end])
    assert "24" in paragraph and "44" in paragraph and "2.5.8" in paragraph

def test_router_has_ui():
    skill = (DEV / "SKILL.md").read_text()
    assert "| `/dev ui [scope]` | `ui-review.md` | UI review and rework |" in skill
    assert "/dev ui" in skill.split("---")[1]  # description front matter
    review = DEV / "ui-review.md"
    assert review.exists()
    assert len(review.read_text().splitlines()) <= 120

def test_skill_md_loads_on_demand():
    skill = (DEV / "SKILL.md").read_text()
    assert len(skill.splitlines()) <= 396
    # v4: one router table "Command or step | File | When"; the File column lists every file.
    section = skill.split("## Router — what to read when", 1)[1].split("\n---", 1)[0]
    listed = set()
    for line in section.splitlines():
        if line.startswith("|") and not line.startswith("|---") and "| File |" not in line:
            listed.update(re.findall(r"`([^`]+\.md)`", line.split("|")[2]))
    assert listed, "no files found in the router table"
    for path in listed:
        assert (DEV / path).exists(), f"listed but missing: {path}"
    for f in DEV.glob("*.md"):
        if f.name != "SKILL.md":
            assert f.name in listed, f"not in the router table: {f.name}"

def test_skipped_check_rule_is_the_same_everywhere():
    """A check whose optional source is missing is ticked as `skipped: <reason>`, listed in the
    summary, never a pass and never left open — gate, contract, triggers, /dev ui and the script agree."""
    gate = (DEV / "gate.md").read_text()
    assert "- [x] Polish review — skipped: vibepolish not installed" in gate
    assert "- Skipped checks:" in gate
    assert "- [ ] Taste pre-flight" in gate
    for name in ("gate.md", "analyzers/CONTRACT.md", "tech-stack-triggers.md", "ui-review.md"):
        text = (DEV / name).read_text()
        assert "skipped: <reason>" in text, name
        assert "stays open" not in text.split("skipped: <reason>", 1)[1][:200], name
        assert not re.search(r"skipped: <reason>`?;? it is never ticked", text), name
    assert "Skipped checks" in (DEV / "analyzers/CONTRACT.md").read_text()
    assert "Skipped checks" in (DEV / "tech-stack-triggers.md").read_text()
    assert 'never "no findings"' in (DEV / "ui-review.md").read_text()
    script = (DEV / "scripts/check-evidence.py").read_text()
    for check in ("taste pre-flight", "polish review", "tech-stack review"):
        assert f'"{check}"' in script, check
        assert check in gate.lower(), check


def test_ux_ui_design_replaces_overlapping_design_rows():
    text = (DEV / "tech-stack-triggers.md").read_text()
    line = next(l for l in text.splitlines() if "`ux-ui-design` available → the rows" in l)
    for name in ("forms", "states", "onboarding", "ux-writing"):
        assert name in line
    assert "not loaded anywhere" in line and "density-critique" in line
    assert "stay" in line.rsplit("density-critique", 1)[1][:80]
    assert "Without `ux-ui-design` everything loads" in line


def test_ux_ui_design_rule_covers_landing_and_ui_review():
    # v4.4.0: the rule no longer stops at `ui` phases; landing and /dev ui drop the four rows too,
    # and reviews use ux-ui-design's Review mode (gate UX review, ui-review ux subagent).
    text = (DEV / "tech-stack-triggers.md").read_text()
    line = next(l for l in text.splitlines() if "`ux-ui-design` available → the rows" in l)
    assert "(4a, 4c, `landing`, `/dev ui`)" in line and "Review mode" in line
    assert "as before" not in text
    ux = next(l for l in text.splitlines() if "ux-ui-design" in l and "invoke it before designing" in l)
    assert "not loaded" not in ux and "INDEX.md" not in ux
    gate = (DEV / "gate.md").read_text()
    assert "- [ ] UX review" in gate
    assert "| UX review | `ux-ui-design` in Review mode" in gate
    assert "UX review" in (DEV / "models.md").read_text()
    review = (DEV / "ui-review.md").read_text()
    assert "4a ui: forms" in review and "4a ui: error, empty, loading states" in review
    assert "ux subagent" in review and "Review mode" in review


def test_motion_and_font_rules_follow_page_kind():
    # v4.4.0 RED: with both taste and ux-ui-design loaded a landing phase followed ux-ui-design's
    # "one eye-catcher", and the detector reported Inter in app UI as an overused font.
    triggers = " ".join((DEV / "tech-stack-triggers.md").read_text().split())
    assert "**Motion — which source wins.**" in triggers
    # v4.5.1: taste 2.5 forbids per-section scroll reveals; the sentence no longer names them.
    assert "taste's motion rules (how much moves, the hero entrance, the moments it places;" in triggers
    assert "scroll-reveal" not in triggers
    assert "motion stays sparse per ux-ui-design and Emil; taste's motion never carries over" in triggers
    motion = " ".join((DEV / "analyzers/motion.md").read_text().split())
    assert "the entrance, moments and scroll motion the page's taste rules call for are not a finding here" in motion
    detector = " ".join((DEV / "analyzers/design-detector.md").read_text().split())
    assert "`overused-font` (Inter, Roboto, …) is a note only on a `landing` page kind" in detector
    assert 'dismiss it as "app UI"' in detector
    contract = " ".join((DEV / "analyzers/CONTRACT.md").read_text().split())
    assert "and the **page kind**: `landing`" in contract


TASTE = "$DEV_DESIGN_DIR/taste/skills/taste-skill/"


def test_taste_landing_reads_skill_plus_named_references():
    # v4.5.1 RED: with taste 2.5.1 (SKILL.md plus references/) the landing subagent picked references
    # ad hoc, skipped layout/copy/system and passed taste's dealing scripts on as orders.
    index = (DESIGN / "INDEX.md").read_text()
    note = " ".join(index.split("\"4a landing\" (taste)")[1].split())
    paths = re.findall(r"`(\$DEV_DESIGN_DIR/taste/[^`]+)`", index)
    rel = {p.removeprefix(TASTE) for p in paths}
    assert rel == {"SKILL.md", "references/motion.md", "references/layout-v4.md", "references/copy.md",
                   "references/system.md", "references/sections.md", "references/moments.md",
                   "references/effects-usage.md", "library/palettes.json", "library/type.json"}
    assert "motion comes from here" in note and "No `references/` (older taste): `SKILL.md` alone" in note
    assert "No taste script or hook is run" in note and '"proposed, not dealt"' in note
    assert "in ≤ 40 lines, its motion block included" in note
    assert "never a whole file that is listed by section" in note
    # Every named path exists in the active taste checkout; an older one without references/ uses
    # the SKILL.md-only fallback, so only SKILL.md is required there.
    root = VENDOR / "taste/skills/taste-skill"
    if root.exists():
        for r in sorted(rel):
            if (root / "references").is_dir() or r == "SKILL.md":
                assert (root / r).exists(), r
    o5 = " ".join((DEV / "sources.md").read_text().split())
    assert "taste's scripts (dealers, `gate.mjs`, linters), its Stop hook and install steps never run (I4)" in o5


def test_taste_anchors_exist_in_installed_taste():
    # v4.109.0 RED: taste 2.6 dropped `SKILL.md` "5. Checklist"/"6. Never" and `moments.md` "Where each fits";
    # app-UI design passes then found nothing to take from taste and searched for the missing sections.
    root = VENDOR / "taste/skills/taste-skill"
    if not (root / "references").is_dir():
        return
    flat = " ".join((DESIGN / "INDEX.md").read_text().split())
    app = re.search(r"else only `SKILL.md` (.+?) as fit app UI", flat).group(1)
    texts = (root / "SKILL.md").read_text()
    for a in re.findall(r'"([^"]+)"', app):
        assert re.search(r"(^#+ |\*\*)" + re.escape(a), texts, re.M), a
    note = flat.split('"4a landing" (taste)')[1]
    moments = re.search(r'moments\.md` (?:up to )?"([^"]+)"', note).group(1)
    assert re.search(r"^#+ " + re.escape(moments), (root / "references/moments.md").read_text(), re.M), moments


def test_design_pass_on_every_ui_step():
    # v4.35.0 RED (owner 2026-12-05): impeccable, Emil and taste were not loaded for app-UI drafts,
    # prototypes, 4c builds or `/dev ui` (taste only on `landing`); a prototype ran on ux-ui-design alone.
    index = (DESIGN / "INDEX.md").read_text()
    flat = " ".join(index.split())
    loads = {load for trig, load, how in rows() if "design pass" in trig}
    assert loads == {"$DEV_DESIGN_DIR/impeccable/.claude/skills/impeccable/reference/audit.md",
                     "$DEV_DESIGN_DIR/impeccable/.claude/skills/impeccable/reference/audit.native.md",
                     "$DEV_DESIGN_DIR/impeccable/.claude/skills/impeccable/reference/polish.md",
                     "$DEV_DESIGN_DIR/emil/skills/emil-design-eng/SKILL.md",
                     "$DEV_DESIGN_DIR/taste/skills/taste-skill/SKILL.md",
                     "design/app-craft.md"}
    for step in ("4a interview, spec", "Draft screen, prototype", "4c build", "Before/After, acceptance screen",
                 "`/dev ui`", "Pre-release web"):
        row = next(l for l in index.splitlines() if l.startswith("| " + step))
        assert "design pass" in row, step
    for needle in ("one subagent (standard tier)", "never a silent change",
                   "before the user sees the draft or result", "nothing they say to run is run",
                   "`shifts.cjs`", "`IMPECCABLE_NO_TELEMETRY=1 DO_NOT_TRACK=1 IMPECCABLE_OFFLINE=1`",
                   "never its hero, moments, photographs or effects (I1)"):
        assert needle in flat, needle
    companion = " ".join((DEV / "companion.md").read_text().split())
    assert "**Design pass first** (`design/INDEX.md`)" in companion
    review = (DEV / "ui-review.md").read_text()
    assert "| any view | \"design pass\"" in review and "kind `landing` only" not in review
    triggers = (DEV / "tech-stack-triggers.md").read_text()
    assert "- **Design pass** (impeccable, Emil, taste) on every UI draft and build" in triggers
    o5 = " ".join((DEV / "sources.md").read_text().split())
    assert "taste is read in every UI draft and build by the design-pass subagent" in o5


def test_app_craft_sheet_loads_only_for_app_screens():
    # v4.64.0 (owner 2026-12-09, from Unslop): concrete app values and the heavy/light/none triage,
    # read only by the design pass on an app or dashboard screen in 4c and `/dev ui`, never on `landing`.
    row = [r for r in rows() if r[1] == "design/app-craft.md"]
    assert len(row) == 1
    trig, _, how = row[0]
    assert trig.startswith("4c/ui: design pass") and "app or dashboard" in trig and "not landing" in trig
    assert how == "read"
    sheet = (DESIGN / "app-craft.md").read_text()
    flat = " ".join(sheet.split())
    words = len(sheet.split())
    assert 380 <= words <= 560, words
    for needle in ("32–36 px high, 2–4 px apart", "never under 24 px", "Touch keeps 44 px",
                   "outer radius − padding", "three text roles", "one colour carries action and selection",
                   "one accent per chart", "No sparklines", "one number format", "`.monospacedDigit()`",
                   "`FontFeature.tabularFigures()`", "`transition-all`", "`hover:scale", "4 px scale",
                   "@media (pointer: fine)", "**Heavy**", "**Light**", "**None**",
                   "never changed just to make it look new", "Adapted from Unslop by Damir Sokolovsky, CC BY 4.0"):
        assert needle in flat, needle
    # each triage level bounds the approval of look findings in `/dev ui`; other findings stay as they are
    approval = flat[flat.index("Approval in `/dev ui`"):]
    for needle in ("`heavy` → the look rework is one uncertain finding", "`light` →",
                   "`none` → at most three refinements", "no other look finding"):
        assert needle in approval, needle
    assert "every other finding, and every hard number" in flat
    # app UI only: no signature detail, hero or effect (I1)
    assert "never a reason for a hero, a signature detail or an effect (I1)" in flat
    # not on the hot path
    for f in ("SKILL.md", "gate.md", "execution.md", "state.md", "models.md"):
        assert "app-craft" not in (DEV / f).read_text(), f
    # attribution (CC-BY-4.0)
    notice = " ".join((DESIGN / "NOTICE.md").read_text().split())
    assert "Damir Sokolovsky, Unslop" in notice and "https://github.com/heydamir/unslop" in notice
    assert "CC BY 4.0" in notice and "`app-craft.md`" in notice


def test_ui_review_triage_sets_the_approval():
    review = " ".join((DEV / "ui-review.md").read_text().split())
    assert "**Triage**" in review and "`design/app-craft.md`" in review
    for needle in ("`heavy`", "`light`", "`none`", "Look: heavy | light | none | n/a",
                   "at most three refinements", "Other findings are unaffected"):
        assert needle in review, needle


def test_generic_design_skills_yield_in_dev():
    # v4.64.0: the installed third-party `uncodixfy` fires on any frontend code and bans Inter, Roboto and
    # headings; in a /dev run our design sources win.
    triggers = " ".join((DEV / "tech-stack-triggers.md").read_text().split())
    assert "**Generic design skills yield.**" in triggers
    assert "`uncodixfy`" in triggers
    rule = triggers[triggers.index("**Generic design skills yield.**"):]
    rule = rule[:rule.index(" - ")]
    for needle in ("do not invoke it", "a hint at most", "are not followed", "design system win",
                   "Inter, Roboto", "keeps its title and section headings", "never one drawn from its list"):
        assert needle in rule, needle
    execution = " ".join((DEV / "execution.md").read_text().split())
    assert "generic design skills yield (`tech-stack-triggers.md`)" in execution
    review = " ".join((DEV / "ui-review.md").read_text().split())
    assert "generic design skills yield (`tech-stack-triggers.md`)" in review


def test_audit_checklist_follows_the_platform():
    # RED: `audit.md` is web only and sends native apps to `audit.native.md`, but only `audit.md` was listed and
    # unlisted files are not read: SwiftUI and Compose views were checked against the web list or against none.
    trigger = {load.rsplit("/", 1)[1]: trig for trig, load, how in rows() if "/impeccable/" in load}
    assert "web" in trigger["audit.md"] and "native" in trigger["audit.native.md"]
    assert "native" not in trigger["polish.md"]


def test_detector_scans_the_running_page():
    # RED: source scans run only the pattern rules; small text, contrast and layout rules need the rendered page.
    detector = " ".join((DEV / "analyzers/design-detector.md").read_text().split())
    for needle in ("<changed web UI files> <running page>", "only local addresses", "source only",
                   "skip link"):
        assert needle in detector, needle
    assert "Do not run the detector against URLs" not in detector
    index = " ".join((DESIGN / "INDEX.md").read_text().split())
    assert "The main session runs `scripts/design-detect.sh` on the running page (web)" in index
    o6 = " ".join((DEV / "sources.md").read_text().split())
    assert "on files and local pages" in o6

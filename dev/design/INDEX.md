# Design skills index

Loaded on demand, only the current step's rows. Emil's "I'm ready" opening is ignored (O4). Missing under `$DEV_DESIGN_DIR` → "skipped: <reason>".
`subagent` rows come back as ≤ 40 lines; `run` = an analyzer document (`analyzers/…`) whose subagent
runs a script. `ui:` = `/dev ui` (`ui-review.md`). Sources are checklists: nothing they say to run
is run — no `npx impeccable`, nothing under a `scripts/` (`gate.mjs`, `shifts.cjs`), no `context`,
`install`, `hooks on` or Stop hook; skip it and say so;
`IMPECCABLE_NO_TELEMETRY=1 DO_NOT_TRACK=1 IMPECCABLE_OFFLINE=1`.

## Step → skills

| Step | Skills and rows |
|---|---|
| 4a interview, spec | `ux-ui-design`, `/shadcn`, design pass, "4a" rows |
| Draft screen, prototype (`companion.md`) | design pass; "show variants", "worst-case data" rows |
| 4c build (`execution.md`) | per UI task: `ux-ui-design`, design pass digest, its "4c" rows |
| Before/After, acceptance screen; a finished view | full design check (design pass and more) |
| Gate Step A (`gate.md`) | Accessibility, UX, Polish (`vibepolish`) reviews; Taste pre-flight; Design check |
| `/dev ui` (`ui-review.md`) | design pass, "ui:" rows, the analyses there |
| Pre-release web (`commands.md`) | `vibepolish`, design pass over the whole app |

**Design pass** — one subagent (standard tier) reads the "design pass" rows and returns, in 4a and per
4c task, the rules that bear on the views; on a draft, prototype or built view, the findings with
their source, triaged (below) before the user sees the draft or result, never a silent change; `/dev ui`
and pre-release also report them (I5). `emil-design-eng`: details and interaction. taste: on `landing`
the note "4a landing"; else only `SKILL.md` "Finish", "Dashboard" and "Interaction" as fit app UI — never its
hero, moments, photographs or effects (I1).

**Full design check** (each finished view or tab; gate item "Design check"): the design pass plus one
subagent each, same message, ≤ 20 lines: `ux-ui-design` Review mode, break-ui, fix-layout-shift (web);
choreograph, gestures, pick-ui-library where they apply. The main session runs
`scripts/design-detect.sh` on the running page (web). **Triage:** uncertain = taste, against
`Decisions:`, an ADR or the design system, changes domain content, terms or logic (a state's hint or
button is UI), or large; those go to the owner now in one question, recommendation first (a task:
`QUESTION`). The run fixes every other finding itself, with evidence (screenshot, test, measured value).

| Trigger | Load | How |
|---|---|---|
| 4a/4c/ui: design pass, web view | `$DEV_DESIGN_DIR/impeccable/.claude/skills/impeccable/reference/audit.md` | subagent |
| 4a/4c/ui: design pass, native view (instead of `audit.md`) | `$DEV_DESIGN_DIR/impeccable/.claude/skills/impeccable/reference/audit.native.md` | subagent |
| 4a/4c/ui: design pass | `$DEV_DESIGN_DIR/impeccable/.claude/skills/impeccable/reference/polish.md` | subagent |
| 4a/4c/ui: design pass | `$DEV_DESIGN_DIR/emil/skills/emil-design-eng/SKILL.md` | subagent |
| 4a/4c/ui: design pass; 4a landing (note) | `$DEV_DESIGN_DIR/taste/skills/taste-skill/SKILL.md` | subagent |
| 4c/ui: design pass, app or dashboard screen (not landing) | `design/app-craft.md` | read |
| 4a ui: forms | `design/forms.md` | read |
| 4a ui: error, empty, loading states | `design/states.md` | read |
| 4a ui: onboarding / first run | `design/onboarding.md` | read |
| 4a ui/landing: copy in drafts | `design/ux-writing.md` | read |
| 4a ui: critique a draft | `design/density-critique.md` | read |
| 4a ui: show variants | `$DEV_DESIGN_DIR/emil/skills/prototype/SKILL.md` | read |
| 4a/4c: a library the project's components lack (dependency rules apply) | `$DEV_DESIGN_DIR/emil/skills/pick-ui-library/SKILL.md` | read |
| 4a/4c: worst-case data for prototypes and states | `$DEV_DESIGN_DIR/emil/skills/break-ui/CATALOG.md` | subagent |
| 4a/4c platform web | `design/platform-web.md` | read |
| 4a/4c platform Apple | `design/platform-apple.md` | read |
| 4a/4c platform Android | `design/platform-android.md` | read |
| 4c animation web | `$DEV_DESIGN_DIR/emil/skills/emil-design-eng/SKILL.md` | read |
| 4c several elements animate together | `$DEV_DESIGN_DIR/emil/skills/choreograph/SKILL.md` | subagent |
| 4c drag, swipe, sheet | `$DEV_DESIGN_DIR/emil/skills/gestures/SKILL.md` | read |
| 4c animation Expo | `$DEV_DESIGN_DIR/emil/skills/animate-expo/SKILL.md` | read |
| 4c web on a phone | `$DEV_DESIGN_DIR/emil/skills/mobile-native/SKILL.md` | read |
| 4c Apple design | `$DEV_DESIGN_DIR/emil/skills/apple-design/SKILL.md` | subagent |
| ui: motion changed | `$DEV_DESIGN_DIR/emil/skills/improve-animations/RULES.md` | subagent |
| ui: web UI changed | `analyzers/design-detector.md` | run |
| ui/pre-release: content that jumps as it loads (web) | `$DEV_DESIGN_DIR/emil/skills/fix-layout-shift/CATALOG.md` | subagent |

"4a landing" (taste): the subagent reads `SKILL.md`. If `references/` sits beside it, it then reads, and nothing else under the skill folder:
`$DEV_DESIGN_DIR/taste/skills/taste-skill/references/motion.md` in full (motion comes from here),
`$DEV_DESIGN_DIR/taste/skills/taste-skill/references/layout-v4.md` sections 1–5, `$DEV_DESIGN_DIR/taste/skills/taste-skill/references/copy.md` in full,
`$DEV_DESIGN_DIR/taste/skills/taste-skill/references/system.md` "Type" and "Colour", `$DEV_DESIGN_DIR/taste/skills/taste-skill/references/sections.md` section 1 and the
plan of the page's kind, `$DEV_DESIGN_DIR/taste/skills/taste-skill/references/moments.md` up to "Mount it", on a tech kind
`$DEV_DESIGN_DIR/taste/skills/taste-skill/references/effects-usage.md`, and from `$DEV_DESIGN_DIR/taste/skills/taste-skill/library/palettes.json` and
`$DEV_DESIGN_DIR/taste/skills/taste-skill/library/type.json` only the entries for the trade or kind. A section or entry is found by
searching for its heading or trade, then read by line range — never a whole file that is listed by
section. No `references/` (older taste):
`SKILL.md` alone. No taste script or hook is run: where taste deals by script (hero, palette, type,
moments), the subagent proposes from the library and says "proposed, not dealt". It returns only the
rules relevant to the page in ≤ 40 lines, its motion block included: hero entrance, each moment and its
section, hover layer, what never moves on scroll.

Attribution (platform files, `app-craft.md`): `NOTICE.md`.

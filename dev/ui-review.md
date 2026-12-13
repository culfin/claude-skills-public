# `/dev ui [scope]` — Analyse a UI and rework it

Standalone like `/dev check`: reviews one part of the running product, writes `UI-REVIEW.md`
(project root), changes code for uncertain findings only after approval. Screens: `companion.md`.

## Precondition

- Phase `[~]`/`[!]` in ROADMAP.md: the rework belongs to it. Run steps 1–4 (read-only), record the
  approved IDs in its phase file under `## UI review — approved findings` (`state.md`), stop with
  "Phase N is active — the rework is part of it; continue with `/dev next`". No steps 5–6.
- **Audit only** (the brief or the user: review only, no code change): steps 1–4 in full, both **Show screen** steps included; no fixes, no steps 5–6, no commit question (a child task still asks the rework question, step 4, for a later run); an active phase still wins. A report path in the brief replaces `UI-REVIEW.md`.
- All phases `[x]`/`[—]`, or no ROADMAP.md: proceed. Uncommitted changes at the start: name them —
  `/dev check` in step 6 snapshots them too; ask whether to commit or set them aside first.

## 1. Scope

- **Argument** (`/dev ui /settings`, `/dev ui src/components/Checkout`): a route, component or
  folder. Resolve it to `$UI_SCOPE` — the UI files that render it plus imported stylesheets and
  components — and to the views to screenshot.
- **No argument:** `AskUserQuestion` with up to four real candidates (most recently changed UI area
  first, "(Recommended)"). Never review the whole app silently.
- **Kind:** `landing` for a marketing page (or `@type: landing`), else `ui`; platform from `$TECH_STACKS`.
- `$UI_SCOPE` is fixed for the run (like `$CHECK_SCOPE`). No UI files → ask for another scope; no report.

## 2. Screenshots of the running app

Capture every view in scope. **Web:** prefer build + preview; on a dev server hide its overlays first.
Start it on a `port take` port (`runtime.md`); check title and URL before capturing. Playwright at 1440×900 and 390×844, light,
and dark via `prefers-color-scheme` if supported. **Native:** simulator shots. **Sub-states:** with a
forms or states row or the ux subagent in scope (step 3), trigger error, success, empty and loading with throwaway
input (never against production) and capture them — else the finding's evidence says "judged from code, not captured".

Save into the screen's `src/` folder (`companion.md`) as `ui-<view>[-<state>]-<viewport>-<theme>.png` — the "before" set. Capture all views first, then **Show screen** once: "Real screen" (markers: step 4). App not
startable → say why; screenshot-based analyses report `skipped: app not running`, the rest still run.

## 3. Analyses — parallel read-only subagents

Load only the `design/INDEX.md` rows that match the scope, never the whole index:

| Scope has | INDEX row | Used by |
|---|---|---|
| any view | "4a ui: critique a draft" (`density-critique.md`) | density subagent, on the screenshots |
| platform | "4a/4c platform web / Apple / Android" (one row) | accessibility subagent |
| forms | "4a ui: forms" | density subagent |
| empty/loading/error views | "4a ui: error, empty, loading states" | density subagent |
| visible copy | "4a ui/landing: copy in drafts" | density subagent |
| web UI files | "ui: web UI changed" (design detector, `run`) | design-detector subagent |
| animation (unsure → run `motion.md`'s sweep probes to decide) | "ui: motion changed" | motion subagent |
| any view | "design pass" (impeccable, Emil, taste; on `landing` note "4a landing"; app or dashboard: `app-craft.md`) | design subagent |
| `ux-ui-design` available | none — the forms, states and copy rows are then not loaded | ux subagent |

Dispatch per `gate.md`, "Analyzer dispatch", **mode `full` limited to `$UI_SCOPE`** (no diff, not the
whole codebase), requirement "the view serves its primary task for its primary user",
`$TECH_STACKS` and the kind; model explicitly per `models.md` (standard tier):

- **accessibility** — `analyzers/accessibility.md`, plus the platform file named above.
- **design-detector** — `analyzers/design-detector.md` (web only; native: `skipped: not web`).
- **motion** — `analyzers/motion.md`; no sweep hit → `skipped: no animation in scope`.
- **density** — `design/density-critique.md` plus the rows above.
- **design, ux** — the full design check (`design/INDEX.md`; ux: `ux-ui-design` Review mode) on the screenshots and `$UI_SCOPE`; ux severity 4/3/1–2 → critical/major/minor.

Wait for all (15 minutes, retry once, as in the gate). Missing source under `$DEV_DESIGN_DIR`,
unbuilt detector, no screenshot → `skipped: <reason>` in `UI-REVIEW.md` and step 6, never "no findings".

## 4. Findings, `UI-REVIEW.md`, decision

Merge duplicates (same element, same problem = one finding). Analyzers report critical/note
(`CONTRACT.md`); map them once, here (guideline-checklist findings too):

- **critical** — analyzer critical: the task cannot be completed, content is lost or unreadable.
- **major** — a note that blocks or misleads a user on a main task, or breaks a hard number
  (contrast minimum, target size minimum 24×24 CSS px).
- **minor** — every other note: spacing, consistency, copy, motion detail, targets < 44×44 on touch.

Sort by severity, then reach (users, views), then lowest effort. Write or update `UI-REVIEW.md`:

```markdown
# UI review — <scope> — YYYY-MM-DD
Kind: ui | landing · Look: heavy | light | none | n/a · Platform: web · Screenshots: desktop/mobile × light/dark

| Analysis | Result |
|---|---|
| accessibility | 0 critical, 3 notes |

| ID | Severity | Where | Finding | Evidence | Acceptance criterion | Status |
|---|---|---|---|---|---|---|
| UI-1 | major | src/Cart.tsx:42 | Remove button is 16×16 px | screenshot cart-mobile-light, marker 1; `className="h-4 w-4"` | Target ≥ 24×24 CSS px at 390 px width | open |

Outside scope: <noticed outside `$UI_SCOPE`, one line each — listed, not offered for rework>
```

IDs continue from the existing file, never renumbered; earlier open findings that no longer
reproduce become `gone`. No evidence or no checkable acceptance criterion → not a finding. Then
**Show screen**: "Real screen", markers numbered by finding ID; the list stays in the chat.

**Larger interventions** (layout, navigation, several components): 2–3 variants per INDEX row "4a
ui: show variants" as building block "UI decision"; source missing → say `skipped: prototype source
not found` and build them with the plain building block. The user picks in the Visual Companion (`runtime.md`).

**Approval** — safe findings (triage: `design/INDEX.md`) are fixed without asking. Uncertain ones:
`AskUserQuestion` "All (Recommended)", "Pick by ID", "None". Nothing to fix → stop, no `/dev check`.
**A child task** ends step 4 (audit only too) with the `QUESTION` line (`runtime.md`; phase name: `UI review — <scope>`; `owner: product`) carrying `Screen: <page path>` of the Real screen and this rework question (nothing left to ask: `DONE` with that line; after step 6 the `DONE` carries the Before/After page), never with a report alone: the page is how the owner sees it.
**Triage** — app or dashboard view: the design subagent sets `Look:` (`heavy`, `light` or `none`) per
`design/app-craft.md`, which says how each level bounds the approval of look findings (`none`: at most
three refinements); landing or no existing look: `n/a`. Other findings are unaffected.

## 5. Rework

Fix exactly the approved findings, each to its acceptance criterion, inside `$UI_SCOPE` (shared
tokens/components it needs: name them), with the stack skills; generic design skills yield (`tech-stack-triggers.md`). Status per finding: `fixed` or `not fixed: <reason>`.

## 6. Verify

1. Retake the same screenshots and check each acceptance criterion against them; one that does not
   hold goes back to `open`.
2. **Show screen**: building block "Before/After" per changed view, from the two screenshot sets.
3. `/dev check` (`dev-check.md`) over the rework's files, `UI-REVIEW.md` and any pre-existing changes
   kept from the start (name those files). Its commit closes the run; commits not authorized → same
   steps without committing, name the open ones.
4. End in the chat: findings fixed/open, skipped analyses, gate result.

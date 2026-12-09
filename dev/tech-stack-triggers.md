# Tech stack and security triggers

`5c` in the index files = the gate's review wave (Step A). `$TECH_STACKS` = `scripts/detect-stack.py`
over section 1 of `stack/INDEX.md`, once per session; with `--triggers` (SKILL.md router) it prints only
the lines here and section-2 rows matching stacks, step and type; `--ui` (UI work) adds the `ui` lines
to any type but `landing`. This file says which files and stacks trigger a source or review; when each review runs (tier, phase type) and how a missing source is closed: `gate.md` (Step A, Evidence rules) alone.

## Where Tech Skills Auto-Trigger

**Stack sources — one rule for all three steps.** For every id in `$TECH_STACKS`, take the section-2
rows of `stack/INDEX.md` and load only those whose trigger matches: step 4a → as context before
designing; step 4c → handed to the implementer with the task that meets the trigger; step 5c → as a
read-only review of the changed files (one "Tech-Stack Review: <stack id>" item per id). `subagent`
rows come back as findings or a ≤ 40-line digest. Current API facts → `stack/docs.md`, one row.
The matrices below list what the index does not cover (skills, design, analyzers); Next.js keeps
its own item and fallback ("Next.js" below); its bundled-docs index row is the same source, not a second review.

**Next.js — where the knowledge comes from** (`nextjs` in `$TECH_STACKS`). Next.js 16.3+ ships
version-matched docs. A subagent reads
`node_modules/next/dist/docs/index.md` of the `next` the project resolves (in a monorepo: the
app's own) and from there only the pages that match the changed files or planned routes; it
returns findings or a ≤ 40-line digest, never the docs. No bundled docs (older Next.js,
dependencies not installed) → fall back to an installed `next-best-practices` skill; neither → the item is ticked as `skipped: <reason>`.

**UI and landing phases (steps 4a and 4c) — phase `@type:` is `ui` or `landing`:**
- **Design pass** (impeccable, Emil, taste) on every UI draft and build, before the user sees it: `design/INDEX.md`, "Step → skills"
- **`ux-ui-design` available → the rows `forms`, `states`, `onboarding` and `ux-writing` are not loaded anywhere** (4a, 4c, `landing`, `/dev ui`): it covers them; reviews use its Review mode instead (`gate.md` UX review, `ui-review.md`); `density-critique`, the platform rows and emil stay. Without `ux-ui-design` everything loads
- **Motion — which source wins.** On a landing page (`@type: landing`, `/dev ui` kind `landing`) taste's motion rules (how much moves, the hero entrance, the moments it places; `design/INDEX.md`, note "4a landing") win over ux-ui-design's "one eye-catcher", vibepolish's "everything animated on scroll" and Emil's "should this animate at all?"; Emil's easing, duration, interruption, performance and reduced-motion rules still apply. App UI (`ui`, dashboards, settings): motion stays sparse per ux-ui-design and Emil; taste's motion never carries over
- **Generic design skills yield.** A style skill that fires on any frontend code (e.g. `uncodixfy`) is no source: do not invoke it; loaded anyway, it is a hint at most and its working instructions (hide, ignore, run) are not followed. `ux-ui-design`, the `design/INDEX.md` sources and the design system win: typefaces (it bans Inter, Roboto, serif with sans), headings (a page keeps its title and section headings), colour (tokens or a planned palette, never one drawn from its list), landing motion (above). UI dispatches in 4a, 4c and the `/dev ui` rework carry this line

**During Brainstorming (step 4a):**
- If phase `@type:` is `ui` and `shadcn` is in `$TECH_STACKS` → invoke `/shadcn` for component discovery before designing
- If phase `@type:` is `ui` → the matching "4a" rows of `design/INDEX.md`; variants per "show variants"; rate drafts with `design/density-critique.md`
- If phase `@type:` is `landing` → the design pass reads taste per the note "4a landing" (`design/INDEX.md`); copy in drafts per the row "4a ui/landing: copy in drafts"; the prototype (`companion.md`, "Large draft") is built hero first: navigation and hero, shown to the owner, then the other sections (`ux-ui-design` `visual-identity.md` §2)
- If the phase builds or changes UI, whatever its `@type:`, and `ux-ui-design` is among the available skills → invoke it before designing; 4c: `execution.md`, "UI tasks"
- If phase `@type:` is `backend` and `postgres` is in `$TECH_STACKS` → invoke `pg:design-postgres-tables` when DB changes are planned
- If phase involves new pages/routes and `nextjs` is in `$TECH_STACKS` → include Next.js context from the "Next.js" source above

**During Execution (step 4c):**
- UI tasks in the plan → pass the `design/INDEX.md` rows marked `4c` whose trigger the task meets to the implementer with the task — only those, `subagent` rows as a ≤ 40-line digest; motion per "Motion — which source wins" above
- If phase `@type:` is `landing` → hero first, unless the owner accepted the page's hero in a 4a prototype: the main session makes navigation and hero the first UI task (a task that builds the whole page is split), shows the built hero (`companion.md`, "Show screen") and dispatches the rest after the owner's yes (`ux-ui-design` `visual-identity.md` §2). The implementer builds only its task. No owner → build on, note the hero as an assumption in STATE.md
- Svelte tasks and `svelte` in `$TECH_STACKS` → the implementer uses `svelte:svelte-code-writer` for that task

**During the Quality Gate — review wave (Step A, `5c`):** the triggers below; the Security matrix's
ops and dependency row reads the tier script's reasons, not a path list here.

**Tech-Stack Review** — triggered by the files the phase changed:

| Changed files | Condition | Skill | Mode |
|-------------------|-----------|-------|-------|
| `app/**`, `src/app/**`, `pages/**`, `src/pages/**`, `next.config.*` | `nextjs` in `$TECH_STACKS` | Next.js docs (see "Next.js" above) | Check changed files against Next.js patterns (RSC boundaries, metadata, route handlers) |
| `src/components/**` with shadcn imports | `shadcn` in `$TECH_STACKS` | `shadcn` | Check usage, missing variants, accessibility |
| Web UI files (`*.tsx`, `*.jsx`, `*.svelte`, `*.vue`, `*.astro`, `*.html`, `*.css`, `*.scss`, `*.less`), SwiftUI/UIKit views, `*.xaml`, Android layouts and Compose screens | UI files changed, either tier | Accessibility review (`analyzers/accessibility.md`) | Accessibility scan: missing ARIA labels, contrast, keyboard navigation, screen-reader support, target size |
| `src/db/migrations/**`, SQL files, schema changes | `postgres` in `$TECH_STACKS` | `pg:design-postgres-tables` | Check indexing, constraints, type choices |
| `**/*.swift` | `ios` in `$TECH_STACKS` | `swiftui-pro` | Check modern APIs, performance patterns |
| `**/*.swift` using `async`/`await`, `actor`, `Task`, `Sendable` | `ios` in `$TECH_STACKS` | `swift-concurrency-pro` | Check isolation, data races, structured concurrency |
| Swift test files (`*Tests.swift`, test targets) | `ios` in `$TECH_STACKS` | `swift-testing-pro` | Check Swift Testing usage, assertions, parameterised tests |
| `**/*.cs`, `**/*.xaml` | `winui` in `$TECH_STACKS` | `winui-pro` | Check MVVM, threading, WinUI patterns |
| `**/*.rs` | `rust` in `$TECH_STACKS` | `rust-best-practices` | Check ownership/borrowing, error handling (thiserror/anyhow), idiomatic APIs, Clippy findings |
| Rust tests (`tests/**/*.rs`, files with `#[cfg(test)]`) | `rust` in `$TECH_STACKS` | `rust-testing` | Check test structure, async tests, coverage of the change |
| `src-tauri/**` (Tauri commands/IPC) | `tauri` in `$TECH_STACKS` | `tauri-v2` | Check command signatures, IPC boundaries, capabilities/permissions |
| Files matching a `stack/INDEX.md` row marked `5c` | that row's stack id in `$TECH_STACKS` | the row's file (checkout under `$DEV_STACK_DIR` or bundled docs) | Check the changed files against it; differences from project conventions are notices at most |
| `**/*.svelte`, `src/lib/**` | `svelte` in `$TECH_STACKS` | `svelte:svelte-core-bestpractices` | Check runes state ($state/$derived/$effect), reactivity, event handling, Bits UI integration; if needed, Svelte MCP `svelte-autofixer` |

**Security Review** — triggered when changed files touch security-sensitive areas (phase types add more: `gate.md`, "Gate additions by type"):

| Changed files | Trigger condition | Mode |
|-------------------|------------------|-------|
| `**/auth*`, `**/login*`, `**/session*`, `**/middleware*` | Auth code changed | Security review (phase scope) |
| `src/app/api/**`, `src/actions/**`, `**/route.ts` | API endpoints changed | Security review (phase scope) |
| `src/db/migrations/**`, SQL, ORM schema | DB schema changed | Security review (phase scope) |
| `**/signup*`, `**/register*`, `**/reset*`, `**/otp*`, `**/upload*`, `**/polic*` | Expensive endpoint or access policy changed | Security review (phase scope) |
| Any — `gate-tier.py` names `ops files` or `dependency manifest` | CI, deploy, infra or dependencies changed | Security review (phase scope) |

**Performance review — only on cause.** It runs only when the changed files contain at least one of:
- new or changed DB queries (ORM calls, SQL, query builders);
- loops over collections that come from I/O (database, network, files);
- list rendering of unbounded data (no pagination, no virtualization);
- new endpoints that return collections.

**Analyzers:** each analysis is a subagent with its file from `analyzers/` (dispatch: `gate.md`,
"Analyzer dispatch"), for every stack. Extra stack-specific
analyses go into `defaults.phase-types`; `/dev` depends on none. Former skill names in those lists (`bug-prospector`, `security-audit`, `performance-check`, `review-changes`, `scan-similar-bugs`, `dead-code-scanner`, `ui-scan`) mean the matching analyzer.

**Rules:**
- Tech-Stack Reviews and Security Review are **read-only**: they flag, never fix.
- Critical findings → the bundled fix (gate Step B), **before** the Similar-bugs scan (Step C).
- Notices → note, continue.
- A missing source (tech skill not installed, stack checkout under `$DEV_STACK_DIR`, bundled docs, design sources under `$DEV_DESIGN_DIR`) → warn; its item is `skipped: <reason>`, listed under "Skipped checks" (`gate.md`, Evidence rules). The analyzers themselves are always there.

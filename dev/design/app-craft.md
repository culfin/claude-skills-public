# App craft — app and dashboard screens

App UI only (`@type: ui`, `/dev ui` kind `ui`): dashboards, lists, settings, admin views. Never a
landing page (taste's note "4a landing" covers that), and never a reason for a hero, a signature
detail or an effect (I1). The project's design system and `Decisions:` win over every value here.
Values are web px; read them as pt in SwiftUI and dp in Flutter. Spacing scale, colour roles and
dashboard ranking come from `ux-ui-design` when it is available (`layout-hierarchy.md`, `color.md`);
this sheet adds the numbers those leave open.

## Triage first (existing screen)

Before listing findings, judge the screen as a whole and name one level:

- **Heavy** — the look is generic or broken in several places (stock gradients, glow, cards inside
  cards, spacing without a scale, emoji standing in for icons): rework the look as one change; layout,
  content and flows stay.
- **Light** — the look holds but details slip: polish only; the brand's colours, type and voice stay.
- **None** — the screen is good: say so plainly and offer at most 2–3 exact refinements, each naming
  the element and the value. A good screen is never changed just to make it different.

Hard numbers (contrast, target size, focus) are findings at every level.

## Values

- **Navigation rows** (sidebar, menu; pointer layouts): 32–36 px high, 2–4 px apart; a group label
  sits further from the group above than from its own items. Touch layouts keep 44 pt (Apple) and
  48 dp (Android).
- **Nested corners:** an inner radius is the outer radius − padding, never below 4. Equal radii on a
  card inside a card read as a mistake. SwiftUI: `ContainerRelativeShape`; Flutter: derive it from the
  parent's `BorderRadius`.
- **Text:** three text roles (primary, secondary, muted) as tokens; no extra grey made up per screen.
- **Colour:** one accent, for action and selection; status colours mean status and nothing else.
- **Charts:** one accent per chart, the other series neutral. On a dashboard one main chart clearly
  leads; the rest are smaller and quieter.
- **Stat cards:** label, number, change against a stated reference. No sparklines or mini bars inside
  them; a trend that matters gets its own chart.
- **Numbers:** one number format per screen (separators, decimals, units, signs) and tabular figures
  wherever numbers stack or update: web `font-variant-numeric: tabular-nums` (Tailwind `tabular-nums`),
  SwiftUI `.monospacedDigit()`, Flutter `FontFeature.tabularFigures()`.

## Web — Tailwind fixes

- Arbitrary values (`mt-[13px]`, `p-[22px]`) → the nearest step on the 4 px scale (`mt-3`, `p-6`),
  unless a project token says otherwise.
- `transition-all` → the named properties: `transition-colors`, or `transition-[transform,opacity]`
  for movement.
- `hover:scale-…` on cards, rows and buttons → a colour or surface step on hover; scaling shifts the
  layout and softens text.

Credit: `NOTICE.md`.

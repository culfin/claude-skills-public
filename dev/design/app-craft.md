# App craft — app and dashboard screens

App UI only (`@type: ui`, `/dev ui` kind `ui`), never a landing page, and never a reason for a hero,
a signature detail or an effect (I1). The design system and `Decisions:` win over every value here.
Values are web px (pt in SwiftUI, dp in Flutter). Spacing scale, colour roles and dashboard ranking:
`ux-ui-design` (`layout-hierarchy.md`, `color.md`); this sheet adds what they leave open. Adapted
from Unslop by Damir Sokolovsky, CC BY 4.0 (`NOTICE.md`).

## Triage first (an existing screen)

Judge the screen as a whole before listing findings, and set one level (`ui-review.md`: `Look:`):

- **Heavy** — generic or broken in several places (stock gradients, glow, cards in cards, emoji as
  icons): rework the look as one change; layout, content and flows stay.
- **Light** — the look holds but details slip: polish only; the brand's colours, type and voice stay.
- **None** — the screen is good: say so plainly, offer at most 2–3 exact refinements (element and
  value). A good screen is never changed just to make it look new.

The level bounds only look findings (design and density analyses); every other finding, and every
hard number (contrast, target size, focus), is handled as usual. Approval in `/dev ui`: `heavy` → the
look rework is one uncertain finding for the owner; `light` → look findings that leave the brand
untouched are safe; `none` → at most three refinements, each with evidence and acceptance criterion,
and no other look finding. A new screen gets no level.

## Values

- **Navigation rows:** on pointer layouts (web `@media (pointer: fine)`, desktop apps) 32–36 px high,
  2–4 px apart, never under 24 px (I2); this wins over the 44 px build target there. Touch keeps 44 px /
  44 pt / 48 dp. Space above a group label exceeds the space below it.
- **Nested corners:** inner radius = outer radius − padding, at least 4. Natively compute it from the
  parent (SwiftUI's `ContainerRelativeShape` does it only inside a `.containerShape`).
- **Text:** three text roles (strong, secondary, muted) as tokens; no extra grey per screen.
- **Colour:** besides the neutrals, one colour carries action and selection (`color.md` §2: primary);
  status colours mean status only.
- **Charts:** one accent per chart, other series neutral; on a dashboard one main chart clearly leads.
- **Stat cards:** label, number, change against a stated reference. No sparklines or mini bars; a
  trend that matters gets its own chart.
- **Numbers:** one number format per screen (separators, decimals, units, signs); tabular figures per
  `density-critique.md`, natively `.monospacedDigit()` (SwiftUI), `FontFeature.tabularFigures()` (Flutter).

## Web — projects with Tailwind

- Arbitrary values (`mt-[13px]`, `p-[15px]`) → the nearest step on the 4 px scale (`mt-3`, `p-4`),
  unless a token says otherwise.
- `transition-all` → named properties: `transition-colors`, or `transition-[transform,opacity]`.
- `hover:scale-…` on cards, rows and buttons → a background tint (scaling blurs text).

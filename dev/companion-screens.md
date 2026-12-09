# Companion screens — style rules and building blocks for `/dev`

Procedure ("Show screen"): `companion.md`; this file: what a screen looks like. Each
building block is a **content fragment** (no `<html>`/`<head>`; `scripts/screen-page.py` wraps it in a page
with the styles below). Write it with the `Write` tool, never via `cat`/heredoc. An example
fragment per block, to read before writing one and copy its structure and classes: `companion-blocks.html`.

## Style rules

- **One statement per screen**; the heading states it.
- **Colors only via these variables** (they follow the host theme): `var(--success)` done/good,
  `var(--warning)` notice/in progress, `var(--error)` critical/blocker, `var(--accent)`
  current/recommended; surfaces `var(--bg-secondary)`, lines `var(--border)`.
- **The recommended option** visibly carries "Recommended" and **the same label** as in the question.
- **Real content** instead of placeholders wherever it changes the decision: the project's field names,
  values, texts.

### Building block: UI decision

A choice's Visual Companion page (`runtime.md`): options as cards with a mockup. In an `@type: ui` phase, generate the variants per `design/INDEX.md`'s
"4a ui: show variants" row, not ad hoc layouts.

### Building block: State grid

For every UI option shown: empty, failed, done (loading where it lasts).

### Building block: Responsive/Dark

Only if the project supports mobile and/or dark mode. Dark uses the mockup's own
colors, independent of the page theme.

### Building block: Before/After

After a visual fix or UI change: the same view before and after, side by side — two mockups or two
real screenshots, never two box diagrams.

### Building block: Real screen

Review or acceptance with real data: a screenshot of the running app with numbered markers on what is wrong or worth
checking and a one-line caption per marker. No prose below the image.

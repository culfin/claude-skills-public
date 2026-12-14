# Design detector (web UI phases)

**Question:** Does this change ship web UI with known anti-patterns — AI-generated tells
(side-tab borders, purple gradients, bounce easing) or design quality problems
(cramped padding, tiny text, low contrast)?

Scope: the changed web UI files (`*.tsx`, `*.jsx`, `*.svelte`, `*.vue`, `*.astro`, `*.html`,
`*.css`, `*.scss`, `*.less`) and the stylesheets they import.

The rules are impeccable's detector ([pbakaus/impeccable](https://github.com/pbakaus/impeccable),
Apache-2.0), built locally from the checkout under `$DEV_DESIGN_DIR`.

## Sweep

One script run, not a grep:

```bash
bash <dev-skill>/scripts/design-detect.sh <changed web UI files> <running page>
```

`<running page>`: the address of each view in scope, whenever the app runs (the script takes only local
addresses, and scans at desktop and phone width). Files get only the pattern rules; small text,
contrast and layout rules need the page. No page, or `note: … led to` a login → add to `Checked:`
"source only, rendered page not checked".

- **Exit 0:** the scan completed. Every listed finding, advisory ones included, is a candidate.
- **Exit 3:** the first line starts with `skipped:`. Stop and return `Result: skipped: <reason>`
  (never "no findings", `CONTRACT.md`).
- Quote `note:` lines in `Checked:`.

Never pass `--no-config` (the project's ignores are deliberate) or run any other impeccable command.

## Judge each candidate

Open the file at the reported place and decide:

1. **Real and in scope?** It points at code this phase changed or now renders; one in an untouched
   file the scan pulled in through an import goes under "Outside scope".
2. **Intentional?** The project's `DESIGN.md`, brand or design tokens may require exactly this
   (a brand font). Then dismiss it with that reason and suggest an inline
   `impeccable-disable-line <rule>: <reason>`.
3. **Fonts by page kind.** `overused-font` (Inter, Roboto, …) is a note only on a `landing` page
   kind (`CONTRACT.md`, input 4). In app UI these are right:
   dismiss it as "app UI" — no note, no other font suggested, no disable comment.
4. **Visible?** From source alone, a rule that depends on layout (contrast against an image, overflow)
   is a candidate: say what would confirm it. `hover-layout-shift` on a skip link is intended: dismiss.

## Critical when

Text that fails contrast or is unreadably small (`low-contrast`, `gray-on-color`, `tiny-text`) on a
primary path, content hidden or clipped so a task cannot be completed (`content-hidden-at-rest`,
`text-overflow`, `clipped-overflow-container`), or a `script-error`. Everything else — including
all AI-slop tells — is a note.

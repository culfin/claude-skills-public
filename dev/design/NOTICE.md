# Notice

## Platform guideline files

`platform-web.md`, `platform-apple.md`, and `platform-android.md` adapt
content from the `ehmo/platform-design-skills` repository
(https://github.com/ehmo/platform-design-skills), published under the MIT
License. Its `LICENSE` file is reproduced verbatim in
`LICENSE-platform-design-skills.txt`; the copyright line names no holder
upstream, so the repository above is the source.

The wording in this repo's files is rephrased in our own words; see
`INDEX.md` for how each file is loaded.

## App craft sheet

`app-craft.md` adapts ideas (the triage levels and several app-UI values)
from Damir Sokolovsky, Unslop (https://github.com/heydamir/unslop),
published under the Creative Commons Attribution 4.0 International License
(CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). The text is
rewritten in our own words and changed: values are scoped to app UI, given
native equivalents and tied to this skill's rules.

## Vendored-at-runtime sources

The following are read at runtime from `$DEV_DESIGN_DIR` and are **not**
vendored into this repository:

- Emil Kowalski's skills (the ones `INDEX.md` names) — MIT License.
- `taste-skill` — MIT License.
- `impeccable` — Apache-2.0 License.

If `$DEV_DESIGN_DIR` is unset, the default is `~/.claude/dev-design/`. If a
checkout is missing, the step reports `skipped: <reason>` rather than passing silently.

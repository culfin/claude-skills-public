# Screens — procedure and triggers

Read before the first screen of a session. What screens look like is in `companion-screens.md`.

Screens are self-contained HTML pages shown with the host's own tools — no server, no port, no URL —
used **without asking**, a fixed part of the workflow ("Visual Companion" in older texts means this).
A **large draft** is a clickable prototype instead (below). **Design pass first** (`design/INDEX.md`): a draft
screen, a prototype link or a screen of built views reaches the user only after it ran and its findings
are fixed or part of the question.

### Ground Rule: Screens Show the User Interface — Nothing Else

Screens show the **user interface of the product being built**. Every screen is **visual first** — a mockup, a wireframe or a real screenshot of the running app.
Text on a screen is limited to captions and labels (one or two sentences per block).

**Never on a screen or prototype — always in the chat:** roadmaps, milestone overviews, plans, specs,
strategy, trade-offs, architecture diagrams, findings, decision lists, legal reasoning — whatever could be chat text.

| Content | Medium |
|--------|--------|
| UI layout options, wireframes, mockups of views, forms, cards, dialogs | **Screen** |
| States of a view (empty, loading, error, filled), desktop/mobile, light/dark | **Screen** |
| A whole page, several tabs or views, a flow over steps (large draft) | **Prototype** (below) |
| Real screenshots of the running app for review or acceptance, before/after of a visual change | **Screen** |
| Roadmap, status, plans, specs, architecture, data model, trade-offs, findings, test results, confirmations | **Terminal** |

**Test before every screen:** would the user understand this better by *seeing the interface* than by
reading it? If the honest answer is "it is text in a nicer box" → terminal.

### Mandatory Triggers in `/dev` — always, automatically

| Step | What is shown | Format |
|---------|-----------------|--------|
| **Interview / brainstorming — question with a UI/UX side** (any phase size) | Large draft: the prototype (below). Else the options as mockups side by side, with the states of each option; desktop/mobile and light/dark where the project has both. Answer via `AskUserQuestion`, with the options named identically there | Building blocks "UI decision", "State grid", "Responsive/Dark" |
| **Review or acceptance of views with real data** | Screenshots of the running app, annotated with markers where something is wrong | Building block "Real screen" |
| **Visual fix or UI change done** | The view before and after, side by side | Building block "Before/After" |

**When a question has a UI/UX side:** when the answer becomes visible — layout, navigation, a user's flow through views, forms, feedback (error, loading, empty), rendering across sizes and themes. Not: data model, library choice, naming — then no screen, question in the terminal only.

### Show screen — the Procedure

Wherever **"Show screen"** appears in this skill, this is exactly what is meant — automatically, without asking:

1. **Write the fragment** (a building block from `companion-screens.md`, no `<html>`/`<head>`) with the `Write`
   tool into `${TMPDIR:-/tmp}/dev-screens/<repo name>/src/<name>.html` — outside the repo, a new name per
   screen (`<phase>-<what>`, e.g. `12-export-options`). Screenshots go next to it; reference them by file name.
2. **Make the page:** `python3 "$DEV_DIR/scripts/screen-page.py" <fragment>` prints the page path
   (`…/dev-screens/<repo name>/<name>.html`): styles follow the host theme, images are embedded.
3. **Show it.** OpenBot: `openbot.html_render` with the page file's content as `html` and `title` = the
   screen's heading (the frame fits the page; on phones about 360px wide). Other hosts: name the page's
   absolute path as the message's last line, to open in a browser.
4. **Ask after it:** a question about the screen comes after the render, via `AskUserQuestion` with the
   option labels exactly as on the screen. A child task's question goes to its starter,
   who does not see the task: its `QUESTION` names `Screen: <page path>`, and the starter shows
   that page before asking the user.

A screen shows the state **after** the change, never the one before — it is the confirmation surface.
**Real screens** of the running app come from Playwright (a dev server as in `runtime.md`); save the shots into the screen's `src/` folder.
Not here: Claude Code Artifacts and `/design` publish to claude.ai (external storage) — only on the user's
explicit word.

### Large draft — a clickable prototype in the real project

**Large** = the user must click to judge it: a whole page, two or more tabs or views, or a flow of two or
more steps. Smaller (a component, a card, variants side by side, one state): a screen as above.

1. **Build** in the phase's worktree and branch (`runtime.md`) a prototype route or flag, reachable only in
   dev/local builds, from the project's real UI components, theme and fonts.
2. **Data:** fixed sample data in the code — no writes (save, send, upload do nothing), no real
   personal data, never records from a shared database.
3. **Serve** per `runtime.md` ("Dev servers": background, `--host 0.0.0.0`, port from `machine.py port
   take`); the link uses the dev machine's hostname from the project's `AGENTS.md`, never localhost.
4. **Send** the link plus a short list of what to click (each tab or step, back, the states), then ask
   as in step 4 above; a child task's `QUESTION` names `Prototype: <link>`.
5. **Accepted:** wire it into the real implementation — keep its components, real loads and writes
   for the sample data, the real route for the prototype route; never rebuild. Then stop the server,
   `machine.py port free <port> --holder <branch>`, remove the prototype route or flag and the sample
   data (or move it into test fixtures).

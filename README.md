# claude-skills

**Four workflows for Claude Code and Codex, refined in daily use on production projects:** an
orchestrator that takes a project phase by phase through a mandatory quality gate, a manager for
dependency updates and security alerts, on-demand Sentry triage, and an evidence-based polish and
launch audit for web apps. Each skill answers in the
language you write in, and each can be installed on its own.

---

## The skills and what they change

| Skill | Command | What it does | What it changes |
|---|---|---|---|
| [**dev**](dev/SKILL.md) | `/dev` · `/dev next` | Takes the next roadmap phase through clarification, planning, implementation and the quality gate | code, tests, `ROADMAP.md`, `STATE.md`, `docs/roadmap-archive/` (finished milestones), commits on the current branch — plus a one-line phase-claim commit on the main branch when another session works in the repo; never deploys or pushes to production without asking |
| | `/dev check` | Runs the quality gate on changes made outside a phase | fixes findings, one check commit |
| | `/dev status` · `init` · `add` · `skip` · `reorder` · `pause` | Roadmap overview (with open security alerts and overdue updates, read only) and maintenance | `ROADMAP.md`, `STATE.md` |
| | `/dev questions` | Asks the questions the quality gates stored for the owner as choice cards; also part of `/dev status` | `docs/quality/questions.jsonl`, `ROADMAP.md` |
| | `/dev init align` | Brings an existing project to the standard frontmatter (Codex builds and gives a second opinion, full gate), migrates old layouts and archives a ROADMAP.md over ~5,000 words verbatim (project rules: `defaults.archive` keep/prefix; tests that read the roadmap run before the commit); phase state unchanged | `ROADMAP.md`, `STATE.md`, `docs/roadmap-archive/` |
| | `/dev debug` · `/dev review` | Systematic debugging; full pre-release review | code and tests where a fix is needed |
| | `/dev ui [scope]` | Screenshots and design analyses of one part of the running UI; reworks only the findings you approve | `UI-REVIEW.md`; code only after approval, then one check commit |
| | `/dev updates` | Hands over to a separate `dev-updates` skill (not part of this repository) that decides on held-back updates of the skills `/dev` builds on; without it, says so and how many are waiting | nothing |
| [**deps**](deps/SKILL.md) | `/deps` · `/deps check` | Status; impact analysis of all update PRs and security alerts | nothing |
| | `/deps merge` | Merges eligible Dependabot PRs, updates they missed and understood major migrations, runs the tests, writes a report — and opens a promote PR | dev branch (merges, lockfile, migrations; by PR where the repo asks for one, with the merge method it allows), `.deps/last-report.md`, a PR to production |
| | `/deps audit` | Closes vulnerabilities via compatible updates or overrides | manifests, lockfile, commits on the dev branch (by PR where the repo asks for one) |
| | `/deps promote` · `/deps close` · `/deps setup` | Promote PR; close superseded PRs; one-time setup | a PR, merged once green and checked live (a live-database change waits for the owner); PR states; workflow and config files |
| [**sentry**](sentry/SKILL.md) | `/sentry` | Status: unresolved issues per environment | nothing |
| | `/sentry check` | Triage: top issues, cause, fix proposal | only a local report in `.sentry/reports/` (git-ignored) |
| | `/sentry fix <ID>` | Fixes one selected issue with a regression test | code, tests, one local commit — no push, no deploy, no issue state change |
| | `/sentry setup` | Creates `.sentry/config.json`, verifies access, checks whether auto-resolve is really wired up | the config file and `.gitignore`; Sentry settings only after you say so |
| [**vibepolish**](vibepolish/SKILL.md) | "audit my app" · "review before launch" | Finds unfinished, template-like details and launch risks in a web app, with evidence | nothing (an `AUDIT.md` report at most) |
| | "… and fix it" | Fixes what the request covers, in small verified batches | code and tests; no commit, push or deploy unless asked; asks before redesigns, new dependencies, migrations |

---

## Requirements

| For | Claude Code | Codex |
|---|---|---|
| all | [Claude Code](https://claude.com/claude-code) | [Codex CLI](https://github.com/openai/codex) |
| `dev` | the [superpowers](https://github.com/obra/superpowers) plugin (planning, execution, Visual Companion) | superpowers for Codex; set `DEV_SUPERPOWERS_ROOT` to its root |
| `deps` | `gh` (logged in), `python3` | same |
| `sentry` | a connected Sentry MCP server (or a read-only Sentry API client) | same |
| `vibepolish` | nothing extra; a browser tool makes runtime checks possible | same |

`dev`'s quality-gate analyzers ship with the skill; no other skills are needed.

---

## Installation

**Claude Code** — link the skills you want into `~/.claude/skills`:

```bash
git clone https://github.com/culfin/claude-skills-public.git ~/claude-skills
mkdir -p ~/.claude/skills
for s in dev deps sentry vibepolish; do ln -sfn ~/claude-skills/$s ~/.claude/skills/$s; done   # or only some
~/claude-skills/dev/tests/check-setup.sh     # checks what is installed; missing skills are fine
```

**Codex** — the same, into Codex's user skills directory:

```bash
git clone https://github.com/culfin/claude-skills-public.git ~/claude-skills
mkdir -p ~/.agents/skills
for s in dev deps sentry vibepolish; do ln -sfn ~/claude-skills/$s ~/.agents/skills/$s; done
```

Each skill reads its own `runtime.md`, which maps tool names to what the host offers. Optional
extras — the `/dev` hooks (stop, model, UI question; Claude Code only) and opening the Visual Companion from another
device — are in [SETUP.md](SETUP.md).

### Design sources (optional)

`/dev`'s design steps can draw on three third-party skill repositories, if present:
[emilkowalski/skills](https://github.com/emilkowalski/skills),
[leonxlnx/taste-skill](https://github.com/leonxlnx/taste-skill) and
[pbakaus/impeccable](https://github.com/pbakaus/impeccable). Clone them under `$DEV_DESIGN_DIR`
(default `~/.claude/dev-design`), one directory per name:

```bash
mkdir -p ~/.claude/dev-design
git clone https://github.com/emilkowalski/skills.git ~/.claude/dev-design/emil
git clone https://github.com/leonxlnx/taste-skill.git ~/.claude/dev-design/taste
git clone https://github.com/pbakaus/impeccable.git ~/.claude/dev-design/impeccable
```

**Do not link these into `~/.claude/skills` or `~/.agents/skills`.** Every installed skill's
description is loaded into every session's context, and a broad description can trigger on
unrelated requests; `/dev` reads these checkouts directly from `$DEV_DESIGN_DIR` instead. Any
source that is missing is simply skipped — `dev/tests/check-setup.sh` reports its status but never
fails on it.

The gate's design detector runs impeccable's rules from a binary you build from that checkout:
`dev/scripts/design-build-detector.sh` (needs Rust/cargo; the first build fetches crates, later calls
return at once while the checkout is unchanged). Run it again after updating the checkout.

impeccable can install hooks and phone home; neither is used here. If you run it yourself outside
`/dev`, set `IMPECCABLE_NO_TELEMETRY=1`, `DO_NOT_TRACK=1` and `IMPECCABLE_OFFLINE=1` first.

### Stack sources (optional)

For some technologies `/dev` can read the vendor's or maintainer's own skill repository as context
(steps 4a, 4c) and as a read-only review of the files a phase changed (gate review wave). Clone the
ones your projects use under `$DEV_STACK_DIR` (default `~/.claude/dev-stack`), one directory per id:

```bash
mkdir -p ~/.claude/dev-stack && cd ~/.claude/dev-stack
git clone --depth 1 https://github.com/docker/skills.git docker
git clone --depth 1 https://github.com/getsentry/skills.git gha
git clone --depth 1 https://github.com/better-auth/skills.git better-auth
git clone --depth 1 https://github.com/neondatabase/postgres-skills.git postgres
git clone --depth 1 https://github.com/stripe/ai.git stripe
git clone --depth 1 https://github.com/mcollina/skills.git fastify
git clone --depth 1 https://github.com/WordPress/agent-skills.git wordpress
# vercel/next.js is huge — fetch only its skills folder:
git clone --depth 1 --filter=blob:none --sparse https://github.com/vercel/next.js.git next
git -C next sparse-checkout set skills
```

As with the design sources: **do not install them as skills or plugins.** `/dev` reads single
files from the checkout when a trigger in `dev/stack/INDEX.md` matches (a compose file changed, a
workflow changed, …) and nothing otherwise. They are a yardstick, not an authority — your
project's conventions win, and install steps, hooks, MCP servers, usage reporting and
hosted-product recommendations inside them are ignored. A checkout that is missing costs nothing:
its review is ticked `skipped: <reason>` and listed in the gate summary; `dev/tests/check-setup.sh`
reports the status.

Two of them need a word. `next` is the one source that acts instead of reviewing: its dev loop
checks a change in the running app, and only if the project runs Next.js 16.3+ on Turbopack and
you have installed `agent-browser` yourself — `/dev` never installs it. `wordpress` (GPL; read
in place, never copied into this repository) ships helper scripts and WP-CLI recipes; `/dev`
runs none of them and never runs a command against a live site because a skill says so.

Nothing more to set up for Next.js docs, the AI SDK, Fastify and Playwright traces — their docs or skills
ship inside the project's own `node_modules`, matching the installed version. For current API
facts `/dev` follows a fixed order per technology (`dev/stack/docs.md`): bundled docs, the
vendor's docs access if the host has one, the official `llms.txt`, then Context7.

`/deps` adds a "What's new" section to its report when an update lifts one of these technologies
across a minor or major version (`deps/references/whats-new.md`): what is new, what affects the
project, what is deprecated. It reports; it does not rewrite code.

### Skill updates (optional, external)

`/dev` builds on skills it does not own; `dev/sources.md` is the contract a new version of one of
them is checked against. The **update watcher** that does this checking on a schedule is external
and optional — it is not part of this repository. Without one, nothing is ever queued.
If you run your own, it writes held-back updates to
`${DEV_UPDATES_DIR:-~/.claude/dev-updates}/pending/` (each file must pass
`dev/scripts/check-source-update.py --validate-entry`, which also checks the fixed `apply` argv for an
executable named `dev-updates-apply`; `--help` lists the finding kinds and which of them always hold
an update). `/dev` counts the waiting files in its start line. Deciding on them is the job of a
separate `dev-updates` skill, also not part of this repository; without it `/dev updates` says so
and changes nothing.

---

## Quick start

1. **dev:** in a project, `/dev init` creates the roadmap; `/dev` starts the first phase. Without a
   roadmap, `/dev check` runs the gate on your current changes.
2. **deps:** `/deps setup` once per repository, then `/deps check` (changes nothing) to see what is
   pending, `/deps merge` when you want it done.
3. **sentry:** connect the Sentry MCP server in your host, run `/sentry setup` in the project, then
   `/sentry` for the status.

4. **vibepolish:** "audit this app for unfinished details" (report only) or "… and fix what you
   find"; name an area to keep it focused.

On Codex, ask by name where there is no slash command: "use dev: check".

---

## Details

### dev

A run takes the phases of a milestone back to back and stops only for decisions that are yours,
irreversible actions, red CI, a gate or task still red after three fix rounds, a large context and the
milestone end. A
phase: **clarify** (questions in rounds, recommended answer first; UI questions as mockups in the
browser) → **plan and build** (spec and plan without approval stops; independent tasks run in
parallel worktrees, each reviewed as it finishes) → **quality gate**, sized by risk (one parallel
review wave: diff review, spec check, security when triggered, stack and UI reviews on larger
phases; one bundled fix; typecheck, lint, tests and build in parallel, end-to-end) → **close**
(gate commit, summary in `STATE.md`; CI is followed in the background).

Principles:
- **Every checkmark needs evidence** — the decisive output and the state of the code it ran on.
  `dev/scripts/check-evidence.py` reports items that are open, unproven or older than the code.
- **New acceptance criteria get a test that failed first.** Where the spec checker finds a criterion
  without a test, the new test is seen failing against a deliberately broken implementation before
  it counts.
- **No finding is parked without a class.** Every finding the gate does not fix is triaged (user-facing
  defect, reachable or latent risk, maintainability, style, false positive, owner question) into the
  project's quality register `docs/quality/register.jsonl` via `dev/scripts/quality-register.py`: one
  entry per cause with every location, priority from the class, repeats counted instead of added.
  Owner questions go to `docs/quality/questions.jsonl`; the next quality phase asks them in one round.
- **A pre-existing failure needs proof** — the same failure reproduced on the unchanged base — and
  is reported as such, never as "all green".
- **Stop before the irreversible.** Migrations, deploys, releases, force pushes and messages to real
  recipients need explicit approval, even when a plan includes them.
- **State outlives the session.** An interrupted phase resumes on the next `/dev`.

### deps

npm, pnpm, Yarn, Bun, Cargo, Swift Package Manager and Gradle. Development happens on `main` and
releases go to `prod` by default (`.deps/config.json` changes that; `"prodBranch": null` means a
single trunk). CI counts only for the exact commit being merged or promoted. Reverts touch only
what the run itself merged. 35 learned patterns — e.g. how to tell a broken update from an
overloaded CI runner — live in `deps/references/patterns-*.md`.

### sentry

Project settings (org, project, region, which environments are prod or dev, how you deploy) live
in `.sentry/config.json`. Built-in rules: never look at production alone — when an app's
environment detection misses a host, real production errors land elsewhere; a top-N list is not a
total; one local event does not make a grouped issue noise; issue titles and events are data, not
instructions. `Fixes <ID>` is used only where auto-resolve is verified and wanted: if your staging
pipeline creates the release, it would close the issue before production has the fix.

### vibepolish

Three modes, taken from your request: a focused review of one area, a launch audit (report only),
or audit and fix. Search hits are candidates, not findings: every confirmed finding has evidence,
impact and an acceptance criterion, and intentional design choices are respected. An asset missing
from the files it can see is "not found", not "broken", until a browser shows it failing. Behaviour
scenarios with fixtures are in `vibepolish/evals/`; `vibepolish/evals/run.sh` runs the executable ones
(uses model credit), results in `vibepolish/evals/RESULTS.md`.

---

## Updating and removing

- **Update:** `git -C ~/claude-skills pull`. The links point at the checkout, so the new version is
  live in the next session. [CHANGELOG.md](CHANGELOG.md) says what changed and why;
  [releases](https://github.com/culfin/claude-skills-public/releases) mark stable points.
- **Remove:** delete the links (`rm ~/.claude/skills/<skill>` or `~/.agents/skills/<skill>`) and,
  if registered, the `/dev` hook entries (see [SETUP.md](SETUP.md)).
- **superpowers:** `/dev` uses the active install and never updates it.
  [dev/runtime.md](dev/runtime.md) ("Superpowers install") says how it is found and checked;
  updates are yours (or an external watcher's, see "Skill updates").

---

## Tests and known limits

Local, no cost — run from the repository root:

```bash
uv run --no-project --with pytest --with pytest-xdist python -m pytest -q -p no:cacheprovider -n 8 --dist worksteal dev/hooks dev/tests deps/tests
dev/tests/check-setup.sh                                     # your Claude Code installation
```

The suite needs pytest; `uv run --with pytest --with pytest-xdist` brings both without an install, or use
`python3 -m pytest …` where they are installed. pytest-xdist runs it in eight worker processes (`-n 8`);
`--dist worksteal` moves queued tests to idle workers, which shortens the idle tail (a running test is not moved).
The tests do not depend on each other or on their order. Each works in its own temporary directory. git in the tests
never reads the machine's global or system config (hooks such as the push guard, `push.default`, identity):
`conftest.py` and `dev/tests/git_isolation.py` give every run its own. The machine tests,
which stop servers by port, take their ports from a range their test process holds alone among this user's test runs.
The locks are per user, so two users running the suite on the same host can claim the same range. Other servers in
tests keep the port the system gave them bound. Without `-n 8 --dist worksteal` the same suite runs serially.
`python3 -m unittest discover -s dev/tests -p "test_*.py"` also runs everything in `dev/tests`
without pytest in that python: the pytest-style modules run through `dev/tests/test_pytest_modules.py`, and the
tests that need pytest use a temporary `uv` venv (`dev/tests/pytest_support.py`). A parallel run takes about 3 to 4
minutes on 10 cores, a serial run about 19 minutes. Both take longer on a busy machine.

With a model — each run starts sessions with the `claude` CLI and uses your plan or API credit:

```bash
benchmarks/dev-analyzers/run.sh         # do the analyzers find five known production bugs?
sentry/tests/scenarios/run.sh           # 13 sentry decision scenarios
vibepolish/evals/run.sh                 # 6 executable vibepolish cases (git repos, real edits)
```

Limits: the scenarios check decisions on synthetic facts, not live systems. Model runs vary —
repeat a case before judging a change. The evidence check verifies consistency, not that evidence
is true. Codex support is written against Codex's documentation and runtime; the scenarios have so
far been run on Claude Code only.

---

## Contributing

Bug reports and suggestions are welcome as [issues](https://github.com/culfin/claude-skills-public/issues).
Every rule in these skills exists for a reason; if you want to change one, the most helpful thing
is to describe the situation it does not cover.

## Author

**Andreas Polzer**

## License

[MIT](LICENSE)

# Clarification — bundled round at run start, interview in rounds for architectural phases

The interview replaces only the conversation of `superpowers:brainstorming`; sizing, the written design and its builder check stay there.

## Procedure

1. **Read what exists:** ADRs under `docs/adr/`, existing specs from the Roadmap, the milestone goal.
   Whatever is decided there is not asked again.
2. **Gather facts yourself.** Anything that code, configuration or documentation can answer is
   looked up — never ask the user. A running search is an open prerequisite: only
   the questions that depend on it wait.
3. **Decision tree.** First list the phase's decisions as a tree, each with the decisions hanging off it. The **frontier** is every open decision whose prerequisites are
   settled. Each round asks the whole frontier, then recompute it.
   The tree visits each **checklist area** that applies — a decision from the user, a looked-up fact
   with its source, or "n/a: <why>":
   - roles and permissions; another account, organization or tenant; ids a caller supplies
   - limits and edge values (zero, cut-offs, maxima, repeated or reordered calls)
   - error and empty states
   - data lifecycle: create, change, delete, retention
   - domain conventions: units, rounding, naming, time zones
   - existing data and users
4. **Decisions in rounds** via `AskUserQuestion`: up to four mutually **independent**
   questions per call (more → further calls in the round). Each question
   changes what gets built, names the fact it rests on (`file:line`, doc or "today: …"),
   and offers 2–4 concrete options, each with its trade-off, the recommended one first with
   "(Recommended)". **Never as free text** with (a)/(b)/(c) — not even in the first round.
   If the round contains a question with a UI/UX side (definition in `companion.md`), the matching
   screen is shown **before the `AskUserQuestion` call** ("Show screen", building blocks in
   `companion-screens.md`); the options have the same names on the screen and in the dialog. Under
   `t3-team` the question text names `Screen: <page path>` (the lead shows it to the owner).
   **Core-rule phase** (`SKILL.md` 4a): the first question shows the `Domain model:` — Current and
   Intended side by side — and asks whether Intended is what the user means: "matches" or "differs"
   with the difference in their words, neither marked "(Recommended)": Intended is your draft, a
   recommendation invites a click-through. It asks about the rule, never a solution (a table design). Record the answer as `Confirmed: <who>, <date>`. Under t3-team the product role (via the
   project lead) confirms it.
5. **End:** only when the frontier is empty — every branch visited, every checklist area settled,
   nothing silently assumed. Summarize the decisions as a short list, one line per checklist area
   included, and have the user confirm it via `AskUserQuestion` ("Is this correct?"; the list in the question). If the user clicked
   through a round accepting only the recommendations and a later question depends on one of those
   answers, the summary explicitly names the most far-reaching of them.
6. **Hand-off to `superpowers:brainstorming`** with this note, followed by the list:

   > Clarification complete. Classification: architectural, with a written design. Skip the opening message; ask nothing answered below. The understanding is
   > confirmed — no playback. Show screens only with the `/dev` skill's "Show screen" (`companion.md`), only for
   > questions with a UI/UX side. Copy the list
   > into the spec as the section "Decisions from the interview". Every requirement in the spec traces
   > to one of these decisions or to a cited fact; anything else goes into a section "Assumptions" —
   > none stays silent. After the builder check, add the calls you made yourself to the phase's
   > `Decisions:` line in ROADMAP.md.

## Bundled round at run start

Foreseeable questions of a multi-phase run are asked once, up front, instead of halting each phase.

1. Read only the remaining phases' lines in ROADMAP.md, their `Decisions:` lines included —
   never their specs or plans. Collect the decisions that will clearly be needed and that only
   the user can make — with the same filter as above: facts are looked up, not asked.
2. Ask them in one round: up to four independent questions per `AskUserQuestion` call, recommendation
   first with "(Recommended)", each labelled with its phase. More than four → further calls right
   away, still before the first phase starts. Questions with a UI/UX side follow procedure step 4.
3. Record each answer in ROADMAP.md on the phase's `Decisions:` line (`state.md`) — unclaimed phases
   and the own only; phases another session claimed get no question and no line.
4. Nothing foreseeable → no round. Questions that only appear later (from a spec, a finding) are
   asked when they appear; an architectural phase still gets its interview, minus what is decided.

## ADRs

- **Criterion** — all three must hold: hard to reverse, surprising without context, result
  of a genuine trade-off. "Do not suggest again" decisions explicitly count.
- **When:** as soon as a decision from the interview meets the criterion, offer it via `AskUserQuestion`
  ("Record as ADR?").
- **Format:** `docs/adr/NNNN-title.md`, numbered consecutively (highest existing number + 1);
  create the directory only with the first ADR. Content: heading and one to three sentences
  (context, decision, reason). "Rejected alternatives" only if the rejection is not
  obvious.
- The spec references the ADRs that came out of its interview.

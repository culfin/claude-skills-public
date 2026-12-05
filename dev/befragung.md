# Clarification — bundled round at run start, interview in rounds for architectural phases

The interview replaces only the conversation of `superpowers:brainstorming`; sizing, the written design and its builder check stay there.

## Procedure

1. **Read what exists:** ADRs under `docs/adr/`, existing specs from the Roadmap, the milestone goal, a `Cause:` phase's entries
   (`quality-register.py list --key <key>`),
   the phase file's `## Interview`. Whatever is decided there is not asked again; an interrupted
   interview resumes at its recorded frontier.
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

   **Domain probes:** for each domain in `probes/domains.md` the phase touches (and the project's
   `.dev/probes.md`, if present), add its two or three most relevant probes to the tree.
4. **Decisions in rounds** via `AskUserQuestion`: up to four mutually **independent**
   questions per call (more → further calls in the round). Each question
   changes what gets built, names the fact it rests on (`file:line`, doc or "today: …"),
   and offers 2–4 concrete options, each with its trade-off, the recommended one first with
   "(Recommended)". **Never as free text** with (a)/(b)/(c) — not even in the first round.
   - A pure building choice the user will not see (an internal name, a library detail) also offers
     "You decide"; that answer is recorded as *delegated to the builder*, apart from the Assumptions.
   - The user picks "Other" to explain in their own words → your next message is one open question
     in plain text, no tool call; wait, the next `AskUserQuestion` comes after their answer.
   - The call right after an area's last answers opens with "More on <that area>, or next area?".
     Before it, update the checkpoint: the phase file's `## Interview` lists each settled area with
     its decisions (delegated ones marked) and the open frontier.
   - A new capability raised in the interview is not discussed: it goes to the spec's "Later" list
     and is offered as a ROADMAP.md backlog entry.
   A question with a UI/UX side shows its screen or prototype **before the `AskUserQuestion` call** (`companion.md`).
   **Core-rule phase** (`SKILL.md` 4a): the first question shows the `Domain model:` — Current and
   Intended side by side — and asks whether Intended is what the user means: "matches" or "differs"
   with the difference in their words, neither marked "(Recommended)": Intended is your draft, a
   recommendation invites a click-through. It asks about the rule, never a solution. Record the answer as `Confirmed: <who>, <date>`.
5. **The user ends the interview, never you.** When the frontier looks empty, ask via `AskUserQuestion`
   with the decisions as a short list in the question, one line per checklist area, each area that
   rests only on an assumption marked: "Done, write the spec" or "Keep asking" (an area may be named).
   Recommend "Keep asking" while any area rests only on an assumption, else "Done". "Keep asking" →
   the next round on that area, else on the weakest-covered ones. A child task asks its starter. If the user only clicked
   through recommendations, the summary names the most far-reaching one that later answers depend on.
6. **Hand-off to `superpowers:brainstorming`** with this note, followed by the list:

   > Clarification complete. Classification: architectural, with a written design. Skip the opening message; ask nothing answered below. The understanding is
   > confirmed — no playback. Show screens only with the `/dev` skill's "Show screen" (`companion.md`), only for
   > questions with a UI/UX side. Copy the list
   > into the spec as the section "Decisions from the interview", numbered `D-01`, `D-02`, … (tag
   > `[delegated]` or `[later]` where it applies), with "Later" for
   > capabilities moved out of scope. Every requirement in the spec traces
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
4. Nothing foreseeable → no round. Later questions are asked when they
   appear; an architectural phase still gets its interview, minus what is decided.
5. **A `Quality:` phase** (also via `/dev next <N>`) starts 4a with one such round of every open owner question
   (`quality-register.py list --questions`, P1 first); each answer → the `Decisions:` line of the phase
   it concerns (else its own), then `set <id> --status "answered: phase <N>"`.

## ADRs

- **Criterion** — all three must hold: hard to reverse, surprising without context, result
  of a genuine trade-off. "Do not suggest again" decisions explicitly count.
- **When:** as soon as a decision from the interview meets the criterion, offer it via `AskUserQuestion`
  ("Record as ADR?").
- **Format:** `docs/adr/NNNN-title.md`, numbered (highest existing + 1);
  create the directory only with the first ADR. Content: heading and one to three sentences
  (context, decision, reason). "Rejected alternatives" only if the rejection is not
  obvious.
- The spec references the ADRs that came out of its interview.

# Clarification — bundled round at run start, interview in rounds for architectural phases

The interview replaces only the conversation of `superpowers:brainstorming`; sizing, design and builder check stay there.

## Who decides

**The user decides** only what no spec, `Decisions:` line, ADR, criterion or existing behaviour settles, and only:

- **product** — what users notice: what they see, can do or pay
- **rule** — a domain, legal or privacy rule; a change to a decision or criterion
- **beyond dev** — `SKILL.md`, "Halt on Irreversible Actions"
- **access** — accounts, costs, credentials

**Everything else is your own call:** technique, tests, structure, order of work, documents,
small wording. Take the option you would recommend, record `own call: <what> — <why>` on the
`Decisions:` line, go on, name it in the finish.

## Procedure

1. **Read what exists:** ADRs under `docs/adr/`, existing specs from the Roadmap, the milestone goal, a `Cause:` phase's entries
   (`quality-register.py list --key <key>`),
   the phase file's `## Interview`. Whatever is decided there is not asked again; an interrupted
   interview resumes at its frontier.
2. **Gather facts yourself.** Anything code, configuration or documentation can answer is looked up, never asked. A running search is an open prerequisite: only questions that depend on it wait.
3. **Decision tree.** List the phase's decisions as a tree. The **frontier** is every open decision whose prerequisites are
   settled. Each round asks the whole frontier, then recomputes it. **Task:** one round, one report — a decision that
   hangs on another's answer goes along with its condition ("if a rest stays: …").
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
   questions per call (more → further calls). Each question
   changes what gets built, names the fact it rests on (`file:line`, doc or "today: …"),
   and offers 2–4 concrete options, each with its trade-off, the recommended one first with
   "(Recommended)". **Never as free text** with (a)/(b)/(c).
   - A pure building choice the user will not see also offers
     "You decide"; that answer is recorded as *delegated to the builder*, apart from the Assumptions.
   - The user picks "Other" to explain in their own words → your next message is one open question
     in plain text, no tool call; wait, the next `AskUserQuestion` comes after their answer.
   - The call right after an area's last answers opens with "More on <that area>, or next area?".
     Before it, update the checkpoint: the phase file's `## Interview` lists each settled area with
     its decisions (delegated marked) and the open frontier.
   - A new capability raised in the interview goes to the spec's "Later" list
     and is offered as a ROADMAP.md backlog entry, not discussed.
   A question with a UI/UX side is asked in its Visual Companion page (`runtime.md`), **not** via `AskUserQuestion`.
   **Core-rule phase** (`SKILL.md` 4a): the first question shows the `Domain model:` — Current and
   Intended side by side — and asks whether Intended is what the user means: "matches" or "differs"
   with the difference in their words, neither marked "(Recommended)". It asks about the rule, never a solution. Record the answer as `Confirmed: <who>, <date>`.
5. **Task:** the answers end the interview; what rests on an assumption is written down as one and named in the finish as a fact, never to be confirmed. **In the user's own chat the user ends the interview, never you.** When the frontier looks empty, ask via `AskUserQuestion`
   with the decisions as a short list in the question, one line per checklist area, each area that
   rests only on an assumption marked: "Done, write the spec" or "Keep asking" (an area may be named).
   Recommend "Keep asking" while any area rests only on an assumption, else "Done". "Keep asking" →
   the next round on that area, else on the weakest-covered ones. If the user only clicked
   through recommendations, the summary names the most far-reaching one that later answers depend on.
6. **Hand-off to `superpowers:brainstorming`** with this note, then the list:

   > Clarification complete. Classification: architectural, with a written design. Skip the opening message; ask nothing answered below. The understanding is
   > confirmed — no playback. Show screens only with the `/dev` skill's "Show screen" (`companion.md`), only for
   > questions with a UI/UX side. Copy the list
   > into the spec as the section "Decisions from the interview", numbered `D-01`, `D-02`, … (tag
   > `[delegated]` or `[later]` where it applies), with "Later" for
   > capabilities moved out of scope. Every requirement in the spec traces
   > to one of these decisions or to a cited fact; anything else goes into a section "Assumptions".
   > After the builder check, add the calls you made yourself to the phase's
   > `Decisions:` line in ROADMAP.md.

## Bundled round at run start

1. For each phase about to run (OpenBot lead: the next two free ones too) read its ROADMAP.md lines, `Decisions:`
   and spec, if any. Walk the checklist areas; collect what "Who decides" leaves to the user, look up facts.
2. Ask it in one round as in procedure step 4, each question labelled with its phase, dependent ones with their
   condition. A phase without a question starts at once, the others with their answers.
3. Record each answer on the phase's `Decisions:` line (`state.md`; lead: the brief); a phase another session claimed
   gets no question.
4. **Then the run works alone.** A later question needs a reason from "Who decides"; finish everything that does not
   hang on it first, then ask all open ones together.
5. **A `Quality:` phase** (also via `/dev next <N>`) starts 4a with one such round of every open owner question
   (`commands.md`, "Open questions"); an answer no other phase covers → its own `Decisions:` line.

## ADRs

- **Criterion** — all three must hold: hard to reverse, surprising without context, result
  of a genuine trade-off. "Do not suggest again" decisions explicitly count.
- **When:** as soon as a decision from the interview meets the criterion, offer it via `AskUserQuestion`
  ("Record as ADR?").
- **Format:** `docs/adr/NNNN-title.md`, numbered (highest existing + 1);
  create the directory only with the first ADR. Content: heading and one to three sentences; "Rejected alternatives" only if not obvious.
- The spec references the ADRs from its interview.

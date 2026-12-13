# Slim gate — opt-in

Only with ROADMAP.md frontmatter `defaults.gate: slim`. Replaces `gate.md`'s checklist and Steps A–C except Step B's triage (5); the rest stays.

1. **Deterministic checks first:** Step D; red → fix dispatch (Step B; not a round). **Green rule:** every test or guard
   script the project defines (`package.json` `test:*`/`check:*`/`guard*`, the jobs CI runs) that the diff
   can reach also runs at the gate commit. A red one is a gap for a fix round, never a note or a follow-up;
   pre-existing only with the same red run on the phase base (both runs as evidence). Still red after
   round 2 → `Open:`, `[!]`: a phase with a red test or guard is not done.
2. `gate-tier.py … --slim`: line 1 and `- …` as usual; its `+ <trigger>: <why> → <item>` lines add
   items (`gate.md` Step A rows, correctness only, criticals and at most 3 notes). Checklist: Step D's
   items, `Code review`, those items, summary, commit, headed `<!-- gate: slim; triggers: <… | none> -->`.
3. Commit, then in one message `Code review` — **exactly one fresh-context reviewer**, Claude Code's
   built-in `/code-review` (Skill `code-review`), args `high <phase base>...HEAD — review against the
   acceptance criteria and untagged `D-NN` decisions in <phase file or @spec: path>; correctness gaps only, no style, no hypothetical
   cases` — and the added items in parallel, **each its own Agent dispatch** with its `gate.md` Step A
   analyzer (fresh context, never the main session's own reading; evidence: the agent's `Result:` line —
   an item ticked without one is not done). No `code-review` → `gate.md`'s Spec checker without (b)
   and effect probe, evidence `substitute: <reason>`. Fill `Criteria:` from Step D's tests; an uncovered criterion is a gap. Similar-bugs scan only after a fixed critical (Codex first: `runtime.md`).
   **Every gate dispatch runs in the foreground** (`run_in_background: false`; parallel ones in one
   message): the gate waits for each; a headless run ends with the turn, unresumed.
4. **At most 2 fix rounds.** A round is one fix dispatch — an Agent, never the main session's own
   edits — whose prompt lists **every open in-spec critical** (finder — file:line — what) and the other
   in-spec gaps, plus `Fix review` (`/code-review high <reviewed sha>...HEAD`, and the items that found
   something), or a code change forced by red Step D (CI repair after the gate: `ci.md`). Every round
   counts: tick `round <k>: <result>; criticals: <C1 fixed, C2 open: <reason> | none>` — every critical the gate
   found so far, also the ones fixed in an earlier round; `none` only if no item found one — with
   `check-evidence.py mark`, which refuses round 3, a round without `criticals:` and an `open` without its reason. Still a gap after round 2 → **no third round**: push, open or keep the PR
   (`ci.md`), list each gap under `Open:`, leave `[!]`, halt for the user (child task: its starter). Only the
   owner lifts it, per round: its and each later round's evidence add `; approved round <k>: "<owner's
   words>" <YYYY-MM-DD>` (card: `card "<title>"`).
5. **A critical in a file the phase diff changes, or one that bypasses an acceptance criterion, is an
   in-spec gap** — also when pre-existing or on unchanged lines, and so is a weak test there (`gate.md` Step B): it goes into the next fix round, never
   a follow-up (a migration it needs is written; running it beyond dev stays a halt). Any other finding
   outside the spec, pre-existing one or unfixed note is **never a ROADMAP.md milestone or phase**: triage
   it and record it in the register as `gate.md` Step B's first bullets say (`quality-register.py add`; FP →
   `Not findings:`, Q → `add --class Q` as there; `cause rule:` → the cause phase).

The gate summary adds:

```markdown
- Gate: slim — triggers: <… | none>; rounds: <0|1|2|k>
- Criticals: <finder — file:line — fixed (round <k>) | open: <reason>; … | none>
- Open: <gap — file:line; … | none>
```

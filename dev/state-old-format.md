# State — old format (project not migrated)

Read when `state.md` points here.

Migrated ⇔ the empty marker `<prefix>.dev/.gitkeep` is on `origin/<main>` (`git cat-file -e
origin/<main>:<prefix>.dev/.gitkeep`, `<prefix>`: ROADMAP.md's directory; without `origin`, the local
`<main>` stands for `origin/<main>` everywhere). Until the user agrees to `state-check.py migrate`
(`next.md`, "State findings"), **all** phases keep the old format; the migrating session uses the
new one from its `migrate` commit on. Every write a step makes to `.dev/phase-<N>.md` goes to the
same-named place in STATE.md, reads too (`### Phase N` under `## Phases`, `## Quality Gate — Phase N`,
`## Handoff — <branch>`, position first); CI lines `- <sha> — Phase N <name>`, without status, under `## CI in background`, read there by
Milestone End step 0 and the repair checklist. Gate summary (`### Gate summary — Phase N`) and minors
(Blockers & Risks) stay in STATE.md; completion removes the phase's Quality Gate, `### Phase N` and
Handoff from it. A takeover replaces the `## Handoff — <branch>` heading instead of `Branch:`.

## Migration and phases left from the old format

- `migrate:` (before any other finding but `behind:`). The marker (top of this file) decides. Present (the project agreed) → run `migrate` for the own claim's parts without asking, commit `roadmap: migrate state to phase files`, then bring in `origin/<main>`: branch not pushed → `git rebase origin/<main>`, pushed → `git merge origin/<main>`; never a force-push. STATE.md conflict → take `origin/<main>`'s, rerun `migrate` for the own parts (it appends nothing twice), continue. Absent (until then `migrate:` counts every session's parts): offer `state-check.py migrate --dry-run` in the bundled round; only after the user's yes run `state-check.py migrate` on a fresh branch from `origin/<main>` (it creates the marker; no claim there, so no phase file reaches `<main>`), commit and bring it to `<main>` at once — own small PR or push, as the project allows — then bring in `origin/<main>` on the working branch as above and migrate its own parts, before the phase goes on. The migration changes `@state` once (STATE.md becomes code): ticked gate items of the own phase go stale — rerun them.
- `phase file missing:` at the claim of a `[!]` phase without a phase file in a migrated project (a phase left from the old format, or a gate run after its code was merged): it keeps `[!]` and gets `@claim:`; `Phase base:` is the parent of the phase's first commit (`git log` of its files, or the parent of its squash commit) and `Phase head: <sha>` its last commit; the file gets its Gate Checklist (`SKILL.md` 4d.2). Later phases' changes are not this phase's: with a `Phase head:` line, `gate-tier.py` and `floor-guard.py` run with `--root` on a worktree at that commit (`git worktree add --detach <tmp> <sha>`, removed afterwards), never on today's tree; Step A's diff file is `git diff <Phase base> <Phase head>`. The gate's own fixes land on today's tree: Fix review as usual, and a second `floor-guard.py --base <claim commit>` there.
- `orphan handoff:`, `long handoff:` → remove or shorten that block in the next STATE.md commit.

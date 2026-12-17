# Subagent model choice

**Name a model in every dispatch** (omitted: inherits the session model), **name a capable or critical tier's reason in `description`** (`Fix agent (attempt 3: F3)`, `Security review (critical: sign-in)`) **and end its prompt with `dispatch-footer.md`, verbatim (`$DEV_DIR` as its path).** Tiers (model/`effort`; `effort` where the tool has it, at most `high`): on a Claude host cheap = haiku/`low`, standard = sonnet/`medium`, capable = opus/`high`, critical = fable/`high` (no fable: opus), only for a **sensitive subject** (health, payroll, personnel data, sign-in/auth, permissions, payments, secrets, crypto), never UI, layout, test guards or a finding's severity:

| Role | Tier |
|---|---|
| Implementer | **cheap** when the plan gives every change in full (new files, exact edits, tests, commands); else **standard**; sensitive: **capable** allowed |
| Task review, Diff review, Spec checker, Performance review, Tech-Stack Review, Accessibility review, UX review, Polish review, other design reviews and subagents (`/dev ui`, design pass, taste), Explore and research, configured skills unless they say otherwise; Fix review and Similar-bugs scan in every round | **standard** |
| Security review | **capable**; sensitive: **critical** at Step A and `Security review — final`, **capable** in fix rounds |
| Fix agent (gate) | by attempt at the same finding (`gate.md`): 1 **standard**, 2 and 3 **capable**, sensitive 3 **critical** (`sensitive: <subject>` in `description`); a round takes its highest; at the cause (`Fix agent (cause: <finding>)`) **capable**, sensitive **critical** |
| Spec checker with `Domain model:`; `/dev debug`; root-cause pass | **capable**; sensitive: **critical** |
| Rule-decided work: triage or sorting by given rules; one edit across many files (translations, locators, renames) | Codex installed: `scripts/codex-task.sh`, then Claude's Diff review; never auth, secrets, migrations, data. Else, and a pure lookup: **cheap**; triage weighing content: **standard** |
| Shell runner (`runner.md`: given commands, a verdict back) | **cheap**; **Log triage** of a CI run or long log (it judges relevance): **standard** |
| Codex scripts | model, effort: `scripts/codex-config.py` |
| Build chain: Codex, Kimi (OpenCode Go) | Implementer, Fix agent attempts 1, 2, cause, not sensitive: first `scripts/build-chain.py`, `runtime.md` |
| Milestone End and pre-release full scans | **capable** |

**Fable runs, root-cause passes: 45 minutes at most, then an interim report** (findings, open hypotheses, next step).

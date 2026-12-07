# Subagent model choice

**Name a model in every dispatch** (omitted: inherits the session model) **and end its prompt with `dispatch-footer.md`, verbatim.** Tiers: on a Claude host cheap = haiku, standard = sonnet, capable = opus, critical = fable (no fable: capable), priciest: only where named:

| Role | Tier |
|---|---|
| Implementer | **cheap** when the plan gives every change in full (new files, exact edits, tests, commands); else **standard** |
| Task review, Diff review, Spec checker, Fix review, Similar-bugs scan, Performance review, Tech-Stack Review, Accessibility review, UX review, Polish review, other design reviews and subagents (`/dev ui`, design pass, taste), Explore and research, configured skills unless they say otherwise; Fix review and Similar-bugs scan in every round | **standard** |
| Security review | **capable**; **critical** if the phase touches sign-in, permissions, payments, crypto, secrets, health or personal data, or shared-data migrations, and in pre-release full scans |
| Fix agent (gate) | **standard**; **capable** from round 3; **critical** from round 4 or after a capable fix failed on that finding |
| Spec checker with `Domain model:`; `/dev debug` with the cause unproven after a capable pass | **critical** |
| Triage (issues, questions in packages) by given rules only; a pure lookup | **cheap**; triage weighing content: **standard** |
| Second opinion (gate, `codex-review.sh`) | Codex's default |
| Milestone End and pre-release full scans | **capable** |

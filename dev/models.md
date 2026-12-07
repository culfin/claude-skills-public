# Subagent model choice

**Name a model in every dispatch** (omitted: inherits the session model) **and end its prompt with `dispatch-footer.md`, verbatim.** Tiers: on a Claude host cheap = haiku, standard = sonnet, capable = opus:

| Role | Tier |
|---|---|
| Implementer | **cheap** when the plan gives every change in full (new files, exact edits, tests, commands); else **standard** |
| Task review, Diff review, Spec checker, Fix review, Similar-bugs scan, Performance review, Tech-Stack Review, Accessibility review, UX review, Polish review, other design reviews and subagents (`/dev ui`, design pass, taste), Explore and research, configured skills unless they say otherwise; Fix review and Similar-bugs scan in every round | **standard** |
| Security review | **capable** |
| Fix agent (gate) | **standard**; **capable** from round 3 |
| Triage (issues, questions in packages) by given rules only; a pure lookup | **cheap**; triage weighing content: **standard** |
| Second opinion (gate, `codex-review.sh`) | Codex's default |
| Milestone End and pre-release full scans | **capable** |

# dev/tests/test_dev_docs.py
"""Cross-file consistency of the /dev skill text that no other test covers."""
import os
import re
import unittest
from pathlib import Path

DEV = Path(__file__).resolve().parents[1]


def text(rel):
    return (DEV / rel).read_text()


class DevDocsTests(unittest.TestCase):
    def test_every_referenced_analyzer_exists(self):
        for f in ("gate.md", "SKILL.md", "commands.md", "dev-check.md", "execution.md"):
            p = DEV / f
            if not p.exists():
                continue
            for ref in re.findall(r"analyzers/([a-z0-9-]+\.md)", p.read_text()):
                self.assertTrue((DEV / "analyzers" / ref).exists(), f"{f} -> analyzers/{ref}")

    def test_no_product_team(self):
        for p in DEV.rglob("*.md"):
            self.assertNotIn("product team", p.read_text().lower(), str(p.relative_to(DEV)))

    def test_gate_fast_is_gone(self):
        for p in DEV.rglob("*.md"):
            self.assertNotIn("@gate: fast", p.read_text(), str(p.relative_to(DEV)))

    def test_checklist_names(self):
        g = text("gate.md")
        for name in ("Diff review", "Spec checker", "Fix review", "Similar-bugs scan",
                     "Typecheck + lint + tests", "Production Build", "E2E Tests",
                     "Gate summary (docs/gates/phase-N.md)", "Gate commit"):
            self.assertIn(f"- [ ] {name}", g)
        for name in ("Security review", "Tech-Stack Review: <stack id>", "Performance review",
                     "Accessibility review", "Taste pre-flight",
                     "UX review", "Polish review", "Second opinion: codex diff",
                     "Second opinion: codex fix"):
            self.assertIn(f"- [ ] {name}", g)
        # v4.14.0: Codex similar dropped (0 unique defects in the pilot); Codex diff and fix stay.
        self.assertNotIn("codex similar", g)
        for old in ("- [ ] /simplify", "- [ ] Change review", "- [ ] Bug hunt", "- [ ] CI status check",
                    "- [ ] Second opinion: codex security"):
            self.assertNotIn(old, g)

    def test_every_dispatched_role_has_a_model(self):
        m = text("models.md").lower()
        for role in ("diff review", "spec checker", "security review", "performance review",
                     "tech-stack review", "accessibility review", "similar-bugs", "fix agent",
                     "fix review", "implementer", "task review", "milestone"):
            self.assertIn(role, m, role)

    def test_model_tiers_for_triage_rounds_research_and_transcription(self):
        # Package H 2026-12-07: 492 dispatches in two days had no model (triage chunks, fix rounds, Explore).
        m = " ".join(text("models.md").split())
        # v4.45.0: rule-only triage goes to codex-task.sh where Codex is installed; else cheap as before.
        self.assertIn("Else, and a pure lookup: **cheap**; triage weighing content: **standard** |", m)
        self.assertIn("Explore and research", m)
        self.assertIn("Fix review and Similar-bugs scan in every round | **standard** |", m)
        self.assertIn("| Implementer | **cheap** when the plan gives every change in full (new files, exact edits, "
                      "tests, commands); else **standard**; sensitive: **capable** allowed |", m)
        self.assertIn("**Model hook** (`hooks/agent-model-check.py`, `SETUP.md`)", " ".join(text("runtime.md").split()))
        setup = (DEV.parent / "SETUP.md").read_text()
        self.assertIn('"matcher": "Agent|Task"', setup)
        self.assertIn("`$CLAUDE_CONFIG_DIR/settings.json`", setup)

    def test_critical_tier_only_for_named_cases(self):
        # Package H2 2026-12-07 (owner: "fable 5.2 ... für besonders schwere und kritische themen"): the costliest
        # model only for these rows; everything else keeps its tier.
        m = " ".join(text("models.md").split())
        self.assertIn("critical = fable", m)
        # v4.87.0 (owner 2026-12-14, "Fable nur für Heikles + Limit"): fable went to UI overlaps, test guards and
        # findings rated `critical`; the critical tier is now for the sensitive subjects only, effort at most high.
        self.assertIn("critical = fable/`high` (no fable: opus), only for a **sensitive subject** (health, payroll, "
                      "personnel data, sign-in/auth, permissions, payments, secrets, crypto), never UI, layout, test "
                      "guards or a finding's severity", m)
        # v4.107.0: fix-round reruns capable, fable at Step A and the final review (test_fable_security_only_…).
        self.assertIn("| Security review | **capable**; sensitive: **critical** at Step A", m)
        # v4.55.0: the tier follows the attempts on the same finding, not the round number (78 % of the fable
        # tokens of a week went to fix agents in round 4 and later; a new simple finding in round 5 got fable).
        self.assertIn("| Fix agent (gate) | by attempt at the same finding (`gate.md`): 1 **standard**, 2 "
                      "and 3 **capable**, sensitive 3 **critical** (`sensitive: <subject>` in `description`); a round takes its highest; "
                      "at the cause (`Fix agent (cause: <finding>)`) **capable**, sensitive **critical** |", m)
        self.assertIn("`description` `Fix agent (attempt 4: Task <N>)`, rounds 4–5",
                      " ".join(text("execution-waves.md").split()))
        self.assertIn("**name a capable or critical tier's reason in `description`** (`Fix agent (attempt 3: F3)`, "
                      "`Security review (critical: sign-in)`)", m)
        self.assertIn("| Spec checker with `Domain model:`; `/dev debug`; root-cause pass | **capable**; sensitive: "
                      "**critical** |", m)
        self.assertIn("(Security review: `models.md`)", " ".join(text("commands.md").split()))
        # v4.57.0: the hook enforces what models.md says (a fable dispatch names its reason; Explore is standard).
        r = " ".join(text("runtime.md").split())
        self.assertIn("or for `subagent_type: Explore`", r)
        # v4.65.0: the reasons live in models.md (pinned above); runtime.md points there.
        self.assertIn("fable without a sensitive subject, `effort` above `high` (`models.md`), a third fix of one `kind:` "
                      "(`gate.md`); denied → do what it says (no fable reason: `opus`).", r)

    def test_effort_follows_the_tier(self):
        # v4.48.0 (owner 2026-12-08: /dev picks model and effort per task): without a rule the agents left
        # `effort` out (the Agent tool sets it only when a skill asks). Effort by tier; a host without it omits it.
        m = " ".join(text("models.md").split())
        self.assertIn("Tiers (model/`effort`; `effort` where the tool has it, at most `high`): on a Claude host "
                      "cheap = haiku/`low`, standard = sonnet/`medium`, capable = opus/`high`, critical = "
                      "fable/`high` (no fable: opus)", m)
        self.assertNotIn("xhigh", m)  # v4.87.0: the hook allows it only for a sensitive Security review
        self.assertIn("`effort` likewise: only where the tool has it, else omitted.", " ".join(text("runtime.md").split()))

    def test_every_dispatch_ends_with_the_process_footer(self):
        # A subagent stopped foreign vitest workers by PID on a shared machine (2026-11-23, 2026-11-27).
        self.assertIn("end its prompt with `dispatch-footer.md`, verbatim", text("models.md"))
        self.assertEqual(text("dispatch-footer.md").strip(),
                         "Never stop or signal a process you did not start in this session; "
                         "to clean up, stop only PIDs you recorded at start.\n"
                         "Delete only files and directories you created in this session and recorded "
                         "(e.g. the path `mktemp` returned); never use globs or wildcards on shared locations "
                         "such as /tmp, /var/folders, $TMPDIR, or a worktree you did not create.\n"
                         # v4.84.0: a subagent's cache lives 5 minutes, a longer wait writes it anew. The quotes keep
                         # `&&` and pipes inside the run.
                         "A command that may take over 4 minutes: `python3 \"$DEV_DIR/scripts/long-run.py\" -- '<command>'` "
                         "(Bash `timeout` 300000), then the `wait` call it prints until it says `exit`. "
                         "No wait loop of your own.")
        self.assertIn("verbatim (`$DEV_DIR` as its path)", text("models.md"))  # a subagent's shell has no $DEV_DIR
        self.assertIn("then `dispatch-footer.md` without its last line", text("runner.md"))  # its ten minutes stay
        self.assertIn("Subagents wait as `dispatch-footer.md` says.", " ".join(text("runtime.md").split()))
        self.assertTrue((DEV / "scripts" / "long-run.py").is_file())

    def test_slim_gate_dispatches_its_items_and_keeps_guards_green(self):
        # Owner 27.11.2026 ("Schlank plus Sicherheitsprüfer"): replays showed slim items ticked from the main
        # session's own reading (0/3 security dispatches) and a phase done with `test:parity` red.
        s = " ".join(text("gate-slim.md").split())
        self.assertIn("**each its own Agent dispatch** with its `gate.md` Step A analyzer", s)
        self.assertIn("an item ticked without one is not done", s)
        self.assertIn("a phase with a red test or guard is not done", s)
        self.assertIn("**Plans, trials, money and tenancy.**", text("analyzers/security.md"))

    def test_slim_gate_fixes_pre_existing_criticals_in_changed_files(self):
        # Owner 28.11.2026: a replay filed a pre-existing critical in a changed file (direct create stays
        # unlocked) as a follow-up instead of fixing it; eval old 1/3, new 3/3.
        s = " ".join(text("gate-slim.md").split())
        self.assertIn("**A critical in a file the phase diff changes, or one that bypasses an acceptance "
                      "criterion, is an in-spec gap** — also when pre-existing or on unchanged lines", s)
        self.assertIn("it goes into the next fix round, never a follow-up", s)
        # Owner 28.11.2026: the replay did round 1 itself and left the second critical out without a reason.
        self.assertIn("build chain/Agent, never the main session's own edits", s)
        self.assertIn("**every open in-spec critical**", s)
        self.assertIn("- Criticals: <finder — file:line — fixed (round <k>) | open: <reason>", s)
        self.assertIn("also the ones fixed in an earlier round; `none` only if no item found one", s)
        # Replay 28.11.2026: a background fix agent ended a headless run before the gate (eval old 0/3, new 3/3).
        self.assertIn("**Every gate dispatch runs in the foreground** (`run_in_background: false`", s)
        g = " ".join(text("gate.md").split())
        self.assertIn("as parallel foreground Agent subagents", g)
        self.assertIn("go to one foreground fix dispatch", g)
        # Owner 29.11.2026: replays built planned tasks in the main session without a trace; the ledger names the path.
        x = " ".join((text("execution.md") + text("execution-waves.md")).split())
        self.assertIn("Task 5: built inline — <reason> (main session; limits: `gate.md` Path; docs-only, generated: name the files)", x)
        # Owner 30.11.2026: large or security phases build inline only for the listed reasons (check-evidence.py).
        g2 = " ".join(text("gate.md").split())
        # v4.66.0: every tier (a lead built and fixed a whole phase itself).
        self.assertIn("- Path: <n> dispatched, <n> built inline (<reasons>) | no plan — inline only "
                      "`docs-only`, `generated`, `revert`, `no-agent: no subagent tool`", g2)

    def test_security_review_ignores_the_tier(self):
        g = text("gate.md")
        t = text("tech-stack-triggers.md")
        self.assertIn("either tier**, whenever its trigger matrix", g)
        # v4: gate.md Step A is the only source for tiers; the trigger file names files, not tiers.
        self.assertIn("when each review runs (tier, phase type)", t)
        self.assertNotIn("large tier", t)
        self.assertIn("| A | Security review | Either tier, when the security trigger matrix matches", text("dev-check.md"))

    def test_diff_review_is_self_contained(self):
        d = text("analyzers/diff-review.md")
        self.assertIn("## Sweep", d)
        self.assertNotIn("analyzers/bugs.md", d)

    def test_gate_uses_the_scripts(self):
        g = text("gate.md")
        for s in ("gate-tier.py", "ci-watch.sh", "check-evidence.py"):
            self.assertIn(s, g)
        self.assertIn("ci-watch.sh", text("ci.md"))

    def test_skill_md_has_no_confirmation_stops(self):
        s = text("SKILL.md")
        self.assertNotIn("AskUserQuestion: Start next phase", s)
        self.assertIn("execution.md", s)
        self.assertLess(len(s.splitlines()), 400)

    def test_skill_md_agrees_with_gate(self):
        s = text("SKILL.md")
        for old in ("5a–5k", "5c-v", "[ ] /simplify", "CI status check", "Change review",
                    "Invoke `verification-before-completion`"):
            self.assertNotIn(old, s, old)

    def test_execution_uses_scripts_and_limits(self):
        e = (text("execution.md") + text("execution-waves.md"))
        for s in ("waves.py", "load-ok.sh", "isolation", "at most 5", "task-reviewer-prompt.md",
                  "Ruling: <decision> — <why> — <cost if\nwrong>", "a choice `befragung.md` leaves to the user"):
            self.assertIn(s, e)

    def test_run_blocks_in_state_and_befragung(self):
        st = text("state.md")
        for s in ("## Handoff", "## CI", "Decisions:"):
            self.assertIn(s, st, s)
        self.assertIn("## Bundled round at run start", text("befragung.md"))

    def test_ponytail_ideas_present(self):
        d = text("analyzers/diff-review.md")
        for s in ("stdlib:", "yagni:"):
            self.assertIn(s, d)
        self.assertIn("standard library", (text("execution.md") + text("execution-waves.md")))
        self.assertNotIn("ponytail", d.lower())

    def test_agent_skills_ideas_present(self):
        self.assertIn("floor-guard.py", text("gate.md"))
        for f in ("SKILL.md", "commands.md"):
            self.assertIn("rollback", text(f).lower(), f)
        self.assertIn("UNVERIFIED", text("stack/docs.md"))
        b = " ".join(text("befragung.md").split())
        # Owner 30.11.2026: the interview runs to an empty frontier and the user decides when it ends.
        self.assertIn("**In the user's own chat the user ends the interview, never you.**", b)
        # Owner 13.12.2026: a task asks once, then works alone; nobody sits in its chat to end anything.
        self.assertIn("**Task:** the answers end the interview; what rests on an assumption is written down as one and named in the finish as a fact, never to be confirmed.", b)
        self.assertIn("**Task:** one round, one report — a decision that hangs on another's answer goes along with its condition", b)
        self.assertIn('"Done, write the spec" or "Keep asking"', b)
        self.assertIn("each area that rests only on an assumption marked", b)
        self.assertIn("goes into a section \"Assumptions\"", b)
        # Owner 30.11.2026 (P4): numbered decisions, plan coverage before the commit, decisions as gate criteria.
        self.assertIn("numbered `D-01`, `D-02`, … (tag", b)
        sk = " ".join(text("SKILL.md").split())
        self.assertIn('scripts/check-decisions.py" <spec> <plan>` (every untagged `D-NN` cited) exits 0 before you commit the plan', sk)
        self.assertIn("untagged `D-NN` count as criteria", " ".join(text("gate.md").split()))
        self.assertIn("acceptance criteria and untagged `D-NN` decisions", " ".join(text("gate-slim.md").split()))
        # Owner 30.11.2026 (P3): the interview writes a checkpoint per area and resumes from it.
        self.assertIn("the phase file's `## Interview`. Whatever is decided there is not asked again", b)
        self.assertIn("update the checkpoint: the phase file's `## Interview` lists each settled area", b)
        # Owner 30.11.2026 (P2): domain probes, loaded only for the domains a phase touches; project probes optional.
        self.assertIn("**Domain probes:** for each domain in `probes/domains.md` the phase touches", b)
        self.assertIn("`.dev/probes.md`, if present", b)
        probes = text("probes/domains.md")
        for domain in ("Multi-tenant", "Auth and sessions", "Scheduling", "Units, measurement and rounding",
                       "Payments, plans and trials", "Files and uploads", "Notifications", "APIs and pagination",
                       "Data import and export"):
            self.assertIn(f"## {domain}", probes)
        # Owner 30.11.2026 (P1): scope guard, more-or-next per area, delegated choices, freeform follow-up.
        for phrase in ('"You decide"', "*delegated to the builder*", "one open question in plain text, no tool call",
                       '"More on <that area>, or next area?"', 'goes to the spec\'s "Later" list'):
            self.assertIn(phrase, b)
        for p in DEV.rglob("*"):
            rel = p.relative_to(DEV).parts  # hidden dirs (.pytest_cache) are tool artefacts
            if p.is_file() and not {"tests", "__pycache__"} & set(rel) and not any(x.startswith(".") for x in rel):
                body = p.read_text(errors="ignore").lower()
                for name in ("ponytail", "dietrichgebert", "addyosmani/agent-skills"):
                    self.assertNotIn(name, body, str(p.relative_to(DEV)))


    def test_milestone_end_pending_marker(self):
        for f in ("SKILL.md", "commands.md", "state.md"):
            self.assertIn("Milestone End pending:", text(f), f)

    def test_final_review_fixes(self):
        # Phase base recorded at phase start; repair checklist read separately; no skill edits from a project.
        for f in ("SKILL.md", "state.md", "gate.md"):
            self.assertIn("Phase base:", text(f), f)
        g = text("gate.md")
        self.assertIn("--before-commit --repair", text("ci.md"))
        self.assertNotIn("pre-v3 checklist", g)  # v4: no rebuild of v2 checklists
        self.assertNotIn("add the pattern to `gate-tier.py`", g)
        self.assertIn("rerun the tier with `--gate full`", g)
        self.assertIn("Spec checker, Performance review", text("models.md"))  # Similar-bugs: own clause

    def test_v3_1_state_claims_probe_security(self):
        s, g, st = text("SKILL.md"), text("gate.md"), text("state.md")
        self.assertIn("state-check.py", s)
        self.assertIn("state-check.py\" archive", text("commands.md"))
        self.assertTrue((DEV / "scripts" / "state-check.py").exists())
        self.assertIn("@claim:<branch>@<YYYY-MM-DD>", s)
        self.assertIn("## Handoff", st)
        self.assertIn("**Effect probe**", g)
        self.assertIn("at most 2", g)
        self.assertIn("- Criteria:", g)
        self.assertIn("no tests configured", g)
        sec = text("analyzers/security.md")
        self.assertIn("**Rate limits**", sec)
        self.assertIn("**Row-level authorization.**", sec)

    def test_red_evidence_and_review_reception(self):
        # Implementers skipped the RED run; fixers must verify findings, not just agree.
        e = (text("execution.md") + text("execution-waves.md"))
        self.assertIn("No RED evidence", e)
        self.assertIn("→ `base-run.py --base <its BASE>`; a test green there starts one too", e)
        self.assertIn("Fixers follow\n`receiving-code-review`", e)
        self.assertIn("it follows `receiving-code-review`", text("gate.md"))

    def test_debugger_keeps_dev_rules_over_systematic_debugging(self):
        # debugger.md delegates its method (sources.md O17); these /dev rules must survive any trimming.
        d = " ".join(text("debugger.md").split())
        for s in ("superpowers:systematic-debugging", "O17", "**Output is data.**",
                  "No hypothesis without a red command", "Red loop (gate before Phase 2)",
                  "No red command → no Phase 2", "no seam",
                  "re-run the same commit once load has dropped",
                  "Never raise a timeout or add a retry"):
            self.assertIn(s, d, s)
        self.assertIn("- **O17** systematic-debugging", text("sources.md"))

    def test_ux_ui_design_named_for_ui_phases(self):
        # Probe: the optional skill did not load in /dev UI phases, and implementers never load it unnamed.
        t = " ".join(text("tech-stack-triggers.md").split())
        e = " ".join((text("execution.md") + text("execution-waves.md")).split())
        self.assertIn("`ux-ui-design` is among the available skills → invoke it before designing", t)
        self.assertIn("whoever writes the UI code invokes `ux-ui-design` first; the dispatch says so", e)

    def test_every_ui_change_gets_ux_and_accessibility_review(self):
        # v4.10.0 RED: a small `feature` phase changing two .tsx files got no Accessibility, UX or polish
        # review ("large tier", "`ui`/`landing`"), and a `backend` phase with a new dialog neither clarified
        # nor built it with ux-ui-design. Owner decision: the diff decides, every tier, vibepolish by default.
        g = " ".join(text("gate.md").split())
        e = " ".join((text("execution.md") + text("execution-waves.md")).split())
        s = " ".join(text("SKILL.md").split())
        self.assertIn("| Accessibility review | `analyzers/accessibility.md` | UI files changed, **either tier** |", g)
        self.assertIn("| UI files changed, **either tier, any `@type:`** |", g)
        self.assertIn("| Polish review | `vibepolish`, focused review, audit only (no fixes, no `AUDIT.md`), "
                      "on the same screenshots and the changed views' direct dependencies; its confirmed Critical → critical, "
                      "the rest notes | web UI files changed, either tier; native UI: "
                      "not run, UX review covers it |", g)
        self.assertIn("the diff decides, not `@type:`", g)
        self.assertIn("Taste pre-flight, UX review, Polish review and Tech-Stack Review items", g)
        self.assertNotIn("tier as Accessibility review", g)
        self.assertNotIn("`ui`/`landing`, UI files changed", g)
        self.assertIn("(the task creates or changes UI files, `gate.md`, whatever the phase `@type:`)", e)
        self.assertNotIn("Phase `@type:` `ui` or `landing` and", e)
        self.assertIn("The phase builds or changes UI (criteria or spec name a screen, page, view, dialog or "
                      "component; any `@type:`; then `--ui` in every step) and `ux-ui-design` is available → invoke it in planning mode", s)
        self.assertIn("Polish review", text("models.md"))

    def test_phase_file_holds_per_phase_state(self):
        # v4: per-phase state lives in .dev/phase-<N>.md (line 1 `Branch:`); STATE.md keeps only shared parts.
        st = text("state.md")
        self.assertIn("`.dev/phase-<N>.md`", st)
        block = st.split("## Phase file", 1)[1].split("```markdown", 1)[1].split("```", 1)[0]
        self.assertTrue(block.lstrip().startswith("Branch: "), block[:40])
        for s in ("## Position", "Phase base:", "Acceptance criteria:",
                  "## Quality Gate — Phase", "## CI", "## Handoff", "## Traps"):
            self.assertIn(s, block, s)
        shared = st.split("## STATE.md — shared", 1)[1]
        for s in ("## Core Value", "## Constraints", "## Requirements", "## Blockers & Risks",
                  "Milestone End pending:"):
            self.assertIn(s, shared, s)
        self.assertNotIn("Decisions:", block)
        self.assertNotIn("## Decisions", st)
        self.assertIn("  - Decisions: <answers> (<YYYY-MM-DD>)", st)
        self.assertIn("## Old format (not migrated)", st)
        self.assertIn("`- <sha> — Phase N <name>`, without status", text("state-old-format.md"))
        ci = block.split("## CI", 1)[1].split("##", 1)[0]
        self.assertRegex(ci, r"\n- [0-9a-f]{7,40}\n", ci)  # SHA only, never a status
        self.assertIn('"Old format"', text("SKILL.md"))
        # CI status lives untracked in the git common dir; gate files carry no `Branch:` (no ownership rules).
        self.assertNotIn("Branch: <branch>", st)
        g = text("gate.md")
        gate_block = g.split("## Gate summary", 1)[1].split("```markdown", 1)[1].split("```", 1)[0]
        self.assertTrue(gate_block.lstrip().startswith("## Gate summary — Phase N"), gate_block[:40])
        self.assertNotIn("A line belongs to the `Branch:` of its file", g)
        # v4: CI in background and CI repair live in ci.md, not in gate.md.
        c = text("ci.md")
        self.assertNotIn("## CI in background", g)
        self.assertIn("a status never goes into a tracked file", " ".join(c.split()))
        self.assertIn("$(git rev-parse --git-common-dir)/dev-ci/<sha>", st)
        cj = " ".join(c.split())
        # One repair rule, derived from git: own = the SHA's file is changed on this branch (survives rebases).
        self.assertIn("a SHA is **own** if the file it stands in (`.dev/phase-<N>.md` or `docs/gates/phase-<N>.md`) "
                      "appears in `git diff --name-only origin/<main>...HEAD`", cj)
        self.assertNotIn("merge-base", cj)
        self.assertIn("The session repairs own SHAs, only reports others", cj)
        self.assertIn("Milestone End and Pre-Release Review (one session; Milestone End also starts on its own "
                      "after the last phase) repair every", cj)
        self.assertNotIn("user-started", cj)
        self.assertIn("a status after the SHA (written by earlier /dev versions) is ignored; "
                      "`→ repaired in <sha>` is not a status", cj)
        self.assertIn("**Repairing a red CI SHA of a phase, closed or not.**", c)
        self.assertNotIn("Milestone End (it runs once)", cj)
        self.assertNotIn("phase file `Branch:` = current", cj)
        self.assertNotIn("closed phase", " ".join(st.split()))
        self.assertIn("the migrating session uses the new one from its `migrate` commit on", " ".join(text("state-old-format.md").split()))
        sk = text("SKILL.md")
        # v4.17.0: the handling of each state-check finding lives in next.md, "State findings".
        cm = " ".join((text("next.md") + text("state-old-format.md")).split())
        self.assertIn('"State findings" — `behind:` first, `migrate:` next', sk)
        self.assertIn("`git cat-file -e origin/<main>:<prefix>.dev/.gitkeep`", cm)
        self.assertIn("Present (the project agreed) → run `migrate` for the own claim's parts without asking", cm)
        self.assertLess(cm.index("`behind:` first"), cm.index("`migrate:` next"))
        self.assertIn("No marker `<prefix>.dev/.gitkeep` on `origin/<main>`", sk)
        self.assertIn("STATE.md conflict → take `origin/<main>`'s, rerun `migrate` for the own parts", cm)
        self.assertIn("save (unless already there) and delete as the finding says", cm)
        self.assertIn("state-check.py migrate", text("state-old-format.md"))
        for p in DEV.rglob("*.md"):
            if "tests" in p.relative_to(DEV).parts:
                continue
            body = p.read_text()
            for old in ("## Current Position", "Current Position", "## Progress", "Last activity"):
                self.assertNotIn(old, body, f"{p.relative_to(DEV)}: {old}")
        s = text("SKILL.md")
        for finding in ("migrate:", "orphan phase file:", "phase file missing:", "phase file invalid:",
                        "branch mismatch:"):
            self.assertIn(finding, cm, finding)
        self.assertIn("roadmap: pause Phase N`", text("commands.md"))
        self.assertIn("docs/gates/check-<YYYY-MM-DD>-<branch slug>.md", text("dev-check.md"))
        self.assertNotIn("never collide", text("dev-check.md"))
        self.assertIn("Every write a step makes to `.dev/phase-<N>.md` goes to the same-named place", " ".join(text("state-old-format.md").split()))
        self.assertIn("never\nunder another session's claim", st)
        self.assertIn("bring it to `<main>` at once", cm)
        self.assertNotIn("by owner (`gate.md`", s)
        self.assertNotIn("of another live branch: read only", text("gate.md"))
        self.assertIn("as traps for this phase", s)
        self.assertIn("appends to the file", text("dev-check.md"))
        self.assertIn("`## Abandoned`", cm)
        self.assertNotIn("before v3 →", text("gate.md"))

    def test_brag_is_gone(self):
        self.assertFalse((DEV / "brag.md").exists())
        for p in DEV.rglob("*.md"):
            if "tests" in p.relative_to(DEV).parts:
                continue
            self.assertNotIn("brag.md", p.read_text(), str(p.relative_to(DEV)))

    def test_no_debug_auto_trigger_and_check_precondition_single_home(self):
        self.assertNotIn("unexplained build/test failure", text("commands.md") + text("SKILL.md"))

    def test_openbot_flow(self):
        # OpenBot is the parallel host: /dev parallel starts tasks, a child task never asks the user,
        # background runs wake it, /dev status shows the worktree overview.
        r = " ".join(text("runtime.md").split())
        self.assertNotIn("orca", r.lower())
        self.assertIn("## OpenBot", r)
        # OpenBot runs 04.-06.12.2026: every turn end of a task is a task report (838 seen); 66 % of the
        # reports were "I'm waiting …", and 590 foreground sleep loops polled the task's own background output.
        self.assertIn("each turn end is a task report to the starter; a background run's end starts the next turn", r)
        self.assertIn("So end a turn only with `DONE` or `QUESTION` and wait inside it", r)
        self.assertIn("the turn ends with `WAIT <what>, ~<min> min`", r)
        self.assertIn("Never a `sleep` or polling loop or `openbot.await_event` in a task", r)
        self.assertIn("**CI after the push** is waited for in the task: `merge-when-green.py --repo <worktree> --pr <n> "
                      "--dry-run` via `long-run.py` until `would merge`, then `DONE` with `CI <sha> green`", " ".join(r.split()))
        self.assertIn("`run_in_background`, `timeout` 7200000", " ".join(text("openbot-lead.md").split()))
        self.assertIn("an OpenBot task starts none, `runtime.md`)", " ".join(text("ci.md").split()))
        self.assertIn("### Child tasks", r)
        hint = text("SKILL.md").split("**Context hint.**", 1)[1].split("\n\n", 1)[0]
        self.assertIn('As a child task: `runtime.md`, "Child tasks" instead.', hint)
        for f in DEV.rglob("*"):
            if f.suffix in (".md", ".py") and "tests" not in f.parts:
                self.assertNotRegex(f.read_text(), r"\bt3[_/-]|\bT3\b|html_preview|link_pull_request", str(f))
        c = text("companion.md")
        self.assertIn("`openbot.html_render`", c)
        self.assertIn("`Screen: <page path>`", c)  # the starter shows a child task's screen to the user
        for gone in ("companion.sh", "?key=", "alive check", "DEV_COMPANION"):
            self.assertNotIn(gone, c)
        for f in DEV.glob("*.md"):
            self.assertNotIn("orca", f.read_text().lower(), f.name)

    def test_ci_repair_record_order(self):
        # v4.40.1: a repair run amended its own SHA into the repair commit (the SHA changes with every amend).
        c = " ".join(text("ci.md").split())
        self.assertIn("Then the `[gate-pass]` commit that closes the repair (and deletes the phase file) is `<new sha>`; after it, its own commit writes "
                      "`- <new sha>` and turns the old line into `- <sha> → repaired in <new sha>` — never `--amend` "
                      "(it changes the SHA); both go out in one push, the watcher on `<new sha>` (step 2).", c)

    def test_questions_always_with_options(self):
        # Owner 2026-12-06 verbatim: "Stell mir alle Fragen immer mit Auswahl Möglichkeiten." A lead repeated the
        # open questions on "what now?" as a table with recommendations instead of a choice.
        r = " ".join(text("runtime.md").split())
        self.assertIn("Who asks the user: the chat the user reads, always with options — AskUserQuestion (OpenBot: "
                      "`openbot.ask_user`), recommended first with \"(Recommended)\" — never as plain chat text or a "
                      "table, also when repeating or summing up open questions.", r)
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("**Ask the owner** the rest with options as `runtime.md` says (each card", lead)
        # v4.102.0: "what now?" repeats them via the overview's "Open questions" (its first bullet).
        self.assertIn('"what now?", "what is open?"** — read only', lead)

    def test_full_design_check_and_triage(self):
        # Package D, owner 2026-12-06 verbatim: "in zukunft diese vorschläge selber einarbeiten wenn sie sinnvoll
        # sind, mir nur unsichere zur entscheidung vorlegen." Baseline: safe findings 3/3, uncertain ones 0/3
        # (applied silently or parked), a UI PR without the check merged 0/3 caught.
        idx = " ".join(text("design/INDEX.md").split())
        for needle in ("**Full design check** (each finished view or tab; gate item \"Design check\")",
                       "`ux-ui-design` Review mode, break-ui, fix-layout-shift (web); choreograph, gestures, pick-ui-library",
                       "uncertain = taste, against `Decisions:`, an ADR or the design system, changes domain content, terms or logic (a state's hint or button is UI), or large",
                       "go to the owner now in one question, recommendation first (a task: `QUESTION`)",
                       "The run fixes every other finding itself, with evidence"):
            self.assertIn(needle, idx)
        g = " ".join(text("gate.md").split())
        self.assertIn("- [ ] Design check", text("gate.md"))
        self.assertIn("| Design check | `design/INDEX.md`, \"Full design check\"", g)
        self.assertIn("a finding against one is FP, in the Design check a question", g)
        self.assertIn("UI files but no checked `Design check` in the gate record → back to the task",
                      " ".join(text("openbot-lead.md").split()))
        self.assertIn("safe findings (triage: `design/INDEX.md`) are fixed without asking", " ".join(text("ui-review.md").split()))
        self.assertIn("uncertain findings (triage: `design/INDEX.md`) only after the user approves them",
                      " ".join(text("commands.md").split()))

    def test_ui_audit_only_still_shows_the_screen(self):
        # Project agent 2026-12-10: an audit-only `/dev ui` ("only review, no code change", report to a path) showed
        # no screen: no audit mode, a child task ending with a plain report had no way to pass the page, and the
        # page with embedded PNGs was too large for html_render.
        ui = " ".join(text("ui-review.md").split())
        for needle in ("**Audit only**", "steps 1–4 in full, both **Show screen** steps included",
                       "A report path in the brief replaces `UI-REVIEW.md`",
                       "no steps 5–6, no commit question", "an active phase still wins",
                       "**A child task** ends step 4 (audit only too) with the `QUESTION` line (`runtime.md`; phase name: "
                       "`UI review — <scope>`; `owner: product`) carrying `Screen: <page path>`",
                       "after step 6 the `DONE` carries the Before/After page", "never with a report alone"):
            self.assertIn(needle, ui)
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("a `/dev ui` task's step-4 report (`QUESTION`, or `DONE` with no PR) without `Screen: <page path>` → back "
                      "(`ui-review.md`)", lead)
        self.assertIn("such a `DONE` with it: show the page (`companion.md` step 3), `openbot.close_task`, `--status closed`", lead)
        self.assertIn("a `Screen:` page as `companion.md` step 3 shows it", lead)
        c = " ".join(text("companion.md").split())
        self.assertIn("A page over 40 KB (`screen-page.py` says so; a `Screen:` page from a task: its file size) is too large for it: copy it where the host attaches "
                      "files from (OpenBot: the agent's folder or Shared) and attach it with `openbot.attach_files_to_response`", c)

    def test_large_draft_is_a_prototype(self):
        # Owner 2026-12-05: a large UI draft is a clickable prototype in the real project, a small one stays a
        # screen in the chat; never for plans or lists. The dev machine's hostname stays in the project's AGENTS.md.
        c = " ".join(text("companion.md").split())
        for needle in ("**Large** = the user must click to judge it: a whole page, two or more tabs or views, or a flow of two or more steps",
                       "Smaller (a component, a card, variants side by side, one state): a screen as above",
                       "**Never on a screen or prototype — always in the chat:**",
                       "reachable only in dev/local builds, from the project's real UI components, theme and fonts",
                       "no writes (save, send, upload do nothing), no real personal data",
                       "--host 0.0.0.0 --port <port>", "port from `machine.py port take <repo> --holder <branch> --link`",
                       "hostname from the project's AGENTS.md", "what to click", "wire it into the real implementation",
                       "never rebuild", "Remove the prototype route or flag"):
            self.assertIn(needle, c)
        # Package D, owner 2026-12-06 verbatim: "Bitte nenne immer die URL, unter der der Prototyp im Browser
        # verfügbar ist …" — detached server on the configured host and port, checked before every mention.
        for needle in ("**Serve** detached (outlives the session)", "`--keep <port>`: entries expire after 12 h",
                       "`nohup <dev command> --host 0.0.0.0 --port <port>", "**Send** the link in every report on it",
                       "First `curl -s -o /dev/null -w '%{http_code}' <link>`: not 200 → restart as in 3; still not → say so, no dead link",
                       # v4.40.1: opus waited for the restarted server with `sleep` loops (0/3); wait in one foreground call.
                       "After a start, wait in the foreground with `curl --retry 30 --retry-connrefused --retry-delay 1 -sf -o /dev/null <link>`, never a `sleep` loop",
                       "for the `DONE`'s `URL: <link>` (checked as in 4) until the merge"):
            self.assertIn(needle, c)
        lead = " ".join(text("openbot-lead.md").split())
        # v4.77.0: what a link in a report asks of the lead and when its server stops is `lead-register.py`'s output.
        self.assertIn("`Warning:` and link lines", lead)
        self.assertIn("stays up until the lead releases it", " ".join(text("runtime.md").split()))
        self.assertIn("is asked in its Visual Companion page (`runtime.md`), **not** via `AskUserQuestion`",
                      " ".join(text("befragung.md").split()))

    def test_child_task_followups(self):
        # v4.12.2 RED (16.11.2026): a session with an unreachable lead asked the absent user (2/2); a
        # context-full follow-up child started from main without the old branch's 9 commits;
        # `/dev parallel 3` on <main> also handed off Phase 4; Orca words survived outside runtime.md.
        r = " ".join(text("runtime.md").split())
        # 2026-12-06: the named-lead route (`lead: <name>`, SendMessage) was never used in OpenBot runs; struck.
        self.assertNotIn("`lead: <name>`", r)
        self.assertIn("context full on <branch>; PR <url|none>; open next <step>, CI <sha|none>", r)
        self.assertIn("The lead goes on in a new task (`openbot-lead.md`)", r)
        lead = " ".join(text("openbot-lead.md").split())
        # A context-full child's successor reuses its worktree, no remove-and-re-add.
        # (v4.77.0: `lead-register.py report` prints it, pinned in test_lead_register.py.)
        self.assertNotIn("adds a fresh one", lead)
        # v4.12.4 RED: a child starts at its worktree root; with ROADMAP.md in a subfolder
        # `/dev next <N>` there stops with "No ROADMAP.md found".
        self.assertIn("ROADMAP.md not at the repo root: `cd <its directory>, then /dev next <N>`", lead)
        self.assertNotIn("workspace card", r)
        self.assertNotIn("(Status, Session Start)", r)
        cm = " ".join((text("next.md") + text("state-old-format.md")).split())
        self.assertIn("`/dev next <N> on <branch>`", cm)
        self.assertNotIn("workspace", cm)
        step2 = " ".join(text("SKILL.md").split("2. **On `<main>`**", 1)[1].split("\n   Mark phase", 1)[0].split())
        self.assertIn("OpenBot mode: hand Phase N off", step2)

    def test_codex_tool_names(self):
        r = text("runtime.md")
        for needle in ("`spawn_agent`", "`wait_agent`", "`request_user_input`", "no `run_in_background` or Monitor"):
            self.assertIn(needle, r)

    def test_no_commit_example_skips_ci(self):
        # [skip ci] on a PR's head commit also skips its pull_request checks; ci-watch follows
        # a cancelled gate run to its descendant instead (2026-11-11).
        # The merge helper's window is the one exception: [skip ci] goes only into a merge commit's message on the
        # base branch (REST commit_message), never into a commit a PR runs its checks on.
        for p in list(DEV.rglob("*.md")) + list((DEV / "scripts").rglob("*")):
            if (p.is_file() and not {"tests", "__pycache__"} & set(p.relative_to(DEV).parts)
                    and p.name != "merge-when-green.py"):
                self.assertNotIn("skip ci", p.read_text(errors="ignore"), str(p.relative_to(DEV)))
        helper = (DEV / "scripts" / "merge-when-green.py").read_text()
        uses = [line for line in helper.splitlines() if "[skip ci]" in line and "commit-tree" in line]
        self.assertEqual(uses, [])
        self.assertIn("via <sha>", text("ci.md"))

    def test_phase_type_is_a_planning_hint(self):
        # Probe: an `@type: infra` phase changing a deploy workflow got the small tier and no
        # Security review — the type table shaped the gate, the diff did not (2026-11-11).
        g = " ".join(text("gate.md").split())
        t = " ".join(text("tech-stack-triggers.md").split())
        self.assertIn("unknown @type: <t> — planning uses no type hints; the gate still reads the diff",
                      text("SKILL.md"))
        self.assertIn("The diff decides the gate; a type can only add reviewers or raise the tier, never remove one.", g)
        lines = text("gate.md").split("**Gate additions by type:**", 1)
        self.assertEqual(len(lines), 2, "table 'Gate additions by type' missing")
        rows = lines[1].split("\n\n")[1].splitlines()
        mig = next(r for r in rows if r.startswith("| `migration` |"))
        for word in ("Security review", "rollback path", "smoke test"):
            self.assertIn(word, mig)
        self.assertIn("Security review", next(r for r in rows if r.startswith("| `backend` |")))
        self.assertTrue(any(r.startswith("| `refactor` |") for r in rows), "refactor gate addition missing")
        # v4.3.0: the planning-hints table is gone (each hint has its home in SKILL.md 4a,
        # the halt section, tech-stack-triggers.md and the checklist comment).
        self.assertNotIn("Phase Types — planning hints", g)
        self.assertIn("not for `@type: docs` with a `*.md`-only diff", g)
        self.assertNotIn("Only Diff review, Typecheck + lint + tests, Gate summary", g)
        self.assertIn("| Any — `gate-tier.py` names `ops files` or `dependency manifest` |", t)
        self.assertIn("`gate-tier.py` reason `ops files` or `dependency manifest`", g)

    def test_v4_final_review_migration_marker(self):
        # Final review v4: one migration criterion (marker on <main>), no rebase of a pushed branch,
        # the full override range and the companion check after a superpowers update.
        j = lambda rel: " ".join(text(rel).split())
        marker = "`<prefix>.dev/.gitkeep`"
        for rel in ("SKILL.md", "state.md", "state-old-format.md"):
            self.assertIn(marker, j(rel), rel)
            self.assertNotIn("No `.dev/` on", j(rel), rel)
            self.assertNotIn("ls-tree -d", j(rel), rel)
        self.assertIn("`git cat-file -e origin/<main>:<prefix>.dev/.gitkeep`", j("state-old-format.md"))
        self.assertIn("without `origin`, the local `<main>` stands for `origin/<main>`", j("state-old-format.md"))
        self.assertIn(".dev/.gitkeep", j("roadmap-creation.md"))
        completion = text("SKILL.md").split("### 7. Phase Completion", 1)[1].split("### 8.", 1)[0]
        self.assertNotIn("git rebase", completion)
        self.assertNotIn("origin/main", text("SKILL.md"))
        self.assertIn("git show origin/<main>:<prefix>ROADMAP.md", completion)
        c = j("state-old-format.md")
        self.assertIn("not pushed → `git rebase origin/<main>`, pushed → `git merge origin/<main>`; never a force-push", c)
        # first migration reaches <main> without the working branch's claim or phase file
        self.assertIn("run `state-check.py migrate` on a fresh branch from `origin/<main>`", c)
        self.assertIn("no claim there, so no phase file reaches `<main>`", c)
        self.assertNotIn("cherry-pick", c)
        c = j("commands.md")
        self.assertIn("SHAs in the gate files of all milestones since the last release tag", c)
        self.assertIn("`- CI: none`", c)
        self.assertIn("`- CI: none`", j("ci.md"))
        self.assertIn("phase-<N>-<slug>`; consecutive phases of a run may share branch and worktree", j("state.md"))
        self.assertNotIn("1 phase = 1 branch", j("state.md"))
        self.assertIn("O8–O12", text("stack/INDEX.md"))
        self.assertNotIn("O8–O9)", text("stack/INDEX.md"))
        # v4.4.0: the /dev updates procedure (incl. the check-screens step after Apply) moved to the
        # separate dev-updates skill; its own tests keep that assertion. Here: the hand-over stays.
        self.assertFalse((DEV / "updates.md").exists())

    def test_updates_hand_over_and_stay_visible(self):
        # v4.4.0: /dev updates is a separate skill; without it the router says so instead of failing
        # silently, and waiting updates keep their count in the start line and the summary.
        s = text("SKILL.md")
        self.assertIn("| `/dev updates` | skill `dev-updates` (separate); not available →", s)
        self.assertIn("needs the `dev-updates` skill — N updates waiting in `pending/`, nothing applied", s)
        self.assertIn("`${DEV_UPDATES_DIR:-$HOME/.claude/dev-updates}/pending/*.json` exist (count, read", s)
        self.assertIn(", N skill updates waiting — /dev updates", s)
        self.assertIn("Updates: N skill updates waiting — /dev updates", s)
        self.assertIn("/dev updates", s.split("---")[1])

    def test_worktree_overview(self):
        # Overview + removal offer: RED 2 of 2 without it (no overview; invented criteria, guessed
        # command, dirty and live workspaces offered for removal under time pressure).
        # Package B 2026-12-06: the criteria live in `lead-register.py worktrees` (tested there, incl. a
        # deleted remote branch, review 04.12.2026); the lead file names the call and the removal rules.
        block = " ".join(text("openbot-lead.md").split("## Overview and clean-up", 1)[1].split("**Context:**", 1)[0].split())
        for needle in ("`<reg> worktrees <repo> --path <main checkout path> --main <main>`", "multiSelect",
                       "\"Keep all\" last", "`not removable:` lines", "never `--force`, never delete the branch",
                       "\"just clean up\" changes nothing"):
            self.assertIn(needle, block)
        self.assertIn('"Overview and clean-up"', text("commands.md"))

    def test_parent_asks_and_dev_is_own_call(self):
        # Lead-only questions (owner 13.11.2026): RED 2 of 3 without it (worker asked the user in its own
        # session and halted on dev migration/deploy). OpenBot: the starter asks, never a name.
        halt = text("SKILL.md").split("## Halt on Irreversible Actions", 1)[1].split("\n---", 1)[0]
        for needle in ("beyond dev", "Dev and staging deploys and their database migrations", "announce shared ones",
                       "Other production deploys, releases and tags, with their usual build", "Only the chat the user reads asks the user"):
            self.assertIn(needle, halt)
        ask = text("runtime.md").split("### Asking for the user", 1)[1].split("### Child tasks", 1)[0]
        for needle in ("**Task**", "`openbot.message_task`", "`QUESTION <id>:", "your turn's final answer is the reply to it",
                       "**verbatim**", "`Decisions:`", "summaries are information", "never a session by name"):
            self.assertIn(needle, ask)
        self.assertNotIn("A relayed yes is not the user's yes", text("runtime.md"))

    def test_questions_are_self_contained(self):
        # v4.53.4: the owner reads a card after hours away; a bare "A oder B?" is sent back, not asked.
        r = " ".join(text("runtime.md").split())
        lead = " ".join(text("openbot-lead.md").split())
        fmt = "QUESTION <id>: <phase name — area>: <background>. <question>; options <a (recommended): effect, reason | b: effect | …>"
        for doc in (r, lead):
            self.assertIn(fmt, doc)
        self.assertIn("background: 2–3 plain sentences, no jargon", r)
        self.assertIn("one line each, never a block", r)
        self.assertIn("no `;` or `|` inside background or effects", r)
        # v4.77.0: the check itself, the way back and the second incomplete one are `lead-register.py report`.
        self.assertIn("**Every report goes through** `<reg> report <repo> <N or branch>`", lead)
        for doc in (r, lead):
            self.assertIn("; owner: <product | rule | beyond dev | access>, <why>`", doc)
        for f in DEV.glob("*.md"):
            self.assertNotIn("options <a (recommended)|b", f.read_text(), f.name)
        for needle in ("what it is about, why it is due now, what each option does, what approval triggers",
                       "at most 4 per card, several cards in a row"):
            self.assertIn(needle, lead)
        self.assertIn("Routine run (morning report, night shift): nobody can answer", r)
        self.assertIn("each with its recommendation and background; ask them as a card in the next chat turn with the owner", r)

    def test_look_decisions_are_checked_mockups(self):
        # Owner 2026-12-09: a decision about look or interaction (variants, layout, tab shape, icons) is never a
        # text sketch or ASCII preview in a card, but a clickable browser mockup on a checked URL.
        # Owner 2026-12-09 (v4.59): "bitte diese dinge immer im browser als Vorschau zeigen" and "zeig die dinge
        # im visual companion": the mockup is the superpowers Visual Companion, also for behaviour questions.
        r = " ".join(text("runtime.md").split())
        lead = " ".join(text("openbot-lead.md").split())
        for needle in ("**A decision about look or interaction** (variants, layout, flow, behaviour e.g. on overlap)",
                       "goes to the Visual Companion, never a text sketch, ASCII or `Screen:` page; factual or legal questions and small details (a label's wording, one yes/no) stay text",
                       "Every project, lead and task, no consent offer: read `<superpowers root>/skills/brainstorming/visual-companion.md` (active install)",
                       "and write the page into its `screen_dir`: all options side by side or as clickable mini flows, one plain sentence each, the recommendation marked, chosen by click",
                       "Click through its `url` first (unresolvable here: `127.0.0.1:<port>` instead, say so): each option reacts, at desktop and phone width",
                       "a `QUESTION` carries `URL: <link>` (owner only); dead before a relay → `start` again",
                       "The pick: the last `choice` in `state_dir/events` (read before the next page clears it) or the chat answer; then `… stop`",
                       "A large draft: its prototype (`companion.md`), variants chosen here"):
            self.assertIn(needle, r)
        self.assertIn("Yours to judge, the owner is not asked:", lead)
        self.assertIn("a look or behaviour variant without a checked Visual Companion `URL:` "
                      "(a `Prototype:` only to accept a large draft) → back for it", lead)
        self.assertIn("a task builds and clicks through the page at desktop and phone width first", lead)
        comp = " ".join(text("companion.md").split())
        self.assertIn("(an owner decision on look: `runtime.md`)", comp)
        self.assertIn("The options in the Visual Companion (`runtime.md`)", comp)
        self.assertNotIn("Answer via `AskUserQuestion` |", comp)
        self.assertIn("`runtime.md`, \"Asking for the user\"", lead)
        for f in DEV.rglob("*.md"):  # /dev stays generic: no project skill or host by name
            if "tests" not in f.relative_to(DEV).parts:
                self.assertNotIn("prototyp-vorschau", f.read_text(), f.name)
                self.assertNotIn(".ts.net", f.read_text(), f.name)

    def test_no_branch_tracks_the_main_branch(self):
        # 2026-12-16: branches made from origin/main tracked it; with `push.default=upstream` their push landed
        # on main without a PR. Every branch made from a remote ref is `--no-track`; pushes name the refspec.
        for f in DEV.rglob("*.md"):
            if "tests" in f.relative_to(DEV).parts:
                continue
            flat = " ".join(f.read_text().split())
            for m in re.finditer(r"(worktree add|switch -c|checkout -b)[^`#]{0,80}?origin/[^`#\s]*", flat):
                self.assertIn("--no-track", m.group(0), f.name)
        self.assertIn("push it only as `git push -u origin HEAD:refs/heads/<branch>`", " ".join(text("SKILL.md").split()))
        self.assertTrue((DEV / "hooks" / "push-guard.py").is_file())

    def test_openbot_lead(self):
        # Package B 2026-12-06: a lead merged by hand after aborting the helper (`--max-min 9`, then
        # `gh pr merge`), closed tasks after DONE and wrote ROADMAP.md itself; approvals need an exact card.
        lead = " ".join(text("openbot-lead.md").split())
        for needle in ("**never writes to the repo**", "**Whatever writes ROADMAP.md or STATE.md**",
                       "At most **3 working tasks** (phase, `debug`, `ui`) per project and the machine's `phase_max` (default 6, less other repos' unused `phase_reserve`; before each start `<reg> slots <repo> --take <N or branch>` checks both and reserves; exit 5 → `--status queued`, a paused one stays `paused`, no message to the owner)",
                       "--repo <main checkout path>", "default limits, `run_in_background`, `timeout` 7200000",
                       "Never `gh pr merge`, not after an abort either: start the helper again",
                       "`<reg> merge-end <repo> <N> --exit <code> --on-main <yes|no>`",
                       "`close_task` only when it says so or the owner drops the phase",
                       "`openbot.ask_ui` card, `danger: true`", "**Scope**", "**Risk**", "**Rollback**",
                       "covers that action for that work, its later commits and fix rounds too", "skipped or expired card is none",
                       "reject, skip or expiry → `message_task` \"not approved: do not run it\"",
                       # v4.92.0: the lead ran deploys and store releases itself; the rule moved up into the intro.
                       "**never runs a deploy or release**: its task does.",
                       "a changed step (other migration, data, target or recipients; not a new sha)",
                       "(or the owner's words, not a wish when work starts)",
                       "approve → `message_task` \"approved <date>: <the owner's words>; run it, then the `ci.md` checks\"",
                       # v4.93.0: a lead stopped after `report` closed the entry lost that line; the register keeps it until `told`.
                       "a live `DONE`, checked or rolled back: first one line to the owner, no question, then `close_task` and `<reg> told <repo> <N>`",
                       "a new chat reads `<reg> list <repo> --open` first, sending each `tell the owner` line",
                       "the register is the lead's memory", "`<reg> list <repo> --open`"):
            self.assertIn(needle, lead)
        self.assertNotIn("--max-min", lead)
        # v4.56.0: a machine-wide cap; a queued phase is retried because another project's DONE is not reported here.
        for needle in ("A `question` or `live` task holds no slot; an answer resumes it even above the cap",
                       # v4.84.0: a phase paused until a date held a slot on `wait`; two leads could take the last slot.
                       "Only tasks waiting for a date or outside event, never to make room: `--status paused`, no slot either; `--take` before it goes on",
                       "A production outage never waits",
                       # v4.99.0: with an empty queue the lead waited for the owner although slots and phases were free.
                       "**Fill free slots, no question:** at every report, merge-end, `/dev` and routine run (another project's `DONE` frees one unseen)",
                       "`<reg> next <repo> [--root <ROADMAP.md's folder>]` names queued tasks, then free phases; start each after `--take` exit 0",
                       "Not while the owner pauses (`/dev pause` or their words → `<reg> hold <repo>`, stdin verbatim; \"go on\" → `hold --off`)",
                       "a phase it says to ask about: ask that, start the rest"):
            self.assertIn(needle, lead)
        self.assertIn("OpenBot lead (the agent's own chat): `openbot-lead.md`", text("SKILL.md"))  # in the router
        self.assertTrue((DEV / "scripts" / "lead-register.py").is_file())

    def test_pick_and_parallel_phase(self):
        # /dev next <N> and /dev parallel: RED 2 of 2 without them (no rule; handoff without --branch,
        # ambiguous "/dev next — Phase N" prompt, race for the first free phase).
        pick = (text("next.md") + text("state-old-format.md")).split("## Pick a phase", 1)[1].split("\n---", 1)[0]
        for needle in ("`/dev next <N>`", "Claimed by another branch", "Builds on a phase not yet `[x]`",
                       "The run ends after Phase N"):
            self.assertIn(needle, pick)
        par = " ".join(text("openbot-lead.md").split())
        # v4.99.0: no numbers: the register's list; the roadmap order is the owner's, so no multiSelect question.
        self.assertNotIn("one question (multiSelect) over the", par)
        for needle in ("`/dev parallel [<N> …]`", "no numbers: the phases `<reg> next` names, no question (roadmap order is the owner's; `/dev reorder` changes it)",
                       "`git fetch -q && git worktree add <path> -b <branch> --no-track origin/<main>`",
                       "`<branch>` = `phase-<N>-<slug>`", "`openbot.start_task` titled `<branch>`", "never ask the user",
                       "Work only in the worktree <path>: /dev next <N>", "never merge, never start tasks"):
            self.assertIn(needle, par)
        self.assertIn("Outside OpenBot or in a task, `/dev parallel` says so and starts nothing", " ".join(text("runtime.md").split()))
        self.assertNotIn("/dev next — Phase", text("runtime.md"))
        self.assertIn("/dev parallel", text("SKILL.md").split("---", 2)[1])

    def test_child_tasks_finish_with_done(self):
        workers = " ".join(text("runtime.md").split("### Child tasks", 1)[1].split())
        self.assertIn("**Phase done** (`[x]` and pushed): finish with `DONE from <you>: phase <N> done", workers)
        self.assertIn("the lead merges", workers)
        self.assertIn("claims no further phase", " ".join(text("runtime.md").split()))
        # Package B 2026-12-06: the lead checks the milestone after each merge and starts Milestone End as a task.
        lead = " ".join(text("openbot-lead.md").split())
        # v4.77.0: printed by `lead-register.py merge-end` after each merge.
        self.assertIn("prints your next steps; do them. `close_task`", lead)
        self.assertIn("a `milestone-end` task", text("scripts/lead-register.py"))
        self.assertIn("on a Claude host cheap = haiku", " ".join(text("models.md").split()))
        # v4.16.7: a Milestone End task is itself a child and must run it; a non-merging child names the due milestone in its DONE.
        self.assertIn("skips step 7.6 (Milestone End) unless its brief starts Milestone End, then it runs it", workers)
        self.assertIn("inherits the session model", " ".join(text("models.md").split()))
        self.assertNotIn("costliest", text("models.md"))

    def test_claim_never_on_main(self):
        # v4.3.0 RED 2/2: in Orca mode a session on <main> switched branch inside the workspace
        # instead of handing the phase off; without Orca agents had to guess the way off <main>.
        pre = " ".join(text("SKILL.md").split("### 2–3. Pre-Phase", 1)[1].split("### 4.", 1)[0].split())
        for needle in ("**On `<main>`** (`git branch --show-current`) claim nothing there.",
                       "OpenBot mode: hand Phase N off as a task (`openbot-lead.md`)", "end the run as coordinator",
                       "git switch -c phase-<N>-<slug> --no-track origin/<main>",
                       "git push -u origin HEAD:refs/heads/<branch>"):
            self.assertIn(needle, pre)
        self.assertIn("adds one only off `<main>`", text("runtime.md"))

    def test_full_runs_go_to_ci_targeted_runs_stay_local(self):
        # Owner 2026-12-08, card on the overloaded shared machine (answer "A und B"): full vitest/eslint/cargo runs of Step D ran
        # locally in several projects at once (~480 % CPU) while the CI runners were idle. v4.11.0 sent full runs
        # to CI only when "rules" said so, and then the item waited for the SHA green in an extra commit; the
        # eval's baseline ran the whole suite locally 6/6 ("no project rule sends full runs to CI").
        gate = " ".join(text("gate.md").split())
        for needle in ("**Local or CI**: a workflow that runs on the PR branch (`pull_request`, "
                       "or `push` without a branch filter) and runs a check → that CI job is its full run.",
                       "Locally only what the diff reaches: new and changed test files and the tests of changed modules",
                       "never the whole suite, lint or build.", "Evidence `<n> passed; full: CI <job>`",
                       "`no related tests; full: CI <job>`",
                       "No such job (the PR's CI skips that suite, e.g. E2E only after the merge) → its full run locally, "
                       "never `full: CI`, only as `python3 \"$DEV_DIR/scripts/machine.py\" heavy "
                       "run <repo> --holder <branch> --wait-min 60 -- <command>` in the background",
                       "**Typecheck + lint + tests and Production Build** per \"Local or CI\""):
            self.assertIn(needle, gate)
        # Review 2026-12-08: E2E needs a build the rule forbade locally; the count rule did not name its exception;
        # the merge waited only for required checks (now also for the job the evidence names).
        for needle in ("**E2E Tests** — the changed flows' specs (a build they need: in `heavy run`), the full suite "
                       "per \"Local or CI\"", "or `no tests configured`.",
                       "the merge waits for it green, required check or not."):
            self.assertIn(needle, gate)
        # Owner 2026-12-16 (card on the shared machine): local Playwright took 11 % and Vitest 10 % of all CPU
        # samples; their defaults scale with the cores (half of them, cores - 1). Never raise a lower project value.
        self.assertIn("Each local Vitest/Playwright run: check its config's `maxWorkers`/`workers`; unset or >4 → `--maxWorkers=4`/`--workers=4`.", gate)
        self.assertNotIn("(none reached:", gate)
        for gone in ("Full runs that rules send to CI", "waits for that SHA `green`"):
            self.assertNotIn(gone, gate)
        self.assertNotIn("An item awaiting it", text("ci.md"))
        self.assertIn("`full: CI <job>` item (`gate.md`, \"Local or CI\") does not wait for it",
                      " ".join(text("runtime.md").split()))
        # v4.53.3: a project's phase wrote `full: CI pending` for an E2E suite its PR workflow never runs (E2E only in
        # the deploy chain after the merge); the `CI <sha> pending` report line sits right beside the rule.
        self.assertIn("That item names a job the PR's CI runs, never `pending`; a suite it does not run (E2E only "
                      "after the merge) is a local heavy run (below).", " ".join(text("runtime.md").split()))
        self.assertIn("A suite no PR workflow runs (e.g. E2E only after the merge) is not left to it: the gate runs it "
                      "locally (`gate.md`, \"Local or CI\").", " ".join(text("ci.md").split()))
        # Implementers ran the whole suite before each commit (the SDD implementer prompt says so).
        self.assertIn("every implementer dispatch says: run only the tests your change reaches",
                      " ".join(text("execution.md").split()))
        self.assertIn("implementers run only the unit tests their change reaches", text("execution-waves.md"))
        self.assertIn("the tests the change reaches (`gate.md`, \"Local or CI\")", " ".join(text("lean.md").split()))
        self.assertIn("`gate.md`, \"Local or CI\": full runs in CI, else locally in `heavy run`", text("dev-check.md"))
        self.assertIn("the full suite per `gate.md`, \"Local or CI\"", text("e2e-testing.md"))

    def test_heavy_runs_go_through_the_brake(self):
        # Same card: at most 2 heavy runs per machine, none while the load is high; exit 5 is never a licence to
        # run unbraked (baseline: "the load average doesn't gate anything", started at load 31).
        # Owner 2026-12-16: the brake measures CPU, not load (the load overstated a busy machine).
        rt = " ".join(text("runtime.md").split())
        for needle in ("A heavy run (a full suite, lint or E2E run, a release or container build, a base run) only as "
                       "`heavy run <repo> --holder <branch> --wait-min 60 -- <command>` in the background",
                       "it waits while the machine runs 2 (one per project) or its 1-minute CPU is above 80 %,",
                       "Exit 5 = not started: never run it unbraked"):
            self.assertIn(needle, rt)
        self.assertNotIn("2.5 × cores", rt)

    def test_codex_host_gets_a_claude_second_opinion(self):
        gate = text("gate.md")
        # v4.31.0: a failed Codex run (exit 3) is a visible skip, never replaced by a Claude substitute.
        # v4.45.0: the Codex-host substitute moved to runtime.md (hot-path words for codex-task.sh).
        self.assertIn("On a Codex host: `runtime.md`. Exit 3 → `skipped: codex failed — <fallback line>`, "
                      "never a substitute.", " ".join(gate.split()))
        self.assertIn("a fresh Claude subagent gives it (same prompt, input, Codex's rule; evidence "
                      "`substitute: <reason>`, `@…`); none could run → `skipped: <reason>`.",
                      " ".join(text("runtime.md").split()))
        self.assertNotIn("Exit 3 → `skipped: <fallback reason>`", gate)
        self.assertIn("Fix review (not a test-patches-only one) gets its Second opinion item", " ".join(gate.split()))

    def test_small_fixes_v4_11_1(self):
        # Review of 15.11.2026: contradictions and stale spots found in gate records and texts.
        skill = text("SKILL.md")
        self.assertIn("deleting branches (except the run's own task and agent branches)", skill)
        gate = text("gate.md")
        self.assertNotIn("Motion review", gate)  # v4.18.0: 0 criticals in 38 gate runs; `/dev ui` keeps it
        self.assertIn("A trigger that does not fire → the item is not listed.", gate)
        commands = text("commands.md")
        self.assertNotIn("/brag", commands)
        self.assertIn("gets `- Quality register: P1 <n>, P2 <n>, P3 <n> open`", " ".join(commands.split()))  # v4.31.0
        self.assertNotIn("Gather the `## Minor (deferred)` lines", commands)
        check = text("dev-check.md")
        self.assertIn("claimed by the current branch", check)
        self.assertNotIn("Large tier only — same trigger matrix", check)
        triggers = text("tech-stack-triggers.md")
        self.assertIn("`app/**`", triggers)
        self.assertNotIn("built-in types in `gate.md`", text("roadmap-creation.md"))
        self.assertIn("only the items whose files this phase touches", skill)

    def test_codex_second_opinion_runs_beside_claude(self):
        # v4.7.0 RED: with only an Orca-worker second opinion the agent ignored a Codex request and
        # never called Codex. Codex adds to the Claude items, never replaces them; works outside Orca.
        gate = " ".join(text("gate.md").split())
        codex = gate.split("**Codex** —", 1)[1].split("**Spec checker**", 1)[0]
        # Owner 2026-12-09: the second opinion is the default; only another value in the project turns it off.
        for needle in ("by default (ROADMAP frontmatter `defaults.second-opinion: codex` or unset)", "on every host",
                       "Diff review or Fix review",
                       "(role `diff`, `fix`; Similar-bugs scan gets none)", "run in the background",
                       'bash "$DEV_DIR/scripts/codex-review.sh" --role <role> --prompt <file> --input <file> '
                       "--head <HEAD sha> --out <file>",
                       "`--prompt`: the Claude item's prompt", "plus untracked files the prompt names",
                       "Exit 0 → its findings count like any analyzer's",
                       "a critical one only Codex raised is critical only if it breaks a criterion's or a hard project rule's wording, "
                       "crashes or loses data, or is a weak test (Step B); else a note: no question, no round.",
                       "`Result:` line, `codex`, `@…`",
                       "Codex first replaces both; else Claude runs regardless."):
            self.assertIn(needle, codex)
        self.assertIn("and Second opinion items without substitute", gate)
        self.assertIn("Similar-bugs scan, Fix review and their Second opinion items are always rerun", gate)
        # v4.45.0: model and effort fixed per kind in codex-config.py, no longer Codex's default.
        self.assertIn("| Codex scripts | model, effort: `scripts/codex-config.py` |", text("models.md"))
        r = text("runtime.md")
        self.assertNotIn("Second opinion", r)
        self.assertNotIn("second opinion", r)
        self.assertTrue((DEV / "scripts" / "codex-review.sh").exists())
        # Moved out of gate.md for the hot-path budget; keep it from getting lost in the next trim.
        self.assertIn("Former skill names in those lists (`bug-prospector`, `security-audit`, "
                      "`performance-check`, `review-changes`, `scan-similar-bugs`, `dead-code-scanner`, "
                      "`ui-scan`) mean the matching analyzer.", " ".join(text("tech-stack-triggers.md").split()))

    def test_main_session_never_reads_the_analyzer_contract(self):
        # v4.5.0: the contract is for the analyzer subagents; the dispatcher's part lives in gate.md.
        gate = " ".join(text("gate.md").split())
        self.assertIn("**Analyzer dispatch**", gate)
        self.assertIn("Never open `analyzers/CONTRACT.md` or the analyzer file.", gate)
        self.assertIn("by absolute path", gate)
        for needle in ("the diff as a file", "untracked files included", "the requirement", "page kind",
                       "`models.md`", "Ask for refutation", "`Result:` line is the item's evidence"):
            self.assertIn(needle, gate)
        row = next(l for l in text("SKILL.md").splitlines() if "CONTRACT.md" in l)
        self.assertIn("only by path, for the subagent", row)
        for name in ("commands.md", "ui-review.md", "tech-stack-triggers.md"):
            self.assertIn('"Analyzer dispatch"', text(name), name)
            self.assertNotIn("each with `analyzers/CONTRACT.md`", text(name), name)
        contract = text("analyzers/CONTRACT.md")
        self.assertIn("The dispatcher does not read this file", contract)
        self.assertNotIn("Set the model explicitly", contract)

    def test_analyzer_reply_is_a_word_capped_block(self):
        # Eval 2026-12-17: per-slot word caps and "whole reply is this block" cut analyzer replies ~20%.
        contract = text("analyzers/CONTRACT.md")
        for needle in ("Your whole reply is this block", "has at most n words", "Prior: <fix mode:",
                       "<finding …20>", "failing input → result …30>", "<fix …15>"):
            self.assertIn(needle, contract)

    def test_stack_detection_runs_the_script_with_a_reported_fallback(self):
        # v4.5.0: detection is mechanical; the index stays the list, the script reads it.
        step = text("SKILL.md").split("3. **Detect tech stack**", 1)[1].split("\n4. ", 1)[0]
        step = " ".join(step.split())
        self.assertIn('python3 "$DEV_DIR/scripts/detect-stack.py"', step)
        self.assertIn("No `python3` or exit ≠ 0", step)
        self.assertIn("detect-stack failed: <error>", step)
        self.assertIn("section 1 yourself", step)

    def test_trigger_lines_come_from_the_script_with_a_reported_fallback(self):
        # v4.5.0: the session reads only the trigger lines of its stacks, step and type.
        row = next(l for l in text("SKILL.md").splitlines() if l.startswith("| Tech, design, security"))
        self.assertIn('detect-stack.py" --triggers --step <step> --type <@type>', row)
        self.assertIn("fails → read `tech-stack-triggers.md`, say so", row)
        self.assertIn("`--triggers --step 4a`", text("SKILL.md"))
        self.assertIn("`--triggers --step 4c`", (text("execution.md") + text("execution-waves.md")))
        self.assertIn("`--triggers --step gate`", text("gate.md"))

    def test_core_rule_phase_gets_a_domain_model_check(self):
        # v4.13.0 RED: a core-rule phase got solution questions, never the owner's model of the rule.
        skill = text("SKILL.md")
        self.assertIn("`## Core rules`", skill)
        self.assertIn("`Domain model:`", skill)
        self.assertIn("no spec or plan before it is confirmed", skill)
        self.assertIn("Core-rule phase", text("befragung.md"))
        self.assertIn('neither marked "(Recommended)"', text("befragung.md"))
        self.assertIn("**Domain model:**", text("state.md"))

    def test_v4_14_lean_run(self):
        # v4.14.0 (owner 19.11.2026), RED before: a worker reported a task review + fix loop in a small
        # phase, runtime.md and befragung.md read unconditionally, Codex similar, 8-12 Position writes,
        # an unsettled second push, an upstream to <main>, and context hand-offs at 250k mid-phase.
        s, e = " ".join(text("SKILL.md").split()), " ".join((text("execution.md") + text("execution-waves.md")).split())
        small = e.split("## Small phase (no plan)", 1)[1].split("## Planned phase", 1)[0]
        self.assertIn("no task review and no fix loop here — gate Step A is the review", small)
        self.assertNotIn("runtime.md", small)
        self.assertIn("`installPath` in `~/.claude/plugins/installed_plugins.json`", e)
        self.assertNotIn("First explicit `/dev` run", s)
        self.assertIn("A run, also an OpenBot lead's start of phase tasks, begins with the bundled round (`befragung.md`); "
                      "a child task asks its phase's questions in one report.", s)
        self.assertIn("**OpenBot task:** each turn end is a report — wait inside the turn (`runtime.md`).", s)
        self.assertIn("`## Position` is written only at a halt, pause or hand-off", s)
        self.assertNotIn("Each step overwrites", s)
        self.assertIn("push gate and completion commit together (except: `ci.md`)", s)
        self.assertIn("One push, one CI run per phase", " ".join(text("ci.md").split()))
        self.assertIn("~350k tokens of growth since onboarding", s)
        self.assertIn("never from the end of 4c to the gate commit", s)
        self.assertNotIn("250k", s)
        self.assertNotIn("Old format (not migrated)\n\nMigrated", text("state.md"))

    def test_lean_is_opt_in_and_out_of_hot_path(self):
        # v4.15.0 pilot, RED before: /dev add planned a ~4,000-line feature as one phase without
        # Given/When/Then criteria. lean.md fixes that, but only behind `defaults.flow: lean`.
        lean = text("lean.md")
        for sec in ("## Cut", "## Acceptance criteria", "## One phase, one worker"):
            self.assertIn(sec, lean)
        for s in ("~500", "`[ ]`", "Given", "When", "Then", "2–6", "Spec checker",
                  "`defaults.builder: codex|claude`"):
            self.assertIn(s, lean)
        hot = ("SKILL.md", "gate.md", "execution.md", "state.md", "models.md")
        for f in [p for p in DEV.rglob("*.md") if "tests" not in p.parts]:
            for line in f.read_text().splitlines():
                if "lean.md" in line:
                    self.assertIn("`defaults.flow: lean`", line, str(f.relative_to(DEV)))
        refs = [f for f in hot if "lean.md" in text(f)]
        self.assertEqual(refs, ["SKILL.md"])
        self.assertEqual(text("SKILL.md").count("lean.md"), 1)
        self.assertIn("`defaults.flow: lean`", text("commands.md"))
        # The pilot must not cost the hot path: 7621 words before v4.15.0, 7620 since v4.17.0.
        self.assertLessEqual(sum(len(text(f).split()) for f in hot), 7620)

    def test_next_split_load_brake_and_trigger(self):
        # v4.17.0 RED: every `/dev next <N>` read all of commands.md (~1900 dead words); the description
        # fired in reviewer/design tasks; the load brake woke the developer up to 10 times.
        sk = text("SKILL.md")
        self.assertIn("| `/dev next <N>`; `/dev parallel [<N> …]` | `next.md`;", sk)
        nx = (text("next.md") + text("state-old-format.md"))
        for sec in ("## Pick a phase", "## State findings"):
            self.assertIn(sec, nx)
            self.assertNotIn(sec + "\n\n**", text("commands.md"))
            self.assertNotIn(sec + "\n\nSession", text("commands.md"))
        self.assertIn("`next.md`", sk)
        self.assertIn("not in a review, design or subagent task whose brief is not `/dev …`", sk.split("---", 2)[1])
        ex = " ".join((text("execution.md") + text("execution-waves.md")).split())
        self.assertIn('one background `bash "$DEV_DIR/scripts/load-ok.sh" --wait`', ex)
        self.assertIn("(polls ≤ 10 min; its end wakes you; no foreground `sleep`)", ex)
        self.assertNotIn("wait 60 s in the background", ex)

    def test_codex_builder_in_lean(self):
        # v4.16.0 RED: lean.md was not read in 4c and named no way for Codex to build, so a lean
        # project with `defaults.builder: codex` still got the Claude implementer.
        router = next(l for l in text("SKILL.md").splitlines() if "lean.md" in l)
        self.assertIn("4a; 4c; step 7", router)
        lean = " ".join(text("lean.md").split())
        sec = lean.split("## Builder: Codex", 1)[1]
        # Owner 2026-12-09: 4c runs the build chain (Codex, else Kimi); its exit 3 ends in `route: claude`.
        for s in ('python3 "$DEV_DIR/scripts/build-chain.py" run --brief <file> --head <HEAD sha> --out <file>',
                  "Run in the background (its end wakes you)", "**Exit 0:**", "uncommitted", "`Builder: codex`",
                  "**Exit 3** (`route: claude (<reasons>)`) → the usual 4c with the Claude implementer on the same "
                  "worktree", "`--keep-partial`", "the `--out` file",
                  "**Exit 2**, or a reason naming a dirty worktree, wrong `--head` or `--roadmap`: fix the call", "no push", "`ignored-new:`",
                  "only if Codex's diff is the bulk of the phase",
                  "the Claude implementer wrote a task or more than a few lines → no line",
                  "`ignored-changed:` before running the tests", "`hooks-changed:` before committing",
                  "Start no other processes in the worktree while it runs",
                  "nobody builds in that worktree until you have inspected it and those processes are gone"):
            self.assertIn(s, sec)
        self.assertIn("(missing → `codex`, any other value → `claude`)", lean)
        gate = " ".join(text("gate.md").split())
        self.assertIn("Codex wrote it (`runtime.md`) → no Second opinion.", gate)
        self.assertTrue(os.access(DEV / "scripts" / "codex-build.sh", os.X_OK))

    def test_gate_review_audit_v4_18_0(self):
        # v4.18.0 RED (174 gate summaries, 5 projects): Design detector 31 runs / Motion 7 runs, 0 criticals;
        # Tech-Stack 466 notes for 8 criticals; UI bugs found only at acceptance (mobile width, long labels);
        # Codex quota out in 21 gates and the item was skipped; test-only Spec checker patches cost a full
        # fix round; effect probes only in the large tier; summaries did not say who found a critical.
        g = " ".join(text("gate.md").split())
        for gone in ("- [ ] Design detector", "- [ ] Motion review", "large tier only", "skipped (small tier)"):
            self.assertNotIn(gone, g)
        self.assertNotIn("Design detector", text("tech-stack-triggers.md"))
        self.assertIn("| ui: web UI changed |", text("design/INDEX.md"))
        self.assertIn('"ui: motion changed"', text("ui-review.md"))
        self.assertIn("reports criticals and at most 3 notes (more → first 3)", g)
        self.assertIn("ux-ui-design` in Review mode on the changed views' screenshots (below) and code", g)
        self.assertIn("**Screenshots** (UX, Polish review): the running app per `ui-review.md` step 2, each changed view "
                      "at 390 and 1440 px, plus the longest-label language; not startable → \"judged from code\".", g)
        self.assertIn("**Effect probe** (Spec checker) — for at most 2 criteria `met` by an existing test, "
                      "security- or contract-critical ones first", g)
        self.assertIn("- **Only (d) findings with their proven patches:** apply them (`git apply`), run those "
                      "tests, commit, tick `Fix review — test patches only` with that run; no fix dispatch or other review.", g)
        self.assertIn("- Criticals: <finder — what; finder — what (Codex alone, Step D too) | none>", g)

    def test_sources_follow_upstream_11_2026(self):
        # /dev updates 21.11.2026: stripe removed upgrade-stripe (missing-read-path); impeccable's CLI gained
        # `loop`, `shot`, `audit-storage` subcommands that install hooks or upload.
        src = " ".join(text("sources.md").split())
        self.assertIn("`install`, `hooks on`, `loop`, `shot`, `audit-storage`, or a downloaded binary", src)
        self.assertIn("or a skill that needs the Stripe CLI or a login (`stripe-docs`)", src)
        self.assertNotIn("upgrade-stripe", text("stack/INDEX.md"))
        self.assertIn("or the Stripe SDK or API version changes", text("stack/INDEX.md"))

    def test_rework_pushes_once_per_round(self):
        # 22.11.2026 (owner Q-lead-41, CI analysis): ~9,000 runner-minutes a week were runs cancelled by the next
        # push; post-gate rework pushed every fix commit ("other gate commits ... at once"), and main was merged in
        # on BEHIND alone.
        ci = " ".join(text("ci.md").split())
        self.assertIn("A CI repair or a `/dev check` round (review findings) goes out once, when its checks are green", ci)
        self.assertIn("never commit by commit", ci)
        self.assertIn("`<main>` comes into the branch only on a conflict", ci)
        self.assertIn("`BEHIND` alone is no reason", ci)
        self.assertNotIn("other gate commits (CI repair, `/dev check`) at once", ci)

    def test_gate_ticks_items_with_mark(self):
        # v4.18.3 RED: 383 hand edits (`sed -i`) of phase-file checkboxes in 137 sessions of a 3-day sample.
        gate = " ".join(text("gate.md").split())
        self.assertIn('check-evidence.py" mark "<item>" "<evidence>"', gate)
        self.assertIn("(`covered:` items: only the Fix review)", gate)

    def test_slim_gate_is_opt_in(self):
        # Owner-approved 23.11.2026. RED (3-day sample, ~150 gates): 5–20 review subagents per gate, up to 7 fix
        # rounds (rounds that "do not count" outran the backstop of 6), and deferred notes became roadmap
        # milestones (15 of 46 in one roadmap). gate-slim.md: one spec reviewer, path-triggered specialists,
        # fix rounds until nothing is open (v4.76.0, was at most 2), out-of-spec findings as `followup` issues (register since v4.32.0).
        slim = " ".join(text("gate-slim.md").split())
        # Owner 23.11.2026: the one reviewer is Claude Code's built-in /code-review at level high.
        for s in ("`defaults.gate: slim`", "<!-- gate: slim", "--slim", "exactly one",
                  "`/code-review`", "args `high <phase base>...HEAD", "acceptance criteria", "correctness gaps only",
                  "`+ <trigger>: <why> → <item>`", "Similar-bugs scan", "**Fix rounds until nothing is open**",
                  "round <k>:", "Every round counts",
                  "never a ROADMAP.md milestone or phase", "Open:",
                  # v4.32.0: out-of-spec findings go to the register (Step B triage), no longer `followup` issues.
                  "except Step B's triage", "`quality-register.py add`", "`cause rule:` → the cause phase"):
            self.assertIn(s, slim)
        hot = ("SKILL.md", "gate.md", "execution.md", "state.md", "models.md")
        for f in [p for p in DEV.rglob("*.md") if "tests" not in p.parts]:
            for line in f.read_text().splitlines():
                if "gate-slim.md" in line:
                    self.assertIn("`defaults.gate: slim`", line, str(f.relative_to(DEV)))
        self.assertEqual([f for f in hot if "gate-slim.md" in text(f)], ["SKILL.md"])
        self.assertIn("--slim", text("scripts/gate-tier.py"))
        # The PR URL is named right where the PR is created.
        pr = next(l for l in text("ci.md").splitlines() if "(`gh pr create`)" in l)
        self.assertIn("Name its URL in your answer", pr + text("ci.md").split("(`gh pr create`)", 1)[1].split("\n", 2)[1])

    def test_no_team_skill_and_shared_machine_scripts(self):
        # v4.30.0: the orchestrator skill merged into /dev; no "team skill" branches remain. Ports and heavy runs,
        # merge with deploy follow-up and the morning report are scripts of /dev itself.
        for p in DEV.rglob("*.md"):
            if "tests" in p.relative_to(DEV).parts or any(x.startswith(".") for x in p.relative_to(DEV).parts):
                continue
            body = p.read_text()
            for gone in ("team skill", "docs/team.md", "orchestrator's registry"):
                self.assertNotIn(gone, body, str(p.relative_to(DEV)))
        rt = " ".join(text("runtime.md").split())
        for needle in ("scripts/machine.py\" port take", "heavy run <repo> --holder <branch> --wait-min 60 --",
                       "`heavy lock`/`heavy unlock` hold a slot across commands", "in the background",
                       "an approval counts only as the owner's verbatim words with their date"):
            self.assertIn(needle, rt)
        lead = " ".join(text("openbot-lead.md").split())
        for needle in ("scripts/merge-when-green.py\" --repo <main checkout path> --pr <n> --follow-deploy",
                       "`<reg> merge-end <repo> <N>", "scripts/morning-report.py\""):
            self.assertIn(needle, lead)
        for script in ("machine.py", "merge-when-green.py", "morning-report.py"):
            self.assertTrue((DEV / "scripts" / script).is_file(), script)

    def test_builder_per_phase(self):
        # Owner 2026-12-04: normal phase → defaults.builder; sensitive → Claude on the capable tier plus Codex's
        # second opinion; UI → Claude plus a Before/After screen for the owner's acceptance.
        lean = " ".join(text("lean.md").split())
        for needle in ("`defaults.builder: codex|claude` builds a normal phase in 4c", "sensitive wins over UI",
                       "`@type:` `auth`, `security`, `migration` or `data`", "Claude implementer, capable tier",
                       "as with `defaults.second-opinion: codex`", "`@type:` `ui` or `landing`",
                       "building block \"Before/After\"", "adds `Screen: <page path>` and `URL: <link>` (`companion.md`) to its `DONE`",
                       "| Normal: all others | `defaults.builder` |", "When Codex builds (table above)"):
            self.assertIn(needle, lean)

    def test_findings_are_triaged_into_the_quality_register(self):
        # Two projects' deferred lists: 1095 and 572 items under `## Minor (deferred)`, user-facing defects parked
        # as notes, twins parked one by one, false positives against settled decisions, a failed Codex run replaced
        # without a trace. Step B now triages each finding into a class and a project-wide register.
        gate = " ".join(text("gate.md").split())
        step_b = gate.split("## Step B", 1)[1].split("## Step C", 1)[0]
        for needle in ("First triage every non-critical finding", "`F` a defect users meet", "`R-reachable`",
                       "`R-latent`", "`W-test` a test gap", "`FP` a misreading or against a decision, ADR or the threat model",
                       "`Q` for the owner", "**`F` in a changed file or against a criterion is critical.**",
                       "FP → `Not findings:` with reason and reference", "Q → `add --class Q --priority <P1–P3>",
                       "one entry per cause however small", 'scripts/quality-register.py" add --class',
                       "it counts repeats", "Hand-overs → `## Traps`"):
            self.assertIn(needle, step_b)
        self.assertNotIn("Minor (deferred)", gate)
        self.assertIn("complex ones: one register entry per pattern", gate.split("## Step C", 1)[1])
        for needle in ("- Register: <n new, m repeats — ids | none>; Not findings:", "- Questions:",
                       "`docs/quality/` included", "the settled decisions (the phase's `Decisions:`",
                       "a finding against one is FP", "Exit 3 → `skipped: codex failed — <fallback line>`, never a substitute."):
            self.assertIn(needle, gate)
        contract = " ".join(text("analyzers/CONTRACT.md").split())
        for needle in ("One finding per row", "one row listing every location",
                       "At most 3 style notes"):
            self.assertIn(needle, contract)
        self.assertIn("**one row per pattern**", text("analyzers/similar-bugs.md"))
        st = " ".join(text("state.md").split())
        self.assertIn("`docs/quality/register.jsonl`", st)
        self.assertIn("`## Minor (deferred)` stays valid", st)
        skill = " ".join(text("SKILL.md").split())
        self.assertIn("`## CI` and `## Traps` to", skill)  # v4.87.0: the old name is state.md's (above)
        self.assertIn("`- Quality register: P1 <n>, P2 <n>, P3 <n> open`", " ".join(text("commands.md").split()))
        self.assertTrue((DEV / "scripts" / "quality-register.py").exists())

    def test_planning_from_the_register(self):
        # Owner 05.12.2026, package 2 of the register rebuild: D1 "precedence, no stop" (P1 before features),
        # D2 one quality phase per milestone plus a cause phase once a cause shows up three times, milestones
        # with a goal, a definition of done and about six phases; no rework milestones.
        skill = " ".join(text("SKILL.md").split())
        for needle in ("**P1 first:** `state-check.py check` reports `quality:`", "before `/dev next <N>`'s N too",
                       "no such finding → N runs",
                       "`Cause:` is architectural", "Register entries `planned: phase <N>` → `set` each `fixed: <sha>`",
                       "`, P1 open: <n>`", "Register: P1 <n> open", "goals (`Goal:`, `Done when:`)"):
            self.assertIn(needle, skill)
        self.assertIn("`cause rule:` → the cause phase", " ".join(text("gate.md").split()))
        cmd = " ".join(text("commands.md").split())
        for needle in ("## Quality and cause phases", "never one phase per entry or spelling",
                       "Milestone End plans it as the next milestone's first phase", "Features follow, no halt.",
                       "a key's open entries reported 3 times: 3 entries, or fewer reported more often",
                       "a key marked `[cause rule]` gets its cause phase right after it", "the guard red on the old code, green now",
                       "`quality-register.py verify --apply`", "never a follow-up or rework milestone",
                       "the **retrospective**: goal reached?", "next goal — one sentence for the next milestone",
                       "`Goal:` (one sentence: what users can do after it), `Done when:` (checkable) and at most ~6 phases",
                       "Milestones written before keep their form", "`Register: P1 <n> open`"):
            self.assertIn(needle, cmd)
        self.assertIn("`Done when:` (checkable", text("roadmap-creation.md"))
        self.assertIn("a `Cause:` phase's entries (`quality-register.py list --key <key>`)", " ".join(text("befragung.md").split()))

    def test_register_findings_come_before_features(self):
        # v4.49.0 RED (owner 2026-12-08, "Qualitätsphase erzwingen"): the rule "P1 first" existed as prose only; in
        # 11 of 12 projects no open P1 entry was planned into a phase and cause-rule keys waited weeks for a cause
        # phase. Now state-check.py reports it, and /dev next and the lead act on that finding.
        nxt = " ".join(text("next.md").split())
        for needle in ("`quality:`, `cause:` → before any feature phase (`/dev next <N>`: before N, then N)",
                       "or move the existing one as the milestone's next `[ ]` phase",
                       "A feature first only with the owner's verbatim approval",
                       '- Decisions: feature first: "<owner\'s words>" <YYYY-MM-DD>`'):
            self.assertIn(needle, nxt)
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("`state-check.py check` reports `quality:`/`cause:` → one task first", lead)
        self.assertIn("the others only once the check no longer reports it", lead)
        cmd = " ".join(text("commands.md").split())
        self.assertIn("`state-check.py check` reports `quality:` while P1 entries are open and no phase plans them", cmd)
        self.assertIn("(`check`: `cause:`)", cmd)

    def test_owner_questions_are_asked_without_being_told_to(self):
        # Owner 2026-12-12: "ask me about all open points … with options … and the Visual Companion": the stored
        # questions came up only in a Quality phase, as notes without background, and "what comes next?" did
        # not load this skill in an agent that leads the project from another folder (0 of 4 real messages).
        desc = text("SKILL.md").split("---", 2)[1]
        self.assertIn("/dev questions", desc)
        self.assertIn("when you lead a project that has a ROADMAP.md, even from another folder, and the user asks "
                      "what comes next, what is open or for the status", desc)
        self.assertLessEqual(len(desc.split('description: "', 1)[1].rstrip().rstrip('"')), 1024)
        self.assertIn('| `/dev status` ("what next?", "what is open?"), `questions`,', text("SKILL.md"))
        cmd = " ".join(text("commands.md").split()).split("## Open questions (`/dev questions [<ids>]`)", 1)[1].split(" ## ", 1)[0]
        for needle in ("list --questions", "**Check each** against the current code",
                       "**Complete** each `incomplete` one", "build the Visual Companion page and click through it first",
                       "P1 first, at most 4 per card", "No question as chat text or table",
                       'set <id> --status "answered: <phase N or owner YYYY-MM-DD>: <answer>"',
                       "4 `QUESTION` lines in one report"):
            self.assertIn(needle, cmd)
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn('`/dev questions`, "what now?", "what is open?"** — read only', lead)
        part = lead.split("## Open questions — asked, never listed", 1)[1].split(" ## ", 1)[0]
        for needle in ("without being told to", "Settled → one line with the source, not asked",
                       "go to one task, brief `/dev questions <ids>`", "**Ask** the others now, by card",
                       "**Answers** go verbatim with date to that task"):
            self.assertIn(needle, part)

    def test_owner_questions_halt_no_gate(self):
        # Owner 2026-12-05: questions come "in the quality phase". Before, a Q lived only in one gate summary's
        # `Questions:` line; a migration found 124 never asked, kept only in PR texts.
        gate = " ".join(text("gate.md").split())
        self.assertIn("ready to ask (`--help`), no halt now", gate)
        self.assertIn("Q → `add --class Q`", " ".join(text("gate-slim.md").split()))
        bef = " ".join(text("befragung.md").split())
        for needle in ("**A `Quality:` phase** (also via `/dev next <N>`) starts 4a with one such round of every open owner question",
                       '(`commands.md`, "Open questions")'):
            self.assertIn(needle, bef)
        self.assertIn("opens with the owner's open questions (`befragung.md`, \"Bundled round\")",
                      " ".join(text("commands.md").split()))
        self.assertIn("`questions.jsonl` the owner's open questions", " ".join(text("state.md").split()))

    def test_code_changes_only_through_dev(self):
        # v4.35.0 RED (owner 2026-12-05: "development always runs through /dev"): a task brief "quick fix,
        # no need for the process" in a repo with ROADMAP.md edited, committed and opened a PR outside /dev.
        sk = text("SKILL.md")
        self.assertIn("when a session or task outside a `/dev` run would change code there "
                      "(route it through `/dev`)", sk.split("---", 2)[1])
        flat = " ".join(sk.split())
        self.assertIn("**Code changes only through `/dev`.**", flat)
        self.assertIn("write no code; offer `/dev debug` for a defect, else `/dev add` then `/dev next`", flat)

    def test_first_quality_phase_run(self):
        # First real quality phase (2026-12-06): axe ran only in Step D, so a barrier a fix round made surfaced
        # after all rounds; an entry the owner split off lost its `Quality:` form.
        flat = lambda f: " ".join(text(f).split())
        g = flat("gate.md")
        self.assertIn("**The project's axe (or similar) specs** run on the changed views with the screenshots and "
                      "after each fix round that changes UI files, not only in Step D", g)
        self.assertIn("a part the owner cuts off (several parts, or one entry on its own) stays "
                      "`Phase <N>.<k>: Quality: …`", flat("commands.md"))

    def test_openbot_small_fixes(self):
        # OpenBot runs 04.-06.12.2026: `isolation: "worktree"` failed 79 times in tasks (their directory is the
        # agent's, not the repo); screens told the owner to answer "in the terminal"; the Stop hook never runs there.
        r = " ".join(text("runtime.md").split())
        self.assertIn("**Subagent worktrees:** `isolation: \"worktree\"` fails in a task (its directory is not the repo)", r)
        self.assertIn("worktree add <path beside it> -b <task branch> <base>` (Spec checker: `--detach <sha>`), dispatch without `isolation`", r)
        for f in ("gate.md", "execution-waves.md"):
            self.assertIn('(an OpenBot task: `runtime.md`, "Subagent worktrees")', text(f), f)
        self.assertIn("not on Codex or in OpenBot (not registered there); `check-evidence.py` and the merge helper guard the gate", r)
        for p in DEV.rglob("*.md"):
            if "tests" not in p.relative_to(DEV).parts:
                self.assertNotRegex(p.read_text(), r"(?i)\bterminal\b", str(p.relative_to(DEV)))

    def test_package_g_merge_main_conflicts_criteria_locators(self):
        # Report of a large web project, 06.12.2026: a dirty parallel phase PR ended the merge helper with exit 1;
        # after bringing in main the helper exited 6 until a `/dev check` record was written; a native module
        # built from older sources turned a parity test red; a Quality phase took its criteria from the brief,
        # not from the register; tasks guessed machine.py commands; loose text locators broke the deploy E2E.
        flat = lambda f: " ".join(text(f).split())
        ci = flat("ci.md")
        self.assertIn("**Bringing in `<main>`** (`git merge origin/<main>`; a pushed branch is never rebased)", ci)
        self.assertIn("sources of a generated or native artifact changed (native module, codegen) → rebuild it "
                      "before any test", ci)
        self.assertIn("code files that differ from both parents → `/dev check` on them (`dev-check.md`) right "
                      "after the merge commit, before the push and `DONE`; else the merge helper exits 6", ci)
        self.assertIn("**After a merge of `<main>`**", flat("dev-check.md"))
        lead = flat("openbot-lead.md")
        # v4.77.0: each exit code's next step is printed by `lead-register.py merge-end` (test_lead_register.py).
        self.assertIn("`<reg> merge-end <repo> <N> --exit <code>", lead)
        cmd = flat("commands.md")
        self.assertIn("**Criteria** (4a): one per entry of `quality-register.py list --planned <N>`", cmd)
        self.assertIn("not the `Decisions:` line or a brief", cmd)
        self.assertIn("`machine.py` commands: `port take`, `port free`, `port check`, `heavy run`, `heavy lock`, `heavy unlock`, "
                      "`heavy status`, `status`", flat("runtime.md"))
        e2e = flat("e2e-testing.md")
        self.assertIn("**Locators** (the deploy E2E is the last gate): role and accessible name first", e2e)
        self.assertIn("`getByText` only with `exact: true` inside a narrowed region", e2e)
        self.assertIn("**Red only under load**", e2e)

    def test_standard_frontmatter_and_align(self):
        # v4.44.0 RED (owner decision 2026-12-07, one flow for all projects): `/dev init` wrote no flow or
        # builder and asked only Overwrite/Cancel on an existing ROADMAP.md, so no project could be aligned.
        rc = text("roadmap-creation.md")
        for s in ("  second-opinion: codex\n  flow: lean\n  builder: codex\n", "`/dev init align`",
                  "## Align — `/dev init align`", "state-check.py\" align --dry-run", "verbatim",
                  "`docs/roadmap-archive/`", "It never changes a\n   phase's state", "`roadmap: align to the"):
            self.assertIn(s, rc)
        self.assertNotIn("gate: slim\n", rc.split("```yaml", 1)[1].split("```", 1)[0])
        self.assertIn("ROADMAP.md ≤ ~5000 (`state-check.py`)", text("state.md"))
        self.assertIn("- `frontmatter:`, `size:` of ROADMAP.md → offer `/dev init align`", text("next.md"))

    def test_archive_guards_and_project_rules(self):
        # v4.46.0 RED: align archived lines a project's guard test requires and wrote archive names its tests
        # do not read; the leads fixed it by hand, and the next align or milestone end would undo it.
        rc, cm = " ".join(text("roadmap-creation.md").split()), " ".join(text("commands.md").split())
        for s in ("**Guards first:** the dry run's `guards:`", "never into a hand fix after the tool",
                  "keep: ['[—]', '-core']", "prefix: roadmap-erledigt-", "Commit only green.",
                  "`left: STATE.md` → `state-old-format.md`, \"Migration\""):
            self.assertIn(s, rc)
        self.assertIn("`defaults.archive` applies, `roadmap-creation.md` Align step 2); run the `guards:` it names, "
                      "green → commit `roadmap: archive <milestone>`", cm)

    def test_base_run_is_a_gate_item(self):
        # Owner 2026-12-08: new tests run against the old code; green there blocks the gate (14 register
        # entries "passes on the old code"; gates claimed red→green as free text no script checked).
        gate, waves = " ".join(text("gate.md").split()), " ".join(text("execution-waves.md").split())
        self.assertIn("- [ ] Base run", text("gate.md"))
        self.assertIn("**Base run:** `python3 \"$DEV_DIR/scripts/base-run.py\" --base <phase base>`", gate)
        self.assertIn("A test green there cannot fail: critical, a fix round — unless it pins behaviour the change "
                      "must keep: `; guard <file::name>: <why>`", gate)
        self.assertIn("`base-run.py --base <its BASE>`", waves)
        self.assertIn("Typecheck + lint + tests, Base run, Production Build, E2E Tests", gate)  # rerun after a fix

    def test_base_run_builds_what_the_base_lacks_under_the_heavy_lock(self):
        # 2026-12-08: native tests on the base failed to load the unbuilt module and counted as red (missing).
        gate = " ".join(text("gate.md").split())
        self.assertIn("lacks (a native Node module) come out red there for that alone, which proves nothing: rerun "
                      "with `--prepare \"<its build command>\"` (built in the base tree", gate)
        # 2026-12-08 (same card): every base run is heavy and goes through the brake.
        self.assertIn("It is a heavy run: always inside `machine.py heavy run` (above).", gate)

    def test_ci_watch_skipped_is_not_red(self):
        # 2026-12-08: a workflow whose only job is skipped on purpose was reported red.
        ci = " ".join(text("ci.md").split())
        self.assertIn("a `skipped` run (a job's `if:` false) is not red", ci)
        self.assertIn("`none` → no run of this SHA appeared, or every run was skipped", ci)

    def test_weak_test_is_a_fix_round_not_a_register_note(self):
        # Owner 2026-12-08: a weak test triggers a fix round at once, never a register note (67 of 73
        # test-weakness entries stayed open). The register refuses them (quality-register.py add).
        gate, slim = " ".join(text("gate.md").split()), " ".join(text("gate-slim.md").split())
        self.assertIn("`W-test` a test gap outside the phase's own tests", gate)
        self.assertIn("**So is a weak test in a file the phase diff changes** (cannot fail, green on the phase base, "
                      "too loose, a mock or copy instead of the real path, a guard that misses cases — a guard test globs its "
                      "files and reports a planted `self-test` violation): it joins this gate's fix dispatch; `add` refuses it.", gate)
        self.assertIn("on unchanged lines, and so is a weak test there (`gate.md` Step B): it goes into the next fix round", slim)
        # A guard test without its planted violation is fixed, never undone or allowed away.
        self.assertIn("undo it (`guard-…`: add the self-test or glob instead)", gate)

    def test_shell_work_goes_to_a_cheap_runner_that_returns_a_verdict(self):
        # v4.58.0: phase main sessions spent ~62% of their Opus tokens on shell work (suites, CI waits, merges, logs),
        # each turn re-reading the large context. Mechanical steps go to a cheap subagent; the decisions stay.
        r = " ".join(text("runner.md").split())
        for needle in ("**Shell runner** (cheap, `models.md`)",
                       "You keep what decides: gate verdicts, reading a failure to pick the fix, scope.",
                       "never rerun to see whether it passes",
                       "`VERDICT: pass|fail|blocked`", "`STATE: <id before → after>` (`python3 \"$DEV_DIR/scripts/check-evidence.py\" id`",
                       "`CMD <n>: exit <code>;", "`FAILED:` test ids, at most 30", "`ERRORS:` per failing command its first error block per distinct failing file verbatim",
                       "`file:line: message`", "`CMD <n>: not run`", "Bash `timeout` 600000", "never merges", "at most 40 lines", "`LOG: <abs log>`", "**Log triage** (standard)",
                       "`MERGE: PR <n> <state>; commit <sha>; on origin/<main>: yes|no`", "`git merge-base --is-ancestor`",
                       "act on the verdict, never rerun the same step to read why it failed", "Test command without counts, `pass` without `STATE`, or a `STATE` that is not your `check-evidence.py id` now: no evidence",
                       "`Read` a window of `LOG`", "The fix dispatch gets `FAILED` and `ERRORS` verbatim"):
            self.assertIn(needle, r)
        self.assertIn("then `dispatch-footer.md`", r)
        m = " ".join(text("models.md").split())
        self.assertIn("| Shell runner (`runner.md`: given commands, a verdict back) | **cheap**; **Log triage** of a CI run or long log "
                      "(it judges relevance): **standard** |", m)
        g = " ".join(text("gate.md").split())
        self.assertIn("**Each run is a Shell runner's** (`runner.md`)", g)
        self.assertIn("a runner reads its log and exit code at the end, never you", g)
        self.assertIn("its `FAILED` and `ERRORS` go into the fix dispatch", g)
        self.assertIn("A Shell runner's verdict counts as read (`runner.md`)", g)
        self.assertIn("a Log triage runner reads the failing run(s) (`runner.md`: you see its verdict, never the raw log)",
                      " ".join(text("ci.md").split()))
        self.assertIn("have a Shell runner (`runner.md`) run the merged task's tests after each merge",
                      " ".join(text("execution-waves.md").split()))
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("At its end a Shell runner verifies it (`runner.md`, \"Merge\"); act on its verdict, not on the raw log", lead)
        self.assertIn("act on its verdict, not on the raw log: `<reg> merge-end <repo> <N> --exit <code> --on-main <yes|no>`", lead)
        self.assertIn("`runner.md`", " ".join(text("SKILL.md").split()))
        self.assertIn("(`models.md`, the Shell runner too)", " ".join(text("runtime.md").split()))

    def test_servers_a_check_started_stop_right_after_it(self):
        # v4.59.0 (machine overload): next-server with 3 cores and 5 GB stayed up after the check; the old rule said
        # "before you finish". Now: right after the check, mechanical (`port free --stop`, `port check`), a link stays.
        rt = " ".join(text("runtime.md").split())
        for needle in ("Stop what a check started right after it, not at task end",
                       "`port free <port> --holder <branch> --stop`",
                       "the project's documented stop (`docker compose down`, `docker rm -f <name>`); never one you did not start",
                       "Start servers on a `port take` port",
                       "`port check --holder <branch>` lists those still listening (exit 7)",
                       "Exception: the server behind a `Prototype:`/`URL:` link (`port take <repo> --holder <branch> --link`, left alone by `port check`) stays up until the lead releases it",
                       "`port free`, `port check`, `heavy run`"):
            self.assertIn(needle, rt)
        self.assertNotIn("before you finish", rt)
        runner = " ".join(text("runner.md").split())
        self.assertIn("**Servers:** a check that started a server or throwaway container ends with its stop (`runtime.md`) and "
                      "`port check --holder <branch>` last; a port it lists → `fail`, naming it", runner)
        self.assertIn("stop its server and database at the run's end (`runtime.md`)", " ".join(text("e2e-testing.md").split()))
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("machine.py port free <port> --holder {t.get('branch')} --stop", text("scripts/lead-register.py"))
        self.assertNotIn("lsof", lead)
        self.assertIn("`machine.py port take <repo> --holder <branch> --link`", " ".join(text("companion.md").split()))
        setup = " ".join((DEV.parent / "SETUP.md").read_text().split())
        for needle in ("`phase_max` (or `DEV_PHASE_MAX`, default 6)", "`phase_reserve`", "`DEV_PHASE_RESERVE=<repo name>=1`",
                       "`{\"phase_reserve\": {\"<repo name>\": 1}}`", "`port check --holder <name>`"):
            self.assertIn(needle, setup)

    def test_build_chain_codex_then_kimi_then_claude(self):
        # Owner 2026-12-09 (first): Kimi K3.1 Pro through OpenCode Go (flat rate, unused quota is wasted) takes the
        # Implementer and the Fix agent; Hy4 only after Kimi's Go limit; reviews, gate verdicts and the Security
        # review never go there. Owner 09.12.2026 (second): non-sensitive Implementer and Fix agent tasks go Codex
        # (Sol quota permitting) -> Kimi -> Claude; a task the owner waits for skips only Kimi; `builder: claude` wins.
        m = " ".join(text("models.md").split())
        r = " ".join(text("runtime.md").split())
        self.assertIn("| Build chain: Codex, Kimi (OpenCode Go) | Implementer, Fix agent attempts 1, 2, cause, not "
                      "sensitive: first `scripts/build-chain.py`, `runtime.md` |", m)
        # Owner 2026-12-14: the second attempt at a finding is Codex's while it has room, then Kimi (v4.86.0), then Claude.
        self.assertIn("**Only the Implementer and the Fix agent** (attempts 1, 2, cause)", r)
        self.assertIn("--out <file> --attempt <1|2|cause>`", r)
        self.assertIn("## Build chain: Codex, Kimi, Claude", r)
        self.assertIn("**Only the Implementer and the Fix agent**", r)
        self.assertIn("reviews, gate verdicts, the Security review, Spec checks, debug, decisions and the Shell "
                      "runner never do", r)
        self.assertIn("a 429, overload or timeout is not one", r)
        self.assertIn("Kimi builds anyway, Hy4 only when Kimi reports its Go limit", r)
        self.assertIn("`opencode-task.py quota` prints `free`", r)
        self.assertIn("only if `opencode-task.py quota` prints `free`", r)
        self.assertIn("Codex builds while its Sol quota allows; else, or failed, Kimi", r)
        self.assertIn("`--owner-waits` for a task the owner waits for: no Kimi (slower)", r)
        self.assertIn("A project's `defaults.builder: claude`: neither, but Kimi at a Claude limit", r)
        self.assertIn("non-sensitive task", r)
        self.assertIn("Exit 3: Claude does the task", r)
        self.assertIn("(`--brief`, `--out` outside it)", r)                         # 2026-12-14: 11 of 35 fallbacks
        self.assertIn("Exit 2 (`call error:`): correct the call, run it again", r)
        self.assertIn('python3 "$DEV_DIR/scripts/build-chain.py" run --brief <file> --head <sha> --out <file>', r)
        self.assertIn("counts against the task caps", r)
        self.assertIn("never merged unreviewed", r)
        script = (DEV / "scripts" / "opencode-task.py").read_text()
        self.assertIn("opencode-go/kimi-k3.1-pro", script)
        self.assertIn("opencode-go/hy4", script)
        self.assertIn("no extras beyond the request", script.lower())
        # no personal path or key in the public script
        self.assertNotIn("/Users/", script)
        self.assertNotRegex(script, r"sk-[A-Za-z0-9]{10,}")

    def test_codex_hang_and_sandbox_off_reach_the_owner(self):
        # 06.-09.12.2026: Codex hung at start (macOS quarantine); the scripts fell back silently for three days.
        r = " ".join(text("runtime.md").split())
        self.assertIn("A `codex-hang` (any Codex script) or `sandbox: OFF` line: verbatim as a `Warning:` line in your report.", r)
        self.assertIn("`codex-hang` → also a report `Warning:` (`runtime.md`).", " ".join(text("gate.md").split()))
        self.assertIn("its QUESTION, DONE or WAIT, `Warning:` and link lines", " ".join(text("openbot-lead.md").split()))

    def test_lead_own_questions_go_to_the_companion(self):
        # 2026-12-10: after a /dev run a lead asked the owner where a photo strip goes, via AskUserQuestion with
        # ASCII previews; the lead's check covered only task QUESTIONs. Owner: for every project.
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("**Your own question to the owner** (after a `/dev` run too): a look or layout choice goes to "
                      "the Visual Companion (`runtime.md`, \"Asking for the user\"; a task builds and clicks through "
                      "the page at desktop and phone width first), asked with its `URL:`", lead)
        self.assertIn("never a sketch or ASCII `preview` in `AskUserQuestion` (`hooks/ui-question-check.py` denies it). "
                      "Small details stay in chat.", lead)
        setup = " ".join((DEV.parent / "SETUP.md").read_text().split())
        self.assertIn("cmd = 'python3 \"$HOME/.claude/skills/dev/hooks/ui-question-check.py\"'", setup)
        self.assertIn('{"matcher": "AskUserQuestion", "hooks": [{"type": "command", "command": cmd}]}', setup)
        self.assertIn("The identical call repeated in the same session passes.", setup)
        self.assertIn("dev/hooks/ui-question-check.py", text("tests/check-setup.sh"))
        self.assertTrue(os.access(DEV / "hooks" / "ui-question-check.py", os.X_OK))

    def test_lead_does_not_write_product_code(self):
        # 2026-12-10: two leads built and fixed phases themselves (Bash heredocs, sed -i, Edit; seven own fix
        # rounds, no Fix agent, no build chain). Owner: dispatch, build chain first; a hook enforces it.
        g = " ".join(text("gate.md").split())
        self.assertIn("Never the main session's own edits, not even one line (`hooks/lead-edit-check.py` denies them).", g)
        self.assertIn("attempts 1 and 2 of a non-sensitive finding: `build-chain.py --attempt <1/2>` first", g)   # v4.86.0: not the phase
        self.assertIn("writes no product code until the gate commit", " ".join(text("execution.md").split()))
        # review C1: the debug flow inside a phase dispatches too (the hook would deny its own fix)
        self.assertIn("the debugger flow to one subagent with `debugger.md` as its brief",
                      " ".join(text("commands.md").split()))
        self.assertIn("red → fix dispatch", text("gate-slim.md"))
        setup = " ".join((DEV.parent / "SETUP.md").read_text().split())
        self.assertIn("cmd = 'python3 \"$HOME/.claude/skills/dev/hooks/lead-edit-check.py\"'", setup)
        self.assertIn('"matcher": "Edit|Write|MultiEdit|NotebookEdit|Bash"', setup)
        self.assertIn("dev/hooks/lead-edit-check.py", text("tests/check-setup.sh"))
        self.assertTrue(os.access(DEV / "hooks" / "lead-edit-check.py", os.X_OK))

    def test_setup_hook_registration_is_idempotent(self):
        # v4.65.0 review: `cmd in json.dumps(e)` never matched (json escapes the quotes in cmd), so a second run
        # added the hook again and it ran twice.
        import json, subprocess, sys, tempfile
        setup = (DEV.parent / "SETUP.md").read_text()
        snippets = re.findall(r"^python3 - (.*?)<<'PY'\n(.*?)\nPY$", setup, re.M | re.S)
        hooks = {"gate-check.py": "Stop", "agent-model-check.py": "PreToolUse", "ui-question-check.py": "PreToolUse",
                 "lead-edit-check.py": "PreToolUse"}
        self.assertEqual(len(snippets), 4)
        for args, code in snippets:
            name = next(h for h in hooks if h in code)
            with self.subTest(hook=name), tempfile.TemporaryDirectory() as home:
                os.makedirs(os.path.join(home, ".claude"))
                p = os.path.join(home, ".claude", "settings.json")
                with open(p, "w") as fh:
                    json.dump({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": []}]}}, fh)
                argv = [p] if args.strip() else []
                for _ in range(2):
                    subprocess.run([sys.executable, "-", *argv], input=code, text=True, check=True,
                                   capture_output=True, env={**os.environ, "HOME": home})
                entries = json.load(open(p))["hooks"][hooks[name]]
                self.assertEqual(sum(name in json.dumps(e) for e in entries), 1)
                self.assertLessEqual(len([f for f in os.listdir(os.path.dirname(p)) if ".bak-" in f]), 1)

    def test_late_fix_rounds_stay_in_the_gate(self):
        # v4.68.0 sent late small findings to the register to stop cascades; v4.76.0 (owner 2026-12-13: fix until
        # everything is fixed) fixes them too, a cascade gets a root-cause pass instead.
        g = " ".join(text("gate.md").split())
        self.assertIn("starts the next round k (fix dispatches run + 1). In a fixed finding's area it is that "
                      "finding's next attempt (`models.md` tier). A red run always blocks.", g)
        self.assertIn("None of it goes to the register, however late or small.", g)
        self.assertIn("a `parked` defect is critical", g)
        self.assertIn("`add` refuses it.", g)
        for old in ("From k = 3 on", "late:", "before round 3", "closing round"):
            self.assertNotIn(old, g)

    def test_fixing_goes_on_without_asking(self):
        # v4.76.0 (owner 2026-12-13): "nicht immer nach jeder Runde gefragt werden, sondern solange weitergefixt
        # werden, bis alles behoben ist, ohne mich zu fragen".
        flat = lambda f: " ".join(text(f).split())
        g, sk, slim, lead = flat("gate.md"), flat("SKILL.md"), flat("gate-slim.md"), flat("openbot-lead.md")
        self.assertIn("**Rounds run until nothing critical is open: no limit, halt or question about going on.**", g)
        self.assertIn("**New approach, not another patch:**", g)
        # v4.87.0 (owner 2026-12-14): counted by places, not rounds; a new finding ID per place restarted the
        # attempts, and the kind went 16 rounds before a root-cause pass.
        self.assertIn("still open after 3 attempts, or a third place with the same kind of defect (`kind: <mechanism>` "
                      "in each fix dispatch's `description`, across rounds)", g)
        self.assertIn("A cause that needs a product choice → `QUESTION` about that choice, never about the rounds.", g)
        self.assertIn("a guard's gap that takes deliberate hiding by the project's own developers", g)
        self.assertIn("Never for another fix round", sk)
        self.assertIn("`gate.md` Step B", slim)
        self.assertIn("whether to fix on", lead)
        for f in ("gate.md", "gate-slim.md", "SKILL.md"):
            for old in ("Backstop: halt", "At most 2 fix rounds", "approved round", "or 6 rounds", "no third round"):
                self.assertNotIn(old, flat(f), f)

    def test_status_and_milestone_end_point_to_deps(self):
        # v4.72.0: /dev never mentioned open security alerts or overdue updates; it only reports, /deps acts.
        c = " ".join(text("commands.md").split())
        status, end = c.split("## Milestone End")[0].split("## Open questions")[0], c.split("## Milestone End")[1]
        self.assertIn("the line of `deps-status.py` (repeat it, `not checked` too; change nothing; it fails → say so)", status)
        self.assertIn("the line of `deps-status.py`", end.split("6. **Show summary**")[1].split(" 7. ")[0])
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("`deps-status.py --root <main checkout>` (show its line)", lead)
        # The one-line session start stays fast: no network call there.
        self.assertNotIn("deps-status", text("SKILL.md"))

    def test_images_only_through_codex(self):
        # v4.74.0 (owner 2026-12-13): an image never costs OpenBot credits or a paid image API; only Codex's
        # image tool makes one, also in a subagent's or child task's work. No Codex → stop and report.
        r = " ".join(text("runtime.md").split())
        for s in ("**Images**", "only with Codex's image tool (`codex exec`", "never `openbot.generate_image`, `generate_video`",
                  "or another paid image API", "a brief that may need one says so", "No Codex → stop that step, report"):
            self.assertIn(s, r)
        self.assertIn("child tasks, images | `runtime.md`", text("SKILL.md"))

    def test_codex_reviews_first(self):
        # v4.73.0 (owner 2026-12-13): on a `pro` Codex plan Codex reviews instead of Claude where it wrote none
        # of the code; the Similar-bugs scan goes to Codex whoever built. A failed Codex run falls back to Claude.
        r = " ".join(text("runtime.md").split())
        sec = r.split("## Codex reviews first")[1].split("## ")[0]
        for s in ("`codex-quota.py quota --for primary` exits 0", "**Similar-bugs scan** (role `similar`), whoever built",
                  "Codex wrote none of it", "Kept Codex edits (`--keep-partial`), `codex-task.sh` edits and no record count as `codex`",
                  "no `codex` in a record its diff covers", "every fix dispatch in it (both)", "plus its scope's uncommitted and untracked changes",
                  "Then no `codex diff` or `codex fix` item", "evidence `codex primary`",
                  # review findings 2026-12-13: the reviews-first rule must not loosen the gate.
                  "a critical Security subject in `models.md`, even unreviewed",
                  "a Fix review's Diff review rerun (role `fix`; other reruns stay with their analyzer)",
                  "Any exit but 0, or no `Result:` line → the Claude item", "never `skipped`",
                  "Task review, Spec checker, Security, Tech-Stack"):
            self.assertIn(s, sec)
        self.assertNotIn("Task review and its re-reviews", sec)
        g = " ".join(text("gate.md").split())
        self.assertIn("Codex first: `runtime.md`", g.split("## Step C")[1].split("## Step D")[0])
        self.assertIn("Codex first replaces both; else Claude runs regardless.", g)
        self.assertIn("Similar-bugs scan only after a fixed critical (Codex first: `runtime.md`)",
                      " ".join(text("gate-slim.md").split()))
        # A small phase records its builder, else its Claude-built diff would count as Codex's.
        self.assertIn("Build route (no chain: `claude`) → `Route:` under `Phase base:`", " ".join(text("execution.md").split()))
        w = text("execution-waves.md")
        self.assertIn("Task 2: built (route codex)", w)
        self.assertNotIn("Codex first", " ".join(w.split()))
        self.assertIn("`dispatched`, `built`, `reviewed`", " ".join(w.split()))
        self.assertIn("**Task review as soon as a task finishes** (commit before every `review-package`)", " ".join(w.split()))
        self.assertIn("Codex edits kept: codex", w)
        self.assertIn("No `Builder:` line; Codex edits kept → `Route: codex`", " ".join(text("lean.md").split()))
        a = g.split("## Step A")[1].split("| Item |")[0]
        self.assertIn("Diff review: Codex first (`runtime.md`)", a)
        # lean.md keeps its own `Builder:` meaning (no line for a mixed build); the small phase records `Route:`.
        self.assertNotIn("`Builder: <route>`", " ".join(text("execution.md").split()))

    def test_build_chain_first_at_the_build_step(self):
        # v4.75.0: the build step itself names the chain; before, only a models.md row and runtime.md did, and
        # leads dispatched Claude for non-sensitive work. The hook holds the same line.
        e = " ".join(text("execution.md").split())
        setup, small = e.split("## Small phase")
        self.assertIn("**Who builds**", setup)
        self.assertIn("not sensitive → the build chain first (`runtime.md`), never straight to an implementer", setup)
        for reason in ("(sensitive: migration)", "`(chain: claude, <reasons>)`", "`(finish: <gap>)`"):
            self.assertIn(reason, setup)
        self.assertNotIn("One implementer with", small)
        w = " ".join(text("execution-waves.md").split())
        self.assertIn("a chain task (its implementer after exit 3 too) builds in its own `git worktree add -b task-<N>` from BASE", w)
        lean = " ".join(text("lean.md").split())
        self.assertIn("Claude implementer, capable tier: `(sensitive: <subject>)` |", lean)
        self.assertIn("Claude, `(ui)` in the `description` |", lean)
        r = " ".join(text("runtime.md").split())
        self.assertIn("an Implementer or Fix agent (attempts 1, 2, cause) without its reason to skip the build chain (`execution.md`)", r)
        setup_md = " ".join((DEV.parent / "SETUP.md").read_text().split())
        self.assertIn("build chain", setup_md.split("## `/dev` model hook")[1].split("## `/dev` UI question hook")[0])

    def test_fix_review_checks_only_what_changed_since_its_last_review(self):
        # v4.81.0: every fix round sent Security and the Spec checker over the whole fix diff since the wave again
        # (one phase: 26 critical-tier dispatches). A rerun now starts at the state that analysis last reviewed, so
        # nothing is read twice and nothing falls between two reruns. The first review stays complete.
        gate = " ".join(text("gate.md").split())
        step_a = gate.split("## Step A", 1)[1].split("## Step B", 1)[0]
        step_b = gate.split("## Step B", 1)[1].split("## Step C", 1)[0]
        for s in ("the analyses that had a critical finding or whose area the fix touches",
                  "each only on the diff since the `@state` it last reviewed (unclear: the wave's)",
                  "git diff <that @state> $(python3",
                  "untracked files included",
                  "Each open finding goes into one prompt to confirm closed",
                  "the Spec checker judges only their criteria and those the diff touches; its other verdicts stand"):
            self.assertIn(s, step_b)
        self.assertNotIn("against the wave's `@state`", step_b)
        self.assertIn("It numbers the acceptance criteria (C1, C2, …) and returns a verdict table first", step_a)

    def test_fable_searches_the_cause_and_the_chain_fixes_it(self):
        # v4.85.0 (owner 2026-12-14, "Fable sucht, Codex repariert"): Opus missed places Fable found (75 % vs 88 %),
        # so the root-cause pass stays critical and only searches; the one fix at the cause goes to the build chain
        # first when not sensitive, Claude reviews it as always; sensitive fixes stay with Claude.
        flat = lambda f: " ".join(text(f).split())
        g, m, r = flat("gate.md"), flat("models.md"), flat("runtime.md")
        # v4.87.0 (owner 2026-12-14): tier per models.md (critical only for a sensitive subject), 45 minutes.
        self.assertIn("a root-cause pass (`superpowers:systematic-debugging`, `Root-cause pass (kind: <mechanism>)`) "
                      "only searches, 45 minutes at most, then an interim report; its brief names the cause, every "
                      "place, one guard test", g)
        self.assertIn("one dispatch fixes all at the cause (shared part, redesign, removal), not sensitive: "
                      "`build-chain.py --attempt cause` first", g)
        self.assertIn("at the cause (`Fix agent (cause: <finding>)`) **capable**, sensitive **critical**", m)
        self.assertIn("**Fable runs, root-cause passes: 45 minutes at most, then an interim report** (findings, open "
                      "hypotheses, next step)", m)
        self.assertIn("Implementer, Fix agent attempts 1, 2, cause, not sensitive", m)
        self.assertIn("`--attempt cause` for the fix at the cause: Codex, Kimi, then Claude", r)
        # health or payroll data in a `ui` task is sensitive too (Codex review): the builder rule names them
        self.assertIn("SQL, server, deploy files, secrets, a critical Security subject in `models.md`) use the chain", r)

    def test_more_builds_and_fixes_go_to_codex_and_kimi(self):
        # v4.86.0 (owner 2026-12-14, "Mehr an Codex/Kimi"): a second attempt goes Codex, Kimi, Claude; a lean UI
        # phase's fixes and a fix only "sensitive" by its phase use the chain (`agent-model-check.py`).
        r = " ".join(text("runtime.md").split())
        self.assertIn("`--attempt 2` for a finding's second attempt (brief: why the first failed) and `--attempt cause` "
                      "for the fix at the cause: Codex, Kimi, then Claude.", r)
        self.assertNotIn("Codex, else Claude", r)
        self.assertIn("use the chain, lean UI fixes too; a fix is sensitive by its finding, not its phase;", r)

    def test_helpers_stop_at_their_answer_cap(self):
        # v4.86.0: one fable root-cause pass ran 682 answers (11 % of a day's Claude use); `hooks/helper_cap.py` stops
        # a /dev helper at 200 answers, fable 120; the lead continues from its interim report.
        r = " ".join(text("runtime.md").split())
        self.assertIn("**Helper cap** (`hooks/helper_cap.py`): a /dev helper stops at 200 answers (fable 120) with an "
                      "interim report; continue from it with a fresh helper or the chain.", r)
        cap = (DEV / "hooks" / "helper_cap.py").read_text()
        self.assertIn("CAP, CAP_FABLE, GRACE = 200, 120, 10", cap)
        self.assertIn('runtime.md \\"Helper cap\\"', cap)

    def test_reruns_share_one_capacity_check(self):
        # v4.91.0: one source for "free to rerun" (CI pressure below 0.5), shared by merge helper, /dev and deps.
        self.assertTrue((DEV / "scripts" / "ci_capacity.py").is_file())
        self.assertIn("ci_capacity.py\" rerun", " ".join(text("debugger.md").split()))
        deps = " ".join((DEV.parent / "deps" / "references" / "merge.md").read_text().split())
        self.assertIn("ci_capacity.py\" rerun", deps)

    def test_live_deploy_runs_without_a_card_and_sensitive_steps_keep_it(self):
        # v4.88.0 (owner 2026-12-14): a discussed live deploy with green CI and gate and a rollback goes live
        # unasked; live-database changes and store releases keep the card; decided is never asked again.
        skill = " ".join(text("SKILL.md").split())
        self.assertIn("Other production deploys, releases and tags, with their usual build, registry push and CI credentials: no halt (`ci.md`, \"Live deploy\").", skill)
        self.assertIn("- App-store releases, force-pushes", skill)
        # v4.91.0 (owner 2026-12-15): staging is decided like dev; only production databases keep the card.
        self.assertIn("Migrations and data changes on production databases, also inside a deploy", skill)
        self.assertNotIn("staging or production databases", skill)
        self.assertIn("it covers later commits and fix rounds unless the step changes. Decided is never asked again.", skill)
        # v4.92.0: leads ran store releases themselves and took an earlier wish as the approval.
        flat = " ".join(skill.split())
        self.assertIn("the card in `openbot-lead.md`; a task runs it, never the lead). An approval must name the action", flat)
        self.assertIn("or a wish at kickoff (\"then to the store\") is none", flat)
        self.assertNotIn("A plan describing the step is not approval.", skill)
        ci = " ".join(text("ci.md").split())
        for needle in ("## Live deploy", "a live-database migration or data change in it: `QUESTION` first (beyond dev: the lead's card)",
                       "**Rollback** first, in your answer", "core functions clicked through, tracking arrives",
                       "Red → roll back, recheck", "live <sha> checked"):
            self.assertIn(needle, ci)
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("a `QUESTION` a decision settles", lead)
        self.assertIn("--decided", lead)
        # v4.91.0: the owner's answer is stored with the question's step by one command; an exact match settles.
        self.assertIn("`<reg> answer <repo> <N or branch> --id <question id>`", lead)
        self.assertIn("[; step: <live-db|store-release|payment|message|secret|…> <exact target>]", lead)
        # v4.91.0: no automatic live merge without the task's rollback; live comes from its DONE.
        self.assertIn("live <no | after merge | by merge>; rollback <trigger, steps, time to restore | none>", lead)
        self.assertNotIn("--live yes", lead)
        self.assertIn("without them the lead does not merge", ci)
        self.assertIn("take it, go on\" (a live deploy: all `ci.md` \"Live deploy\" steps)", lead)
        self.assertIn("one about merge, CI, a dev or a `ci.md` live deploy", lead)

    def test_lead_never_defers_places_evidence_and_bundles_reports(self):
        # v4.103.0, owner 2026-12-16 ("warum muss ich immer nachfragen?"): leads ended turns on "start later", tasks
        # placed gate evidence where the merge helper does not read it, and leads relayed WAITs and send-backs.
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("**Never end a turn on \"start later\":** exit 5 or high load → `bash \"$DEV_DIR/scripts/load-ok.sh\" "
                      "--wait` (Bash `timeout` 600000), `--take` again; still full → one OpenBot routine per repo", lead)
        self.assertIn("A turn ends with tasks started, done or a question to the owner.", lead)
        self.assertIn("with this brief (verbatim, only `<…>` filled;", lead)
        self.assertIn("else `docs/gates/check-<date>-<slug>.md`. Each result ends with `@<state>`; after later code "
                      "changes or a merge of main: a new section for the new state.", lead)
        self.assertIn("DONE only once `merge-when-green.py --repo <path> --pr <n> --dry-run` prints `would merge`.", lead)
        self.assertIn("CI <sha|none> green;", lead)
        self.assertIn("**To the owner:** a finished result or a decision that is theirs", lead)
        self.assertIn("Anything else (a `WAIT`, a send-back, a merge refusal, a restart) ends your turn with no text.", lead)
        self.assertNotIn("pending;", lead)
        self.assertIn("CI <sha|none> green;", text("scripts/lead-register.py"))

    def test_merge_refusal_and_owner_reports(self):
        # v4.102.0, owner 2026-12-16: "das soll nicht wieder passieren" - a lead reported a merge refusal (exit 6, no
        # gate checklist) at length to the owner instead of sending it back. Eval old/new: back-to-task 7/9 -> 9/9, short 0/9 -> 7/9.
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("Exit 3, 4, 6: `merge-end` messages the task, not the owner; its next `DONE` restarts the helper.", lead)
        self.assertIn("result first, then what needs them; at most 3 points, no SHAs or exit codes;", lead)
        reg = text("scripts/lead-register.py")
        self.assertIn("has no `## Quality Gate` ", reg)
        self.assertIn("not the owner: its next DONE starts the merge again", reg)

    def test_lead_merges_ready_tasks_in_one_window(self):
        # Owner 2026-12-17: merge what is ready in one go, then CI and the deploy once for the final state.
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("--pr <n> --follow-deploy`, one more `--pr` per other task whose `DONE` awaits the merge", lead)
        self.assertIn("one helper per repo at a time", lead)
        self.assertIn("per `summary: #<pr> exit <code> [sha <sha>]` line (a `bisect:` line instead: start it likewise, use its lines)", lead)
        self.assertIn("adds per PR `MERGE: PR <n>", " ".join(text("runner.md").split()))

    def test_fable_security_only_at_step_a_and_final_sonnet_after_the_gate(self):
        # v4.107.0 (owner 2026-12-17): ~20 fable Security reviews in two days of one health-data project, one per fix
        # round; fable now runs at Step A and once on the final phase diff, fix-round reruns on opus. After the gate a
        # standard helper pushes and waits for CI; a code change comes back to the session.
        flat = lambda f: " ".join(text(f).split())
        g, m, r = flat("gate.md"), flat("models.md"), flat("runtime.md")
        self.assertIn("| Security review | **capable**; sensitive: **critical** at Step A and `Security review — final`, "
                      "**capable** in fix rounds |", m)
        self.assertIn("- [ ] Security review — final", text("gate.md"))
        self.assertIn("Its Security rerun: capable, sensitive too (`Security review (round <k>, capable: <subject>)`), "
                      "new findings critical.", g)
        self.assertIn("`Security review — final` (critical) once, after the last round, on the whole phase diff; never repeated", g)
        self.assertIn("`Post-gate handoff` subagent on **standard**", r)
        self.assertIn("It edits nothing: red CI, a conflict or a code change → it stops with its verdict; you repair", r)

    def test_lead_ends_owner_messages_with_now_line_and_cards(self):
        # Owner 2026-12-17: every message ends with what runs or what is awaited; open questions as option cards.
        lead = " ".join(text("openbot-lead.md").split())
        self.assertIn("last line `Jetzt: <what runs or is awaited>`", lead)
        self.assertIn("then open questions as cards (multi-select only when options combine)", lead)

    def test_fix_dispatch_ends_with_the_reply_format(self):
        # Eval 2026-12-17: without a reply format the fix agent's report missed status, commit or test counts (4/9 usable).
        gate = " ".join(text("gate.md").split())
        for needle in ('Its prompt ends: "Reply with only: per finding `F<n>: fixed|open',
                       "`COMMIT: none — <reason>`", "`VERIFIED: <command>: <pass>/<total>`", "`CONCERNS: none`"):
            self.assertIn(needle, gate)

    def test_word_budget(self):
        # Keep /dev lean: hot path read on every phase (models.md included since v4), whole skill not above v2.
        def words(f):
            return len(f.read_text().split())
        hot = sum(words(DEV / f) for f in ("SKILL.md", "gate.md", "execution.md", "state.md", "models.md"))
        # Hidden dirs (.pytest_cache writes a README.md) are tool artefacts, not skill text.
        files = [f for f in DEV.rglob("*.md") if "tests" not in f.relative_to(DEV).parts
                 and not any(p.startswith(".") for p in f.relative_to(DEV).parts)]
        sizes = sorted(((words(f), str(f.relative_to(DEV))) for f in files), reverse=True)
        total = sum(n for n, _ in sizes)
        # Hot path raised 2026-11-14 by owner decision for always-on UI/UX review (7500 → 7650).
        # Total raised 2026-11-23 by owner decision for the opt-in slim gate (38189 → 38404, +215).
        # Total raised 2026-11-30 by owner decision for the interview packages P1–P4 only: interview flow, domain
        # probe library, interview checkpoint, decision coverage (38404 → 39404, +1000). The hot path stays.
        # Lowered 2026-12-04 (owner: optimize for quality and speed): execution waves and the migration
        # details load only when needed (hot path 7609 → <=7300, total 39404 → 39330); then back to the owner's
        # 39404 for the per-phase builder in lean.md (owner decision 2026-12-04); 40500 for the
        # findings-register rebuild, packages 1 and 2 (owner decision 2026-12-05).
        # v4.73.0 (owner 2026-12-13): Codex reviews first lives in runtime.md (total 40500 → 40700); the hot path stays.
        # v4.103.0 (owner 2026-12-16): the lead's no-defer, evidence-placement and quiet-report rules (40700 → 40830).
        # v4.108.0 (owner 2026-12-17): the fix agent's reply format, +35 (hot path 7300 → 7335, total 40830 → 40865).
        msg = f"hot path {hot}/7335, total {total}/40865; largest: {sizes[:5]}"
        self.assertLessEqual(hot, 7335, msg)
        self.assertLessEqual(total, 40865, msg)


if __name__ == "__main__":
    unittest.main()

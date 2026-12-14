#!/usr/bin/env python3
# dev/hooks/agent-model-check.py
"""PreToolUse hook on the Agent tool (older name: Task): denies a subagent dispatch without `model`,
a dispatch on opus/fable for a role whose tier in `models.md` is at most standard, and in a /dev session a Claude
Implementer or Fix agent (attempts 1 and 2) that does not say why the build chain does not build.

Without `model` a subagent inherits the session's model, usually the most expensive one; `models.md`
says to name a model in every dispatch. The rule was missed often enough (correction rounds, ad-hoc
triage, research subagents) that it is enforced here instead of only written down.

- Denies when `tool_input.model` is missing or empty; the reason tells the agent to retry with a model.
- Ceiling (v4.54.0): seven days of logs had ~2/3 of Claude tokens on opus, half of it in subagents that
  named opus for roles `models.md` gives cheap or standard (Implementer, Fix agent attempt 1, Fix review,
  Similar-bugs scan, triage and classification chunks). The role is read from `description`; such a role
  on opus/fable is denied, the reason says to retry with sonnet (or haiku).
- v4.55.0: naming security, spec or milestone no longer lifts the cap of a standard role (7.6 M opus tokens
  went to "Fix review (security finding)" and the like). Exempt are only the Security review itself, /dev debug
  (the description starts with it or says `dev debug`), a Spec checker with a Domain model, milestone/pre-release
  full scans (soft roles such as the performance review), and a Fix agent whose description says `attempt 2` or
  higher (the tier follows the attempts on the same finding; a Fix agent without an attempt number counts as
  attempt 1). Fix review and Similar-bugs scan stay capped whatever else is named, "Security review of the fix"
  included.
- v4.57.0: a fable (critical tier) dispatch must name its reason in `description`, as `models.md` says: a
  `critical: <reason>` marker, a Fix agent at attempt 3 or higher, a Spec checker with a Domain model, `/dev debug`,
  or a Security review in a pre-release scan. Aligned with models.md in v4.57.1: Milestone End and other
  pre-release full scans are capable (opus), only the Security review of a pre-release full scan is critical;
  a Milestone End Security review is capable too. A fable dispatch without `description` is denied too. Otherwise
  it is denied with the accepted wording and `model: opus` as the way out. Opus is unaffected. A `subagent_type` of `Explore` is capped at sonnet like the Explore
  description (read-only search; the type is in `tool_input`, whatever the description says).
- v4.58.0: a description that starts with the Shell runner role (`Shell runner (full suite)`, also `Suite`, `Test`,
  `CI`, `Merge`, `Lint`, `Build` or `E2E runner`, after an optional `4.4`/`Phase 4:`/`Step D:` prefix; `runner.md`) is cheap tier and capped like a standard role, with `model: haiku` as the way
  out, and no exemption word lifts the cap (a re-run "after the fix" is no Fix agent attempt 2). `Log triage` at the start is
  standard whatever else is named. A capable role that only mentions a CI runner later in its description is unaffected.
- v4.75.0, build chain first: leads sent non-sensitive builds straight to Claude while the Codex quota was almost
  unused; nothing at the build step asked for the chain. In the main session of a /dev session (as lead-edit-check.py
  reads it: no `agent_id`, /dev loaded in the transcript), with an active claimed phase or phase work named in the description, an Implementer or a Fix agent at attempt 1 on any Claude
  model needs its reason in `description`: `sensitive: <subject>` (any; or `capable:` with a subject of
  SENSITIVE_SUBJECT), `chain: claude <why>` (the chain handed back or failed), `finish: <gap>` (the rest of a started build) or `ui` (lean.md). The hook trusts the reason; it does not look for the chain run.
- v4.75.0: an Implementer with such a sensitive subject may run on opus (`lean.md`: capable tier); before, the hook
  denied it and sensitive phases were built on sonnet. Fable stays denied, and so does opus for a Fix agent at attempt 1.
- v4.78.0 (owner 2026-12-14): fix agents were 23 % of four days' Claude use, a fable third attempt the largest part.
  Attempt 2 at a finding goes to the build chain first too (`--attempt 2`), and the attempt number alone no longer lifts
  fable: attempt 3 is opus; fable needs `sensitive: <subject>` at attempt 3 or higher, or `critical: <reason>` (the root-cause pass).
- v4.85.0 (owner 2026-12-14, "Fable sucht, Codex repariert"): the root-cause pass stays critical and only searches; the
  one fix at the cause (a Fix agent naming `cause:`, root cause or Ursache, whatever its attempt number: attempts restart)
  goes to the build chain first (`--attempt cause`), then Claude at capable; fable only when sensitive. On 13.12.2026
  three of four such fixes ran on fable inside the pass ("Fix agent (attempt 4: ...), root-cause pass").
- v4.86.0 (owner 2026-12-14, "Mehr an Codex/Kimi"): after v4.78.0 the Claude fixes left came through two marks: `(ui)`
  on every fix round of a lean UI phase, and `sensitive:` named for the phase ("sign-in files in phase") on toast and
  breakpoint fixes. `(ui)` now lifts the chain for the Implementer only; a Fix agent's `sensitive:` counts only with a
  subject of SENSITIVE_SUBJECT that does not name the phase ("phase" without a number; up to the next `,` or `;`), for
  the fix at the cause `critical:` likewise. An Implementer keeps any subject (lean.md).
- `effort` is not required: the hook input has no tool schema or host version, and hosts without the
  parameter (Claude Code before 2.1.292, Codex) could never satisfy it. The deny reason names the tier's effort.
- `subagent_type: "fork"` passes: a fork always runs on the parent's model and ignores `model`.
- Any other tool, unreadable input or a missing `tool_input` passes (fail-open).
"""
import importlib.util
import json
import os
import re
import sys

TIERS = ("cheap = haiku/low, standard = sonnet/medium, capable = opus/high, critical = fable/xhigh")
REASON = ("Modell nach models.md angeben: haiku|sonnet|opus|fable (dev skill: models.md; model/effort: "
          + TIERS + "). Without `model` the subagent inherits the session model. Retry the same call with "
          "`model` set, and `effort` where the tool has it.")
CEILING_REASON = ("Rolle laut models.md höchstens standard: Implementer, Fix agent attempt 1, Fix review, "
                  "Similar-bugs scan, Task/Diff review, Explore, research, Spec checker without Domain model, "
                  "triage run on " + TIERS.split(", ")[1] + " (haiku/low where models.md says cheap), never "
                  "opus/fable, even when the description also says security, spec, milestone or full. Retry the "
                  "same call with `model: sonnet` (an Implementer of sensitive work may use opus: `(sensitive: <subject>)`). A different role (capable/critical in models.md) → describe it "
                  "by that role in `description`, with its reason: `Security review (critical: sign-in)`.")
FABLE_REASON = ("Fable = critical tier (models.md; " + TIERS + "): a fable dispatch names its reason in `description`: "
                "`(critical: <reason>)` as in `Security review (critical: sign-in)` (sign-in, permissions, payments, "
                "crypto, secrets, health or personal data, shared-data migration), a Fix agent at the third attempt on "
                "the same sensitive finding `Fix agent (attempt 3, sensitive: payments: F3)`, a Spec checker with a Domain model, `/dev debug`, or a "
                "Security review in a pre-release scan (Milestone End and other scans, a bare \"full\" too, are capable); "
                "a fix at the cause only when sensitive. "
                "No such reason: retry with `model: opus` (capable, effort high).")
EXPLORE_REASON = ("`subagent_type: Explore` is standard tier at most (read-only search, models.md; "
                  + TIERS.split(", ")[1] + "), whatever `description` says: retry the same call with `model: sonnet` "
                  "(haiku for a pure lookup). A role that needs opus/fable is not an Explore agent: dispatch it as "
                  "`general-purpose` and name its role and reason in `description`.")
RUNNER_REASON = ("Shell runner (runner.md) is cheap tier (models.md; " + TIERS.split(", ")[0] + "), never opus/fable: it only "
                 "runs the commands it is given and returns a verdict, whatever else `description` says. Retry the same "
                 "call with `model: haiku` (sonnet only for log triage).")
FIX_REASON = (" Fix agent: the tier follows the attempts on the same finding, not the round: attempt 1 standard "
              "(sonnet); attempts 2 and 3 capable (opus), a sensitive attempt 3 critical (fable), named in `description`: "
              "`Fix agent (attempt 3: F3)`; a round takes its highest attempt.")
CHAIN_REASON = ("DEV-BUILD-CHAIN: Codex builds first (runtime.md \"Build chain\"). This Implementer / Fix agent (attempts 1, 2, cause) names no "
                "reason why Claude builds. Not sensitive → do not dispatch it; commit what is open, then in the clean "
                "task worktree, in the background: `python3 \"$DEV_DIR/scripts/build-chain.py\" run --brief <file> "
                "--head <sha> --out <file> --attempt <1|2|cause>` (`--out` outside the worktree; 2 = a second attempt at a finding; cause = the one "
                "fix at the cause after a root-cause pass, which only searches). A Claude agent only with its reason in `description`: "
                "`(chain: claude, <its reasons>)` after the chain printed `route: claude` or failed; `(finish: <gap>)` for the rest of a "
                "started build; `(sensitive: <subject>)`, with the colon, for auth, security, migration, data, SQL, server, deploy "
                "files or secrets (a Fix agent: what its finding touches, not the phase's type); `(attempt 3: <finding>)` for a third "
                "attempt at the same finding; `(ui)` only for the Implementer with `flow: lean`, never a Fix agent. Model: sonnet, opus for attempt 2 (models.md); a sensitive Implementer may run on "
                "opus. Write only a reason that is true.")

# Real exempt roles: /dev debug, the Security review itself, a Spec checker with a Domain model. Each is read from
# the role's own position, not from a word anywhere in the description.
DEBUG_ROLE = re.compile(r"^\W*debug|\bdev\s+debug", re.I)
SECURITY_ROLE = re.compile(
    r"^\W*(?:(?:gate|mandatory|pre-?release|milestone(?:\s+end)?|full)\W+)*secur\w*\s+(?:review|audit|scan|analy\w*)", re.I)
SECURITY_ANYWHERE = re.compile(r"secur\w*\s+(?:review|audit|scan|analy\w*)", re.I)
SPEC_CHECK = re.compile(r"\bspec[-\s]?check", re.I)
DOMAIN_MODEL = re.compile(r"domain[-\s]?model", re.I)
# Milestone End and pre-release full scans lift only the soft standard roles (performance, stack, a11y reviews …).
MILESTONE = re.compile(r"milestone|\bM\d+\b|\bfull\b|pre-?release", re.I)
# The Shell runner role (runner.md), read from the start of the description: cheap whatever else is named.
_ROLE_PREFIX = r"^\W*(?:(?:\d+(?:\.\d+)*|phase\s*\w+|step\s*\w+|gate)\W+)*"   # "4.4 ", "Phase 4: ", "Gate Step D: "
RUNNER_ROLE = re.compile(_ROLE_PREFIX + r"(?:shell|suite|test|ci|merge|lint|build|e2e)[-\s_]+runners?\b", re.I)
TRIAGE_ROLE = re.compile(_ROLE_PREFIX + r"log[-\s_]*triage\b", re.I)  # standard tier, no exemption word lifts it either
# Standard whatever else the description says: no exemption word reaches them (v4.55.0).
ALWAYS_CAPPED = re.compile(
    r"\bfix(?:es)?[-\s]?review(?:er)?\b|\breview\s+fix\b"    # Fix review, every round
    r"|\breview\s+of\s+(?:the\s+)?fix(?:es)?\b|\bfix\s+diff\b"  # "Security review of the fix": a Fix review
    r"|\bsimilar[-\s]bugs?\b",                         # Similar-bugs scan, every round
    re.I)
FIX_AGENT = re.compile(r"\bfix(?:es|ing)?\b|\bgate[-\s]*fix|\bfix(?:\s+|-?)r(?:ou|u)nde?\b", re.I)
ATTEMPT = re.compile(r"\b(?:attempt|versuch)\W{0,3}0*(\d+)", re.I)
# "2nd attempt", "2. Versuch"; not the round number before "attempt 1" ("Fix round 7 attempt 1")
NTH_ATTEMPT = re.compile(r"\b0*(\d+)(?:st|nd|rd|th|\.)?\s*(?:attempt|versuch)(?!\W{0,3}\d)", re.I)
WORD_ATTEMPT = re.compile(r"\b(?:(second|zweite[rn]?)|third|dritte[rn]?)\s+(?:attempt|versuch)", re.I)
HARD_STANDARD = re.compile(
    r"^[\s\d.:#()/-]*implement"                       # Implementer: "Implement Phase 12", "4.4 Implement …"
    r"|\b(?:task|diff)\s+review\b|\breview\s+of\s+(?:the\s+)?diff\b"
    r"|\bexplor(?:e|ation|ing)\b|\bresearch\b|\bspec[-\s]?check(?:er|s|ing)?\b"
    r"|\btriage\b",
    re.I)
SOFT_STANDARD = re.compile(
    r"\b(?:performance|tech[-\s]?stack|accessibility|a11y|ux|polish|design)\s+review\b"
    r"|\b(?:classify|classification|sort(?:ing)?|dedupe)\b",
    re.I)
# Who builds (v4.75.0): the Implementer, and the Fix agent by its own name (not "verify the fix", "fix check").
_BUILD_PREFIX = r"^\W*(?:(?:\d+(?:\.\d+)*|(?:phase|step|task|wave)\s*\w+(?:\.\w+)*|gate)\W+)*"
IMPLEMENTER = re.compile(
    _BUILD_PREFIX + r"implement(?:er|s|ing|ier\w*|ation(?!\s+(?:review|plan)))?\b"
    r"|^\W*(?:phase|task)\s[^:(]*\bumsetzen\b", re.I)
FIX_ROUND = re.compile(r"\bfix(?:es|ing)?[-\s]*(?:agent|r(?:ou|u)nde?|dispatch|attempt)\b", re.I)
FIX_BUILD = re.compile(
    _BUILD_PREFIX + r"(?:gate[-\s]*)?(?:fix(?:es|ing)?(?![-\w])(?!\s+(?:check|verif|opinion|diff|scan|finder|plan))"
    r"|fix[-\s]*(?:agent|r(?:ou|u)nde?|dispatch|attempt)\b)", re.I)
# A review, a check or research that only names the fix or the build, and a merge conflict (the chain needs a clean tree).
NO_BUILD = re.compile(
    r"(?<!after )(?<!from )\breview\s*(?:$|[(:,]|of\b|(?:phase|round|runde|task)\b|\d)|\bspec[-\s]?check|\bresearch\b"
    r"|(?<![\w-])pr(?:ü|ue)f(?:en|ung)\b(?!\.)|\bconflicts?\b|\bkonflikte?\b", re.I)
FIX_AGENT_NAME = re.compile(r"\bfix[-\s]*agent\b|\bimplementer\b", re.I)
REVIEW_FINDINGS = re.compile(r"\bfix(?:es)?\s+review\s+(?:finding|comment|point)", re.I)
# Work of a phase by its wording, for a lead whose folder does not show the claimed phase (worktree, OpenBot).
PHASE_WORK = re.compile(r"\b(?:phase|task|wave|gate|attempt|versuch|implementer|fix[-\s]*(?:agent|r(?:ou|u)nde?|dispatch))\b"
                        r"|\b\d+\.\d+|\bfixrunde", re.I)
SENSITIVE_SUBJECT = (
    r"(?:auth|sign-?in|log-?in|session|permission|secur|csp\b|jwt|migrat|\bdata|\bdaten|personal|health|sql|\bdb\b"
    r"|\bserver|\bproxy|deploy|docker|compose|infra|\bci\b|workflow|secret|token|credential|\bkeys?\b|crypt|payment"
    r"|passw|billing|\brls\b|nginx|patient|gesundheit|verschl|zahlung|privacy|datenschutz|pseudonym"
    r"|xss|csrf|ssrf|inject|cookie|cors\b|passkey|webauthn|\bmfa\b|\b2fa\b|totp|privileg|\bidor\b)")
_NOT = r"(?<!not )(?<!not-)(?<!non )(?<!non-)(?<!nicht )(?<!un)"
# `sensitive:` counts with any subject (the hook trusts it); `capable:` only with a sensitive one.
SENSITIVE_MARK = re.compile(_NOT + r"\b(?:(?:sensitive|sensibel)\s*:\s*[^\s)]|capable\s*:\s*[^)]*?" + SENSITIVE_SUBJECT + ")", re.I)
CHAIN_MARK = re.compile(r"\bchain(?:\s+route)?\s*:\s*claude\b|\bfinish\s*:\s*[^\s)]", re.I)
UI_MARK = re.compile(r"\(ui\s*[,)]", re.I)   # lean.md: the UI Implementer only; its fixes go to the chain (v4.86.0)
# A fix is sensitive by what its finding touches (v4.86.0): a sensitive subject, not the phase's type.
# A subject ends at the next field; "the auth phase", "phase is auth" name the phase, "in phase 4" only where.
FIX_SENSITIVE = re.compile(_NOT + r"\b(?:sensitive|sensibel|capable)\s*:\s*([^),;]*)", re.I)
CRITICAL_SUBJECT = re.compile(_NOT + r"\b(?:critical|kritisch)\s*:\s*([^),;]*)", re.I)
PHASE_SCOPE = re.compile(r"\bphase(?!\s*\d)", re.I)
EXPENSIVE = re.compile(r"opus|fable", re.I)
FABLE = re.compile(r"fable", re.I)
# Reasons that lift a fable (critical) dispatch, v4.57.0; each as models.md / commands.md / gate.md word them.
CRITICAL_MARK = re.compile(r"(?<![\w-])(?<!not )(?<!non )(?:critical|kritisch)\s*:\s*[^\s)]", re.I)
PRE_RELEASE = re.compile(r"pre-?release", re.I)
# The one fix at the cause after a root-cause pass (gate.md, v4.85.0): a build role that names the cause.
CAUSE = re.compile(r"\bcause\s*[:,)]|\broot[-\s]?cause\b|\bat\s+the\s+cause\b|\bursache\b", re.I)


def cause_fix(desc):
    if any(p.search(desc) for p in (RUNNER_ROLE, TRIAGE_ROLE, SECURITY_ROLE)):
        return False   # a review or runner that only mentions the fixer
    return bool(CAUSE.search(desc) and (FIX_BUILD.search(desc) or FIX_AGENT_NAME.search(desc)))


def fix_sensitive(desc, pattern=FIX_SENSITIVE):
    return any(re.search(SENSITIVE_SUBJECT, s, re.I) and not PHASE_SCOPE.search(s) for s in pattern.findall(desc))


def cause_sensitive(desc):
    return fix_sensitive(desc) or fix_sensitive(desc, CRITICAL_SUBJECT)


def max_attempt(desc):
    """The highest attempt named."""
    return max([int(n) for p in (ATTEMPT, NTH_ATTEMPT) for n in p.findall(desc)]
               + [2 if second else 3 for second in WORD_ATTEMPT.findall(desc)], default=0)


def sensitive_implementer(desc):
    return bool(IMPLEMENTER.search(desc) and not FIX_ROUND.search(desc) and SENSITIVE_MARK.search(desc))


def chain_skipped(desc):
    """True for an Implementer or Fix agent (attempts 1 and 2) whose description names no reason to skip the build chain."""
    if any(p.search(desc) for p in (RUNNER_ROLE, TRIAGE_ROLE, DEBUG_ROLE, SECURITY_ROLE)):
        return False
    if ALWAYS_CAPPED.search(desc) and not REVIEW_FINDINGS.search(desc):
        return False
    if NO_BUILD.search(desc) and not FIX_AGENT_NAME.search(desc):
        return False
    if not (IMPLEMENTER.search(desc) or FIX_BUILD.search(desc)):
        return False
    if cause_fix(desc):
        return not (cause_sensitive(desc) or CHAIN_MARK.search(desc))
    if IMPLEMENTER.search(desc) and not FIX_ROUND.search(desc):
        return max_attempt(desc) < 3 and not (SENSITIVE_MARK.search(desc) or CHAIN_MARK.search(desc) or UI_MARK.search(desc))
    return max_attempt(desc) < 3 and not (fix_sensitive(desc) or CHAIN_MARK.search(desc))


def dev_phase_dispatch(data, desc):
    """A dispatch of the lead in a /dev phase, read as lead-edit-check.py reads it: /dev loaded in the transcript, and
    this checkout has a claimed active phase or the description itself names phase work. An error here means no."""
    if data.get("agent_id"):
        return False
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead-edit-check.py")
        spec = importlib.util.spec_from_file_location("lead_edit_check", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not mod.dev_loaded(data):
            return False
        if PHASE_WORK.search(desc):
            return True
        root = mod.find_root(data["cwd"]) if isinstance(data.get("cwd"), str) else None
        return bool(root and mod.active_phase(root))
    except Exception:
        return False


def capped_reason(desc, model=""):
    """The deny reason when `desc` names a role of at most standard tier, else None."""
    if RUNNER_ROLE.search(desc):
        return RUNNER_REASON
    if TRIAGE_ROLE.search(desc):
        return CEILING_REASON
    if ALWAYS_CAPPED.search(desc):
        return CEILING_REASON
    if DEBUG_ROLE.search(desc) or SECURITY_ROLE.search(desc):
        return None
    if sensitive_implementer(desc) and not FABLE.search(model):
        return None
    if cause_fix(desc):
        return None
    if FIX_AGENT.search(desc):
        return None if max_attempt(desc) >= 2 else CEILING_REASON + FIX_REASON
    if SECURITY_ANYWHERE.search(desc) or (SPEC_CHECK.search(desc) and DOMAIN_MODEL.search(desc)):
        return None
    if HARD_STANDARD.search(desc):
        return CEILING_REASON
    if SOFT_STANDARD.search(desc) and not MILESTONE.search(desc):
        return CEILING_REASON
    return None


def fable_reason_missing(desc):
    """True when a fable dispatch names none of the reasons models.md gives for the critical tier."""
    if cause_fix(desc):
        return not cause_sensitive(desc)
    if CRITICAL_MARK.search(desc) or DEBUG_ROLE.search(desc):
        return False
    if SPEC_CHECK.search(desc) and DOMAIN_MODEL.search(desc):
        return False
    if FIX_AGENT.search(desc) and not SECURITY_ROLE.search(desc):
        return max_attempt(desc) < 3 or not SENSITIVE_MARK.search(desc)
    # models.md: critical only for a Security review in a pre-release full scan; Milestone End scans are capable
    # (a bare "full" does not count: commands.md calls the Milestone End Security review "full mode" too)
    return not (SECURITY_ANYWHERE.search(desc) and PRE_RELEASE.search(desc))


def explore_type(inp):
    t = inp.get("subagent_type")
    return isinstance(t, str) and t.strip().lower().rsplit(":", 1)[-1] == "explore"


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def main():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in ("Agent", "Task"):
            return
        inp = data.get("tool_input")
        if not isinstance(inp, dict) or inp.get("subagent_type") == "fork":
            return
        desc = inp.get("description")
        desc = desc[:500] if isinstance(desc, str) else ""
        chain = CHAIN_REASON if chain_skipped(desc) and dev_phase_dispatch(data, desc) else ""
        model = inp.get("model")
        if not (isinstance(model, str) and model.strip()):
            deny(f"{REASON} {chain}".strip())
            return
        if chain:
            deny(chain)
            return
        if not EXPENSIVE.search(model):
            return
        if explore_type(inp):
            deny(EXPLORE_REASON)
            return
        reason = capped_reason(desc, model)
        if reason:
            deny(reason)
        elif FABLE.search(model) and fable_reason_missing(desc):
            deny(FABLE_REASON)
    except Exception:
        return


if __name__ == "__main__":
    main()

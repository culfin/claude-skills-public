#!/usr/bin/env python3
# dev/hooks/agent-model-check.py
"""PreToolUse hook on the Agent tool (older name: Task): denies a subagent dispatch without `model`,
and a dispatch on opus/fable for a role whose tier in `models.md` is at most standard.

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
- `effort` is not required: the hook input has no tool schema or host version, and hosts without the
  parameter (Claude Code before 2.1.292, Codex) could never satisfy it. The deny reason names the tier's effort.
- `subagent_type: "fork"` passes: a fork always runs on the parent's model and ignores `model`.
- Any other tool, unreadable input or a missing `tool_input` passes (fail-open).
"""
import json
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
                  "same call with `model: sonnet`. A different role (capable/critical in models.md) → describe it "
                  "by that role in `description`, with its reason: `Security review (critical: sign-in)`.")
FABLE_REASON = ("Fable = critical tier (models.md; " + TIERS + "): a fable dispatch names its reason in `description`: "
                "`(critical: <reason>)` as in `Security review (critical: sign-in)` (sign-in, permissions, payments, "
                "crypto, secrets, health or personal data, shared-data migration), a Fix agent at the third attempt on "
                "the same finding `Fix agent (attempt 3: F3)`, a Spec checker with a Domain model, `/dev debug`, or a "
                "Security review in a pre-release scan (Milestone End and other scans, a bare \"full\" too, are capable). "
                "No such reason: retry with `model: opus` (capable, effort high).")
EXPLORE_REASON = ("`subagent_type: Explore` is standard tier at most (read-only search, models.md; "
                  + TIERS.split(", ")[1] + "), whatever `description` says: retry the same call with `model: sonnet` "
                  "(haiku for a pure lookup). A role that needs opus/fable is not an Explore agent: dispatch it as "
                  "`general-purpose` and name its role and reason in `description`.")
RUNNER_REASON = ("Shell runner (runner.md) is cheap tier (models.md; " + TIERS.split(", ")[0] + "), never opus/fable: it only "
                 "runs the commands it is given and returns a verdict, whatever else `description` says. Retry the same "
                 "call with `model: haiku` (sonnet only for log triage).")
FIX_REASON = (" Fix agent: the tier follows the attempts on the same finding, not the round: attempt 1 standard "
              "(sonnet); attempt 2 capable (opus), attempt 3 critical (fable), named in `description`: "
              "`Fix agent (attempt 2: F3)`; a round takes its highest attempt.")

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
ATTEMPT = re.compile(r"\b(?:attempt|versuch)\W{0,3}0*(\d+)|\b0*(\d+)(?:st|nd|rd|th)?\s*(?:attempt|versuch)", re.I)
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
EXPENSIVE = re.compile(r"opus|fable", re.I)
FABLE = re.compile(r"fable", re.I)
# Reasons that lift a fable (critical) dispatch, v4.57.0; each as models.md / commands.md / gate.md word them.
CRITICAL_MARK = re.compile(r"(?<![\w-])(?<!not )(?<!non )(?:critical|kritisch)\s*:\s*[^\s)]", re.I)
PRE_RELEASE = re.compile(r"pre-?release", re.I)


def capped_reason(desc):
    """The deny reason when `desc` names a role of at most standard tier, else None."""
    if RUNNER_ROLE.search(desc):
        return RUNNER_REASON
    if TRIAGE_ROLE.search(desc):
        return CEILING_REASON
    if ALWAYS_CAPPED.search(desc):
        return CEILING_REASON
    if DEBUG_ROLE.search(desc) or SECURITY_ROLE.search(desc):
        return None
    if FIX_AGENT.search(desc):
        attempts = [int(n) for pair in ATTEMPT.findall(desc) for n in pair if n]
        return None if attempts and max(attempts) >= 2 else CEILING_REASON + FIX_REASON
    if SECURITY_ANYWHERE.search(desc) or (SPEC_CHECK.search(desc) and DOMAIN_MODEL.search(desc)):
        return None
    if HARD_STANDARD.search(desc):
        return CEILING_REASON
    if SOFT_STANDARD.search(desc) and not MILESTONE.search(desc):
        return CEILING_REASON
    return None


def fable_reason_missing(desc):
    """True when a fable dispatch names none of the reasons models.md gives for the critical tier."""
    if CRITICAL_MARK.search(desc) or DEBUG_ROLE.search(desc):
        return False
    if SPEC_CHECK.search(desc) and DOMAIN_MODEL.search(desc):
        return False
    if FIX_AGENT.search(desc) and not SECURITY_ROLE.search(desc):
        attempts = [int(n) for pair in ATTEMPT.findall(desc) for n in pair if n]
        return not (attempts and max(attempts) >= 3)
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
        model = inp.get("model")
        if not (isinstance(model, str) and model.strip()):
            deny(REASON)
            return
        if not EXPENSIVE.search(model):
            return
        if explore_type(inp):
            deny(EXPLORE_REASON)
            return
        desc = inp.get("description")
        desc = desc if isinstance(desc, str) else ""
        reason = capped_reason(desc)
        if reason:
            deny(reason)
        elif FABLE.search(model) and fable_reason_missing(desc):
            deny(FABLE_REASON)
    except Exception:
        return


if __name__ == "__main__":
    main()

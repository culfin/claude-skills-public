#!/usr/bin/env python3
# dev/hooks/agent-model-check.py
"""PreToolUse hook on the Agent tool (older name: Task): denies a subagent dispatch without `model`,
and a dispatch on opus/fable for a role whose tier in `models.md` is at most standard.

Without `model` a subagent inherits the session's model, usually the most expensive one; `models.md`
says to name a model in every dispatch. The rule was missed often enough (correction rounds, ad-hoc
triage, research subagents) that it is enforced here instead of only written down.

- Denies when `tool_input.model` is missing or empty; the reason tells the agent to retry with a model.
- Ceiling (v4.54.0): seven days of logs had ~2/3 of Claude tokens on opus, half of it in subagents that
  named opus for roles `models.md` gives cheap or standard (Implementer, Fix agent rounds 1-2, Fix review,
  Similar-bugs scan, triage and classification chunks). The role is read from `description`; such a role
  on opus/fable is denied, the reason says to retry with sonnet (or haiku). A description naming security,
  debug, spec checking or milestone/full scans is never capped; round 3+ fix agents keep opus/fable.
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
CEILING_REASON = ("Rolle laut models.md höchstens standard: Implementer, Fix agent rounds 1-2, Fix review, "
                  "Similar-bugs scan, triage/classification run on " + TIERS.split(", ")[1] + " (haiku/low "
                  "where models.md says cheap), never opus/fable. Retry the same call with `model: sonnet`. "
                  "A different role (capable/critical in models.md) → describe it by that role in `description`.")

EXEMPT = re.compile(r"secur|debug|spec.?check|domain|milestone|\bM\d+\b|\bfull\b|pre-?release", re.I)
STANDARD_ROLE = re.compile(
    r"^[\s\d.:#()/-]*implement"                       # Implementer: "Implement Phase 12", "4.4 Implement …"
    r"|\bfix(?:es)?\s+review\b|\breview\s+fix\b"      # Fix review, every round
    r"|\bsimilar[-\s]bugs?\b"                         # Similar-bugs scan, every round
    r"|\bfix(?:\s+|-?)r(?:ou|u)nde?\s*0*[12]\b(?!\.)"      # Fix agent rounds 1-2 ("Fix round 2", "Fixrunde 1")
    r"|\b(?:task|diff|performance|tech[-\s]?stack|accessibility|a11y|ux|polish|design)\s+review\b"
    r"|\breview\s+of\s+(?:the\s+)?diff\b"             # the standard reviews of the gate
    r"|\b(?:triage|classify|classification|sort(?:ing)?|dedupe)\b",  # triage, sorting, deduplication
    re.I)
EXPENSIVE = re.compile(r"opus|fable", re.I)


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
        desc = inp.get("description")
        if (isinstance(desc, str) and EXPENSIVE.search(model) and STANDARD_ROLE.search(desc)
                and not EXEMPT.search(desc)):
            deny(CEILING_REASON)
    except Exception:
        return


if __name__ == "__main__":
    main()

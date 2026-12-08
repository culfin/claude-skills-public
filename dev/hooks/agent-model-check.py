#!/usr/bin/env python3
# dev/hooks/agent-model-check.py
"""PreToolUse hook on the Agent tool (older name: Task): denies a subagent dispatch without `model`.

Without `model` a subagent inherits the session's model, usually the most expensive one; `models.md`
says to name a model in every dispatch. The rule was missed often enough (correction rounds, ad-hoc
triage, research subagents) that it is enforced here instead of only written down.

- Denies when `tool_input.model` is missing or empty; the reason tells the agent to retry with a model.
- `effort` is not required: the hook input has no tool schema or host version, and hosts without the
  parameter (Claude Code before 2.1.292, Codex) could never satisfy it. The deny reason names the tier's effort.
- `subagent_type: "fork"` passes: a fork always runs on the parent's model and ignores `model`.
- Any other tool, unreadable input or a missing `tool_input` passes (fail-open).
"""
import json
import sys

REASON = ("Modell nach models.md angeben: haiku|sonnet|opus|fable (dev skill: models.md; model/effort: "
          "cheap = haiku/low, standard = sonnet/medium, capable = opus/high, critical = fable/xhigh). Without "
          "`model` the subagent inherits the session model. Retry the same call with `model` set, and "
          "`effort` where the tool has it.")


def main():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in ("Agent", "Task"):
            return
        inp = data.get("tool_input")
        if not isinstance(inp, dict) or inp.get("subagent_type") == "fork":
            return
        model = inp.get("model")
        if isinstance(model, str) and model.strip():
            return
    except Exception:
        return
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": REASON,
    }}))


if __name__ == "__main__":
    main()

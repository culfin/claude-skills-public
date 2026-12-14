# dev/hooks/helper_clock.py
"""Time limit per helper, for lead-edit-check.py (v4.87.0, owner 2026-12-14): a fable helper and a root-cause pass
of a /dev session stop after LIMIT minutes and write an interim report; the lead goes on from it (`gate.md`).

Origin: one root-cause pass ran 3.5 hours on fable/xhigh with about 690 Bash calls (a quarter of that day's Claude
use), measuring with its own probe batches; fable was 35-66 % of the week's use while accounts ran out.

- Only a subagent (the hook input carries `agent_id`) of a /dev session (/dev loaded in the parent transcript,
  `transcript_path`). Its own files: `<dir of transcript_path>/<session_id>/subagents/agent-<agent_id>.jsonl` and
  `.meta.json` (`model`, `description`).
- Timed: `model` names fable, or `description` names a root-cause pass (also German Ursachen-...).
  Start = the first timestamp in its transcript; now = the hook's clock.
- From LIMIT minutes every tool call the hook sees (Bash, Edit, Write, MultiEdit, NotebookEdit) is denied with the
  interim-report order; from LIMIT + GRACE minutes also `continue: false`, which ends the helper (always together
  with the deny, so the call does not run either way). DEV_HELPER_MINUTES, DEV_HELPER_GRACE_MINUTES.
- Not seen: tool calls outside the hook's matcher (Read, Grep, Glob). Anything unreadable passes (fail-open).
"""
import datetime
import json
import os
import re

LIMIT, GRACE = 45, 5
SAFE_ID = re.compile(r"^[\w-]{1,80}$")
ROOT_CAUSE = re.compile(r"root[-\s]?cause\s+(?:pass|search|analys)|\bursachen[-\s]?(?:suche|lauf|durchgang|pass)", re.I)
REASON = ("DEV-HELPER-TIME: this {what} has run {minutes} minutes, its limit is {limit} (models.md, owner 2026-12-14). "
          "Stop now: no more tool calls, no new measurement or probe batch, commit nothing half-done. Your last message "
          "is the interim report: found (cause, evidence, places), open hypotheses, next step. The lead goes on from it.")


def _minutes(name, default):
    try:
        value = int(os.environ.get(name, default))
        return value if value > 0 else default
    except ValueError:
        return default


def _paths(data):
    agent, session, parent = data.get("agent_id"), data.get("session_id"), data.get("transcript_path")
    if not all(isinstance(v, str) and v for v in (agent, session, parent)):
        return None
    if not (SAFE_ID.match(agent) and SAFE_ID.match(session)):
        return None
    base = os.path.join(os.path.dirname(parent), session, "subagents", "agent-" + agent)
    return base + ".jsonl", base + ".meta.json"


def _meta(path):
    try:
        with open(path) as fh:
            meta = json.load(fh)
        return meta if isinstance(meta, dict) else {}
    except (OSError, ValueError):
        return {}


def started(transcript):
    """The first timestamp in the transcript, as an aware datetime, or None."""
    with open(transcript, errors="replace") as fh:
        for n, line in enumerate(fh):
            if n > 50:
                return None
            try:
                stamp = json.loads(line).get("timestamp")
                when = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                return when if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc)  # naive: UTC
            except (ValueError, AttributeError, TypeError):
                continue
    return None


def verdict(data, dev_loaded, now=None):
    """None, or (reason, end) for a timed helper past its limit; `end` once it is GRACE minutes past it."""
    paths = _paths(data)
    if not paths or not os.path.isfile(paths[0]) or not os.path.isfile(paths[1]):
        return None
    meta = _meta(paths[1])
    model, desc = str(meta.get("model") or ""), str(meta.get("description") or "")
    what = "root-cause pass" if ROOT_CAUSE.search(desc) else "fable helper" if "fable" in model.lower() else None
    if not what or not dev_loaded(data):
        return None
    start = started(paths[0])
    if start is None:
        return None
    now = now or datetime.datetime.now(datetime.timezone.utc)
    minutes = int((now - start).total_seconds() // 60)
    limit = _minutes("DEV_HELPER_MINUTES", LIMIT)
    if minutes < limit:
        return None
    end = minutes >= limit + _minutes("DEV_HELPER_GRACE_MINUTES", GRACE)
    return REASON.format(what=what, minutes=minutes, limit=limit), end

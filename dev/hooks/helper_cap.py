# dev/hooks/helper_cap.py
"""Answer cap per helper, for lead-edit-check.py: a subagent of a /dev session stops after CAP answers (fable: CAP_FABLE)
and writes an interim report; the lead goes on with a fresh helper or the build chain (`runtime.md`).

Measured 2026-12-11..14 on 2,122 helpers: answers p99 sonnet 122, opus 252, fable 494; there was no limit per helper,
and one fable root-cause pass ran 682 answers (11 % of that day's Claude use). Each answer re-reads the whole context,
so a long helper costs more per answer the longer it runs; a fresh helper from an interim report starts small.

- Only a subagent (the hook input carries `agent_id`) of a /dev session (/dev loaded in the parent transcript, which is
  `transcript_path`). Its own transcript: `<dir of transcript_path>/<session_id>/subagents/agent-<agent_id>.jsonl`.
- Answers = distinct assistant message ids (one answer may span several lines). The model from
  `agent-<agent_id>.meta.json` (`model`; its `pickedEffortModel` may name the parent's), else from the transcript.
- At CAP answers: every tool call the hook sees (Bash, Edit, Write, MultiEdit, NotebookEdit) is denied with the
  interim-report order; from CAP + GRACE answers also `continue: false`, which ends the helper (probe, Claude Code
  2.1.330: alone it let the call run; with the deny the helper ended without a report, so the deny comes first). DEV_HELPER_CAP, DEV_HELPER_CAP_FABLE.
- Not seen: helpers that only read (Read, Grep, Glob are not in the hook's matcher). The transcript is written
  asynchronously and may lag a few answers. Anything unreadable passes (fail-open).
"""
import json
import os
import re

CAP, CAP_FABLE, GRACE = 200, 120, 10
SAFE_ID = re.compile(r"^[\w-]{1,80}$")
REASON = ("DEV-HELPER-CAP: this helper has given {n} answers, the cap for {model} is {cap} (runtime.md \"Helper cap\"). "
          "Stop now: no more tool calls, no further fix attempt. Commit nothing half-done. Your last message is the interim "
          "report: done (files, commits), found (cause, evidence), open, next step. The lead goes on from it with a fresh "
          "helper or the build chain.")


def _cap(name, default):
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


def _model(meta_path, seen):
    if not os.path.isfile(meta_path):     # also no FIFO or directory
        return seen
    try:
        with open(meta_path) as fh:
            meta = json.load(fh)
        named = meta.get("model")
        if isinstance(named, str) and named.strip() and named.strip().lower() != "inherit":
            return named.strip()
    except (OSError, ValueError, AttributeError):
        pass
    return seen


def count(transcript):
    """Distinct assistant answers and the last model named in the transcript."""
    ids, model = set(), ""
    with open(transcript, errors="replace") as fh:
        for line in fh:
            if '"assistant"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            msg = d.get("message") if isinstance(d, dict) and d.get("type") == "assistant" else None
            if isinstance(msg, dict) and isinstance(msg.get("id"), str) and msg["id"]:
                ids.add(msg["id"])
                model = msg.get("model") if isinstance(msg.get("model"), str) and msg["model"] else model
    return len(ids), model


def verdict(data, dev_loaded):
    """None, or (reason, end) for a subagent at its cap; `end` once it went GRACE answers past it."""
    paths = _paths(data)
    if not paths or not os.path.isfile(paths[0]) or not dev_loaded(data):
        return None
    n, seen = count(paths[0])
    model = _model(paths[1], seen)
    fable = "fable" in model.lower()
    cap = _cap("DEV_HELPER_CAP_FABLE", CAP_FABLE) if fable else _cap("DEV_HELPER_CAP", CAP)
    if n < cap:
        return None
    name = "fable" if fable else (model.split()[0] if model.strip() else "this model")
    return REASON.format(n=n, model=name, cap=cap), n >= cap + GRACE

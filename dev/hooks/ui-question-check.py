#!/usr/bin/env python3
# dev/hooks/ui-question-check.py
"""PreToolUse hook on AskUserQuestion in /dev projects: a look, layout or flow choice goes to the Visual
Companion (`runtime.md`, "Asking for the user"), never as a text or ASCII sketch in the question.

Origin 2026-12-10: a project lead asked the owner, after a /dev run, where a photo strip goes in a viewer,
via AskUserQuestion with ASCII previews of the variants. The rule was written down, but the lead's check
only covered child-task QUESTIONs.

Levels follow how reliably each signal can be read:
- Sketch (deny every time): an option's `preview` draws a screen: box-drawing or block characters on two
  or more lines (tree lines, bare rule lines and `│`-only lines do not count), an ASCII frame (`+----+`
  with `|  |` walls, or two walls; not in a markdown table), or a box or rule line with a bracket widget
  (`[ Content ]`). A sketch is never the right medium.
- Bracket widgets alone (deny once): three `[P1]`, `[>]`, `[ 55in  v ]` in a multi-line preview that does
  not read as code. Logs, INI sections, option lists and citations look alike, so the identical retry
  passes. Log levels, percentages, comma lists and code-like previews (comments, `=>`, `;`, `&&`,
  `key = value`, keywords) are not counted. Code in a fenced block with a language passes.
  Measured on 3,088 real AskUserQuestion calls (17 with previews): every UI sketch caught (one at the
  deny-once level), no code, mail, plan or table preview hit. The reason says to show the variants in the
  Visual Companion and to ask in chat which one.
- Not caught: mockups in a fence labelled with a code language, two-line mockups, frames without walls.
  Previews over 20,000 characters and lines over 400 are not read (bounded regex time).
- Wording (deny once): no sketch, but the question reads as a layout, placement or screen-variant
  choice (or two options name positions such as left/right/top/sidebar). Words cannot separate "where
  does the strip go" from "where does the log file go" or a small detail that stays in chat, so a
  plain warning would come too late (the owner already sees the question) and a hard deny would block
  legitimate questions. The first call is denied with the rule; the identical call repeated in the
  same session passes (state under $TMPDIR, `DEV_UI_QUESTION_STATE`). A question that already names
  the Visual Companion or carries a URL passes: that is the "ask in chat which one" step.
- /dev project: ROADMAP.md in the working directory or a parent (stops at a Git root, as gate-check.py),
  or /dev loaded in this session's transcript (Skill `dev`/`<plugin>:dev`, its base directory, or the
  typed command): an OpenBot lead runs in its own agent folder, not in the repo.
- Any other tool, unreadable input or an internal error passes (fail-open).
"""
import hashlib
import json
import os
import re
import sys
import tempfile

BOX = re.compile(r"[\u2500-\u259f]")
TREE_LINE = re.compile(r"^[ \t\u2502\u2503|]*[\u251c\u2514\u2523\u2517][\u2500\u2501]")
CORNER = re.compile(r"[\u250c\u2510\u2518\u256d\u256e\u256f\u2554\u2557\u255d\u2524]")
RULE_LINE = re.compile(r"^[ \t]*[\u2500\u2501\u2550\u254c\u2504=_-]+[ \t]*$")
VBAR_LINE = re.compile(r"^[ \t\u2502\u2503]+$")
MD_SEP = re.compile(r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(\|[ \t]*:?-+:?[ \t]*)+\|?[ \t]*$")
WIDGET = re.compile(r"(?:^|(?<=[\s\]]))\[(?![\s\"'`]*[xX]?\s*\])([^\[\]\n\"'`]{1,40})\](?!\()")
LOG_LEVEL = re.compile(r"^\s*(?:info|warn(?:ing)?|error|debug|trace|fatal|notice|critical)\s*$", re.I)
FENCE = re.compile(r"^[ \t]*```[ \t]*([^\s`]*)[^\n]*\n.*?^[ \t]*```", re.M | re.S)
MAX_PREVIEW = 20000
MAX_LINE = 400
TEXT_LANGS = {"", "text", "txt", "plain", "plaintext", "ascii", "none"}
CODE_LINE = re.compile(
    r"^\s*(?:#|//|\$ |def |class |import |from \S+ import|const |let |var |function |return\b|if \(|for \()"
    r"|=>|;\s*$|[{}]\s*$|\w\([^\n]*\)[ \t]*[:{]?[ \t]*$|&&|\|\||^\s*[\w.-]+\s*=\s*\S")

LAYOUT = re.compile(
    r"(?<![-/._])\b(?:layouts?(?![-/._]\w)|placement|wireframes?|positioning|which arrangement"
    r"|where should (?:the |this |it |they )?[\w -]{0,40}?\b(?:go|sit|appear|be placed)\b"
    r"|how should (?:the |this |they )?[\w -]{0,40}?\b(?:sit|be arranged|be laid out)\b"
    r"|anordnung|anordnen|platzierung|platzier\w*"
    r"|wohin soll\w* (?:der|die|das) [\w -]{0,40}?\b(?:im|in der|auf der|in den|auf dem|in die)\b"
    r"|wo soll\w* [\w -]{0,40}?\b(?:sitzen|stehen|erscheinen)\b)",
    re.I)
POSITION = re.compile(
    r"\b(?:left|right|top|bottom|(?<!as )above|below|sidebar|side bar|links|rechts|(?<!wie )oben|unten|seitenleiste"
    r"|über dem|über der|unter dem|unter der|neben)\b", re.I)
CLEARED = re.compile(r"https?://|visual companion", re.I)

DEV_IN_TRANSCRIPT = re.compile(
    r"<command-name>/dev</command-name>"
    r"|\"skill\"\s*:\s*\"(?:[\w.-]+:)?dev\""
    r"|Base directory for this skill: [^\"\n]*?/skills/dev(?![\w-])")

RULE = ("/dev rule (`runtime.md`, \"Asking for the user\"; every project, lead and task, also your own "
        "questions after a /dev run): a look, layout or flow choice goes to the Visual Companion, never as a "
        "text or ASCII sketch. Show the variants as its page (`visual-companion.py start`, options side by "
        "side, recommendation marked, clicked through at desktop and phone width; a lead has a task build "
        "it), then ask in chat which one, with the page's URL in the question and plain option labels.")
SKETCH_REASON = ("DEV-UI-QUESTION: an option's `preview` draws a screen (box or ASCII frame, mockup lines). "
                 + RULE + " Do not just drop the previews and ask the same in text. Code goes in a fenced "
                 "block with its language; data as a markdown table.")
WIDGET_REASON = ("DEV-UI-QUESTION: an option's `preview` looks like a screen mockup (bracket widgets such as "
                 "`[Save]`). " + RULE + " Not a screen (log, config, list)? Put it in a fenced block with its "
                 "language, or repeat this exact call unchanged; it passes once.")
WORDING_REASON = ("DEV-UI-QUESTION: this question reads like a look, layout or placement choice. " + RULE
                  + " No visual side, or a small thing that stays in chat (a label's wording, a yes/no on "
                  "one detail)? Then repeat this exact call unchanged; it passes once.")


def find_root(start):
    d = os.path.realpath(start)
    while True:
        if os.path.isfile(os.path.join(d, "ROADMAP.md")):
            return d
        if os.path.exists(os.path.join(d, ".git")):
            return None
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def dev_loaded(transcript):
    if not isinstance(transcript, str) or not transcript:
        return False
    try:
        with open(transcript, errors="replace") as fh:
            return any(DEV_IN_TRANSCRIPT.search(line) for line in fh)
    except OSError:
        return False


def in_dev_project(data):
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    return find_root(cwd) is not None or dev_loaded(data.get("transcript_path"))


def _strip_code_fences(text):
    return FENCE.sub(lambda m: m.group(0) if m.group(1).lower() in TEXT_LANGS else "", text)


def _frame(s):
    return len(s) >= 5 and s[0] == s[-1] == "+" and not s.strip("+-=") and bool(re.search(r"[-=]{3}", s))


def _wall(s):
    return len(s) >= 3 and s[0] == s[-1] == "|" and bool(s[1:-1].strip())


def _tree(ln):
    return bool(TREE_LINE.match(ln)) and not CORNER.search(ln)


def sketch_level(preview):
    """2: draws a screen (deny every time); 1: bracket widgets only (deny once); 0: no sketch."""
    if not isinstance(preview, str) or not preview.strip() or len(preview) > MAX_PREVIEW:
        return 0
    text = _strip_code_fences(preview)
    lines = [ln for ln in text.splitlines()
             if ln.strip() and len(ln) <= MAX_LINE and not ln.strip().startswith("```")]
    if not lines:
        return 0
    drawn = [ln for ln in lines if BOX.search(ln) and not _tree(ln)]
    box = sum(1 for ln in drawn if not RULE_LINE.match(ln) and not VBAR_LINE.match(ln))
    if box >= 2:
        return 2
    stripped = [ln.strip() for ln in lines]
    md_table = any(MD_SEP.match(ln) for ln in lines)
    frames = sum(1 for s in stripped if _frame(s))
    walls = 0 if md_table else sum(1 for s in stripped if _wall(s))
    if walls >= 2 or (frames and frames + walls >= 2):
        return 2
    code_like = sum(1 for ln in lines if CODE_LINE.search(ln)) * 10 >= len(lines) * 3
    widgets = 0 if code_like else sum(
        1 for ln in lines for m in WIDGET.finditer(ln)
        if re.search(r"[^\d\s,.:%-]", m.group(1)) and "," not in m.group(1) and not LOG_LEVEL.match(m.group(1)))
    if widgets and drawn:
        return 2
    return 1 if widgets >= 3 and len(lines) >= 3 else 0


def _questions(inp):
    qs = inp.get("questions")
    return [q for q in qs if isinstance(q, dict)] if isinstance(qs, list) else []


def _options(q):
    opts = q.get("options")
    return [o for o in opts if isinstance(o, dict)] if isinstance(opts, list) else []


def _s(v):
    return v if isinstance(v, str) else ""


def layout_worded(q):
    opts = _options(q)
    words = " ".join([_s(q.get("question")), _s(q.get("header"))] + [_s(o.get("label")) for o in opts])
    if CLEARED.search(words):
        return False
    return bool(LAYOUT.search(words)) or sum(1 for o in opts if POSITION.search(_s(o.get("label")))) >= 2


def first_time(data, inp):
    """True on the first sight of this exact call in this session (and records it); False on a repeat."""
    state = os.environ.get("DEV_UI_QUESTION_STATE") or os.path.join(tempfile.gettempdir(), "dev-ui-question-check")
    session = str(data.get("session_id") or data.get("transcript_path") or "")
    key = hashlib.sha256((session + "\0" + json.dumps(inp, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()
    try:
        os.makedirs(state, exist_ok=True)
        os.close(os.open(os.path.join(state, key[:32]), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        return True
    except OSError:  # FileExistsError: a repeat; anything else: fail open
        return False


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def main():
    try:
        data = json.load(sys.stdin)
        if not isinstance(data, dict) or data.get("tool_name") != "AskUserQuestion":
            return
        inp = data.get("tool_input")
        if not isinstance(inp, dict):
            return
        qs = _questions(inp)
        level = max([sketch_level(o.get("preview")) for q in qs for o in _options(q)] or [0])
        worded = level < 2 and any(layout_worded(q) for q in qs)
        if not (level or worded) or not in_dev_project(data):
            return
        if level == 2:
            deny(SKETCH_REASON)
        elif first_time(data, inp):
            deny(WIDGET_REASON if level else WORDING_REASON)
    except Exception:
        return


if __name__ == "__main__":
    main()

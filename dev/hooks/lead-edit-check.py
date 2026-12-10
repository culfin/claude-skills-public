#!/usr/bin/env python3
# dev/hooks/lead-edit-check.py
"""PreToolUse hook: during an active /dev phase the main session does not write product code itself; a
fix or a build goes to a dispatch (`gate.md` Step B, `execution.md`), build chain first when not sensitive.

Origin 2026-12-10: two /dev runs had their main session build and fix code itself. One wrote a whole
phase through Bash heredocs, `sed -i` and Edit, then ran seven fix rounds of its own edits (no Fix agent,
no build chain); the other built inline before the gate and sent its gate fix straight to a Claude agent.

What is checked:
- Only the main session: a call that carries `agent_id` comes from a subagent and passes.
- Only product code: a file with a code extension (gate-check.py's list) under a checkout with
  ROADMAP.md, outside docs/, .dev/, .claude/, .scratch/, .superpowers/, .worktrees/, node_modules/.
  Markdown, ROADMAP/STATE, phase files, briefs and logs pass.
- Only an active phase of this checkout: a ROADMAP.md line `[~]` (build) or `[!]` (gate) whose
  `@claim:<branch>@` is the checkout's current branch.
- Only a /dev session: /dev loaded in this session's transcript (as ui-question-check.py).
- Edit, Write, MultiEdit, NotebookEdit: denied every time.
- Bash: write targets read from the command (`>`/`>>`, `tee`, `sed -i`/`perl -i`, and python/node code
  that opens a file for writing, resolved after `cd`). Shell parsing is a guess, so a Bash call is denied
  once; the identical call repeated in the same session passes (state under $TMPDIR, `DEV_LEAD_EDIT_STATE`).
- Passes: a merge, rebase, cherry-pick or revert in progress in that checkout (conflict resolution), and a
  phase file (`.dev/phase-*.md` with `Branch: <branch>`) whose ledger says `built inline — <reason>` for an
  allowed reason (docs-only, generated, revert, no-agent: no subagent tool; `execution-waves.md`).
- Not caught: cp/mv/install onto code files, writes through other interpreters, git apply of a hand
  patch. Unreadable input or an internal error passes (fail-open).
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

CODE_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".svelte", ".vue", ".rs", ".py",
            ".go", ".swift", ".kt", ".kts", ".cs", ".sql", ".css", ".scss", ".php", ".module",
            ".inc", ".theme", ".twig", ".sh", ".java", ".rb", ".html", ".ipynb")
EXEMPT_DIRS = ("docs", ".dev", ".claude", ".scratch", ".superpowers", ".worktrees", "node_modules", ".git")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
IN_PROGRESS = ("MERGE_HEAD", "REBASE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")
ACTIVE = re.compile(r"^\s*[-*]\s*\[([~!])\][^\n]*@claim:([^@\s]+)@", re.M)
INLINE_OK = re.compile(r"built inline\s*[—–:-]+\s*(?:docs-only|generated|revert|no-agent\b.*\bno subagent tool)\b", re.I)
DEV_IN_TRANSCRIPT = re.compile(
    r"<command-name>/dev</command-name>"
    r"|\"skill\"\s*:\s*\"(?:[\w.-]+:)?dev\""
    r"|Base directory for this skill: [^\"\n]*?/skills/dev(?![\w-])")

PATH_TOKEN = r"(\"[^\"\n]+\"|'[^'\n]+'|[^\s;&|<>()'\"]+)"
REDIR = re.compile(r"(?<![<>&=\-\d])\d?>>?\|?[ \t]*(?!&)" + PATH_TOKEN)
TEE = re.compile(r"\btee\b((?:[ \t]+-[\w-]+)*)((?:[ \t]+" + PATH_TOKEN + r")+)")
INPLACE = re.compile(r"\b(?:sed|gsed|perl|ruby)\b[^\n;&|]*?[ \t]-[\w]*i[^\n;&|]*")
SCRIPT = re.compile(r"\b(?:python3?|node|deno|bun|ruby)\b")
SCRIPT_WRITE = re.compile(r"open\([^)\n]*,\s*['\"][wax]|write_text|write_bytes|writeFileSync|writeFile\(|appendFileSync")
LIT = r"[\"']([^\"'\s]+)[\"']"
WRITE_LIT = re.compile(r"(?:\bopen\(\s*" + LIT + r"[^)\n]*,\s*(?:mode\s*=\s*)?[\"'][wax]"
                       r"|\bPath\(\s*" + LIT + r"\s*\)\s*\.write_(?:text|bytes)"
                       r"|\b(?:writeFileSync|writeFile|appendFileSync|appendFile)\(\s*" + LIT + ")")
WRITE_VAR = re.compile(r"(?:\bopen\(\s*(\w+)\s*,\s*(?:mode\s*=\s*)?[\"'][wax]"
                       r"|\b(\w+)\s*\.write_(?:text|bytes)\("
                       r"|\b(?:writeFileSync|writeFile|appendFileSync|appendFile)\(\s*(\w+)\s*,)")
UNDO = re.compile(r"\b(?:cp|mv)\b(?:[ \t]+-\w+)*[ \t]+\S+[ \t]+" + PATH_TOKEN + r"(?=\s*(?:$|[;&|\n]))"
                  r"|\brm\b(?:[ \t]+-\w+)*[ \t]+" + PATH_TOKEN, re.M)
CD = re.compile(r"(?:^|[;&|(\n]|&&)[ \t]*cd[ \t]+" + PATH_TOKEN)

EDIT_REASON = ("DEV-LEAD-EDIT: `{file}` is product code of the active /dev phase (`{phase}` on `{branch}`). "
               "The main session does not write it itself, not even a one-line fix (`gate.md` Step B, "
               "`execution.md`). Dispatch it: a fix or build brief, then `python3 \"$DEV_DIR/scripts/build-chain.py\" "
               "run --brief <file> --head <sha> --out <file>` (not sensitive, attempt 1), or the Fix agent / "
               "implementer via the Agent tool at its tier (`models.md`). Allowed inline only: docs-only, "
               "generated, revert, no-agent: no subagent tool; then write `Task <n>: built inline — <reason>` in "
               "the phase file's ledger first.")
BASH_REASON = EDIT_REASON + (" This Bash command looks like it writes that file. Not a write of product code "
                             "(a read, a log, a generator run)? Repeat this exact call unchanged; it passes once.")


def find_root(start):
    d = os.path.realpath(start)
    while not os.path.isdir(d):
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    while True:
        if os.path.isfile(os.path.join(d, "ROADMAP.md")):
            return d
        if os.path.exists(os.path.join(d, ".git")):
            return None
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def is_product_code(path, root):
    rel = os.path.relpath(os.path.realpath(path), root)
    if rel.startswith(".."):
        return False
    parts = rel.split(os.sep)
    if any(p in EXEMPT_DIRS for p in parts[:-1]):
        return False
    return rel.lower().endswith(CODE_EXT)


def git(root, *args):
    try:
        out = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def active_phase(root):
    """(marker, branch) when ROADMAP.md has a [~]/[!] phase claimed by this checkout's branch, else None."""
    try:
        with open(os.path.join(root, "ROADMAP.md"), errors="replace") as fh:
            claims = ACTIVE.findall(fh.read())
    except OSError:
        return None
    if not claims:
        return None
    branch = git(root, "symbolic-ref", "--short", "-q", "HEAD")
    for marker, claimed in claims:
        if branch and claimed == branch:
            return ("[!] gate" if marker == "!" else "[~] build"), branch
    return None


def excepted(root, branch):
    gitdir = git(root, "rev-parse", "--absolute-git-dir")
    if gitdir and any(os.path.exists(os.path.join(gitdir, n)) for n in IN_PROGRESS):
        return True
    dev = os.path.join(root, ".dev")
    try:
        names = [n for n in os.listdir(dev) if n.startswith("phase-") and n.endswith(".md")]
    except OSError:
        return False
    for n in names:
        try:
            with open(os.path.join(dev, n), errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        if re.search(r"^Branch:\s*" + re.escape(branch) + r"\s*$", text, re.M) and INLINE_OK.search(text):
            return True
    return False


def _state_dir():
    return os.environ.get("DEV_LEAD_EDIT_STATE") or os.path.join(tempfile.gettempdir(), "dev-lead-edit-check")


def dev_loaded(data):
    transcript = data.get("transcript_path")
    if not isinstance(transcript, str) or not transcript:
        return False
    mark = os.path.join(_state_dir(), "dev-" + hashlib.sha256(transcript.encode()).hexdigest()[:32])
    if os.path.exists(mark):
        return True
    try:
        with open(transcript, errors="replace") as fh:
            found = any(DEV_IN_TRANSCRIPT.search(line) for line in fh)
    except OSError:
        return False
    if found:
        try:
            os.makedirs(_state_dir(), exist_ok=True)
            open(mark, "w").close()
        except OSError:
            pass
    return found


def first_time(data, inp):
    session = str(data.get("session_id") or data.get("transcript_path") or "")
    key = hashlib.sha256((session + "\0" + json.dumps(inp, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()
    try:
        os.makedirs(_state_dir(), exist_ok=True)
        os.close(os.open(os.path.join(_state_dir(), key[:32]), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        return True
    except OSError:
        return False


def _unquote(tok):
    tok = tok.strip()
    if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in "\"'":
        tok = tok[1:-1]
    return tok


def _resolve(tok, base):
    tok = _unquote(tok)
    if tok.startswith("~/"):
        tok = os.path.join(os.path.expanduser("~"), tok[2:])
    tok = tok.replace("$HOME", os.path.expanduser("~")).replace("${HOME}", os.path.expanduser("~"))
    if not tok or "$" in tok or "*" in tok or tok.startswith("/dev/"):
        return None
    return os.path.normpath(os.path.join(base, tok))


def script_targets(cmd):
    """Paths python/node code in the command opens for writing: literal arguments, a variable assigned a
    literal (`p = 'src/a.ts'` / `Path('src/a.ts')`), or a helper's parameter: then each literal passed first
    to a call (`rep('src/a.ts', old, new)`)."""
    out = []
    for m in WRITE_LIT.finditer(cmd):
        out.append((m.start(), next(g for g in m.groups() if g)))
    for m in WRITE_VAR.finditer(cmd):
        var = next(g for g in m.groups() if g)
        assigned = list(re.finditer(r"\b" + re.escape(var) + r"\s*=\s*(?:Path\()?\s*" + LIT, cmd))
        if assigned:
            out.extend((a.start(), a.group(1)) for a in assigned)
        elif re.search(r"\b(?:def|function)\s+\w+\s*\(\s*" + re.escape(var) + r"\b", cmd):
            out.extend((c.start(), c.group(1)) for c in re.finditer(r"\b\w+\(\s*" + LIT + r"\s*,", cmd))
    return out


def bash_targets(cmd, cwd):
    """Files a shell command appears to write, as (absolute path) — a heuristic, see the module doc."""
    if not isinstance(cmd, str) or len(cmd) > 200000:
        return []
    cds = [(m.start(), m.group(1)) for m in CD.finditer(cmd)]

    def base_at(pos):
        base = cwd
        for at, d in cds:
            if at >= pos:
                break
            r = _resolve(d, base)
            if r:
                base = r
        return base

    found = []
    for m in REDIR.finditer(cmd):
        found.append((m.start(), m.group(1)))
    for m in TEE.finditer(cmd):
        for t in re.findall(PATH_TOKEN, m.group(2)):
            found.append((m.start(), t))
    for m in INPLACE.finditer(cmd):
        for t in re.findall(PATH_TOKEN, m.group(0)):
            if _unquote(t).lower().endswith(CODE_EXT):
                found.append((m.start(), t))
    if SCRIPT.search(cmd) and SCRIPT_WRITE.search(cmd):
        found.extend(script_targets(cmd))
    out = []
    for pos, tok in found:
        p = _resolve(tok, base_at(pos))
        if p and p.lower().endswith(CODE_EXT) and p not in out and not undone(cmd, pos, p, base_at):
            out.append(p)
    return out


def undone(cmd, pos, path, base_at):
    """True when the same command later puts the file back or removes it (a red-proof mutation, a probe):
    `cp <backup> <file>`, `git checkout|restore|stash`, `rm <file>` after the write."""
    if re.search(r"\bgit\b[^\n;&|]*\b(?:checkout\s+(?:\S+\s+)?--|restore\b|stash\b)", cmd[pos:]):
        return True
    for m in UNDO.finditer(cmd, pos):
        if _resolve(m.group(1) or m.group(2), base_at(m.start())) == path:
            return True
    return False


def targets(data):
    tool = data.get("tool_name")
    inp = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    if tool in EDIT_TOOLS:
        p = inp.get("file_path") or inp.get("notebook_path")
        return [os.path.normpath(os.path.join(cwd, p))] if isinstance(p, str) and p else []
    if tool == "Bash":
        return bash_targets(inp.get("command"), cwd)
    return []


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def check(data):
    """The deny reason for this call, or None."""
    if not isinstance(data, dict) or data.get("agent_id"):
        return None
    hit = None
    for path in targets(data):
        root = find_root(os.path.dirname(path))
        if not root or not is_product_code(path, root):
            continue
        phase = active_phase(root)
        if phase and not excepted(root, phase[1]):
            hit = (path, root, phase)
            break
    if not hit or not dev_loaded(data):
        return None
    path, root, (phase, branch) = hit
    fmt = {"file": os.path.relpath(path, root), "phase": phase, "branch": branch}
    if data.get("tool_name") == "Bash":
        return BASH_REASON.format(**fmt) if first_time(data, data.get("tool_input")) else None
    return EDIT_REASON.format(**fmt)


def main():
    try:
        reason = check(json.load(sys.stdin))
        if reason:
            deny(reason)
    except Exception:
        return


if __name__ == "__main__":
    main()

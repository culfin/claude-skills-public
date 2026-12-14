#!/usr/bin/env python3
# dev/hooks/lead-edit-check.py
"""PreToolUse hook: during an active /dev phase the main session does not write product code itself; a
fix or a build goes to a dispatch (`gate.md` Step B, `execution.md`), build chain first when not sensitive.

Origin 2026-12-10: two /dev runs had their main session build and fix code itself. One wrote a whole
phase through Bash heredocs, `sed -i` and Edit, then ran seven fix rounds of its own edits (no Fix agent,
no build chain); the other built inline before the gate and sent its gate fix straight to a Claude agent.

What is checked:
- Only the main session: a call that carries `agent_id` comes from a subagent and passes, unless that helper of a
  /dev session is at its answer cap (`helper_cap.py`, v4.86.0) or, for a fable helper or a root-cause pass, past
  its time limit (`helper_clock.py`, v4.87.0): then denied with the interim-report order, and ended.
- Only product code: a file with a code extension (gate-check.py's list, .html and .sh included) under a
  checkout with ROADMAP.md, outside the top-level docs/, .dev/, .claude/, .scratch/, .superpowers/,
  .worktrees/ and any node_modules/ or .git/. Markdown, ROADMAP/STATE, phase files, briefs and logs pass.
- Only an active phase of this checkout: a ROADMAP.md line `[~]` (build) or `[!]` (gate) whose
  `@claim:<branch>@` is the checkout's current branch.
- Only a /dev session: /dev loaded in this session's transcript (as ui-question-check.py).
- Edit, Write, MultiEdit, NotebookEdit: denied every time.
- Bash: write targets read from the command (`>`/`>>`/`&>`, `tee`, `sed -i`/`perl -i`, `dd of=`, and
  python/node code that opens a file for writing, resolved after `cd`). Heredoc bodies are data (a brief),
  unless an interpreter in their pipeline takes them (`python3 <<EOF`, `cat <<EOF | python3`: code, scanned for
  writes; a shell: scanned as shell). A body ends at its terminator line; none: not a heredoc. A write the same
  command undoes for that path (`cp` back, `rm`, `git checkout -- <path>`, `git restore <path>`, `git stash`)
  passes. Shell parsing is a guess, so a Bash call is denied once; the identical command repeated in the
  same session passes (state under $TMPDIR, `DEV_LEAD_EDIT_STATE`).
- Bash, long test and build runs (`long_runs.py`): a run that took a minute or more the last time, or a Playwright run
  with a ten-minute limit, is denied once and sent to a Shell runner (`runner.md`); same phase, session and repeat rules.
- Passes: a merge, rebase, cherry-pick or revert in progress in that checkout (conflict resolution), and a
  ledger line `built inline — <reason>` (`execution-waves.md`) in a phase file (`.dev/phase-*.md` with
  `Branch: <branch>`) or this phase's SDD ledger (`.superpowers/sdd/<phase-N-…|@plan: stem>/progress.md`): revert or no-agent (no subagent
  tool) for the whole phase; docs-only or generated only for the files named on that line.
- Not caught: cp/mv/install onto code files, writes through other interpreters, git apply of a hand
  patch. Unreadable input or an internal error passes (fail-open).
"""
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

import helper_cap
import helper_clock
import long_runs

CODE_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".svelte", ".vue", ".rs", ".py",
            ".go", ".swift", ".kt", ".kts", ".cs", ".sql", ".css", ".scss", ".php", ".module",
            ".inc", ".theme", ".twig", ".sh", ".java", ".rb", ".html", ".ipynb")
TOP_EXEMPT = ("docs", ".dev", ".claude", ".scratch", ".superpowers", ".worktrees")
ANY_EXEMPT = ("node_modules", ".git")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
IN_PROGRESS = ("MERGE_HEAD", "REBASE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")
ACTIVE = re.compile(r"^\s*[-*]\s*\[([~!])\][^\n]*@claim:([^@\s]+)@", re.M)
INLINE_OK = re.compile(r"built inline\s*[—–:-]+\s*(docs-only|generated|revert|no-agent\b.*\bno subagent tool)\b", re.I)
DEV_IN_TRANSCRIPT = re.compile(
    r"<command-name>/dev</command-name>"
    r"|\"skill\"\s*:\s*\"(?:[\w.-]+:)?dev\""
    r"|Base directory for this skill: [^\"\n]*?/skills/dev(?![\w-])")

PATH_TOKEN = r"(\"[^\"\n]+\"|'[^'\n]+'|[^\s;&|<>()'\"]+)"
REDIR = re.compile(r"(?:(?<![<>&=\-\d])\d?|&)>>?\|?[ \t]*(?!&)" + PATH_TOKEN)
DD = re.compile(r"\bdd\b[^\n;&|]*?\bof=" + PATH_TOKEN)
TEE = re.compile(r"\btee\b((?:[ \t]+-[\w-]+)*)((?:[ \t]+" + PATH_TOKEN + r")+)")
INPLACE = re.compile(r"\b(?:sed|gsed|perl|ruby)\b[^\n;&|]{0,300}?[ \t](?:-[^\sIi-]{0,10}i[\w.~-]{0,20}(?=[ \t'\"]|$)"
                     r"|--in-place\b)[^\n;&|]{0,500}", re.M)
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(['\"]?)([A-Za-z_]\w*)\2")
# an interpreter as a command word: at the start of a command, after a separator or pipe, or after sudo/env/...
CMD_WORD = r"(?:^|[|;&(`]|\$\(|\b(?:sudo|env|exec|time|nice|xargs|run)\b)[ \t]*(?:\w+=\S*[ \t]+){0,5}(?:[^\s;&|]*/)?"
SHELL_FEED = re.compile(CMD_WORD + r"(?:ba|z|da)?sh\b", re.M)
SCRIPT = re.compile(CMD_WORD + r"(?:python[\d.]*|node|deno|bun|ruby|perl)\b", re.M)
SCRIPT_WRITE = re.compile(r"open\([^)\n]*,\s*['\"][wax]|write_text|write_bytes|writeFileSync|writeFile\(|appendFileSync")
LIT = r"[\"']([^\"'\s]+)[\"']"
WRITE_LIT = re.compile(r"(?:\bopen\(\s*" + LIT + r"[^)\n]*,\s*(?:mode\s*=\s*)?[\"'][wax]"
                       r"|\bPath\(\s*" + LIT + r"\s*\)\s*\.write_(?:text|bytes)"
                       r"|\b(?:writeFileSync|writeFile|appendFileSync|appendFile)\(\s*" + LIT + ")")
WRITE_VAR = re.compile(r"(?:\bopen\(\s*(\w+)\s*,\s*(?:mode\s*=\s*)?[\"'][wax]"
                       r"|\b(\w+)\s*\.write_(?:text|bytes)\("
                       r"|\b(?:writeFileSync|writeFile|appendFileSync|appendFile)\(\s*(\w+)\s*,)")
GIT_UNDO = re.compile(r"\bgit\b(?:[ \t]+-C[ \t]+\S+)?[ \t]+(checkout|restore|stash)\b([^\n;&|]*)")
UNDO = re.compile(r"\b(?:cp|mv)\b(?:[ \t]+-\w+)*[ \t]+\S+[ \t]+" + PATH_TOKEN + r"(?=\s*(?:$|[;&|\n]))"
                  r"|\brm\b(?:[ \t]+-\w+)*[ \t]+" + PATH_TOKEN, re.M)
CD = re.compile(r"(?:^|[;&|(\n]|&&)[ \t]*cd[ \t]+" + PATH_TOKEN)

EDIT_REASON = ("DEV-LEAD-EDIT: `{file}` is product code of the active /dev phase (`{phase}` on `{branch}`). "
               "The main session does not write it itself, not even a one-line fix (`gate.md` Step B, "
               "`execution.md`). Dispatch it: a fix or build brief, then `python3 \"$DEV_DIR/scripts/build-chain.py\" "
               "run --brief <file> --head <sha> --out <file> --attempt <1|2>` (not sensitive, attempts 1 and 2), or the Fix agent / "
               "implementer via the Agent tool at its tier (`models.md`). Allowed inline only: docs-only, "
               "generated, revert, no-agent: no subagent tool; then write `Task <n>: built inline — <reason>` in "
               "the ledger first (the phase file or `<workspace>/progress.md`; docs-only and generated: name the "
               "files on that line).")
BASH_REASON = EDIT_REASON + (" This Bash command looks like it writes that file. Not a write of product code "
                             "(a read, a log, a generator run)? Repeat this exact command unchanged; from then on it passes in this "
                             "session.")

LONG_REASON = ("DEV-LONG-RUN: `{run}` is a long test or build run of the active /dev phase (`{phase}` on `{branch}`): "
               "{why}. Hand it to a Shell runner (`runner.md`): an Agent call at the cheap tier, description "
               "`Shell runner (<what>)`; you get verdict, failures and log path back. Short this time, or no runner "
               "possible? Repeat this exact command unchanged; from then on it passes in this session.")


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
    if parts[0] in TOP_EXEMPT and len(parts) > 1 or any(p in ANY_EXEMPT for p in parts[:-1]):
        return False
    return rel.lower().endswith(CODE_EXT)


def git(root, *args):
    try:
        out = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def active_phase(root):
    """(marker, branch, phase line) when ROADMAP.md has a [~]/[!] phase claimed by this checkout's branch, else None."""
    try:
        with open(os.path.join(root, "ROADMAP.md"), errors="replace") as fh:
            claims = list(ACTIVE.finditer(fh.read()))
    except OSError:
        return None
    if not claims:
        return None
    branch = git(root, "symbolic-ref", "--short", "-q", "HEAD")
    for m in claims:
        if branch and m.group(2) == branch:
            return ("[!] gate" if m.group(1) == "!" else "[~] build"), branch, m.group(0)
    return None


def workspaces(line):
    """SDD workspace names this phase may use: `phase-<N>-…` (small phase) and its `@plan:` file's stem."""
    names = []
    n = re.search(r"\bPhase\s+([\w.]+)", line)
    if n:
        names.append(re.compile(r"phase-" + re.escape(n.group(1)) + r"-[\w.-]+$"))
    p = re.search(r"@plan:(\S+)", line)
    if p:
        stem = os.path.splitext(os.path.basename(p.group(1).rstrip("@")))[0]
        names.append(re.compile(re.escape(stem) + r"$"))
    return names


def ledgers(root, branch, line=""):
    """Texts of this phase's ledgers: phase files naming the branch, and the progress.md of this phase's SDD
    workspace (git-ignored, so per worktree; a stale workspace of an earlier phase does not count)."""
    out, names = [], workspaces(line)
    for p in glob.glob(os.path.join(root, ".dev", "phase-*.md")) + glob.glob(
            os.path.join(root, ".superpowers", "sdd", "*", "progress.md")):
        try:
            with open(p, errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        if p.endswith("progress.md"):
            if any(n.match(os.path.basename(os.path.dirname(p))) for n in names):
                out.append(text)
        elif re.search(r"^Branch:\s*" + re.escape(branch) + r"\s*$", text, re.M):
            out.append(text)
    return out


def excepted(root, branch, path, line=""):
    gitdir = git(root, "rev-parse", "--absolute-git-dir")
    if gitdir and any(os.path.exists(os.path.join(gitdir, n)) for n in IN_PROGRESS):
        return True
    rel = os.path.relpath(path, root)
    for text in ledgers(root, branch, line):
        for entry in text.splitlines():
            m = INLINE_OK.search(entry)
            if not m:
                continue
            reason = m.group(1).lower()
            if reason.startswith(("revert", "no-agent")):
                return True
            if re.search(r"(?<![\w./-])(?:\./)?" + re.escape(rel) + r"(?![\w/-])", entry):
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
    cmd = inp.get("command") if isinstance(inp, dict) else None
    key = hashlib.sha256((session + "\0" + str(data.get("cwd")) + "\0" + str(cmd)).encode()).hexdigest()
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


def _pipeline(line, at):
    """The pipeline of `line` around offset `at`: up to the nearest `;`, `&&`, `||` on each side."""
    seps = [m.end() for m in re.finditer(r";|&&|\|\|", line[:at])]
    after = re.compile(r";|&&|\|\|").search(line, at)
    return line[seps[-1] if seps else 0:after.start() if after else len(line)]


def split_heredocs(cmd):
    """(the command with data and script heredoc bodies blanked, offsets kept; [(offset, script body)]).
    A body counts only up to its terminator line (no terminator: not a heredoc, e.g. `$((1<<N))`); several
    heredocs on one line take their bodies in turn; a body fed to a shell stays shell code, one fed to an
    interpreter (anywhere in its pipeline, `cat <<EOF | python3`) is a script."""
    shell, scripts, pos, seen = list(cmd), [], 0, 0
    while seen < 50:
        nl = cmd.find("\n", pos)
        if nl < 0:
            break
        line, body = cmd[pos:nl], nl + 1
        for m in HEREDOC.finditer(line):
            seen += 1
            term = re.compile(r"^" + (r"\t*" if m.group(1) else "") + re.escape(m.group(3)) + r"[ \t]*$", re.M)
            end = term.search(cmd, body)
            if not end or seen > 50:
                continue
            seg = _pipeline(line, m.start())
            start, stop, body = body, end.start(), end.end() + 1
            if SCRIPT.search(seg):
                scripts.append((start, cmd[start:stop]))
            elif SHELL_FEED.search(seg):
                continue
            for i in range(start, stop):
                if shell[i] != "\n":
                    shell[i] = " "
        pos = max(body, nl + 1)
    return "".join(shell), scripts


def bash_targets(cmd, cwd):
    """Files a shell command appears to write, as (absolute path) — a heuristic, see the module doc."""
    if not isinstance(cmd, str):
        return []
    cmd = cmd[:200000]
    cmd, scripts = split_heredocs(cmd)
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
    for m in DD.finditer(cmd):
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
    for at, body in scripts:
        if SCRIPT_WRITE.search(body):
            found.extend((at + p, tok) for p, tok in script_targets(body))
    out = []
    for pos, tok in found:
        p = _resolve(tok, base_at(pos))
        if p and p.lower().endswith(CODE_EXT) and p not in out and not undone(cmd, pos, p, base_at):
            out.append(p)
    return out


def undone(cmd, pos, path, base_at):
    """True when the same command later puts this file back or removes it (a red-proof mutation, a probe):
    `cp <backup> <file>`, `git checkout [<rev>] -- <file|dir>`, `git restore <file|dir>` (worktree),
    `git stash [push]` (all, or a pathspec covering it), `rm <file>` after the write."""
    def covers(tokens, base):
        for t in tokens:
            r = _resolve(t, base)
            if r and (r == path or path.startswith(r.rstrip(os.sep) + os.sep)):
                return True
        return False
    for m in GIT_UNDO.finditer(cmd, pos):
        verb, toks = m.group(1), re.findall(PATH_TOKEN, m.group(2))
        base = base_at(m.start())
        if verb == "checkout":
            if "--" in toks and covers(toks[toks.index("--") + 1:], base):
                return True
        elif verb == "restore":
            short = "".join(t[1:] for t in toks if re.match(r"-[A-Za-z]+$", t))
            if ("--staged" in toks or "S" in short) and not ("--worktree" in toks or "W" in short):
                continue
            skip = {i + 1 for i, t in enumerate(toks) if t in ("--source", "-s")}
            if covers([t for i, t in enumerate(toks) if not t.startswith("-") and i not in skip], base):
                return True
        else:
            sub = next((t for t in toks if not t.startswith("-")), None)
            if sub in (None, "push", "save"):
                spec = toks[toks.index("--") + 1:] if "--" in toks else []
                if not spec or covers(spec, base):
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


def parse_runs(cmd, cwd):
    return long_runs.runs(split_heredocs(cmd[:200000])[0], cwd, _resolve)


def long_run_reason(data):
    """The deny reason when the main session itself starts a long test or build run in an active phase."""
    inp, transcript = data.get("tool_input"), data.get("transcript_path")
    if not isinstance(inp, dict) or not isinstance(transcript, str):
        return None
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    hit = long_runs.long_run(inp, cwd, transcript, parse_runs)
    root = find_root(hit[0]) if hit else None
    phase = active_phase(root) if root else None
    if not phase or excepted(root, phase[1], root, phase[2]) or not dev_loaded(data) or not first_time(data, inp):
        return None
    run = hit[1] if len(hit[1]) <= 160 else hit[1][:157] + "..."
    return LONG_REASON.format(run=run, why=hit[2], phase=phase[0], branch=phase[1])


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
        if phase and not excepted(root, phase[1], path, phase[2]):
            hit = (path, root, phase)
            break
    if not hit:
        return long_run_reason(data) if data.get("tool_name") == "Bash" else None
    if not dev_loaded(data):
        return None
    path, root, (phase, branch, _) = hit
    fmt = {"file": os.path.relpath(path, root), "phase": phase, "branch": branch}
    if data.get("tool_name") == "Bash":
        return BASH_REASON.format(**fmt) if first_time(data, data.get("tool_input")) else None
    return EDIT_REASON.format(**fmt)


def main():
    try:
        data = json.load(sys.stdin)
        if isinstance(data, dict) and data.get("agent_id"):
            cap = helper_cap.verdict(data, dev_loaded) or helper_clock.verdict(data, dev_loaded)
            if cap:
                # `continue: false` alone lets this call run; the deny blocks it (probe, Claude Code 2.1.330)
                print(json.dumps({**({"continue": False, "stopReason": cap[0]} if cap[1] else {}),
                                  "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                         "permissionDecisionReason": cap[0]}}))
            return
        reason = check(data)
        if reason:
            deny(reason)
    except Exception:
        return


if __name__ == "__main__":
    main()

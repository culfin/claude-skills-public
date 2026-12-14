#!/usr/bin/env python3
"""Checks the final answer of a Codex review and writes it as an analyzer report. Writes only --out.

    codex-result.py check --schema <file> --result <file> --role <role> --out <file> [--checkout <dir>]
                          [--log <codex log>]
    codex-result.py model-schema --schema <file>
    codex-result.py localize-prompt --prompt <file> --analyzers <dir> --to <dir> [--top <repo>
                          --checkout <clone> --files <dir> --input ORIG COPY… --home <dir>
                          --root <dir>… --deny <dir>…]
    codex-result.py finished --log <codex log> --to <file>

`check`: exit 0 = the answer is a usable review; --out then holds the findings table, a
`reviewer: codex` line and the `Result:` line of analyzers/CONTRACT.md. Exit 3 = unusable; one line
`fallback: <reason>` on stdout and --out is not written; the reason is concrete (the blocked reason,
the sentence that tripped the check, the start of a non-JSON answer, Codex's last error line from
--log). Exit 2 = usage error.
Every finding must name a file inside the reviewed checkout (relative, or absolute under
--checkout, which is then made relative). A finding outside it makes the whole answer unusable
(exit 3), not just that row: Codex then read beyond the review scope — the sign of a prompt
injection in the reviewed text — and its other findings cannot be trusted either; dropping the row
silently would also hide the attempt from the gate.
`localize-prompt`: prints the prompt with every path to an analyzer file of --analyzers rewritten
to a copy in --to (all analyzer files come along), so Codex needs no read access to the skill
directory. With --top/--checkout/--files every other path the prompt names becomes readable too —
the most frequent sandbox failure was Codex refused a requirement, diff or brief the prompt named
in the working repository or /tmp: an --input original → its copy; a file of --top → the clone's
file (missing there and untracked: copied into the clone, never over a tracked one, relative
names too); a file
or small directory under a --root (temp dirs, the skill) → a copy in --files; elsewhere in $HOME
nothing. `file:12` counts as `file`. Never copied: files git ignores (local secrets live there),
credential names (`.env*`, `.npmrc`, keys, `*secret*` …) and folders (`.ssh`, `.config` … at any
depth), --deny, $HOME or a root itself, a target behind a symlinked parent, files over 2 MB, trees
over 200 files or 5 MB; those are listed at the end as "not available here".
`finished`: exit 0 = the turn of the run behind --log is complete in Codex's session log (its id is in
the log's header; DEV_CODEX_SESSIONS or $CODEX_HOME/sessions) and its answer is now in --to; exit 1 = not
yet. Codex writes `-o` only after a shutdown that can hang for minutes.
`model-schema`: prints the schema for Codex's --output-schema without `minimum`/`minLength`, so the
model can still answer `files_read: 0` honestly instead of being forced into a made-up number; the
bounds are checked here.

Why a script: Codex has answered with exit 0 while saying "tool attempts timed out" and having read
nothing. Read as text, that looks like "no findings" and would pass a gate item that was never
checked. Here an answer counts only if it matches the schema, read at least one file, names no
blocking reason and carries evidence (file, line, quote, failing input) for every finding. The
`Result:` line is computed from the findings, not copied from the model.
A finished review that only could not reach tooling (a skill file, the pnpm store, Docker) counts and
shows the sentence as `Sandbox note:`; a refusal of anything else stays a fallback.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys

TITLES = {"diff": "Diff review", "security": "Security review", "fix": "Fix review",
          "similar": "Similar bugs"}
# Phrases in the model's own summary that mean it did not get to look at the code. Kept narrow:
# "timeout handling" or "could not run the tests" are normal parts of a review.
UNVERIFIED = re.compile(
    # Heads name Codex's own tooling only: "commands/calls/attempts failed" also describes reviewed code.
    r"\b(?:tools?|shell|sandbox|file reads?|my reads?)(?: \w+){0,2} (?:timed out|failed)"
    r"|\btimed out (?:while |when )?(?:reading|running|opening|executing|calling)"
    r"|could(?: not|n't) (?:read|open|access)|unable to (?:read|open|access)|not able to (?:read|open|access)"
    r"|nothing (?:was )?(?:read|checked)|no files? (?:were |was )?read"
    # The sandbox blocking a test run or network is normal; only blocked reads mean nothing was checked.
    r"|sandbox (?:denied|blocked)(?: \w+){0,2} (?:reads?|reading|files?|access|opening)", re.I)
# A refusal that says nothing about the review: every refused thing is tooling Codex does not need (its
# skills are replaced by the analyzer files, tests may stay unrun). These are lists of what is known, read
# as a whole phrase: anything else counts as review material, so a new wording ends as a fallback, never as a pass.
SKILL = r"(?:/?dev|web[- ]design(?:[- ]guidelines)?|review-changes|(?:scan-)?similar-bugs|scan|security-audit|rust[- ]review)"
TOOL = (r"(?:(?:the|a|an|its|their) )?(?:(?:global|installed|local) )?(?:"
        rf"(?:{SKILL}(?:(?:, | and | or |, and |, or )(?:the )?{SKILL})* )?skills?(?: (?:files?|instructions?))?"
        r"|(?:pnpm|npm|yarn|cargo|uv|pip)(?: package)?(?: (?:store|cache))?(?: lock(?: file)?)?|node_modules"
        r"|docker(?: (?:daemon|socket|engine))?|chrome|chromium|playwright browsers?|browser|simulator|network)(?: access)?")
TOOLS = rf"{TOOL}(?:(?:, | and | or |, and |, or ){TOOL})*(?: (?:at|in|under) (?:docker|pnpm))?"
REFUSED = (r"(?:(?:could(?: not|n't)|unable to|not able to) (?:read|open|access)|sandbox (?:denied|blocked)"
           rf"(?: (?:read )?access to| reading| opening)?) {TOOLS}|sandbox cleanup failed")
# What may follow from it: the analyzer files were used, or tests did not run.
CHECKS = (r"(?:(?:the|optional|live|browser|container|docker|postgresql|unit|integration|end-to-end|e2e|and) ){0,6}"
          r"(?:tests?|checks?|rendering|verification|(?:bundle )?measurements|vitest|playwright|design detector)")
# "The unit tests were unavailable" may mean the test files: only a tool or a live check can be, or tests
# with a reason that is about running them.
CHECK_TOOL = (r"(?:(?:the|an?|optional|live|browser|container|docker|and) ){0,5}(?:rendering|vitest|playwright|design detector"
              r"|node(?: \d+)? runtime|(?:live|browser|docker)(?: end-to-end)? (?:verification|checks?))")
NO_RUN = r"because node_modules (?:is|was) (?:absent|missing)"
UNRUN = (rf"(?:{CHECKS}(?: and {CHECKS}){{0,3}} (?:(?:was|were) not run|(?:could|did) not (?:be )?run)"
         rf"|{CHECKS}(?: and {CHECKS}){{0,3}} were unavailable {NO_RUN}"
         rf"|{CHECK_TOOL} and {CHECKS} were unavailable in (?:this|the) read-only checkout"
         rf"|{CHECK_TOOL}(?: and {CHECK_TOOL}){{0,3}} (?:was|were) (?:skipped|unavailable))(?: in the checkout| {NO_RUN})?")
USED = r"(?:i|(?:the|this) review) (?:used|followed) the supplied analyzer (?:files?|instructions?|contracts?)"
HARMLESS = re.compile(rf"(?i)({REFUSED})(?:,? (?:so|and|because) (?:(?:the )?{REFUSED}|{UNRUN}|{USED}))*[.;]?\s*")
# The same before it; what is left there must not say that anything else was missing.
NO_PACKAGES = (r"(?:(?:project|playwright) )?dependencies were (?:absent|unavailable)"
               r"|the checkout has no installed dependencies")
GONE = rf"{TOOLS} (?:was|were) (?:unreadable|inaccessible|unavailable)"
KNOWN_GAP = re.compile(rf"(?i)\b(?:{REFUSED}|{UNRUN}|{NO_PACKAGES}|{GONE})(?![\w/-]|\.\w)")
# "pnpm could not open its store": the subject says whose. `\0` marks the match under check.
OWNER = re.compile(r"(?i)\b(pnpm|npm|yarn|cargo|uv|pip) (\0?could(?: not|n't) (?:read|open|access)) its\b")
MATERIAL = re.compile(
    r"(?i)\b(?:diffs?|patch(?:es)?|briefs?|context|requirements?|inputs?|specs?|criteria|criterion|plans?|roadmap"
    r"|checkout|clone|sources?|repo(?:sitory)?|code|commits?|phase|reports?|docs?|documentation|analyzers?|prompt"
    r"|everything|anything|every|all|any|both|rest|others?|remaining|most|several)\b")
CODE_PARTS = re.compile(
    r"(?i)\b(?:tests?|modules?|components?|functions?|class(?:es)?|migrations?|schemas?|handlers?|routes?|configs?"
    r"|configuration|scripts?|lockfile|manifest|under review)\b")
# A file name or a path inside the repository.
FILE_NAME = re.compile(r"(?<![\w./~-])(?!\.env\b)(?![~/]\S*/skills/)[\w.~/-]*(?:\w\.[A-Za-z]\w{0,5}\b|\w/\w)")
NEGATED = re.compile(r"(?i)\b(?:not|no|none|never|neither|nor|without|unable|only|partly|skipped|missing|absent|fail(?:ed|s|ure)?|nothing"
                     r"|un(?:read|reviewed|checked|opened|seen)|inaccessible|unreadable|unavailable|denied|blocked|refused)\b|n't\b")
LEFT_OUT = r"(?:skipped|omitted|left out|out|excluded|ignored|inaccessible|unavailable|missing|absent|denied|blocked|refused)\b"
# Next to a rescued refusal, the rest of the summary must not say that something stayed unread.
UNREAD = re.compile(r"(?i)(?:\b(?:not|never|without|nor)|n't)\b(?: \w+){0,2} (?:read|review|open|inspect|check|examin|see|access|look)"
                    r"(?:ed|ing|e|ned|able)?\b|\bun(?:read|reviewed|checked|opened|readable)\b"
                    # Said of something ("was skipped", "files omitted") or done ("skipped lib/"), not "missing rows fail".
                    rf"|\b(?:was|were|is|are|been|remained|stayed|left) (?:\w+ ){{0,2}}{LEFT_OUT}"
                    rf"|(?:/|\b(?:files?|modules?|director(?:y|ies)|folders?|diffs?|changes?|code|sources?|parts?|rest)) (?:\w+ )?{LEFT_OUT}"
                    r"|\b(?:left|leav(?:e|es|ing)) (?:\S+ ){1,6}out\b"
                    r"|(?:^|[.;:,]|\b(?:and|but|i|we|review|it|had|have|has)) ?(?:\w+ )?(?:skipped|omitted|left out|excluded|ignored)\b")
COMPLETE = re.compile(r"(?i)\b(?:no (?:\w+ )?files?|nothing) (?:was|were|is|are|remained|stayed) (?:left )?"
                      r"(?:un(?:read|reviewed|checked|opened)|skipped|omitted|left out|excluded)(?=\s*(?:[.;]|$))")
# The same in other words, anywhere in the summary: "The phase diff was inaccessible".
UNREACHED = re.compile(r"(?i)(?<!\S)(\S+)(?: files?)? (?:was|were|is|are|remained|stayed) (?:\w+ )?"
                       r"(?:inaccessible|unreadable|unavailable|denied|blocked|refused|not (?:readable|accessible|available))\b")
CORE = re.compile(r"(?i)(?:changed|modified|all)(?: files)?|changes?|diffs?|patch(?:es)?|sources?|code|checkout|clone|repo(?:sitory)?")
REPLACED = re.compile(r"(?i)\b(?:used?|using|reconstructed|instead|from|via)"
                      r"(?:\s+(?!(?:to|brief|report|summar\w+)s?\b)[\w'-]+){0,5}\s+(?:diff|git|checkout|clone|commits?|parent)\b")
EARLIER = re.compile(r"(?i)\b(?:earlier|previous|prior|older)\b[^,;]*$")
# Tooling by its path: the Docker socket where Docker puts it, and a package store in the home folder.
HOME_PATH = r"(?:~|/(?:Users|home)/[\w.-]+)/"
TOOL_PATH = re.compile(r"(?<![\w./-])(?!\S*/\.\.(?:/|(?![\w.])))(?:unix://)?(?:(?:/private)?(?:/var)?/run/docker\.sock|" + HOME_PATH
                       + r"(?:\.(?:docker|orbstack|colima|rd)/(?:[\w.-]+/){0,2}docker[\w-]*\.sock|[\w./-]*/\.?pnpm(?:-store|/store)[\w./-]*|\.pnpm-store[\w./-]*))"
                       r"(?![\w-]|\.\w)")


def errors(value, schema, path="$"):
    """Minimal JSON Schema check for the keywords the review schema uses."""
    kind = schema.get("type")
    ok = {"object": isinstance(value, dict), "array": isinstance(value, list),
          "string": isinstance(value, str), "boolean": isinstance(value, bool),
          "integer": isinstance(value, int) and not isinstance(value, bool)}.get(kind, True)
    if not ok:
        return [f"{path} is not {kind}"]
    found = []
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{path} not in {schema['enum']}")
    if "minimum" in schema and value < schema["minimum"]:
        found.append(f"{path} < {schema['minimum']}")
    if "minLength" in schema and len(value.strip()) < schema["minLength"]:
        found.append(f"{path} is empty")
    if kind == "object":
        props = schema.get("properties", {})
        found += [f"{path}.{k} missing" for k in schema.get("required", []) if k not in value]
        if schema.get("additionalProperties") is False:
            found += [f"{path}.{k} not allowed" for k in value if k not in props]
        for k, sub in props.items():
            if k in value:
                found += errors(value[k], sub, f"{path}.{k}")
    if kind == "array":
        for i, item in enumerate(value):
            found += errors(item, schema["items"], f"{path}[{i}]")
    return found


def strip_bounds(node):
    if isinstance(node, dict):
        return {k: strip_bounds(v) for k, v in node.items() if k not in ("minimum", "minLength")}
    if isinstance(node, list):
        return [strip_bounds(v) for v in node]
    return node


ANALYZER_PATH = re.compile(r"[^\s`'\"(<\[]*/analyzers/([A-Za-z0-9_.-]+\.md)")
# Paths the prompt names: absolute (or ~/) and relative ones with a directory or a file suffix.
ABS_PATH = re.compile(r"(?<![\w.$~/:-])~?/[^\s`'\"()<>\[\]{},;|*?]+")
REL_PATH = re.compile(r"(?<![\w.$~/:-])(?:[\w.-]+/)+[\w.-]*|(?<![\w.$~/:-])[\w-][\w.-]*\.[A-Za-z]\w{0,5}(?![\w/])")
FILE_MAX, TREE_FILES, TREE_BYTES = 2_000_000, 200, 5_000_000
SKIP_DIRS = {".git", "node_modules"}
CRED_DIRS = (".ssh", ".aws", ".config", ".codex", ".gnupg", ".docker", ".kube", "Library/Keychains")
CRED_NAMES = {d.split("/")[-1] for d in CRED_DIRS}
LINE_SUFFIX = re.compile(r"(?::\d+){1,2}$")          # file.py:12 or file.py:12:5


# Names that hold credentials: never copied, wherever they sit (the profile denies only folders).
SECRET_NAME = re.compile(r"^(?:\.env(?:\..*)?|\.envrc|\.dev\.vars|\.npmrc|\.netrc|\.pypirc|\.pgpass"
                         r"|\.git-credentials|\.htpasswd|id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?"
                         r"|.*\.(?:pem|key|p12|pfx|keystore|jks)|.*(?:credential|secret|password).*"
                         r"|.*tokens?\.(?:txt|json|ya?ml|toml))$", re.I)


def is_env(name):
    return bool(SECRET_NAME.match(name))


def under(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def tree(src, allowed=None):
    """Regular files of a directory (relative paths) for a copy, or None when it is too large.
    Skips credential names and folders, symlinks, .git, node_modules and files not in `allowed`."""
    files, total = [], 0
    for d, dirs, names in os.walk(src):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and x not in CRED_NAMES
                   and not os.path.islink(os.path.join(d, x))]
        for n in names:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, src)
            if is_env(n) or os.path.islink(p) or not os.path.isfile(p) or (allowed is not None and rel not in allowed):
                continue
            files.append(rel)
            total += os.path.getsize(p)
            if len(files) > TREE_FILES or total > TREE_BYTES:
                return None
    return files


def copy_into(src, dest, allowed=None):
    """Copies a file or a small tree to a new place; the number of files, None when too large."""
    if os.path.isfile(src):
        if os.path.getsize(src) > FILE_MAX:
            return None
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(src, dest)
        return 1
    files = tree(src, allowed)
    if files is None:
        return None
    os.makedirs(dest, exist_ok=True)
    for rel in files:
        os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
        shutil.copyfile(os.path.join(src, rel), os.path.join(dest, rel))
    return len(files)


def untracked(top):
    """Untracked, not ignored files of the working tree (relative). Ignored files never go to Codex:
    that is where local secrets live (.envrc, .dev.vars, tool configs)."""
    r = subprocess.run(["git", "-C", top, "ls-files", "--others", "--exclude-standard", "-z"],
                       capture_output=True)
    return set(r.stdout.decode("utf-8", "surrogateescape").split("\0")) - {""} if r.returncode == 0 else set()


def localize_prompt(text, src, dest, top=None, checkout=None, files=None, inputs=(), home=None,
                    deny=(), roots=()):
    """Makes every file the prompt names readable inside Codex's sandbox (see the module doc)."""
    os.makedirs(dest, exist_ok=True)
    if os.path.isdir(src):
        for name in sorted(os.listdir(src)):
            if name.endswith(".md") and os.path.isfile(os.path.join(src, name)):
                shutil.copyfile(os.path.join(src, name), os.path.join(dest, name))
    text = ANALYZER_PATH.sub(lambda m: os.path.join(dest, m.group(1))
                             if os.path.isfile(os.path.join(src, m.group(1))) else m.group(0), text)
    if not (top and checkout and files):
        return text
    top, checkout = os.path.realpath(top), os.path.realpath(checkout)
    home = os.path.realpath(home or os.path.expanduser("~"))
    work = os.path.dirname(checkout)
    inputs = {os.path.realpath(o): c for o, c in inputs}
    secret = [os.path.join(home, d) for d in CRED_DIRS] + [os.path.realpath(d) for d in deny]
    roots = [os.path.realpath(r) for r in roots]
    added, missing, done, n = [], [], {}, 0
    free = None

    def unsafe(real):
        return (is_env(os.path.basename(real)) or any(under(real, s) for s in secret)
                or any(part in CRED_NAMES for part in real.split(os.sep))
                or real in (home, "/") or any(real == r for r in roots))

    def place(token):
        nonlocal n, free
        if token in done:
            return done[token]
        stem = token.rstrip(".,;!?)")
        stem = LINE_SUFFIX.sub("", stem).rstrip(".,:;!?")
        raw, tail = stem, token[len(stem):]
        trail = "/" if raw.endswith("/") else ""
        path = os.path.expanduser(raw) if raw.startswith("~/") else raw
        if not os.path.isabs(path):
            path = os.path.join(top, path)
        if not os.path.exists(path):
            return None
        real = os.path.realpath(path)
        if under(real, work) or under(real, checkout):
            return None
        if real in inputs:
            return inputs[real] + tail
        rel = os.path.relpath(real, top) if under(real, top) else None
        there = os.path.normpath(os.path.join(checkout, rel)) if rel else None
        if rel and os.path.exists(there):    # in the reviewed commit: its version, nothing copied
            return None if not os.path.isabs(raw) else there + trail + tail
        if unsafe(real):
            missing.append(f"{raw} (may not go to Codex)")
            return None
        if rel:
            if rel.split(os.sep)[0] in SKIP_DIRS:
                return None
            # Only into the clone itself: a symlinked parent in the reviewed commit must not lead out.
            if not under(os.path.realpath(os.path.dirname(there)), checkout):
                missing.append(f"{raw} (path leaves the checkout)")
                return None
            if free is None:
                free = untracked(top)
            inner = {f[len(rel) + 1:] for f in free if f.startswith(rel + "/")}
            if (os.path.isfile(real) and rel not in free) or (os.path.isdir(real) and not inner):
                missing.append(f"{raw} (ignored by git)")
                return None
            copied = copy_into(real, there, None if os.path.isfile(real) else inner)
            if copied is None:
                missing.append(f"{raw} (too large)")
                return None
            if copied:
                added.append(rel)
            return None if not os.path.isabs(raw) else there + trail + tail
        if not os.path.isabs(raw) and not raw.startswith("~/"):
            return None
        if not any(under(real, r) for r in roots):
            return None          # $HOME at large stays closed; system paths are readable or not needed
        n += 1
        there = os.path.join(files, str(n), os.path.basename(real.rstrip(os.sep)))
        if copy_into(real, there) is None:
            missing.append(f"{raw} (too large)")
            return None
        return there + trail + tail

    def swap(m):
        new = place(m.group(0))
        done[m.group(0)] = new
        return new if new is not None else m.group(0)
    text = ABS_PATH.sub(swap, text)
    for m in REL_PATH.finditer(text):
        if m.group(0) not in done:
            done[m.group(0)] = place(m.group(0))
    notes = ""
    if added:
        notes += ("\nNot committed at the reviewed commit, copied into the checkout from the working tree "
                  "(the prompt names them): " + ", ".join(sorted(set(added))) + "\n")
    if missing:
        notes += "\nNamed in the prompt but not available here: " + ", ".join(sorted(set(missing))) + "\n"
    return text + notes


def cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def inside(path, checkout):
    """The finding's path relative to the checkout, or None if it points outside."""
    if os.path.isabs(path):
        if not checkout:
            return None
        real_root = os.path.realpath(checkout)
        for root in {os.path.normpath(checkout), real_root}:
            if path == root or path.startswith(root + os.sep):
                path = os.path.relpath(path, root)
                break
        else:
            return None
    path = os.path.normpath(path)
    return None if path == ".." or path.startswith(".." + os.sep) else path


def report(answer, role, notes=()):
    findings = answer["findings"]
    crit = sum(f["severity"] == "critical" for f in findings)
    result = f"{crit} critical, {len(findings) - crit} notes" if findings else "no findings"
    mode = "fix" if role == "fix" else "phase"
    lines = [f"### {TITLES[role]} (Codex) — {mode}", "", "reviewer: codex", "",
             f"Checked: {cell(answer['checked'])} (files read: {answer['files_read']})", ""]
    for note in notes:
        lines += [f"Sandbox note: {note}", ""]
    if findings:
        lines += ["| # | Severity | Where | Finding | Evidence | Fix |", "|---|---|---|---|---|---|"]
        for i, f in enumerate(sorted(findings, key=lambda f: f["severity"] != "critical"), 1):
            evidence = f"`{cell(f['quote'])}` — {cell(f['failing_input'])}"
            lines.append(f"| {i} | {f['severity']} | {cell(f['file'])}:{f['line']} | {cell(f['finding'])} "
                         f"| {evidence} | {cell(f['fix'])} |")
        lines.append("")
    lines.append(f"Result: {result}")
    return "\n".join(lines) + "\n"


def last_error(log):
    """Codex's own last error line (`ERROR: …`), else its last line; '' without a log."""
    try:
        lines = [l.strip() for l in open(log, encoding="utf-8", errors="replace").read().splitlines() if l.strip()]
    except (OSError, TypeError):
        return ""
    errs = [l for l in lines if re.match(r"(?i)^error[: ]", l)]
    return cell((errs or lines[-1:] or [""])[-1])[:160]


def bounds(text, hit):
    start = max(text.rfind(". ", 0, hit.start()), text.rfind("; ", 0, hit.start()))
    start = 0 if start < 0 else start + 2
    end = min([i for i in (text.find(". ", hit.end()), text.find("; ", hit.end())) if i >= 0] or [len(text)])
    return start, end


def sentence(text, hit):
    """The sentence of `text` around the match: the concrete reason, not the summary's first words."""
    start, end = bounds(text, hit)
    return cell(text[start:end])[:200]


def unreached(name):
    """True if "`name` was inaccessible" means part of the review; tests that could not run are normal."""
    return bool(MATERIAL.fullmatch(name) or FILE_NAME.search(name)
                or CODE_PARTS.fullmatch(name) and not name.lower().startswith("test"))


def core_unreached(text):
    """The match that says the diff or the code itself was out of reach and names no replacement, else None.
    Missing side material (an earlier report, a brief) is a normal remark in real reviews."""
    for hit in UNREACHED.finditer(text):
        start, end = bounds(text, hit)
        following = (text.find(". ", end + 2) + 1 or len(text) + 1) - 1     # "… was unavailable. I used …"
        name = hit.group(1)
        core = CORE.fullmatch(name) or (
            FILE_NAME.search(name) and not name.lower().endswith((".md", ".txt")) and not TOOL_PATH.match(name))
        if (core and not EARLIER.search(text[start:hit.start(1)])
                and not REPLACED.search(text[start:hit.start()] + "|" + text[hit.end():following])):
            return hit
    return None


def plain(text):
    """`text` with tooling named by its path or its owner in the words the lists know."""
    text = TOOL_PATH.sub(lambda m: "docker" if "docker" in m.group(0) else "pnpm", text)
    return OWNER.sub(r"\2 the \1", text)


def only_tooling(text, hit):
    """True if the match is a refusal of known tooling and its sentence says nothing else that could matter."""
    start, end = bounds(text, hit)
    before, refusal = plain(text[start:hit.start()] + "\0" + text[hit.start():end]).split("\0")
    return bool(HARMLESS.fullmatch(refusal)) and not NEGATED.search(KNOWN_GAP.sub(" ", before))


def check(args):
    schema = json.load(open(args.schema))
    why = last_error(getattr(args, "log", None))
    tail = f" (codex: {why})" if why else ""
    try:
        text = open(args.result, encoding="utf-8").read()
    except OSError:
        return "no answer file" + tail
    if not text.strip():
        return "empty answer" + tail
    try:
        answer = json.loads(text)
    except ValueError:
        hit = UNVERIFIED.search(text)
        return (f"answer is not JSON: {cell(text)[:80]}" + (f' (says it could not check: "{hit.group(0)}")' if hit else "")
                + tail)
    notes = []
    if isinstance(answer, dict):
        if str(answer.get("blocked_reason", "")).strip():
            return "codex could not check: " + cell(answer["blocked_reason"])[:200]
        said = " ".join(answer["checked"].replace("\0", " ").split()) if isinstance(answer.get("checked"), str) else ""
        for hit in UNVERIFIED.finditer(said):
            if not only_tooling(said, hit):
                return f'codex could not check ("{hit.group(0)}"): ' + sentence(said, hit)
            notes.append(sentence(said, hit))
        hit = core_unreached(said)
        if hit:
            return f'codex could not check ("{hit.group(0)}"): ' + sentence(said, hit)
        rest = COMPLETE.sub(" ", KNOWN_GAP.sub(" ", plain(said)))
        hit = UNREAD.search(rest) if notes else None
        if hit:
            return f'codex could not check ("{hit.group(0)}"): ' + sentence(rest, hit)
        if answer.get("files_read") == 0:
            return "codex read no files"
    problems = errors(answer, schema)
    if problems:
        return "answer does not match schema: " + "; ".join(problems[:3])
    for f in answer["findings"]:
        rel = inside(f["file"], args.checkout)
        if rel is None:
            return "finding outside checkout: " + cell(f["file"])[:120]
        f["file"] = rel
    text = report(answer, args.role, list(dict.fromkeys(notes)))
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(text)
    return None


def finished(log):
    """The final answer of the run that wrote `log`, or None while its turn is not complete."""
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            m = re.search(r"(?m)^session id: ([0-9a-f-]{36})\s*$", fh.read(20000))    # the header: before any reviewed text
    except OSError:
        return None
    if not m:
        return None
    sessions = os.environ.get("DEV_CODEX_SESSIONS") or os.path.join(
        os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"), "sessions")
    answer = None
    for path in glob.glob(os.path.join(sessions, "*", "*", "*", f"rollout-*{m.group(1)}.jsonl")):
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"task_complete"' not in line and '"task_started"' not in line:
                    continue
                try:
                    event = json.loads(line)["payload"]
                except (ValueError, KeyError, TypeError):
                    continue
                if isinstance(event, dict) and event.get("type") in ("task_complete", "task_started"):
                    answer = event.get("last_agent_message")        # None once another turn began
    return answer if isinstance(answer, str) and answer.strip() else None


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--schema", required=True)
    c.add_argument("--result", required=True)
    c.add_argument("--role", required=True, choices=sorted(TITLES))
    c.add_argument("--out", required=True)
    c.add_argument("--checkout", help="the reviewed checkout; absolute finding paths must lie inside it")
    m = sub.add_parser("model-schema")
    m.add_argument("--schema", required=True)
    c.add_argument("--log", help="Codex's log: its last error line explains a missing or broken answer")
    lp = sub.add_parser("localize-prompt")
    lp.add_argument("--prompt", required=True)
    lp.add_argument("--analyzers", required=True)
    lp.add_argument("--to", required=True)
    lp.add_argument("--top", help="the working checkout the prompt's paths point into")
    lp.add_argument("--checkout", help="Codex's clean checkout")
    lp.add_argument("--files", help="where other named files are copied")
    lp.add_argument("--input", action="append", nargs=2, default=[], metavar=("ORIGINAL", "COPY"),
                    help="an --input file and its copy")
    lp.add_argument("--home")
    lp.add_argument("--deny", action="append", default=[], help="never copied from here")
    lp.add_argument("--root", action="append", default=[], help="copied from here besides $HOME")
    fi = sub.add_parser("finished")
    fi.add_argument("--log", required=True)
    fi.add_argument("--to", required=True)
    args = p.parse_args()
    if args.cmd == "finished":
        answer = finished(args.log)
        if answer is None:
            return 1
        with open(args.to, "w", encoding="utf-8") as fh:
            fh.write(answer)
        return 0
    if args.cmd == "localize-prompt":
        sys.stdout.write(localize_prompt(
            open(args.prompt, encoding="utf-8").read(), args.analyzers, args.to, top=args.top,
            checkout=args.checkout, files=args.files, inputs=args.input,
            home=args.home, deny=args.deny, roots=args.root))
        return 0
    if args.cmd == "model-schema":
        json.dump(strip_bounds(json.load(open(args.schema))), sys.stdout, indent=2)
        print()
        return 0
    reason = check(args)
    if reason:
        print(f"fallback: {reason}")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

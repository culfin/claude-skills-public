# dev/hooks/long_runs.py
"""Long test and build runs in a shell command, for lead-edit-check.py: the main session of an active /dev
phase hands them to a Shell runner (`runner.md`) instead of reading their output itself.

Measured 2026-12-14 on 138 phase sessions: most runs the main session starts are short (a targeted test:
median 4 s), so neither the kind of run nor a missing file argument tells a long one. Two signs do:
- the same run (tool, its arguments and the variables set for it, same directory) took LONG seconds or more the last
  time a foreground call in this session's transcript ran it and nothing else that takes time (a run named by a
  shell variable is another one each time);
- `playwright test` in the foreground with the Bash limit the caller itself set to ten minutes or more.
Never: background calls and commands with a /dev helper (they bring their own rules). A command that only names a
run (a commit message, a comment, a grep, an echo, a heredoc) is none.
This is a nudge, not a barrier, and no shell parser: a command it cannot read for certain (`&`, escapes, a
command substitution in quotes, `unset`, `eval`, …) is neither denied nor evidence. When one more case turns up,
extend UNSURE, not the parsing. The same for the directory: a `cd` in a group, a pipe or a branch is unsure.
"""
import json
import os
import re
from datetime import datetime

LONG = 60
TEN_MINUTES = 600000
HELPER = re.compile(r"\b(?:machine|base-run|merge-when-green|gate-check|build-chain|floor-guard|check-evidence|load-ok|"
                    r"codex-[\w-]+|opencode-[\w-]+)\.(?:py|sh)\b")
# Quoted text, comments and continued lines in one pass; a backslash, quote or backtick left over is UNSURE.
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|\$?'[^']*'|(?<![^\s;&|()])#[^\n]*|\\\n|[\\\"'`]", re.S)
MAX_COMMAND = 20000
# Commands that may change the variables or the directory unseen, or whose body may not run.
UNSURE = {"unset", "eval", "source", ".", "declare", "typeset", "readonly", "local",
          "pushd", "popd", "builtin", "alias", "case", "function", "coproc"}
DEFINITION = re.compile(r"\(\s*\)")               # `f() { … }` runs nothing yet
BRANCH = re.compile(r"\s*(?:do|then|else|elif|if|!|for|while|until|select)(?:\s|$)")
KEYWORDS = re.compile(r"^\s*(?:(?:do|then|else|elif|if|!)(?:\s+|$))*")
MASKED = "\n;&|(){}<>"                         # shell signs inside quotes, kept apart from real ones
MASK = {ord(c): 0xE000 + i for i, c in enumerate(MASKED)}
UNMASK = {v: chr(k) for k, v in MASK.items()}
SEPARATOR = re.compile(r"(&&|\|\|?|[\n;(){}])")
REDIRECT = re.compile(r"(?:\d?|&)>>?\s*(?:&\d|[^\s;&|()]+)|<\s*[^\s;&|()]+")
WORD = re.compile(r"(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s\"'])+", re.S)
ASSIGN = re.compile(r"\w+=")
SAME_RUN = re.compile(r"(?:CI|FORCE_COLOR|NO_COLOR|TERM|PATH|(?:\w+_)?PORT)=")
# What takes no time next to a run (also a heredoc's end mark); with anything else the call's duration says
# nothing about the run.
QUICK = re.compile(r"\s*(?:cd|echo|printf|set|export|true|false|:|exit|date|pwd|ls|cat|head|tail|grep|egrep|rg"
                   r"|sed|awk|cut|tr|sort|uniq|wc|tee|mkdir|rm|cp|mv|touch|test|\[+|esac|done|fi|ps|lsof|kill"
                   r"|stat|uptime|basename|[A-Z]+$|git (?:add|status|log|diff|rev-parse|branch|show))(?:\s|$)")
PACKAGE = {"pnpm", "npm", "yarn", "bun"}
SCRIPT = re.compile(r"(?:^|[:-])(?:test|tests|e2e|build|typecheck|type-check|lint|check|ci)(?:$|[:-])")
TOOLS = {"vitest", "jest", "pytest", "tsc", "svelte-check", "eslint", "phpunit", "xcodebuild", "unittest", "gradlew"}
SUBCOMMANDS = {"playwright": {"test"}, "next": {"build"}, "vite": {"build"}, "go": {"test", "build", "vet"},
               "cargo": {"test", "nextest", "clippy", "build", "check", "doc"}, "swift": {"test", "build"},
               "flutter": {"test", "build", "analyze"}, "turbo": None, "biome": {"check", "ci", "lint"}}
NO_RUN = {"--list", "--dry-run", "--help", "--version", "-h"}
OUTPUT_FLAG = re.compile(r"--?(?:reporter|silent|quiet|color|no-color|pretty|verbose|q)(?:=.*)?$|--$")


def _command(words):
    """(variables set for the command, `words` without what only wraps it: npx, `pnpm exec`, timeout, …)"""
    w, env = list(words), []
    while w:
        name = os.path.basename(w[0])
        if ASSIGN.match(w[0]):
            env.append(w[0])
            w = w[1:]
        elif name in ("time", "env", "command", "exec", "npx", "bunx"):
            w = w[1:]
        elif name == "timeout":
            w = w[2:]
        elif name in ("nice", "caffeinate"):
            w = w[1:]
            while w and (w[0].startswith("-") or w[0].isdigit()):
                w = w[1:]
        elif name in PACKAGE and w[1:2] in (["exec"], ["dlx"]) or name == "uv" and w[1:2] == ["run"]:
            w = w[2:]
        elif re.fullmatch(r"python[\d.]*", name) and w[1:2] == ["-m"]:
            w = w[2:]
        else:
            break
    return env, w


def _script(args):
    """The package script or tool a package manager call names, with its arguments
    (`pnpm --filter web run test x` → [test, x])."""
    i = 0
    while i < len(args):
        if args[i] in ("--filter", "-F", "-C", "--dir", "--prefix", "--cwd", "--workspace"):
            i += 2
        elif args[i].startswith("-") or args[i] in ("run", "exec"):
            i += 1
        else:
            return args[i:]
    return []


def _run(words, exported):
    """The words of a test or build run in one simple command, with its variables, without output flags; else None."""
    env, w = _command(words)
    if not w or NO_RUN.intersection(w):
        return None
    name, args = os.path.basename(w[0]), w[1:]
    tool, rest = name, args
    if name in PACKAGE:
        tool, *rest = _script(args) or [""]
    if tool in SUBCOMMANDS:
        ok = SUBCOMMANDS[tool] is None or any(a in SUBCOMMANDS[tool] for a in rest[:3])
    else:
        ok = tool in TOOLS or name in PACKAGE and SCRIPT.search(tool)
    if not ok:
        return None
    last = {e.split("=")[0]: e for e in exported + env if not SAME_RUN.match(e)}
    env = [last[k] for k in sorted(last)]
    return env + [name] + [a for a in args if not OUTPUT_FLAG.match(a)]


class Unsure(Exception):
    """The command is not plain enough to say what it runs."""


def _quote(match):
    text = match.group(0)
    if text[0] == "#" or text == "\\\n":
        return " "
    if len(text) == 1 or text[0] == "$" or text[0] == '"' and ("$(" in text or "`" in text):
        raise Unsure
    return text.translate(MASK)


def _commands(cmd):
    """(simple command, sign before it, sign after it, whether a group or branch began before it) for each
    command of `cmd`, without redirections; raises Unsure."""
    if len(cmd) > MAX_COMMAND:
        raise Unsure
    cmd = re.sub(r"\$\{[^{}()\"'`\\]*\}", "$V", cmd)
    cmd = REDIRECT.sub(" ", QUOTED.sub(_quote, cmd))
    if "&" in cmd.replace("&&", "") or DEFINITION.search(cmd):
        raise Unsure
    parts = SEPARATOR.split(cmd) + [";"]
    before, nested = ";", False
    for segment, after in zip(parts[::2], parts[1::2]):
        nested = nested or bool(BRANCH.match(segment))
        segment = KEYWORDS.sub("", segment)
        if segment.strip():
            yield segment, before, after, nested
            before = after
        elif after != "\n":                     # a line may end after `&&` or `|`
            before = after
        nested = nested or after in "({"


def runs(cmd, cwd, resolve):
    """[(directory, run)] for each test or build run in `cmd` (heredoc bodies already blanked), and
    (directory, None) for each other command that may take time; only the latter if `cmd` is unsure."""
    out, base, exported = [], cwd, []
    chain, maybe = True, False                  # only `cd` so far in this `&&` chain; a `cd` in it may not have run
    try:
        for segment, before, after, nested in _commands(cmd):
            words = WORD.findall(segment)
            if before not in ("&&", "|"):
                if maybe:
                    base = os.path.join(base, "$")
                chain, maybe = before != "||", False
            if words[0] in UNSURE or words[0] == "set" and re.search(r"\s-\w*a", segment):
                raise Unsure
            if words[0] == "cd":
                if nested or before == "||" or "|" in (before, after):
                    raise Unsure                # a subshell or a branch: the directory may stay as it was
                # An unknown directory is marked with `$`, until the next absolute one: no evidence, see long_run.
                target = (segment.split(None, 1) + [""])[1].strip()
                if "$" not in base or target.strip("\"'")[:1] in ("/", "~"):
                    base = target[:1] != "-" and resolve(target, base) or os.path.join(base, "$")
                maybe = maybe or not chain
                continue
            chain = False
            if words[0] not in ("export", "echo"):
                wrapped = _command(words)[1] or [""]
                # `time -p cd web`: behind an option of the wrapper any later word may be the command.
                names = wrapped if wrapped[0][:1] == "-" else wrapped[:1]
                if any(re.match(r"[\w./-]*['\"]", n) for n in names) or (UNSURE | {"cd"}).intersection(names):
                    raise Unsure
            if words[0] == "export":
                if not all(ASSIGN.match(w) for w in words[1:]):
                    raise Unsure
                exported += words[1:]
            elif exported and all(ASSIGN.match(w) for w in words):
                raise Unsure                    # may change an exported variable
            run = _run(words, exported)
            if run:
                out.append((base, " ".join(run).translate(UNMASK)))
            elif not (QUICK.match(segment) or all(ASSIGN.match(w) for w in words)):
                out.append((base, None))
    except Unsure:
        return [(cwd, None)]
    return out


def _playwright(run):
    words = [w for w in WORD.findall(run) if not ASSIGN.match(w)]
    if words[0] in PACKAGE - {"npm"}:           # npm starts no tool by its bare name
        words = _script(words[1:])
    return words[:2] == ["playwright", "test"]


def _seconds(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def last_durations(transcript, parse):
    """{(directory, run): seconds} of each run's last foreground call that did nothing else that takes time."""
    started, took = {}, {}
    with open(transcript, errors="replace") as fh:
        for line in fh:
            if '"Bash"' not in line and '"tool_use_id"' not in line:
                continue
            try:
                entry = json.loads(line)
                if entry.get("isSidechain"):
                    continue
                for block in entry["message"]["content"]:
                    if block.get("type") == "tool_use" and block.get("name") == "Bash":
                        inp = block["input"]
                        if not inp.get("run_in_background") and not HELPER.search(inp["command"]):
                            found = parse(inp["command"], entry.get("cwd") or "")
                            if len(found) == 1 and found[0][1]:
                                started[block["id"]] = (found[0], _seconds(entry["timestamp"]))
                    elif block.get("type") == "tool_result" and block.get("tool_use_id") in started:
                        run, at = started.pop(block["tool_use_id"])
                        took[run] = _seconds(entry["timestamp"]) - at
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    return took


def long_run(inp, cwd, transcript, parse):
    """(directory, run, why it counts as long) for the first long run this Bash call would start, else None.
    `parse(cmd, cwd)` gives its runs."""
    cmd = inp.get("command")
    if not isinstance(cmd, str) or inp.get("run_in_background") or HELPER.search(cmd):
        return None
    found = [(base, run) for base, run in parse(cmd, cwd) if run]
    if not found:
        return None
    limit = inp.get("timeout")
    if isinstance(limit, (int, float)) and limit >= TEN_MINUTES and "--list" not in cmd:
        for base, run in found:
            if _playwright(run):
                return base, run, "you give it a ten-minute limit"
    took = last_durations(transcript, parse)
    for base, run in found:
        if "$" not in base + run and took.get((base, run), 0) >= LONG:
            return base, run, f"it took {took[(base, run)]:.0f} s the last time in this session"
    return None

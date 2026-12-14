# dev/hooks/long_runs.py
"""Long test and build runs in a shell command, for lead-edit-check.py: the main session of an active /dev
phase hands them to a Shell runner (`runner.md`) instead of reading their output itself.

Measured 2026-12-14 on 138 phase sessions: most runs the main session starts are short (a targeted test:
median 4 s), so neither the kind of run nor a missing file argument tells a long one. Two signs do:
- the same run (tool, its arguments and the variables set for it, same directory) took LONG seconds or more the last
  time a foreground call in this session's transcript ran it and nothing else that takes time (a run named by a
  shell variable is another one each time);
- `playwright test` in the foreground with the Bash limit the caller itself set to ten minutes or more.
Never: background calls, what `&` puts in the background, and commands with a /dev helper (they bring their own
rules). A command that only names a run (a commit message, a comment, a grep, an echo, a heredoc) is none.
"""
import json
import os
import re
from datetime import datetime

LONG = 60
TEN_MINUTES = 600000
HELPER = re.compile(r"\b(?:machine|base-run|merge-when-green|gate-check|build-chain|floor-guard|check-evidence|load-ok|"
                    r"codex-[\w-]+|opencode-[\w-]+)\.(?:py|sh)\b")
# Quoted text and comments in one pass: an apostrophe in a comment opens no string.
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'|(?<![^\s;&|()])#[^\n]*", re.S)
SEPARATOR = re.compile(r"&&|\|\|?|\n|;|&|[(){}]|\b(?:do|then|else|done|fi)\b")
OPEN, CLOSE = {"(", "{", "do", "then"}, {")", "}", "done", "fi"}
REDIRECT = re.compile(r"(?:\d?|&)>>?\s*(?:&\d|[^\s;&|()]+)|<\s*[^\s;&|()]+")
WORD = re.compile(r"(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s\"'])+", re.S)
ASSIGN = re.compile(r"\w+=")
SAME_RUN = re.compile(r"(?:CI|FORCE_COLOR|NO_COLOR|TERM|PATH|(?:\w+_)?PORT)=")
# What takes no time next to a run (also a heredoc's end mark); with anything else, a script or a command
# substitution in quotes too, the call's duration says nothing about the run.
QUICK = re.compile(r"\s*(?:cd|echo|printf|set|export|unset|true|false|:|exit|date|pwd|ls|cat|head|tail|grep|egrep|rg"
                   r"|sed|awk|cut|tr|sort|uniq|wc|tee|mkdir|rm|cp|mv|touch|test|\[+|esac|ps|lsof|kill|stat|uptime|basename"
                   r"|[A-Z]+$|git (?:add|status|log|diff|rev-parse|branch|show))(?:\s|$)")
SUBSTITUTION = re.compile(r"\$_|`")
PACKAGE = {"pnpm", "npm", "yarn", "bun"}
SCRIPT = re.compile(r"(?:^|[:-])(?:test|tests|e2e|build|typecheck|type-check|lint|check|ci)(?:$|[:-])")
TOOLS = {"vitest", "jest", "pytest", "tsc", "svelte-check", "eslint", "phpunit", "xcodebuild", "unittest", "gradlew"}
SUBCOMMANDS = {"playwright": {"test"}, "next": {"build"}, "vite": {"build"}, "go": {"test", "build", "vet"},
               "cargo": {"test", "nextest", "clippy", "build", "check", "doc"}, "swift": {"test", "build"},
               "flutter": {"test", "build", "analyze"}, "turbo": None, "biome": {"check", "ci", "lint"}}
NO_RUN = {"--list", "--help", "--version", "-h"}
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
    """The package script or tool a package manager call names (`pnpm --filter web run test` → test)."""
    i = 0
    while i < len(args):
        if args[i] in ("--filter", "-F", "-C", "--dir", "--prefix", "--cwd"):
            i += 2
        elif args[i].startswith("-") or args[i] in ("run", "exec"):
            i += 1
        else:
            return args[i]
    return ""


def _run(segment, exported):
    """The words of a test or build run in one simple command, with its variables, without output flags; else None."""
    env, w = _command(WORD.findall(segment))
    if not w or NO_RUN.intersection(w):
        return None
    name, args = os.path.basename(w[0]), w[1:]
    if name in PACKAGE:
        script = _script(args)
        ok = SCRIPT.search(script) or script in TOOLS or script in SUBCOMMANDS
    elif name in SUBCOMMANDS:
        ok = SUBCOMMANDS[name] is None or any(a in SUBCOMMANDS[name] for a in args[:3])
    else:
        ok = name in TOOLS
    env = sorted({e for e in exported + env if not SAME_RUN.match(e)})
    return env + [name] + [a for a in args if not OUTPUT_FLAG.match(a)] if ok else None


def _quote(match):
    if match.group(0)[0] == "#":
        return ""
    return re.sub(r"[\n;&|(){}<>]|\b(?:do|then|else|done|fi)\b", "_", match.group(0))


def _foreground(cmd):
    """The simple commands of `cmd` that run in the foreground: `&` puts the whole list or group before it in the
    background (`a && b | c &`, `(a; b) &`, `for …; do a; done &`)."""
    cmd = re.sub(r"\\\n", " ", cmd)
    cmd = re.sub(r"\$\{[^{}()]*\}", "$V", cmd)     # first: in quotes its brace would look like `$(`
    cmd = REDIRECT.sub(" ", QUOTED.sub(_quote, cmd))
    levels, at, last = [([], [])], 0, ";"      # per open group: its finished commands, its current list
    for sep in SEPARATOR.finditer(cmd):
        word, segment = sep.group(0), cmd[at:sep.start()]
        blank = not segment.strip()
        if word.isalpha() and not blank or word == "\n" and blank and last in ("&&", "||", "|"):
            continue                            # `echo done`; a list that goes on in the next line
        at, last = sep.end(), word
        finished, current = levels[-1]
        if not blank:
            current.append(segment)
        if word in OPEN:
            levels.append(([], []))
        elif word in CLOSE:
            if len(levels) > 1:
                levels.pop()
                levels[-1][1].extend(finished + current)
        elif word not in ("&&", "||", "|"):
            if word != "&":
                finished.extend(current)
            current.clear()
    levels[-1][1].append(cmd[at:])
    return [s for finished, current in levels for s in finished + current if s.strip()]


def runs(cmd, cwd, resolve):
    """[(directory, run)] for each test or build run in `cmd` (heredoc bodies already blanked), and
    (directory, None) for each other command that may take time."""
    out, base, exported = [], cwd, []
    for segment in _foreground(cmd):
        words = segment.split(None, 1)
        if words[0] == "cd":
            base = resolve(words[1].strip(), base) or base if len(words) > 1 else base
            continue
        if words[0] == "export":
            exported += [w for w in WORD.findall(segment)[1:] if ASSIGN.match(w)]
        if words[0] == "unset":
            exported = [e for e in exported if e.split("=")[0] not in segment.split()]
        run = _run(segment, exported)
        if run:
            out.append((base, " ".join(run)))
        elif SUBSTITUTION.search(segment) or not (
                QUICK.match(segment) or all(ASSIGN.match(w) for w in WORD.findall(segment))):
            out.append((base, None))
    return out


def _playwright(run):
    words = [w for w in WORD.findall(run) if not ASSIGN.match(w)]
    tool = _script(words[1:]) if words[0] in PACKAGE else words[0]
    return tool == "playwright" and "test" in words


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
    if isinstance(limit, (int, float)) and limit >= TEN_MINUTES:
        for base, run in found:
            if _playwright(run):
                return base, run, "you give it a ten-minute limit"
    took = last_durations(transcript, parse)
    for base, run in found:
        if "$" not in run and took.get((base, run), 0) >= LONG:
            return base, run, f"it took {took[(base, run)]:.0f} s the last time in this session"
    return None

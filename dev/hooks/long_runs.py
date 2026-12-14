# dev/hooks/long_runs.py
"""Long test and build runs in a shell command, for lead-edit-check.py: the main session of an active /dev
phase hands them to a Shell runner (`runner.md`) instead of reading their output itself.

Measured 2026-12-14 on 138 phase sessions: most runs the main session starts are short (a targeted test:
median 4 s), so neither the kind of run nor a missing file argument tells a long one. Two signs do:
- the same run (tool and its arguments, same directory) took LONG seconds or more the last time it ran alone in
  this session's transcript, in the foreground (a run named by a shell variable is another one each time);
- `playwright test` in the foreground with the Bash limit the caller itself set to ten minutes or more.
Never: background calls and commands with a /dev helper (they bring their own rules). A command that only names a
run (a commit message, a grep, an echo, a heredoc) is none.
"""
import json
import os
import re
from datetime import datetime

LONG = 60
TEN_MINUTES = 600000
HELPER = re.compile(r"\b(?:machine|base-run|merge-when-green|gate-check|build-chain|floor-guard|check-evidence|load-ok|"
                    r"codex-[\w-]+|opencode-[\w-]+)\.(?:py|sh)\b")
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", re.S)
SEPARATOR = re.compile(r"\n|;|&&|\|\|?|(?<![>&\d])&(?![>&\d])|[(){}]|\b(?:do|then|else)\b")
REDIRECT = re.compile(r"(?:\d?|&)>>?\s*(?:&\d|[^\s;&|]+)|<\s*[^\s;&|]+")
WORD = re.compile(r"(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s\"'])+", re.S)
ASSIGN = re.compile(r"\w+=")
PACKAGE = {"pnpm", "npm", "yarn", "bun"}
SCRIPT = re.compile(r"(?:^|[:-])(?:test|tests|e2e|build|typecheck|type-check|lint|check|ci)(?:$|[:-])")
TOOLS = {"vitest", "jest", "pytest", "tsc", "svelte-check", "eslint", "phpunit", "xcodebuild", "unittest", "gradlew"}
SUBCOMMANDS = {"playwright": {"test"}, "next": {"build"}, "vite": {"build"}, "go": {"test", "build", "vet"},
               "cargo": {"test", "nextest", "clippy", "build", "check", "doc"}, "swift": {"test", "build"},
               "flutter": {"test", "build", "analyze"}, "turbo": None, "biome": {"check", "ci", "lint"}}
NO_RUN = {"--list", "--help", "--version", "-h"}
OUTPUT_FLAG = re.compile(r"--?(?:reporter|silent|quiet|color|no-color|pretty|verbose|q)(?:=.*)?$|--$")


def _command(words):
    """`words` without what only wraps the command: assignments, npx, `pnpm exec`, timeout, …"""
    w = list(words)
    while w:
        name = os.path.basename(w[0])
        if ASSIGN.match(w[0]) or name in ("time", "env", "command", "exec", "npx", "bunx"):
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
    return w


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


def _run(segment):
    """The words of a test or build run in one simple command, without output flags; else None."""
    w = _command(WORD.findall(REDIRECT.sub(" ", segment)))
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
    return [name] + [a for a in args if not OUTPUT_FLAG.match(a)] if ok else None


def runs(cmd, cwd, resolve):
    """[(directory, run)] for each test or build run in `cmd` (heredoc bodies already blanked)."""
    cmd = QUOTED.sub(lambda m: re.sub(r"[\n;&|(){}]|\b(?:do|then|else)\b", "_", m.group(0)), cmd)
    out, base = [], cwd
    for segment in SEPARATOR.split(cmd):
        words = segment.split(None, 1)
        if words[:1] == ["cd"]:
            base = resolve(words[1].strip(), base) or base if len(words) > 1 else base
            continue
        run = _run(segment)
        if run:
            out.append((base, " ".join(run)))
    return out


def _seconds(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def last_durations(transcript, parse):
    """{(directory, run): seconds} of each run's last foreground call that ran nothing else of that kind."""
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
                            found = set(parse(inp["command"], entry.get("cwd") or ""))
                            if len(found) == 1:
                                started[block["id"]] = (found.pop(), _seconds(entry["timestamp"]))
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
    found = parse(cmd, cwd)
    if not found:
        return None
    limit = inp.get("timeout")
    if isinstance(limit, (int, float)) and limit >= TEN_MINUTES:
        for base, run in found:
            if re.search(r"(?:^|\s)playwright\b.*\stest\b", run):
                return base, run, "you give it a ten-minute limit"
    took = last_durations(transcript, parse)
    for base, run in found:
        if "$" not in run and took.get((base, run), 0) >= LONG:
            return base, run, f"it took {took[(base, run)]:.0f} s the last time in this session"
    return None

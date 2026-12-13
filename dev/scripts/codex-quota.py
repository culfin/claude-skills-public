#!/usr/bin/env python3
"""codex-quota.py — the Sol (Codex) weekly quota: may /dev build or review with Codex now? A run log, and a plan
for the rest of the week.

  codex-quota.py quota [--json] [--no-log] [--for build|review|primary]
  codex-quota.py record --repo <git common dir> --kind <build|task|review> --minutes M --exit N --result <text>
  codex-quota.py usage [--days 30] [--json]
  codex-quota.py burn-plan [--json] [--root <projects dir>]

Owner decisions 2026-12-09: the ChatGPT plan behind Codex is a flat rate, used before any Claude quota, with a
reserve for image generation, and its weekly quota must not expire unused. The reserve slides with the time left
to the weekly reset. Stages (`stage` in `--json`; the line says `stage <name>` and how many percent are left):
  normal  more than burn_hours (48) before the reset:
            free       weekly used below max_build (70): Codex builds (Implementer, Fix agent) and gives the second
                       opinion
            tight      max_build up to below max_review (85): no Codex builds, the gate's second opinion still runs
            exhausted  at or above max_review (the rest is the image reserve)
  burn    the last burn_hours (48) before the reset, down to final_hours:
            burn       below burn_max (95): Codex builds and reviews
            exhausted  at or above burn_max: the rest (5%) stays the image reserve until final_hours
  final   the last final_hours (12) before the reset:
            burn       below 100: Codex builds and reviews, nothing is kept back
In every stage: exhausted at 100, when Codex reported its limit (`rate_limit_reached_type`) or while a full shorter
window lasts: no Codex in /dev at all. unknown: no readable reading, never free (no builds); reviews still run, and
each writes a fresh reading. `cap` = the stage's ceiling (normal max_review, burn burn_max, final 100; never above
100), `left` = cap minus the weekly percent used (0 when exhausted): what Codex may still use before the reserve.
quota exits 0 for free and burn (building allowed), else 1. `--for build`: the same. `--for review`: 0 unless
exhausted. `--for primary` (Codex reviews first, owner 2026-12-13: Codex gives a gate review instead of Claude,
`gate.md`): 0 only when the reading's plan is in primary_plans (default `pro`) and a review may run; unknown → 1
(Claude reviews). `primary` in `--json`: the same answer as true/false.

burn-plan: what an OpenBot routine (twice a day) should do with the rest of the week. It never logs a reading,
messages anyone or starts anything; it only decides and lists. First word of the first line (`decision` in
`--json`):
  review  status burn, fewer than review_hours (4) to the reset and at least review_min_left (5) percent left:
          Codex reviews the week's merged changes read-only (wins over nudge)
  nudge   status burn, at least nudge_min_left (10) percent left and at least one candidate: ask the /dev projects
          to build
  none    otherwise (also unknown, exhausted, an estimated reading: 0% after a reset is a guess, or no candidate)
Decided on the unrounded values. The rest of the line: `status=`, `stage=`, `hours_left=` (to the reset, `?` if
unknown), `left=` (as above), `weekly=`, `estimated=`.
For nudge, one line per candidate, most open items first: `candidate <open phases> <path>`. Candidates are the
directories directly under the projects root (projects_root, default ~/Projekte; `--root` wins) that are a main
checkout (git-dir equals git-common-dir, so no worktree copies; a symlink to one is listed once), whose ROADMAP.md
in the working tree has phases not started (top-level `- [ ]` lines outside code fences; `[~]` and `[!]` are being
built already) and whose frontmatter does not set `defaults.builder` to anything but codex (e.g. `builder: claude`:
skipped). Of those, two kinds are listed as `skipped <reason> <path>` instead, after the candidates:
  skip-list  named in burn_skip: a directory name, or a path (with a `/`; `~` and paths relative to the projects
             root work); config a list (or one string), DEV_CODEX_BURN_SKIP separated by `:` (`;` on Windows),
             the variable wins when set and not empty
  paused     its STATE.md or ROADMAP.md has, outside code fences, a line starting with `pausiert seit`,
             `**pausiert`, `paused since` or `**paused` (any case; after `#`, `>`, list marks, `Status:` or `Projekt`),
             e.g. `**Paused** since 2026-12-01: <why>` in STATE.md. Prose such as "was paused since" is no marker.
             `/dev pause` pauses one phase session, not the project, and writes no such line.
No candidate left: `none` (nobody to ask; the skipped lines still say why). `skipped` is filled only when the quota
said nudge. `--json`: {decision, status, stage,
hours_left, left, weekly, estimated, resets_at, read_at, candidates: [{path, open}], skipped: [{path, reason}]}.
Exits 0.

Settings in $DEV_CODEX_CONFIG (default ${XDG_CONFIG_HOME:-~/.config}/dev/codex.json), each overridden by its
DEV_CODEX_<NAME in upper case>: max_build (DEV_CODEX_MAX_BUILD), max_review (DEV_CODEX_MAX_REVIEW), burn_hours
(DEV_CODEX_BURN_HOURS), burn_max (DEV_CODEX_BURN_MAX), final_hours (DEV_CODEX_FINAL_HOURS), nudge_min_left
(DEV_CODEX_NUDGE_MIN_LEFT), review_hours (DEV_CODEX_REVIEW_HOURS), review_min_left (DEV_CODEX_REVIEW_MIN_LEFT),
projects_root (DEV_CODEX_PROJECTS_ROOT), primary_plans (DEV_CODEX_PRIMARY_PLANS: a JSON list in the file, comma-separated in the
variable; default `pro`), burn_skip (DEV_CODEX_BURN_SKIP, above); an unreadable number keeps the
default.

Source: Codex writes `rate_limits` events into its session logs, `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-*.jsonl`
(and `archived_sessions/`; DEV_CODEX_SESSIONS points elsewhere), e.g. `{"primary": {"used_percent": 12.0,
"window_minutes": 10080, "resets_at": <epoch>}, "plan_type": ...}`. The newest event by its timestamp counts (limit
id `codex` or none; other ids are other meters). Of its windows the longest is the weekly one; a shorter one at 100
also means exhausted. A reading whose `resets_at` has passed: the window reset, so 0% used, `estimated`, next reset
one window later. No `codex` status command answers outside the interactive TUI (`/status`), and the CLI can hang
at start-up (`codex --version` hung for minutes on 2026-12-09): this script never starts Codex. codex-build.sh and
codex-review.sh run Codex without `--ephemeral` so every /dev run leaves a session log and so a fresh reading.

quota: one reading appended to `quota.jsonl` in the state dir (`--no-log` skips it).
record: after every Codex run (codex-build.sh, codex-task.sh, codex-review.sh), one JSON line in `usage.jsonl`:
`t`, `iso`, `repo`, `kind`, `minutes`, `exit`, `result` (done or the fallback line), `quota` (the reading after the
run: status, weekly, estimated, resets_at; or null). Never fails its caller (exit 0).
usage --days N: the last N days per kind (runs, minutes, results) and per UTC day (runs, minutes, peak weekly percent).
State dir: $DEV_CODEX_STATE, else ${XDG_STATE_HOME:-~/.local/state}/dev-codex (beside failures.jsonl).
"""
import argparse
import datetime
import glob
import json
import math
import os
import re
import subprocess
import sys
import time

DEFAULTS = {"max_build": 70.0, "max_review": 85.0, "burn_hours": 48.0, "burn_max": 95.0, "final_hours": 12.0,
            "nudge_min_left": 10.0, "review_hours": 4.0, "review_min_left": 5.0}
TEXT_DEFAULTS = {"projects_root": "~/Projekte"}
PRIMARY_PLANS = ("pro",)
NEWEST_FILES = 60
BUILD_OK = ("free", "burn")


def say(msg):
    print(msg, flush=True)


def config_data():
    path = os.environ.get("DEV_CODEX_CONFIG") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "dev", "codex.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def config():
    data = config_data()
    out = {}
    for name, default in DEFAULTS.items():
        val = default
        for raw in (data.get(name), os.environ.get(f"DEV_CODEX_{name.upper()}")):
            try:
                if raw is not None and math.isfinite(float(raw)):
                    val = float(raw)
            except (TypeError, ValueError):
                pass
        out[name] = val
    for name, default in TEXT_DEFAULTS.items():
        val = default
        for raw in (data.get(name), os.environ.get(f"DEV_CODEX_{name.upper()}")):
            if isinstance(raw, str) and raw.strip():
                val = raw.strip()
        out[name] = val
    plans = PRIMARY_PLANS
    raw = data.get("primary_plans")
    if isinstance(raw, list) and all(isinstance(x, str) for x in raw):
        plans = tuple(x.strip() for x in raw if x.strip())
    env = os.environ.get("DEV_CODEX_PRIMARY_PLANS")
    if env is not None:  # set but empty: an empty list, primary off
        plans = tuple(x.strip() for x in env.split(",") if x.strip())
    out["primary_plans"] = plans
    return out


def state_dir():
    return os.environ.get("DEV_CODEX_STATE") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "dev-codex")


def session_files():
    sessions = os.environ.get("DEV_CODEX_SESSIONS") or os.path.join(
        os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"), "sessions")
    files = glob.glob(os.path.join(sessions, "*", "*", "*", "rollout-*.jsonl"))
    files += glob.glob(os.path.join(os.path.dirname(sessions.rstrip("/")), "archived_sessions", "rollout-*.jsonl"))
    stamped = []
    for f in files:
        try:
            stamped.append((os.path.getmtime(f), f))
        except OSError:
            pass
    return [f for _, f in sorted(stamped, reverse=True)[:NEWEST_FILES]], sessions


def epoch(ts):
    try:
        return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def parse_reading(ev):
    """One session-log line → {t, used, window, resets_at, reached, plan, short_until} or None."""
    payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
    rl = payload.get("rate_limits") if isinstance(payload.get("rate_limits"), dict) else None
    t = epoch(ev.get("timestamp"))
    if not rl or t is None or rl.get("limit_id") not in (None, "codex"):
        return None
    wins = {}
    for name in ("primary", "secondary"):
        w = rl.get(name)
        if isinstance(w, dict) and isinstance(w.get("used_percent"), (int, float)):
            wins[name] = w
    if not wins:
        return None
    wk_name = max(wins, key=lambda n: wins[n].get("window_minutes") or 0)
    week = wins[wk_name]
    minutes = week.get("window_minutes") if isinstance(week.get("window_minutes"), (int, float)) else None
    if minutes is not None and minutes < 6 * 1440:
        return None                                     # only a short window: no weekly reading → unknown
    resets = week.get("resets_at")
    # A full short window (or Codex naming it as reached) blocks only until that window's own reset.
    blocks, reached = [], rl.get("rate_limit_reached_type")
    for name, w in wins.items():
        if name != wk_name and (w["used_percent"] >= 100 or reached == name):
            r = w.get("resets_at")
            blocks.append(r if isinstance(r, (int, float)) else float("inf"))
    return {"t": t, "used": float(week["used_percent"]), "window": minutes,
            "resets_at": resets if isinstance(resets, (int, float)) else None,
            "reached": bool(reached) and reached not in wins or reached == wk_name, "plan": rl.get("plan_type"),
            "short_until": max(blocks) if blocks else None}


def newest_reading():
    best = None
    files, where = session_files()
    for f in files:
        try:
            if best and os.path.getmtime(f) < best["t"]:
                break                                   # older files cannot hold a newer event
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"rate_limits"' not in line:
                        continue
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    r = parse_reading(ev) if isinstance(ev, dict) else None
                    if r and (best is None or r["t"] >= best["t"]):
                        best = r
        except OSError:
            continue
    return best, where


def classify(r, now, cfg):
    """The reading → {status, weekly, estimated, resets_at, hours_left, read_at, plan, stage, cap, left}."""
    if r is None:
        return {"status": "unknown"}
    used, resets, estimated = r["used"], r["resets_at"], False
    if resets is not None and now >= resets:
        estimated, used = True, 0.0
        if r["window"]:
            step = r["window"] * 60
            resets = resets + (math.floor((now - resets) / step) + 1) * step
        else:
            resets = None
    hours_left = (resets - now) / 3600 if resets is not None else None
    if hours_left is not None and hours_left <= cfg["final_hours"]:
        stage, cap = "final", 100.0
    elif hours_left is not None and hours_left <= cfg["burn_hours"]:
        stage, cap = "burn", min(100.0, cfg["burn_max"])
    else:
        stage, cap = "normal", min(100.0, cfg["max_review"])
    short = r.get("short_until")
    if used >= 100 or (not estimated and r["reached"]) or (short is not None and now < short) or used >= cap:
        status = "exhausted"
    elif stage != "normal":
        status = "burn"
    elif used >= cfg["max_build"]:
        status = "tight"
    else:
        status = "free"
    return {"status": status, "weekly": used, "estimated": estimated, "resets_at": resets,
            "hours_left": None if hours_left is None else round(hours_left, 1), "read_at": r["t"], "plan": r["plan"],
            "stage": stage, "cap": cap, "left": 0.0 if status == "exhausted" else round(max(0.0, cap - used), 1)}


def stamp(t):
    return "?" if t is None else datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime(
        "%Y-%m-%d %H:%M UTC")


def describe(s, cfg, where):
    if s["status"] == "unknown":
        return f"unknown (no Codex rate_limits reading in {where} or archived_sessions)"
    reviews = "reviews only" if s.get("primary") else "second opinion only"
    note = {"free": "", "tight": f"; at or above {cfg['max_build']:g}%: no Codex builds, {reviews}",
            "exhausted": "; at the ceiling or the limit: no Codex"
                         + ("" if s["stage"] == "final" else ", the rest is the image reserve"),
            "burn": "; reserve released" if s["stage"] == "final" else "; Codex builds and reviews"}[s["status"]]
    stage = {"normal": f"more than {cfg['burn_hours']:g} h to the reset: builds below {cfg['max_build']:g}%, "
                       f"reviews below {cfg['max_review']:g}%",
             "burn": f"last {cfg['burn_hours']:g} h before the reset: up to {cfg['burn_max']:g}%",
             "final": f"last {cfg['final_hours']:g} h before the reset: up to 100%"}[s["stage"]]
    est = " estimated (the window reset since the reading)" if s["estimated"] else ""
    left = "" if s["hours_left"] is None else f" in {s['hours_left']:g} h"
    return (f"{s['status']} weekly {s['weekly']:g}%{est}, stage {s['stage']} ({stage}): {s['left']:g}% left{note} "
            f"(read {stamp(s['read_at'])}, resets {stamp(s['resets_at'])}{left}; plan {s['plan']})")


def allowed(status, use, primary=False):
    if use == "primary":
        return primary
    return status != "exhausted" if use == "review" else status in BUILD_OK


def primary_ok(s, cfg):
    """Codex may give a gate review instead of Claude: a primary plan and a review allowed (never unknown)."""
    return s["status"] not in ("unknown", "exhausted") and s.get("plan") in cfg["primary_plans"]


def append_line(name, rec):
    try:
        os.makedirs(state_dir(), mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(state_dir(), name), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (json.dumps(rec) + "\n").encode())
        finally:
            os.close(fd)
    except OSError:
        pass


def current(now):
    cfg = config()
    r, where = newest_reading()
    return classify(r, now, cfg), cfg, where


def cmd_quota(a):
    now = a.now if a.now is not None else time.time()
    s, cfg, where = current(now)
    s["primary"] = primary_ok(s, cfg)
    if not a.no_log and s["status"] != "unknown":
        append_line("quota.jsonl", {"t": round(now, 3), **s})
    if a.json:
        print(json.dumps(s))
    else:
        say(describe(s, cfg, where) + ("; Codex reviews first" if s["primary"] else ""))
    return 0 if allowed(s["status"], a.use or "build", s["primary"]) else 1


def cmd_record(a):
    try:
        try:
            minutes = round(float(a.minutes), 2)
        except ValueError:
            minutes = None
        try:
            rc = int(a.exit)
        except ValueError:
            rc = None
        now = time.time()
        s, _, _ = current(now)
        q = None if s["status"] == "unknown" else {k: s[k] for k in ("status", "weekly", "estimated", "resets_at")}
        append_line("usage.jsonl", {
            "t": round(now, 3), "iso": datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"), "repo": a.repo, "kind": a.kind, "minutes": minutes, "exit": rc,
            "result": " ".join(a.result.split())[:200], "quota": q})
    except Exception:                    # never a failure for the caller
        pass
    return 0


def read_jsonl(name):
    try:
        with open(os.path.join(state_dir(), name), encoding="utf-8") as fh:
            rows = fh.read().splitlines()
    except OSError:
        return
    for row in rows:
        try:
            r = json.loads(row)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("t"), (int, float)):
            yield r


def day_of(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d")


def cmd_usage(a):
    cutoff = time.time() - a.days * 86400
    kinds, days = {}, {}

    def day(t):
        return days.setdefault(day_of(t), {"runs": 0, "minutes": 0.0, "peak_weekly": None})

    def peak(dd, q):
        if isinstance(q, dict) and isinstance(q.get("weekly"), (int, float)):
            dd["peak_weekly"] = max(dd["peak_weekly"] or 0, q["weekly"])

    for r in read_jsonl("usage.jsonl"):
        if r["t"] < cutoff:
            continue
        k = kinds.setdefault(str(r.get("kind")), {"runs": 0, "minutes": 0.0, "results": {}})
        dd = day(r["t"])
        mins = r.get("minutes") if isinstance(r.get("minutes"), (int, float)) else 0
        for d in (k, dd):
            d["runs"] += 1
            d["minutes"] = round(d["minutes"] + mins, 2)
        res = "done" if r.get("result") == "done" else "fallback"
        k["results"][res] = k["results"].get(res, 0) + 1
        peak(dd, r.get("quota"))
    for r in read_jsonl("quota.jsonl"):
        if r["t"] >= cutoff:
            peak(day(r["t"]), r)
    if a.json:
        print(json.dumps({"kinds": kinds, "days": dict(sorted(days.items()))}, indent=1))
    elif not kinds and not days:
        say(f"no runs in the last {a.days} days")
    else:
        for name, k in sorted(kinds.items()):
            res = ", ".join(f"{x} {n}" for x, n in sorted(k["results"].items()))
            say(f"{name}: {k['runs']} runs ({res}), {k['minutes']} min")
        for d, dd in sorted(days.items()):
            pk = "-" if dd["peak_weekly"] is None else f"{dd['peak_weekly']:g}%"
            say(f"{d}: {dd['runs']} runs, {dd['minutes']} min, week peak {pk}")
    return 0


OPEN_PHASE = re.compile(r"- \[ \] \S")                      # not started; criteria are indented
# a pause marker starts its line (after heading, quote or list marks, a `Status:` label or "Projekt"), so history in
# prose ("was paused since …"), "unpaused" and inline code are no marker
PAUSED = re.compile(r"^[\s#>*+-]*(?:(?:\*\*)?status:?(?:\*\*)?:?\s*)?(?:(?:projekt|project|repo)\s+(?:ist\s+|is\s+)?)?"
                    r"(?:\*\*(?:pausiert|paused)\b|(?:pausiert\s+seit|paused\s+since)\b)", re.I)


def roadmap_builder(text):
    """`defaults.builder` from the ROADMAP.md frontmatter, or None (same reading as build-chain.py)."""
    m = re.match(r"---\n(.*?)\n---\s*\n", text, re.S)
    inside = False
    for line in (m.group(1) if m else "").splitlines():
        if re.match(r"\S", line):
            inside = line.split("#")[0].strip() == "defaults:"
        elif inside:
            b = re.fullmatch(r"\s+builder:\s*([^#\s]*)\s*(#.*)?", line)
            if b:
                return b.group(1)
    return None


def open_phases(text):
    """Top-level `- [ ]` lines outside the frontmatter and code fences (`[~]`/`[!]` are already being built)."""
    m = re.match(r"---\n.*?\n---\s*\n", text, re.S)
    n, fence = 0, False
    for line in text[m.end() if m else 0:].splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        elif not fence and OPEN_PHASE.match(line):
            n += 1
    return n


def unfenced(text):
    """The lines outside code fences."""
    fence = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        elif not fence:
            yield line


def paused(d, roadmap):
    """True when STATE.md or ROADMAP.md marks the project as paused (a line outside code fences)."""
    texts = [roadmap]
    try:
        with open(os.path.join(d, "STATE.md"), encoding="utf-8", errors="replace") as fh:
            texts.append(fh.read())
    except OSError:
        pass
    return any(PAUSED.search(line) for t in texts for line in unfenced(t))


def skip_list():
    """burn_skip: DEV_CODEX_BURN_SKIP (os.pathsep-separated) when set and not empty, else the config's list."""
    raw = os.environ.get("DEV_CODEX_BURN_SKIP", "")
    if raw.strip():
        items = raw.split(os.pathsep)
    else:
        items = config_data().get("burn_skip") or []
        items = items.split(os.pathsep) if isinstance(items, str) else items if isinstance(items, list) else []
    return [x.strip() for x in items if isinstance(x, str) and x.strip()]


def skipped_by_list(path, names, skip, root):
    """An entry with a `/` (or the OS separator) is a path, `~` expanded, relative to the projects root; else a
    directory name (the entry's or its target's)."""
    for x in skip:
        if "/" in x or os.sep in x or (os.altsep and os.altsep in x):
            p = os.path.join(root, os.path.expanduser(x))           # an absolute path stays as it is
            try:
                if os.path.samefile(p, path):                       # case-insensitive file systems, symlinks
                    return True
            except OSError:
                pass
        elif x in names:
            return True
    return False


def main_checkout(d):
    """True when d is a git work tree whose git dir is the common one (not a linked worktree)."""
    try:
        r = subprocess.run(["git", "-C", d, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir",
                            "--git-common-dir"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    parts = r.stdout.splitlines()
    if r.returncode != 0 or len(parts) != 3:
        return False
    top, git_dir, common = (os.path.realpath(x) for x in parts)
    return top == os.path.realpath(d) and git_dir == common


def candidates(root):
    """([{path, open}], [{path, reason}]): the main checkouts directly under root with open ROADMAP.md phases, most
    open first, and those of them skipped by burn_skip or a pause line."""
    root = os.path.expanduser(root)
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return [], []
    out, skipped, seen, skip = [], [], set(), skip_list()
    for name in names:
        d = os.path.join(root, name)
        if os.path.realpath(d) in seen:
            continue
        try:
            with open(os.path.join(d, "ROADMAP.md"), encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        n = open_phases(text)
        b = roadmap_builder(text)
        if n and (b is None or b == "codex") and main_checkout(d):
            path = os.path.realpath(d)
            seen.add(path)
            listed = skipped_by_list(path, {name, os.path.basename(path)}, skip, root)
            reason = "skip-list" if listed else "paused" if paused(d, text) else None
            if reason:
                skipped.append({"path": path, "reason": reason})
            else:
                out.append({"path": path, "open": n})
    return sorted(out, key=lambda c: (-c["open"], c["path"])), skipped


def burn_decision(s, cfg, now):
    """On the unrounded values; never on an estimated reading (0% after a reset is a guess)."""
    if s["status"] != "burn" or s["estimated"] or s["resets_at"] is None:
        return "none"
    hours, left = (s["resets_at"] - now) / 3600, s["cap"] - s["weekly"]
    if hours < cfg["review_hours"] and left >= cfg["review_min_left"]:
        return "review"
    return "nudge" if left >= cfg["nudge_min_left"] else "none"


def cmd_burn_plan(a):
    now = a.now if a.now is not None else time.time()
    s, cfg, _ = current(now)
    decision = burn_decision(s, cfg, now)
    found, skipped = candidates(a.root or cfg["projects_root"]) if decision == "nudge" else ([], [])
    if decision == "nudge" and not found:
        decision = "none"                                           # nobody to ask
    plan = {"decision": decision, "status": s["status"], "stage": s.get("stage"), "hours_left": s.get("hours_left"),
            "left": s.get("left"), "weekly": s.get("weekly"), "estimated": s.get("estimated"),
            "resets_at": s.get("resets_at"), "read_at": s.get("read_at"), "candidates": found, "skipped": skipped}
    if a.json:
        print(json.dumps(plan))
        return 0

    def show(v):
        return "?" if v is None else str(v).lower() if isinstance(v, bool) else f"{v:g}" if isinstance(v, float) else str(v)
    say(" ".join([decision] + [f"{k}={show(plan[k])}" for k in ("status", "stage", "hours_left", "left", "weekly",
                                                                  "estimated")]))
    for c in plan["candidates"]:
        say(f"candidate {c['open']} {c['path']}")
    for c in plan["skipped"]:
        say(f"skipped {c['reason']} {c['path']}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("quota")
    q.add_argument("--json", action="store_true")
    q.add_argument("--no-log", action="store_true")
    q.add_argument("--for", dest="use", choices=("build", "review", "primary"))
    q.add_argument("--now", type=float, help=argparse.SUPPRESS)
    r = sub.add_parser("record")
    for name in ("--repo", "--kind", "--minutes", "--exit", "--result"):
        r.add_argument(name, required=True)
    b = sub.add_parser("burn-plan")
    b.add_argument("--json", action="store_true")
    b.add_argument("--root", help="the projects root (default: projects_root, ~/Projekte)")
    b.add_argument("--now", type=float, help=argparse.SUPPRESS)
    u = sub.add_parser("usage")
    u.add_argument("--days", type=int, default=30)
    u.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    return {"quota": cmd_quota, "record": cmd_record, "usage": cmd_usage, "burn-plan": cmd_burn_plan}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Read a self-hosted runner pool's capacity for merges and CI reruns."""
import argparse
import datetime
import json
import math
import os
import re
import subprocess
import time


MAX_AGE = 600


def load_config(path):
    """Return {} for an absent default config or None for an unusable config."""
    explicit = path or os.environ.get("DEV_CI_CONFIG")
    path = explicit or os.path.expanduser("~/.config/dev/ci.json")
    if not os.path.exists(path):
        return None if explicit else {}
    try:
        with open(path) as config:
            cfg = json.load(config)
    except (OSError, ValueError):
        return None
    if not isinstance(cfg, dict):
        return None
    keys = ("queueVar", "runnerPrefix", "instancesVar")
    if "pressureVar" in cfg:
        keys += ("pressureVar",)
    if all(isinstance(cfg.get(key), str) and cfg[key] for key in keys):
        return cfg
    return None


def repo_slug(repo):
    """Derive owner/name from a checkout's origin URL."""
    u = subprocess.run(["git", "-C", repo, "remote", "get-url", "origin"], capture_output=True, text=True)
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", u.stdout.strip()) if not u.returncode else None
    return f"{m.group(1)}/{m.group(2)}" if m else None


def json_object(body):
    try:
        obj = json.loads(body)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def variable(org, name, fetch):
    return fetch(f"orgs/{org}/actions/variables/{name}")


def timed_variable(org, name, parse, fetch):
    """Return the parsed variable and its age in seconds, or None."""
    obj = variable(org, name, fetch)
    if obj is None:
        return None
    try:
        at = datetime.datetime.strptime(obj["updated_at"], "%Y-%m-%dT%H:%M:%SZ")
        at = at.replace(tzinfo=datetime.timezone.utc)
        age = (datetime.datetime.now(datetime.timezone.utc) - at).total_seconds()
        return parse(obj["value"]), age
    except (ValueError, KeyError, TypeError, OverflowError):
        return None


def runner_counts(org, cfg, fetch, pages, *, require_online=False):
    """Return pool size and busy online runner count, or None for a broken read.

    The fetch callback returns a JSON object and pages returns (items, total_count).
    Both return None on a failed read.
    """
    obj = variable(org, cfg["instancesVar"], fetch)
    got = pages(f"orgs/{org}/actions/runners", "runners")
    runners = got[0] if got else None
    pool = re.compile(re.escape(cfg["runnerPrefix"]) + r"[0-9]")
    try:
        if obj is None or not isinstance(runners, list):
            return None
        instances = int(obj["value"])
        matched = [runner for runner in runners if pool.match(runner["name"])]
    except (ValueError, KeyError, TypeError, OverflowError):
        return None
    if not matched:
        return None
    online = [runner for runner in matched if runner.get("status") == "online"]
    if require_online and not online:
        return None
    busy = sum(1 for runner in online if runner.get("busy"))
    return instances, busy


def merge(org, cfg, fetch, pages):
    """Return (free, detail), where free is None for an unreadable pool."""
    queue = timed_variable(org, cfg["queueVar"], int, fetch)
    if queue is not None and queue[1] <= MAX_AGE:
        jobs = queue[0]
        return jobs == 0, f"{jobs} job(s) waiting for a runner ({cfg['queueVar']})"
    counts = runner_counts(org, cfg, fetch, pages)
    if counts is None:
        return None, f"{cfg['instancesVar']} or runner list unreadable"
    instances, busy = counts
    limit = instances * 3 // 4
    free = busy <= limit
    comparison = "<=" if free else ">"
    return free, f"busy {busy} {comparison} limit {limit} ({cfg['queueVar']} stale or missing)"


def rerun(org, cfg, fetch, pages):
    """Return (free, detail), applying the pressure limit when configured."""
    counts = runner_counts(org, cfg, fetch, pages, require_online=True)
    if counts is None:
        return None, f"{cfg['instancesVar']} or runner list unreadable"
    instances, busy = counts
    reading = f"busy {busy} of {instances}"
    if "pressureVar" not in cfg:
        return busy * 2 < instances, f"{reading} (requires less than half busy)"
    pressure = timed_variable(org, cfg["pressureVar"], float, fetch)
    if pressure is None or not 0 <= pressure[0] <= 1 or pressure[1] > MAX_AGE:
        return None, f"pressure unreadable or stale ({cfg['pressureVar']}), {reading}"
    value = pressure[0]
    comparison = "<" if value < 0.5 else ">="
    if busy * 2 > instances:
        reading += " (more than half busy)"
    return value < 0.5 and busy * 2 <= instances, f"pressure {value} {comparison} 0.5, {reading}"


def gh_json(path):
    """Fetch one API response, using the current DEV_CI_GH_TIMEOUT in seconds."""
    try:
        timeout = seconds(os.environ.get("DEV_CI_GH_TIMEOUT", "60"))
        result = subprocess.run([os.environ.get("DEV_GH_BIN", "gh"), "api", path], capture_output=True, text=True,
                                timeout=timeout)
    except (OSError, ValueError, argparse.ArgumentTypeError, subprocess.TimeoutExpired):
        return None
    return None if result.returncode else json_object(result.stdout)


def gh_pages(path, key):
    items, total = [], None
    for page in range(1, 51):
        obj = gh_json(f"{path}?per_page=100&page={page}")
        data = obj.get(key) if obj is not None else None
        if not isinstance(data, list):
            return None
        items.extend(data)
        total = obj.get("total_count", total)
        if len(data) < 100:
            return items, total
    return None


def seconds(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("expected a finite nonnegative number")
    return number


def describe(reading):
    free, detail = reading
    status = {True: "free", False: "not free", None: "unreadable"}[free]
    return f"{status}: {detail}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rule", choices=("rerun", "merge"))
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--repo")
    target.add_argument("--org")
    parser.add_argument("--ci-config")
    parser.add_argument("--gap", type=seconds, default=30, help="seconds between the two readings (default: 30)")
    parser.add_argument("--wait-min", type=seconds, default=0,
                        help="minutes to wait after the first pair reports a busy pool (default: 0)")
    parser.add_argument("--poll", type=seconds, default=60, help="seconds before retrying a busy pair (default: 60)")
    args = parser.parse_args(argv)
    cfg = load_config(args.ci_config)
    if cfg is None:
        parser.error("capacity config missing, unreadable or incomplete")
    if not cfg:
        print("no pool: GitHub-hosted runners")
        return 0
    org = args.org
    if args.repo is not None:
        slug = repo_slug(args.repo)
        if not slug:
            parser.error("cannot derive owner/repo from the origin URL")
        org = slug.split("/")[0]
    if not org:
        parser.error("expected an organization name")

    check = rerun if args.rule == "rerun" else merge
    deadline = None
    while True:
        first = check(org, cfg, gh_json, gh_pages)
        print(f"read 1: {describe(first)}", flush=True)
        time.sleep(args.gap)
        second = check(org, cfg, gh_json, gh_pages)
        print(f"read 2: {describe(second)}", flush=True)
        if second[0] is None or first[0] is None:
            print(describe(second if second[0] is None else first))
            return 7
        if first[0] and second[0]:
            print(describe(second))
            return 0

        if deadline is None:
            deadline = time.monotonic() + args.wait_min * 60
        remaining = deadline - time.monotonic()
        if remaining <= args.poll + args.gap:
            if remaining > 0:
                time.sleep(remaining)
            print(describe(first if second[0] else second))
            return 5
        time.sleep(args.poll)


if __name__ == "__main__":
    raise SystemExit(main())

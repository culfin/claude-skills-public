#!/usr/bin/env bash
# xcrun-seed.sh <home> — keeps the per-user seed of xcrun's lookup cache and prints its path.
#
# codex-review.sh and codex-build.sh copy the seed into Codex's scratch dir (macOS only; elsewhere
# this prints nothing). Seed: ${XDG_CACHE_HOME:-<home>/.cache}/dev-codex/xcrun-db. Missing, empty or
# older than a day: built anew in a private temp dir next to it and renamed onto it, so a review or
# build running at the same time copies the old or the new seed, never one half built. In place
# would not do: xcrun rewrites a cache only for a new entry, so a complete old seed never got a
# new mtime. A seed is published only when each of the three lookups ended in time and left its entry
# (a shim can exit 0 without writing the cache). Prints nothing when no seed can be made; always exit 0.
# DEV_XCRUN_SHIMS (default /usr/bin) and DEV_XCRUN_TIMEOUT_SEC (default 20, per lookup) are for tests.
main() {
set -u

[[ $# -eq 1 && -x /usr/bin/xcrun && "$(uname)" == Darwin ]] || exit 0
dir="${XDG_CACHE_HOME:-$1/.cache}/dev-codex"
seed="$dir/xcrun-db"
if [[ ! -f "$seed" || ! -s "$seed" || -n "$(find "$seed" -mtime +0 2>/dev/null)" ]]; then
    tmp=
    trap '[[ -z "$tmp" ]] || rm -rf -- "$tmp"' EXIT
    trap 'exit 0' HUP INT TERM
    # Temp dirs a killed run left behind (SIGKILL skips the trap).
    find "$dir" -maxdepth 1 -type d -name 'xcrun-??????' -mtime +0 -exec rm -rf {} + 2>/dev/null
    # Let mktemp report the directory to the cleanup trap even on a group signal.
    if mkdir -p -m 700 -- "$dir" 2>/dev/null &&
       tmp=$(trap '' HUP INT TERM; exec mktemp -d "$dir/xcrun-XXXXXX" 2>/dev/null); then
        # A new file gets a fresh mtime and the rename publishes all entries together.
        # Published only when every lookup worked: else the old seed stays, or there is none.
        ok=1 shims=${DEV_XCRUN_SHIMS:-/usr/bin}
        for tool in git python3 make; do
            # Bounded: a hanging shim (an install prompt) must not stall the review or the build.
            xcrun_db="$tmp/xcrun-db" perl -e 'alarm shift; exec @ARGV or exit 127' \
                "${DEV_XCRUN_TIMEOUT_SEC:-20}" "$shims/$tool" --version </dev/null >/dev/null 2>&1 || ok=
        done
        for tool in git python3 make; do     # in the final file: a later write may have dropped one
            grep -aqE "/usr/bin/$tool([^[:alnum:]_.-]|\$)" "$tmp/xcrun-db" 2>/dev/null || ok=
        done
        if [[ -n "$ok" && -s "$tmp/xcrun-db" && ! -d "$seed" ]]; then
            mv -f -- "$tmp/xcrun-db" "$seed" 2>/dev/null
        fi
    fi
fi
[[ -f "$seed" && -s "$seed" ]] && printf '%s\n' "$seed"
exit 0
}
main "$@"; exit $?

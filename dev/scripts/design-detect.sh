#!/usr/bin/env bash
# Run impeccable's deterministic design detector over local files and running local pages (read-only).
#
#   dev/scripts/design-detect.sh [--json] [--scope type,layout] [--viewport WxH] <file-or-dir|http-address>...
#
# Source files get only the pattern rules; small text, contrast and layout rules need the rendered page.
# A page is loaded in the installed headless browser at 1280x800 and 390x844 (or only --viewport).
# Only addresses of this machine (loopback or its own host name), redirects included; the browser has no
# session, so a page behind a login shows up as "note: <address> led to <address>".
# With --json each scan prints its own document.
# Runs ONLY a locally built engine: $IMPECCABLE_BIN, default $DEV_DESIGN_DIR/bin/impeccable-engine
# (built by dev/scripts/design-build-detector.sh). Never downloads, never installs, never hooks.
# The engine prints human-readable findings on stderr (JSON on stdout with --json); this
# wrapper puts both on stdout. It respects the project's .impeccable/config*.json ignores.
#
# Exit: 0 scan completed (findings or none; read the output). A page that could not be scanned next to
#         files that were: "note: page not scanned: <address> (<reason>)".
#       3 first line "skipped: <reason>" — engine missing, nothing to scan, or the scan failed.
#         A skip is never a pass.
# Paths that do not exist (deleted/renamed files) are dropped with "note: <N> missing path(s) ignored".
# If the engine was built from an older checkout commit, a "note: engine built from <old>,
# checkout at <new>" line precedes the findings and the scan still runs. On exit 3 the
# "skipped:" line is always first; notes follow it.
main() {
set -uo pipefail
export IMPECCABLE_NO_TELEMETRY=1 DO_NOT_TRACK=1 IMPECCABLE_OFFLINE=1

dir="${DEV_DESIGN_DIR:-$HOME/.claude/dev-design}"
engine="${IMPECCABLE_BIN:-$dir/bin/impeccable-engine}"

if [ ! -x "$engine" ]; then
  echo "skipped: engine not built (run dev/scripts/design-build-detector.sh)"; exit 3
fi

# Exit 0 when the address is http(s) on this machine: an address we can bind to is ours.
is_local() {
  python3 - "$1" <<'PY' 2>/dev/null
import socket, sys
from urllib.parse import urlsplit
u = urlsplit(sys.argv[1])
if u.scheme not in ("http", "https") or not u.hostname:
    sys.exit(1)
infos = socket.getaddrinfo(u.hostname, None, type=socket.SOCK_STREAM)
for family, kind, _, _, addr in infos:
    with socket.socket(family, kind) as s:
        s.bind((addr[0], 0) + tuple(addr[2:]))   # OSError (exit 1) when it is not an address of this machine
sys.exit(0 if infos else 1)
PY
}

# Follow redirects by hand so that no foreign host is ever contacted. Sets $page or $why.
resolve_page() {
  page="$1"; why=""
  local hop code next
  for hop in 1 2 3 4 5 6; do
    is_local "$page" || { why="not an address of this machine: $page"; return 1; }
    read -r code next < <(curl -gsk -o /dev/null -m 20 -w '%{http_code} %{redirect_url}\n' -- "$page")
    case "$code" in
      2??) return 0 ;;
      3??) [ -n "$next" ] || { why="HTTP $code"; return 1; }; page="$next" ;;
      000|"") why="no answer"; return 1 ;;
      *) why="HTTP $code"; return 1 ;;
    esac
  done
  why="too many redirects"; return 1
}

opts=(); files=(); urls=(); viewports=()
while [ $# -gt 0 ]; do
  case "$1" in
    *://*) urls+=("$1") ;;
    --viewport) viewports=("${2:-}"); shift ;;
    --scope) opts+=("$1" "${2:-}"); shift ;;
    --*) opts+=("$1") ;;
    *) files+=("$1") ;;
  esac
  shift
done
# Deleted or renamed files in a changed-files list are not scan failures: drop them, say so.
existing=(); missing=0
for f in ${files[@]+"${files[@]}"}; do
  if [ -e "$f" ]; then existing+=("$f"); else missing=$((missing + 1)); fi
done
pages=(); refused=""; led=""
for u in ${urls[@]+"${urls[@]}"}; do
  if resolve_page "$u"; then
    pages+=("$page"); [ "$page" = "$u" ] || led+="note: $u led to $page"$'\n'
  else refused+="note: page not scanned: $u ($why)"$'\n'; fi
done
if [ "${#existing[@]}" = 0 ] && [ "${#pages[@]}" = 0 ]; then
  if [ -n "$refused" ]; then echo "skipped: ${refused#note: }" | head -1; else echo "skipped: no files to scan"; fi
  exit 3
fi

# Notes are buffered: on every exit-3 path the "skipped:" line must come first.
notes=""
stamp="$engine.commit"
if [ -f "$stamp" ] && git -C "$dir/impeccable" rev-parse --git-dir >/dev/null 2>&1; then
  built=$(tr -d '[:space:]' < "$stamp"); head=$(git -C "$dir/impeccable" rev-parse HEAD)
  [ "$built" = "$head" ] || notes+="note: engine built from $built, checkout at $head"$'\n'
fi
[ "$missing" = 0 ] || notes+="note: $missing missing path(s) ignored"$'\n'

notes="$refused$notes$led"

out=""
# scan <args>... : append the engine's output; a failed scan ends the run as a skip
scan() {
  local o rc
  o=$("$engine" detect ${opts[@]+"${opts[@]}"} "$@" 2>&1); rc=$?
  case "$rc" in
    0|2) out+="$o"$'\n' ;;
    *) echo "skipped: detector failed (exit $rc)"; printf '%s' "$notes"; printf '%s\n' "$o" | head -20; exit 3 ;;
  esac
}
[ "${#existing[@]}" = 0 ] || scan "${existing[@]}"
[ "${#viewports[@]}" -gt 0 ] || viewports=(1280x800 390x844)
for p in ${pages[@]+"${pages[@]}"}; do
  for v in "${viewports[@]}"; do
    out+="== $p at $v"$'\n'
    scan --viewport "$v" "$p"
  done
done
printf '%s' "$notes"; printf '%s' "$out"; exit 0
}
main "$@"; exit $?

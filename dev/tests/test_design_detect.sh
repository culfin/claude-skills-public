#!/usr/bin/env bash
# Tests for dev/scripts/design-detect.sh and dev/scripts/design-build-detector.sh.
# Uses fake engines and a throwaway git checkout; never builds or downloads anything.
main() {
set -u
unset IMPECCABLE_BIN   # an override in the caller's env would bypass the fake engines
cd "$(dirname "$0")/../.."
fail=0
check() { if [ "$1" = ok ]; then :; else echo "FAIL $2"; fail=1; fi; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

# 1. No engine, no vendor dir, minimal PATH -> exit 3 + "skipped:"
out=$(PATH=/usr/bin:/bin DEV_DESIGN_DIR=/nonexistent bash dev/scripts/design-detect.sh x.tsx); rc=$?
[ "$rc" = 3 ] && echo "$out" | grep -q '^skipped:' && check ok 1 || check no "1 rc=$rc out=$out"
echo "$out" | grep -q 'design-build-detector.sh' && check ok 1b || check no "1b hint missing: $out"

# Fake vendor dir: a git checkout and a fake engine that echoes its args and env.
d="$tmp/dd"; mkdir -p "$d/impeccable" "$d/bin"
touch "$d/impeccable/Cargo.toml"; git -C "$d/impeccable" init -q && git -C "$d/impeccable" -c user.email=t@t -c user.name=t commit -q --allow-empty -m init
head=$(git -C "$d/impeccable" rev-parse HEAD)
cat > "$d/bin/impeccable-engine" <<'EOF'
#!/bin/sh
echo "args:$* tele:$IMPECCABLE_NO_TELEMETRY dnt:$DO_NOT_TRACK off:${IMPECCABLE_OFFLINE:-}"
exit "${FAKE_RC:-2}"
EOF
chmod +x "$d/bin/impeccable-engine"
w="$tmp/w"; mkdir -p "$w"; touch "$w/a.tsx" "$w/b.css"

# 2. Findings (engine exit 2) -> exit 0, findings on stdout, telemetry off, detect verb used
echo "$head" > "$d/bin/impeccable-engine.commit"
out=$(DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh "$w/a.tsx" "$w/b.css"); rc=$?
[ "$rc" = 0 ] && echo "$out" | grep -q '^args:detect .*a.tsx .*b.css tele:1 dnt:1 off:1' && check ok 2 || check no "2 rc=$rc out=$out"
echo "$out" | grep -q '^note:' && check no "2b unexpected note: $out" || check ok 2b

# 3. Clean scan (engine exit 0) -> exit 0
out=$(FAKE_RC=0 DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh "$w/a.tsx"); rc=$?
[ "$rc" = 0 ] && check ok 3 || check no "3 rc=$rc out=$out"

# 4. Engine failure (exit 1) -> exit 3 + skipped
out=$(FAKE_RC=1 DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh "$w/a.tsx"); rc=$?
[ "$rc" = 3 ] && echo "$out" | grep -q '^skipped:' && check ok 4 || check no "4 rc=$rc out=$out"

# 5. Stale engine -> still runs, first line is the note
echo 0000000 > "$d/bin/impeccable-engine.commit"
out=$(DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh "$w/a.tsx"); rc=$?
[ "$rc" = 0 ] && echo "$out" | head -1 | grep -q "^note: engine built from 0000000, checkout at $head" && check ok 5 || check no "5 rc=$rc out=$out"

# 5b. Stale engine AND scan failure -> "skipped:" is still the first line, note follows
out=$(FAKE_RC=1 DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh "$w/a.tsx"); rc=$?
[ "$rc" = 3 ] && echo "$out" | head -1 | grep -q '^skipped:' && echo "$out" | grep -q '^note: engine built from' && check ok 5b || check no "5b rc=$rc out=$out"

# 5c. One existing and one missing (deleted) file -> scans the existing one, notes the missing one
echo "$head" > "$d/bin/impeccable-engine.commit"
out=$(DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh "$w/a.tsx" "$w/deleted.tsx"); rc=$?
[ "$rc" = 0 ] && echo "$out" | grep -q '^note: 1 missing path(s) ignored' && echo "$out" | grep -q '^args:detect .*a.tsx tele' \
  && ! echo "$out" | grep -q 'deleted.tsx' && check ok 5c || check no "5c rc=$rc out=$out"

# 5d. Only missing files -> exit 3 + skipped
out=$(DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh "$w/gone.tsx"); rc=$?
[ "$rc" = 3 ] && echo "$out" | head -1 | grep -q '^skipped: no files to scan' && check ok 5d || check no "5d rc=$rc out=$out"

# 6. No files -> exit 3 + skipped
out=$(DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh); rc=$?
[ "$rc" = 3 ] && echo "$out" | grep -q '^skipped:' && check ok 6 || check no "6 rc=$rc out=$out"

# 7. Build script: no checkout -> exit 3 + skipped
out=$(DEV_DESIGN_DIR=/nonexistent bash dev/scripts/design-build-detector.sh); rc=$?
[ "$rc" = 3 ] && echo "$out" | grep -q '^skipped:' && check ok 7 || check no "7 rc=$rc out=$out"

# 8. Build script: no cargo -> exit 3 + skipped
echo 0000000 > "$d/bin/impeccable-engine.commit"
out=$(PATH=/usr/bin:/bin DEV_DESIGN_DIR="$d" bash dev/scripts/design-build-detector.sh); rc=$?
[ "$rc" = 3 ] && echo "$out" | grep -q '^skipped:.*cargo' && check ok 8 || check no "8 rc=$rc out=$out"

# 9. Build script: up to date -> exit 0 without calling cargo (fake cargo would fail)
echo "$head" > "$d/bin/impeccable-engine.commit"
mkdir -p "$tmp/fakebin"; printf '#!/bin/sh\necho cargo-called; exit 1\n' > "$tmp/fakebin/cargo"; chmod +x "$tmp/fakebin/cargo"
out=$(PATH="$tmp/fakebin:/usr/bin:/bin" DEV_DESIGN_DIR="$d" bash dev/scripts/design-build-detector.sh); rc=$?
[ "$rc" = 0 ] && ! echo "$out" | grep -q cargo-called && check ok 9 || check no "9 rc=$rc out=$out"

# 10. Build script: stale -> calls cargo; a cargo failure is non-zero (not 0, not 3)
echo 0000000 > "$d/bin/impeccable-engine.commit"
out=$(PATH="$tmp/fakebin:/usr/bin:/bin" DEV_DESIGN_DIR="$d" bash dev/scripts/design-build-detector.sh 2>&1); rc=$?
[ "$rc" != 0 ] && [ "$rc" != 3 ] && echo "$out" | grep -q cargo-called && check ok 10 || check no "10 rc=$rc out=$out"

# 11. Neither script may call the downloading launcher, the npm shim, install or hooks
if grep -nE 'npx|cli/bin/cli\.js|scripts/impeccable|\b(install|hooks)\b' dev/scripts/design-detect.sh dev/scripts/design-build-detector.sh | grep -v '^\S*:[0-9]*:\s*#'; then
  check no "11 forbidden invocation"; else check ok 11; fi

# 12. Both scripts keep impeccable off the network (O7): telemetry opt-out alone no longer skips
#     the roll request and the update check, IMPECCABLE_OFFLINE does
for f in dev/scripts/design-detect.sh dev/scripts/design-build-detector.sh; do
  grep -qE '^export .*IMPECCABLE_NO_TELEMETRY=1 DO_NOT_TRACK=1 IMPECCABLE_OFFLINE=1' "$f" && check ok "12 $f" || check no "12 $f: IMPECCABLE_OFFLINE=1 not exported"
done

# 13. DEV_DESIGN_DIR empty or unset -> the default under $HOME (an OpenBot task had it empty: /emil/...)
h="$tmp/h"; mkdir -p "$h/.claude"; ln -s "$d" "$h/.claude/dev-design"
echo "$head" > "$d/bin/impeccable-engine.commit"
out=$(HOME="$h" DEV_DESIGN_DIR= bash dev/scripts/design-detect.sh "$w/a.tsx"); rc=$?
[ "$rc" = 0 ] && echo "$out" | grep -q '^args:detect' && check ok 13 || check no "13 rc=$rc out=$out"
out=$(env -u DEV_DESIGN_DIR HOME="$h" bash dev/scripts/design-detect.sh "$w/a.tsx"); rc=$?
[ "$rc" = 0 ] && echo "$out" | grep -q '^args:detect' && check ok 13b || check no "13b rc=$rc out=$out"
out=$(HOME="$h" DEV_DESIGN_DIR= PATH="$tmp/fakebin:/usr/bin:/bin" bash dev/scripts/design-build-detector.sh); rc=$?
[ "$rc" = 0 ] && ! echo "$out" | grep -q cargo-called && check ok 13c || check no "13c rc=$rc out=$out"

# 14. Running pages: local addresses only, desktop and phone width; a page that does not answer is a skip
mkdir -p "$tmp/site"; echo '<p>hi</p>' > "$tmp/site/index.html"
python3 - "$tmp/site" "$tmp/port" <<'PY' &
import functools, http.server, sys
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        to = {"/in": "/index.html", "/out": "https://example.com/login"}.get(self.path)
        if not to: return super().do_GET()
        self.send_response(302); self.send_header("Location", to); self.end_headers()
s = http.server.HTTPServer(("127.0.0.1", 0), functools.partial(H, directory=sys.argv[1]))
open(sys.argv[2], "w").write(str(s.server_port)); s.serve_forever()
PY
web=$!; trap 'kill "$web"; wait "$web" 2>/dev/null; rm -rf "$tmp"' EXIT
for _ in $(seq 50); do [ -s "$tmp/port" ] && break; sleep 0.1; done
u="http://127.0.0.1:$(cat "$tmp/port")"
run() { out=$(DEV_DESIGN_DIR="$d" bash dev/scripts/design-detect.sh "$@"); rc=$?; }
run "$u/"
[ "$rc" = 0 ] && echo "$out" | grep -q "^args:detect --viewport 1280x800 $u/ tele:1 dnt:1 off:1" \
  && echo "$out" | grep -q "^args:detect --viewport 390x844 $u/ " && check ok 14 || check no "14 rc=$rc out=$out"
run --viewport 800x600 "$u/"
[ "$rc" = 0 ] && [ "$(echo "$out" | grep -c '^args:')" = 1 ] && echo "$out" | grep -q 'viewport 800x600' && check ok 14b || check no "14b rc=$rc out=$out"
run "$w/a.tsx" "$u/"
[ "$rc" = 0 ] && [ "$(echo "$out" | grep -c '^args:')" = 3 ] && echo "$out" | grep -q '^args:detect .*a.tsx tele' && check ok 14c || check no "14c files and page: rc=$rc out=$out"
run "$u/in"
[ "$rc" = 0 ] && echo "$out" | grep -q "^note: $u/in led to $u/index.html" && check ok 14d || check no "14d rc=$rc out=$out"
# never a foreign address: directly, by redirect, or disguised
for bad in https://example.com/ http://localhost.evil.invalid/ "http://localhost@example.com/" ftp://localhost/x file:///etc/hosts "$u/out"; do
  run "$bad"
  [ "$rc" = 3 ] && echo "$out" | head -1 | grep -q '^skipped:' && ! echo "$out" | grep -q '^args:' && check ok "14e $bad" || check no "14e $bad rc=$rc out=$out"
done
run "$u/missing"
[ "$rc" = 3 ] && echo "$out" | head -1 | grep -q '^skipped:.*404' && check ok 14f || check no "14f rc=$rc out=$out"
# the files are still scanned when the page is not; the missing page is named, not silent
run "$w/a.tsx" "$u/missing"
[ "$rc" = 0 ] && echo "$out" | head -1 | grep -q '^note: page not scanned:' && echo "$out" | grep -q '^args:detect .*a.tsx' && check ok 14g || check no "14g rc=$rc out=$out"

[ "$fail" = 0 ] && echo PASS || exit 1
}
main "$@"; exit $?

#!/bin/bash
# 2.1.2 (review 2, M3): tests/ci.sh reports a skip as a skip, not a pass. Its counters, skipped() and
# test loop run here on a stand-in tests/ directory.
set -u; R=$(cd "$(dirname "$0")/.." && pwd); C=$R/tests/ci.sh; fail=0
ok(){ echo "OK   $1"; }; bad(){ echo "FAIL $1"; fail=1; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
{ echo 'fail=0; LIVE_ONLY="test_live.sh"'
  awk '/^REQUIRE_NO_SKIP=/{p=1} p{print} p&&/fi; }$/{exit}' "$C"
  awk '/^step "tests"$/{p=1; next} p&&/^echo; \[ \$fail = 0 \]/{exit} p{print}' "$C"
  echo 'exit $fail'; } > "$T/loop.sh"
grep -q 'n_part' "$T/loop.sh" && grep -q 'skipped()' "$T/loop.sh" && ok "ci.sh test loop extracted" || bad "ci.sh: no skip handling found"
mkdir -p "$T/tests"
printf 'echo "OK   a"\n' > "$T/tests/test_full.sh"
printf 'echo "SKIP tool missing"; exit 77\n' > "$T/tests/test_s77.sh"
printf 'echo "SKIP tool missing"; exit 0\n' > "$T/tests/test_s0.sh"
printf 'echo "OK   a"; echo "SKIP part b"\n' > "$T/tests/test_part.sh"
printf 'exit 0\n' > "$T/tests/test_live.sh"
printf 'print("OK   p")\n' > "$T/tests/test_py.py"
run(){ (cd "$T" && env "$@" bash "$T/loop.sh") > "$T/out" 2>&1; }
run REQUIRE_NO_SKIP=0; rc=$?
[ $rc = 0 ] && ok "default: skips don't fail the run" || bad "default run failed: $(cat "$T/out")"
grep -qx 'OK   test_full.sh' "$T/out" && ok "a full run is OK" || bad "full: $(cat "$T/out")"
grep -q '^SKIP test_s77.sh (tool missing)' "$T/out" && ok "exit 77 is reported as SKIP" || bad "exit 77: $(cat "$T/out")"
grep -q '^SKIP test_s0.sh' "$T/out" && ok "exit 0 with only SKIP lines is reported as SKIP, not OK" || bad "only-SKIP: $(cat "$T/out")"
grep -qx 'OK   test_part.sh (1 checks skipped)' "$T/out" && ok "a partial skip is marked on its OK line" || bad "partial: $(cat "$T/out")"
grep -q '^SKIP test_live.sh (needs a live session)' "$T/out" && ok "live-only tests are SKIP" || bad "live: $(cat "$T/out")"
grep -qx 'tests: 2 ran fully, 1 ran with checks skipped, 3 skipped, 0 failed' "$T/out" && ok "the summary counts each kind" || bad "summary: $(grep '^tests:' "$T/out")"
run REQUIRE_NO_SKIP=1 && bad "REQUIRE_NO_SKIP=1 passed with skips" || { [ "$(grep -c '(REQUIRE_NO_SKIP=1)' "$T/out")" = 4 ] && ok "REQUIRE_NO_SKIP=1 fails each skip" || bad "REQUIRE_NO_SKIP: $(cat "$T/out")"; }
run PRESTIUM_MUST_RUN=test_full.sh && ok "PRESTIUM_MUST_RUN: a test that ran fully passes" || bad "must-run full: $(cat "$T/out")"
run PRESTIUM_MUST_RUN="test_part.sh" && bad "PRESTIUM_MUST_RUN passed a partial skip" || { grep -q 'FAIL test_part.sh: 1 checks skipped (in PRESTIUM_MUST_RUN)' "$T/out" && ok "PRESTIUM_MUST_RUN fails a partial skip" || bad "must-run partial: $(cat "$T/out")"; }
run PRESTIUM_MUST_RUN="test_nope.sh" && bad "PRESTIUM_MUST_RUN passed a missing test" || ok "PRESTIUM_MUST_RUN fails a test that doesn't exist"
exit $fail

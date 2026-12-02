#!/bin/bash
# Prestium 2.1 (security audit): every check in one script, run by hand on Debian 13 with the
# needed packages installed (no hosted CI):
#   1. shellcheck (errors) on every shell script in the tree
#   2. every Prestium AppArmor profile compiles (apparmor_parser -Q -K)
#   3. no private keys or tokens committed
#   4. systemd-analyze security scores for the hardened services (printed, not gated)
#   5. the test suite, except the tests that need a real Wayland session, bwrap and sudo
#      (test_wayland_broker.sh, test_wayland_session.sh, test_browser_sandbox.sh,
#      test_onion_grater_identity.py, test_onion_grater_peer_uid.py): those run on a Prestium build
#      machine or the live system.
# 2.1.2 (review 2, M3): skips are reported apart from passes. A test that skips itself exits 77
# (or exits 0 having printed only SKIP lines); one that ran but skipped some checks prints "SKIP ..."
# lines and is listed as "OK ... (N checks skipped)". The summary counts each kind.
#   REQUIRE_NO_SKIP=1          any skip (a live-only test, a skipped test or check) fails the run
#   PRESTIUM_MUST_RUN="a b"    these tests (file names) must run with nothing skipped
# The default (neither set) passes with skips, so it stays usable on a box without a live session.
set -u
# 2.1 (UI pass): tests import tools from config/includes.chroot; without this Python leaves __pycache__
# there, and live-build would copy it into the image
export PYTHONDONTWRITEBYTECODE=1
R=$(cd "$(dirname "$0")/.." && pwd); cd "$R" || exit 1
fail=0; step(){ echo; echo "== $*"; }
REQUIRE_NO_SKIP=${REQUIRE_NO_SKIP:-0}; MUST_RUN=" ${PRESTIUM_MUST_RUN:-} "
n_ok=0; n_part=0; n_skip=0; n_fail=0
skipped(){ # $1 test file name, $2 what: a skip that REQUIRE_NO_SKIP / PRESTIUM_MUST_RUN turn into a failure
  if [ "$REQUIRE_NO_SKIP" = 1 ]; then echo "FAIL $1: $2 (REQUIRE_NO_SKIP=1)"; fail=1
  else case $MUST_RUN in *" $1 "*) echo "FAIL $1: $2 (in PRESTIUM_MUST_RUN)"; fail=1;; esac; fi; }
LIVE_ONLY="test_wayland_broker.sh test_wayland_session.sh test_browser_sandbox.sh test_onion_grater_identity.py test_onion_grater_peer_uid.py"

step "shellcheck (errors)"
mapfile -t SH < <(git ls-files | while read -r f; do
  [ -f "$f" ] || continue
  case $f in *.torrent|*.xpi|*.deb|*.su3|*.kbx|*.png|*.jpg|*.svg|*.webp|*.ico) continue;; esac
  head -n1 "$f" 2>/dev/null | grep -qE '^#!(/usr)?/bin/(env )?(ba|da)?sh( |$)' && echo "$f"
done)
echo "${#SH[@]} shell scripts"
shellcheck -S error "${SH[@]}" || fail=1

step "AppArmor profiles compile"
if command -v apparmor_parser >/dev/null; then
  W=$(mktemp -d); cp -r "${AA_SYSTEM_DIR:-/etc/apparmor.d}"/. "$W"/ 2>/dev/null; cp -r config/includes.chroot/etc/apparmor.d/. "$W"/
  for p in config/includes.chroot/etc/apparmor.d/*; do
    [ -f "$p" ] || continue; n=$(basename "$p")
    if apparmor_parser -Q -K -b "$W" "$W/$n" >/dev/null 2>"$W/.err"; then echo "OK   $n"
    else echo "FAIL $n"; sed 's/^/     /' "$W/.err"; fail=1; fi
  done; rm -rf "$W"
else echo "FAIL apparmor_parser missing"; fail=1; fi

step "no secrets committed"
if git grep -nIE -e '-----BEGIN ((RSA|DSA|EC|OPENSSH|ENCRYPTED) )?PRIVATE KEY-----' -e '-----BEGIN PGP PRIVATE KEY BLOCK-----' \
     -e 'gh[pousr]_[A-Za-z0-9]{36}' -e 'AKIA[0-9A-Z]{16}' -e 'xox[baprs]-[0-9A-Za-z-]{10,}' -- . ':!tests/ci.sh'; then
  echo "FAIL a private key or token is committed"; fail=1
else echo "OK   none found"; fi

step "systemd-analyze security (gated: 5.0)"
# 2.1 (audit of 96468c5): every Prestium unit scores 5.0 or lower, except these, which need the whole
# system by design: the Wayland broker (the session tools it starts inherit its sandbox; 5.4 in 2.1),
# the early firewall (iptables before any network), and the two shutdown wipes (memory, session files).
# Each exemption has its own ceiling (its 2.1 score), so it can't get worse unnoticed.
CEIL="prestium-wl-broker=5.4 prestium-firewall-early=9.4 prestium-initramfs-shutdown=9.4 prestium-wipe-session=9.4"
if command -v systemd-analyze >/dev/null; then
  D=config/includes.chroot/etc/systemd/system
  score(){ # offline analysis needs a writable /run/systemd: as root, or in a user namespace
    systemd-analyze security --offline=true --no-pager "$D/$1.service" 2>/dev/null | tail -n 1 | grep -o '[0-9]*\.[0-9]' \
      || unshare -rm sh -c 'mount -t tmpfs tmpfs /run && systemd-analyze security --offline=true --no-pager "$0"' "$D/$1.service" 2>/dev/null \
         | tail -n 1 | grep -o '[0-9]*\.[0-9]'; }
  for f in "$D"/prestium-*.service "$D"/thelounge.service "$D"/thelounge-tor.service; do
    u=$(basename "$f" .service); s=$(score "$u")
    if [ -z "$s" ]; then
      if [ "$(id -u)" = 0 ]; then echo "FAIL $u: could not be scored"; fail=1; else echo "SKIP $u: n/a (needs root or user namespaces)"; skipped "$u" "not scored"; fi
      continue; fi
    max=5.0; for c in $CEIL; do [ "${c%%=*}" = "$u" ] && max=${c#*=}; done
    if awk -v s="$s" -v m="$max" 'BEGIN{exit !(s > m)}'; then echo "FAIL $u: $s (above $max)"; fail=1; else echo "OK   $u: $s (max $max)"; fi
  done
else echo "SKIP systemd-analyze missing"; skipped systemd-analyze "missing"; fi

step "tests"
for t in tests/test_*.sh tests/test_*.py; do
  n=$(basename "$t")
  case " $LIVE_ONLY " in *" $n "*) echo "SKIP $n (needs a live session)"; n_skip=$((n_skip+1)); skipped "$n" "live-only"; continue;; esac
  case $t in *.py) cmd=(python3 "$t");; *) cmd=(bash "$t");; esac
  out=$(timeout 900 "${cmd[@]}" 2>&1); rc=$?
  sk=$(printf '%s\n' "$out" | grep -c '^SKIP')
  if [ $rc = 77 ] || { [ $rc = 0 ] && [ "$sk" -gt 0 ] && ! printf '%s\n' "$out" | grep -qiE '^(OK|ok)( |:|$)'; }; then
    echo "SKIP $n ($(printf '%s\n' "$out" | grep -m1 '^SKIP' | cut -c6- || true))"; n_skip=$((n_skip+1)); skipped "$n" "skipped itself"
  elif [ $rc = 0 ] && [ "$sk" -gt 0 ]; then
    echo "OK   $n ($sk checks skipped)"; printf '%s\n' "$out" | grep '^SKIP' | head -5 | sed 's/^/     /'
    n_part=$((n_part+1)); skipped "$n" "$sk checks skipped"
  elif [ $rc = 0 ]; then echo "OK   $n"; n_ok=$((n_ok+1))
  else echo "FAIL $n"; printf '%s\n' "$out" | grep -E '^(FAIL|ERROR|E:|not ok)|Error' | head -20 | sed 's/^/     /'; fail=1; n_fail=$((n_fail+1)); fi
done
for m in $MUST_RUN; do [ -f "tests/$m" ] || { echo "FAIL $m (in PRESTIUM_MUST_RUN): no such test"; fail=1; }; done
echo; echo "tests: $n_ok ran fully, $n_part ran with checks skipped, $n_skip skipped, $n_fail failed"
echo; [ $fail = 0 ] && echo "ci: OK" || echo "ci: FAILED"
exit $fail

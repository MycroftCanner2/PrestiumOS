#!/bin/bash
# Prestium 2.1.2 (build stopped at hook 0600: libreoffice-common 4:26.x renamed its AppArmor files, and
# the hook removed Debian's conflicting profiles by file name): aa-replace-packaged.py on small fixture
# sets (tests/fixtures/aa-attach-check). A file that a package owns (a dpkg-query stub here) and that
# reuses a Prestium profile name, or attaches to a Prestium program (also by a glob), is removed with its
# local/ file whatever its name, and logged; an unowned one is left for aa-attach-check.py, which then
# fails; unrelated and Prestium files stay; --dry-run removes nothing. Needs apparmor_parser (PATH may
# need /usr/sbin); no root.
set -u
R=$(cd "$(dirname "$0")/.." && pwd); F=$R/tests/fixtures/aa-attach-check
B=$R/config/includes.chroot/usr/share/prestium/build
REP=$B/aa-replace-packaged.py; CHK=$B/aa-attach-check.py
fail=0; ok(){ echo "OK   $*"; }; bad(){ echo "FAIL $*"; fail=1; }
command -v apparmor_parser >/dev/null || PATH=$PATH:/usr/sbin
if ! command -v apparmor_parser >/dev/null; then echo "SKIP apparmor_parser missing"; exit 77; fi
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
# dpkg-query -S stub: the files named in AA_OWNED belong to the package "debian-demo"
cat > "$T/dpkg-query" <<'SH'
#!/bin/sh
[ "$1" = -S ] || exit 2
case " $AA_OWNED " in *" ${2##*/} "*) echo "diversion by other-pkg from: $2"; echo "debian-demo: $2"; exit 0;; esac
echo "dpkg-query: no path found matching pattern $2" >&2; exit 1
SH
chmod +x "$T/dpkg-query"; export DPKG_QUERY=$T/dpkg-query
setup() { # setup FILE=FIXTURE...: the Prestium profile, the unrelated one and the given fixtures under new names
  rm -rf "$T/aa"; mkdir -p "$T/aa/local"; cp "$F/usr.bin.prestium-demo" "$F/other-app" "$T/aa/"
  for c in "$@"; do cp "$F/${c#*=}" "$T/aa/${c%%=*}"; : > "$T/aa/local/${c%%=*}"; done
}
rep() { out=$(python3 -I "$REP" "$@" "$T/aa" usr.bin.prestium-demo 2>&1); rc=$?; }
chk() { cout=$(python3 -I "$CHK" "$T/aa" usr.bin.prestium-demo 2>&1); crc=$?; }

setup; AA_OWNED="usr.bin.prestium-demo other-app" rep
[ $rc -eq 0 ] && grep -q '^P: no packaged AppArmor profile collides' <<<"$out" && [ -e "$T/aa/other-app" ] && [ -e "$T/aa/usr.bin.prestium-demo" ] \
  && ok "nothing collides: nothing removed (a package's unrelated profile, Prestium's own)" || bad "no collision: rc=$rc $out"

# a packaged file under a name no list knows (as libreoffice-common 4:26.x renamed its files)
setup debian-renamed-2026=other-name-same-attach; AA_OWNED="debian-renamed-2026" rep
[ $rc -eq 0 ] && [ ! -e "$T/aa/debian-renamed-2026" ] && [ ! -e "$T/aa/local/debian-renamed-2026" ] \
  && grep -q "^P: removed Debian's debian-renamed-2026 (package debian-demo; its profiles: not-prestium): profile not-prestium attaches to /usr/bin/prestium-demo like Prestium's prestium-demo" <<<"$out" \
  && ok "renamed packaged file on a Prestium program: removed with local/, logged" || bad "renamed file: rc=$rc $out"
chk; [ $crc -eq 0 ] && ok "aa-attach-check.py passes afterwards" || bad "check after removal: $cout"

setup pkg-dup-name=dup-name-no-attach; AA_OWNED="pkg-dup-name" rep
[ ! -e "$T/aa/pkg-dup-name" ] && grep -q "^P: removed Debian's pkg-dup-name .*profile prestium-demo has the name of a profile in Prestium's usr.bin.prestium-demo" <<<"$out" \
  && ok "packaged file reusing a Prestium profile name (no attachment): removed, logged" || bad "name collision: rc=$rc $out"

setup pkg-glob=other-name-glob-attach; AA_OWNED="pkg-glob" rep
[ ! -e "$T/aa/pkg-glob" ] && grep -q "^P: removed Debian's pkg-glob .*profile bin-glob attaches to /usr/bin/prestium-demo" <<<"$out" \
  && ok "packaged file whose glob covers a Prestium program: removed, logged" || bad "glob collision: rc=$rc $out"

# not a package's: left, named, and the check (unchanged) stops the build
setup admin-copy=dup-name-same-attach; AA_OWNED="" rep
[ $rc -eq 0 ] && [ -e "$T/aa/admin-copy" ] && grep -q "^W: admin-copy collides with Prestium's profiles but no package owns it" <<<"$out" \
  && ok "unowned colliding file: left (W:)" || bad "unowned: rc=$rc $out"
chk; [ $crc -ne 0 ] && grep -q '^E: profile name prestium-demo: .* and by admin-copy' <<<"$cout" \
  && ok "aa-attach-check.py then fails on it" || bad "check passes with an unowned conflict: $cout"

setup pkg-a=other-name-same-attach pkg-b=dup-name-other-attach; AA_OWNED="pkg-a pkg-b" rep --dry-run
[ -e "$T/aa/pkg-a" ] && [ -e "$T/aa/pkg-b" ] && [ -e "$T/aa/local/pkg-a" ] && [ "$(grep -c "^P: would remove Debian's pkg-" <<<"$out")" = 2 ] \
  && ok "--dry-run: names both, removes nothing" || bad "dry run: rc=$rc $out"

python3 -I "$REP" "$T/aa" >/dev/null 2>&1; [ $? -eq 2 ] && ok "no Prestium profile given: usage error (2)" || bad "usage"
exit $fail

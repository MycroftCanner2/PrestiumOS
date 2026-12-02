#!/bin/bash
# 2.1.2 (review 2, L8): hook 0010 fails the build when a security-relevant optional package is missing or
# not installed (others: loud W: lines and a list), and hook 0400's purges are checked instead of "|| true".
# Both run here with stand-in apt-cache / apt-get / dpkg-query.
set -u; R=$(cd "$(dirname "$0")/.." && pwd); H=$R/config/hooks/live; fail=0
ok(){ echo "OK   $1"; }; bad(){ echo "FAIL $1"; fail=1; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/b"
# stand-ins: archive = $T/archive, installed = $T/installed, apt-get install adds unless named in $T/broken
cat > "$T/bin/apt-cache" <<EOF
#!/bin/sh
cat "$T/archive"
EOF
cat > "$T/bin/apt-get" <<EOF
#!/bin/sh
echo "apt-get \$*" >> "$T/calls"
op=\$1; shift
case \$op in
  install) for p in "\$@"; do case \$p in -*) continue;; esac; grep -qxF "\$p" "$T/broken" 2>/dev/null && exit 100; done
           for p in "\$@"; do case \$p in -*) continue;; esac; echo "\$p" >> "$T/installed"; done ;;
  purge) [ -e "$T/purge-fails" ] && exit 100
         for p in "\$@"; do case \$p in -*) continue;; esac; grep -vxF "\$p" "$T/installed" > "$T/i2"; mv "$T/i2" "$T/installed"; done ;;
esac
exit 0
EOF
cat > "$T/bin/dpkg-query" <<EOF
#!/bin/sh
eval p=\\\${\$#}
grep -qxF "\$p" "$T/installed" 2>/dev/null && { printf 'install ok installed'; exit 0; }
[ -e "$T/sticky" ] && grep -qxF "\$p" "$T/sticky" && { printf 'deinstall ok config-files'; exit 0; }
exit 1
EOF
chmod +x "$T/bin"/*
O=$H/0010-prestium-optional-packages.hook.chroot
REQ=$(sed -n 's/^REQUIRED="\(.*\)"$/\1/p' "$O")
[ -n "$REQ" ] && ok "hook 0010 has a REQUIRED list" || bad "hook 0010: no REQUIRED list"
L=$R/config/includes.chroot/usr/share/prestium/build/optional-packages.txt
miss=""; for p in $REQ; do grep -qxF "$p" "$L" || miss="$miss $p"; done
[ -z "$miss" ] && ok "every REQUIRED name is in optional-packages.txt" || bad "REQUIRED but not listed:$miss"
sed -e "s|/usr/share/prestium/build|$T/b|g" "$O" > "$T/0010.sh"
run10(){ rm -f "$T/installed" "$T/calls"; touch "$T/installed"; (PATH="$T/bin:$PATH" sh "$T/0010.sh") > "$T/out" 2>&1; }
printf '%s\n' $REQ extra-a extra-b > "$T/b/optional-packages.txt"
printf '%s\n' $REQ extra-a > "$T/archive"; : > "$T/broken"
run10 && ok "all REQUIRED present: hook passes" || bad "hook 0010 failed: $(tail -3 "$T/out")"
grep -qx 'W: optional package not in the archive, skipped: extra-b' "$T/out" && grep -qx extra-b "$T/b/optional-skipped.txt" \
  && ok "a missing ordinary package: loud W: line and listed" || bad "skip not reported: $(cat "$T/out")"
printf '%s\n' $REQ extra-a | grep -vx sqv > "$T/archive"
run10 && bad "a REQUIRED package missing from the archive passed" || { grep -q 'E: security-relevant package sqv is not in the archive' "$T/out" && ok "a REQUIRED package missing from the archive stops the build" || bad "wrong error: $(tail -2 "$T/out")"; }
printf '%s\n' $REQ extra-a > "$T/archive"; echo libpam-systemd > "$T/broken"
run10 && bad "a REQUIRED package that failed to install passed" || { grep -q 'E: security-relevant package libpam-systemd is not installed' "$T/out" && ok "a REQUIRED package that fails to install stops the build" || bad "wrong error: $(tail -2 "$T/out")"; }
echo extra-a > "$T/broken"
run10 && grep -qx 'W: optional package failed to install: extra-a' "$T/out" && grep -qx extra-a "$T/b/optional-failed.txt" \
  && ok "an ordinary package that fails: W: line, listed, build goes on" || bad "ordinary failure: $(tail -3 "$T/out")"
# hook 0400's purge_gone
F=$H/0400-prestium-system.hook.chroot
grep -q 'apt-get purge -y .*|| true' "$F" && bad "hook 0400 still ignores purge failures" || ok "hook 0400: no purge || true"
grep -q 'apt-get autoremove --purge -y || true' "$F" && bad "hook 0400 ignores autoremove failures" || ok "hook 0400: autoremove checked"
awk '/^purge_gone\(\)\{$/{p=1} p{print} p&&/^}$/{exit}' "$F" > "$T/pg.sh"
pg(){ (PATH="$T/bin:$PATH"; . "$T/pg.sh"; purge_gone "$@") > "$T/out" 2>&1; }
rm -f "$T/calls"; printf 'orca\nespeak-ng\n' > "$T/installed"
pg orca espeak-ng speech-dispatcher && ! grep -q . "$T/installed" && grep -q 'purge -y  *orca espeak-ng$' "$T/calls" \
  && ok "purge_gone: purges just the installed ones" || bad "purge_gone: $(cat "$T/out" "$T/calls")"
rm -f "$T/calls"; : > "$T/installed"
pg arandr && ! [ -e "$T/calls" ] && ok "purge_gone: nothing installed, nothing to do" || bad "purge_gone empty: $(cat "$T/out")"
echo orca > "$T/installed"; touch "$T/purge-fails"
pg orca && bad "a failed purge passed" || { grep -q 'E: apt-get purge orca failed' "$T/out" && ok "purge_gone: a failed purge stops the build" || bad "wrong: $(cat "$T/out")"; }
rm -f "$T/purge-fails"; : > "$T/installed"; echo orca > "$T/sticky"
pg orca && bad "a package left in config-files state passed" || { grep -q 'E: orca is still present after the purge' "$T/out" && ok "purge_gone: anything left behind stops the build" || bad "wrong: $(cat "$T/out")"; }
exit $fail

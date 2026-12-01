#!/bin/bash
# Prestium 2.1.1 (PRE-13 H1): the local-only Firefox runs as the system user prestium-localweb, started
# by the Wayland broker. The user's launcher (prestium-localfox) only names a page to the broker
# (prestium-wl localweb PAGE): no sg, no URL with a secret in any command line. The start script the
# broker runs (prestium-localfox-start) passes the profile and the one-off page to Firefox as arguments,
# never in a shell string. Runs both with stubs (a recorder for prestium-wl and for Firefox).
set -u
R=$(cd "$(dirname "$0")/.." && pwd)
I=$R/config/includes.chroot
LF=$I/usr/local/bin/prestium-localfox
ST=$I/usr/local/lib/prestium/prestium-localfox-start
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fail=0; ok(){ echo "OK   $*"; }; bad(){ echo "FAIL $*"; fail=1; }
mkdir -p "$T/bin"
printf '#!/bin/sh\nprintf "%%s\\n" "$@" > "%s/req"\necho "${WL_REPLY:-ok opened}"\ncase "${WL_REPLY:-ok}" in error*) exit 1 ;; esac\n' "$T" > "$T/bin/wl"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/zenity"
chmod +x "$T/bin/"*
sed "s|/usr/local/bin/prestium-wl|$T/bin/wl|g" "$LF" > "$T/lf"
run(){ rm -f "$T/req"; PATH="$T/bin:$PATH" sh "$T/lf" "$@" >/dev/null 2>&1; }
for a in "console:" "console:console" "torrents:torrents" "irc-i2p:irc-i2p" "irc-tor:irc-tor" \
         "console:http://127.0.0.1:7070/" "console:http://i2pd:pw@127.0.0.1:7070/" "torrents:http://127.0.0.1:7685/abc/web/" \
         "irc-i2p:http://127.0.0.1:9000/" "irc-tor:http://127.0.0.1:9010/"; do
  want=${a%%:*}; arg=${a#*:}
  if [ -n "$arg" ]; then run "$arg"; else run; fi; rc=$?
  [ $rc = 0 ] && [ "$(cat "$T/req" 2>/dev/null)" = "$(printf '%s\n' localweb "$want")" ] && ok "${arg:-no argument} -> localweb $want" \
    || bad "${arg:-no argument}: rc $rc, request $(cat "$T/req" 2>/dev/null | tr '\n' ' ')"
done
for u in http://127.0.0.1:8080/ http://127.0.0.1:9011/ https://example.com/ http://127.0.0.1:7070.evil/ file:///etc/passwd "irc-i2p x"; do
  run "$u"; rc=$?
  [ $rc = 2 ] && [ ! -e "$T/req" ] && ok "refused '$u'" || bad "accepted '$u' (rc $rc)"
done
WL_REPLY="error The Lounge service is not running" run irc-i2p; rc=$?
[ $rc = 1 ] && ok "a broker error is reported (exit 1)" || bad "broker error: exit $rc"
grep -v '^\s*#' "$LF" | grep -q 'sg prestium-localweb\|exec sg ' && bad "the launcher still uses sg" || ok "no sg in the launcher"
grep -v '^\s*#' "$LF" | grep -q '/opt/firefox/firefox' && bad "the launcher starts Firefox itself" || ok "the launcher never starts Firefox as the user"
for f in prestium-i2p-console prestium-irc; do
  grep -v '^\s*#' "$I/usr/local/bin/$f" | grep -q 'i2pd-console.pass\|/token\|/opt/firefox' && bad "$f reads a secret or starts Firefox" || ok "$f only asks the launcher"
done
grep -q '"/usr/local/bin/prestium-localfox", \["prestium-localfox", "torrents"\]' "$I/usr/local/bin/prestium-torrents" \
  && grep -q '"/usr/local/bin/prestium-wl", "torrent-add"' "$I/usr/local/bin/prestium-torrents" && ! grep -q 'urllib.request.Request' "$I/usr/local/bin/prestium-torrents" \
  && ok "prestium-torrents: adds through the broker, opens the page by name" || bad "prestium-torrents still talks to the RPC itself"
# the start script (as prestium-localweb): argv to Firefox, page and launch file checked
H="$T/home"; mkdir -p "$H/launch"; : > "$H/launch/0123abcd.html"
printf '#!/bin/sh\nfor a in "$@"; do printf "%%s\\n" "$a"; done > "%s/argv"\n' "$T" > "$T/bin/ff"; chmod +x "$T/bin/ff"
sed -e "s|/opt/firefox/firefox|$T/bin/ff|" -e "s|/usr/local/share/prestium-localfox/user.js|/dev/null|" \
    -e 's#cp /usr/local/share/prestium-nssdb/cert9.db /usr/local/share/prestium-nssdb/key4.db "$P/"#touch "$P/cert9.db"#' "$ST" > "$T/st"
rm -f "$T/argv"; HOME="$H" sh "$T/st" irc-i2p "$H/launch/0123abcd.html"; rc=$?
want=$(printf '%s\n' --no-remote --name prestium-localfox --class PrestiumLocalFirefox --profile "$H/profiles/irc-i2p" "file://$H/launch/0123abcd.html")
[ $rc = 0 ] && [ "$(cat "$T/argv" 2>/dev/null)" = "$want" ] && ok "start script: Firefox argv (own profile per page, no remoting)" || { bad "start script argv (rc $rc):"; cat "$T/argv" 2>/dev/null; }
[ "$(stat -c %a "$H/profiles/irc-i2p" 2>/dev/null)" = 700 ] && ok "profile is mode 700" || bad "profile mode"
for a in "evil $H/launch/0123abcd.html" "console /etc/passwd" "console $H/launch/../x.html" "console $H/launch/a'b.html"; do
  rm -f "$T/argv"; HOME="$H" sh "$T/st" ${a%% *} "${a#* }" 2>/dev/null; rc=$?
  [ $rc = 2 ] && [ ! -e "$T/argv" ] && ok "start script refuses: $a" || bad "start script accepted: $a (rc $rc)"
done
[ $fail = 0 ] && echo "localfox argv: OK"; exit $fail

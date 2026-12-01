#!/bin/bash
# Prestium 2.1.1 (PRE-13 H1): the local-only Firefox runs as the system user prestium-localweb, started
# by the Wayland broker. The user's launcher (prestium-localfox) only names a page to the broker
# (prestium-wl localweb PAGE): no sg, no URL with a secret in any command line. The start script the
# broker runs (prestium-localfox-start) passes the profile and the one-off page to Firefox as arguments,
# never in a shell string. 2.1.1 (PRE-15): one window (Firefox's remote on a private bus). Runs both with stubs (a recorder for prestium-wl and for Firefox).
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
         "console:http://127.0.0.1:7070/" "console:http://127.0.0.1:7071/" "console:http://i2pd:pw@127.0.0.1:7070/" "torrents:http://127.0.0.1:7685/abc/web/" \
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
# the start script (as prestium-localweb): argv to Firefox, page and launch file checked.
# 2.1.1 (PRE-15): one profile ("main"), Firefox's remote on the browser's private bus ("start" runs the
# bus, the portal and Firefox; "open" asks the running one for a new tab), the desktop's look checked.
H="$T/home"; mkdir -p "$H/launch" "$T/rt" "$T/themes/themes/Adwaita" "$T/themes/icons/Adwaita"; : > "$H/launch/0123abcd.html"
printf '#!/bin/sh\nfor a in "$@"; do printf "%%s\\n" "$a"; done > "%s/argv"\nenv > "%s/ffenv"\n' "$T" "$T" > "$T/bin/ff"
cat > "$T/bin/dbusd" <<EOF
#!/bin/sh
for a in "\$@"; do case "\$a" in --address=unix:path=*) p=\${a#--address=unix:path=} ;; --config-file=*) echo "\${a#--config-file=}" > "$T/busconf" ;; esac; done
exec python3 -c 'import socket,sys,time; s=socket.socket(socket.AF_UNIX); s.bind(sys.argv[1]); time.sleep(3)' "\$p"
EOF
printf '#!/bin/sh\necho portal > "%s/portal"\n' "$T" > "$T/bin/portal"
chmod +x "$T/bin/ff" "$T/bin/dbusd" "$T/bin/portal"
sed -e "s|/opt/firefox/firefox|$T/bin/ff|" -e "s|/usr/local/share/prestium-localfox/user.js|/dev/null|" \
    -e "s|/run/prestium-localfox) ;;|$T/rt) ;;|" -e "s|^dbus-daemon |$T/bin/dbusd |" \
    -e "s|/usr/bin/python3 -I /usr/local/lib/prestium/prestium-localweb-portal|$T/bin/portal|" \
    -e "s|/usr/share/themes/|$T/themes/themes/|; s|/usr/share/icons/|$T/themes/icons/|" \
    -e 's#cp /usr/local/share/prestium-nssdb/cert9.db /usr/local/share/prestium-nssdb/key4.db "$P/"#touch "$P/cert9.db"#' "$ST" > "$T/st"
rm -f "$T/argv"
HOME="$H" XDG_RUNTIME_DIR="$T/rt" PRESTIUM_LW_GTK_THEME=Adwaita PRESTIUM_LW_COLOR_SCHEME=prefer-dark \
  PRESTIUM_LW_CURSOR_THEME=Adwaita PRESTIUM_LW_CURSOR_SIZE=32 sh "$T/st" start "$H/launch/0123abcd.html"; rc=$?
want=$(printf '%s\n' --name prestium-localfox --class PrestiumLocalFirefox --profile "$H/profiles/main" "file://$H/launch/0123abcd.html")
[ $rc = 0 ] && [ "$(cat "$T/argv" 2>/dev/null)" = "$want" ] && ok "start script: Firefox argv (one profile, remoting on)" || { bad "start script argv (rc $rc):"; cat "$T/argv" 2>/dev/null; }
[ "$(stat -c %a "$H/profiles/main" 2>/dev/null)" = 700 ] && ok "profile is mode 700" || bad "profile mode"
e=$(cat "$T/ffenv" 2>/dev/null)
grep -qx "DBUS_SESSION_BUS_ADDRESS=unix:path=$T/rt/bus" <<<"$e" && grep -qx MOZ_DBUS_REMOTE=1 <<<"$e" && grep -qx GTK_USE_PORTAL=1 <<<"$e" \
  && ok "start script: Firefox on its private bus (remote, portal)" || bad "start script: bus environment"
grep -qx "GTK_THEME=Adwaita:dark" <<<"$e" && grep -qx XCURSOR_THEME=Adwaita <<<"$e" && grep -qx XCURSOR_SIZE=32 <<<"$e" \
  && ok "start script: the desktop's look (dark mode, cursor)" || bad "start script: look environment"
[ "$(cat "$T/busconf" 2>/dev/null)" = /usr/local/share/prestium-localfox/bus.conf ] && [ -e "$T/portal" ] \
  && ok "start script: the private bus (its own config) and the portal started" || bad "start script: bus or portal"
sleep 0.2; rm -f "$T/argv" "$T/ffenv"
HOME="$H" XDG_RUNTIME_DIR="$T/rt" PRESTIUM_LW_GTK_THEME='../../etc' PRESTIUM_LW_CURSOR_SIZE=99999 \
  sh "$T/st" start "$H/launch/0123abcd.html"; e=$(cat "$T/ffenv" 2>/dev/null)
grep -qx "GTK_THEME=Adwaita" <<<"$e" && ! grep -q "^XCURSOR_SIZE=" <<<"$e" && ok "start script: an odd look falls back to the default" \
  || bad "start script: odd look values were used"
rm -f "$T/argv"; HOME="$H" XDG_RUNTIME_DIR="$T/rt" sh "$T/st" open "$H/launch/0123abcd.html"; rc=$?
want=$(printf '%s\n' --name prestium-localfox --class PrestiumLocalFirefox --profile "$H/profiles/main" --new-tab "file://$H/launch/0123abcd.html")
[ $rc = 0 ] && [ "$(cat "$T/argv" 2>/dev/null)" = "$want" ] && ok "open: a new tab in the running browser (same profile)" || { bad "open argv (rc $rc):"; cat "$T/argv" 2>/dev/null; }
rm -f "$T/rt/bus" "$T/argv"; HOME="$H" XDG_RUNTIME_DIR="$T/rt" sh "$T/st" open "$H/launch/0123abcd.html" 2>/dev/null; rc=$?
[ $rc = 3 ] && [ ! -e "$T/argv" ] && ok "open: no running browser -> refused" || bad "open without a bus: rc $rc"
for a in "evil $H/launch/0123abcd.html" "start /etc/passwd" "start $H/launch/../x.html" "start $H/launch/a'b.html" "console $H/launch/0123abcd.html"; do
  rm -f "$T/argv"; HOME="$H" XDG_RUNTIME_DIR="$T/rt" sh "$T/st" ${a%% *} "${a#* }" 2>/dev/null; rc=$?
  [ $rc = 2 ] && [ ! -e "$T/argv" ] && ok "start script refuses: $a" || bad "start script accepted: $a (rc $rc)"
done
rm -f "$T/argv"; HOME="$H" XDG_RUNTIME_DIR=/tmp sh "$T/st" start "$H/launch/0123abcd.html" 2>/dev/null; rc=$?
[ $rc = 2 ] && [ ! -e "$T/argv" ] && ok "start script refuses another runtime directory" || bad "runtime directory not checked (rc $rc)"
grep -q -- '--no-remote' "$ST" && bad "the start script still disables remoting" || ok "no --no-remote any more"
grep -q '<allow user="prestium-localweb"/>' "$I/usr/local/share/prestium-localfox/bus.conf" && grep -q '<deny user="\*"/>' "$I/usr/local/share/prestium-localfox/bus.conf" \
  && ! grep -q '<servicedir\|<includedir\|<include\|standard_session_servicedirs\|ANONYMOUS\|allow_anonymous\|tcp:' "$I/usr/local/share/prestium-localfox/bus.conf" \
  && [ "$(grep -c '<listen>' "$I/usr/local/share/prestium-localfox/bus.conf")" = 1 ] && grep -q '<listen>unix:path=/run/prestium-localfox/bus</listen>' "$I/usr/local/share/prestium-localfox/bus.conf" \
  && ok "bus.conf: only prestium-localweb, no services started on demand, no other listener" || bad "bus.conf too open"
wait 2>/dev/null
[ $fail = 0 ] && echo "localfox argv: OK"; exit $fail

#!/bin/bash
# 2.1.2 (review 2, L9): the browsers' bubblewrap sandbox (usr/local/lib/prestium/browser-sandbox.sh) drops
# every capability and hides the settings and /sys entries a browser never reads. sbx_init runs here with
# a stand-in restricted socket; with bwrap usable, the sandbox it builds is started and looked into.
set -u; R=$(cd "$(dirname "$0")/.." && pwd); fail=0
ok(){ echo "OK   $1"; }; bad(){ echo "FAIL $1"; fail=1; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
# shellcheck disable=SC1091
. "$R/config/includes.chroot/usr/local/lib/prestium/browser-sandbox.sh"
SBX_WL_BASE=$T/wl; mkdir -p "$T/wl/$(id -u)" "$T/xdg"
python3 -c 'import socket,sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' "$T/wl/$(id -u)/apps"
export XDG_RUNTIME_DIR=$T/xdg
notify-send(){ :; }
sbx_init "Test" || bad "sbx_init failed"
a=" ${B[*]} "
case $a in *" --cap-drop ALL "*) ok "the sandbox drops all capabilities";; *) bad "no --cap-drop ALL";; esac
case $a in *" --ro-bind /etc /etc "*" --ro-bind /sys /sys "*) ok "/etc and /sys stay read-only binds";; *) bad "/etc or /sys not read-only";; esac
for d in /etc/tor /etc/NetworkManager /etc/sudoers.d /etc/polkit-1 /etc/apparmor.d /sys/firmware /sys/class/net; do
  if [ -d "$d" ]; then case $a in *" --tmpfs $d "*) ok "hidden: $d";; *) bad "not hidden: $d";; esac; fi
done
case $a in *" --tmpfs /etc/fonts "*|*" --tmpfs /etc/gtk-3.0 "*|*" --tmpfs /sys/devices "*|*" --tmpfs /sys/dev "*) bad "something the browser needs is hidden";; *) ok "fonts, GTK and device entries stay";; esac
if [ -x "$SBX_BWRAP" ] && "$SBX_BWRAP" --unshare-all --ro-bind / / true 2>/dev/null; then
  out=$("$SBX_BWRAP" "${B[@]}" -- /bin/sh -c 'grep -E "^Cap(Eff|Bnd)" /proc/self/status; for d in /etc/tor /etc/NetworkManager /sys/firmware /sys/class/net; do [ -d "$d" ] && echo "$d:$(ls -A "$d" | wc -l)"; done; [ -n "$(ls /etc/fonts 2>/dev/null)" ] && echo fonts-ok; [ -d /sys/devices/system/cpu/cpu0 ] && echo cpu-ok' 2>&1)
  printf '%s\n' "$out" | grep -q 'CapEff:	0000000000000000' && printf '%s\n' "$out" | grep -q 'CapBnd:	0000000000000000' && ok "inside: no capabilities, empty bounding set" || bad "inside caps: $out"
  printf '%s\n' "$out" | grep -E '^/(etc|sys)/' | grep -qv ':0$' && bad "a hidden directory is not empty inside: $out" || ok "inside: the hidden directories are empty"
  { [ ! -d /etc/fonts ] || printf '%s\n' "$out" | grep -q fonts-ok; } && printf '%s\n' "$out" | grep -q cpu-ok && ok "inside: /etc/fonts and /sys/devices/system/cpu still there" || bad "inside: needed paths missing: $out"
else echo "SKIP bwrap not usable here: the sandbox was not started"; fi
exit $fail

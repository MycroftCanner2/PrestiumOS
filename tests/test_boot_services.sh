#!/bin/bash
# 2.1.2 (review 2, L10): ModemManager and ifupdown-wait-online are not started at boot; ModemManager stays
# D-Bus activatable (NetworkManager starts it for mobile broadband). The Lounge still starts at boot.
set -u; R=$(cd "$(dirname "$0")/.." && pwd); I=$R/config/includes.chroot; fail=0
ok(){ echo "OK   $1"; }; bad(){ echo "FAIL $1"; fail=1; }
W=$I/usr/share/prestium/build/systemd-wants.txt
grep -q 'ModemManager.service' "$W" && bad "ModemManager still enabled at boot" || ok "ModemManager not started at boot"
grep -q 'ifupdown-wait-online' "$W" && bad "ifupdown-wait-online still enabled" || ok "ifupdown-wait-online not enabled"
if grep -qx modemmanager "$R"/config/package-lists/*.list.chroot; then
  grep -q '^ln -sfn /usr/lib/systemd/system/ModemManager.service /etc/systemd/system/dbus-org.freedesktop.ModemManager1.service$' \
    "$R/config/hooks/live/0400-prestium-system.hook.chroot" && ok "ModemManager's D-Bus activation alias stays" || bad "no D-Bus alias for ModemManager"
else ok "ModemManager is not installed in this variant"; fi
grep -vq '^#' "$I/etc/network/interfaces" 2>/dev/null && grep -qE '^(auto|allow-hotplug) [^l]' "$I/etc/network/interfaces" && bad "ifupdown manages an interface (wait-online would be needed)" || ok "ifupdown manages no network interface"
for u in NetworkManager.service thelounge.service thelounge-tor.service; do grep -q "multi-user.target.wants/$u " "$W" && ok "$u still enabled" || bad "$u not enabled"; done
exit $fail

#!/bin/bash
# 2.1.2 (review 2, L7): the shutdown wipe (usr/share/prestium/initramfs-shutdown) says "memory wipe done"
# only when every session directory was emptied and the old root is detached; otherwise it says what
# was left. Run on a stand-in /oldroot (paths rewritten, mount/umount/poweroff stubbed).
set -u; R=$(cd "$(dirname "$0")/.." && pwd); S=$R/config/includes.chroot/usr/share/prestium/initramfs-shutdown; fail=0
ok(){ echo "OK   $1"; }; bad(){ echo "FAIL $1"; fail=1; }
T=$(mktemp -d); trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT
mkdir -p "$T/bin"
for c in mount umount poweroff reboot halt sync; do printf '#!/bin/sh\necho "%s $*" >> "%s/calls"\n' "$c" "$T" > "$T/bin/$c"; chmod +x "$T/bin/$c"; done
sed -e "s|^export PATH=.*|export PATH=$T/bin:/usr/bin:/bin|" -e "s|/oldroot|$T/oldroot|g" -e "s|/proc/mounts|$T/mounts|g" \
    -e "s|/dev/kmsg|$T/kmsg|g" -e "s|/proc/sysrq-trigger|$T/sysrq|g" -e "s|^mkdir -p /proc /sys /dev|:|" "$S" > "$T/wipe.sh"
mk(){ rm -rf "$T/oldroot" "$T/kmsg" "$T/calls"; for d in run/live/overlay/rw run/live/overlay/work tmp var/tmp dev/shm; do mkdir -p "$T/oldroot/$d"; echo x > "$T/oldroot/$d/f"; echo y > "$T/oldroot/$d/.h"; done; : > "$T/mounts"; }
mk; sh "$T/wipe.sh" poweroff
grep -qx 'prestium: memory wipe done' "$T/kmsg" && ok "everything emptied: \"memory wipe done\"" || bad "success case: $(cat "$T/kmsg")"
[ -z "$(ls -A "$T/oldroot/tmp")" ] && [ -z "$(ls -A "$T/oldroot/run/live/overlay/rw")" ] && ok "session files deleted (dot files too)" || bad "files left"
grep -q '^poweroff -f' "$T/calls" && ok "then powers off" || bad "no poweroff: $(cat "$T/calls")"
if [ "$(id -u)" != 0 ]; then
  mk; mkdir -p "$T/oldroot/tmp/locked"; echo z > "$T/oldroot/tmp/locked/f"; chmod 555 "$T/oldroot/tmp/locked"
  sh "$T/wipe.sh" reboot
  grep -q 'memory wipe INCOMPLETE, not emptied: .*oldroot/tmp' "$T/kmsg" && ! grep -q 'wipe done' "$T/kmsg" && ok "a directory that could not be emptied: INCOMPLETE, named" || bad "failure case: $(cat "$T/kmsg")"
  grep -q '^reboot -f' "$T/calls" && ok "and still reboots" || bad "no reboot"
  chmod 755 "$T/oldroot/tmp/locked"
else echo "SKIP running as root: a directory that can't be emptied can't be set up"; fi
mk; echo "tmpfs $T/oldroot/tmp tmpfs rw 0 0" > "$T/mounts"
sh "$T/wipe.sh" halt
grep -q 'INCOMPLETE.*old root still mounted' "$T/kmsg" && ok "old root still mounted: INCOMPLETE" || bad "mount case: $(cat "$T/kmsg")"
grep -q "for a in .* ls; do" "$R/config/includes.chroot/usr/share/initramfs-tools/hooks/prestium-shutdown" && ok "the initramfs gets busybox ls (the check uses it)" || bad "initramfs hook: no ls"
exit $fail

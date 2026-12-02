#!/bin/sh
# Safe local syntax checks (no privileges, no service changes).
set -e
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
fail=0
for f in \
  "$root/config/includes.chroot/usr/local/sbin/prestium-i2pd-port" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-i2pd-torrents" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-i2p-reseed" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-clockfix" \
  "$root/config/includes.chroot/usr/local/bin/claws-mail-i2p" \
  "$root/config/includes.chroot/usr/local/bin/prestium-irc" \
  "$root/config/includes.chroot/usr/local/bin/prestium-i2p-console" \
  "$root/config/includes.chroot/usr/local/bin/prestium-localfox" \
  "$root/config/includes.chroot/usr/local/bin/prestium-tunnel-hops" \
  "$root/config/includes.chroot/usr/lib/systemd/system-sleep/prestium-usb-watchdog" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-vm-netcheck" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-netstatus" \
  "$root/config/includes.chroot/usr/local/bin/prestium-vm-notify" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-wipe-session" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-usb-watchdog"
do
  if ! bash -n "$f"; then
    echo "FAIL sh -n $f"; fail=1
  else
    echo "OK   bash -n $f"
  fi
done
for f in \
  "$root/config/includes.chroot/usr/local/sbin/prestium-tor-mode" \
  "$root/config/includes.chroot/usr/local/bin/prestium-tor-assistant" \
  "$root/config/includes.chroot/usr/local/bin/prestium-torrents" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-onion-grater" \
  "$root/config/includes.chroot/usr/local/lib/prestium/tor-bootstrap.py" \
  "$root/config/includes.chroot/usr/local/lib/prestium/safefile" \
  "$root/config/includes.chroot/usr/local/lib/prestium/browser_update.py" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-browser-install" \
  "$root/config/includes.chroot/usr/local/bin/prestium-browser-updater" \
  "$root/config/includes.chroot/usr/local/bin/prestium-gajim-keys" \
  "$root/config/includes.chroot/usr/local/lib/prestium-keys/gajim_keys.py" \
  "$root/config/includes.chroot/usr/local/bin/prestium-translate" \
  "$root/config/includes.chroot/usr/local/lib/prestium-translate/core.py" \
  "$root/scripts/translate-models.py" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-timesync" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-bootclock" \
  "$root/config/includes.chroot/usr/local/sbin/prestium-wl-broker" \
  "$root/config/includes.chroot/usr/local/bin/prestium-wl" \
  "$root/config/includes.chroot/usr/share/prestium/build/aa-attach-check.py" \
  "$root/config/includes.chroot/usr/share/prestium/build/aa-replace-packaged.py"
do
  # bytecode goes to a throw-away prefix, never into config/includes.chroot (live-build would ship it)
  if ! PYTHONPYCACHEPREFIX="${TMPDIR:-/tmp}/prestium-pycache.$$" python3 -m py_compile "$f"; then
    echo "FAIL py_compile $f"; fail=1
  else
    echo "OK   py_compile $f"
  fi
done
rm -rf "${TMPDIR:-/tmp}/prestium-pycache.$$"
# awk dry-run for port+auth rewrite. 2.1.2 (review 2, L11): the program is read from prestium-i2pd-port
# itself (it was a copy here, which could drift from the script)
python3 - "$root/config/includes.chroot/usr/local/sbin/prestium-i2pd-port" <<'PY'
import re, subprocess, sys, textwrap
src = open(sys.argv[1]).read()
m = re.search(r"""^awk -v p="\$PORT" -v pass="\$CPASS" '\n(.*?)\n' "\$TMP" > "\$TMP\.new"$""", src, re.S | re.M)
if not m:
    print("FAIL awk port+auth rewrite: program not found in prestium-i2pd-port"); sys.exit(1)
awk = m.group(1)
conf = textwrap.dedent("""\
  # top
  port = 12345
  [http]
  address = 127.0.0.1
  port = 7070
  # auth = true
  # user = i2pd
  # pass = changeme
  [ntcp2]
  enabled = true
""")
out = subprocess.check_output(["awk", "-v", "p=20000", "-v", "pass=SecretPass1", awk], input=conf, text=True)
lines = out.splitlines()
ok = ("port = 20000" in lines and "auth = true" in lines and "user = i2pd" in lines and "pass = SecretPass1" in lines
      and "port = 12345" not in lines and "port = 7070" in lines and "pass = changeme" not in out
      and lines.index("port = 20000") < lines.index("[http]") < lines.index("pass = SecretPass1") < lines.index("[ntcp2]"))
print(("OK   " if ok else "FAIL ") + "awk port+auth rewrite (the script's own program)")
sys.exit(0 if ok else 1)
PY
[ $? = 0 ] || fail=1
exit $fail

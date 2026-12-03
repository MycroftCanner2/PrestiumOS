#!/bin/bash
# Prestium 2.1.2: the build's I2P reseed file, checki2p.com first (scripts/reseed-checki2p.sh, called by
# scripts/fetch-thirdparty.sh). Offline: curl is a stub that plays checki2p.com's status API and
# downloads; fetch-thirdparty.sh's own reseed code runs in a scratch tree with the real verify-su3, the
# real reseed certificates and the repo's i2pseeds.su3. Covers: StormyCloud online; StormyCloud offline
# and reseed2.i2p.net online; both offline -> the repo file (still signature-checked); an HTML or
# truncated download -> the next source; invalid JSON, a server not listed, curl failing, jq missing ->
# the repo file with a warning; a tampered repo file still stops the build; PRESTIUM_RESEED_CHECKI2P=0.
# The checki2p.com file is never called verified.
set -u
R=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fail=0; ok(){ echo "OK   $*"; }; bad(){ echo "FAIL $*"; fail=1; }
F=$R/scripts/fetch-thirdparty.sh; S=$R/scripts/reseed-checki2p.sh
for c in jq python3 openssl; do command -v $c >/dev/null || { echo "SKIP $c missing"; exit 0; }; done

## the scratch tree: fetch-thirdparty.sh's reseed block with the real checker, keys and repo file
W=$T/top; mkdir -p "$W/scripts" "$W/config/includes.chroot/var/lib/i2pd" "$W/config/includes.chroot/usr/local/lib/prestium" "$W/thirdparty/keys"
cp "$S" "$W/scripts/"; cp "$R/config/includes.chroot/usr/local/lib/prestium/verify-su3" "$W/config/includes.chroot/usr/local/lib/prestium/"
cp -r "$R/thirdparty/keys/reseed" "$W/thirdparty/keys/"; cp "$R/i2pseeds.su3" "$W/i2pseeds.su3"
{ echo 'sha(){ sha256sum "$1" | cut -c1-64; }'
  awk '/^SU3=\$TOP\/config\/includes.chroot\/var\/lib\/i2pd\/stormycloud-i2pseeds.su3$/,/^chmod 644 "\$SU3.part"; mv -f "\$SU3.part" "\$SU3"$/' "$F"
  echo 'echo "INFO $SU3INFO"'; } > "$T/run.sh"
grep -q 'reseed-checki2p.sh' "$T/run.sh" && grep -q 'su3okw "$SU3.part"' "$T/run.sh" && ok "harness built from fetch-thirdparty.sh's reseed block" || bad "harness extraction"
STAGED=$W/config/includes.chroot/var/lib/i2pd/stormycloud-i2pseeds.su3

## fixtures: two SU3-shaped files (not validly signed: the build does not check checki2p.com's signature)
mk(){ python3 - "$1" "$2" <<'PY'
import io, struct, sys, zipfile
b = io.BytesIO(); z = zipfile.ZipFile(b, "w")
for i in range(40):
    z.writestr("routerInfo-%s%02d.dat" % (sys.argv[2], i), bytes([i]) * 700)
z.close(); content = b.getvalue(); ver = b"1796000000"; signer = b"admin@stormycloud.org"; sig = b"\x01" * 512
h = b"I2Psu3" + b"\0" + b"\0" + struct.pack(">HH", 6, len(sig)) + b"\0" + bytes([len(ver)]) + b"\0" + bytes([len(signer)])
h += struct.pack(">Q", len(content)) + b"\0" + b"\0" + b"\0" + b"\3" + b"\0" * 12
open(sys.argv[1], "wb").write(h + ver + signer + content + sig)
PY
}
D=$T/srv; mkdir -p "$D"; mk "$D/reseed_stormycloud_org.su3" S; mk "$D/reseed2_i2p_net.su3" T
printf '<html><body>502 Bad Gateway</body></html>\n' > "$D/html"
head -c 30000 "$D/reseed2_i2p_net.su3" > "$D/truncated"
st(){ printf '{"servers":[{"server_name":"%s","status":"%s","status_message":"x","router_infos":61,"download_url":"https://checki2p.com/api/download/x.su3"}],"count":1}' "$1" "$2"; }

## curl stub: $D/status-<host> is the API's answer ("FAIL" = curl error), $D/get-<file> the download
mkdir -p "$T/bin"
cat > "$T/bin/curl" <<'SH'
#!/bin/bash
out=; url=; prev=
for a in "$@"; do [ "$prev" = -o ] && out=$a; prev=$a; url=$a; done
echo "$url" >> "$STUB/calls"
case "$url" in
  https://checki2p.com/api/reseed-status/*) f=$STUB/status-${url##*/};;
  https://checki2p.com/api/download/*) f=$STUB/get-${url##*/};;
  *) echo "unexpected URL $url" >&2; exit 99;;
esac
[ -e "$f" ] || exit 22
[ "$(cat "$f")" = FAIL ] && exit 7
if [ -n "$out" ]; then cp "$f" "$out"; else cat "$f"; fi
SH
chmod 755 "$T/bin/curl"
# a PATH without jq (every other program of /usr/bin and /bin)
mkdir -p "$T/nojq"; for p in /usr/bin/* /bin/*; do n=${p##*/}; [ "$n" = jq ] || [ -e "$T/nojq/$n" ] || ln -s "$p" "$T/nojq/$n" 2>/dev/null; done

reset(){ rm -f "$D"/status-* "$D"/get-* "$D/calls"; rm -rf "$T/cache"; mkdir -p "$T/cache"; }
run(){ # [PATH] -> output in $T/out, rc
  env -i PATH="${1:-$T/bin:$PATH}" HOME="$T" TOP="$W" C="$T/cache" STUB="$D" ${CKENV:-} bash -c 'set -euo pipefail; . "$0"' "$T/run.sh" > "$T/out" 2>&1
  local rc=$?; [ -n "${VERBOSE:-}" ] && sed 's/^/     | /' "$T/out" >&2; return $rc; }
same(){ cmp -s "$STAGED" "$1"; }
notverified(){ grep -q 'NOT signature-verified' "$T/out" && ! grep -Eiq 'checki2p[^"]*[^T] verified|verified[^"]*checki2p' <(grep -v 'NOT' "$T/out"); }

# 1: StormyCloud online
reset; st reseed.stormycloud.org online > "$D/status-reseed.stormycloud.org"; cp "$D/reseed_stormycloud_org.su3" "$D/get-reseed_stormycloud_org.su3"
st reseed2.i2p.net online > "$D/status-reseed2.i2p.net"; cp "$D/reseed2_i2p_net.su3" "$D/get-reseed2_i2p_net.su3"
run && same "$D/reseed_stormycloud_org.su3" && notverified && grep -q '^INFO checki2p:reseed.stormycloud.org .*NOT signature-verified' "$T/out" \
  && ! grep -q reseed2 "$D/calls" && ok "StormyCloud online: its checki2p.com file staged, logged as NOT signature-verified, reseed2 not asked" || bad "stormycloud online: $(cat "$T/out")"
[ "$(head -1 "$D/calls")" = https://checki2p.com/api/reseed-status/reseed.stormycloud.org ] && sed -n 2p "$D/calls" | grep -qx https://checki2p.com/api/download/reseed_stormycloud_org.su3 \
  && ok "status asked before the download" || bad "call order: $(cat "$D/calls")"
grep -q 'OK SU3 signer=' "$T/out" && bad "the checki2p.com file went through verify-su3 (and might be called verified)" || ok "no signature check claimed for the checki2p.com file"
# 2: StormyCloud offline -> reseed2.i2p.net
st reseed.stormycloud.org offline > "$D/status-reseed.stormycloud.org"; rm -f "$D/calls"
run && same "$D/reseed2_i2p_net.su3" && grep -q 'reseed.stormycloud.org is unavailable (offline)' "$T/out" && ! grep -q reseed_stormycloud_org.su3 "$D/calls" \
  && grep -q '^INFO checki2p:reseed2.i2p.net ' "$T/out" && ok "StormyCloud offline: not downloaded; reseed2.i2p.net's file staged" || bad "reseed2: $(cat "$T/out")"
# 3: both offline -> repo file, signature-checked as before
st reseed2.i2p.net offline > "$D/status-reseed2.i2p.net"
run && same "$R/i2pseeds.su3" && grep -q 'OK SU3 signer=' "$T/out" && grep -q '^INFO repo-i2pseeds.su3 .* signature-checked (verify-su3)' "$T/out" \
  && ok "both offline: the repo's i2pseeds.su3, signature-checked by verify-su3" || bad "both offline: $(cat "$T/out")"
# 4: garbage downloads fall through
st reseed.stormycloud.org online > "$D/status-reseed.stormycloud.org"; cp "$D/html" "$D/get-reseed_stormycloud_org.su3"
st reseed2.i2p.net online > "$D/status-reseed2.i2p.net"
run && same "$D/reseed2_i2p_net.su3" && grep -q 'reseed_stormycloud_org.su3 is not a usable reseed file' "$T/out" \
  && ok "an HTML answer instead of StormyCloud's file: skipped, reseed2.i2p.net used" || bad "html: $(cat "$T/out")"
cp "$D/truncated" "$D/get-reseed2_i2p_net.su3"
run && same "$R/i2pseeds.su3" && grep -q 'header lengths' "$T/out" && ok "HTML and a truncated file: neither shipped, the repo file used" || bad "truncated: $(cat "$T/out")"
rm -f "$D/get-reseed2_i2p_net.su3"
run && same "$R/i2pseeds.su3" && grep -q 'download of https://checki2p.com/api/download/reseed2_i2p_net.su3 failed' "$T/out" \
  && ok "a failed download: the next source" || bad "failed download: $(cat "$T/out")"
# 5: status answers that are not "online"
reset; cp "$D/reseed_stormycloud_org.su3" "$D/get-reseed_stormycloud_org.su3"; cp "$D/reseed2_i2p_net.su3" "$D/get-reseed2_i2p_net.su3"
echo 'not json <html>' > "$D/status-reseed.stormycloud.org"; st reseed.stormycloud.org online | sed 's/reseed.stormycloud.org/other.example/' > "$D/status-reseed2.i2p.net"
run && same "$R/i2pseeds.su3" && grep -q 'reseed.stormycloud.org is unavailable (answer is not JSON)' "$T/out" && grep -q 'reseed2.i2p.net is unavailable (not listed)' "$T/out" \
  && ! grep -q /download/ "$D/calls" && ok "invalid JSON, another server's entry: unavailable, nothing downloaded" || bad "json: $(cat "$T/out")"
for a in '{"servers":[],"count":0}' '{"servers":"online"}' '[]' '{"servers":[{"server_name":"reseed.stormycloud.org","status":"Online"}]}' \
         '{"servers":[{"server_name":"reseed.stormycloud.org","status":["online"]}]}' ''; do
  printf '%s' "$a" > "$D/status-reseed.stormycloud.org"; echo FAIL > "$D/status-reseed2.i2p.net"; rm -f "$D/calls"
  run && same "$R/i2pseeds.su3" && ! grep -q /download/ "$D/calls" && ok "status ${a:-<empty>}: unavailable" || bad "status $a accepted: $(cat "$T/out")"; done
# 6: curl fails everywhere
echo FAIL > "$D/status-reseed.stormycloud.org"
run && same "$R/i2pseeds.su3" && grep -q 'unavailable (status request failed)' "$T/out" && ok "curl failing: the repo file" || bad "curl fail: $(cat "$T/out")"
# 7: no jq: a warning, no checki2p.com request, the repo file
reset; st reseed.stormycloud.org online > "$D/status-reseed.stormycloud.org"; cp "$D/reseed_stormycloud_org.su3" "$D/get-reseed_stormycloud_org.su3"
run "$T/bin:$T/nojq" && same "$R/i2pseeds.su3" && grep -q 'WARN RESEED jq is not installed' "$T/out" && [ ! -e "$D/calls" ] \
  && ok "jq missing: warned, checki2p.com not used, the repo file (signature-checked)" || bad "no jq: $(cat "$T/out")"
# 8: PRESTIUM_RESEED_CHECKI2P=0
CKENV=PRESTIUM_RESEED_CHECKI2P=0 run && same "$R/i2pseeds.su3" && [ ! -e "$D/calls" ] && ok "PRESTIUM_RESEED_CHECKI2P=0: checki2p.com not asked" || bad "opt-out: $(cat "$T/out")"
CKENV=PRESTIUM_RESEED_CHECKI2P=yes run && bad "a bad PRESTIUM_RESEED_CHECKI2P accepted" || ok "PRESTIUM_RESEED_CHECKI2P other than 0/1: refused"
# 9: the repo file's signature check is intact
reset; echo FAIL > "$D/status-reseed.stormycloud.org"; echo FAIL > "$D/status-reseed2.i2p.net"
python3 - "$W/i2pseeds.su3" <<'PY'
import sys
p = sys.argv[1]; d = bytearray(open(p, "rb").read()); d[-600] ^= 1; open(p, "wb").write(bytes(d))
PY
run && bad "a tampered repo i2pseeds.su3 was staged" || { grep -q 'ERROR: repo-shipped i2pseeds.su3 failed verification' "$T/out" && [ ! -e "$STAGED" ] \
  && ok "tampered repo file, checki2p.com unavailable: the build stops (signature check unchanged)" || bad "tampered: $(cat "$T/out")"; }
cp "$R/i2pseeds.su3" "$W/i2pseeds.su3"

## the real files: honest wording
! grep -n 'checki2p' "$F" "$S" | grep -v 'NOT' | grep -v 'repo-shipped' | grep -Eiq '(signature|key)[- ]?(verified|checked)' && ok "nowhere is checki2p.com's file called signature-verified or checked" || bad "wording: $(grep -n checki2p "$F" "$S" | grep -Ei 'verified|checked' | grep -v NOT | grep -v repo-shipped)"
grep -q 'NOT signature-verified' "$R/BUILDING.md" && grep -q 'reseed-checki2p.sh' "$R/BUILDING.md" && ok "BUILDING.md: the flow and that it is not signature-verified" || bad "BUILDING.md"
grep -Eq '^ +curl jq ' "$R/BUILDING.md" && ok "BUILDING.md: jq in the build host's packages" || bad "BUILDING.md: jq not listed"
grep -q -- '--proto =https --proto-redir =https --connect-timeout 15' "$S" && grep -q -- '-m 30 --max-filesize' "$S" && grep -q -- '-m 180 --max-filesize' "$S" \
  && ok "checki2p.com only over HTTPS, with timeouts and size limits" || bad "curl options"
bash -n "$S" && ok "bash -n reseed-checki2p.sh" || bad "syntax"
[ $fail = 0 ] && echo "reseed checki2p: OK"
exit $fail

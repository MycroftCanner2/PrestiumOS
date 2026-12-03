#!/bin/bash
# Prestium 2.1.2: the build's first choice of I2P reseed file, from checki2p.com (called by
# scripts/fetch-thirdparty.sh).
#   scripts/reseed-checki2p.sh OUT
# For each source in turn (reseed.stormycloud.org, then reseed2.i2p.net) it asks checki2p.com's status
# API (https://checki2p.com/api/reseed-status/<server>, read with jq) and only if that server is listed
# with "status": "online" downloads checki2p.com's copy of its reseed file
# (https://checki2p.com/api/download/<server with _ for .>.su3). A download that fails, or a file that
# fails the FORMAT sanity check below, moves on to the next source. A status request that fails, times
# out, is not JSON, does not list the server or says anything but "online" counts as unavailable.
#
# NOT VERIFIED: the build does not check this file's signature (by choice: no key check for
# checki2p.com, only the status check). The sanity check is not a signature check; it only keeps an
# HTML error page, a truncated or empty answer or some other non-reseed file out of the image: the SU3
# magic "I2Psu3", format version 0, file type zip, content type reseed, a size between MIN_SIZE and
# MAX_SIZE that matches the header's lengths, and a zip ("PK\3\4") after the header.
#
# Exit 0: OUT holds the file; the last line is "SOURCE <server> <url> <sha256>".
# Exit 1: nothing usable (OUT removed); the caller falls back to the repo's signature-checked
# i2pseeds.su3. Without jq it says so and exits 1 (never skips the status check).
set -uo pipefail
OUT=${1:?usage: reseed-checki2p.sh OUT}
API=https://checki2p.com/api
# server  file name on checki2p.com
SOURCES="reseed.stormycloud.org reseed_stormycloud_org
reseed2.i2p.net reseed2_i2p_net"
MIN_SIZE=20000          # today's files are 50-65 kB (about 60-80 routerInfos)
MAX_SIZE=5242880
CURL=(curl -s -f --proto =https --proto-redir =https --connect-timeout 15)
rm -f "$OUT" "$OUT.part"

if ! command -v jq >/dev/null 2>&1; then
  echo "WARN RESEED jq is not installed (apt install jq): checki2p.com's status can't be read, so no checki2p.com download is tried"
  exit 1
fi
if ! command -v curl >/dev/null 2>&1; then
  echo "WARN RESEED curl is not installed: no checki2p.com download is tried"; exit 1
fi

# the server's status from checki2p.com, or why there is none
status(){ # server
  local json st
  json=$("${CURL[@]}" -m 30 --max-filesize 1048576 "$API/reseed-status/$1") || { echo "status request failed"; return; }
  st=$(printf '%s' "$json" | jq -r --arg h "$1" \
    'if type == "object" and (.servers | type) == "array"
     then ([.servers[] | select(type == "object" and .server_name == $h) | .status | strings] | first) // "not listed"
     else "no server list" end' 2>/dev/null) || { echo "answer is not JSON"; return; }
  [ -n "$st" ] || st="no answer"
  printf '%s' "$st" | tr -c 'A-Za-z0-9 ._-' '?' | cut -c1-80
}

# format sanity check (NOT a signature check)
sane(){ # file
  python3 - "$1" "$MIN_SIZE" "$MAX_SIZE" <<'PY'
import struct, sys
path, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
d = open(path, "rb").read(hi + 1)
def bad(why):
    print(why); sys.exit(1)
if not lo <= len(d) <= hi:
    bad("size %d bytes is not between %d and %d" % (len(d), lo, hi))
if d[:6] != b"I2Psu3":
    bad("no SU3 magic (starts with %r)" % d[:16])
if d[7] != 0:
    bad("SU3 format version %d, not 0" % d[7])
siglen = struct.unpack(">H", d[10:12])[0]
verlen, signlen = d[13], d[15]
clen = struct.unpack(">Q", d[16:24])[0]
if d[25] != 0 or d[27] != 3:
    bad("not a zip of reseed data (file type %d, content type %d)" % (d[25], d[27]))
start = 40 + verlen + signlen
if start + clen + siglen != len(d):
    bad("header lengths (%d) do not match the size (%d)" % (start + clen + siglen, len(d)))
if d[start:start + 4] != b"PK\x03\x04":
    bad("the content is not a zip")
PY
}

while read -r host file; do
  url=$API/download/$file.su3
  st=$(status "$host")
  if [ "$st" != online ]; then
    echo "RESEED checki2p.com: $host is unavailable ($st)"
    continue
  fi
  echo "RESEED checki2p.com: $host is online; downloading $url"
  if ! "${CURL[@]}" -m 180 --max-filesize "$MAX_SIZE" -o "$OUT.part" "$url"; then
    rm -f "$OUT.part"; echo "RESEED checki2p.com: download of $url failed"; continue
  fi
  if ! why=$(sane "$OUT.part"); then
    rm -f "$OUT.part"; echo "RESEED checki2p.com: $url is not a usable reseed file ($why)"; continue
  fi
  mv -f "$OUT.part" "$OUT"
  echo "SOURCE $host $url $(sha256sum "$OUT" | cut -c1-64)"
  exit 0
done <<< "$SOURCES"
echo "RESEED checki2p.com: no source available"
exit 1

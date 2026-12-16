#!/bin/bash
# Exercise the actual download functions with a fake transport. No network or root required.
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
awk '/^get\(\)/{print} /^download_tor\(\)/{p=1} /^download_assets \|\|/{p=0} p{print}' "$R/scripts/fetch-thirdparty.sh" > "$T/downloads"
. "$T/downloads"
TB_VERSION=1 FF_VERSION=2 NODE_VERSION=v3 FEATHER_VERSION=4 I2PD_VERSION=5
TBF=tor.tar.xz FFF=firefox.tar.xz NF=node.tar.xz FEF=feather.zip I2PDF=i2pd.deb
mkdir "$T/serial" "$T/parallel" "$T/failure"
curl() {
  local part=${11} url=${12}
  # Check the downloader still requires HTTPS through redirects, retries and writes to .part.
  [ "$*" = "-sfL --proto =https --proto-redir =https --retry 3 -m 1800 -o $part $url" ] || return 99
  [ "${part##*/}" != "${FAIL_ASSET:-}" ] || return 1
  if [ "${BARRIER:-0}" = 1 ]; then
    case ${part##*/} in tor.tar.xz.part|ff-2.SHA256SUMS.part|node-v3.SHASUMS256.txt.asc.part|feather.zip.part|i2pd.deb.part)
      touch "$part.ready"
      local i
      for ((i=0; i<500; i++)); do
        [ "$(find "$C" -name '*.ready' | wc -l)" -eq 5 ] && break
        sleep .01
      done
      [ "$i" -lt 500 ] || return 1;;
    esac
  fi
  printf '%s\n' "$url" > "$part"
}
C=$T/serial PRESTIUM_FETCH_PARALLEL=0 download_assets
C=$T/parallel BARRIER=1 download_assets
rm "$T/parallel/"*.ready
diff -r "$T/serial" "$T/parallel"
[ "$(find "$T/parallel" -type f | wc -l)" -eq 10 ]
# A failed job aborts the batch, but the caller waits for the other jobs before releasing its lock.
if C=$T/failure FAIL_ASSET=tor.tar.xz.part download_assets; then
  echo "failed download was reported as successful"; exit 1
fi
[ ! -e "$T/failure/tor.tar.xz" ] && [ ! -e "$T/failure/tor.tar.xz.asc" ]
[ -s "$T/failure/firefox.tar.xz" ] && [ -s "$T/failure/i2pd.deb" ]
# A warm cache never calls the transport.
curl() { return 99; }
C=$T/parallel download_assets
echo "OK parallel downloads, serial parity, failure propagation, and warm-cache reuse"

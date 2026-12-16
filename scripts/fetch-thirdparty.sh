#!/bin/bash
# Prestium 2.0: download and verify the third-party software that is not in Debian, then stage it
# for the chroot hooks in config/includes.chroot/usr/src/prestium-thirdparty/ (not committed).
#   scripts/fetch-thirdparty.sh            verify signature + pinned SHA-256 (fails on any mismatch)
#   scripts/fetch-thirdparty.sh --repin    verify signature only, print the SHA-256 values to pin
#   2.1: Tor Browser is the newest signed release unless pinned (thirdparty/versions.sh, scripts/tb-latest.sh)
#   2.1: Feather too: the newest signed GitHub release unless pinned (scripts/feather-latest.sh)
#   2.1: uBlock Origin is the newest Mozilla-signed release on addons.mozilla.org (scripts/amo-latest.py)
#   2.1.2 (review 2, M4): uBlock Origin can be pinned too (UBLOCK_VERSION + UBLOCK_SHA256) and has a floor
#   (UBLOCK_MIN_VERSION); PRESTIUM_REQUIRE_PINS=1 refuses any "latest" (release builds). What was used,
#   pinned or newest, is written to the staged resolved.txt, which build.sh copies into the manifest.
#   2.1: Prestium Translate: bergamot-translator's source (pinned commit, submodules, one pinned tar) and
#   Mozilla's en->ru/ru->en models (signed Remote Settings records + pins; scripts/translate-models.py)
#   It also stages an I2P reseed file into config/includes.chroot/var/lib/i2pd/. 2.1.2: first from
#   checki2p.com (scripts/reseed-checki2p.sh: StormyCloud's, else reseed2.i2p.net's, each only if
#   checki2p.com's status says "online"; status-checked and format-checked only, NOT signature-verified
#   by the build); if neither is available, the repo-shipped i2pseeds.su3 (signature-checked as before;
#   age only warns, refresh it in git when it gets old); without that, a StormyCloud download (a verified
#   download under 24 h old is reused). PRESTIUM_RESEED_CHECKI2P=0 skips checki2p.com.
# Needs: curl jq gpg gpgv git sha256sum unzip npm python3 openssl dpkg-deb (the host's npm only runs "npm ci --ignore-scripts": pure JS,
# architecture-independent). Every registry tarball is checked against the lockfile's sha512 integrity; the one git
# dependency (irc-framework, pinned to a commit, no integrity in the lockfile) is installed from a "git archive" tarball
# of IRC_FRAMEWORK_COMMIT with a pinned SHA-256, and checked file by file against a git checkout of that commit.
set -euo pipefail
TOP=$(cd "$(dirname "$0")/.." && pwd)
. "$TOP/thirdparty/versions.sh"
REPIN=0; [ "${1:-}" = "--repin" ] && REPIN=1
# 2.1.2 (review 2, M4): a release build names every version (BUILDING.md, release checklist)
if [ "${PRESTIUM_REQUIRE_PINS:-0}" = 1 ]; then
  for v in TB_VERSION FEATHER_VERSION UBLOCK_VERSION; do
    [ "${!v}" != latest ] || { echo "ERROR: PRESTIUM_REQUIRE_PINS=1 but $v is \"latest\" (pin it in thirdparty/versions.sh or PRESTIUM_${v%_VERSION}_VERSION/_SHA256)"; exit 1; }
  done
fi
C=${PRESTIUM_CACHE:-$TOP/cache/thirdparty}; mkdir -p "$C"
# 2.0 r7: the cache can be shared between trees; only one fetch may write it at a time
exec 8>"$C/.fetch.lock"
flock -w 3600 8 || { echo "ERROR: another fetch-thirdparty.sh holds $C/.fetch.lock"; exit 1; }
S=$TOP/config/includes.chroot/usr/src/prestium-thirdparty
export GNUPGHOME=$(mktemp -d); trap 'rm -rf "$GNUPGHOME"' EXIT
# 2.1 (security audit): no shared keyring; each signature is checked against its own publisher's key
# only (sigok imports it into a throw-away home), and an import failure stops the build
K=$TOP/thirdparty/keys
get(){ [ -s "$C/$2" ] || { curl -sfL --proto =https --proto-redir =https --retry 3 -m 1800 -o "$C/$2.part" "$1" && mv "$C/$2.part" "$C/$2"; }; }
sha(){ sha256sum "$1" | cut -c1-64; }
pin(){ # name file expected
  pinhash "$1" "$(sha "$2")" "$3"; }
pinhash(){ # name sha256 expected
  local got=$2
  if [ "$REPIN" = 1 ]; then echo "PIN $1 $got"; return 0; fi
  [ -n "$3" ] || { echo "ERROR: no SHA-256 pinned for $1 (run --repin)"; exit 1; }
  [ "$got" = "$3" ] || { echo "ERROR: $1 SHA-256 $got != pinned $3"; exit 1; }
  echo "OK $1 $got"; }
treehash(){ # sha256 over package.json, package-lock.json, .npmrc and every file under node_modules
  (cd "$1" && { find node_modules -type f -print0; printf '%s\0' package.json package-lock.json .npmrc; } \
    | LC_ALL=C sort -z | xargs -0 sha256sum) | sha256sum | cut -c1-64; }
. "$TOP/scripts/sigcheck.sh"
sigok(){ # sigfile datafile fpr keyfile (detached signatures only; a keyring with only that key)
  local h st; h=$(mktemp -d "$GNUPGHOME/key.XXXXXX")
  gpg --homedir "$h" --batch -q --import "$4" || { echo "ERROR: cannot import the key $4"; exit 1; }
  st=$(gpg --homedir "$h" --batch --status-fd 1 --verify "$1" "$2" 2>/dev/null) || true
  gpgconf --homedir "$h" --kill all >/dev/null 2>&1; rm -rf "$h"
  sigstatus_detached_ok "$2" "$st" "$3" || exit 1; }

# Tor Browser (2.1: the newest release unless versions.sh or PRESTIUM_TB_VERSION pins one)
. "$TOP/scripts/tb-latest.sh"
if [ "$TB_VERSION" = latest ]; then
  TB_VERSION=$(tb_latest) || exit 1
  TB_LATEST=1; echo "Tor Browser: newest release is $TB_VERSION"
else
  TB_LATEST=0
  tb_version_ok "$TB_VERSION" || { echo "ERROR: bad TB_VERSION '$TB_VERSION'"; exit 1; }
  tb_version_ge "$TB_VERSION" "$TB_MIN_VERSION" || { echo "ERROR: TB_VERSION $TB_VERSION is older than TB_MIN_VERSION $TB_MIN_VERSION"; exit 1; }
fi
# Feather (Monero wallet; 2.1: the newest GitHub release unless versions.sh or PRESTIUM_FEATHER_VERSION pins one)
. "$TOP/scripts/feather-latest.sh"
if [ "$FEATHER_VERSION" = latest ]; then
  FEATHER_VERSION=$(feather_latest) || exit 1
  FEATHER_LATEST=1; echo "Feather: newest release is $FEATHER_VERSION"
else
  FEATHER_LATEST=0
  feather_version_ok "$FEATHER_VERSION" || { echo "ERROR: bad FEATHER_VERSION '$FEATHER_VERSION'"; exit 1; }
  feather_version_ge "$FEATHER_VERSION" "$FEATHER_MIN_VERSION" || { echo "ERROR: FEATHER_VERSION $FEATHER_VERSION is older than FEATHER_MIN_VERSION $FEATHER_MIN_VERSION"; exit 1; }
fi
FEF=feather-$FEATHER_VERSION-linux.zip
TBF=tor-browser-linux-x86_64-$TB_VERSION.tar.xz
FFF=firefox-$FF_VERSION.tar.xz
NF=node-$NODE_VERSION-linux-x64.tar.xz
I2PDF=i2pd_${I2PD_DEB_VERSION}_amd64.deb
case "$I2PD_DEB_VERSION" in "$I2PD_VERSION"-*) ;; *) echo "ERROR: I2PD_DEB_VERSION $I2PD_DEB_VERSION is not a build of I2PD_VERSION $I2PD_VERSION"; exit 1;; esac

# Independent origins/assets can download together. Each job owns distinct cache files.
# Keep the outer cache lock and wait for every job before any verification or staging.
download_tor() {
  get https://dist.torproject.org/torbrowser/$TB_VERSION/$TBF $TBF || return
  get https://dist.torproject.org/torbrowser/$TB_VERSION/$TBF.asc $TBF.asc || return
}
download_firefox() {
  get https://archive.mozilla.org/pub/firefox/releases/$FF_VERSION/SHA256SUMS ff-$FF_VERSION.SHA256SUMS || return
  get https://archive.mozilla.org/pub/firefox/releases/$FF_VERSION/SHA256SUMS.asc ff-$FF_VERSION.SHA256SUMS.asc || return
  get https://archive.mozilla.org/pub/firefox/releases/$FF_VERSION/linux-x86_64/en-US/$FFF $FFF || return
}
download_node() {
  get https://nodejs.org/dist/$NODE_VERSION/SHASUMS256.txt.asc node-$NODE_VERSION.SHASUMS256.txt.asc || return
  get https://nodejs.org/dist/$NODE_VERSION/$NF $NF || return
}
download_feather() {
  get https://github.com/feather-wallet/feather/releases/download/$FEATHER_VERSION/$FEF $FEF || return
  get https://github.com/feather-wallet/feather/releases/download/$FEATHER_VERSION/$FEF.asc $FEF.asc || return
}
download_i2pd() {
  get https://github.com/PurpleI2P/i2pd/releases/download/$I2PD_VERSION/$I2PDF $I2PDF || return
}
download_assets() {
  local job pid failed=0
  local -a pids=()
  for job in download_tor download_firefox download_node download_feather download_i2pd; do
    if [ "${PRESTIUM_FETCH_PARALLEL:-1}" = 0 ]; then
      "$job" || return
    else
      "$job" &
      pids+=("$!")
    fi
  done
  for pid in "${pids[@]}"; do
    wait "$pid" || failed=1
  done
  return "$failed"
}
download_assets || { echo "ERROR: a third-party asset download failed"; exit 1; }

# Tor Browser: verify the downloaded release before staging
# 2.1 audit: verify, hash and stage one private copy (the shared cache can change between reads)
TBW=$GNUPGHOME/tb; mkdir -m 700 "$TBW"; cp "$C/$TBF" "$TBW/$TBF"; cp "$C/$TBF.asc" "$TBW/$TBF.asc"
sigok "$TBW/$TBF.asc" "$TBW/$TBF" "$TB_KEY" "$K/torbrowser.asc"
if [ "$TB_LATEST" = 1 ]; then
  # no pin to compare with: the signature by TB_KEY (checked above) is the trust anchor; record what was used
  TB_SHA256=$(sha "$TBW/$TBF"); echo "OK TB $TB_SHA256 (Tor Browser $TB_VERSION, signature verified, not pinned)"
else
  pin TB "$TBW/$TBF" "$TB_SHA256"
fi
# the signature does not cover the file name: the tarball's own version must be the one asked for
TB_GOT=$(tb_tarball_version "$TBW/$TBF") \
  || { echo "ERROR: $TBF has no release-channel linux-x86_64 tbb_version.json"; exit 1; }
[ "$TB_GOT" = "$TB_VERSION" ] || { echo "ERROR: $TBF contains Tor Browser $TB_GOT, not $TB_VERSION"; exit 1; }

# Firefox (local-only browser for Prestium's own pages)
sigok "$C/ff-$FF_VERSION.SHA256SUMS.asc" "$C/ff-$FF_VERSION.SHA256SUMS" "$FF_KEY" "$K/mozilla.asc"
grep -q "^$(sha "$C/$FFF")  linux-x86_64/en-US/$FFF\$" "$C/ff-$FF_VERSION.SHA256SUMS" || { echo "ERROR: Firefox not in signed SHA256SUMS"; exit 1; }
pin FF "$C/$FFF" "$FF_SHA256"

# Node.js (runtime for The Lounge)
# gpgv exits 0 for a good signature by an expired key too: apply the same status-line policy. 2.1
# (security audit): the keybox holds every past releaser's key; only the current releasers'
# primary keys (NODE_KEYS in versions.sh, from the Node.js README) may have signed
rm -f "$C/node-$NODE_VERSION.SHASUMS256.txt.tmp"
NST=$(gpgv --status-fd 1 --keyring "$TOP/thirdparty/keys/node-release-keys.kbx" --output "$C/node-$NODE_VERSION.SHASUMS256.txt.tmp" \
  "$C/node-$NODE_VERSION.SHASUMS256.txt.asc" 2>/dev/null) || true
sigstatus_oneof_ok "Node SHASUMS256.txt" "$NST" "$NODE_KEYS" || { rm -f "$C/node-$NODE_VERSION.SHASUMS256.txt.tmp"; exit 1; }
mv -f "$C/node-$NODE_VERSION.SHASUMS256.txt.tmp" "$C/node-$NODE_VERSION.SHASUMS256.txt"
grep -q "^$(sha "$C/$NF")  $NF\$" "$C/node-$NODE_VERSION.SHASUMS256.txt" || { echo "ERROR: Node not in signed SHASUMS"; exit 1; }
pin NODE "$C/$NF" "$NODE_SHA256"

# Feather: verified and staged from a private copy (the shared cache can change)
FEW=$GNUPGHOME/feather; mkdir -m 700 "$FEW"; cp "$C/$FEF" "$FEW/$FEF"; cp "$C/$FEF.asc" "$FEW/$FEF.asc"
sigok "$FEW/$FEF.asc" "$FEW/$FEF" "$FEATHER_KEY" "$K/feather.asc"
if [ "$FEATHER_LATEST" = 1 ]; then
  # no pin to compare with: the signature by FEATHER_KEY (checked above) is the trust anchor, with the
  # FEATHER_MIN_VERSION floor; record what was used
  FEATHER_SHA256=$(sha "$FEW/$FEF"); echo "OK FEATHER $FEATHER_SHA256 (Feather $FEATHER_VERSION, signature verified, not pinned)"
else
  pin FEATHER "$FEW/$FEF" "$FEATHER_SHA256"
fi
# the signature does not bind the file name: the signed zip's only entry must be feather-<that version>
FEATHER_GOT=$(feather_zip_version "$FEW/$FEF") \
  || { echo "ERROR: $FEF does not hold exactly one feather-<version> program"; exit 1; }
[ "$FEATHER_GOT" = "$FEATHER_VERSION" ] || { echo "ERROR: $FEF contains Feather $FEATHER_GOT, not $FEATHER_VERSION"; exit 1; }

# i2pd: PurpleI2P's own trixie amd64 .deb from its GitHub releases (replaces the former i2pd apt
# repository). PurpleI2P publishes no detached OpenPGP signature for the .deb, so there is NO signature
# check here: the SHA-256 pinned in thirdparty/versions.sh (I2PD_SHA256, committed to git) is the only
# trust anchor. --repin prints the SHA-256 of whatever GitHub serves: compare it with the release page's
# digest before committing it. Verified and staged from a private copy (the shared cache can change).
I2W=$GNUPGHOME/i2pd; mkdir -m 700 "$I2W"; cp "$C/$I2PDF" "$I2W/$I2PDF"
pin I2PD "$I2W/$I2PDF" "$I2PD_SHA256"
# the hash covers the bytes, not what they claim to be: the package must be i2pd, that version, amd64
[ "$(dpkg-deb -f "$I2W/$I2PDF" Package Version Architecture | tr '\n' ' ')" = "Package: i2pd Version: $I2PD_DEB_VERSION Architecture: amd64 " ] \
  || { echo "ERROR: $I2PDF is not i2pd $I2PD_DEB_VERSION for amd64"; exit 1; }

# uBlock Origin (2.1: always the newest release on addons.mozilla.org, nothing committed or pinned).
# scripts/amo-latest.py reads the AMO API, downloads current_version.file.url over HTTPS and checks
# its size and SHA-256 against the API, Mozilla's add-on signature (META-INF/mozilla.rsa over
# mozilla.sf, chained to the pinned AMO root in thirdparty/keys/mozilla-amo-root.pem, signer CN = the
# add-on id; manifest.mf covers every file), and the manifest's gecko id and version. Any failure
# stops the build (no older copy is used). Hook 0200 checks it again and that both browsers meet its
# strict_min_version, then installs it for Tor Browser and LibreWolf.
UBW=$GNUPGHOME/ublock; mkdir -m 700 "$UBW"
# 2.1.2 (review 2, M4): UBLOCK_VERSION pins one release (its SHA-256 must then be pinned too, and match);
# both ways it may not be older than UBLOCK_MIN_VERSION. The same verification runs either way.
if [ "$UBLOCK_VERSION" = latest ]; then
  UB_ARGS=(--min "$UBLOCK_MIN_VERSION")
else
  UB_ARGS=(--version "$UBLOCK_VERSION" --min "$UBLOCK_MIN_VERSION")
fi
UBJ=$(python3 -I "$TOP/scripts/amo-latest.py" fetch "$UBW/ublock-origin.xpi" "${UB_ARGS[@]}") || { echo "ERROR: uBlock Origin download or verification failed"; exit 1; }
UB_VERSION=$(printf '%s' "$UBJ" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["version"])')
UB_SHA256=$(printf '%s' "$UBJ" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["sha256"])')
if [ "$UBLOCK_VERSION" = latest ]; then
  echo "OK UBLOCK $UB_SHA256 (uBlock Origin $UB_VERSION from addons.mozilla.org, Mozilla signature verified, not pinned)"
else
  [ "$UB_VERSION" = "$UBLOCK_VERSION" ] || { echo "ERROR: uBlock Origin $UB_VERSION fetched, $UBLOCK_VERSION pinned"; exit 1; }
  pin UBLOCK "$UBW/ublock-origin.xpi" "$UBLOCK_SHA256"
fi

# irc-framework (a git dependency of The Lounge, commit-pinned, no integrity in the lockfile). 2.1: npm
# never sees the git URL: packing a git dependency runs its "prepare" script (babel + webpack, caret-ranged
# devDependencies resolved from the registry that day) on the build host, even with --ignore-scripts.
# Instead the pinned commit is exported with "git archive" (no lifecycle scripts, the files npm would
# ship: IRC_FRAMEWORK_FILES), its SHA-256 is pinned, and npm ci installs that tarball.
grep -q "irc-framework.git#$IRC_FRAMEWORK_COMMIT\"" "$TOP/thirdparty/thelounge/package-lock.json" \
  || { echo "ERROR: package-lock.json does not resolve irc-framework to $IRC_FRAMEWORK_COMMIT"; exit 1; }
IG=$C/irc-framework-src
if [ ! -d "$IG/.git" ]; then rm -rf "$IG"; git clone -q https://github.com/kiwiirc/irc-framework.git "$IG"; fi
git -C "$IG" cat-file -e "$IRC_FRAMEWORK_COMMIT^{commit}" 2>/dev/null || git -C "$IG" fetch -q origin
git -C "$IG" -c advice.detachedHead=false checkout -q -f "$IRC_FRAMEWORK_COMMIT" && git -C "$IG" clean -qfdx
[ "$(git -C "$IG" rev-parse HEAD)" = "$IRC_FRAMEWORK_COMMIT" ] || { echo "ERROR: irc-framework checkout is not $IRC_FRAMEWORK_COMMIT"; exit 1; }
IT=$C/irc-framework-$IRC_FRAMEWORK_COMMIT.tar
# shellcheck disable=SC2086 # IRC_FRAMEWORK_FILES is a list of paths
git -C "$IG" archive --format=tar --prefix=package/ "$IRC_FRAMEWORK_COMMIT" $IRC_FRAMEWORK_FILES > "$IT.tmp" && mv -f "$IT.tmp" "$IT"
pin IRC_FRAMEWORK_TAR "$IT" "$IRC_FRAMEWORK_TAR_SHA256"

# The Lounge: npm ci from the committed lockfile (registry tarballs checked against their sha512 integrity;
# .npmrc: ignore-scripts, save-exact, min-release-age=7 for lockfile regeneration, see BUILDING.md)
L=$C/thelounge-$THELOUNGE_VERSION-r22   # r21: older trees were built with irc-framework's prepare; r22: parent spec rewrite (hidden lockfile differs)
if [ ! -s "$L/.done" ]; then   # 2.0 r7: empty .done (older builds) = no recorded tree hash, install again
  rm -rf "$L"; mkdir -p "$L"
  cp "$TOP/thirdparty/thelounge/package.json" "$TOP/thirdparty/thelounge/package-lock.json" "$TOP/thirdparty/thelounge/.npmrc" "$L/"
  cp "$IT" "$L/irc-framework.tar"
  [ "$(sha "$L/irc-framework.tar")" = "$IRC_FRAMEWORK_TAR_SHA256" ] || [ "$REPIN" = 1 ] \
    || { echo "ERROR: staged irc-framework tarball does not match its pinned SHA-256"; exit 1; }
  # working copies only: lockfile entry -> file:irc-framework.tar + its sha512, and thelounge's
  # "github:kiwiirc/irc-framework#..." dependency spec -> the locked version; no package.json override
  # (npm 9.2.0, Debian 13, throws "Invalid comparator" on an override meeting a git spec)
  python3 "$TOP/scripts/npm-local-tarball.py" "$L" irc-framework irc-framework.tar >/dev/null
  # --git=false: if npm still wanted the git URL, the install fails instead of cloning and packing it
  ( cd "$L" && npm ci --omit=dev --omit=optional --ignore-scripts --git=false --no-audit --no-fund >/dev/null )
  grep -q "\"version\": \"$THELOUNGE_VERSION\"" "$L/node_modules/thelounge/package.json" || { echo "ERROR: thelounge version"; exit 1; }
  # ship the committed manifest and lockfile, not the working copies
  cp "$TOP/thirdparty/thelounge/package.json" "$TOP/thirdparty/thelounge/package-lock.json" "$L/"
  rm -f "$L/irc-framework.tar"
  treehash "$L" > "$L/.done"
fi
# 2.0 r7: a cached install is reused only if its whole tree still matches the hash recorded right
# after the lockfile-verified npm ci (catches cache corruption or later edits; .done itself is
# not a signature: a cache writer could rewrite both, so keep the cache on storage only the builder writes)
[ "$(treehash "$L")" = "$(cat "$L/.done")" ] || { echo "ERROR: cached The Lounge tree changed since npm ci (delete $L)"; exit 1; }
# 2.0 r13: check every installed irc-framework file against the git checkout of the pinned commit: same
# paths, same bytes, package.json equal as JSON, nothing that is not in the commit, and no dist/ (the
# browser bundle "prepare" builds; 2.1: never built, so its presence means prepare ran). Every build.
IRCF=$L/node_modules/irc-framework
[ -d "$IRCF" ] && [ -z "$(find "$IRCF" ! -type f ! -type d | head -1)" ] || { echo "ERROR: irc-framework tree missing or has non-regular files"; exit 1; }
[ ! -e "$IRCF/dist" ] || { echo "ERROR: irc-framework/dist present: its prepare script ran (delete $L)"; exit 1; }
[ -f "$IRCF/src/index.js" ] || { echo "ERROR: irc-framework src/index.js missing"; exit 1; }
( cd "$IRCF" && find . -type f -print0 ) | while IFS= read -r -d '' f; do
  f=${f#./}
  if [ "$f" = package.json ]; then
    python3 -c 'import json,sys; sys.exit(json.load(open(sys.argv[1])) != json.load(open(sys.argv[2])))' "$IRCF/$f" "$IG/$f" \
      || { echo "ERROR: irc-framework package.json differs from commit $IRC_FRAMEWORK_COMMIT"; exit 1; }
  elif [ ! -f "$IG/$f" ] || [ -L "$IG/$f" ]; then echo "ERROR: irc-framework file not in commit $IRC_FRAMEWORK_COMMIT: $f"; exit 1
  elif ! cmp -s "$IRCF/$f" "$IG/$f"; then echo "ERROR: irc-framework file differs from commit $IRC_FRAMEWORK_COMMIT: $f"; exit 1; fi
done
echo "OK IRC_FRAMEWORK $IRC_FRAMEWORK_COMMIT ($(find "$IRCF" -type f | wc -l) files match the commit)"
echo "OK THELOUNGE $THELOUNGE_VERSION (npm ci, lockfile integrity + pinned irc-framework tarball)"

# Prestium Translate (2.1): the Bergamot engine and Mozilla's English<->Russian models (thirdparty/versions.sh).
# Engine: bergamot-translator is in no Debian release and publishes no signed source tarball, and GitHub's
# tarballs leave out its submodules. The pinned commit is cloned with only the submodules the CPU build
# uses, each checked out at the commit the parent records (git checks the object ids), every one exported
# with "git archive" and appended into one tar whose SHA-256 is pinned. There is no signature to check: the
# pinned commit and BERGAMOT_TAR_SHA256 are the trust anchor. Hook 0210 builds the engine from this tar.
BG=$C/bergamot-translator-src
if [ ! -d "$BG/.git" ]; then rm -rf "$BG"; git clone -q https://github.com/browsermt/bergamot-translator.git "$BG"; fi
git -C "$BG" cat-file -e "$BERGAMOT_COMMIT^{commit}" 2>/dev/null || git -C "$BG" fetch -q origin
git -C "$BG" -c advice.detachedHead=false checkout -q -f "$BERGAMOT_COMMIT" && git -C "$BG" clean -qfdx
[ "$(git -C "$BG" rev-parse HEAD)" = "$BERGAMOT_COMMIT" ] || { echo "ERROR: bergamot-translator checkout is not $BERGAMOT_COMMIT"; exit 1; }
for m in $BERGAMOT_MODULES; do
  [ "$m" = . ] && continue
  parent=$(dirname "$m"); sub=$(basename "$m")
  while [ ! -e "$BG/$parent/.git" ]; do sub=$(basename "$parent")/$sub; parent=$(dirname "$parent"); done
  git -C "$BG/$parent" submodule -q update --init --checkout -f -- "$sub"
  [ "$(git -C "$BG/$m" rev-parse HEAD)" = "$(git -C "$BG/$parent" rev-parse "HEAD:$sub")" ] \
    || { echo "ERROR: bergamot-translator submodule $m is not at the commit its parent records"; exit 1; }
  git -C "$BG/$m" clean -qfdx
done
BT=$C/bergamot-translator-$BERGAMOT_COMMIT.tar
rm -f "$BT.tmp" "$BT.part"
for m in $BERGAMOT_MODULES; do
  if [ "$m" = . ]; then pre=bergamot-translator/; else pre=bergamot-translator/$m/; fi
  git -C "$BG/$m" archive --format=tar --prefix="$pre" HEAD > "$BT.part"
  if [ -s "$BT.tmp" ]; then tar -Af "$BT.tmp" "$BT.part"; else mv "$BT.part" "$BT.tmp"; fi
done
rm -f "$BT.part"; mv -f "$BT.tmp" "$BT"
pin BERGAMOT_TAR "$BT" "$BERGAMOT_TAR_SHA256"
# Models: scripts/translate-models.py checks Mozilla's content signature over the Remote Settings collection
# main/translations-models (certificate chain to the pinned AMO root), finds the signed record of each file
# (model, lex, vocab) of each pair and version, and downloads it with exactly that size and SHA-256; each
# SHA-256 must also be the one pinned in versions.sh. Then staged from a private copy (the cache can change).
TRW=$GNUPGHOME/translate; mkdir -m 700 "$TRW"
TRP=$(python3 -I "$TOP/scripts/translate-models.py" fetch "$C/translate-models" "enru:$TR_ENRU_VERSION" "ruen:$TR_RUEN_VERSION") \
  || { echo "ERROR: translation models: download or verification failed"; exit 1; }
[ "$(printf '%s\n' "$TRP" | grep -c '^PIN ')" = 6 ] || { echo "ERROR: translation models: expected 6 files"; exit 1; }
while read -r _ name got _ ver; do
  v=TR_${name}_SHA256; pinhash "TR_$name" "$got" "${!v}"
  p=$(echo "${name%_*}" | tr 'A-Z' 'a-z'); t=$(echo "${name#*_}" | tr 'A-Z' 'a-z')
  case $t in model) f=model.$p.intgemm.alphas.bin;; lex) f=lex.50.50.$p.s2t.bin;; vocab) f=vocab.$p.spm;; esac
  mkdir -p "$TRW/models/$p"; cp "$C/translate-models/$p-$ver/$f" "$TRW/models/$p/$f"
  echo "$got  models/$p/$f" >> "$TRW/SHA256SUMS"
done <<< "$TRP"
echo "$BERGAMOT_TAR_SHA256  bergamot-translator.tar" >> "$TRW/SHA256SUMS"

[ "$REPIN" = 1 ] && exit 0

# I2P reseed file, checked every time before use: SU3 format, allowed signer (StormyCloud or echelon3),
# RSA-4096/SHA-512 signature against i2pd's reseed certificates (thirdparty/keys/reseed/), routerInfo entries in the zip,
# and an age limit on the signed version timestamp. i2pd.conf [reseed] file= points at it; owner i2pd
# (2000) comes from perms.txt.
# 2.1: the repo ships its own copy (i2pseeds.su3, currently echelon3@mail.i2p; certificate in
# thirdparty/keys/reseed/). Builds prefer it, so they no longer depend on StormyCloud being up:
# the shipped file is signature-checked with its age only warned (refresh it in git when it gets old).
# 2.0 r14: the server rate-limits per IP (HTTP 429), so rebuilds and --resume runs kept failing. The last
# verified download is kept in the cache and reused, re-verified, when it was downloaded less than
# PRESTIUM_RESEED_REUSE_HOURS ago (default 24; 0 always downloads). If a download fails, a cached copy is
# used only if its signed version is at most 3 days old. Otherwise the build stops, as before.
# 2.1.2: before all of that, checki2p.com (scripts/reseed-checki2p.sh). Its file is NOT signature-checked
# here (by choice: only checki2p.com's status, then a format sanity check that keeps an error page or a
# truncated file out); i2pd checks it when it reseeds at boot ([reseed] verify = true: i2pd 3.0.0's
# Reseeder::ProcessSU3Stream refuses an su3 whose signer has no certificate in its reseed certificate
# directory or whose signature does not match). The repo file and the StormyCloud download below keep
# their signature check unchanged.
SU3=$TOP/config/includes.chroot/var/lib/i2pd/stormycloud-i2pseeds.su3
SU3LOCAL=$TOP/i2pseeds.su3
SU3URL=https://reseed.stormycloud.org/i2pseeds.su3
SU3C=$C/reseed/stormycloud-i2pseeds.su3; mkdir -p "$C/reseed"
SU3V="$TOP/config/includes.chroot/usr/local/lib/prestium/verify-su3"
SU3SIGNERS=admin@stormycloud.org,idk@stormycloud.org,echelon3@mail.i2p
su3ok(){ python3 "$SU3V" "$1" --max-age "$2" --signers "$SU3SIGNERS" "$TOP/thirdparty/keys/reseed"; }
su3okw(){ python3 "$SU3V" "$1" --warn-only-age --signers "$SU3SIGNERS" "$TOP/thirdparty/keys/reseed"; }
REUSE_H=${PRESTIUM_RESEED_REUSE_HOURS:-24}
case "$REUSE_H" in ''|*[!0-9]*) echo "ERROR: PRESTIUM_RESEED_REUSE_HOURS must be a whole number"; exit 1;; esac
rm -f "$SU3" "$SU3.part"
SU3STRICT=1; SU3FROM=
case "${PRESTIUM_RESEED_CHECKI2P:-1}" in 0|1) ;; *) echo "ERROR: PRESTIUM_RESEED_CHECKI2P must be 0 or 1"; exit 1;; esac
if [ "${PRESTIUM_RESEED_CHECKI2P:-1}" = 0 ]; then
  echo "RESEED checki2p.com skipped (PRESTIUM_RESEED_CHECKI2P=0)"
else
  CK=$(bash "$TOP/scripts/reseed-checki2p.sh" "$SU3.part") && SU3FROM=$(sed -n 's/^SOURCE //p' <<< "$CK" | tail -n 1)
  printf '%s\n' "$CK"
fi
if [ -n "$SU3FROM" ] && [ -s "$SU3.part" ]; then
  echo "OK RESEED using checki2p.com's copy of ${SU3FROM%% *} (status-checked and format-checked only; NOT signature-verified by the build)"
  SU3STRICT=none
elif [ -s "$SU3LOCAL" ]; then
  rm -f "$SU3.part"
  echo "OK RESEED no checki2p.com file; using the repo-shipped i2pseeds.su3 (signature-checked below)"
  cp "$SU3LOCAL" "$SU3.part"
  SU3STRICT=0
elif [ "$REUSE_H" -gt 0 ] && [ -s "$SU3C" ] && [ -n "$(find "$SU3C" -mmin -$((REUSE_H * 60)))" ] && su3ok "$SU3C" 14; then
  echo "OK RESEED reusing the copy verified $(date -u -r "$SU3C" +%FT%TZ) (under ${REUSE_H}h old)"
  cp "$SU3C" "$SU3.part"
else
  # reseed servers only answer I2P's reseed user agent; curl honours Retry-After, up to 25 min in all
  if curl -sfL --proto =https --proto-redir =https --retry 8 --retry-all-errors --retry-max-time 1500 -m 300 -A "Wget/1.11.4" \
      -o "$SU3.part" "$SU3URL"; then
    su3ok "$SU3.part" 14 || { rm -f "$SU3.part"; echo "ERROR: I2P reseed file $SU3URL failed verification"; exit 1; }
    cp "$SU3.part" "$SU3C.tmp" && mv -f "$SU3C.tmp" "$SU3C"
  else
    rm -f "$SU3.part"
    if [ -s "$SU3C" ] && su3ok "$SU3C" 3; then
      echo "WARN: cannot download $SU3URL; using the cached copy verified $(date -u -r "$SU3C" +%FT%TZ) (signed under 3 days ago)"
      cp "$SU3C" "$SU3.part"
    else
      echo "ERROR: cannot download the I2P reseed file $SU3URL and no verified copy under 3 days old is cached"; exit 1
    fi
  fi
fi
if [ "$SU3STRICT" = none ]; then
  echo "WARN RESEED the staged reseed file comes from checki2p.com and was NOT signature-verified by the build"
  SU3INFO="checki2p:${SU3FROM%% *} $(sha "$SU3.part") status-checked and format-checked only, NOT signature-verified by the build"
elif [ "$SU3STRICT" = 1 ]; then
  su3ok "$SU3.part" 14 || { rm -f "$SU3.part"; echo "ERROR: I2P reseed file failed verification"; exit 1; }
  SU3INFO="stormycloud-download $(sha "$SU3.part") signature-checked (verify-su3)"
else
  su3okw "$SU3.part" || { rm -f "$SU3.part"; echo "ERROR: repo-shipped i2pseeds.su3 failed verification"; exit 1; }
  SU3INFO="repo-i2pseeds.su3 $(sha "$SU3.part") signature-checked (verify-su3)"
fi
chmod 644 "$SU3.part"; mv -f "$SU3.part" "$SU3"

# stage for the hooks
rm -rf "$S"; mkdir -p "$S"
cp "$TBW/$TBF" "$S/tor-browser.tar.xz"; echo "$TB_VERSION" > "$S/tor-browser.version"; cp "$C/$FFF" "$S/firefox.tar.xz"; cp "$C/$NF" "$S/node.tar.xz"
cp "$FEW/$FEF" "$S/feather.zip"; echo "$FEATHER_VERSION" > "$S/feather.version"
cp "$I2W/$I2PDF" "$S/i2pd.deb"; echo "$I2PD_DEB_VERSION $I2PD_SHA256" > "$S/i2pd.version"
cp "$UBW/ublock-origin.xpi" "$S/ublock-origin.xpi"; echo "$UB_VERSION $UB_SHA256" > "$S/ublock-origin.version"
# 2.1.2 (review 2, M4): what was resolved, for the manifest (name version sha256 how)
{ echo "tor-browser $TB_VERSION $TB_SHA256 $([ "$TB_LATEST" = 1 ] && echo "newest (signature, floor $TB_MIN_VERSION)" || echo pinned)"
  echo "feather $FEATHER_VERSION $FEATHER_SHA256 $([ "$FEATHER_LATEST" = 1 ] && echo "newest (signature, floor $FEATHER_MIN_VERSION)" || echo pinned)"
  echo "ublock-origin $UB_VERSION $UB_SHA256 $([ "$UBLOCK_VERSION" = latest ] && echo "newest (Mozilla signature, floor $UBLOCK_MIN_VERSION)" || echo pinned)"
  echo "i2pd $I2PD_DEB_VERSION $I2PD_SHA256 pinned (SHA-256 only: PurpleI2P publishes no signature)"
  echo "i2p-reseed $SU3INFO"
} > "$S/resolved.txt"
cp "$TOP/scripts/amo-latest.py" "$TOP/thirdparty/keys/mozilla-amo-root.pem" "$S/"
# Prestium Translate: the source tar, the engine's own source (in this repository), the models, and the
# SHA-256 list hook 0210 checks (written from the pins above, not from the files)
mkdir -p "$S/translate"; cp -r "$TRW/models" "$TRW/SHA256SUMS" "$S/translate/"; cp "$BT" "$S/translate/bergamot-translator.tar"
cp "$TOP/thirdparty/translate/prestium-translate-engine.cpp" "$S/translate/"
echo "$BERGAMOT_COMMIT enru:$TR_ENRU_VERSION ruen:$TR_RUEN_VERSION" > "$S/translate/translate.version"
( cd "$S/translate" && sha256sum --strict --quiet -c SHA256SUMS ) || { echo "ERROR: staged Prestium Translate files do not match their pinned SHA-256"; exit 1; }
# 2.0 r7: re-check what was actually staged (closes the verify-then-copy gap)
for x in "tor-browser.tar.xz $TB_SHA256" "firefox.tar.xz $FF_SHA256" "node.tar.xz $NODE_SHA256" "feather.zip $FEATHER_SHA256" \
         "i2pd.deb $I2PD_SHA256" "ublock-origin.xpi $UB_SHA256"; do
  [ "$(sha "$S/${x%% *}")" = "${x#* }" ] || { echo "ERROR: staged ${x%% *} does not match its pinned or recorded SHA-256"; exit 1; }
done
# tar once per The Lounge version (node_modules has thousands of small files; slow on network filesystems)
LT="$C/thelounge-$THELOUNGE_VERSION.tar"
if [ ! -s "$LT" ] || [ ! -s "$LT.sha256" ] || [ "$L/.done" -nt "$LT" ]; then
  tar -C "$L" -cf "$LT.tmp" package.json package-lock.json node_modules && mv -f "$LT.tmp" "$LT"
  sha "$LT" > "$LT.sha256"
fi
cp "$LT" "$S/thelounge.tar"
[ "$(sha "$S/thelounge.tar")" = "$(cat "$LT.sha256")" ] || { echo "ERROR: cached The Lounge tar is corrupt (delete $LT)"; exit 1; }
echo "STAGED $S"; ls -la "$S"

#!/bin/bash
# 2.1.2 (review 2, M2): build.sh run again without --clean must not label another commit's chroot or
# image with this commit, and the ISO it names is the one this tree's binary stage made. The two
# blocks of build.sh run here on stand-in trees, with a stand-in git.
set -u; R=$(cd "$(dirname "$0")/.." && pwd); B=$R/build.sh; fail=0
ok(){ echo "OK   $1"; }; bad(){ echo "FAIL $1"; fail=1; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
awk '/^SRC_NOW=\$\(git rev-parse HEAD/{p=1} p{print} p&&/^fi$/{exit}' "$B" > "$T/prov.sh"
awk '/^ISO=$/{p=1} p{print} p && /^cat "\$OUT.sha256"$/{exit}' "$B" > "$T/iso.sh"
[ -s "$T/prov.sh" ] && [ -s "$T/iso.sh" ] && ok "build.sh has the provenance and image blocks" || bad "build.sh blocks not found"
mkdir -p "$T/bin"; printf '#!/bin/sh\n[ "$1 $2" = "rev-parse HEAD" ] && cat "$GITHEAD"\n' > "$T/bin/git"; chmod +x "$T/bin/git"
run(){ # $1 tree $2 commit [env...]: the provenance block
  local d=$1 c=$2; shift 2; echo "$c" > "$T/head"
  (cd "$d" && env PATH="$T/bin:$PATH" GITHEAD="$T/head" "$@" bash -eu "$T/prov.sh") >"$T/out" 2>&1; }
mkdir -p "$T/a"; run "$T/a" c1 && [ "$(cat "$T/a/.build/prestium-source")" = c1 ] && ok "a fresh tree records its commit" || bad "fresh tree: $(cat "$T/out")"
mkdir -p "$T/a/chroot"; touch "$T/a/.build/bootstrap"
run "$T/a" c1 && ok "same commit: the stages are reused" || bad "same commit refused: $(cat "$T/out")"
run "$T/a" c2 && bad "another commit's stages were reused" || { grep -q -- '--clean' "$T/out" && ok "another commit: refused, --clean asked for" || bad "refusal text: $(cat "$T/out")"; }
run "$T/a" c2 PRESTIUM_ALLOW_MIXED_SOURCE=1 && grep -q 'W: .*c1.*c2' "$T/out" && ok "PRESTIUM_ALLOW_MIXED_SOURCE=1 goes on with a warning" || bad "override: $(cat "$T/out")"
[ "$(cat "$T/a/.build/prestium-source")" = c1 ] && ok "the record keeps the stages' commit" || bad "record rewritten"
mkdir -p "$T/old/chroot" "$T/old/.build"; touch "$T/old/.build/bootstrap"
run "$T/old" c1 && bad "a tree with no record was reused" || ok "a tree built before the record needs --clean"
grep -q 'source_commit_of_build_stages: \$SRC_TREE' "$B" && ok "the manifest names the stages' commit when it differs" || bad "manifest lacks the stages' commit"
grep -q 'ls -t Prestium-' "$B" && bad "the old ISO glob (it matched \$OUT itself) is back" || ok "no ls -t glob over old images"
# the image block (the names as build.sh has them: OUT, and live-build's output for this image name)
OUTN=$(sed -n 's/^OUT=//p' "$B"); LBN=$(sed -n 's/^for f in \([^ ]*\) live-image-amd64.hybrid.iso; do \[ -f.*/\1/p' "$B")
[ -n "$OUTN" ] && [ -n "$LBN" ] && ok "image names: $OUTN, from live-build $LBN" || bad "image names not found in build.sh"
img(){ # $1 tree: run the image block (OUT, SRC_TREE, STAMP set as build.sh does)
  (cd "$1" && OUT=$OUTN SRC_TREE=c1 STAMP="$1/stamp" bash -eu "$T/iso.sh") >"$T/out" 2>&1; }
mk(){ rm -rf "$T/i"; mkdir -p "$T/i/.build"; touch -d '2020-01-01' "$T/i/stamp"; }
mk; echo old > "$T/i/$OUTN"
img "$T/i" && bad "an old image (no binary stage) was named this run's" || ok "no image from this run: refused, the old file is not relabelled"
mk; echo new > "$T/i/$LBN"; touch -d @0 "$T/i/$LBN"; touch "$T/i/.build/binary_iso"
img "$T/i" && [ "$(cat "$T/i/$OUTN")" = new ] && [ "$(sed -n 1p "$T/i/.build/prestium-image")" = c1 ] \
  && ok "the binary stage's image (dated SOURCE_DATE_EPOCH) is named and recorded" || bad "fresh image: $(cat "$T/out")"
(cd "$T/i" && sha256sum -c "$OUTN.sha256" >/dev/null) && ok "ISO sidecar matches the output" || bad "ISO sidecar mismatch"
touch -d '2020-01-01' "$T/i/.build/binary_iso"; touch "$T/i/stamp"
img "$T/i" && grep -q 'already done' "$T/out" && ok "a finished tree reuses its own recorded image" || bad "own image: $(cat "$T/out")"
echo swapped > "$T/i/$OUTN"
img "$T/i" && bad "an image that isn't the recorded one was reused" || ok "a changed image is not reused"
mk; touch -d '2020-01-01' "$T/i/.build/binary_iso"; touch "$T/i/stamp"; echo x > "$T/i/$OUTN"
img "$T/i" && bad "a finished tree without a record reused \$OUT" || ok "a finished tree without an image record is refused"
# resume: the chroot swap is checked step by step
grep -q 'mv chroot/chroot chroot.real && rm -rf chroot && mv chroot.real chroot' "$B" && bad "the unchecked mv && rm && mv chain is back" || ok "chroot swap undone step by step"
grep -q 'rm -rf --one-file-system chroot' "$B" && grep -q 'findmnt -rn -o TARGET' "$B" && ok "the swap refuses with mounts below chroot/ and stays on one filesystem" || bad "swap: no mount check"
grep -q 'if \[ -d chroot.real \] && \[ ! -e chroot \]; then mv chroot.real chroot; fi' "$B" && ok "an interrupted swap is completed on --resume" || bad "no recovery of chroot.real"
exit $fail

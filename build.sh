#!/bin/bash
# Prestium 2.1.2 quick_qubes: build Prestium-2.1.2-quick_qubes-amd64.iso (VM / Qubes OS guest) with live-build.
#   sudo ./build.sh            fetch+verify third-party software, lb config, lb build, checksum
#   sudo ./build.sh --resume   continue an interrupted build (keeps chroot and stage files)
#   sudo ./build.sh --clean    lb clean --purge first
# Host: Debian 13 (trixie) with live-build, debootstrap, squashfs-tools, xorriso, curl, gpg, gpgv,
# git, unzip, npm, cryptsetup-bin (veritysetup). On a non-amd64 host also qemu-user-static with a binfmt_misc entry for x86-64
# (flag F), so the amd64 chroot runs emulated. Output: ./Prestium-2.1.2-quick_qubes-amd64.iso and .sha256,
# SHA256SUMS, the .manifest, the .roothash (dm-verity) and the .packages list for a signed release (scripts/sign-release.sh).
set -euo pipefail
cd "$(dirname "$0")"
TOP=$(pwd)
OUT=Prestium-2.1.2-quick_qubes-amd64.iso
LOG=${PRESTIUM_BUILD_LOG:-$TOP/build.log}
[ "$(id -u)" = 0 ] || { echo "run as root (sudo)"; exit 1; }
MODE=${1:-}
# 2.0 r7: one build per tree. --resume removes live-build's own .lock, which is only safe while
# nothing else builds here, so hold an exclusive lock for the whole run (released on exit).
exec 9>"$TOP/.prestium-build.lock"
flock -n 9 || { echo "another build.sh is running in $TOP (lock $TOP/.prestium-build.lock)"; exit 1; }

# 2.1: the image's dm-verity hash tree is made on the build host (live-build's binary_dm-verity stage runs
# veritysetup outside the chroot, and hook 9010 checks the tree with it)
command -v veritysetup >/dev/null || { echo "veritysetup missing on the build host (apt install cryptsetup-bin)"; exit 1; }
command -v mcopy >/dev/null && command -v mtype >/dev/null || { echo "mtools missing on the build host (apt install mtools): hook 9020 locks the GRUB config in the EFI image"; exit 1; }
# 2.1 (Secure Boot): hook 9040 checks that shim, GRUB and the kernel are Debian's signed files
command -v sbverify >/dev/null || { echo "sbverify missing on the build host (apt install sbsigntool): hook 9040 checks the Secure Boot signatures"; exit 1; }

if [ "$(dpkg --print-architecture)" != amd64 ]; then
	[ -e /proc/sys/fs/binfmt_misc/qemu-x86_64 ] || { echo "non-amd64 host: register qemu-x86_64 in binfmt_misc (qemu-user-static)"; exit 1; }
fi

if [ "$MODE" = --clean ]; then lb clean --purge; rm -f .build/prestium-source .build/prestium-image; fi

# 2.1.2 (review 2, M2): provenance. live-build skips every stage whose stage file exists, so a tree
# built from another commit would carry that commit's chroot (hooks, packages) or even its finished
# image into this run's ISO, under this commit's name in the manifest. The commit the tree's stages
# were made from is kept in .build/prestium-source; a different commit needs --clean
# (PRESTIUM_ALLOW_MIXED_SOURCE=1 goes on anyway and the manifest names both commits).
SRC_NOW=$(git rev-parse HEAD 2>/dev/null || echo unknown)
SRC_TREE=$SRC_NOW
if [ -e .build/bootstrap ] || [ -d chroot ]; then
	SRC_TREE=$(cat .build/prestium-source 2>/dev/null || echo unrecorded)
	if [ "$SRC_TREE" != "$SRC_NOW" ]; then
		if [ "${PRESTIUM_ALLOW_MIXED_SOURCE:-0}" = 1 ]; then
			echo "W: this tree's build stages come from $SRC_TREE, the source is now $SRC_NOW (PRESTIUM_ALLOW_MIXED_SOURCE=1; the manifest records both)"
		else
			echo "this tree's build stages come from source $SRC_TREE, the source is now $SRC_NOW:"
			echo "live-build would reuse them. Run sudo ./build.sh --clean (or PRESTIUM_ALLOW_MIXED_SOURCE=1, recorded in the manifest)."
			exit 1
		fi
	fi
else
	mkdir -p .build; echo "$SRC_NOW" > .build/prestium-source
fi
# only an image made by this run (or this tree's own finished image, below) is named and checksummed
STAMP=$(mktemp "$TOP/.prestium-build-start.XXXXXX"); trap 'rm -f "$STAMP"' EXIT

# 2.1: the GRUB superuser's password hash for the locked boot menu (hook 9020): PRESTIUM_GRUB_PASSWORD_HASH,
# or the gitignored file grub-password.pbkdf2 (PRESTIUM_GRUB_PASSWORD_FILE), made with scripts/grub-pbkdf2.py.
# Neither: hook 9020 locks the menu with a random password nobody knows (a warning, not an error).
GPF=${PRESTIUM_GRUB_PASSWORD_FILE:-$TOP/grub-password.pbkdf2}
if [ -z "${PRESTIUM_GRUB_PASSWORD_HASH:-}" ] && [ -f "$GPF" ]; then
	PRESTIUM_GRUB_PASSWORD_HASH=$(tr -d '[:space:]' < "$GPF")
fi
if [ -n "${PRESTIUM_GRUB_PASSWORD_HASH:-}" ]; then
	python3 -I scripts/grub-pbkdf2.py --check "$PRESTIUM_GRUB_PASSWORD_HASH" || { echo "PRESTIUM_GRUB_PASSWORD_HASH / $GPF: not a grub.pbkdf2.sha512 hash (scripts/grub-pbkdf2.py)"; exit 1; }
	export PRESTIUM_GRUB_PASSWORD_HASH
else
	echo "W: no GRUB password hash: the boot menu will be locked with a random password (see BUILDING.md)"
fi

# 1. third-party software (signature + pinned SHA-256), staged for the chroot hooks
CACHE=${PRESTIUM_CACHE:-$TOP/cache/thirdparty}
PRESTIUM_CACHE=$CACHE scripts/fetch-thirdparty.sh

# 2. the hooks need a resolver while the chroot is built; Prestium's own resolv.conf
#    (nameserver 127.0.0.1) is put back by live-build at the end of the chroot stage
install -D -m 644 /etc/resolv.conf config/includes.chroot/usr/share/prestium/build/host-resolv.conf

# 2b. Python bytecode left by running the tests (gitignored) must not reach the image: the
#     Browser Updater's root helper would read a stale browser_update.pyc
find config/includes.chroot -name __pycache__ -type d -prune -exec rm -rf {} +
find config/includes.chroot -name '*.pyc' -type f -delete

# 3. configure + build
# 2.1 (security audit): one timestamp for the build (file dates, the recorded build date): the source
# commit's time unless given. With PRESTIUM_SNAPSHOT (auto/config) the Debian packages are fixed too.
# The image is not bit-for-bit reproducible yet (live-build, squashfs and the third-party apt repos).
if [ -z "${SOURCE_DATE_EPOCH:-}" ]; then
	SOURCE_DATE_EPOCH=$(git log -1 --format=%ct 2>/dev/null || date -u +%s)
fi
export SOURCE_DATE_EPOCH
lb config >/dev/null
if [ "$MODE" = --resume ]; then
	rm -f .lock
	# an earlier --resume stopped between its two renames below: the real chroot is chroot.real
	if [ -d chroot.real ] && [ ! -e chroot ]; then mv chroot.real chroot; fi
	# The installer and binary stages swap the real chroot into chroot/chroot (outer = bootstrap copy,
	# marked chroot_for_installer.cache or chroot.cache). live-build re-runs installer_chroot on every
	# "lb build" (it removes that stage file itself), and on a swapped tree that deletes the real chroot.
	# So undo an interrupted swap first and let binary_chroot redo it.
	if [ -d chroot/chroot ] && { [ -e chroot/chroot_for_installer.cache ] || [ -e chroot/chroot.cache ]; }; then
		for m in chroot/chroot/dev/pts chroot/chroot/proc chroot/chroot/sys chroot/chroot/dev chroot/dev/pts chroot/proc chroot/sys chroot/dev; do
			mountpoint -q "$m" && { umount -R "$m" || umount -R -l "$m"; } || true
		done
		# 2.1.2 (review 2, M2): step by step, each one checked (in an && list set -e stops nothing but
		# the last command). rm -rf must not reach into a mount still below chroot/ (a bind of /dev).
		if findmnt -rn -o TARGET | grep -q "^$(pwd -P)/chroot\(/\|\$\)"; then
			echo "something is still mounted below $(pwd -P)/chroot; unmount it, then --resume again"; exit 1
		fi
		[ ! -e chroot.real ] || { echo "chroot.real is in the way (an earlier interrupted swap?): check it, then --resume again"; exit 1; }
		mv chroot/chroot chroot.real
		rm -rf --one-file-system chroot
		[ ! -e chroot ] || { echo "could not remove the outer chroot (the real one is in chroot.real)"; exit 1; }
		mv chroot.real chroot
		rm -f .build/installer_chroot .build/binary_chroot .build/binary_rootfs
		# the configuration stage files then describe the discarded outer chroot, not the real one
		for s in apt archives debianchroot dpkg hostname hosts resolv sysv-rc tmpfs; do rm -f ".build/chroot_$s"; done
	fi
	# an interrupted bootstrap stage cannot be continued: start the chroot again (debs are cached)
	if [ ! -e .build/bootstrap ] && [ -d chroot ]; then rm -rf chroot; fi
	# live-build appends the package lists to chroot/root/packages.chroot: rebuild it from the
	# current lists when the install pass has not finished (a changed list would otherwise keep old names)
	if [ ! -e .build/chroot_install-packages.install ]; then
		rm -f .build/chroot_package-lists.install chroot/root/packages.chroot
	fi
	# mounts do not survive a reboot: let live-build mount them again
	for s in chroot_devpts chroot_proc chroot_selinuxfs chroot_sysfs chroot_tmpfs; do rm -f ".build/$s"; done
	if [ -d chroot/var/lib/dpkg ] && [ -n "$(ls -A chroot/var/lib/dpkg/updates 2>/dev/null)" ]; then
		mount -t proc proc chroot/proc; mount --bind /dev chroot/dev; mount -t sysfs sysfs chroot/sys
		chroot chroot dpkg --configure -a || true
		umount chroot/sys chroot/dev chroot/proc
	fi
fi
# 2.0 r15/r16: "lb build" split into its stages so the final apt sources go in after the chroot stage.
# They use the packages' own keyrings (signed-by /usr/share/keyrings/...); live-build's build-time lists for the
# same repositories use its trusted.gpg.d keys, and with both present apt refuses to run ("Conflicting values set
# for option Signed-By"). r16: the final files carry the build-time lists' names (prestium-tor.list,
# prestium-librewolf.list), so whenever live-build re-adds its lists (a --resume, or
# "lb binary" configuring its tool chroot, which may be a full copy of the image chroot) it overwrites them
# instead of adding a second entry. Final copies left from an earlier run are removed first, and the older
# names (r14 and earlier) too; they are installed again once the chroot stage is complete.
# 2.1.2 (review 2, M2): an image left under live-build's output names without a finished binary stage
# is not this tree's: remove it so it can't be taken for this run's
if [ ! -e .build/binary_iso ]; then rm -f Prestium-2.1.2-quick_qubes-amd64.hybrid.iso live-image-amd64.hybrid.iso; fi
run_lb(){ lb "$@" 2>&1 | tee -a "$LOG"; [ "${PIPESTATUS[0]}" = 0 ] || { echo "lb $* failed, see $LOG"; exit 1; }; }
APTF=config/includes.chroot/usr/share/prestium/build/apt
SLD=chroot/etc/apt/sources.list.d
if [ -d "$SLD" ]; then
	# 2.1: also the final list of the removed i2pd apt repository, left in a chroot built before it was removed
	rm -f "$SLD/tor.list" "$SLD/librewolf.sources" "$SLD/prestium-i2pd.list"
	for f in "$APTF"/*; do
		t="$SLD/$(basename "$f")"
		if [ -e "$t" ] && grep -q 'signed-by=/usr/share/keyrings/' "$t"; then rm -f "$t"; fi
	done
fi
# PRE-5: "lb bootstrap" on a tree that already has its chroot (a --resume, or build.sh run again
# without --clean) must not replace it. Its bootstrap_cache step restores cache/bootstrap over
# chroot/ (rm -rf chroot) whenever that cache exists and its "restore" stage file does not, and a
# fresh build never writes that file (it saves the cache, nothing to restore). The chroot stage's own
# stage files then skip the package install, so the image was the bare bootstrap (lb binary failed
# at binary_linux-image: no vmlinuz). The bootstrap stage is done: mark the restore done too.
if [ -e .build/bootstrap ] && [ -d chroot/etc ] && [ -d cache/bootstrap ]; then
	touch .build/bootstrap_cache.restore
fi
run_lb bootstrap
# security review F-06: the build-time keys of the Tor Project and LibreWolf repositories are not put in
# /etc/apt/trusted.gpg.d (where live-build installs config/archives/*.key*), because apt trusts a key
# there for every source, Debian's included. They go to /etc/apt/keyrings/, and each build-time list
# names its own keyring with signed-by. They stay there (no list uses them in the image; the final
# lists use the packages' keyrings in /usr/share/keyrings).
ls config/archives/*.key* >/dev/null 2>&1 && { echo "config/archives has a .key file: live-build would trust it for every source (F-06)"; exit 1; }
# PRE-5: also into live-build's bootstrap cache. "lb installer" (installer_chroot) and "lb binary"
# (binary_chroot) build their tool chroot from a fresh copy of cache/bootstrap and run
# "chroot_archives chroot install" there, which copies config/archives/*.list.chroot and runs apt-get
# update: without the keyrings in that copy apt refused both repositories ("Failed to parse keyring
# /etc/apt/keyrings/prestium-*.gpg", "not signed") and the build stopped after the chroot stage.
# Every run (a --resume too), since an older cache/bootstrap lacks them.
for root in chroot cache/bootstrap; do
	[ -d "$root/etc/apt" ] || continue
	install -d -m 755 "$root/etc/apt/keyrings"
	install -m 644 config/apt-keyrings/prestium-tor.gpg config/apt-keyrings/prestium-librewolf.gpg "$root/etc/apt/keyrings/"
	rm -f "$root"/etc/apt/trusted.gpg.d/prestium-*.key.chroot.gpg "$root"/etc/apt/trusted.gpg.d/prestium-*.key.chroot.asc
done
[ -s chroot/etc/apt/keyrings/prestium-tor.gpg ] || { echo "no chroot to put the apt keyrings in"; exit 1; }
run_lb chroot
if ls chroot/etc/apt/trusted.gpg.d/prestium-* >/dev/null 2>&1; then echo "a Prestium key is in trusted.gpg.d (F-06)"; exit 1; fi
for f in config/archives/*.list.chroot; do
	[ ! -e "chroot/etc/apt/sources.list.d/$(basename "$f" .chroot)" ] || { echo "build-time apt list $(basename "$f" .chroot) still in the chroot"; exit 1; }
done
install -m 644 "$APTF"/* chroot/etc/apt/sources.list.d/
# PRE-5: the tool chroots of the next two stages are copies of cache/bootstrap (see above)
if [ ! -s cache/bootstrap/etc/apt/keyrings/prestium-tor.gpg ] || [ ! -s cache/bootstrap/etc/apt/keyrings/prestium-librewolf.gpg ]; then
	echo "cache/bootstrap lacks the apt keyrings: lb installer and lb binary would fail (PRE-5)"; exit 1
fi
run_lb installer
if ls chroot/etc/apt/trusted.gpg.d/prestium-* >/dev/null 2>&1; then echo "a Prestium key is in trusted.gpg.d (F-06)"; exit 1; fi
run_lb binary
run_lb source   # no-op unless sources are enabled (same stages as "lb build")

# 4. name + checksum
# 2.1.2 (review 2, M2): only the image this tree's binary stage made. live-build sets the ISO's date
# to SOURCE_DATE_EPOCH, so its stage file .build/binary_iso (written right after the image) tells
# whether that happened in this run. The old "ls -t" glob also matched $OUT itself and older images.
ISO=
for f in Prestium-2.1.2-quick_qubes-amd64.hybrid.iso live-image-amd64.hybrid.iso; do [ -f "$f" ] && { ISO=$f; break; }; done
# Hash the same output once for provenance, its sidecar, and the release checksum list.
if [ -n "$ISO" ] && [ -e .build/binary_iso ]; then
	# made in this run, or by an earlier run of this same tree (source checked above) that stopped before this step
	mv -f "$ISO" "$OUT"
	ISO_SUM=$(sha256sum "$OUT")
	{ echo "$SRC_TREE"; echo "${ISO_SUM%% *}"; } > .build/prestium-image
elif [ -e .build/binary_iso ] && [ ! .build/binary_iso -nt "$STAMP" ] && [ -f "$OUT" ] && [ -f .build/prestium-image ] &&
     [ "$(sed -n 1p .build/prestium-image)" = "$SRC_TREE" ]; then
	ISO_SUM=$(sha256sum "$OUT")
	[ "$(sed -n 2p .build/prestium-image)" = "${ISO_SUM%% *}" ] || { echo "$OUT does not match this tree's recorded SHA-256"; exit 1; }
	echo "live-build's binary stage was already done in this tree: $OUT is the image it made (source $SRC_TREE)"
else
	echo "no ISO produced by this run (a finished tree with no record of its image? run sudo ./build.sh --clean)"; exit 1
fi
printf '%s\n' "$ISO_SUM" > "$OUT.sha256"
cat "$OUT.sha256"

# 5. 2.1 (security audit): release files. SHA256SUMS (the ISO and its manifest) is what a release is
#    signed over: scripts/sign-release.sh KEYID (run as the person holding the release key, not root)
#    writes SHA256SUMS.asc. The manifest records what went into the image.
MAN=${OUT%.iso}.manifest
PKGS=${OUT%.iso}.packages
# 2.1: the dm-verity root hash of the live image (hook 9010 put it on every boot entry's command line).
# It is in SHA256SUMS, so a signed release also signs the hash the boot menu must carry.
ROOTHASH=${OUT%.iso}.roothash
grep -qxE '[0-9a-f]{64}' prestium-roothash.tmp 2>/dev/null || { echo "no dm-verity root hash from hook 9010"; exit 1; }
{ cat prestium-roothash.tmp; echo; } > "$ROOTHASH"   # rewritten by hook 9010 whenever the binary stage runs
TP=config/includes.chroot/usr/src/prestium-thirdparty
. thirdparty/versions.sh
for f in live-image-amd64.packages chroot.packages.live; do [ -s "$f" ] && { cp -f "$f" "$PKGS"; break; }; done
{
	echo "# Prestium image manifest (written by build.sh)"
	echo "image: $OUT"
	echo "image_sha256: ${ISO_SUM%% *}"
	echo "image_bytes: $(stat -c %s "$OUT")"
	echo "build_date_utc: $(date -u -d "@$(cat chroot/usr/share/prestium/build-date 2>/dev/null || date -u +%s)" '+%Y-%m-%dT%H:%M:%SZ')"
	echo "source_commit: $SRC_NOW$(git diff --quiet HEAD 2>/dev/null || echo ' (with local changes)')"
	[ "$SRC_TREE" = "$SRC_NOW" ] || echo "source_commit_of_build_stages: $SRC_TREE (PRESTIUM_ALLOW_MIXED_SOURCE=1: parts of the image come from this commit)"
	echo "boot_menu_lock: $(cat prestium-bootlock.tmp 2>/dev/null || echo unknown) (GRUB superuser; isolinux without options)"
	echo "dm_verity_root_hash: $(cat "$ROOTHASH") (live/filesystem.squashfs, sha256, 4096-byte blocks)"
	echo "debian: trixie, $(grep -c . "$PKGS" 2>/dev/null || echo 0) packages (see $PKGS)"
	echo "tor_browser: $(cat "$TP/tor-browser.version" 2>/dev/null || echo unknown) sha256 $(sha256sum "$TP/tor-browser.tar.xz" 2>/dev/null | cut -c1-64)"
	echo "firefox_local: $FF_VERSION sha256 $FF_SHA256"
	echo "nodejs: $NODE_VERSION sha256 $NODE_SHA256"
	echo "thelounge: $THELOUNGE_VERSION"
	echo "translate: bergamot-translator $BERGAMOT_COMMIT, models en-ru $TR_ENRU_VERSION ru-en $TR_RUEN_VERSION (Mozilla, signed Remote Settings records; pinned in thirdparty/versions.sh)"
	echo "feather: $(cat "$TP/feather.version" 2>/dev/null || echo unknown) sha256 $(sha256sum "$TP/feather.zip" 2>/dev/null | cut -c1-64)"
	# 2.1.2 (review 2, M4): uBlock Origin too, and how each was chosen (pinned, or newest above its floor)
	echo "ublock_origin: $(cat "$TP/ublock-origin.version" 2>/dev/null || echo unknown)"
	sed 's/^/third_party_resolved: /' "$TP/resolved.txt" 2>/dev/null || echo "third_party_resolved: unknown"
	echo "apt (installed at build time, signed repositories): tor $(chroot chroot dpkg-query -W -f '${Version}' tor 2>/dev/null), i2pd $(chroot chroot dpkg-query -W -f '${Version}' i2pd 2>/dev/null), librewolf $(chroot chroot dpkg-query -W -f '${Version}' librewolf 2>/dev/null)"
} > "$MAN"
{
	printf '%s\n' "$ISO_SUM"
	sha256sum "$MAN" "$ROOTHASH" $( [ -s "$PKGS" ] && echo "$PKGS" )
} > SHA256SUMS
rm -f SHA256SUMS.asc     # an old signature never covers a new build
echo "release files: SHA256SUMS $MAN $ROOTHASH ${PKGS} (sign with: scripts/sign-release.sh KEYID)"

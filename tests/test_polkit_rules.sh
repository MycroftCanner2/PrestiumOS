#!/bin/bash
# 2.1.2 (review 2, M5, L13): Prestium's polkit rules, evaluated with node against a stand-in polkit object:
# mounts through udisks only for the listed filesystem types, VeraCrypt's unlock and mount still allowed,
# no i2pd restart for "user", NetworkManager's allow-list unchanged.
set -u; R=$(cd "$(dirname "$0")/.." && pwd); D=$R/config/includes.chroot/etc/polkit-1/rules.d; fail=0
ok(){ echo "OK   $1"; }; bad(){ echo "FAIL $1"; fail=1; }
S=$R/config/includes.chroot/etc/sudoers.d/prestium-power
grep -v '^#' "$S" | grep -q 'i2pd' && bad "sudoers still lets user restart i2pd" || ok "sudoers: no i2pd restart"
grep -v '^//' "$D/49-prestium-power.rules" | grep -q 'i2pd\|manage-units' && bad "polkit: manage-units/i2pd still granted" || ok "polkit: no manage-units grant"
grep -q 'systemctl restart i2pd' "$R/config/includes.chroot/usr/local/bin/prestium-torrents" && bad "prestium-torrents still tells the user to run systemctl restart i2pd" || ok "prestium-torrents: no systemctl hint"
command -v node >/dev/null || { echo "SKIP node missing: rules not evaluated"; exit $fail; }
node - "$D" <<'JS' || fail=1
const fs = require("fs"), path = require("path"), D = process.argv[2];
const rules = [];
const polkit = { Result: { YES: "yes", NO: "no", AUTH_ADMIN: "auth_admin", NOT_HANDLED: undefined },
                 addRule: f => rules.push(f), log: () => {} };
for (const f of fs.readdirSync(D).sort()) new Function("polkit", fs.readFileSync(path.join(D, f), "utf8"))(polkit);
const user = { user: "user", local: true, active: true }, other = { user: "amnesia", local: true, active: true };
function decide(id, details, subj) {
  const a = { id: id, lookup: k => (details || {})[k] };
  for (const r of rules) { const x = r(a, subj || user); if (x !== undefined) return x; }
  return "default"; }
let bad = 0; const t = (c, m) => { console.log((c ? "OK   " : "FAIL ") + m); if (!c) bad = 1; };
const U = "org.freedesktop.udisks2.";
for (const ty of ["vfat", "exfat", "ntfs", "ext4", "iso9660", "udf"])
  t(decide(U + "filesystem-mount-system", { "id.type": ty }) === "yes", "VeraCrypt/internal mount of " + ty + ": allowed");
for (const ty of ["btrfs", "xfs", "f2fs", "hfsplus", "squashfs", "nilfs2", "jfs"]) {
  t(decide(U + "filesystem-mount", { "id.type": ty }) === "no", "removable mount of " + ty + ": refused");
  t(decide(U + "filesystem-mount-system", { "id.type": ty }) === "no", "internal/VeraCrypt mount of " + ty + ": refused"); }
t(decide(U + "filesystem-mount", { "id.type": "btrfs" }, other) === "no", "the type limit holds for any user");
t(decide(U + "filesystem-mount", { "id.type": "vfat" }) === "default", "removable vfat: Debian's default (allow_active)");
t(decide(U + "encrypted-unlock-system", {}) === "yes", "VeraCrypt unlock on internal disks: allowed");
t(decide(U + "loop-setup", {}) === "yes", "VeraCrypt file containers (loop-setup): allowed");
t(decide(U + "encrypted-unlock-system", {}, other) === "default", "another user: not granted");
t(decide("org.freedesktop.systemd1.manage-units", { unit: "i2pd.service", verb: "restart" }) === "default", "i2pd restart: not granted (admin auth)");
t(decide("org.freedesktop.login1.power-off", {}) === "yes", "power-off: allowed");
t(decide("org.freedesktop.NetworkManager.settings.modify.system", {}) === "yes", "NetworkManager: saving network connections still allowed (nm-applet)");
t(decide("org.freedesktop.NetworkManager.wifi.share.open", {}) === "default", "NetworkManager hotspot: not granted");
process.exit(bad);
JS
exit $fail

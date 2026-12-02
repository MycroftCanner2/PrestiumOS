#!/usr/bin/python3
"""2.0 r10: unit tests of prestium-mac-guard's policy (no NetworkManager needed)."""
import importlib.machinery, importlib.util, os, unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "includes.chroot",
                   "usr", "local", "sbin", "prestium-mac-guard")
loader = importlib.machinery.SourceFileLoader("macguard", SRC)
spec = importlib.util.spec_from_loader("macguard", loader)
g = importlib.util.module_from_spec(spec); loader.exec_module(g)
from gi.repository import GLib

REAL = "00:11:22:33:44:55"

class Policy(unittest.TestCase):
    def test_default_ok(self):
        self.assertEqual(g.mac_violations({"connection": {"id": "x"}, "802-11-wireless": {"ssid": b"x"}}), [])

    def test_preserve_random_ok(self):
        for v in ("preserve", "random", "PRESERVE"):
            self.assertEqual(g.mac_violations({"802-3-ethernet": {"assigned-mac-address": v}}), [])

    def test_permanent_refused(self):
        self.assertTrue(g.mac_violations({"802-3-ethernet": {"assigned-mac-address": "permanent"}}))

    def test_explicit_and_stable_refused(self):
        for v in (REAL, "stable", "aa:bb:cc:dd:ee:ff"):
            self.assertTrue(g.mac_violations({"802-11-wireless": {"assigned-mac-address": v}}), v)

    def test_legacy_cloned_bytes_refused(self):
        self.assertTrue(g.mac_violations({"802-3-ethernet": {"cloned-mac-address": [0, 17, 34, 51, 68, 85]}}))

    def test_legacy_randomization_never(self):
        self.assertTrue(g.mac_violations({"802-11-wireless": {"mac-address-randomization": 1}}))

    def test_mask_refused(self):
        self.assertTrue(g.mac_violations({"802-3-ethernet": {"assigned-mac-address": "random",
                                                              "generate-mac-address-mask": "FE:FF:FF:00:00:00"}}))

    def test_fixed_settings_clean(self):
        bad = {"802-3-ethernet": {"assigned-mac-address": "permanent", "cloned-mac-address": [1] * 6},
               "connection": {"id": "w"}}
        self.assertEqual(g.mac_violations(g.fixed_settings(bad)), [])

    def test_real_mac_detection(self):
        self.assertTrue(g.is_real_mac(REAL.upper(), REAL))
        self.assertFalse(g.is_real_mac("02:11:22:33:44:56", REAL))
        self.assertFalse(g.is_real_mac("00:00:00:00:00:00", "00:00:00:00:00:00"))
        self.assertFalse(g.is_real_mac("", ""))

    def test_nft_rules(self):
        r = g.nft_rules("wlp2s0", REAL.upper())
        self.assertIn('hook egress device "wlp2s0"', r)
        self.assertIn("ether saddr 00:11:22:33:44:55 counter drop", r)
        for bad in (("eth0; flush ruleset", REAL), ("eth0", "x"), ("", REAL)):
            with self.assertRaises(ValueError):
                g.nft_rules(*bad)

    def test_repaired_variant_keeps_secrets(self):
        raw = GLib.Variant("a{sa{sv}}", {
            "connection": {"id": GLib.Variant("s", "Home"), "type": GLib.Variant("s", "802-11-wireless")},
            "802-11-wireless": {"ssid": GLib.Variant("ay", b"Home"),
                                "assigned-mac-address": GLib.Variant("s", "permanent"),
                                "cloned-mac-address": GLib.Variant("ay", bytes(6))},
            "802-11-wireless-security": {"key-mgmt": GLib.Variant("s", "wpa-psk")}})
        sec = GLib.Variant("a{sa{sv}}", {"802-11-wireless-security": {"psk": GLib.Variant("s", "hunter22")}})
        out = g.repaired_variant(raw, [sec]).unpack()
        self.assertEqual(out["802-11-wireless"]["assigned-mac-address"], "preserve")
        self.assertNotIn("cloned-mac-address", out["802-11-wireless"])
        self.assertEqual(out["802-11-wireless-security"]["psk"], "hunter22")
        self.assertEqual(out["802-11-wireless-security"]["key-mgmt"], "wpa-psk")
        self.assertEqual(out["connection"]["id"], "Home")
        self.assertEqual(g.mac_violations(out), [])
        # and it can be wrapped as Update's argument
        GLib.Variant.new_tuple(g.repaired_variant(raw, [sec]))

    # 2.1.2 (PRE-13 L2, amended): shared mode only; IPv6 is not the guard's business any more
    def test_ip_policy(self):
        self.assertFalse(hasattr(g, "ipv6_violations"), "the guard checks IPv6 again")
        self.assertEqual(g.shared_violations({"ipv4": {"method": "auto"}, "ipv6": {"method": "auto"}}), [])
        for m in ("auto", "dhcp", "link-local", "manual", "ignore", "disabled"):
            self.assertEqual(g.shared_violations({"ipv6": {"method": m}}), [], m)
        self.assertTrue(g.shared_violations({"ipv4": {"method": "shared"}}))
        self.assertTrue(g.shared_violations({"ipv6": {"method": "shared"}}))
        lo = {"connection": {"type": "loopback"}, "ipv4": {"method": "shared"}}
        self.assertEqual(g.shared_violations(lo), [])
        # NetworkManager's boot-time wired connection: nothing to fix, fixed_settings changes nothing
        wired = {"connection": {"id": "Wired connection 1", "type": "802-3-ethernet"},
                 "ipv4": {"method": "auto"}, "ipv6": {"method": "auto", "addr-gen-mode": 1}}
        self.assertEqual(g.mac_violations(wired) + g.shared_violations(wired), [])
        self.assertEqual(g.fixed_settings(wired, macs=False), wired)
        bad = {"ipv4": {"method": "shared"}, "ipv6": {"method": "manual", "addresses": [1], "gateway": "fe80::1"}}
        f = g.fixed_settings(bad)
        self.assertEqual(f["ipv4"]["method"], "auto")
        self.assertEqual(f["ipv6"], {"method": "manual", "addresses": [1], "gateway": "fe80::1"})   # untouched
        self.assertEqual(bad["ipv4"]["method"], "shared")   # a copy
        f = g.fixed_settings({"ipv6": {"method": "shared", "addresses": [1]}})
        self.assertEqual(f["ipv6"], {"method": "disabled"})   # shared IPv6: a non-sharing value
        raw = GLib.Variant("a{sa{sv}}", {
            "connection": {"id": GLib.Variant("s", "x"), "type": GLib.Variant("s", "802-3-ethernet")},
            "802-3-ethernet": {"assigned-mac-address": GLib.Variant("s", "permanent")},
            "ipv4": {"method": GLib.Variant("s", "shared")},
            "ipv6": {"method": GLib.Variant("s", "auto"), "address-data": GLib.Variant("aa{sv}", [])}})
        out = g.repaired_variant(raw).unpack()
        self.assertEqual((out["ipv4"]["method"], out["ipv6"]["method"]), ("auto", "auto"))
        self.assertIn("address-data", out["ipv6"])
        self.assertEqual(out["802-3-ethernet"]["assigned-mac-address"], "preserve")
        # nomacspoof: shared mode fixed, MAC settings left as they are
        out = g.repaired_variant(raw, macs=False).unpack()
        self.assertEqual(out["802-3-ethernet"]["assigned-mac-address"], "permanent")
        self.assertEqual(out["ipv4"]["method"], "auto")

    # 2.1.2: IPv6 is the firewall's job, not the guard's: ferm's ip6 table and the early drop-all keep
    # every interface (ones NetworkManager brings up later too) closed to IPv6
    def test_ipv6_blocked_by_the_firewall(self):
        root = os.path.join(os.path.dirname(SRC), "..", "..", "..")
        ferm = open(os.path.join(root, "etc", "ferm", "ferm.conf")).read()
        v6 = ferm[ferm.index("domain ip6 {"):]
        for c in ("INPUT", "FORWARD", "OUTPUT"):
            body = v6[v6.index("chain %s {" % c):]
            body = body[:body.index("}")]
            self.assertIn("policy DROP;", body, c)
            accepts = [l.strip() for l in body.splitlines() if "ACCEPT" in l]
            self.assertTrue(all(l == "mod state state (ESTABLISHED) ACCEPT;" for l in accepts), (c, accepts))
            self.assertNotIn("interface", body, c)   # no per-interface exception
        early = open(os.path.join(root, "usr", "local", "sbin", "prestium-firewall-early")).read()
        self.assertIn("for t in iptables-legacy ip6tables-legacy; do", early)
        for c in ("INPUT", "OUTPUT", "FORWARD"):
            self.assertIn("$t -w -P %s DROP" % c, early)
        self.assertIn("ExecStop=/usr/local/sbin/prestium-firewall-early",
                      open(os.path.join(root, "etc", "systemd", "system", "ferm.service.d", "prestium-failclosed.conf")).read())

class XenPV(unittest.TestCase):
    """quick_qubes: a Xen paravirtual card (Qubes OS) keeps its host-assigned address."""
    def setUp(self):
        import tempfile
        self.t = tempfile.mkdtemp()
        def card(name, bus, addr=None):
            os.makedirs(os.path.join(self.t, "bus", bus), exist_ok=True)
            d = os.path.join(self.t, "devices", name)
            os.makedirs(d)
            os.symlink(os.path.join(self.t, "bus", bus), os.path.join(d, "subsystem"))
            os.makedirs(os.path.join(self.t, "class", "net", name))
            os.symlink(d, os.path.join(self.t, "class", "net", name, "device"))
            with open(os.path.join(self.t, "class", "net", name, "address"), "w") as f:
                f.write((addr or "52:54:00:12:34:56") + "\n")
        card("eth0", "xen", "00:16:3e:5e:6c:0a"); card("enp1s0", "pci")
        card("eth1", "xen", "00:16:3e:12:34:56"); card("eth2", "xen", "00:16:3E:5E:6C:0B")
        os.makedirs(os.path.join(self.t, "class", "net", "lo"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.t)

    def test_xen_card(self):
        self.assertTrue(g.host_assigned_mac("eth0", self.t))
        self.assertTrue(g.host_assigned_mac("eth2", self.t))     # upper case in sysfs is still Qubes' range

    def test_xen_card_outside_qubes_range(self):
        # security review F-09: another Xen host's address (XCP-ng, bridged) is not exempt
        self.assertFalse(g.host_assigned_mac("eth1", self.t))

    def test_pci_and_virtual_cards(self):
        self.assertFalse(g.host_assigned_mac("enp1s0", self.t))
        self.assertFalse(g.host_assigned_mac("lo", self.t))
        self.assertFalse(g.host_assigned_mac("missing0", self.t))

    def test_bad_names(self):
        for n in ("", None, "../xen", "eth0/../../x", "a" * 16):
            self.assertFalse(g.host_assigned_mac(n, self.t), n)

if __name__ == "__main__":
    unittest.main(verbosity=1)

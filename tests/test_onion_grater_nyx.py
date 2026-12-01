#!/usr/bin/env python3
"""2.1.1 (PRE-13 L3): onion-grater's Nyx profile is an allowlist. What Nyx 2.1 (stem 1.8) asks for at
start and in its panels passes; addresses, guards, stream and address-map events, onion services and
the config text don't. (Nyx itself is not run here: the commands are the ones it sends.)"""
import os, types, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "config", "includes.chroot")
src = open(os.path.join(ROOT, "usr/local/sbin/prestium-onion-grater")).read().replace(
    'if __name__ == "__main__":', "if False:")
g = types.ModuleType("grater"); exec(compile(src, "grater", "exec"), g.__dict__)
FP = "9695DFC35FFEB861329B9F1AB04C46397020CE31"

class T(unittest.TestCase):
    def test_nyx_queries_pass(self):
        for l in ["GETINFO version", "GETINFO config-file", "GETINFO config/names", "GETINFO events/names",
                  "GETINFO traffic/read traffic/written", "GETINFO process/pid", "GETINFO process/user",
                  "GETINFO process/descriptor-limit", "GETINFO uptime", "GETINFO status/version/current",
                  "GETINFO ns/all", "GETINFO ns/id/" + FP, "GETINFO ns/id/$" + FP, "GETINFO ns/name/moria1",
                  "GETINFO desc/id/" + FP, "GETINFO md/id/" + FP, "GETINFO circuit-status",
                  "GETINFO exit-policy/full", "GETINFO accounting/enabled", "GETINFO accounting/bytes-left",
                  "GETINFO ip-to-country/ipv4-available", "GETINFO ip-to-country/128.31.0.39",
                  "GETINFO bw-event-cache", "GETINFO net/listeners/socks", "GETINFO net/listeners/or",
                  "GETCONF ControlSocket", "GETCONF CookieAuthentication", "GETCONF ExitPolicy",
                  "GETCONF Nickname", "GETCONF BandwidthRate", "GETCONF SocksPort", "GETCONF DataDirectory",
                  "SIGNAL NEWNYM", "SIGNAL CLEARDNSCACHE"]:
            f, r = g.check("nyx", l)
            self.assertIsNotNone(f, "refused: %s -> %s" % (l, r))

    def test_nyx_refused(self):
        for l in ["GETINFO address", "GETINFO address/v4", "GETINFO fingerprint", "GETINFO config-text",
                  "GETINFO entry-guards", "GETINFO status/clients-seen", "GETINFO stream-status",
                  "GETINFO onions/current", "GETINFO onions/detached", "GETINFO hs/client/desc/id/x",
                  "GETINFO version address", "GETINFO ns/id/../../x",
                  "GETCONF Bridge", "GETCONF HiddenServiceOptions", "GETCONF ControlSocket Bridge",
                  "SETCONF DisableNetwork=1", "SIGNAL SHUTDOWN", "SIGNAL HALT"]:
            f, r = g.check("nyx", l)
            self.assertIsNone(f, "forwarded: %s" % l)

    def test_nyx_events_filtered(self):
        f, _ = g.check("nyx", "SETEVENTS EXTENDED BW NEWCONSENSUS NOTICE WARN ERR STREAM ADDRMAP HS_DESC "
                              "HS_DESC_CONTENT STATUS_SERVER CLIENTS_SEEN CONF_CHANGED GUARD INFO")
        self.assertEqual(f.split(), ["SETEVENTS", "EXTENDED", "BW", "NEWCONSENSUS", "NOTICE", "WARN", "ERR", "INFO"])

    def test_no_special_case_left(self):
        self.assertFalse(hasattr(g, "DENY_GETINFO_NYX"))
        self.assertTrue(all(p["getinfo"] is not None and p["getconf"] is not None and p["events"] is not None
                            for p in g.PROFILES.values()), "a profile without an allowlist")

if __name__ == "__main__":
    unittest.main(verbosity=1)

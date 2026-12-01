#!/usr/bin/env python3
"""2.1.1: onion-grater's Nyx profile.
PRE-13 L3 made it an allowlist; PRE-14 made it a profile of its own, derived from what Nyx 2.1.0 and stem 1.8
send: what Nyx's panels ask for passes, STREAM and CONF_CHANGED events are back (destinations scrubbed,
hidden options dropped), SOCKS isolation fields and onion addresses are removed from what Tor answers,
and nothing that changes Tor or tells where this computer is passes.
Unit tests on check() and NyxScrub, then the real filter code (handle) between stem's Controller (as Nyx
uses it) and a stand-in Tor on a socket. (Nyx itself is not run here; no root needed.)"""
import asyncio, importlib.machinery, importlib.util, os, re, socket, sys, tempfile, threading, time, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "config", "includes.chroot")
loader = importlib.machinery.SourceFileLoader("og_nyx", os.path.join(ROOT, "usr/local/sbin/prestium-onion-grater"))
spec = importlib.util.spec_from_loader("og_nyx", loader); g = importlib.util.module_from_spec(spec); loader.exec_module(g)
LOGS = []
g.log = LOGS.append
FP = "9695DFC35FFEB861329B9F1AB04C46397020CE31"

# what Nyx 2.1.0 and stem 1.8 send (see the comment above GETINFO_NYX in onion-grater)
NYX_GETINFO = ["version", "config-file", "config/names", "events/names", "traffic/read", "traffic/written",
               "process/pid", "process/user", "process/descriptor-limit", "uptime", "status/version/current",
               "ns/all", "ns/id/" + FP, "ns/id/$" + FP, "desc/id/" + FP, "md/id/" + FP, "circuit-status",
               "exit-policy/full", "accounting/enabled", "accounting/bytes-left", "accounting/interval-end",
               "ip-to-country/ipv4-available", "ip-to-country/0.0.0.0", "ip-to-country/128.31.0.39",
               "bw-event-cache", "net/listeners/socks", "net/listeners/or", "net/listeners/dir",
               "net/listeners/control"]
NYX_GETCONF = ["ControlSocket", "CookieAuthentication", "ExitPolicy", "Nickname", "DirPort", "ORPort",
               "BandwidthRate", "BandwidthBurst", "RelayBandwidthRate", "RelayBandwidthBurst",
               "MaxAdvertisedBandwidth", "Log", "DisableDebuggerAttachment", "BridgeRelay", "SocksPort",
               "DataDirectory", "UseBridges", "ClientTransportPlugin", "EntryNodes", "ExitNodes", "StrictNodes",
               "SafeLogging", "NumEntryGuards", "VanguardsLiteEnabled", "AvoidDiskWrites", "ConnLimit", "User",
               "nickname", "controlsocket"]

class Check(unittest.TestCase):
    def test_nyx_requests_pass(self):
        for k in NYX_GETINFO:
            f, r = g.check("nyx", "GETINFO " + k)
            self.assertIsNotNone(f, "refused: GETINFO %s -> %s" % (k, r))
        for k in NYX_GETCONF:
            f, r = g.check("nyx", "GETCONF " + k)
            self.assertIsNotNone(f, "refused: GETCONF %s -> %s" % (k, r))
        for l in ("GETINFO traffic/read traffic/written", "GETCONF BandwidthRate RelayBandwidthRate",
                  "SIGNAL NEWNYM", "signal newnym", "QUIT"):
            f, r = g.check("nyx", l)
            self.assertIsNotNone(f, "refused: %s -> %s" % (l, r))

    def test_refused(self):
        for l in ["GETINFO address", "GETINFO address/v4", "GETINFO address/v6", "GETINFO fingerprint",
                  "GETINFO config-text", "GETINFO entry-guards", "GETINFO status/clients-seen",
                  "GETINFO stream-status", "GETINFO orconn-status", "GETINFO onions/current",
                  "GETINFO onions/detached", "GETINFO hs/client/desc/id/x", "GETINFO ns/purpose/bridge",
                  "GETINFO version address", "GETINFO ns/id/../../x", "GETINFO ip-to-country/::1",
                  "GETCONF Bridge", "GETCONF bridge", "GETCONF BridgePassword", "GETCONF HiddenServiceOptions",
                  "GETCONF HiddenServiceDir", "GETCONF HiddenServicePort", "GETCONF ClientOnionAuthDir",
                  "GETCONF Socks5Proxy", "GETCONF Socks5ProxyPassword", "GETCONF HTTPSProxyAuthenticator",
                  "GETCONF Address", "GETCONF OutboundBindAddress", "GETCONF ContactInfo", "GETCONF MyFamily",
                  "GETCONF HashedControlPassword", "GETCONF MapAddress", "GETCONF ExtORPort",
                  "GETCONF ServerTransportOptions", "GETCONF __OwningControllerProcess",
                  "GETCONF __HashedControlSessionPassword", "GETCONF NoSuchOption", "GETCONF ControlSocket Bridge",
                  "GETCONF Nickname|Bridge", "GETCONF .*",
                  "SETCONF DisableNetwork=1", "RESETCONF Bridge", "SAVECONF", "SAVECONF FORCE", "LOADCONF",
                  "TAKEOWNERSHIP", "DROPOWNERSHIP", "DROPGUARDS", "DROPTIMEOUTS", "MAPADDRESS 1.2.3.4=x.com",
                  "EXTENDCIRCUIT 0", "SETCIRCUITPURPOSE 1 purpose=general", "ATTACHSTREAM 1 2",
                  "CLOSESTREAM 1 1", "CLOSECIRCUIT 1", "REDIRECTSTREAM 1 x", "POSTDESCRIPTOR", "RESOLVE x.com",
                  "HSFETCH " + "a" * 56, "HSPOST", "ADD_ONION NEW:BEST Port=80", "DEL_ONION " + "a" * 56,
                  "ONION_CLIENT_AUTH_ADD " + "a" * 56 + " x25519:" + "A" * 43 + "=", "ONION_CLIENT_AUTH_VIEW",
                  "ONION_CLIENT_AUTH_REMOVE " + "a" * 56, "USEFEATURE VERBOSE_NAMES", "AUTHCHALLENGE SAFECOOKIE 00",
                  "SIGNAL RELOAD", "SIGNAL HUP", "SIGNAL SHUTDOWN", "SIGNAL HALT", "SIGNAL DUMP", "SIGNAL DEBUG",
                  "SIGNAL CLEARDNSCACHE", "SIGNAL DORMANT", "SIGNAL ACTIVE", "SIGNAL HEARTBEAT", "SIGNAL NEWNYM x"]:
            f, r = g.check("nyx", l)
            self.assertIsNone(f, "forwarded: %s" % l)
            self.assertRegex(r, r"^5\d\d ")

    def test_events_filtered(self):
        f, _ = g.check("nyx", "SETEVENTS EXTENDED BW NEWCONSENSUS NOTICE WARN ERR STREAM ADDRMAP HS_DESC "
                              "HS_DESC_CONTENT STATUS_SERVER CLIENTS_SEEN CONF_CHANGED GUARD INFO SIGNAL CIRC")
        self.assertEqual(f.split(), ["SETEVENTS", "EXTENDED", "BW", "NEWCONSENSUS", "NOTICE", "WARN", "ERR",
                                     "STREAM", "CONF_CHANGED", "INFO", "SIGNAL", "CIRC"])

    def test_option_lists(self):
        allow = {o.lower() for o in g.GETCONF_NYX}
        self.assertFalse(allow & {o.lower() for o in g.GETCONF_NYX_HIDDEN}, "a hidden option is allowed")
        self.assertFalse([o for o in g.GETCONF_NYX if o.startswith("__") or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", o)])
        self.assertGreater(len(g.GETCONF_NYX), 300)
        for o in g.GETCONF_NYX_HIDDEN:
            self.assertIsNone(g.check("nyx", "GETCONF " + o)[0], o)

    def test_other_profiles_unchanged(self):
        self.assertFalse(hasattr(g, "DENY_GETINFO_NYX"))
        self.assertTrue(all(p["getinfo"] is not None and p["getconf"] is not None and p["events"] is not None
                            for p in g.PROFILES.values()), "a profile without an allowlist")
        self.assertEqual([n for n, p in g.PROFILES.items() if p.get("rewrite")], ["nyx"])
        self.assertEqual(g.PROFILES["tor-browser"]["signals"], {"NEWNYM"})
        self.assertIsNotNone(g.check("tor-browser", "GETCONF Bridge")[0])   # Tor Browser's own list, as before
        self.assertIsNone(g.check("tor-assistant", "GETCONF Bridge")[0])


CIRC = (b'650 CIRC 7 BUILT $' + FP.encode() + b'~moria1,$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA~x '
        b'BUILD_FLAGS=NEED_CAPACITY PURPOSE=GENERAL TIME_CREATED=2026-12-01T20:00:00.000000 '
        b'SOCKS_USERNAME="example.com" SOCKS_PASSWORD="ab\\"cd" REND_QUERY=' + b"b" * 56 + b'\r\n')
STREAM = (b'650 STREAM 31 SUCCEEDED 7 www.example.com:443 SOURCE_ADDR=127.0.0.1:45678 PURPOSE=USER '
          b'SOCKS_USERNAME="example.com" SOCKS_PASSWORD="0" CLIENT_PROTOCOL=SOCKS5 NYM_EPOCH=2\r\n')

class Scrub(unittest.TestCase):
    def feed(self, *lines):
        s = g.NyxScrub(); return [s.feed(l) for l in lines]

    def test_circ(self):
        out = self.feed(CIRC)[0]
        self.assertNotIn(b"SOCKS_", out); self.assertNotIn(b"REND_QUERY", out); self.assertNotIn(b"example", out)
        self.assertTrue(out.startswith(b"650 CIRC 7 BUILT $" + FP.encode()) and out.endswith(b"2026-12-01T20:00:00.000000\r\n"), out)

    def test_stream(self):
        out = self.feed(STREAM)[0]
        self.assertEqual(out, b'650 STREAM 31 SUCCEEDED 7 [scrubbed]:443 SOURCE_ADDR=127.0.0.1:45678 PURPOSE=USER '
                              b'CLIENT_PROTOCOL=SOCKS5 NYM_EPOCH=2\r\n')
        for t, want in ((b"1.2.3.4:80", b"[scrubbed]:80"), (b"[2001:db8::1]:6697", b"[scrubbed]:6697"),
                        (b"x" * 56 + b".onion:80", b"[scrubbed]:80"), (b"example.com:0", b"[scrubbed]:0"),
                        (b"noport", b"[scrubbed]:0"), (b"(Tor_internal):0", b"(Tor_internal):0")):
            out = self.feed(b"650 STREAM 1 NEW 0 " + t + b" SOURCE=CACHE\r\n")[0]
            self.assertEqual(out, b"650 STREAM 1 NEW 0 " + want + b" SOURCE=CACHE\r\n")

    def test_conf_changed(self):
        out = self.feed(b"650-CONF_CHANGED\r\n", b"650-UseBridges=1\r\n", b"650-Bridge=obfs4 192.0.2.1:443 " + FP.encode() + b" cert=x\r\n",
                        b"650-Bridge=obfs4 192.0.2.2:443\r\n", b"650-Socks5ProxyPassword=pw\r\n", b"650-ExitNodes\r\n",
                        b"650 OK\r\n", b"650-Bridge=not in an event\r\n")
        self.assertEqual(out, [b"650-CONF_CHANGED\r\n", b"650-UseBridges=1\r\n", None, None, None, b"650-ExitNodes\r\n",
                               b"650 OK\r\n", b"650-Bridge=not in an event\r\n"])

    def test_other_lines_untouched(self):
        for l in (b"250-version=0.4.9.15\r\n", b"650 BW 10 20\r\n", b"r moria1 lpXfw1/+uGEym58asExGOXAgzjE xx\r\n",
                  b"650 NOTICE Bootstrapped 100% (done): Done\r\n", b"250 OK\r\n"):
            self.assertEqual(self.feed(l)[0], l)


# ---- the real filter (handle) between stem and a stand-in Tor ----
try:
    import stem, stem.control
    from stem.control import EventType
except ImportError:
    stem = None

class FakeTor:
    VALUES = {"version": "0.4.9.15 (git-0000000000000000)", "config-file": "/etc/tor/torrc", "process/pid": "4242",
              "process/user": "debian-tor", "traffic/read": "100", "traffic/written": "200",
              "status/version/current": "recommended",
              "events/names": "CIRC STREAM ORCONN BW DEBUG INFO NOTICE WARN ERR NEWDESC ADDRMAP CONF_CHANGED GUARD",
              "config/names": "Bridge LineList\nNickname String\nSocks5ProxyPassword String\nLog LineList\n"
                              "ExitNodes RouterList\nUseBridges Boolean",
              "net/listeners/or": "", "net/listeners/control": '"unix:/run/tor/control"',
              "exit-policy/full": "reject *:*", "ip-to-country/0.0.0.0": "??", "ip-to-country/ipv4-available": "1"}
    CONF = {"nickname": "Unnamed", "dirport": "0", "controlsocket": "/run/tor/control", "cookieauthentication": "1",
            "bridge": "obfs4 192.0.2.1:443 SECRET", "log": "notice syslog", "orport": "0", "bandwidthrate": "1073741824"}

    def __init__(self, path):
        self.path, self.received = path, []

    async def serve(self, reader, writer):
        async def send(b):
            writer.write(b); await writer.drain()
        while True:
            raw = await reader.readline()
            if not raw:
                break
            line = raw.decode().rstrip("\r\n"); self.received.append(line)
            word, _, rest = line.partition(" ")
            word = word.upper()
            if word == "AUTHENTICATE":
                await send(b"250 OK\r\n")
            elif word == "GETINFO":
                out = b""
                for k in rest.split():
                    if k == "circuit-status":
                        out += b"250+circuit-status=\r\n" + CIRC[len(b"650 CIRC "):] + b".\r\n"
                    elif "\n" in self.VALUES.get(k, ""):
                        out += ("250+%s=\r\n%s\r\n.\r\n" % (k, self.VALUES[k].replace("\n", "\r\n"))).encode()
                    elif k in self.VALUES:
                        out += ("250-%s=%s\r\n" % (k, self.VALUES[k])).encode()
                    else:
                        out = ('552 Unrecognized key "%s"\r\n' % k).encode(); break
                else:
                    out += b"250 OK\r\n"
                await send(out)
            elif word == "GETCONF":
                ks = rest.split()
                ls = ["%s=%s" % (k, self.CONF[k.lower()]) if k.lower() in self.CONF else k for k in ks] or ["OK"]
                await send(("".join("250-%s\r\n" % l for l in ls[:-1]) + "250 %s\r\n" % ls[-1]).encode())
            elif word == "SETEVENTS":
                await send(b"250 OK\r\n")
                if "STREAM" in rest.split():
                    await send(STREAM + CIRC + b"650-CONF_CHANGED\r\n650-Bridge=obfs4 192.0.2.9:443 SECRET\r\n"
                               b"650-Nickname=Changed\r\n650 OK\r\n")
            elif word in ("SIGNAL", "QUIT"):
                await send(b"250 OK\r\n")
                if word == "QUIT": break
            else:
                await send(b'510 Unrecognized command "%s"\r\n' % word.encode())
        writer.close()

@unittest.skipIf(stem is None, "SKIP: python3-stem is not installed")
class Through(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp()
        cls.tor = FakeTor(os.path.join(cls.t, "tor"))
        cookie = os.path.join(cls.t, "cookie"); 
        with open(cookie, "wb") as f:
            f.write(b"\0" * 32)
        g.TOR_SOCK, g.COOKIE = cls.tor.path, cookie
        g.identify = lambda conn: ("nyx", "/usr/bin/nyx", os.getpid())
        cls.listen = os.path.join(cls.t, "control")
        cls.stop = threading.Event()
        def run():
            async def main():
                a = await asyncio.start_unix_server(cls.tor.serve, path=cls.tor.path)
                b = await asyncio.start_unix_server(g.handle, path=cls.listen)
                async with a, b:
                    while not cls.stop.is_set():
                        await asyncio.sleep(0.05)
            asyncio.run(main())
        cls.th = threading.Thread(target=run, daemon=True); cls.th.start()
        for _ in range(100):
            if os.path.exists(cls.listen): break
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.stop.set(); cls.th.join(5)
        import shutil; shutil.rmtree(cls.t, ignore_errors=True)

    def test_stem_as_nyx_uses_it(self):
        c = stem.control.Controller.from_socket_file(self.listen)
        c.authenticate()           # PROTOCOLINFO + AUTHENTICATE, answered by the filter
        try:
            self.assertEqual(str(c.get_version()).split()[0], "0.4.9.15")
            self.assertEqual(c.get_info("config-file"), "/etc/tor/torrc")
            self.assertEqual(c.get_pid(None), 4242)
            self.assertEqual(c.get_user(None), "debian-tor")
            self.assertEqual(c.get_conf("Nickname", ""), "Unnamed")
            self.assertEqual(c.get_conf("Bridge", "hidden"), "hidden")              # 552 -> Nyx's default
            self.assertEqual(c.get_info("address", "Unknown"), "Unknown")
            self.assertEqual(c.get_info("fingerprint", "Unknown"), "Unknown")
            self.assertEqual(c.get_hidden_service_conf({}), {})
            self.assertIsNone(c.get_info("status/clients-seen", None))
            circs = c.get_circuits([])
            self.assertEqual(len(circs), 1)
            self.assertIsNone(circs[0].socks_username); self.assertIsNone(circs[0].rend_query)
            self.assertEqual(circs[0].path[0][0], FP)
            got, conf = [], []
            c.add_event_listener(got.append, EventType.STREAM)
            c.add_event_listener(conf.append, EventType.CONF_CHANGED)
            for _ in range(100):
                if got and conf: break
                time.sleep(0.05)
            self.assertTrue(got and conf, "events did not arrive")
            self.assertEqual((got[0].target_address, got[0].target_port, got[0].circ_id), ("[scrubbed]", 443, "7"))
            self.assertNotIn("SOCKS_", str(got[0])); self.assertNotIn("example", str(got[0]))
            self.assertEqual(conf[0].changed, {"Nickname": ["Changed"]})
            # a refusal is logged once per connection, not on every redraw of Nyx's config panel
            del LOGS[:]
            for _ in range(3):
                c.get_conf("Socks5ProxyPassword", None)
            self.assertEqual(len([l for l in LOGS if "filtered: GETCONF" in l]), 1, LOGS)
            c.signal(stem.Signal.NEWNYM)
            for bad in (lambda: c.set_conf("DisableNetwork", "1"), lambda: c.save_conf(),
                        lambda: c.reset_conf("Bridge"), lambda: c.signal(stem.Signal.RELOAD),
                        lambda: c.create_ephemeral_hidden_service({80: 8080}, await_publication=False)):
                with self.assertRaises(stem.ControllerError):
                    bad()
            # stem's drop_guards() doesn't look at the answer: ask directly
            for cmd in ("DROPGUARDS", "TAKEOWNERSHIP", "LOADCONF", "HSFETCH " + "a" * 56, "MAPADDRESS 1.2.3.4=x.com"):
                self.assertEqual(c.msg(cmd).content()[0][0], "510", cmd)
        finally:
            c.close()
        time.sleep(0.2)
        sent = " | ".join(self.tor.received)
        for word in ("SETCONF", "SAVECONF", "RESETCONF", "DROPGUARDS", "ADD_ONION", "TAKEOWNERSHIP", "RELOAD",
                     "Bridge", "address", "fingerprint", "HiddenServiceOptions", "__Owning", "STATUS_SERVER",
                     "LOADCONF", "HSFETCH", "MAPADDRESS", "Socks5ProxyPassword"):
            self.assertNotIn(word, sent, "reached Tor: " + word)
        self.assertIn("SIGNAL NEWNYM", sent)

if __name__ == "__main__":
    unittest.main(verbosity=1)

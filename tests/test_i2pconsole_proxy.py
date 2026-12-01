#!/usr/bin/env python3
"""2.1.1 (PRE-15, F-27): the filtering proxy in front of i2pd's web console (prestium-i2pconsole-proxy).
A stand-in console answers with the markup i2pd 3.0.0's daemon/HTTPServer.cpp writes (ShowPageHead,
ShowStatus with its "extaddr" table and Router Ident, ShowTransportSessions, ShowTunnels, ShowCommands,
the command redirect), with i2pd's basic auth, and optionally gzip, chunked transfer, another encoding,
another content type or broken markup. The real proxy code runs in front of it. No root, no network."""
import base64, gzip, http.client, os, re, sys, tempfile, threading, time, socket, importlib.machinery, importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I = os.path.join(R, "config/includes.chroot")
fail = 0
def check(c, m):
    global fail
    print(("OK   " if c else "FAIL ") + m)
    if not c: fail = 1

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

T = tempfile.mkdtemp()
PW = "Zq9xYc2LmP0aBcDe"
open(os.path.join(T, "pass"), "w").write(PW + "\n")
UP, LP = free_port(), free_port()
os.environ.update(PRESTIUM_CP_LISTEN=str(LP), PRESTIUM_CP_UPSTREAM=str(UP), PRESTIUM_CP_PASS=os.path.join(T, "pass"))
loader = importlib.machinery.SourceFileLoader("cp", os.path.join(I, "usr/local/sbin/prestium-i2pconsole-proxy"))
spec = importlib.util.spec_from_loader("cp", loader); cp = importlib.util.module_from_spec(spec); loader.exec_module(cp)

OWN4, OWN6, PORT = "203.0.113.7", "2001:db8:5::7", 23456
IDENT = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789~-AbCdE="       # 44 chars, i2p base64
PEER = "198.51.100.20"
assert len(IDENT) == 44

def head(lang="en"):
    return ('<!DOCTYPE html>\r\n<html lang="%s">\r\n<head>\r\n  <meta charset="UTF-8">\r\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\r\n'
            '  <link rel="shortcut icon" href="data:image/png;base64,iVBORw0KGgo=">\r\n'
            '  <title>Purple I2P Webconsole</title>\r\n<style>input::placeholder{color:gray}</style>'
            '</head>\r\n<body>\r\n<div class="header"><b>i2pd</b> webconsole</div>\r\n<div class="wrapper">\r\n'
            '<div class="menu">\r\n  <a href="/">Main page</a><br><br>\r\n'
            '  <a href="/?page=transports">Transports</a><br>\r\n</div>\r\n<div class="content">' % lang)
TAIL = "</div>\r\n</div>\r\n</body>\r\n</html>\r\n"

def main_page(label="Our external address", ident_label="Router Ident"):
    s = ("<b>Uptime:</b> 1 hours, 2 minutes, 3 seconds<br>\r\n<b>Network status:</b> Firewalled - Symmetric NAT<br>\r\n"
         "<b>Tunnel creation success rate:</b> 47%%<br>\r\n<b>Received:</b> 1.20 MiB (3.10 KiB/s)<br>\r\n"
         "<b>Data path:</b> /var/lib/i2pd<br>\r\n<div class='slide'>"
         '<label for="slide-info">Hidden content. Press on text to see.</label>\r\n'
         '<input type="checkbox" id="slide-info" />\r\n<div class="slidecontent">\r\n'
         "<b>%s:</b> %s<br>\r\n<b>Router Caps:</b> LU<br>\r\n<b>Version:</b> 3.0.0<br>\r\n"
         "<b>%s:</b><br>\r\n" % (ident_label, IDENT, label) +
         '<table class="extaddr">\r\n<tbody>\r\n'
         '<tr>\r\n<td>NTCP2</td>\r\n<td style="padding-left: 0.5em;">%s:%d</td>\r\n</tr>\r\n' % (OWN4, PORT) +
         '<tr>\r\n<td>SSU2</td>\r\n<td style="padding-left: 0.5em;">%s:%d</td>\r\n</tr>\r\n' % (OWN4, PORT) +
         '<tr>\r\n<td>NTCP2v6</td>\r\n<td style="padding-left: 0.5em;">[%s]:%d</td>\r\n</tr>\r\n' % (OWN6, PORT) +
         '<tr>\r\n<td>SSU2v6</td>\r\n<td style="padding-left: 0.5em;">supported :%d</td>\r\n</tr>\r\n' % PORT +
         "</tbody>\r\n</table>\r\n</div>\r\n</div>\r\n<b>Routers:</b> 3021&nbsp;&nbsp;&nbsp;<b>Floodfills:</b> 412<br>\r\n")
    return s

def transports():
    item = lambda h: ('<div class="listitem">\r\n &#8658; X8yQ: %s:%d &nbsp;  [123:456] [pq=3]</div>\r\n' % (h, 4567))
    return ("<b>Transports:</b><br>\r\n<div class='slide'><label for='slide_ntcp2'><b>NTCP2</b> ( 2 )</label>\r\n"
            '<input type="checkbox" id="slide_ntcp2" />\r\n<div class="slidecontent list">\r\n\r\n'
            + item(PEER) + item(OWN4) + '<div class="listitem">\r\n&nbsp; </div>\r\n</div>\r\n</div>\r\n\r\n'
            "<div class='slide'><label for='slide_ssu2v6'><b>SSU2v6</b> ( 1 )</label>\r\n"
            '<div class="listitem">\r\n &nbsp; Ab12: [2001:db8:99::1]:4567  [1:2]</div>\r\n</div>\r\n')

def tunnels():
    return ('<b>Inbound tunnels:</b><br>\r\n<div class="list">\r\n<div class="listitem">X8yQ<small style="color:gray"> O</small>'
            " &#8658; 12345:me ( 300ms )</div>\r\n</div>\r\n")

def i2p_tunnels():
    return ('<b>Server Tunnels:</b><br>\r\n<div class="listitem">eepsite &#8656; 192.168.1.5:80</div>\r\n'
            '<div class="listitem">sam &#8658; 127.0.0.1:7656</div>\r\n<div class="listitem">peer 10.0.0.9 and [fe80::1] and fd00::5</div>\r\n')

def commands(token=1234567):
    return ('<b>Router commands</b><br>\r\n<br>\r\n<div class="commands">\r\n'
            '  <a href="/?cmd=run_peer_test&token=%d">Run peer test</a><br>\r\n'
            '  <a href="/?cmd=set_loglevel&level=debug&token=%d"> debug </a><br>\r\n' % (token, token) +
            "<p>NAT says we are %s</p></div>\r\n" % OWN4)

STATE = {"mode": "plain", "seen": []}
class Up(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        STATE["seen"].append((self.path, self.headers.get("Authorization"), self.headers.get("Host")))
        if self.headers.get("Authorization") != "Basic " + base64.b64encode(("i2pd:" + PW).encode()).decode():
            self.send_response(401); self.send_header("WWW-Authenticate", 'Basic realm="WebAdmin"')
            self.send_header("Content-Length", "0"); self.end_headers(); return
        p = self.path; refresh = None
        if "page=transports" in p: body = transports()
        elif "page=tunnels" in p: body = tunnels()
        elif "page=i2p_tunnels" in p: body = i2p_tunnels()
        elif "page=commands" in p: body = commands()
        elif "cmd=" in p: body = "<b>SUCCESS</b>:&nbsp;Command accepted<br><br>\r\n"; refresh = "5; url=/?page=commands"
        elif STATE["mode"] == "ru": body = main_page("Наш внешний адрес", "Идентификатор роутера")
        elif STATE["mode"] == "broken": body = main_page().replace("</table>", "")
        else: body = main_page(); refresh = "10"
        data = (head("ru" if STATE["mode"] == "ru" else "en") + body + TAIL).encode()
        ctype, enc = "text/html", None
        if STATE["mode"] == "gzip": data = gzip.compress(data); enc = "gzip"
        if STATE["mode"] == "br": enc = "br"
        if STATE["mode"] == "png": ctype = "image/png"
        if STATE["mode"] == "latin1": data = data.replace(b"Uptime", b"Upt\xefme")
        self.send_response(200)
        self.send_header("X-Frame-Options", "SAMEORIGIN"); self.send_header("Content-Type", ctype)
        if enc: self.send_header("Content-Encoding", enc)
        if refresh: self.send_header("Refresh", refresh)
        if STATE["mode"] == "chunked":
            self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            for i in range(0, len(data), 100):
                c = data[i:i + 100]; self.wfile.write(b"%x\r\n%s\r\n" % (len(c), c))
            self.wfile.write(b"0\r\n\r\n")
        else:
            self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        self.close_connection = True

up = ThreadingHTTPServer(("127.0.0.1", UP), Up); threading.Thread(target=up.serve_forever, daemon=True).start()
px = cp.Server(("127.0.0.1", LP), cp.Handler); threading.Thread(target=px.serve_forever, daemon=True).start()
time.sleep(0.2)

def get(path, method="GET", host=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", LP, timeout=20)
    h = {"Host": host or "127.0.0.1:%d" % LP}; h.update(headers or {})
    c.request(method, path, headers=h); r = c.getresponse(); b = r.read()
    out = (r.status, {k.lower(): v for k, v in r.getheaders()}, b.decode("utf-8", "replace")); c.close(); return out

def leaks(b):
    return [x for x in (OWN4, OWN6, IDENT, "%s:%d" % (OWN4, PORT)) if x in b]

st, hd, b = get("/")
check(st == 200 and "Uptime" in b and "Firewalled - Symmetric NAT" in b and "Routers:</b> 3021" in b, "main page: shown, status and counters kept")
check(not leaks(b), "main page: no own address, port or router hash (%s)" % leaks(b))
check('<table class="extaddr"><tbody><tr><td><span class="prestium-hidden">' in b and "supported :%d" % PORT not in b, "main page: the external address table is replaced, unpublished ports too")
check(hd.get("content-length") == str(len(b.encode())), "Content-Length matches the filtered body")
check(hd.get("refresh") == "10" and hd.get("cache-control") == "no-store", "Refresh kept, no-store added")
check(STATE["seen"][-1][1].startswith("Basic ") and STATE["seen"][-1][2] == "127.0.0.1:%d" % UP, "the proxy signs in and sends i2pd's expected Host")
check(PW not in b and "i2pd:" not in b, "the password is not in the page")

st, hd, b = get("/?page=transports")
check(st == 200 and PEER in b and "[2001:db8:99::1]" in b, "transports: peers' addresses kept")
check(not leaks(b), "transports: an own address in the peer list is hidden")
st, hd, b = get("/?page=tunnels")
check(st == 200 and ":me" in b and "X8yQ" in b, "tunnels: kept ('me' for this router)")
st, hd, b = get("/?page=i2p_tunnels")
check(st == 200 and "127.0.0.1:7656" in b and "192.168.1.5" not in b and "10.0.0.9" not in b and "fe80::1" not in b and "fd00::5" not in b,
      "other pages: every non-loopback address hidden, loopback kept")
st, hd, b = get("/?page=commands")
check(st == 200 and "cmd=run_peer_test&token=1234567" in b and OWN4 not in b, "commands: i2pd's tokens pass, own address learned from the main page hidden")
n = len(STATE["seen"])
st, hd, b = get("/?cmd=set_loglevel&level=debug&token=1234567")
check(st == 403 and len(STATE["seen"]) == n, "set_loglevel refused, never sent to i2pd")
st, hd, b = get("/?cmd=run_peer_test&token=1234567")
check(st == 200 and hd.get("refresh") == "5; url=/?page=commands" and STATE["seen"][-1][0] == "/?cmd=run_peer_test&token=1234567",
      "a command passes with its token, i2pd's redirect kept")
st, hd, b = get("/", headers={"Authorization": "Basic " + base64.b64encode(b"i2pd:guess").decode()})
check(st == 200 and STATE["seen"][-1][1] == "Basic " + base64.b64encode(("i2pd:" + PW).encode()).decode(), "the browser's own Authorization is not forwarded")
for meth in ("POST", "PUT", "DELETE"):
    st, hd, b = get("/", method=meth); check(st == 405, "%s refused" % meth)
st, hd, b = get("/", method="HEAD"); check(st == 200, "HEAD works")
st, hd, b = get("/", host="evil.example:%d" % LP); check(st == 403, "another Host refused (DNS rebinding)")
for p in ("/@x", "/?page=<script>", "/http://i2pd:x@127.0.0.1:7070/"):
    st, hd, b = get(p); check(st == 400, "invalid path refused: %s" % p)

for mode, what in (("gzip", "gzip"), ("chunked", "chunked transfer"), ("ru", "translated labels")):
    STATE["mode"] = mode; cp._own["time"] = 0
    st, hd, b = get("/")
    check(st == 200 and "Uptime" in b and not leaks(b), "%s: filtered (%s)" % (what, leaks(b)))
for mode, what in (("br", "unknown encoding"), ("png", "another content type"), ("latin1", "not UTF-8"), ("broken", "extaddr table without its end")):
    STATE["mode"] = mode
    st, hd, b = get("/")
    check(st == 502 and not leaks(b) and "Uptime" not in b, "%s: error page, nothing of the console passed" % what)
STATE["mode"] = "plain"
open(os.path.join(T, "pass"), "w").write("bad pw!\n")
st, hd, b = get("/"); check(st == 502 and not leaks(b), "invalid password file: error page")
open(os.path.join(T, "pass"), "w").write("Wrong0000Password\n")
st, hd, b = get("/"); check(st == 502 and "did not accept" in b and not leaks(b), "i2pd refuses the password: error page")
open(os.path.join(T, "pass"), "w").write(PW + "\n")
up.shutdown(); up.server_close(); cp._own["time"] = 0
st, hd, b = get("/?page=transports"); check(st == 502 and not leaks(b), "console down: error page (also when the main page can't be read first)")

# unit checks on the filter itself
cp._own["hosts"].clear(); cp._own["idents"].clear()
check(cp.redact("version 3.0.0 at 12:30:00, 300.1.2.3, 127.0.0.1, 0.0.0.0", "", False) == "version 3.0.0 at 12:30:00, 300.1.2.3, 127.0.0.1, 0.0.0.0",
      "not addresses, loopback and 'any' are left alone")
check("8.8.8.8" not in cp.redact("dns 8.8.8.8", "leasesets", False), "an unknown address on another page is hidden")

# 2.1.2: IPv6 in every written form, on every page; IPv4 tails; zone ids; harmless dotted numbers
for a in ("2001:db8:5:0:0:0:0:7", "2001:0db8:0005:0000:0000:0000:0000:0007", "2001:db8:aa::1%eth0", "fe80::1%wlan0",
          "::ffff:203.0.113.9", "[2001:db8::9]:4567", "2001:db8::9:23456", "[2001:db8:7:0:0:0:0:1]", "2001:DB8:0:0:8:800:200C:417A",
          "64:ff9b::198.51.100.7", "2001:db8:1:2:3:4:5:6"):
    r = cp.redact("<td>peer %s here</td>" % a, "leasesets", False)
    check("[address hidden]" in r and "2001" not in r.lower().replace("[address hidden]", "") and "ffff" not in r
          and "198.51" not in r and "203.0" not in r and "eth0" not in r and "wlan0" not in r,
          "IPv6 %s is hidden whole on a page other than Transports (%r)" % (a, r))
for a in ("::1", "[::1]", "::", "[::]:7070", "12:30:00", "Version: 3.0.0.1", "<b>Version:</b> 3.0.0.1", "v1.2.3.4", "1.2.3.4.5",
          "a::b::c", "input::placeholder"):
    check(cp.redact("x %s y" % a, "leasesets", False) == "x %s y" % a, "left alone: %s" % a)
check("[address hidden]" in cp.redact("seen at 3.0.0.1", "leasesets", False), "a dotted quad that isn't after 'version' is hidden")
check("[address hidden]" in cp.redact("x [2001:db8::zz::1] y", "leasesets", False), "an invalid bracketed IPv6-like address is hidden (fail toward hiding)")
cp.learn(main_page())
own_full = cp.redact("me 2001:db8:5:0:0:0:0:7 and ::ffff:%s, peer 2001:db8:99:0:0:0:0:1 and [2001:db8:99::2]:1" % OWN4, "transports", False)
check("2001:db8:5:" not in own_full and "ffff" not in own_full and OWN4 not in own_full, "Transports: this computer's own IPv6 in full form and its IPv4 in ::ffff: form are hidden")
check("2001:db8:99:0:0:0:0:1" in own_full and "[2001:db8:99::2]:1" in own_full, "Transports: peers' IPv6 addresses are kept in any form")
cp._own["hosts"].clear(); cp._own["idents"].clear()
# 2.1.2: no host-name lookup when the server binds (AppArmor allows no resolv.conf reverse lookup there)
import socket as _socket
_orig = _socket.getfqdn
def _nolookup(*a, **k):
    raise AssertionError("getfqdn called")
_socket.getfqdn = _nolookup
try:
    srv = cp.Server(("127.0.0.1", 0), cp.Handler)
    check(srv.server_name == "127.0.0.1" and srv.server_port == srv.server_address[1], "the server binds without a host-name lookup")
    srv.server_close()
except AssertionError as e:
    check(False, "the server binds without a host-name lookup (%s)" % e)
finally:
    _socket.getfqdn = _orig

# packaging: ferm, unit, AppArmor, users
ferm = open(os.path.join(I, "etc/ferm/ferm.conf")).read()
check(re.search(r"mod owner uid-owner \$i2pconsole_uid \{\s*outerface lo daddr 127\.0\.0\.1 proto tcp syn dport 7070 ACCEPT;", ferm) is not None,
      "ferm: only the proxy's uid may reach 7070")
check(re.search(r"dport \(7071 7685 9000 9010\) ACCEPT;", ferm) is not None and "dport (7070 7685" not in ferm,
      "ferm: the local-only Firefox reaches the proxy (7071), not the console")
unit = open(os.path.join(I, "etc/systemd/system/prestium-i2pconsole-proxy.service")).read()
for k in ("User=prestium-i2pconsole", "AppArmorProfile=prestium_i2pconsole_proxy", "NoNewPrivileges=yes", "ProtectSystem=strict",
          "ProtectHome=yes", "PrivateTmp=yes", "PrivateDevices=yes", "RestrictAddressFamilies=AF_INET AF_UNIX", "IPAddressDeny=any",
          "IPAddressAllow=localhost", "CapabilityBoundingSet=\n", "MemoryDenyWriteExecute=yes", "SystemCallFilter=@system-service",
          "AssertSecurity=apparmor", "InaccessiblePaths="):
    check(k in unit, "unit: %s" % k.strip())
aa = open(os.path.join(I, "etc/apparmor.d/usr.local.sbin.prestium-i2pconsole-proxy")).read()
check("profile prestium_i2pconsole_proxy /usr/local/sbin/prestium-i2pconsole-proxy" in aa and "/run/prestium/i2pd-console.pass r," in aa
      and "network inet stream," in aa and "deny network inet6" in aa, "AppArmor profile: attached by path, reads the password, IPv4 TCP only")
check("flags=(attach_disconnected)" in aa and "include <abstractions/nameservice-strict>" in aa and "deny network inet dgram," in aa,
      "AppArmor profile: attach_disconnected, read-only name-service files, still no UDP (no DNS)")
hook = open(os.path.join(R, "config/hooks/live/0100-prestium-users.hook.chroot")).read()
check("prestium-i2pconsole" in hook, "hook 0100 creates the proxy's system user")
portsh = open(os.path.join(I, "usr/local/sbin/prestium-i2pd-port")).read()
check('chown root:prestium-i2pconsole "$CF"' in portsh and "chmod 0640" in portsh, "console password: root:prestium-i2pconsole 0640")
wants = open(os.path.join(I, "usr/share/prestium/build/systemd-wants.txt")).read()
check("prestium-i2pconsole-proxy.service" in wants, "the proxy is enabled at boot")
sys.exit(fail)

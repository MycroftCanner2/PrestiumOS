#!/usr/bin/python3
"""2.1.1 (PRE-13 H1): the local-only Firefox runs as the system user prestium-localweb, started by the
Wayland broker; "user" is not in group prestium-localweb any more, so no program of the user can
"sg prestium-localweb" to reach the i2pd console (with the public address), the torrent RPC or The
Lounge. Runs the broker's localweb and torrent-add code with stubs (no compositor, no root, no
systemd: the broker's TOR_RUNNER is "" in tests, so the transient-service options are only checked
in the source), and checks the static parts: hook, firewall, password file, AppArmor, policies.
2.1.1 (PRE-15): one window (the console through its filter on 7071, no password in the browser), the
desktop's look, the broker's file picker (only the chosen file is copied, only for prestium-localweb)
and the download mover (finished files into ~/Downloads, never over a file, never through a link)."""
import json, os, pwd, re, runpy, stat, subprocess, tempfile, threading, time

H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I = os.path.join(H, "config/includes.chroot")
BROKER = os.path.join(I, "usr/local/sbin/prestium-wl-broker")
fail = 0
def check(c, m):
    global fail
    print(("OK   " if c else "FAIL ") + m)
    if not c: fail = 1
rd = lambda p: open(os.path.join(H, p)).read()
T = tempfile.mkdtemp(prefix="prestium-lw-")

# ---------------------------------------------------------------- static
hook = rd("config/hooks/live/0100-prestium-users.hook.chroot")
check("gpasswd -d user prestium-localweb" in hook and not re.search(r"usermod -aG [^\n]*prestium-localweb", hook),
      "hook 0100: user is taken out of prestium-localweb, never added")
check(re.search(r"useradd --system --gid prestium-localweb \\\s*\n\s*--home-dir /var/lib/prestium-localweb", hook)
      and "install -d -o prestium-localweb -g prestium-localweb -m 0700 /var/lib/prestium-localweb" in hook
      and "install -d -o prestium-localweb -g user -m 2750 /var/lib/prestium-localweb-downloads" in hook,
      "hook 0100: system user prestium-localweb, home 0700, downloads 2750 group user")
ferm = rd("config/includes.chroot/etc/ferm/ferm.conf")
code = "\n".join(l for l in ferm.splitlines() if not l.strip().startswith("#"))
check("def $localweb_uid = prestium-localweb;" in code and "mod owner uid-owner $localweb_uid {" in code
      and "gid-owner" not in code, "ferm: the local pages' rule matches the uid prestium-localweb (no gid rule)")
port = rd("config/includes.chroot/usr/local/sbin/prestium-i2pd-port")
check('chown root:prestium-i2pconsole "$CF" 2>/dev/null || chown root:root "$CF"' in port and 'chmod 0640 "$CF"' in port
      and "root:user" not in port, "console password file: the console filter's group only (0640), never user")
src = open(BROKER).read()
for opt in ('"-p", "User=" + LOCALWEB_USER', '"-p", "ProtectHome=yes"', '"-p", "PrivateTmp=yes"', '"-p", "UMask=0027"',
            '"DBUS_SESSION_BUS_ADDRESS": "disabled:"', '"--unit", unit'):
    check(opt in src, "broker: the browser's transient service has %s" % opt)
check("os.chown(self.lw_dir, 0, lgid); os.chmod(self.lw_dir, 0o750)" in src
      and "os.chown(self.lw_apps, 0, lgid); os.chmod(self.lw_apps, 0o660)" in src,
      "broker: the browser's Wayland socket is root:prestium-localweb 0660 in a 0750 directory")
aa = rd("config/includes.chroot/etc/apparmor.d/opt.firefox.firefox")
check("/run/prestium-wl/[0-9]*/localweb/apps rw," in aa and "/run/prestium-wl/[0-9]*/localweb/picker" not in aa and "deny /run/prestium-wl/[0-9]*/apps rw," in aa
      and "owner @{lw}/** rwk," in aa and "@{HOME}/Downloads/ rw" not in aa,
      "AppArmor: its own socket and home, nothing in /home")
pol = rd("config/includes.chroot/usr/share/prestium/opt-overlay/firefox/distribution/policies.json")
check('"file:///var/lib/prestium-localweb/launch/*"' in pol, "policies.json: file exception for the launch pages only")
polj = json.loads(pol)["policies"]
check(polj["Homepage"]["URL"] == "http://127.0.0.1:7071/" and polj["Permissions"]["Notifications"] ==
      {"Allow": ["http://127.0.0.1:9000", "http://127.0.0.1:9010"], "BlockNewRequests": True},
      "policies.json: the console's filter as home page; notifications for The Lounge only")
uj = rd("config/includes.chroot/usr/local/share/prestium-localfox/user.js")
check('user_pref("alerts.useSystemBackend", false);' in uj and 'user_pref("widget.use-xdg-desktop-portal.file-picker", 1);' in uj
      and '"http://127.0.0.1:7071/"' in uj and "7070" not in uj, "user.js: Firefox's own notification windows, the portal picker, the filter")
check("7070" not in "\n".join(l for l in src.splitlines() if not l.strip().startswith("#")).replace("7070/7685", ""),
      "broker: never sends the browser to the console itself (7070)")
check('"--wait", "-p", "RuntimeMaxSec=%d" % LOCALWEB_OPEN_MAX' in src and '"RuntimeDirectory=" + LOCALWEB_UNIT' in src
      and 'LOCALWEB_UNIT + ".service", LOCALWEB_UNIT + "-*.service"' in src.replace("\n", " ").replace("                                      ", ""),
      "broker: one browser service, short ones for new tabs, both stopped with the session")

# ---------------------------------------------------------------- broker, with stubs
g = runpy.run_path(BROKER, run_name="prestium_wl_broker_lw_test")["Session"].localweb.__globals__
g["log"] = lambda *a, **k: None
me = pwd.getpwuid(os.getuid())
LWH = os.path.join(T, "lwhome"); os.makedirs(LWH)
REC = os.path.join(T, "rec")
START = os.path.join(T, "start")
open(START, "w").write('#!/bin/sh\nprintf "%%s\\n" "$@" > %s/argv\nenv > %s/env\ncat "$2" > %s/page\n' % (T, T, T))
ADD = os.path.join(T, "add")
open(ADD, "w").write('#!/bin/sh\ncat > %s/addreq\necho "${ADD_LAST:-success}"\nexit ${ADD_RC:-0}\n' % T)
os.chmod(START, 0o755); os.chmod(ADD, 0o755)
PASS = os.path.join(T, "pass"); URL = os.path.join(T, "url"); TOK = os.path.join(T, "tok"); TOK2 = os.path.join(T, "tok2")
g.update(LOCALWEB_USER=me.pw_name, LOCALWEB_HOME=LWH, LOCALFOX_START=START, TORRENT_ADD=ADD, TOR_RUNNER="",
         CONSOLE_PASS=PASS, TORRENTS_URL=URL, LAUNCH_PAGE_TTL=1)
g["LOUNGE"].update({"irc-i2p": (9000, TOK, "thelounge.service"), "irc-tor": (9010, TOK2, "thelounge-tor.service")})
S = g["Session"]
s = object.__new__(S)
s.uid, s.gid, s.groups, s.user = os.getuid(), os.getgid(), [], me.pw_name
s.home = s.rt = s.empty = s.apps = T
s.lw_apps = os.path.join(T, "lwsock"); open(s.lw_apps, "w").close()
s.kids = {}; s.lock = threading.Lock(); s.pick_busy = threading.Lock()
answer = [0]; dialogs = []; dialog_out = [""]
def rec_spawn(self, argv, wait=False, capture=False, timeout=None, key=None, extra_env=None):
    dialogs.append(argv); return (answer[0], dialog_out[0] if capture else "")
S.spawn = rec_spawn

def opened(page, want_in_page):
    for f in ("argv", "page", "env"):
        try: os.unlink(os.path.join(T, f))
        except FileNotFoundError: pass
    r = s.localweb(page)
    for _ in range(50):
        if os.path.exists(os.path.join(T, "page")) and open(os.path.join(T, "page")).read(): break
        time.sleep(0.05)
    argv = open(os.path.join(T, "argv")).read().splitlines() if os.path.exists(os.path.join(T, "argv")) else []
    page_txt = open(os.path.join(T, "page")).read() if os.path.exists(os.path.join(T, "page")) else ""
    return r, argv, page_txt

pw = "Abc_def-123456789XYZ"
open(PASS, "w").write(pw + "\n")
# the desktop's look, read as the user (gsettings stubbed)
GS = os.path.join(T, "gsbin"); os.makedirs(GS)
open(os.path.join(GS, "gsettings"), "w").write("#!/bin/sh\ncat %s/gs.out\n" % T); os.chmod(os.path.join(GS, "gsettings"), 0o755)
TR = os.path.join(T, "share"); os.makedirs(os.path.join(TR, "themes/Adwaita")); os.makedirs(os.path.join(TR, "icons/Adwaita"))
os.makedirs(os.path.join(TR, "icons/Bibata"))
g["THEME_ROOT"] = TR
open(os.path.join(T, "gs.out"), "w").write(
    "org.gnome.desktop.interface gtk-theme 'Adwaita'\norg.gnome.desktop.interface icon-theme 'Missing'\n"
    "org.gnome.desktop.interface cursor-theme 'Bibata'\norg.gnome.desktop.interface cursor-size 32\n"
    "org.gnome.desktop.interface font-name 'Cantarell 11'\norg.gnome.desktop.interface color-scheme 'prefer-dark'\n"
    "org.gnome.desktop.interface clock-format '24h'\n")
S.env = lambda self, extra=None: dict({"PATH": GS + ":/usr/bin:/bin", "HOME": T}, **(extra or {}))
look = s.look()
check(look == {"PRESTIUM_LW_GTK_THEME": "Adwaita", "PRESTIUM_LW_CURSOR_THEME": "Bibata", "PRESTIUM_LW_CURSOR_SIZE": "32",
               "PRESTIUM_LW_FONT": "Cantarell 11", "PRESTIUM_LW_COLOR_SCHEME": "prefer-dark"},
      "look: the user's theme, cursor, font and dark mode; a theme that isn't installed is left out (%s)" % look)
open(os.path.join(T, "gs.out"), "w").write(
    "org.gnome.desktop.interface gtk-theme '../../../etc'\norg.gnome.desktop.interface cursor-size 99999\n"
    "org.gnome.desktop.interface font-name 'x\"; rm -rf /'\norg.gnome.desktop.interface color-scheme 'evil'\n")
check(s.look() == {}, "look: odd values are all left out")
open(os.path.join(T, "gs.out"), "w").write("org.gnome.desktop.interface color-scheme 'prefer-dark'\n")
r, argv, page = opened("console", pw)
check(r == "ok opened" and argv[:1] == ["start"] and argv[1].startswith(os.path.join(LWH, "launch") + "/")
      and argv[1].endswith(".html"), "console: the browser started with a launch page in its home (%s, %s)" % (r, argv))
check('location.replace("http://127.0.0.1:7071/")' in page and pw not in page,
      "console: the page goes to the console's filter; no password in it (the filter signs in)")
check(not any(pw in a for a in argv), "console: the password is not in the command line")
env = open(os.path.join(T, "env")).read()
check("WAYLAND_DISPLAY=%s\n" % s.lw_apps in env and "DBUS_SESSION_BUS_ADDRESS=disabled:" in env and "MOZ_DISABLE_WAYLAND_PROXY=1" in env and pw not in env,
      "console: its own Wayland socket, no session bus, no secret in the environment")
check("XDG_RUNTIME_DIR=/run/prestium-localfox\n" in env and "PRESTIUM_LW_SESSION_UID=%d\n" % s.uid in env
      and "PRESTIUM_LW_COLOR_SCHEME=prefer-dark\n" in env, "console: one runtime directory (the private bus), the session's uid, dark mode")
check(stat.S_IMODE(os.stat(os.path.join(LWH, "launch")).st_mode) == 0o700
      and stat.S_IMODE(os.stat(argv[1]).st_mode) & 0o077 == 0, "launch directory 0700, page not readable by others")
time.sleep(1.5)
check(not os.path.exists(argv[1]), "launch page deleted after its TTL")
os.unlink(PASS)
r, argv, page = opened("console", "")
check(r == "ok opened" and 'location.replace("http://127.0.0.1:7071/")' in page, "console: no password file needed")

check(s.localweb("torrents").startswith("error"), "torrents: not ready (no URL file) -> error")
open(URL, "w").write("http://127.0.0.1:7685/AbCdEf0123_-xyz/\n")
r, argv, page = opened("torrents", "")
check(r == "ok opened" and 'location.replace("http://127.0.0.1:7685/AbCdEf0123_-xyz/web/")' in page, "torrents: the client's web page")
open(URL, "w").write('http://127.0.0.1:7685/x");alert(1);("/\n')
check(s.localweb("torrents").startswith("error"), "torrents: a malformed URL file is refused")

tok = "a1" * 64
open(TOK, "w").write(tok + "\n"); open(TOK2, "w").write("b2" * 64)
r, argv, page = opened("irc-i2p", "")
check(r == "ok opened" and argv[0] == "start"
      and 'location.replace("http://127.0.0.1:9000/packages/thelounge-prestium-autologin/autologin.html#%s")' % tok in page
      and not any(tok in a for a in argv), "irc-i2p: one-off page with the token, token not in argv")
r, argv, page = opened("irc-tor", "")
check(r == "ok opened" and "127.0.0.1:9010/packages/thelounge-prestium-autologin/autologin.html#" + "b2" * 64 in page, "irc-tor: 9010, its own token")
open(TOK, "w").write("short")
check(s.localweb("irc-i2p").startswith("error The Lounge sign-in token"), "irc-i2p: bad token -> error")
check(s.localweb("evil").startswith("error unknown page") and s.localweb("console ../x").startswith("error"), "unknown page refused")
os.unlink(s.lw_apps)
check(s.localweb("console").startswith("error the local-only browser has no Wayland socket"), "no socket -> error")
open(s.lw_apps, "w").close()

# ---------------------------------------------------------------- 2.1.2: the systemd path, with a stand-in runner
# TOR_RUNNER is systemd-run on the system; here a stand-in that records each transient service and
# plays systemd: the browser's unit "prestium-localfox" exists once started (systemctl is-active, also a
# stand-in), a second unit of that name is refused like systemd-run does.
SR = os.path.join(T, "sr"); os.makedirs(SR)
open(os.path.join(SR, "systemd-run"), "w").write("""#!/bin/sh
unit=; prev=; for a in "$@"; do [ "$prev" = --unit ] && unit=$a; prev=$a; done
printf '%%s\\n' "$*" >> %(d)s/runs
case "$unit" in
  prestium-localfox)
    if [ -e %(d)s/busy ] && [ "$(cat %(d)s/busy)" -gt 0 ]; then echo $(( $(cat %(d)s/busy) - 1 )) > %(d)s/busy
      echo "Failed to start transient service unit: Unit prestium-localfox.service was already loaded or has a fragment file." >&2; exit 1; fi
    [ -e %(d)s/active ] && { echo "Failed to start transient service unit: Unit prestium-localfox.service already exists." >&2; exit 1; }
    [ -e %(d)s/fail ] && { echo "Failed to start transient service unit: Access denied" >&2; exit 1; }
    sleep 0.4; : > %(d)s/active; echo start >> %(d)s/log ;;
  prestium-localfox-open-*) echo "open $unit" >> %(d)s/log ;;
  *) echo "unexpected unit $unit" >> %(d)s/log; exit 1 ;;
esac
exit 0
""" % {"d": SR})
open(os.path.join(SR, "systemctl"), "w").write('#!/bin/sh\n[ "$1 $2 $3" = "is-active --quiet prestium-localfox.service" ] && [ -e %s/active ]\n' % SR)
os.chmod(os.path.join(SR, "systemd-run"), 0o755); os.chmod(os.path.join(SR, "systemctl"), 0o755)
old_path = os.environ["PATH"]; os.environ["PATH"] = SR + ":" + old_path
g["TOR_RUNNER"] = os.path.join(SR, "systemd-run")
def srlog():
    try: return open(os.path.join(SR, "log")).read().splitlines()
    except FileNotFoundError: return []
def runs():
    try: return open(os.path.join(SR, "runs")).read().splitlines()
    except FileNotFoundError: return []
res = []
ths = [threading.Thread(target=lambda: res.append(s.localweb("console"))) for _ in range(3)]
[t.start() for t in ths]; [t.join(30) for t in ths]
lg = srlog()
check(sorted(res) == ["ok new tab", "ok new tab", "ok opened"] and lg.count("start") == 1 and len([l for l in lg if l.startswith("open ")]) == 2,
      "three first requests at once: one browser started, the other two become tabs (%s, %s)" % (res, lg))
units = [l.split()[1] for l in lg if l.startswith("open ")]
check(len(set(units)) == len(units), "each new tab has a unit name of its own (%s)" % units)
rs = runs()
st = [r for r in rs if "--unit prestium-localfox " in r]
op = [r for r in rs if "--unit prestium-localfox-open-" in r]
check(st and all("RuntimeDirectory=prestium-localfox" in r and "--wait" not in r and r.endswith(" start " + r.split()[-1]) for r in st)
      and op and all("--wait" in r and "RuntimeMaxSec=%d" % g["LOCALWEB_OPEN_MAX"] in r and " open " in r for r in op),
      "the browser's unit (runtime directory, no --wait) and the tabs' units (--wait, RuntimeMaxSec)")
check(all("User=%s" % me.pw_name in r and "ProtectHome=yes" in r and "PrivateTmp=yes" in r for r in rs), "every unit: the browser's user, ProtectHome, PrivateTmp")
# the browser just closed and its unit is still going away: the start is tried again until it works
for f in ("active", "log", "runs"):
    try: os.unlink(os.path.join(SR, f))
    except FileNotFoundError: pass
open(os.path.join(SR, "busy"), "w").write("2")
r = s.localweb("console")
check(r == "ok opened" and srlog() == ["start"] and len(runs()) == 3, "a unit still going away: start tried again, then the browser starts (%s, %s)" % (r, srlog()))
os.unlink(os.path.join(SR, "active")); open(os.path.join(SR, "fail"), "w").close()
check(s.localweb("console") == "error the local-only Firefox did not start", "another systemd-run error: reported, not retried")
os.unlink(os.path.join(SR, "fail"))
# timeouts, longest last: the start script's wait < the tab unit's RuntimeMaxSec < the broker's wait < prestium-wl's
stsrc = open(os.path.join(I, "usr/local/lib/prestium/prestium-localfox-start")).read()
ow = int(re.search(r"^OPEN_WAIT=(\d+)$", stsrc, re.M).group(1))
wl = open(os.path.join(I, "usr/local/bin/prestium-wl")).read()
check(ow < g["LOCALWEB_OPEN_MAX"] < g["LOCALWEB_RUN_TIMEOUT"] and 'else 240 if sys.argv[1] == "localweb" else 60' in wl
      and 15 + 2 * g["LOCALWEB_RUN_TIMEOUT"] < 240,
      "timeouts in order: start script %d s < tab unit %d s < broker %d s < prestium-wl 240 s" % (ow, g["LOCALWEB_OPEN_MAX"], g["LOCALWEB_RUN_TIMEOUT"]))
g["TOR_RUNNER"] = ""; os.environ["PATH"] = old_path

# torrent-add
open(URL, "w").write("http://127.0.0.1:7685/AbCdEf0123_-xyz/\n")
answer[0] = 1
check(s.torrent_add("magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567") == "error cancelled"
      and not os.path.exists(os.path.join(T, "addreq")), "torrent-add: nothing added when the person cancels")
answer[0] = 0
r = s.torrent_add("magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567")
req = json.load(open(os.path.join(T, "addreq")))
check(r == "ok added" and req == {"base": "http://127.0.0.1:7685/AbCdEf0123_-xyz/",
                                  "arguments": {"filename": "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567"}},
      "torrent-add: magnet confirmed, passed to the RPC helper (%s)" % r)
check("zenity" in dialogs[-1] and any("magnet:?xt=urn:btih:0123456789abcdef" in a for a in dialogs[-1]), "torrent-add: the dialog shows the link")
tf = os.path.join(T, "x.torrent"); open(tf, "wb").write(b"d8:announce3:urle")
r = s.torrent_add("--file " + tf)
req = json.load(open(os.path.join(T, "addreq")))
check(r == "ok added" and set(req["arguments"]) == {"metainfo"}, "torrent-add: file read (as the user) and sent as metainfo")
open(tf, "wb").write(b"<html>")
check(s.torrent_add("--file " + tf).startswith("error not a .torrent"), "torrent-add: a non-torrent file is refused")
check(s.torrent_add("--file relative/x.torrent").startswith("error") and s.torrent_add("--file /a/../etc/x").startswith("error")
      and s.torrent_add("http://x/").startswith("error invalid"), "torrent-add: bad requests refused")
os.environ["ADD_RC"] = "1"; os.environ["ADD_LAST"] = "duplicate torrent"
check(s.torrent_add("magnet:?xt=urn:btih:00") == "error duplicate torrent", "torrent-add: the client's error is reported")
del os.environ["ADD_RC"], os.environ["ADD_LAST"]

# the RPC helper itself refuses anything but the torrent client's address
H2 = os.path.join(I, "usr/local/lib/prestium/prestium-localweb-torrent-add")
for body in ({"base": "http://127.0.0.1:7070/AbCdEf0123/", "arguments": {"filename": "magnet:?x"}},
             {"base": "http://127.0.0.1:7685/AbCdEf0123/", "arguments": {"filename": "x", "other": 1}}):
    p = subprocess.run(["python3", "-I", H2], input=json.dumps(body), capture_output=True, text=True, timeout=10)
    check(p.returncode == 2 and "invalid request" in p.stdout, "RPC helper refuses %s" % body)

# ---------------------------------------------------------------- 2.1.1 (PRE-15): the file picker
import socket
s.lw_picker = os.path.join(T, "picker")
def ask(line, user=None):
    if user: g["LOCALWEB_USER"] = user
    a, b = socket.socketpair()
    t = threading.Thread(target=s.picker_conn, args=(b,)); t.start()
    try:
        a.sendall(line)
    except BrokenPipeError:
        pass   # refused before it read the request
    out = b""
    while True:
        d = a.recv(4096)
        if not d: break
        out += d
    t.join(10); a.close(); g["LOCALWEB_USER"] = me.pw_name
    return out.decode().strip()
pf = os.path.join(T, "secret notes.txt"); open(pf, "w").write("only this file")
open(os.path.join(T, "other.txt"), "w").write("not this one")
answer[0] = 0; dialog_out[0] = pf + "\n"; dialogs.clear()
rep = ask(b"pick Upload file\n")
check(rep.startswith("ok " + os.path.join(LWH, "picked") + "/") and rep.endswith("/secret notes.txt")
      and open(rep[3:]).read() == "only this file", "picker: the chosen file is copied into the browser's picked/ folder (%s)" % rep)
check(dialogs and dialogs[-1][:2] == ["zenity", "--file-selection"] and "Upload file" in dialogs[-1][-1],
      "picker: a file dialog of the broker's (as the user), with the page's title")
check(stat.S_IMODE(os.stat(os.path.dirname(rep[3:])).st_mode) == 0o700 and stat.S_IMODE(os.stat(rep[3:]).st_mode) & 0o077 == 0,
      "picker: the copy is private to the browser's user")
check(len(os.listdir(os.path.join(LWH, "picked"))) == 1, "picker: nothing else is copied")
answer[0] = 1
check(ask(b"pick\n") == "error cancelled", "picker: cancelled at the dialog -> nothing")
answer[0] = 0; dialog_out[0] = "relative/x\n"
check(ask(b"pick\n") == "error invalid file name", "picker: a relative path is refused")
big = os.path.join(T, "big.bin"); open(big, "wb").write(b"\0" * (g["PICK_MAX"] + 1)); dialog_out[0] = big + "\n"
check(ask(b"pick\n").startswith("error the file is larger"), "picker: larger than 16 MB -> refused")
check(ask(b"open /etc/shadow\n") == "error invalid request" and ask(b"x" * 2000 + b"\n") == "error invalid request",
      "picker: only 'pick TITLE'")
dialogs.clear(); dialog_out[0] = pf + "\n"
check(ask(b"", user="root" if os.getuid() != 0 else "nobody") == "error refused" and not dialogs,
      "picker: a request from any uid but prestium-localweb is refused, no dialog")
check(s.pick_busy.acquire(blocking=False) and (ask(b"pick\n") == "error a file dialog is already open") is not None, "picker: one dialog at a time")
s.pick_busy.release()
check(g["safe_file_name"]("/x/.hidden") == "hidden" and g["safe_file_name"]("/x/a\nb;c.txt") == "a_b_c.txt"
      and g["safe_file_name"]("/x/" + "a" * 300).startswith("a") and len(g["safe_file_name"]("/x/" + "a" * 300)) == 120,
      "file names: no leading dot, no control or shell characters, at most 120 bytes")

# ---------------------------------------------------------------- 2.1.1 (PRE-15): downloads
DL = os.path.join(T, "dropbox"); os.makedirs(DL); g["LOCALWEB_DOWNLOADS"] = DL
sweep = g["sweep_downloads"]; seen = {}
def put(n, data=b"data", age=10):
    f = os.path.join(DL, n); open(f, "wb").write(data); t0 = time.time() - age; os.utime(f, (t0, t0)); return f
put("report.pdf", b"pdf"); put("report.pdf.part", b"")
put("movie.mkv", b"in progress", age=0)
sweep(s, seen, time.time())
check(sorted(os.listdir(DL)) == ["movie.mkv", "report.pdf", "report.pdf.part"] and not os.path.exists(os.path.join(T, "Downloads", "report.pdf")),
      "downloads: nothing moves while in progress or on first sight")
os.unlink(os.path.join(DL, "report.pdf.part"))
sweep(s, seen, time.time())
open(os.path.join(DL, "movie.mkv"), "ab").write(b" more")   # still growing
sweep(s, seen, time.time() + 5)
check(open(os.path.join(T, "Downloads", "report.pdf"), "rb").read() == b"pdf" and not os.path.exists(os.path.join(DL, "report.pdf"))
      and os.path.exists(os.path.join(DL, "movie.mkv")), "downloads: a finished file moves into ~/Downloads; a changing one waits")
check(stat.S_IMODE(os.stat(os.path.join(T, "Downloads", "report.pdf")).st_mode) == 0o600, "downloads: the copy is the user's, 0600")
put("report.pdf", b"second"); sweep(s, seen, time.time()); sweep(s, seen, time.time() + 5)
check(open(os.path.join(T, "Downloads", "report (1).pdf"), "rb").read() == b"second"
      and open(os.path.join(T, "Downloads", "report.pdf"), "rb").read() == b"pdf", "downloads: never over a file (a new name)")
os.symlink(os.path.join(T, "secret notes.txt"), os.path.join(DL, "link.txt"))
put(".hidden", b"h"); hl = put("hard.txt", b"x"); os.link(hl, os.path.join(T, "hard-elsewhere"))
os.symlink(os.path.join(T, "other.txt"), os.path.join(T, "Downloads", "trap.txt"))
put("trap.txt", b"t")
sweep(s, seen, time.time()); sweep(s, seen, time.time() + 5)
check(os.path.islink(os.path.join(DL, "link.txt")) and os.path.exists(os.path.join(DL, ".hidden")) and os.path.exists(hl)
      and not os.path.exists(os.path.join(T, "Downloads", "link.txt")) and not os.path.exists(os.path.join(T, "Downloads", "hard.txt")),
      "downloads: links, hard links and hidden files stay where they are")
check(open(os.path.join(T, "other.txt")).read() == "not this one" and open(os.path.join(T, "Downloads", "trap (1).txt"), "rb").read() == b"t",
      "downloads: a link planted in ~/Downloads is never written through")
put("we\x01ird\nname.txt", b"w"); sweep(s, seen, time.time()); sweep(s, seen, time.time() + 5)
check(os.path.exists(os.path.join(T, "Downloads", "we_ird_name.txt")), "downloads: odd names are made plain")
bsrc = open(BROKER).read()
check("stdin=fd" in bsrc and "O_EXCL" in bsrc and "O_NOFOLLOW" in bsrc and "again.st_ino == st.st_ino" in bsrc,
      "downloads (source): copied from a descriptor the broker opened, O_EXCL|O_NOFOLLOW, removed only if unchanged")
import shutil; shutil.rmtree(T, ignore_errors=True)
raise SystemExit(fail)

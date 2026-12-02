#!/usr/bin/python3
"""2.1.2 (PRE-15): the local-only Firefox's private bus and its small portal (prestium-localweb-portal),
run for real: dbus-daemon with Prestium's bus.conf (its user replaced by the one running this test),
the portal on it, and calls as GTK and Firefox make them: Settings (the desktop's look, dark mode),
FileChooser.OpenFile (answered from a stand-in for the broker's picker socket; only a file under the
browser's picked/ folder is accepted), SaveFile (into the download folder). Skips without dbus-daemon or
python3-gi. Not covered: real GTK/Firefox on the bus (needs a booted ISO)."""
import os, pwd, shutil, socket, subprocess, sys, tempfile, threading, time
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I = os.path.join(H, "config/includes.chroot")
fail = 0
def check(c, m):
    global fail
    print(("OK   " if c else "FAIL ") + m)
    if not c: fail = 1
try:
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
except (ImportError, ValueError):
    print("SKIP no python3-gi"); raise SystemExit(0)
if not shutil.which("dbus-daemon"):
    print("SKIP no dbus-daemon"); raise SystemExit(0)
T = tempfile.mkdtemp(prefix="prestium-portal-")
me = pwd.getpwuid(os.getuid()).pw_name
conf = open(os.path.join(I, "usr/local/share/prestium-localfox/bus.conf")).read()
check(conf.count('<allow user="prestium-localweb"/>') == 1, "bus.conf: one allowed user")
open(os.path.join(T, "bus.conf"), "w").write(conf.replace('user="prestium-localweb"', 'user="%s"' % me))
BUS = os.path.join(T, "bus")
d = subprocess.Popen(["dbus-daemon", "--config-file=" + os.path.join(T, "bus.conf"), "--address=unix:path=" + BUS,
                      "--nofork", "--nopidfile", "--nosyslog"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
for _ in range(100):
    if os.path.exists(BUS): break
    time.sleep(0.05)
HOME = os.path.join(T, "home"); os.makedirs(os.path.join(HOME, "picked", "abc"))
PF = os.path.join(HOME, "picked", "abc", "notes.txt"); open(PF, "w").write("x")
PICK = os.path.join(T, "pick"); os.makedirs(PICK)
answers = []; asked = []
lis = socket.socket(socket.AF_UNIX); lis.bind(os.path.join(PICK, "picker")); lis.listen(4)
def serve():
    while True:
        try: c, _ = lis.accept()
        except OSError: return
        asked.append(c.recv(1024).decode())
        c.sendall((answers.pop(0) + "\n").encode()); c.close()
threading.Thread(target=serve, daemon=True).start()
env = dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=" + BUS, HOME=HOME, PRESTIUM_LW_PORTAL_TEST="1",
           PRESTIUM_LW_PICKER_DIR=PICK, PRESTIUM_LW_DOWNLOADS="/var/lib/prestium-localweb-downloads",
           PRESTIUM_LW_GTK_THEME="Adwaita", PRESTIUM_LW_COLOR_SCHEME="prefer-dark", PRESTIUM_LW_FONT="Cantarell 11",
           PRESTIUM_LW_CURSOR_SIZE="32", PRESTIUM_LW_ICON_THEME="../../etc")
portal = subprocess.Popen([sys.executable, "-I", os.path.join(I, "usr/local/lib/prestium/prestium-localweb-portal")], env=env)
try:
    conn = Gio.DBusConnection.new_for_address_sync("unix:path=" + BUS, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                                                   Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    for _ in range(100):
        r = conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                           GLib.Variant("(s)", ("org.freedesktop.portal.Desktop",)), None, 0, 2000, None)
        if r.unpack()[0]: break
        time.sleep(0.05)
    def call(iface, method, args, sig):
        return conn.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", iface, method,
                              GLib.Variant(sig, args), None, 0, 5000, None).unpack()
    S = "org.freedesktop.portal.Settings"
    allv = call(S, "ReadAll", ([],), "(as)")[0]
    gi_ = allv["org.gnome.desktop.interface"]
    check(gi_["gtk-theme"] == "Adwaita" and gi_["color-scheme"] == "prefer-dark" and gi_["cursor-size"] == 32
          and gi_["font-name"] == "Cantarell 11" and gi_["icon-theme"] == "Adwaita",
          "Settings.ReadAll: the look from the broker; an odd icon theme falls back to the default (%s)" % gi_)
    check(allv["org.freedesktop.appearance"]["color-scheme"] == 1, "Settings: dark mode for Firefox (appearance color-scheme 1)")
    check(set(call(S, "ReadAll", (["org.freedesktop.*"],), "(as)")[0]) == {"org.freedesktop.appearance"}, "Settings.ReadAll: namespace patterns")
    check(call(S, "ReadOne", ("org.freedesktop.appearance", "color-scheme"), "(ss)")[0] == 1
          and call(S, "Read", ("org.gnome.desktop.interface", "gtk-theme"), "(ss)")[0] == "Adwaita", "Settings.Read and ReadOne")
    try:
        call(S, "ReadOne", ("org.gnome.desktop.interface", "nothing"), "(ss)"); nf = False
    except GLib.Error as e:
        nf = "NotFound" in e.message
    check(nf, "Settings: an unknown key -> NotFound")
    loop = GLib.MainLoop(); got = []
    def on_resp(c, sender, path, iface, sig, params):
        got.append((path, params.unpack())); loop.quit()
    conn.signal_subscribe(None, "org.freedesktop.portal.Request", "Response", None, None, 0, on_resp)
    def chooser(method, opts, answer=None):
        if answer is not None: answers.append(answer)
        got.clear()
        h = call("org.freedesktop.portal.FileChooser", method, ("", "Upload a file", opts), "(ssa{sv})")[0]
        GLib.timeout_add(5000, loop.quit); loop.run()
        return h, got[0][1] if got else None
    h, resp = chooser("OpenFile", {"handle_token": GLib.Variant("s", "t1")}, "ok " + PF)
    check(h.endswith("/request/" + conn.get_unique_name()[1:].replace(".", "_") + "/t1")
          and resp == (0, {"uris": ["file://" + PF]}), "OpenFile: the broker's chosen file comes back as its URI (%s)" % (resp,))
    check(asked and asked[-1] == "pick Upload a file\n", "OpenFile: asks the broker's picker with the title")
    _h, resp = chooser("OpenFile", {}, "error cancelled")
    check(resp == (1, {}), "OpenFile: cancelled at the broker -> cancelled")
    _h, resp = chooser("OpenFile", {}, "ok /etc/passwd")
    check(resp == (1, {}), "OpenFile: an answer outside picked/ is not passed on")
    _h, resp = chooser("OpenFile", {}, "ok " + HOME + "/picked/../../x")
    check(resp == (1, {}), "OpenFile: no '..' in the answer")
    n = len(asked)
    _h, resp = chooser("OpenFile", {"directory": GLib.Variant("b", True)})
    check(resp == (2, {}) and len(asked) == n, "OpenFile: folders are not offered (no dialog)")
    _h, resp = chooser("SaveFile", {"current_name": GLib.Variant("s", "../.bashrc")})
    check(resp == (0, {"uris": ["file:///var/lib/prestium-localweb-downloads/bashrc"]}),
          "SaveFile: into the download folder, a plain name (%s)" % (resp,))
    if os.getuid() == 0 and shutil.which("setpriv"):
        # the bus itself refuses any other uid (the socket's folder is what keeps them out on the ISO:
        # /run/prestium-localfox is 0700; here it is opened up to show the bus's own policy)
        os.chmod(T, 0o755); os.chmod(BUS, 0o777)
        code = ("import gi; gi.require_version('Gio','2.0'); from gi.repository import Gio\n"
                "try:\n Gio.DBusConnection.new_for_address_sync('unix:path=%s', Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT"
                " | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None); print('CONNECTED')\n"
                "except Exception as e: print('REFUSED')\n" % BUS)
        r = subprocess.run(["setpriv", "--reuid", "65534", "--regid", "65534", "--clear-groups", sys.executable, "-I", "-c", code],
                           capture_output=True, text=True, timeout=30)
        check(r.stdout.strip() == "REFUSED", "bus: another uid is refused by the bus's policy (%s)" % r.stdout.strip())
        os.chmod(T, 0o700)
    else:
        print("SKIP other-uid bus probe (not root)")
    try:
        call("org.freedesktop.portal.OpenURI", "OpenURI", ("", "file:///etc", {}), "(ssa{sv})"); other = True
    except GLib.Error:
        other = False
    check(not other, "no other portal (OpenURI) is answered")
finally:
    portal.terminate(); portal.wait(5); d.terminate(); d.wait(5); lis.close()
    shutil.rmtree(T, ignore_errors=True)
raise SystemExit(fail)

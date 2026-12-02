#!/usr/bin/python3
"""2.1.2: Prestium's look for Nyx (Tor Monitor), none of it touching what Nyx asks of Tor.
- prestium-nyx prints a PRESTIUM banner before Nyx starts and after it quits, only on a terminal, and
  runs /usr/bin/nyx as before (a child, PYTHONNOUSERSITE=1) with -c /usr/share/prestium/nyx/nyxrc.
- The nyxrc sets Nyx options and attr.* names and colours only: no write_logs_to, no password.
- The menu entry and prestium-nyx.desktop open foot with /etc/xdg/foot/prestium-nyx.ini (Prestium's
  palette, every colour Nyx uses at least 4.5:1 on the background) and the title
  "Prestium · Tor Monitor (Nyx)".
- Hook 0475 patches Nyx's header panel (dpkg-divert) with a one-row wordmark: on a stand-in
  header.py always; on Debian's nyx when it is installed or PRESTIUM_NYX_SRC names its package
  directory (.../dist-packages/nyx), also: the header rows Nyx drew before are unchanged one row
  lower, drawing asks Tor nothing, and Nyx itself run in a terminal against onion-grater's filter
  code and a stand-in Tor (tests/test_onion_grater_nyx.py) sends Tor the same commands with and without
  the patch. No root needed."""
import ast, configparser, os, pty, re, select, shutil, subprocess, sys, tempfile, time
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I = os.path.join(R, "config/includes.chroot")
fail = 0
def ok(m): print("OK   " + m)
def bad(m):
    global fail; print("FAIL " + m); fail = 1
def skip(m): print("SKIP " + m)
def check(c, m): (ok if c else bad)(m)
def rd(p): return open(os.path.join(I, p), encoding="utf-8").read()
T = tempfile.mkdtemp()
NYXRC = "/usr/share/prestium/nyx/nyxrc"
FOOT = "/etc/xdg/foot/prestium-nyx.ini"
HOOK = os.path.join(R, "config/hooks/live/0475-prestium-nyx-wordmark.hook.chroot")
HP = "usr/lib/python3/dist-packages/nyx/panel/header.py"
perms = rd("usr/share/prestium/build/perms.txt").splitlines()

# ---------------------------------------------------------------- A: the launcher and its banner
L = os.path.join(I, "usr/local/bin/prestium-nyx")
lt = open(L).read()
check(re.search(r'^/usr/bin/nyx -c %s "\$@"$' % re.escape(NYXRC), lt, re.M) and "exec " not in lt
      and lt.index("export PYTHONNOUSERSITE=1") < lt.index('\n/usr/bin/nyx -c'),
      "launcher: PYTHONNOUSERSITE=1, then /usr/bin/nyx -c the nyxrc as a child (no exec, argv[1] stays /usr/bin/nyx)")
check(re.search(r"^banner\(\) \{\n\t\[ -t 1 \] \|\| return 0$", lt, re.M) and lt.count("\nbanner\n") == 2,
      "launcher: the banner is printed only when stdout is a terminal, before and after Nyx")
FIG = [" ____  ____  _____ ____ _____ ___ _   _ __  __",
       r"|  _ \|  _ \| ____/ ___|_   _|_ _| | | |  \/  |",
       r"| |_) | |_) |  _| \___ \ | |  | || | | | |\/| |",
       r"|  __/|  _ <| |___ ___) || |  | || |_| | |  | |",
       r"|_|   |_| \_\_____|____/ |_| |___|\___/|_|  |_|"]
stub = os.path.join(T, "nyx"); open(stub, "w").write('#!/bin/sh\necho "NYX-RAN $*"\nexit ${STUB_RC:-0}\n'); os.chmod(stub, 0o755)
lw = os.path.join(T, "launcher"); open(lw, "w").write(lt.replace("\n/usr/bin/nyx -c", "\n%s -c" % stub)); os.chmod(lw, 0o755)

def on_tty(env, stdin=b"\n"):
    pid, fd = pty.fork()
    if pid == 0:
        os.execve(lw, [lw, "-s", "/run/onion-grater/control"], env)
    out, t0 = b"", time.time()
    os.write(fd, stdin)
    while time.time() - t0 < 15:
        r, _, _ = select.select([fd], [], [], 0.2)
        if r:
            try: d = os.read(fd, 65536)
            except OSError: break
            if not d: break
            out += d
    _, st = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(st), out.decode("utf-8", "replace").replace("\r\n", "\n")

env = {"PATH": "/usr/bin:/bin", "HOME": T}
rc, out = on_tty(env)
before, _, after = out.partition("NYX-RAN")
check(rc == 0 and all(l in before for l in FIG) and all(l in after for l in FIG) and "\033[1;34m" in before,
      "on a terminal: the PRESTIUM banner (figlet standard, blue) before Nyx starts and after it quits")
check("Tor Monitor \u00b7 control port filtered by onion-grater" in before and "n new identity" in before and "q quit" in before,
      "the banner's help line")
check("NYX-RAN -c %s -s /run/onion-grater/control" % NYXRC in out, "Nyx gets the nyxrc, then the menu's arguments")
rc, out = on_tty(dict(env, NO_COLOR="1"))
check(rc == 0 and FIG[0] in out and "\033[" not in out, "NO_COLOR: the banner without colour")
rc, out = on_tty(dict(env, STUB_RC="3"))
check(rc == 3 and "Nyx stopped (exit status 3)" in out and out.count(FIG[4]) == 2, "on a terminal, when Nyx fails: banner, then the reason and Enter")
t0 = time.time()
p = subprocess.run([lw, "-s", "/run/onion-grater/control"], input="", capture_output=True, text=True, timeout=10, env=env)
check(p.returncode == 0 and p.stdout == "NYX-RAN -c %s -s /run/onion-grater/control\n" % NYXRC and time.time() - t0 < 0.9,
      "stdout not a terminal: no banner and no pause, only Nyx's output")

# ---------------------------------------------------------------- B: the nyxrc
SAMPLE = {"data_directory", "password", "tor_chroot", "show_bits", "confirm_quit", "color_interface", "color_override",
          "unicode_support", "acs_support", "redraw_rate", "connection_rate", "resource_rate", "port_usage_rate",
          "logged_events", "deduplicate_log", "prepopulate_log", "logging_filter", "write_logs_to", "max_log_size",
          "graph_stat", "graph_interval", "graph_bound", "graph_height", "max_graph_width", "config_order",
          "show_private_options", "show_virtual_options", "connection_order", "resolve_processes", "show_addresses",
          "show_graph", "show_accounting", "show_log", "show_connections", "show_config", "show_torrc",
          "show_interpreter"}  # Nyx 2.1.0's web/nyxrc.sample
ATTR = {"attr.graph.title", "attr.graph.header.primary", "attr.graph.header.secondary", "attr.log_color",
        "attr.flag_colors", "attr.version_status_colors", "attr.hibernate_color", "attr.connection.category_color",
        "attr.connection.sort_color", "attr.config.category_color", "attr.config.sort_color"}
COLORS = {"Red", "Green", "Yellow", "Blue", "Cyan", "Magenta", "Black", "White"}
rc_lines = [l.strip() for l in rd(NYXRC[1:]).splitlines() if l.strip() and not l.lstrip().startswith("#")]
keys = [l.split()[0] for l in rc_lines]
check(all(k in SAMPLE or k in ATTR for k in keys), "nyxrc: only Nyx's documented options and attr.* names/colours")
check(not {"write_logs_to", "password", "tor_chroot", "logging_filter", "show_private_options"} & set(keys),
      "nyxrc: no write_logs_to, password, tor_chroot, logging_filter or show_private_options")
want = {"data_directory disabled", "confirm_quit false", "show_interpreter false", "graph_height 9"}
check(want <= set(rc_lines), "nyxrc: no cache in your home, q quits at once, no interpreter page, a taller graph")
check(all(l.split("=>")[1].strip() in COLORS for l in rc_lines if l.startswith("attr.log_color")),
      "nyxrc: log colours are Nyx colour names")
check(all("=>" in l for l in rc_lines if l.startswith("attr.")), "nyxrc: attr.* lines are KEY => VALUE")
check("0644 root root %s" % NYXRC in perms, "perms.txt: nyxrc 0644 root")
try:
    import stem.util.conf
    c = stem.util.conf.Config(); c.load(os.path.join(I, NYXRC[1:]))
    check(c.get("data_directory") == "disabled" and c.get("attr.graph.title", []) and
          dict(x.split(" => ") for x in c.get("attr.log_color", [])).get("NOTICE") == "Cyan",
          "nyxrc: loads with stem.util.conf, as Nyx loads it")
except ImportError:
    skip("python3-stem is not installed: nyxrc not loaded with stem")

# ---------------------------------------------------------------- C: the terminal window
menu = rd("etc/xdg/labwc/menu.xml")
CMD = "foot --config=%s --title='Prestium \u00b7 Tor Monitor (Nyx)' --app-id=prestium-nyx prestium-nyx -s /run/onion-grater/control" % FOOT
check('command="prestium-run %s"' % CMD in menu and '<item label="Tor Monitor (Nyx)"' in menu,
      "menu: Tor Monitor (Nyx) opens foot with the Prestium config and title")
desk = rd("usr/share/applications/prestium-nyx.desktop")
check("\nExec=%s\n" % CMD.replace("'", '"') in desk and "\nStartupWMClass=prestium-nyx\n" in desk,
      "prestium-nyx.desktop: the same command, app-id unchanged")
ini = configparser.ConfigParser(interpolation=None, strict=True); ini.read_string("[main]\n" + rd(FOOT[1:]))
base = configparser.ConfigParser(interpolation=None, strict=False); base.read_string("[main]\n" + rd("etc/xdg/foot/foot.ini"))
check(dict(ini["main"]) == {"font": base["main"]["font"], "pad": base["main"]["pad"]},
      "foot: font and padding as /etc/xdg/foot/foot.ini")
col = ini["colors"]
src = open(os.path.join(R, "tests/test_ui_consistency.py")).read()
PALETTE = ast.literal_eval(re.search(r"^PALETTE = (\{.*?\n\})", src, re.M | re.S).group(1))
check(set(col.keys()) == {"background", "foreground", "selection-background", "selection-foreground"} |
      {"%s%d" % (k, i) for k in ("regular", "bright") for i in range(8)} and all(v in PALETTE for v in col.values()),
      "foot: background, text, selection and all 16 colours, each from Prestium's palette (tests/test_ui_consistency.py)")
def lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
def ratio(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True); return (x + 0.05) / (y + 0.05)
low = ["%s %.1f" % (k, ratio(col[k], col["background"])) for k in ["foreground"] + ["%s%d" % (p, i) for p in ("regular", "bright") for i in range(1, 8)]
       if ratio(col[k], col["background"]) < 4.5]
check(not low and ratio(col["selection-foreground"], col["selection-background"]) >= 7 and
      ratio(col["background"], col["regular4"]) >= 4.5,
      "foot: text and Nyx's colours 4.5:1 or more on the background, selection 7:1, the wordmark (reverse blue) 4.5:1" + (" (low: %s)" % low if low else ""))
check("0644 root root %s" % FOOT in perms, "perms.txt: prestium-nyx.ini 0644 root")
if shutil.which("foot"):
    p = subprocess.run(["foot", "--check-config", "--config", os.path.join(I, FOOT[1:])], capture_output=True, text=True)
    check(p.returncode == 0, "foot --check-config accepts prestium-nyx.ini " + p.stderr.strip())
else:
    skip("foot is not installed: --check-config not run")

# ---------------------------------------------------------------- D: hook 0475, the wordmark in Nyx
h = open(HOOK).read()
check(os.access(HOOK, os.X_OK), "hook 0475 present, executable")
check('dpkg-divert --quiet --local --rename --divert "$P.debian" --add "$P"' in h and "WANT=2.1.0-3" in h
      and '[ "$v" = "$WANT" ] ||' in h and "--control-path nyx md5sums" in h and 'chown root:root "$F"' in h
      and 'chmod 0644 "$F"' in h and 'python3 -I -m py_compile "$F"' in h,
      "hook: Debian's header.py kept as header.py.debian (dpkg-divert), only nyx 2.1.0-3 and Debian's own file, root 0644, byte-compiled")
check("P=/usr/lib/python3/dist-packages/nyx/panel/header.py" in h and h.count("dist-packages/nyx/") == 1,
      "hook: patches nyx/panel/header.py only (under /usr, as onion-grater's identity checks need)")
hook = lambda root: subprocess.run(["sh", HOOK], env=dict(os.environ, PRESTIUM_NYX_ROOT=root), capture_output=True, text=True)

STANDIN = '''import nyx
import nyx.curses
import nyx.panel

from nyx.curses import RED, GREEN, YELLOW, CYAN, WHITE, BOLD, HIGHLIGHT


class HeaderPanel(nyx.panel.DaemonPanel):
  def get_height(self):
    """
    Stand-in with the blocks hook 0475 patches.
    """

    max_height = nyx.panel.DaemonPanel.get_height(self)

    if self._vals.is_relay:
      return min(max_height, 5 if self.is_wide() else 7)
    else:
      return min(max_height, 4 if self.is_wide() else 5)

  def _draw(self, subwindow):
    vals = self._vals  # local reference to avoid concurrency concerns
    interface = None

    _draw_status(subwindow, 0, self.get_height() - 1, interface.is_paused(), self._message, *self._message_attr)

  def _update(self):
    pass


class Sampling(object):
  pass
'''
def standin(name, text):
    root = os.path.join(T, name); f = os.path.join(root, HP)
    os.makedirs(os.path.dirname(f)); open(f, "w").write(text); return root, f
root, f = standin("s1", STANDIN)
r1 = hook(root); r2 = hook(root); pat = open(f).read()
check(r1.returncode == 0 and r2.returncode == 0 and open(f + ".debian").read() == STANDIN and pat.count("class _PrestiumRows") == 1
      and pat.count("PRESTIUM_ROWS = 1") == 1 and "self._draw_nyx(_PrestiumRows(subwindow, PRESTIUM_ROWS))" in pat,
      "hook patches a stand-in header.py, and again on a second run (from header.py.debian, once)")
check(oct(os.stat(f).st_mode & 0o777) == "0o644" and os.path.exists(os.path.join(os.path.dirname(f), "__pycache__")),
      "hook: the patched file is 0644 and byte-compiled")
for n, (o, m) in enumerate((("    if self._vals.is_relay:\n", "    if self._vals.is_relay :\n"),
                            ("self.get_height() - 1,", "self.get_height() - 2,"),
                            ("\n\nclass Sampling(object):\n", "\n\nclass Samples(object):\n"))):
    root, f = standin("bad%d" % n, STANDIN.replace(o, m))
    r = hook(root)
    check(r.returncode != 0 and "E: Nyx's header panel was not found as expected" in r.stdout and open(f).read() == STANDIN.replace(o, m),
          "hook fails the build, header.py left as it was, when a patched block differs (%d)" % (n + 1))
root2, f2 = standin("dup", STANDIN + "\n  def _draw(self, subwindow):\n    vals = self._vals  # local reference to avoid concurrency concerns\n")
r2 = hook(root2)
check(r2.returncode != 0 and "found 2" in r2.stdout + r2.stderr, "hook fails when a block appears twice")
added = re.search(r"HELPERS = '''(.*?)'''", h, re.S).group(1) + "".join(re.findall(r"''', '''(.*?)'''\)", h, re.S))
check(added and not re.search(r"controller|get_info|get_conf|get_listeners|\.msg\(|signal|setevents|add_event_listener", added, re.I),
      "hook: the added code asks Tor nothing (no controller, GETINFO, GETCONF, SIGNAL or events)")

# Debian's Nyx, when there is one: render the header with and without the patch, and run Nyx
NYX = os.environ.get("PRESTIUM_NYX_SRC") or "/usr/lib/python3/dist-packages/nyx"
try:
    import stem  # noqa: F401
    have_stem = True
except ImportError:
    have_stem = False
if not (os.path.isfile(os.path.join(NYX, "panel/header.py")) and have_stem):
    skip("no nyx package directory (install nyx or set PRESTIUM_NYX_SRC) or no python3-stem: Debian's Nyx not patched or run here")
else:
    roots = {}
    for kind in ("debian", "patched"):
        d = os.path.join(T, "nyx-" + kind, "usr/lib/python3/dist-packages"); os.makedirs(d)
        shutil.copytree(NYX, os.path.join(d, "nyx"), ignore=shutil.ignore_patterns("__pycache__", "*.debian"))
        if os.path.exists(os.path.join(NYX, "panel/header.py.debian")):  # an image's copy, patched already
            shutil.copy(os.path.join(NYX, "panel/header.py.debian"), os.path.join(d, "nyx/panel/header.py"))
        roots[kind] = d
    r = hook(os.path.join(T, "nyx-patched"))
    check(r.returncode == 0, "hook patches Debian's header.py (%s)" % NYX + ("" if r.returncode == 0 else ": " + r.stdout + r.stderr))
    RENDER = r'''
import json, sys, time, warnings
warnings.simplefilter("ignore")
time.time = lambda: 1700100000.0  # the same uptime in both renderings
sys.path.insert(0, sys.argv[1])
import nyx, nyx.curses, nyx.panel, nyx.panel.header as h
assert h.__file__.startswith(sys.argv[1])
def no_tor(*a, **k): raise AssertionError("the header asked tor something while drawing")
h.tor_controller = nyx.tor_controller = no_tor
class Iface:
    def is_paused(self): return False
    def get_page(self): return 0
    def page_count(self): return 4
h.nyx_interface = lambda: Iface()
class Sub:
    def __init__(s, w, ht):
        s.width, s.height, s.rows, s.attr0 = w, ht, [[" "] * w for _ in range(ht)], []
    def addstr(s, x, y, msg, *attr):  # as nyx.curses._Subwindow.addstr
        if s.width > x and s.height > y:
            if y < 0: return x
            m = msg[:s.width - x]
            for i, c in enumerate(m): s.rows[y][x + i] = c
            if y == 0: s.attr0.append([x, m, [str(a) for a in attr]])
            return x + len(m)
        return x
out = []
for W in (160, 100, 60):
  for H in (40, 3, 1):
    for relay in (False, True):
      for conn in (True, False):
        nyx.curses.screen_size = lambda W=W, H=H: nyx.curses.Dimensions(W, H)
        v = dict(retrieved=0, is_connected=conn, connection_time=1700000000, last_heartbeat=1700000000,
                 fingerprint="Unknown", nickname="Unnamed", newnym_wait=0, exit_policy=None, flags=["Guard"] if relay else [],
                 version="0.4.9.15", version_status="recommended", address="Unknown", or_port="9001" if relay else "",
                 dir_port="0", control_port=None, socket_path="/run/onion-grater/control", is_relay=relay, auth_type="cookie",
                 pid=4242, start_time=1700000000, fd_limit=-1, fd_used=None, nyx_total_cpu_time=0, tor_cpu="0.0",
                 nyx_cpu="0.0", memory=0, memory_percent="0.0", hostname="prestium", platform="Linux 6.12")
        p = object.__new__(h.HeaderPanel)
        p._vals, p._last_width, p._message, p._message_attr, p._pause_time, p._top = h.Sampling(**v), W, None, [], 0, 0
        ht = p.get_height(); s = Sub(W, ht); p._draw(s)
        out.append(dict(W=W, H=H, height=ht, rows=["".join(r).rstrip() for r in s.rows], attr0=s.attr0))
json.dump(out, sys.stdout)
'''
    import json
    rend = {}
    for kind, d in roots.items():
        p = subprocess.run([sys.executable, "-I", "-B", "-c", RENDER, d], capture_output=True, text=True, timeout=60)
        rend[kind] = json.loads(p.stdout) if p.returncode == 0 else None
        if p.returncode: print(p.stderr[-2000:])
    if rend["debian"] and rend["patched"]:
        same = all(b["height"] == a["height"] + 1 and b["rows"][1:] == a["rows"] for a, b in zip(rend["debian"], rend["patched"]) if a["H"] == 40)
        small = all(b["height"] == a["height"] == a["H"] for a, b in zip(rend["debian"], rend["patched"]) if a["H"] < 40)
        mark = all(b["rows"][0].startswith(" PRESTIUM   Tor Monitor"[:b["W"]]) and b["attr0"][0][1:] == [" PRESTIUM ", ["Blue", "Bold", "Highlight"]]
                   for b in rend["patched"])
        check(same, "Debian's Nyx: every header row it drew is drawn unchanged one row lower (relay or not, wide or narrow, "
                    "connected or not), and drawing asked Tor nothing (tor_controller raises there)")
        check(small, "Debian's Nyx: on a screen too short for the header the panel stays within it")
        check(mark, "Debian's Nyx: row 0 is the wordmark, ' PRESTIUM ' in reverse bold blue, then the tagline")
    else:
        bad("Debian's Nyx: the header could not be drawn")
    # Nyx itself in a terminal, through onion-grater's filter code to a stand-in Tor
    E2E = r'''
import asyncio, os, pty, select, signal, struct, sys, tempfile, threading, time, fcntl, termios, json
sys.path.insert(0, sys.argv[1]); root, nyxrc = sys.argv[2], sys.argv[3]
import test_onion_grater_nyx as T
g = T.g; t = tempfile.mkdtemp()
tor = T.FakeTor(os.path.join(t, "tor")); cookie = os.path.join(t, "cookie"); open(cookie, "wb").write(b"\0" * 32)
g.TOR_SOCK, g.COOKIE = tor.path, cookie
g.identify = lambda conn: ("nyx", "/usr/bin/nyx", os.getpid())
listen = os.path.join(t, "control"); stop = threading.Event()
def run():
    async def main():
        a = await asyncio.start_unix_server(tor.serve, path=tor.path)
        b = await asyncio.start_unix_server(g.handle, path=listen)
        async with a, b:
            while not stop.is_set(): await asyncio.sleep(0.05)
    asyncio.run(main())
th = threading.Thread(target=run, daemon=True); th.start()
while not os.path.exists(listen): time.sleep(0.05)
home = os.path.join(t, "home"); os.mkdir(home)
pid, fd = pty.fork()
if pid == 0:
    os.environ.update(TERM="xterm-256color", PYTHONNOUSERSITE="1", HOME=home, LANG="C.UTF-8")
    os.execv(sys.executable, [sys.executable, "-I", "-B", "-W", "ignore", "-c",
        "import sys; sys.path.insert(0, %r); sys.argv = ['nyx', '-s', %r, '-c', %r]; import nyx.starter; sys.exit(nyx.starter.main())" % (root, listen, nyxrc)])
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 100, 0, 0))
buf, t0, quit_at = b"", time.time(), None
while time.time() - t0 < 30:
    r, _, _ = select.select([fd], [], [], 0.2)
    if r:
        try: d = os.read(fd, 65536)
        except OSError: break
        if not d: break
        buf += d
    if quit_at is None and (b"Events (" in buf and time.time() - t0 > 5):
        os.write(fd, b"q"); quit_at = time.time()
    if quit_at and time.time() - quit_at > 8:
        os.kill(pid, signal.SIGKILL); break
_, st = os.waitpid(pid, 0); stop.set(); th.join(3)
# SETEVENTS: the events ever asked for (stem's intermediate lists depend on timing)
ev = sorted({w for l in tor.received if l.startswith("SETEVENTS") for w in l.split()[1:]})
cmds = sorted({l for l in tor.received if not l.startswith("SETEVENTS")}) + ["SETEVENTS (any of) " + " ".join(ev)]
json.dump(dict(exit=os.waitstatus_to_exitcode(st), cmds=cmds, nyxdir=os.path.exists(os.path.join(home, ".nyx")),
               screen={k: k.encode() in buf for k in ("PRESTIUM", "Tor Monitor - control port filtered by onion-grater",
                                                     "Tor bandwidth", "page 1 / 4")}), sys.stdout)
'''
    e = {}
    for kind, d in roots.items():
        p = subprocess.run([sys.executable, "-I", "-B", "-c", E2E, os.path.join(R, "tests"), d, os.path.join(I, NYXRC[1:])],
                           capture_output=True, text=True, timeout=120)
        e[kind] = json.loads(p.stdout) if p.returncode == 0 and p.stdout else None
        if not e[kind]: print(p.stderr[-2000:])
    if e["debian"] and e["patched"]:
        d, pt = e["debian"], e["patched"]
        check(d["exit"] == 0 and pt["exit"] == 0 and d["cmds"] and d["cmds"] == pt["cmds"],
              "Nyx run against onion-grater and a stand-in Tor: the same %d commands reach Tor with and without the wordmark, and q quits" % len(d["cmds"])
              + ("" if d["cmds"] == pt["cmds"] else " (differ: %s)" % sorted(set(d["cmds"]) ^ set(pt["cmds"]))))
        check(pt["screen"]["PRESTIUM"] and pt["screen"]["Tor Monitor - control port filtered by onion-grater"] and not d["screen"]["PRESTIUM"],
              "Nyx run: the wordmark is on screen (and not without the patch)")
        check(pt["screen"]["Tor bandwidth"] and pt["screen"]["page 1 / 4"] and not pt["nyxdir"],
              "Nyx run with the nyxrc: the graph is titled 'Tor bandwidth', four pages (no interpreter), no ~/.nyx")
    else:
        bad("Nyx could not be run against the stand-in Tor")
shutil.rmtree(T, ignore_errors=True)
sys.exit(fail)

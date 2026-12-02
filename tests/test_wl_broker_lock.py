#!/usr/bin/env python3
"""2.1.2 (review 2, L6): the Wayland broker locks the compositor's full socket through an O_PATH|O_NOFOLLOW
descriptor (lock_socket), so a link swapped in at that name can't redirect its chown/chmod. The function
is taken from the broker and run on stand-in files (as root through sudo -n when possible)."""
import ast, os, socket, stat, subprocess, sys, tempfile

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(R, "config/includes.chroot/usr/local/sbin/prestium-wl-broker")
fails = 0
def check(c, msg):
    global fails
    print(("OK   " if c else "FAIL ") + msg); fails += 0 if c else 1

src = open(B).read()
tree = ast.parse(src)
fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "lock_socket"]
check(len(fn) == 1, "the broker has lock_socket()")
start = src[src.index("    def start(self):"):]
start = start[:start.index("\n    def ", 10)]
check("lock_socket(self.full)" in start and "os.chmod(self.full" not in start and "os.lchown(self.full" not in start,
      "start() locks the full socket only through lock_socket")
code = ast.get_source_segment(src, fn[0]) if fn else ""
check("os.O_PATH | os.O_NOFOLLOW" in code and "/proc/self/fd/%d" in code and "st_ino" in code,
      "lock_socket: O_PATH|O_NOFOLLOW, /proc/self/fd, same inode afterwards")

runner = r'''
import os, socket, stat, sys
ns = {"os": os, "stat": stat}
exec(sys.stdin.read(), ns)
lock = ns["lock_socket"]; d = sys.argv[1]
res = []
s = socket.socket(socket.AF_UNIX); s.bind(d + "/wayland-0"); os.chmod(d + "/wayland-0", 0o777)
lock(d + "/wayland-0"); st = os.lstat(d + "/wayland-0")
res.append("sock %d %o" % (st.st_uid, stat.S_IMODE(st.st_mode)))
open(d + "/victim", "w").close(); os.chmod(d + "/victim", 0o644); os.chown(d + "/victim", 4321, 4321)
os.symlink(d + "/victim", d + "/link")
try:
    lock(d + "/link"); res.append("link locked")
except RuntimeError as e:
    res.append("link refused")
st = os.stat(d + "/victim"); res.append("victim %d %o" % (st.st_uid, stat.S_IMODE(st.st_mode)))
try:
    lock(d + "/victim"); res.append("file locked")
except RuntimeError:
    res.append("file refused")
print(";".join(res))
'''
if fn and subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0:
    d = tempfile.mkdtemp()
    os.chmod(d, 0o755)
    r = subprocess.run(["sudo", "-n", sys.executable, "-I", "-c", runner, d], input=code, capture_output=True, text=True)
    subprocess.run(["sudo", "-n", "rm", "-rf", d])
    out = r.stdout.strip()
    check(r.returncode == 0 and "sock 0 600" in out, "a real socket ends root-owned 0600 (%s)" % (out or r.stderr.strip()[-200:]))
    check("link refused" in out and "victim 4321 644" in out, "a link at that name is refused, its target untouched")
    check("file refused" in out, "a plain file at that name is refused")
else:
    print("SKIP sudo -n unavailable: lock_socket not run as root")
print("ok" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)

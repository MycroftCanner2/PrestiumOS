#!/usr/bin/env python3
"""Prestium 2.1.2 (PRE-11): Gajim OpenPGP Keys backs up and restores an account's OMEMO device, Gajim
2.1's ~/.local/share/gajim/omemo_<JID>.db (device ID, identity key pair, prekeys, sessions, contacts'
identity keys and trust). With the real gpg (the passphrase on a pipe, 2.1.2) in temporary homes, and the database
made by Gajim's own OMEMOStorage and omemo_dr's session manager (in a separate Python: Gajim loads GTK 4):
the backup is armored and encrypted, mode 600, never overwrites and is refused while Gajim runs or after
an unclean close; a wrong passphrase, an unencrypted file, another account's backup and damaged or
foreign databases are refused before anything is written; a restore keeps the current database (and an
unfinished -wal) aside, writes mode 600, and Gajim's own storage then reads the same device ID,
fingerprint and contact trust. Also the command line, the window's buttons and the schema version
against the installed Gajim."""
import importlib.util, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, unittest

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INC = os.path.join(R, "config", "includes.chroot")
BIN = os.path.join(INC, "usr", "local", "bin", "prestium-gajim-keys")
sys.dont_write_bytecode = True     # no __pycache__ in config/includes.chroot (live-build would ship it)
sys.path.insert(0, os.path.join(INC, "usr", "local", "lib", "prestium-keys"))
import gajim_keys as gk  # noqa: E402

JID = "alice@example.i2p"
PP = "correct horse"
PW = ["--pinentry-mode", "loopback", "--passphrase", PP]     # the fixtures' own gpg runs only
HAVE_GPG = shutil.which("gpg") is not None
GAJIM_STORAGE = "/usr/lib/python3/dist-packages/gajim/common/storage/omemo.py"
HAVE_GAJIM = os.path.isfile(GAJIM_STORAGE) and all(importlib.util.find_spec(m) is not None for m in ("gajim", "omemo_dr"))
BOB_KEY = bytes([5]) + bytes(range(32))

MAKE = r"""
import logging, sqlite3, sys, json, warnings
warnings.simplefilter("ignore")
from pathlib import Path
import gajim.common.modules  # first, or the storage import is circular
from gajim.common.storage.omemo import OMEMOStorage
from omemo_dr.session_manager import OMEMOSessionManager
from omemo_dr.structs import OMEMOConfig
path, jid, mode = sys.argv[1:4]
log = logging.LoggerAdapter(logging.getLogger("t"), {})
st = OMEMOStorage("acct", Path(path), log)
if mode == "make":
    cfg = OMEMOConfig(default_prekey_amount=100, min_prekey_amount=80, spk_archive_seconds=86400 * 15,
                      spk_cycle_seconds=86400 * 30, unacknowledged_count=2000)
    OMEMOSessionManager(jid, st, cfg, "acct")
    st._con.execute("INSERT INTO identities (recipient_id, registration_id, public_key, timestamp, trust) "
                    "VALUES (?, 4711, ?, 1764000000, 1)", ("bob@example.i2p", bytes.fromhex(sys.argv[4])))
    st._con.commit()
fp = st.get_fingerprints("bob@example.i2p")
print(json.dumps({"device_id": st.get_our_device_id(),
                  "fingerprint": st.get_identity_key_pair().get_public_key().get_fingerprint(),
                  "bob": [[r.public_key.get_fingerprint(), int(r.trust)] for r in fp]}))
"""


def rd(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()


def wr(path, data):
    with open(path, "wb") as f:
        f.write(data)


def gajim_db(path, jid=JID, mode="make"):
    p = subprocess.run([sys.executable, "-W", "ignore", "-c", MAKE, path, jid, mode, BOB_KEY.hex()],
                       capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise AssertionError(p.stderr[-2000:])
    return json.loads(p.stdout.strip().splitlines()[-1])


@unittest.skipUnless(HAVE_GPG and HAVE_GAJIM, "gpg, Gajim or python3-omemo-dr not installed")
class Omemo(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="pgo-")
        self.saved = (gk.HOME, gk.DATA)
        gk.HOME = os.path.join(self.t, "home")
        gk.DATA = os.path.join(gk.HOME, ".local/share/gajim")
        os.makedirs(gk.DATA)
        self.db = gk.omemo_db(JID)
        self.orig = gajim_db(self.db)
        self.dest = os.path.join(self.t, JID + gk.OMEMO_SUFFIX)

    def tearDown(self):
        (gk.HOME, gk.DATA) = self.saved
        shutil.rmtree(self.t, ignore_errors=True)

    def backup(self):
        return gk.omemo_backup(JID, self.dest, gajim_is_running=False, passphrase=PP)

    # ------------------------------------------------------------------------- where and what
    def test_path_and_status(self):
        self.assertEqual(self.db, os.path.join(gk.DATA, "omemo_alice@example.i2p.db"))
        self.assertEqual(gk.omemo_db("Alice@Example.I2P"), self.db)      # Gajim names it by the bare JID
        with self.assertRaises(gk.KeyError_):
            gk.omemo_db("../x@y")
        info, text = gk.omemo_status(JID)
        self.assertEqual((info.device_id, info.fingerprint), (self.orig["device_id"], self.orig["fingerprint"]))
        self.assertEqual((info.contacts, info.trust, info.prekeys), (1, {1: 1}, 100))
        self.assertIn("device ID %d" % info.device_id, text)
        self.assertIn("1 Verified", text)
        self.assertIsNone(gk.omemo_status("nobody@example.i2p")[0])

    def test_schema_version_matches_gajim(self):
        src = rd(GAJIM_STORAGE, "r")
        self.assertEqual(max(int(v) for v in re.findall(r"user_version=(\d+)", src)), gk.OMEMO_DB_VERSION)
        for tab, cols in gk.OMEMO_TABLES.items():
            self.assertIn("CREATE TABLE IF NOT EXISTS %s" % tab, src.replace("prekeys(", "prekeys ("))

    # ------------------------------------------------------------------------------- backup
    def test_backup_is_encrypted_and_new(self):
        tmps = lambda: {n for n in os.listdir("/tmp") if n.startswith("prestium-keys-")}
        t0 = tmps()
        info = self.backup()
        self.assertEqual(tmps() - t0, set())                # gpg's temporary home is removed
        self.assertEqual(info.device_id, self.orig["device_id"])
        data = rd(self.dest)
        self.assertTrue(data.startswith(b"-----BEGIN PGP MESSAGE-----"))
        self.assertNotIn(b"SQLite format 3", data)
        self.assertNotIn(gk.OMEMO_MAGIC, data)
        self.assertEqual(oct(os.stat(self.dest).st_mode & 0o777), "0o600")
        pk = subprocess.run(["gpg", "--batch", "--list-packets"], input=data, capture_output=True).stdout.decode()
        self.assertIn("symkey enc packet", pk)
        self.assertIn("cipher 9", pk)                       # AES-256
        with self.assertRaises(gk.KeyError_):
            self.backup()                                   # never overwrites
        with self.assertRaises(gk.KeyError_):
            gk.omemo_backup(JID, os.path.join(self.t, "x.asc"), gajim_is_running=False)

    def test_backup_refused_while_gajim_runs_or_unclean(self):
        with self.assertRaises(gk.KeyError_) as c:
            gk.omemo_backup(JID, self.dest, gajim_is_running=True)
        self.assertIn("Quit Gajim", str(c.exception))
        with open(self.db + "-wal", "wb") as f:
            f.write(b"x" * 100)
        with self.assertRaises(gk.KeyError_) as c:
            self.backup()
        self.assertIn("did not close", str(c.exception))
        self.assertFalse(os.path.exists(self.dest))
        with self.assertRaises(gk.KeyError_):
            gk.omemo_backup("nobody@example.i2p", self.dest, gajim_is_running=False)

    # ------------------------------------------------------------------------------ restore
    def test_round_trip_keeps_device_and_trust(self):
        self.backup()
        before = rd(self.db)
        os.unlink(self.db)
        other = gajim_db(self.db)                          # a new boot: Gajim made a new device
        self.assertNotEqual(other["device_id"], self.orig["device_id"])
        with open(self.db + "-wal", "wb") as f:            # and left a WAL that belongs to it
            f.write(b"w" * 64)
        bk = gk.omemo_read_backup(self.dest, PP)
        self.assertEqual((bk.account, bk.meta["device_id"]), (JID, self.orig["device_id"]))
        info, kept = gk.omemo_restore(JID, bk, gajim_is_running=False)
        self.assertEqual(rd(self.db), before)
        self.assertEqual(oct(os.stat(self.db).st_mode & 0o777), "0o600")
        self.assertEqual(os.stat(self.db).st_uid, os.getuid())
        self.assertTrue(kept and os.path.basename(kept).startswith("omemo_%s.db.before-import-" % JID))
        self.assertEqual(gk.omemo_inspect(rd(kept)).device_id, other["device_id"])
        self.assertFalse(os.path.exists(self.db + "-wal"))
        self.assertTrue(os.path.exists(kept + "-wal"))
        self.assertFalse(os.path.exists(self.db + ".prestium-import"))
        seen = gajim_db(self.db, mode="read")             # Gajim's own storage on the restored file
        self.assertEqual(seen, self.orig)
        self.assertEqual(seen["bob"][0][1], 1)            # bob's key still Verified

    def test_restore_into_empty_data_dir(self):
        self.backup()
        shutil.rmtree(gk.DATA)
        info, kept = gk.omemo_restore(JID, gk.omemo_read_backup(self.dest, PP), gajim_is_running=False)
        self.assertIsNone(kept)
        self.assertEqual(info.device_id, self.orig["device_id"])
        self.assertEqual(oct(os.stat(gk.DATA).st_mode & 0o777), "0o700")

    def test_restore_refusals_change_nothing(self):
        self.backup()
        bk = gk.omemo_read_backup(self.dest, PP)
        snap = rd(self.db)
        with self.assertRaises(gk.KeyError_):
            gk.omemo_restore(JID, bk, gajim_is_running=True)
        with self.assertRaises(gk.KeyError_) as c:
            gk.omemo_restore("bob@example.i2p", bk, gajim_is_running=False)
        self.assertIn("for alice@example.i2p", str(c.exception))
        with self.assertRaises(gk.KeyError_) as c:
            gk.omemo_read_backup(self.dest, "wrong")
        self.assertIn("Wrong passphrase", str(c.exception))
        with self.assertRaises(gk.KeyError_):
            gk.omemo_read_backup(self.dest)                   # no passphrase: refused, no prompt
        # an armored but unencrypted message (gpg --store) is not a backup
        plain = gk.OMEMO_MAGIC + json.dumps(bk.meta).encode() + b"\n" + bk.data
        raw = subprocess.run(["gpg", "--batch", "--armor", "--store"], input=plain, capture_output=True, check=True).stdout
        p = os.path.join(self.t, "plain" + gk.OMEMO_SUFFIX)
        wr(p, raw)
        with self.assertRaises(gk.KeyError_) as c:
            gk.omemo_read_backup(p, PP)
        self.assertIn("not decrypted", str(c.exception))
        # an OpenPGP key backup is not an OMEMO backup
        q = os.path.join(self.t, "q" + gk.OMEMO_SUFFIX)
        enc = subprocess.run(["gpg", "--batch", "--homedir", self.t, *PW, "--armor", "--symmetric"],
                             input=b"-----BEGIN PGP " + b"PRIVATE KEY BLOCK-----", capture_output=True, check=True).stdout
        wr(q, enc)
        with self.assertRaises(gk.KeyError_):
            gk.omemo_read_backup(q, PP)
        subprocess.run(["gpgconf", "--homedir", self.t, "--kill", "all"], capture_output=True)
        # a header that does not match the database
        bad = gk.OmemoBackup(dict(bk.meta, account="alice@example.i2p"), bk.info, bk.data[:-4096])
        with self.assertRaises(gk.KeyError_):
            gk.omemo_restore(JID, bad, gajim_is_running=False)
        self.assertEqual(rd(self.db), snap)
        self.assertEqual(sorted(os.listdir(gk.DATA)), ["omemo_%s.db" % JID])

    # ---------------------------------------------------------------------------- validation
    def variant(self, sql=None, mutate=None):
        p = os.path.join(self.t, "v.db")
        shutil.copy(self.db, p)
        if sql:
            c = sqlite3.connect(p); c.executescript(sql); c.commit(); c.close()
        data = rd(p)
        os.unlink(p)
        return mutate(data) if mutate else data

    def test_inspect_refuses_foreign_or_damaged(self):
        gk.omemo_inspect(self.variant())
        cases = {
            "not an sqlite": self.variant(mutate=lambda d: b"x" + d[1:]),
            "damaged": self.variant(mutate=lambda d: d[:4096] + bytes(len(d) - 8192) + d[-4096:]),
            "version": self.variant("PRAGMA user_version=11;"),
            "trigger": self.variant("CREATE TRIGGER t AFTER INSERT ON sessions BEGIN DELETE FROM prekeys; END;"),
            "view": self.variant("CREATE VIEW v AS SELECT * FROM secret;"),
            "table sessions": self.variant("DROP TABLE sessions;"),
            "identities": self.variant("INSERT INTO secret SELECT * FROM secret;"),
            "key pair": self.variant("UPDATE secret SET private_key = x'00';"),
            "empty": b"",
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(gk.KeyError_):
                gk.omemo_inspect(data)

    # ---------------------------------------------------------------------------- front ends
    def test_command_line(self):
        env = dict(os.environ, HOME=gk.HOME)
        # a new session: no controlling terminal, so no prompt can wait on one
        run = lambda *a, **kw: subprocess.run([sys.executable, "-I", BIN, *a], capture_output=True, text=True, env=env,
                                              timeout=120, start_new_session=True, **kw)
        self.assertEqual(run("--omemo-backup", JID).returncode, 2)
        self.assertEqual(run("--omemo-restore", "../x", self.dest).returncode, 2)
        p = run("--omemo-backup", JID, os.path.join(self.t, "x.asc"))
        self.assertEqual(p.returncode, 1)
        self.assertIn(gk.OMEMO_SUFFIX, p.stderr)
        p = run("--omemo-restore", JID, os.path.join(self.t, "missing" + gk.OMEMO_SUFFIX))
        self.assertEqual(p.returncode, 1)
        self.assertIn("Not done", p.stderr)
        p = run("--omemo-backup", JID, self.dest)            # no terminal and no --passphrase-fd
        self.assertEqual(p.returncode, 1)
        self.assertIn("--passphrase-fd", p.stderr)
        self.assertFalse(os.path.exists(self.dest))

        def with_fd(text, *a):
            r, w = os.pipe()
            os.write(w, text.encode() + b"\n"); os.close(w)
            try:
                return run(a[0], "--passphrase-fd", str(r), *a[1:], pass_fds=(r,))
            finally:
                os.close(r)
        p = with_fd("short", "--omemo-backup", JID, self.dest)
        self.assertEqual(p.returncode, 1)
        self.assertIn("at least", p.stderr)
        p = with_fd(PP, "--omemo-backup", JID, self.dest)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn(PP, p.stdout + p.stderr)
        p = with_fd("wrong", "--omemo-restore", JID, self.dest)
        self.assertEqual(p.returncode, 1)
        self.assertIn("Wrong passphrase", p.stderr)
        p = with_fd(PP, "--omemo-restore", JID, self.dest)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("OMEMO restored", p.stdout)
        self.assertEqual(gk.omemo_inspect(rd(self.db)).device_id, self.orig["device_id"])
        p = run("--check", JID)
        self.assertIn("OMEMO: device ID %d" % self.orig["device_id"], p.stdout)
        self.assertIn("--omemo-backup", run("--help").stdout)

    def test_window_has_omemo_section(self):
        src = rd(BIN, "r")
        for s in ('Gtk.Frame(label=" OMEMO device ")', 'label="Back up OMEMO…"', 'label="Restore OMEMO…"',
                  "gk.omemo_backup(jid, path, passphrase=pp)", "gk.omemo_read_backup(path, passphrase=pp)",
                  "gk.omemo_restore(jid, bk)",
                  "self.fill_omemo(jid)"):
            self.assertIn(s, src)
        body = src[src.index("def fill_omemo"):src.index("def omemo_run")]
        self.assertIn("not running", body)               # both buttons off while Gajim runs
        self.assertNotIn('"--passphrase"', src)        # never a passphrase in gpg's arguments
        body = src[src.index("def on_omemo_backup"):src.index("def fill_contacts")]
        self.assertEqual(body.count("self.ask_passphrase("), 2)  # backup (new, typed twice) and restore
        self.assertIn("new=True", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)

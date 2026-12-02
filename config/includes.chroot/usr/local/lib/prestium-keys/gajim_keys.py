# Prestium 2.1: Gajim OpenPGP Keys, the library (no GTK). Used by the window and by
# "prestium-gajim-keys --check" (/usr/local/bin/prestium-gajim-keys), and by tests/test_gajim_keys.py.
#
# Gajim's OpenPGP plugin (gajim-openpgp 1.7, XEP-0373) keeps one GnuPG home directory per account,
# ~/.local/share/gajim/openpgp/<bare JID>/, and uses the first secret key in it. It accepts a key only if
# its first "xmpp:" user ID is exactly xmpp:<bare JID>, and it ignores every key in that keyring that has
# no "xmpp:" user ID at all and asks GnuPG to delete it (gajim-openpgp backend/gpgme.py get_keys(); for a
# secret key gpg-agent then asks for a confirmation, or the deletion fails). The keys it
# makes itself are GnuPG's default algorithm (ed25519 + cv25519), no expiry and no passphrase.
#
# Everything here runs the system gpg with --homedir; there is no crypto code of its own and no network
# (gpg is never asked to reach a keyserver). 2.1.2: passphrases are asked by the window itself (or
# the terminal, for the command line) and handed to gpg over a pipe (--pinentry-mode loopback
# --passphrase-fd), never in its arguments, its environment, a file or a log; every other gpg call runs
# with --pinentry-mode error, so gpg-agent never starts a pinentry. (Up to 2.1.1 gpg-agent's
# pinentry-gnome3 was to prompt through GCR's prompter across app-confine's D-Bus filter; on a booted
# system no prompt appeared and gpg reported "Operation cancelled", so backups, restores and
# passphrase-protected keys all failed.)
#
# The user's own keyring (~/.gnupg, Kleopatra's) is only read, and never by gpg: its public keyring is
# copied into a private temporary directory, gpg lists and exports from the copy, and the secret key
# files (private-keys-v1.d/<keygrip>.key, still protected by their passphrase) are copied byte for byte
# into the account's keyring. Nothing in ~/.gnupg is written, locked or started (no gpg-agent, no
# keyboxd on ~/.gnupg). AppArmor (usr.local.bin.prestium-gajim-keys) enforces the same.
import json, os, re, shutil, sqlite3, stat, subprocess, tempfile, time

GPG = "/usr/bin/gpg"
GPGCONF = "/usr/bin/gpgconf"
HOME = os.path.expanduser("~")
# Gajim's own folders on Prestium (the session sets no XDG_*_HOME; the window points XDG_CONFIG_HOME at
# Prestium's GTK style, so it is not read here)
DATA = os.path.join(HOME, ".local", "share", "gajim")
CONFIG = os.path.join(HOME, ".config", "gajim")
OPENPGP = os.path.join(DATA, "openpgp")
SETTINGS = os.path.join(CONFIG, "settings.sqlite")
GNUPG = os.path.join(HOME, ".gnupg")
# backups are written only under this suffix (the AppArmor profile allows no other new file name)
BACKUP_SUFFIX = ".gajim-key.asc"
# a clock before this is wrong (Prestium 2.1 was built after it)
SANE_TIME = 1735689600  # 2025-01-01 00:00 UTC
# a new passphrase (a backup's, a new key's) is at least this long; one to unlock is only checked for shape
MIN_NEW_PASSPHRASE = 10
MAX_PASSPHRASE = 1024

READY = "Ready"
NO_KEY = "No key"
MULTIPLE = "Multiple secret keys"
MISSING_UID = "Missing xmpp: user ID"
EXPIRED = "Expired"
REVOKED = "Revoked"
FUTURE = "Key created in the future (clock wrong)"
NO_TRUST = "No ownertrust (validity unknown)"
NO_SECRET = "Secret key not on this computer"
NO_ENCRYPT = "Can't encrypt or sign"

JID_RE = re.compile(r"[^@/\s\x00-\x1f\\]{1,1023}@[^@/\s\x00-\x1f\\]{1,1023}")


class KeyError_(Exception):
    """A gpg or file operation failed; str() is a message for the user."""


def valid_jid(jid):
    """A bare JID (local@domain) that is also a safe single directory name."""
    if not jid or not JID_RE.fullmatch(jid):
        return False
    return not (jid.startswith(".") or ".." in jid)


def homedir(jid):
    if not valid_jid(jid):
        raise KeyError_("%r is not an XMPP address of the form name@server" % jid)
    return os.path.join(OPENPGP, jid)


# ------------------------------------------------------------------------------------------ accounts
def gajim_accounts(settings=None, openpgp=None):
    """[(jid, label)] from Gajim's settings (read-only: the file is read into memory, so sqlite never
    locks it or writes a journal next to it), then every keyring folder Gajim has made."""
    settings = settings or SETTINGS
    openpgp = openpgp or OPENPGP
    out, seen = [], set()
    try:
        with open(settings, "rb") as f:
            data = f.read()
        con = sqlite3.connect(":memory:")
        try:
            con.deserialize(data)
            rows = con.execute("select account, settings from account_settings").fetchall()
        finally:
            con.close()
    except (OSError, sqlite3.Error, AttributeError):
        rows = []
    for account, blob in rows:
        try:
            s = json.loads(blob).get("account", {})
        except (ValueError, AttributeError):
            continue
        jid = s.get("address") or ("%s@%s" % (s.get("name", ""), s.get("hostname", "")))
        jid = jid.strip()
        if valid_jid(jid) and jid not in seen:
            seen.add(jid)
            out.append((jid, s.get("account_label") or account))
    try:
        dirs = sorted(os.listdir(openpgp))
    except OSError:
        dirs = []
    for d in dirs:
        if valid_jid(d) and d not in seen and os.path.isdir(os.path.join(openpgp, d)):
            seen.add(d)
            out.append((d, d))
    return out


def gajim_running(proc="/proc"):
    """Is Gajim running for this user? (python3 /usr/bin/gajim, or a gajim executable)"""
    me = os.getpid()
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return False
    for p in pids:
        if int(p) == me:
            continue
        try:
            with open(os.path.join(proc, p, "cmdline"), "rb") as f:
                argv = f.read().split(b"\0")[:3]
        except OSError:
            continue
        names = [os.path.basename(a) for a in argv if a]
        if not names:
            continue
        if names[0] == b"gajim" or (names[0].startswith(b"python3") and b"gajim" in names[1:]):
            return True
    return False


# ------------------------------------------------------------------------------------------------ gpg
def _env():
    env = dict(os.environ)
    env.pop("GNUPGHOME", None)
    env["LC_MESSAGES"] = "C"
    return env


def passphrase_problem(pp, new=False):
    """Why pp can't be used as a passphrase (None if it can). new: a passphrase being set (backup, new key),
    which must be at least MIN_NEW_PASSPHRASE characters."""
    if not isinstance(pp, str) or not pp:
        return "No passphrase was entered."
    if any(c in pp for c in "\n\r\0"):
        return "The passphrase can't contain a line break."
    if len(pp.encode("utf-8")) > MAX_PASSPHRASE:
        return "The passphrase is too long (at most %d bytes)." % MAX_PASSPHRASE
    if new and len(pp) < MIN_NEW_PASSPHRASE:
        return "The passphrase must be at least %d characters long." % MIN_NEW_PASSPHRASE
    return None


def new_passphrase_problem(pp, again):
    """For a passphrase being chosen, typed twice: why it can't be used, or None."""
    return passphrase_problem(pp, new=True) or (None if pp == again else "The two passphrases differ.")


def _need(pp, new=False):
    why = passphrase_problem(pp, new)
    if why:
        raise KeyError_(why)
    return pp


def gpg(home, *args, data=None, check=True, timeout=600, passphrase=None):
    """Run gpg on one home directory; returns (stdout bytes, stderr text). passphrase: given to gpg on a
    pipe (loopback); without it gpg-agent may not prompt at all (--pinentry-mode error)."""
    cmd = [GPG, "--homedir", home, "--batch", "--no-greeting", "--no-permission-warning"]
    fds = ()
    if passphrase is not None:
        _need(passphrase)
        r, w = os.pipe()
        try:
            os.write(w, passphrase.encode("utf-8") + b"\n")     # < PIPE_BUF: never blocks
        finally:
            os.close(w)
        cmd += ["--pinentry-mode", "loopback", "--passphrase-fd", str(r)]
        fds = (r,)
    else:
        cmd += ["--pinentry-mode", "error"]
    try:
        p = subprocess.run(cmd + list(args), input=data, capture_output=True, env=_env(), timeout=timeout,
                           pass_fds=fds)
    except subprocess.TimeoutExpired:
        raise KeyError_("GnuPG did not finish in time")
    except OSError as e:
        raise KeyError_("could not run GnuPG: %s" % e)
    finally:
        for fd in fds:
            os.close(fd)
    err = p.stderr.decode("utf-8", "replace")
    if check and p.returncode != 0:
        raise KeyError_(_gpg_reason(err) or "GnuPG failed (exit %d)" % p.returncode)
    return p.stdout, err


def _gpg_reason(err):
    lines = [l.strip() for l in err.splitlines() if l.strip() and "WARNING: unsafe permissions" not in l
             and not l.startswith("[GNUPG:]")]
    for l in lines:
        if "No pinentry" in l:
            return "GnuPG needs a passphrase for this and none was given."
    for l in lines:
        if "Operation cancelled" in l or "canceled" in l.lower():
            return "Cancelled at the passphrase prompt."
        if "Bad passphrase" in l:
            return "Wrong passphrase."
        if "Bad session key" in l:
            return "Wrong passphrase (or the file is damaged)."
    return lines[-1].replace("gpg: ", "") if lines else ""


def kill_agent(home):
    """Stop the gpg-agent of one home directory (Gajim starts a fresh one), quietly."""
    try:
        subprocess.run([GPGCONF, "--homedir", home, "--kill", "all"], capture_output=True, env=_env(), timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pass


# --------------------------------------------------------------------------------------------- parsing
class Uid:
    def __init__(self, f):
        self.validity = f[1]
        self.created = int(f[5]) if f[5].isdigit() else 0
        self.text = _unescape(f[9])

    @property
    def revoked(self):
        return self.validity == "r"


class Key:
    def __init__(self):
        self.fpr = ""
        self.grip = ""
        self.validity = ""
        self.ownertrust = ""
        self.created = 0
        self.expires = 0
        self.caps = ""
        self.secret = ""        # "+": secret here; "#": a stub (card/offline); "": public only
        self.uids = []
        self.subkeys = []       # [(fpr, grip, validity, caps, secret)]

    def all_grips(self):
        return [g for g in [self.grip] + [s[1] for s in self.subkeys] if g]


def _unescape(s):
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), s)


def parse_colons(text):
    keys, cur, last = [], None, None
    for line in text.splitlines():
        f = line.split(":")
        f += [""] * max(0, 21 - len(f))
        t = f[0]
        if t in ("pub", "sec"):
            cur = Key(); keys.append(cur); last = "pri"
            cur.validity, cur.ownertrust = f[1], f[8]
            cur.created = int(f[5]) if f[5].isdigit() else 0
            cur.expires = int(f[6]) if f[6].isdigit() else 0
            cur.caps = f[11]
            # "+" (or empty): the secret key is here; "#" or a card serial number: it is not
            cur.secret = ("+" if f[14] in ("", "+") else "#") if t == "sec" else ""
        elif t in ("sub", "ssb") and cur is not None:
            sec = ("+" if f[14] in ("", "+") else "#") if t == "ssb" else ""
            cur.subkeys.append(["", "", f[1], f[11], sec]); last = "sub"
        elif t == "fpr" and cur is not None:
            if last == "pri" and not cur.fpr:
                cur.fpr = f[9]
            elif last == "sub" and cur.subkeys:
                cur.subkeys[-1][0] = f[9]
        elif t == "grp" and cur is not None:
            if last == "pri" and not cur.grip:
                cur.grip = f[9]
            elif last == "sub" and cur.subkeys:
                cur.subkeys[-1][1] = f[9]
        elif t == "uid" and cur is not None:
            cur.uids.append(Uid(f)); last = "uid"
    return keys


LIST = ("--with-colons", "--fixed-list-mode", "--with-fingerprint", "--with-keygrip")


def list_keys(home, secret=True):
    if not os.path.isdir(home):
        return []
    out, _ = gpg(home, *LIST, "--list-secret-keys" if secret else "--list-keys", check=False)
    keys = parse_colons(out.decode("utf-8", "replace"))
    if secret:
        # validity and ownertrust as the public listing reports them (trust database checked)
        pub = {k.fpr: k for k in list_keys(home, secret=False)}
        for k in keys:
            p = pub.get(k.fpr)
            if p:
                k.validity, k.ownertrust = p.validity, p.ownertrust
                k.uids = p.uids
    return keys


# ----------------------------------------------------------------------------------------- the checks
def xmpp_uids(key):
    return [u for u in key.uids if u.text.startswith("xmpp:")]


def gajim_uid(key):
    """The user ID Gajim's plugin takes (the first that starts with xmpp:, revoked or not)."""
    x = xmpp_uids(key)
    return x[0].text if x else None


def key_status(key, jid, now=None):
    now = time.time() if now is None else now
    if key.validity == "r":
        return REVOKED
    if key.validity == "e" or (key.expires and key.expires <= now):
        return EXPIRED
    if key.created > now + 60:
        return FUTURE
    if key.secret == "#":
        return NO_SECRET
    if gajim_uid(key) != "xmpp:" + jid or any(u.revoked for u in key.uids if u.text == "xmpp:" + jid):
        return MISSING_UID
    if "E" not in key.caps or "S" not in key.caps:
        return NO_ENCRYPT
    if key.ownertrust != "u":
        return NO_TRUST
    return READY


def account_status(keys, jid, now=None):
    if not keys:
        return NO_KEY
    if len(keys) > 1:
        return MULTIPLE
    return key_status(keys[0], jid, now)


def checks(jid, home=None, now=None, gajim_is_running=None):
    """[(result, title, detail)]; result is "pass", "fail", "warn" or "info"."""
    now = time.time() if now is None else now
    home = home or homedir(jid)
    res = []
    add = lambda r, t, d="": res.append((r, t, d))
    if gajim_is_running is None:
        gajim_is_running = gajim_running()

    if now < SANE_TIME:
        add("fail", "System clock", "The clock says %s, which is too early. Set the correct time (System menu, "
            "or Tor's time sync) before making or checking keys." % _date(now))
    else:
        add("pass", "System clock", "The clock says %s (UTC)." % _date(now))

    if not os.path.isdir(home):
        add("fail", "Keyring folder", "%s does not exist. Generate a key or import one; Gajim also creates it "
            "when the account connects." % home)
        add("info", "Published to the server", PUBLISH_NOTE)
        return res
    st = os.stat(home)
    mode = stat.S_IMODE(st.st_mode)
    if st.st_uid != os.getuid():
        add("fail", "Keyring folder permissions", "%s belongs to another user (uid %d)." % (home, st.st_uid))
    elif mode & 0o077:
        add("fail", "Keyring folder permissions", "%s is mode %o; GnuPG wants 700 (only you). Fix: "
            "chmod 700 '%s'" % (home, mode, home))
    else:
        add("pass", "Keyring folder permissions", "%s is mode 700." % home)

    try:
        keys = list_keys(home)
    except KeyError_ as e:
        add("fail", "Read the keyring", str(e))
        return res
    if not keys:
        add("fail", "Secret key", "There is no secret key for %s. Press Generate key… or import one." % jid)
        add("info", "Published to the server", PUBLISH_NOTE)
        res.extend(contact_checks(jid, home))
        return res
    if len(keys) > 1:
        add("fail", "Exactly one secret key", "There are %d secret keys. Gajim uses only the first one it lists "
            "(%s). Back up and delete the ones you don't want." % (len(keys), fmt_fpr(keys[0].fpr)))
    else:
        add("pass", "Exactly one secret key", fmt_fpr(keys[0].fpr))
    k = keys[0]
    tag = (" (%s)" % short_fpr(k.fpr)) if len(keys) > 1 else ""

    if k.validity == "r":
        add("fail", "Not revoked" + tag, "This key is revoked and can't be used. Generate or import another key.")
    else:
        add("pass", "Not revoked" + tag)
    if k.validity == "e" or (k.expires and k.expires <= now):
        add("fail", "Not expired" + tag, "It expired on %s. Generate a new key, or extend it with "
            "gpg --homedir '%s' --quick-set-expire %s 2y" % (_date(k.expires), home, k.fpr))
    elif k.expires and k.expires - now < 30 * 86400:
        add("warn", "Not expired" + tag, "It expires on %s, in less than 30 days." % _date(k.expires))
    else:
        add("pass", "Not expired" + tag, "Expires %s." % (_date(k.expires) if k.expires else "never"))
    if k.created > now + 60:
        add("fail", "Created in the past" + tag, "The key was made on %s, after the current time (%s). GnuPG "
            "treats it as not valid yet. The clock was ahead when it was made, or is behind now: set the "
            "correct time, or make a new key with the clock right." % (_date(k.created), _date(now)))
    else:
        add("pass", "Created in the past" + tag, "Created %s." % _date(k.created))
    if k.secret == "#":
        add("fail", "Secret key on this computer" + tag, "Only a stub is here (the key is on a smartcard or "
            "was exported without its secret part). Gajim needs the secret key in its own keyring.")
    else:
        add("pass", "Secret key on this computer" + tag)

    want = "xmpp:" + jid
    first = gajim_uid(k)
    good = [u for u in k.uids if u.text == want and not u.revoked]
    if not good:
        add("fail", "User ID %s" % want + tag, "The key has no user ID %s. Gajim's plugin only accepts a key "
            "whose user ID is exactly that; it ignores keys with no xmpp: user ID and tries to delete them. Press "
            "Add user ID… and add %s." % (want, want))
    elif first != want:
        add("fail", "User ID %s" % want + tag, "Gajim reads the first xmpp: user ID, which is %s. Make %s the "
            "primary user ID, or revoke the other one." % (first, want))
    else:
        add("pass", "User ID %s" % want + tag)
    bad = [u.text for u in k.uids if u.text.startswith("xmpp") and not re.match(r"^xmpp:[^\s<>]+@[^\s<>]+$", u.text)]
    if bad:
        add("warn", "User ID format" + tag, "These look like XMPP user IDs but are not of the form "
            "xmpp:name@server: %s" % ", ".join(bad))

    if "E" in k.caps and "S" in k.caps:
        add("pass", "Can encrypt and sign" + tag)
    else:
        add("fail", "Can encrypt and sign" + tag, "The key has no usable %s key (capabilities %r). Make a new "
            "key with Generate key…" % ("encryption" if "E" not in k.caps else "signing", k.caps))

    if k.ownertrust == "u" and k.validity == "u":
        add("pass", "Ownertrust and validity" + tag, "Ultimate (it is your own key).")
    else:
        add("warn", "Ownertrust and validity" + tag, "GnuPG does not mark this as your own key (ownertrust %r, "
            "validity %r). Gajim itself encrypts regardless, but GnuPG may warn or refuse. Press Mark as my "
            "key on the key card." % (k.ownertrust or "-", k.validity or "-"))

    if gajim_is_running:
        add("info", "Gajim is running", "Gajim reads its keyring when an account connects. After a change "
            "here, quit Gajim and start it again.")
    add("info", "Published to the server", PUBLISH_NOTE)
    res.extend(contact_checks(jid, home))
    return res


PUBLISH_NOTE = ("Not checked: this tool has no network access. Gajim publishes your public key when the account "
                "connects. To see it, open Gajim's XML console (Ctrl+Shift+X) and look for a publish to "
                "urn:xmpp:openpgp:0:public-keys, or ask a contact whether your key shows up for them.")


def report(jid, home=None, now=None):
    """The --check report: (text, ok)."""
    home = home or homedir(jid)
    try:
        keys = list_keys(home)
    except KeyError_:
        keys = []
    lines = ["Gajim OpenPGP key check for %s" % jid, "Keyring: %s" % home,
             "Status: %s" % account_status(keys, jid, now)]
    for k in keys:
        lines.append("Key %s" % fmt_fpr(k.fpr))
        lines.append("  created %s, expires %s" % (_date(k.created), _date(k.expires) if k.expires else "never"))
        for u in k.uids:
            lines.append("  user ID %s%s" % (u.text, " (revoked)" if u.revoked else ""))
    lines.append("OMEMO: %s" % omemo_status(jid)[1])
    ok = True
    for r, t, d in checks(jid, home, now):
        ok = ok and r != "fail"
        lines.append("%-4s %s%s" % (r.upper(), t, (": " + d) if d else ""))
    return "\n".join(lines), ok


def fmt_fpr(f):
    return " ".join(f[i:i + 4] for i in range(0, len(f), 4))


def short_fpr(f):
    return f[-16:]


def _date(t):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(t)) if t else "-"


# ------------------------------------------------------------------------------------------ changes
def ensure_home(jid):
    home = homedir(jid)
    os.makedirs(OPENPGP, mode=0o700, exist_ok=True)     # ~/.local/share/gajim/openpgp (Gajim never ran)
    if not os.path.isdir(home):
        os.mkdir(home, 0o700)
    os.chmod(home, 0o700)
    return home


def set_ultimate(home, fpr):
    gpg(home, "--import-ownertrust", data=("%s:6:\n" % fpr).encode())


def generate(jid, passphrase=None, home=None):
    """A new key as Gajim's plugin makes it: user ID xmpp:<jid>, GnuPG's default algorithm (ed25519
    signing + cv25519 encryption), no expiry. passphrase: a new passphrase for the key (at least
    MIN_NEW_PASSPHRASE characters); None: no passphrase (as Gajim's plugin does)."""
    home = home or ensure_home(jid)
    uid = "xmpp:" + jid
    before = {k.fpr for k in list_keys(home)}
    # --yes: a second key with the same user ID (the window warns before that)
    args = ["--yes", "--quick-generate-key", uid, "default", "default", "never"]
    if passphrase is None or passphrase is False:
        args = ["--pinentry-mode", "loopback", "--passphrase", ""] + args     # no passphrase: nothing secret
        gpg(home, *args)
    else:
        gpg(home, *args, passphrase=_need(passphrase, new=True))
    new = [k for k in list_keys(home) if k.fpr not in before]
    if not new:
        raise KeyError_("GnuPG made no key")
    set_ultimate(home, new[0].fpr)
    return new[0].fpr


# the next three sign with the key: passphrase is the key's own (None for a key without one)
def add_uid(home, fpr, uid, passphrase=None):
    if not uid or "\n" in uid or len(uid) > 512:
        raise KeyError_("not a valid user ID")
    gpg(home, "--quick-add-uid", fpr, uid, passphrase=passphrase)


def revoke_uid(home, fpr, uid, passphrase=None):
    gpg(home, "--quick-revoke-uid", fpr, uid, passphrase=passphrase)


def primary_uid(home, fpr, uid, passphrase=None):
    gpg(home, "--quick-set-primary-uid", fpr, uid, passphrase=passphrase)


def delete_key(home, fpr):
    if not re.fullmatch(r"[0-9A-F]{40}|[0-9A-F]{64}", fpr or ""):
        raise KeyError_("not a full fingerprint")
    gpg(home, "--yes", "--delete-secret-and-public-key", fpr)


def key_protected(home, key):
    """True if the primary secret key file has a passphrase, False if not, None if unknown."""
    try:
        with open(os.path.join(home, "private-keys-v1.d", key.grip + ".key"), "rb") as f:
            data = f.read()
    except OSError:
        return None
    if b"protected-private-key" in data:
        return True
    if b"private-key" in data:
        return False
    return None


def backup(jid, fpr, dest, home=None, passphrase=None):
    """Write the account's key (armored, secret and public) to dest, a new file named *.gajim-key.asc.
    A key with a passphrase is exported as it is (still protected by it): passphrase is the key's own,
    which gpg needs to export it. A key without one (Gajim's own keys) is encrypted with passphrase, a new
    one (at least MIN_NEW_PASSPHRASE characters), so the file is never an unprotected secret key.
    Returns True if it was wrapped that way (backup_wraps() tells beforehand)."""
    home = home or homedir(jid)
    if not dest.endswith(BACKUP_SUFFIX):
        raise KeyError_("the backup file name must end in %s" % BACKUP_SUFFIX)
    key = [k for k in list_keys(home) if k.fpr == fpr]
    if not key:
        raise KeyError_("no such key")
    wrapped = key_protected(home, key[0]) is not True
    _need(passphrase, new=wrapped)
    if os.path.exists(dest):
        raise KeyError_("%s already exists" % dest)
    out, _ = gpg(home, "--armor", "--export-options", "backup", "--export-secret-keys", fpr,
                 passphrase=None if wrapped else passphrase)
    if not out.strip():
        raise KeyError_("GnuPG exported nothing")
    if wrapped:
        out, _ = gpg(home, "--armor", "--symmetric", "--cipher-algo", "AES256", "--s2k-digest-algo", "SHA512",
                     "--s2k-count", "65011712", "--output", "-", data=out, passphrase=passphrase)
    try:
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise KeyError_("%s already exists" % dest)
    except OSError as e:
        raise KeyError_("can't write %s: %s" % (dest, e.strerror))
    with os.fdopen(fd, "wb") as f:
        f.write(out)
    return wrapped


def backup_wraps(jid, fpr, home=None):
    """True if backup() encrypts the key with a new passphrase (a key without one), False if it exports
    it as it is (and needs the key's passphrase)."""
    home = home or homedir(jid)
    key = [k for k in list_keys(home) if k.fpr == fpr]
    return not key or key_protected(home, key[0]) is not True


def _read_key_file(path):
    try:
        with open(path, "rb") as f:
            return f.read(4 * 1024 * 1024)
    except OSError as e:
        raise KeyError_("can't read %s: %s" % (path, e.strerror or e))


def file_encrypted(path):
    """True if a key file is a backup encrypted with a passphrase (import_file then needs it)."""
    return b"-----BEGIN PGP MESSAGE-----" in _read_key_file(path)


def import_file(jid, path, home=None, passphrase=None):
    """Import a key file into the account's keyring: a backup made here (decrypted first with
    passphrase, see file_encrypted()) or any armored or binary key. Returns the fingerprints with a
    secret key."""
    home = home or ensure_home(jid)
    data = _read_key_file(path)
    if b"-----BEGIN PGP MESSAGE-----" in data:
        data, _ = gpg(home, "--decrypt", data=data, passphrase=_need(passphrase))
    before = {k.fpr for k in list_keys(home)}
    gpg(home, "--import", data=data)
    new = [k.fpr for k in list_keys(home) if k.fpr not in before]
    for f in new:
        set_ultimate(home, f)
    return new


# --------------------------------------------------------------------------- Kleopatra's keyring (~/.gnupg)
class SourceCopy:
    """A private, temporary copy of ~/.gnupg's public keyring for gpg to read (never ~/.gnupg itself)."""
    def __init__(self, src=None):
        self.src = src or GNUPG
        self.tmp = None

    def __enter__(self):
        self.tmp = tempfile.mkdtemp(prefix="prestium-keys-", dir="/tmp")
        kbx = os.path.join(self.src, "pubring.kbx")
        db = os.path.join(self.src, "public-keys.d", "pubring.db")
        if _uses_keyboxd(self.src) and os.path.isfile(db):
            os.mkdir(os.path.join(self.tmp, "public-keys.d"), 0o700)
            for n in ("pubring.db", "pubring.db-wal"):
                p = os.path.join(self.src, "public-keys.d", n)
                if os.path.isfile(p):
                    _copy(p, os.path.join(self.tmp, "public-keys.d", n))
            with open(os.path.join(self.tmp, "common.conf"), "w") as f:
                f.write("use-keyboxd\n")
        elif os.path.isfile(kbx):
            _copy(kbx, os.path.join(self.tmp, "pubring.kbx"))
        elif os.path.isfile(os.path.join(self.src, "pubring.gpg")):
            _copy(os.path.join(self.src, "pubring.gpg"), os.path.join(self.tmp, "pubring.gpg"))
        return self

    def __exit__(self, *a):
        if self.tmp:
            kill_agent(self.tmp)
            shutil.rmtree(self.tmp, ignore_errors=True)

    def gpg(self, *args, **kw):
        return gpg(self.tmp, "--trust-model", "always", "--no-auto-check-trustdb", *args, **kw)


def _uses_keyboxd(src):
    try:
        with open(os.path.join(src, "common.conf")) as f:
            return any(l.split("#")[0].strip() == "use-keyboxd" for l in f)
    except OSError:
        return False


def _copy(a, b):
    with open(a, "rb") as fa, open(b, "xb") as fb:
        shutil.copyfileobj(fa, fb)
    os.chmod(b, 0o600)


def source_keys(src=None):
    """The keys in ~/.gnupg that have their secret key there: [Key] (secret="+" or "#" for a stub)."""
    src = src or GNUPG
    if not os.path.isdir(src):
        return []
    with SourceCopy(src) as c:
        out, _ = c.gpg(*LIST, "--list-keys", check=False)
    keys = parse_colons(out.decode("utf-8", "replace"))
    have = []
    for k in keys:
        f = os.path.join(src, "private-keys-v1.d", k.grip + ".key")
        if not os.path.isfile(f):
            continue
        k.secret = "#" if _is_stub(f) else "+"
        for s in k.subkeys:
            sf = os.path.join(src, "private-keys-v1.d", s[1] + ".key")
            s[4] = ("#" if _is_stub(sf) else "+") if os.path.isfile(sf) else ""
        have.append(k)
    return have


def _is_stub(path):
    try:
        with open(path, "rb") as f:
            return b"shadowed-private-key" in f.read()
    except OSError:
        return True


def import_from_source(jid, fpr, src=None, add_xmpp_uid=True, home=None, passphrase=None):
    """Copy one key from ~/.gnupg into the account's keyring: the public key through a temporary copy,
    the secret key files byte for byte (they keep their passphrase; no prompt). ~/.gnupg is only read.
    With add_xmpp_uid, adds xmpp:<jid> to the copy if missing (signed with the key: passphrase is the
    key's own, None for a key without one).
    Returns a list of notes for the user."""
    src = src or GNUPG
    home = home or ensure_home(jid)
    notes = []
    key = [k for k in source_keys(src) if k.fpr == fpr]
    if not key:
        raise KeyError_("that key has no secret key in %s" % src)
    key = key[0]
    if key.secret == "#":
        raise KeyError_("only a stub of that secret key is in %s (smartcard?); it can't be copied" % src)
    with SourceCopy(src) as c:
        pub, _ = c.gpg("--export", fpr)
    if not pub:
        raise KeyError_("GnuPG exported nothing from the copy of %s" % src)
    gpg(home, "--import", data=pub)
    kd = os.path.join(home, "private-keys-v1.d")
    if not os.path.isdir(kd):
        os.mkdir(kd, 0o700)
    copied = 0
    for g in key.all_grips():
        s = os.path.join(src, "private-keys-v1.d", g + ".key")
        d = os.path.join(kd, g + ".key")
        if os.path.isfile(s) and not _is_stub(s) and not os.path.exists(d):
            _copy(s, d)
            copied += 1
    set_ultimate(home, fpr)
    if not any(k.fpr == fpr for k in list_keys(home)):
        raise KeyError_("the secret key did not arrive in Gajim's keyring")
    if "E" not in key.caps:
        notes.append("This key has no encryption subkey; Gajim can't use it to encrypt.")
    want = "xmpp:" + jid
    k2 = [k for k in list_keys(home) if k.fpr == fpr][0]
    if not any(u.text == want and not u.revoked for u in k2.uids):
        if add_xmpp_uid:
            add_uid(home, fpr, want, passphrase=passphrase)
            notes.append("Added the user ID %s to Gajim's copy (your key in Kleopatra is unchanged)." % want)
        else:
            notes.append("The key has no user ID %s; Gajim will ignore it, and try to delete it, unless you add it." % want)
    k2 = [k for k in list_keys(home) if k.fpr == fpr][0]
    if any(u.text == want and not u.revoked for u in k2.uids) and gajim_uid(k2) != want:
        primary_uid(home, fpr, want, passphrase=passphrase)
        notes.append("Made %s the primary user ID in Gajim's copy." % want)
    return notes


def tree_digest(path):
    """{relative path: (mode, size, mtime_ns, sha256)} of a directory (tests: the source stays unchanged)."""
    import hashlib
    out = {}
    for dp, dn, fn in os.walk(path):
        for n in dn + fn:
            p = os.path.join(dp, n)
            st = os.lstat(p)
            h = ""
            if stat.S_ISREG(st.st_mode):
                with open(p, "rb") as f:
                    h = hashlib.sha256(f.read()).hexdigest()
            out[os.path.relpath(p, path)] = (st.st_mode, st.st_size, st.st_mtime_ns, h)
    return out


# ------------------------------------------------------------------------------------ contacts' keys
# PRE-7. gajim-openpgp keeps its own record of contacts' keys, contacts.db in the account's folder: one
# row per key it has seen in a contact's published key list (XEP-0373), whether that key is still in
# the list (active) and Gajim's trust in it. Gajim encrypts only to a contact's active keys with Blind
# Trust or Verified; with none it refuses to send: "Not Trusted: There was no trusted and active key
# found" (pgpplugin.py _before_sendmessage). The first key Gajim sees for a contact gets Blind Trust
# by itself. A key that comes after another one (the contact made or imported a new key, e.g. here)
# gets Not Decided, and stays unusable until it is marked Verified: in Gajim (the shield button next to
# the message box, then the key's icon) or here with Trust…. The plugin has no setting for this.
TRUST_NAMES = {0: "Not Trusted", 1: "Not Decided", 2: "Blind Trust", 3: "Verified"}
TRUST_VERIFIED = 3
TRUST_USABLE = (2, 3)
FPR_RE = re.compile(r"[0-9A-F]{40}|[0-9A-F]{64}")


class ContactKey:
    def __init__(self, jid, fpr, active, trust, timestamp, in_keyring):
        self.jid, self.fpr, self.active, self.trust = jid, fpr, bool(active), trust
        self.timestamp, self.in_keyring = timestamp, in_keyring

    @property
    def usable(self):
        """What Gajim encrypts to (key_store.py get_keys)."""
        return self.active and self.trust in TRUST_USABLE

    @property
    def trust_name(self):
        return TRUST_NAMES.get(self.trust, "unknown (%r)" % (self.trust,))


def contacts_db(home):
    return os.path.join(home, "contacts.db")


def contact_keys(jid, home=None):
    """[ContactKey] from the plugin's contacts.db, sorted by contact. The file is read into memory (as
    settings.sqlite), so this works while Gajim runs and never locks it or leaves a journal."""
    home = home or homedir(jid)
    try:
        with open(contacts_db(home), "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return []
    except OSError as e:
        raise KeyError_("Gajim's record of contacts' keys can't be read: %s" % e)
    if not data:
        return []
    con = sqlite3.connect(":memory:")
    try:
        con.deserialize(data)
        rows = con.execute("SELECT jid, fingerprint, active, trust, timestamp FROM contacts").fetchall()
    except (sqlite3.Error, AttributeError) as e:
        raise KeyError_("Gajim's record of contacts' keys can't be read: %s" % e)
    finally:
        con.close()
    try:
        pub = {k.fpr for k in list_keys(home, secret=False)}
    except KeyError_:
        pub = set()
    out = [ContactKey(str(j), str(f), a, t, ts or 0, f in pub) for j, f, a, t, ts in rows
           if j and f and str(j) != jid]
    out.sort(key=lambda k: (k.jid.lower(), not k.active, -(k.timestamp or 0)))
    return out


def set_contact_trust(jid, contact, fpr, trust=TRUST_VERIFIED, home=None, gajim_is_running=None):
    """Mark one contact key in the plugin's contacts.db (Verified by default), as Gajim's own key dialog
    does (backend/sql.py set_trust). Only while Gajim is not running: it keeps the record in memory and
    would write its own copy back over the change."""
    home = home or homedir(jid)
    if gajim_is_running is None:
        gajim_is_running = gajim_running()
    if gajim_is_running:
        raise KeyError_("Gajim is running. Quit Gajim first (it keeps its record of contacts' keys in memory "
                        "and would undo the change), or mark the key in Gajim itself.")
    if not valid_jid(contact) or not FPR_RE.fullmatch(fpr or "") or trust not in TRUST_NAMES:
        raise KeyError_("not a contact key")
    path = contacts_db(home)
    if not os.path.isfile(path):
        raise KeyError_("Gajim has no record of contacts' keys for %s yet" % jid)
    uri = "file:%s?mode=rw" % path.replace("%", "%25").replace("?", "%3f").replace("#", "%23")
    con = sqlite3.connect(uri, uri=True, timeout=5)     # mode=rw: never creates the file
    try:
        n = con.execute("UPDATE contacts SET trust = ? WHERE jid = ? AND fingerprint = ?",
                        (trust, contact, fpr)).rowcount
        if n != 1:
            con.rollback()
            raise KeyError_("Gajim has no key %s for %s" % (short_fpr(fpr), contact))
        con.commit()
    except sqlite3.Error as e:
        raise KeyError_("Gajim's record of contacts' keys was not changed: %s" % e)
    finally:
        con.close()


NO_CONTACT_KEYS = ("Gajim has not received any contact's key for this account yet. It asks for a contact's "
                   "key when you pick OpenPGP in a chat with them; that works only if they have set up "
                   "OpenPGP (XEP-0373, e.g. Gajim's OpenPGP plugin) and you share presence (each is in the "
                   "other's contact list). Then wait a moment (I2P is slow) and send again.")


def contact_checks(jid, home=None):
    """[(result, title, detail)] for the contacts' keys: why Gajim would say "Not Trusted"."""
    try:
        keys = contact_keys(jid, home)
    except KeyError_ as e:
        return [("warn", "Contacts' keys", str(e))]
    if not keys:
        return [("info", "Contacts' keys", NO_CONTACT_KEYS)]
    res = []
    for c in sorted({k.jid for k in keys}):
        ks = [k for k in keys if k.jid == c]
        if any(k.usable for k in ks):
            res.append(("pass", "Contact %s" % c, "Gajim can encrypt to %s (%s)." % (
                ", ".join(short_fpr(k.fpr) for k in ks if k.usable),
                ", ".join(k.trust_name for k in ks if k.usable))))
            continue
        act = [k for k in ks if k.active]
        if act:
            res.append(("warn", "Contact %s" % c, "Gajim will say \"Not Trusted\": the key they publish now (%s) "
                        "is %s. Compare its fingerprint with your contact, then mark it Verified: in Gajim with "
                        "the shield button next to the message box, or here with Trust… (Gajim closed)." % (
                            ", ".join(fmt_fpr(k.fpr) for k in act), " / ".join(sorted({k.trust_name for k in act})))))
        else:
            res.append(("warn", "Contact %s" % c, "Gajim will say \"Not Trusted\": the keys it knows for this "
                        "contact are no longer published by them. They need to set up OpenPGP in their client again; "
                        "Gajim then receives the new key."))
    return res


# ------------------------------------------------------------------------------------------- OMEMO
# PRE-11. Gajim 2.1 (Debian 13) has OMEMO built in (no plugin) and keeps all of it for an account in one
# sqlite file, ~/.local/share/gajim/omemo_<bare JID>.db (gajim/common/modules/omemo.py: MY_DATA /
# f'omemo_{own_jid}.db'; schema in gajim/common/storage/omemo.py, user_version 12): the table "secret"
# (this device's ID and its identity key pair, i.e. the fingerprint contacts trust), "prekeys" and
# "signed_prekeys" (what the server's bundle offers), "sessions" (the Double Ratchet state with each
# contact device) and "identities" (contacts' identity keys and the trust given to each). Without
# persistence the file is gone at shutdown, and the next boot makes a new device ID and key, which every
# contact then has to trust again.
#
# A backup is that file, whole, inside the same protection as an unprotected OpenPGP key backup: gpg
# --symmetric with AES-256, with a passphrase the window (or the terminal) asks for and hands to gpg on
# a pipe (2.1.2; see the top of this file).
# The plaintext is a header line, one line of JSON (account, device ID, fingerprint, date) and the
# sqlite file. A restore checks that gpg really decrypted something (DECRYPTION_OKAY), that the file is
# for the chosen account, and that it is an intact Gajim OMEMO database of the version Gajim 2.1 uses
# (sqlite integrity_check, the expected tables and columns, no triggers or views, one identity of the
# right shape); only then, with Gajim not running, the current file is kept as
# omemo_<JID>.db.before-import-<UTC time> and the restored one is put in its place, mode 600.
OMEMO_SUFFIX = ".gajim-omemo.asc"
OMEMO_DB_VERSION = 12
OMEMO_MAGIC = b"PRESTIUM-GAJIM-OMEMO-BACKUP 1\n"
OMEMO_MAX = 64 * 1024 * 1024
OMEMO_TABLES = {
    "secret": {"device_id", "public_key", "private_key"},
    "identities": {"_id", "recipient_id", "registration_id", "public_key", "timestamp", "trust", "shown"},
    "prekeys": {"_id", "prekey_id", "sent_to_server", "record"},
    "signed_prekeys": {"_id", "prekey_id", "timestamp", "record"},
    "sessions": {"_id", "recipient_id", "device_id", "record", "timestamp", "active"},
}
OMEMO_TRUST = {0: "Untrusted", 1: "Verified", 2: "Undecided", 3: "Blind Trust"}  # omemo_dr OMEMOTrust
OMEMO_NOTE = ("OMEMO keeps one device ID and identity key per account in Gajim's omemo_<address>.db. "
              "Without persistence it is lost at shutdown and Gajim makes a new device, which every "
              "contact has to trust again. Back it up after quitting Gajim, and restore it on the next "
              "boot before Gajim connects the account.")


def omemo_db(jid):
    if not valid_jid(jid):
        raise KeyError_("%r is not an XMPP address of the form name@server" % jid)
    return os.path.join(DATA, "omemo_%s.db" % jid.lower())


def omemo_fmt_fpr(fpr):
    return " ".join(fpr[i:i + 8] for i in range(0, len(fpr), 8)).upper()


class OmemoInfo:
    def __init__(self, device_id, fingerprint, sessions, contacts, trust, prekeys):
        self.device_id, self.fingerprint, self.sessions = device_id, fingerprint, sessions
        self.contacts, self.trust, self.prekeys = contacts, trust, prekeys

    def summary(self):
        t = ", ".join("%d %s" % (n, OMEMO_TRUST.get(k, "trust %r" % (k,))) for k, n in sorted(self.trust.items()))
        return ("device ID %d, fingerprint %s; %d session%s, %d contact key%s%s, %d prekeys" % (
            self.device_id, omemo_fmt_fpr(self.fingerprint), self.sessions, "" if self.sessions == 1 else "s",
            self.contacts, "" if self.contacts == 1 else "s", (" (%s)" % t) if t else "", self.prekeys))


def omemo_inspect(data):
    """OmemoInfo for the bytes of an omemo_*.db, or KeyError_ saying why it is not one Gajim 2.1 can use.
    Everything happens on an in-memory copy (sqlite never opens a file)."""
    if not data or len(data) > OMEMO_MAX or not data.startswith(b"SQLite format 3\x00"):
        raise KeyError_("not a Gajim OMEMO database (not an sqlite file)")
    con = sqlite3.connect(":memory:")
    try:
        try:
            con.deserialize(data)
            ok = con.execute("PRAGMA integrity_check").fetchall()
            if ok != [("ok",)]:
                raise KeyError_("the OMEMO database is damaged (%s)" % "; ".join(str(r[0]) for r in ok[:3]))
            ver = con.execute("PRAGMA user_version").fetchone()[0]
            if ver != OMEMO_DB_VERSION:
                raise KeyError_("the OMEMO database has version %d; Gajim 2.1 uses %d" % (ver, OMEMO_DB_VERSION))
            objs = con.execute("SELECT type, name FROM sqlite_master").fetchall()
            bad = [n for t, n in objs if t not in ("table", "index")]
            if bad:
                raise KeyError_("the OMEMO database has triggers or views (%s); Gajim makes none" % ", ".join(bad))
            names = {n for t, n in objs if t == "table"}
            for tab, cols in OMEMO_TABLES.items():
                if tab not in names:
                    raise KeyError_("not a Gajim OMEMO database (no table %s)" % tab)
                have = {r[1] for r in con.execute("PRAGMA table_info(%s)" % tab)}
                if not cols <= have:
                    raise KeyError_("not a Gajim OMEMO database (table %s lacks %s)" % (tab, ", ".join(sorted(cols - have))))
            sec = con.execute("SELECT device_id, public_key, private_key FROM secret").fetchall()
            if len(sec) != 1:
                raise KeyError_("the OMEMO database holds %d identities, not one" % len(sec))
            dev, pub, priv = sec[0]
            if not (isinstance(dev, int) and 0 < dev < 2 ** 31 and isinstance(pub, bytes) and len(pub) == 33
                    and pub[:1] == b"\x05" and isinstance(priv, bytes) and len(priv) == 32):
                raise KeyError_("the OMEMO database's identity is not a device ID with a Curve25519 key pair")
            sessions = con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            contacts = con.execute("SELECT COUNT(*) FROM identities").fetchone()[0]
            trust = dict(con.execute("SELECT trust, COUNT(*) FROM identities GROUP BY trust").fetchall())
            prekeys = con.execute("SELECT COUNT(*) FROM prekeys").fetchone()[0]
        except sqlite3.Error as e:
            raise KeyError_("not a Gajim OMEMO database (%s)" % e)
        except AttributeError:
            raise KeyError_("this Python's sqlite can't read a database from memory")
    finally:
        con.close()
    return OmemoInfo(dev, pub[1:].hex(), sessions, contacts, trust, prekeys)


def _omemo_leftovers(path):
    """sqlite files next to the database that would mean Gajim did not close it (WAL or a hot journal)."""
    out = []
    for s in ("-wal", "-journal"):
        try:
            if os.path.getsize(path + s) > 0:
                out.append(os.path.basename(path + s))
        except OSError:
            pass
    return out


def omemo_status(jid):
    """(OmemoInfo or None, text) for the account's current OMEMO database (read into memory; works while
    Gajim runs, but then shows the state of Gajim's last write)."""
    path = omemo_db(jid)
    try:
        with open(path, "rb") as f:
            data = f.read(OMEMO_MAX + 1)
    except FileNotFoundError:
        return None, ("No OMEMO data for %s yet: Gajim makes it when the account first connects (or restore "
                      "a backup before that)." % jid)
    except OSError as e:
        return None, "Gajim's OMEMO database can't be read: %s" % (e.strerror or e)
    try:
        info = omemo_inspect(data)
    except KeyError_ as e:
        return None, "%s: %s" % (os.path.basename(path), e)
    return info, info.summary()


def _symmetric(args, data, passphrase):
    """gpg --symmetric or --decrypt in a private, temporary home (no keys are needed); (stdout, status)."""
    tmp = tempfile.mkdtemp(prefix="prestium-keys-", dir="/tmp")
    try:
        out, err = gpg(tmp, "--status-fd", "2", *args, data=data, timeout=900, passphrase=passphrase)
        return out, err
    finally:
        kill_agent(tmp)
        shutil.rmtree(tmp, ignore_errors=True)


def _write_new(dest, data):
    try:
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise KeyError_("%s already exists" % dest)
    except OSError as e:
        raise KeyError_("can't write %s: %s" % (dest, e.strerror))
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def omemo_backup(jid, dest, gajim_is_running=None, now=None, passphrase=None):
    """Write the account's OMEMO database, encrypted with passphrase (a new one, at least
    MIN_NEW_PASSPHRASE characters; AES-256), to dest,
    a new file named *.gajim-omemo.asc. Only while Gajim is not running (it keeps the session state in
    memory and writes it as messages come and go). Returns the OmemoInfo written."""
    if not dest.endswith(OMEMO_SUFFIX):
        raise KeyError_("the backup file name must end in %s" % OMEMO_SUFFIX)
    if gajim_is_running is None:
        gajim_is_running = gajim_running()
    if gajim_is_running:
        raise KeyError_("Gajim is running. Quit Gajim first (Ctrl+Q): it changes the OMEMO sessions with every "
                        "message, so a backup taken now would be out of date at once.")
    path = omemo_db(jid)
    left = _omemo_leftovers(path)
    if left:
        raise KeyError_("Gajim did not close its OMEMO database cleanly (%s). Start Gajim, then quit it, and "
                        "back up again." % ", ".join(left))
    try:
        with open(path, "rb") as f:
            data = f.read(OMEMO_MAX + 1)
    except FileNotFoundError:
        raise KeyError_("no OMEMO data for %s yet (%s)" % (jid, path))
    except OSError as e:
        raise KeyError_("Gajim's OMEMO database can't be read: %s" % (e.strerror or e))
    info = omemo_inspect(data)
    meta = {"account": jid.lower(), "device_id": info.device_id, "fingerprint": info.fingerprint,
            "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now or time.time())),
            "gajim_db_version": OMEMO_DB_VERSION}
    plain = OMEMO_MAGIC + json.dumps(meta, sort_keys=True).encode() + b"\n" + data
    _need(passphrase, new=True)
    out, _ = _symmetric(["--armor", "--symmetric", "--cipher-algo", "AES256", "--s2k-digest-algo", "SHA512",
                         "--s2k-count", "65011712", "--output", "-"], plain, passphrase)
    if b"-----BEGIN PGP MESSAGE-----" not in out:
        raise KeyError_("GnuPG wrote no encrypted backup")
    _write_new(dest, out)
    return info


class OmemoBackup:
    def __init__(self, meta, info, data):
        self.meta, self.info, self.data = meta, info, data

    @property
    def account(self):
        return str(self.meta.get("account", ""))


def omemo_read_backup(path, passphrase=None):
    """Decrypt and check a *.gajim-omemo.asc backup with its passphrase: an OmemoBackup.
    Nothing is written."""
    try:
        with open(path, "rb") as f:
            enc = f.read(2 * OMEMO_MAX)
    except OSError as e:
        raise KeyError_("can't read %s: %s" % (path, e.strerror or e))
    if b"-----BEGIN PGP MESSAGE-----" not in enc:
        raise KeyError_("%s is not an OMEMO backup made here (no encrypted message in it)" % os.path.basename(path))
    _need(passphrase)
    plain, status = _symmetric(["--decrypt"], enc, passphrase)
    if "[GNUPG:] DECRYPTION_OKAY" not in status:
        raise KeyError_("%s was not decrypted (it is not an encrypted backup)" % os.path.basename(path))
    if not plain.startswith(OMEMO_MAGIC):
        raise KeyError_("%s is not an OMEMO backup made here" % os.path.basename(path))
    rest = plain[len(OMEMO_MAGIC):]
    nl = rest.find(b"\n")
    try:
        meta = json.loads(rest[:nl].decode())
        if not isinstance(meta, dict):
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        raise KeyError_("the backup's header is damaged")
    data = rest[nl + 1:]
    info = omemo_inspect(data)
    if meta.get("device_id") != info.device_id or meta.get("fingerprint") != info.fingerprint:
        raise KeyError_("the backup's header does not match the database in it")
    if not valid_jid(str(meta.get("account", ""))):
        raise KeyError_("the backup names no valid account")
    return OmemoBackup(meta, info, data)


def omemo_restore(jid, bk, gajim_is_running=None, now=None):
    """Put a checked OmemoBackup in place as the account's OMEMO database, mode 600. Only for the account
    it was made for and only while Gajim is not running. The current database (and an unfinished
    -wal/-journal, which would otherwise be applied to the restored file) is kept as
    omemo_<JID>.db.before-import-<UTC time>. Returns (OmemoInfo, path of the kept copy or None)."""
    if gajim_is_running is None:
        gajim_is_running = gajim_running()
    if gajim_is_running:
        raise KeyError_("Gajim is running. Quit Gajim first (Ctrl+Q), then restore: Gajim keeps the OMEMO "
                        "state in memory and would write its own over the restored one.")
    if bk.account.lower() != jid.lower():
        raise KeyError_("this backup is for %s, not %s" % (bk.account, jid))
    info = omemo_inspect(bk.data)            # again, on exactly the bytes that are written
    path = omemo_db(jid)
    os.makedirs(DATA, mode=0o700, exist_ok=True)
    kept = None
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(now or time.time()))
    if os.path.lexists(path):
        if os.path.islink(path) or not os.path.isfile(path):
            raise KeyError_("%s is not a plain file; nothing was changed" % path)
        kept = "%s.before-import-%s" % (path, stamp)
        if os.path.lexists(kept):
            raise KeyError_("%s already exists; nothing was changed" % kept)
        os.rename(path, kept)
    for s in ("-wal", "-shm", "-journal"):
        if os.path.lexists(path + s):
            os.rename(path + s, "%s.before-import-%s%s" % (path, stamp, s))
    tmp = path + ".prestium-import"
    if os.path.lexists(tmp):
        os.unlink(tmp)
    _write_new(tmp, bk.data)
    os.replace(tmp, path)
    os.chmod(path, 0o600)
    try:
        dfd = os.open(DATA, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass
    with open(path, "rb") as f:
        if omemo_inspect(f.read(OMEMO_MAX + 1)).fingerprint != info.fingerprint:
            raise KeyError_("the restored file does not read back the same")
    return info, kept

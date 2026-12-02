#!/usr/bin/env python3
"""Prestium 2.1.2: remove the Debian-packaged AppArmor profiles that Prestium's own profiles replace
(hook 0600), found by what they define, not by their file names.

  aa-replace-packaged.py [--dry-run] DIR PRESTIUM_FILE...

A file in DIR (not one of PRESTIUM_FILE) collides when one of its top-level profiles
  - has the name of a profile in a Prestium file, or
  - attaches to a program a Prestium profile attaches to,
the same two conflicts aa-attach-check.py reports (its parser is used here). Such a file is removed,
with its local/ include file, only if a Debian package owns it (dpkg-query -S): Debian renames its
profile files now and then (libreoffice-common 4:26.x: usr.lib.libreoffice.program.oosplash became
libreoffice-oosplash), and a list of file names missed the new ones. Every removal is printed with the
package, the profile and what it collided with. A colliding file no package owns is left alone and
named (W:), so aa-attach-check.py, which runs afterwards and is unchanged, stops the build.

DPKG_QUERY: the dpkg-query command (default dpkg-query); APPARMOR_PARSER as for aa-attach-check.py.
Exit 0 (also when nothing collides); 2 on bad usage.
"""
import importlib.util, os, re, shlex, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("aa_attach_check", os.path.join(HERE, "aa-attach-check.py"))
aa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aa)
DPKG_QUERY = shlex.split(os.environ.get("DPKG_QUERY", "dpkg-query"))


def owner(path):
    """the package that ships path (dpkg-query -S), or None"""
    r = subprocess.run(DPKG_QUERY + ["-S", path], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    for l in r.stdout.splitlines():
        if l.startswith("diversion by ") or ": " not in l:
            continue
        pkgs, p = l.split(": ", 1)
        if p.strip() == path:
            return pkgs.split(",")[0].strip().split(":")[0]
    return None


def parsed(d, f):
    rc, text, _err = aa.expanded(d, f)
    if rc != 0:
        return None
    ps, var = aa.profiles(text)
    return [(n, [re.sub('/+', '/', x.strip('"')) for x in aa.expand_vars(a, var)] if a else []) for n, a in ps]


def collisions(d, ours):
    """{file: [reason, ...]} for every non-Prestium file in d that collides with a Prestium profile"""
    disabled = set(os.listdir(os.path.join(d, 'disable'))) if os.path.isdir(os.path.join(d, 'disable')) else set()
    files = [f for f in sorted(os.listdir(d))
             if os.path.isfile(os.path.join(d, f)) and not aa.SKIP.search(f) and f not in disabled]
    names, paths = {}, {}          # Prestium profile name -> file; program path -> Prestium profile name
    for f in sorted(ours):
        ps = parsed(d, f)
        if ps is None:
            print("W: Prestium's %s does not compile: nothing collides with it here (aa-attach-check.py reports it)" % f)
        for n, pats in ps or []:
            names[n] = f
            for p in pats:
                for path in aa.braces(p):
                    if not re.search(r'[*?\[]', path):
                        paths[path] = n
    out = {}
    for f in files:
        if f in ours:
            continue
        ps = parsed(d, f)
        if ps is None:
            print("W: %s does not compile: not looked at here (aa-attach-check.py reports it)" % f)
            continue
        for n, pats in ps:
            if n in names:
                out.setdefault(f, []).append("profile %s has the name of a profile in Prestium's %s" % (n, names[n]))
            rs = [aa.glob_re(p) for p in pats]
            for path, pn in sorted(paths.items()):
                if any(r.match(path) for r in rs):
                    out.setdefault(f, []).append("profile %s attaches to %s like Prestium's %s" % (n, path, pn))
    return out


def main(a):
    dry = a[:1] == ["--dry-run"]
    a = a[1:] if dry else a
    if len(a) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    d, ours = a[0], set(a[1:])
    found = collisions(d, ours)
    for f, why in sorted(found.items()):
        path = os.path.join(d, f)
        pkg = owner(path)
        if pkg is None:
            print("W: %s collides with Prestium's profiles but no package owns it: left for aa-attach-check.py (%s)"
                  % (f, "; ".join(why)))
            continue
        allp = ", ".join(n for n, _ in parsed(d, f) or [])
        print("P: %s Debian's %s (package %s; its profiles: %s): %s"
              % ("would remove" if dry else "removed", f, pkg, allp, "; ".join(why)))
        if not dry:
            os.unlink(path)
            try:
                os.unlink(os.path.join(d, "local", f))
            except FileNotFoundError:
                pass
    if not found:
        print("P: no packaged AppArmor profile collides with Prestium's %d profile files" % len(ours))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

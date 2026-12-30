#!/usr/bin/env python3
"""Keep the Gracie version string in sync between the server and the iPhone PWA.

Usage:
  python3 scripts/bump_version.py --check    # exit 1 if any copy differs
  python3 scripts/bump_version.py 6.3.0      # write the new version everywhere

The server sends JavaScript and CSS with Cache-Control: no-cache, so the browser
revalidates them (ETag/304) on each load and UI changes show up after an update
without a version bump. Keep the version in sync in all of these places anyway:
server.py, README.md, static/app.js, static/sw.js, and static/index.html.
README.md's top release line is also the one source for the update text on
Gracie's Loft board and in her prompt.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_RE = r"^\d+\.\d+\.\d+$"

# (relative path, regex with a named group "v" for the version digits)
TARGETS = [
    ("server.py", re.compile(r'^VERSION = "(?P<v>\d+\.\d+\.\d+)"', re.M)),
    ("README.md", re.compile(r'^> \*\*v(?P<v>\d+\.\d+\.\d+) — ', re.M)),
    ("README.md", re.compile(r'badge/Version-(?P<v>\d+\.\d+\.\d+)-7C3AED')),
    ("static/app.js", re.compile(r'var APP_VERSION = "(?P<v>\d+\.\d+\.\d+)";')),
    ("static/sw.js", re.compile(r'const CACHE = "gracie-shell-v(?P<v>\d+\.\d+\.\d+)";')),
    ("static/index.html", re.compile(r'\?v=(?P<v>\d+\.\d+\.\d+)')),
    ("static/index.html", re.compile(r'ver-pill">v(?P<v>\d+\.\d+\.\d+)<')),
    ("static/index.html", re.compile(r'Gracie v(?P<v>\d+\.\d+\.\d+) runs on the Pi')),
]


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def _write(rel, text):
    with open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="") as f:
        f.write(text)


def check(verbose=True):
    found = {}
    versions = set()
    ok = True
    for rel, rx in TARGETS:
        text = _read(rel)
        hits = [m.group("v") for m in rx.finditer(text)]
        if not hits:
            print("missing version pattern in %s: %s" % (rel, rx.pattern))
            ok = False
            continue
        found.setdefault(rel, set()).update(hits)
        versions.update(hits)
    if len(versions) != 1:
        print("version mismatch: " + ", ".join("%s=%s" % (k, sorted(v)) for k, v in sorted(found.items())))
        return 1
    if not ok:
        return 1
    if verbose:
        print("version OK: %s" % versions.pop())
    return 0


def bump(new):
    if not re.match(VERSION_RE, new):
        print("bad version (use X.Y.Z): %s" % new)
        return 2
    for rel, rx in TARGETS:
        old = _read(rel)
        new_text = rx.sub(lambda m: m.group(0).replace(m.group("v"), new, 1), old)
        if new_text != old:
            _write(rel, new_text)
    return check()


def main(argv):
    if len(argv) < 2 or argv[1] in ("--check", "check"):
        return check()
    if argv[1] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    return bump(argv[1])


if __name__ == "__main__":
    sys.exit(main(sys.argv))

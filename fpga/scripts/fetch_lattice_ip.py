#!/usr/bin/env python3
"""Copy Lattice's gddr_sync.v from your own Radiant installation into the
Kuntur source tree.

gddr_sync.v is Lattice's (Radiant ip/lifcl/ddr/rtl/gddr_sync.v, Lattice
Reference Design License). Lattice support (case C245033, 2026-12) said the
licence grants no right to redistribute it, so Kuntur does not ship it: each
user takes it from their own Radiant install. Both FPGAs `include it from
fpga/headstage/source/impl_1/common/gddr_sync.v (gitignored).

The one change from Lattice's file: its `timescale line (and the blank line
before it) is dropped, as in the copy Kuntur used to carry, so the module
takes the timescale of the file that includes it.

build_kuntur.py, run_kuntur_tb.sh and the RHD adapter tb runners call this
first. Run it yourself once before opening the projects in the Radiant GUI.

Usage, from anywhere:
  fetch_lattice_ip.py            copy (or check) the file
  fetch_lattice_ip.py --quiet    print only warnings and errors

Radiant from $RADIANT_DIR, else the newest ~/lscc/radiant/* (as in
build_kuntur.py). Tested with Radiant 2025.2.1; another version's file is
used with a warning.

Exit status: 0 the file is in place; 1 Radiant or its gddr_sync.v not found,
or the file could not be written.
"""

import argparse
import glob
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEST = os.path.normpath(os.path.join(HERE, '..', 'headstage', 'source', 'impl_1',
                                     'common', 'gddr_sync.v'))
SRC_REL = os.path.join('ip', 'lifcl', 'ddr', 'rtl', 'gddr_sync.v')

# SHA-256 of ip/lifcl/ddr/rtl/gddr_sync.v in Radiant 2025.2.1, the version
# Kuntur is built and simulated with.
KNOWN = {
    'ccafaccadfef3d6ccbd8265c26c9121f45b0b9107f5be816e5b0663e1f75dbe7': 'Radiant 2025.2.1',
}

NOTE = ('// Fetched by fpga/scripts/fetch_lattice_ip.py from your Radiant install\n'
        '// (%s); `timescale line removed. Lattice\'s file, not\n'
        '// distributed with Kuntur (Lattice case C245033): do not commit it.\n\n')


def radiant_roots():
    """Radiant install folders to try, best first: $RADIANT_DIR, else
    ~/lscc/radiant/* newest first (the same lookup as build_kuntur.py)."""
    root = os.environ.get('RADIANT_DIR')
    if root:
        return [root]
    return list(reversed(sorted(glob.glob(os.path.expanduser('~/lscc/radiant/*')))))


def find_source():
    for r in radiant_roots():
        p = os.path.join(r, SRC_REL)
        if os.path.isfile(p):
            return r, p
    return None, None


def strip_timescale(text):
    """Drop the `timescale line and the blank line right before it."""
    lines = text.splitlines(keepends=True)
    for i, l in enumerate(lines):
        if l.lstrip().startswith('`timescale'):
            start = i - 1 if i > 0 and not lines[i - 1].strip() else i
            return ''.join(lines[:start] + lines[i + 1:]), True
    return text, False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--quiet', '-q', action='store_true', help='print only warnings and errors')
    a = ap.parse_args()

    root, src = find_source()
    if src is None:
        where = os.environ.get('RADIANT_DIR') or os.path.expanduser('~/lscc/radiant/*')
        print('fetch_lattice_ip: no %s under %s. Install Radiant 2025.2.1 (or set RADIANT_DIR '
              'to its folder); Kuntur takes Lattice\'s gddr_sync.v from it.' % (SRC_REL, where),
              file=sys.stderr)
        return 1

    with open(src, 'rb') as f:
        raw = f.read()
    digest = hashlib.sha256(raw).hexdigest()
    if digest not in KNOWN:
        print('fetch_lattice_ip: warning: %s is not the Radiant 2025.2.1 file (SHA-256 %s); '
              'using it anyway. Re-run the testbenches before trusting a build.' % (src, digest),
              file=sys.stderr)

    body, found = strip_timescale(raw.decode('ascii', errors='replace'))
    if not found:
        print('fetch_lattice_ip: warning: no `timescale line in %s' % src, file=sys.stderr)
    text = NOTE % os.path.join(os.path.basename(root), SRC_REL) + body

    try:
        with open(DEST, 'r') as f:
            if f.read() == text:
                if not a.quiet:
                    print('fetch_lattice_ip: %s is up to date (from %s)' % (DEST, src))
                return 0
    except OSError:
        pass
    try:
        os.makedirs(os.path.dirname(DEST), exist_ok=True)
        tmp = DEST + '.tmp'
        with open(tmp, 'w', newline='') as f:
            f.write(text)
        os.replace(tmp, DEST)
    except OSError as e:
        print('fetch_lattice_ip: cannot write %s: %s' % (DEST, e), file=sys.stderr)
        return 1
    if not a.quiet:
        print('fetch_lattice_ip: wrote %s (from %s)' % (DEST, src))
    return 0


if __name__ == '__main__':
    sys.exit(main())

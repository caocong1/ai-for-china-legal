#!/usr/bin/env python3
"""Flag deleted lines that carry lawyer-derived provenance (2026-11 调研, arXiv:2611.25534).

Usage: python3 scripts/check-provenance-diff.py [<rev> [<rev2>]]

Compares the working tree with HEAD (or with <rev>, or <rev> with <rev2>) through git diff and
lists deleted lines holding a case id (LWC-2026-0022) or a dated verification stamp
(已核实（2026-11-23，…）, 核对（…）, 核验, 复核). A token counts as kept when the same diff adds
it back anywhere (a line edited in place, moved, or a CHANGELOG entry that names it), so only
tokens whose deletions outnumber their additions are reported. docs/ is skipped (it is rebuilt).

Exit 1 when something is reported: check each line by hand and restore it unless the removal
is intended. Python standard library only.
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASE = re.compile(r'LWC-20\d\d-\d{4}')
STAMP = re.compile(r'(?:已核实|核实|核对|核验|复核)[^（(\n]{0,12}[（(]\s*(20\d\d-\d\d-\d\d)')


def tokens(line):
    return CASE.findall(line) + ['stamp ' + d for d in STAMP.findall(line)]


def diff_lines(revs):
    out = subprocess.run(['git', 'diff', '--no-color', '--no-ext-diff', '-U0'] + revs + ['--', '.', ':(exclude)docs'],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    path, old, header = None, 0, False
    for line in out.splitlines():
        if line.startswith('diff --git'):
            path, header = line.split(' b/', 1)[-1], True
            continue
        m = re.match(r'@@ -(\d+)', line)
        if m:
            old, header = int(m.group(1)), False
            continue
        if header:
            # File header (index, ---, +++): a deleted "-- x" line inside a hunk looks like "--- x".
            if line.startswith('+++ b/'):
                path = line[6:]
            continue
        if line.startswith('-'):
            yield path, old, '-', line[1:]
            old += 1
        elif line.startswith('+'):
            yield path, None, '+', line[1:]


def main(argv):
    if len(argv) > 1 and argv[1] in ('-h', '--help'):
        print(__doc__.strip())
        return 0
    if len(argv) > 3:
        print(__doc__.strip())
        return 2
    deleted, net = [], collections.Counter()
    for path, num, sign, text in diff_lines(argv[1:] or ['HEAD']):
        for t in tokens(text):
            net[t] += 1 if sign == '-' else -1
        if sign == '-' and tokens(text):
            deleted.append((path, num, text))
    lost = {t for t, n in net.items() if n > 0}
    hits = [(p, n, s, sorted(set(tokens(s)) & lost)) for p, n, s in deleted if set(tokens(s)) & lost]
    for path, num, text, ts in hits:
        print('%s:%d  removes %s' % (path, num, ', '.join(ts)))
        print('    - %s' % text.strip()[:160])
    print('%d deleted line(s) drop provenance not added back elsewhere in the diff' % len(hits))
    return 1 if hits else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

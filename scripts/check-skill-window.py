#!/usr/bin/env python3
"""Check that the router's must-follow text stays inside the window kept after compaction.

Usage: python3 scripts/check-skill-window.py [--limit 6000] [SKILL.md ...]

After compaction Claude Code re-attaches each invoked skill: a line of about 87 characters
("Base directory for this skill: ..."), then the body without frontmatter, keeping only the
first 5,000 tokens (about 6,500 characters of mixed Chinese text at 1.3 characters a token;
the limit leaves a margin). The router (shared/ai-for-china-legal-workflow/SKILL.md, the default
file) is the only legal skill re-attached in practice, and its recovery section tells the agent
what to do after compaction.

Fails (exit 1) when, counting the 87-character header:
  - the body is longer than the limit, or
  - the recovery section (heading containing 压缩或恢复后先做, or else 恢复规则) ends past the
    limit, or the router has no such section (other files are checked only if they have one).
Python standard library only.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, 'shared', 'ai-for-china-legal-workflow', 'SKILL.md')
HEADER = 87
RECOVERY = ('压缩或恢复后先做', '恢复规则')


def body_of(text):
    m = re.match(r'---\n.*?\n---\n', text, flags=re.S)
    return text[m.end():] if m else text


def section_end(body, title):
    """Character offset (header included) where the section whose heading contains title ends."""
    m = re.search(r'^(#+)[^\n]*%s[^\n]*$' % re.escape(title), body, flags=re.M)
    if not m:
        return None
    level = len(m.group(1))
    nxt = re.compile(r'^#{1,%d} ' % level, flags=re.M).search(body, m.end())
    return HEADER + (nxt.start() if nxt else len(body))


def check(path, limit):
    body = body_of(open(path, encoding='utf-8').read())
    full = os.path.abspath(path)
    name = os.path.relpath(full, ROOT) if full.startswith(ROOT + os.sep) else path
    total = HEADER + len(body)
    errors = []
    if total > limit:
        errors.append('body ends at %d characters, past the limit of %d' % (total, limit))
    ends = [(t, section_end(body, t)) for t in RECOVERY]
    found = [(t, e) for t, e in ends if e is not None]
    if not found and full == DEFAULT:
        errors.append('no recovery section (%s)' % ' / '.join(RECOVERY))
    elif found:
        title, end = found[0]
        if end > limit:
            errors.append('recovery section 「%s」 ends at %d characters, past the limit of %d' % (title, end, limit))
    rec = '「%s」 ends at %d' % found[0] if found else 'none'
    print('%s: %s (body %d characters with header; recovery %s; margin %d)'
          % (name, 'FAIL' if errors else 'ok', total, rec, limit - total))
    for e in errors:
        print('  ' + e)
    return not errors


def main(argv):
    args = argv[1:]
    if args and args[0] in ('-h', '--help'):
        print(__doc__.strip())
        return 0
    limit = 6000
    if len(args) >= 2 and args[0] == '--limit':
        limit = int(args[1])
        args = args[2:]
    ok = all([check(p, limit) for p in (args or [DEFAULT])])
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))

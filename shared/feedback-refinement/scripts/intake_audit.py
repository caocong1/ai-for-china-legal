#!/usr/bin/env python3
"""Intake audit of a Claude Code session transcript (feedback-refinement SKILL.md section 0).

Usage: intake_audit.py <session.jsonl> [...]

Reads the main thread of the transcript (subagent lines are skipped) and prints events, times
and yes/no answers only, never message content or file paths:

  1. first visible [INTAKE_DECISION] in an assistant text block, against the first research
     call (WebSearch, WebFetch, Agent, Task or any mcp__ tool); thinking does not count;
  2. whether INTAKE_DECISION.md was written (Write/Edit, or a Bash command naming it), and when;
  3. questionnaire links, one line each: the tool result showing HTTP_STATUS=200 (or "<url> 200"
     from status), the first assistant text block containing that link, the delay, and the tool
     calls, visible texts and operator prompts (typed or queued while the model works) in
     between; "handover in thinking only" counts thinking blocks that mention the questionnaire
     or link while the link was not yet in any text, with no text carrying the link before the
     next tool call; "closed" is the first "stopped" line after the link. Thinking blocks with
     text are progress updates: the operator sees only a short summary of each (marked
     "· summary"), and in these transcripts the summaries never carried a link;
  4. first visible [REVIEW_STATUS], against the last .docx/.pdf build (Write, pandoc -o, officecli,
     --convert-to or .save()) and the last visible text;
  5. each compaction: skills re-attached after it, whether the router
     (ai-for-china-legal-workflow) was invoked or read again before the next compaction, and
     whether the model did anything after it;
  6. "The user hasn't heard from you" reminders (silent_turn_reminder): how many were answered
     with a text block before the next tool call, with a thinking block only, or with neither;
     and the totals of text blocks and thinking blocks with text.

Times are UTC as recorded in the transcript. Python standard library only.
"""
import json
import re
import sys
from datetime import datetime

ROUTER = 'ai-for-china-legal-workflow'
RESEARCH = ('WebSearch', 'WebFetch', 'Agent', 'Task')
URL = r'https://[a-z0-9-]+\.trycloudflare\.com'
URL_RE = re.compile(URL)
OK_RE = re.compile(r'HTTP_STATUS=200\b|trycloudflare\.com/?\s+200\b')
LIVE_RES = (re.compile(r'QUESTIONNAIRE_URL=(%s)' % URL), re.compile(r'(%s)/?\s+200\b' % URL))
HANDOVER_RE = re.compile(r'问卷|問卷|链接|鏈接|questionnaire|link', re.I)
BUILD_RE = re.compile(r'\.(docx|pdf)\b')
BUILD_TOOLS = re.compile(r'pandoc\b.*\s-o\s|officecli\s+(create|add|set|batch)|--convert-to|\.save\(|reportlab|weasyprint')


def when(ts):
    return datetime.strptime(ts[:19], '%Y-%m-%dT%H:%M:%S') if ts else None


def gap(a, b):
    s = int((when(b) - when(a)).total_seconds())
    return '%s%dm%02ds' % ('-' if s < 0 else '', abs(s) // 60, abs(s) % 60)


def result_text(c):
    res = c.get('content')
    if isinstance(res, list):
        res = ' '.join(str(x.get('text', '')) for x in res if isinstance(x, dict))
    return str(res or '')


def link_events(text):
    """('open', url) for each link a tool result reports as answering 200 (QUESTIONNAIRE_URL= with
    HTTP_STATUS=200, or "<url> 200" from status) and ('stop', None) for each "stopped" line, in order."""
    if not OK_RE.search(text) and 'stopped' not in text:
        return []
    ok = bool(re.search(r'HTTP_STATUS=200\b', text))
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line == 'stopped':
            out.append(('stop', None))
            continue
        m = LIVE_RES[0].match(line)
        if m and ok:
            out.append(('open', m.group(1)))
        m = LIVE_RES[1].match(line)
        if m:
            out.append(('open', m.group(1)))
    return out


def is_research(name, inp=None):
    # A Bash call that drives the corpus flk client counts as research too (LWC-2026-0025).
    if name == 'Bash' and re.search(r'flk|law-database|get_article_detail', str((inp or {}).get('command', ''))):
        return True
    return name in RESEARCH or name.startswith('mcp__')


def writes_intake_file(name, inp):
    if name in ('Write', 'Edit'):
        return str(inp.get('file_path', '')).endswith('INTAKE_DECISION.md')
    if name == 'Bash':
        return 'INTAKE_DECISION.md' in str(inp.get('command', ''))
    return False


def builds_deliverable(name, inp):
    if name == 'Write':
        return bool(BUILD_RE.search(str(inp.get('file_path', ''))))
    if name == 'Bash':
        cmd = str(inp.get('command', ''))
        return bool(BUILD_RE.search(cmd) and BUILD_TOOLS.search(cmd))
    return False


def reads_router(name, inp):
    if name == 'Skill':
        return ROUTER in str(inp.get('skill', ''))
    if name == 'Read':
        return (ROUTER + '/SKILL.md') in str(inp.get('file_path', ''))
    return False


def events(path):
    """Yield (ts, kind, data) for the main thread, in file order."""
    for line in open(path, encoding='utf-8'):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if o.get('isSidechain'):
            continue
        ts, t = o.get('timestamp') or '', o.get('type')
        if t == 'system' and o.get('subtype') == 'compact_boundary':
            yield ts, 'compact', None
            continue
        if t == 'attachment':
            a = o.get('attachment') or {}
            if a.get('type') == 'invoked_skills':
                yield ts, 'reattach', [s.get('name') for s in a.get('skills') or [] if isinstance(s, dict)]
            elif a.get('type') == 'silent_turn_reminder':
                yield ts, 'remind', None
            elif a.get('type') == 'queued_command' and a.get('commandMode') == 'prompt':
                yield ts, 'prompt', None
            continue
        m = o.get('message')
        if not isinstance(m, dict):
            continue
        content = m.get('content')
        if t == 'user':
            if o.get('isCompactSummary') or o.get('isMeta'):
                continue
            if isinstance(content, str):
                if not content.startswith('<'):
                    yield ts, 'prompt', None
                continue
            for c in content if isinstance(content, list) else []:
                if not isinstance(c, dict):
                    continue
                if c.get('type') == 'tool_result':
                    yield ts, 'result', result_text(c)
                elif c.get('type') == 'text' and not str(c.get('text', '')).startswith('<'):
                    yield ts, 'prompt', None
            continue
        if t != 'assistant' or not isinstance(content, list):
            continue
        for c in content:
            if not isinstance(c, dict):
                continue
            if c.get('type') == 'tool_use':
                yield ts, 'tool', (c.get('name', ''), c.get('input') or {})
            elif c.get('type') == 'text':
                yield ts, 'text', c.get('text') or ''
            elif c.get('type') == 'thinking' and c.get('thinking'):
                yield ts, 'think', c.get('thinking')


def audit(path):
    first = {}
    links = {}            # url -> per-link record, in publishing order
    window = []           # thinking blocks about the link since the last tool call: (ts, urls)
    reminder = None       # open reminder: 'text', 'think' or None
    reminders = {'text': 0, 'think': 0, 'none': 0}
    blocks = {'text': 0, 'think': 0}
    compactions = []
    last_text = None

    def mark(key, ts):
        first.setdefault(key, ts)

    def undelivered():
        return [u for u, k in links.items() if k['text'] is None and k['closed'] is None]

    def close_reminder():
        if reminder is not None:
            reminders[reminder or 'none'] += 1

    for ts, kind, data in events(path):
        if kind == 'compact':
            compactions.append({'ts': ts, 'skills': [], 'router': None, 'after': False})
        elif kind == 'reattach' and compactions:
            compactions[-1]['skills'] += [s for s in data if s not in compactions[-1]['skills']]
        elif kind == 'remind':
            close_reminder()
            reminder = ''
        elif kind == 'tool':
            name, inp = data
            if is_research(name, inp):
                mark('research', ts)
                mark('research_tool:' + ('mcp__' if name.startswith('mcp__') else name), ts)
            if writes_intake_file(name, inp):
                mark('intake_file', ts)
            if builds_deliverable(name, inp):
                first['last_build'] = ts
            if reads_router(name, inp):
                mark('router', ts)
                if compactions and compactions[-1]['router'] is None:
                    compactions[-1]['router'] = ts
            if compactions:
                compactions[-1]['after'] = True
            for t_ts, urls in window:
                for u in urls:
                    if links[u]['text'] is None and links[u]['closed'] is None:
                        links[u]['thinking_only'].append(t_ts)
            window = []
            if reminder is not None:
                close_reminder()
                reminder = None
            for u in undelivered():
                links[u]['tools'] += 1
        elif kind == 'result':
            for event, u in link_events(data):
                if event == 'stop':
                    for k in links.values():
                        if k['closed'] is None:
                            k['closed'] = ts
                elif u not in links:
                    links[u] = {'ok': ts, 'text': None, 'closed': None, 'tools': 0, 'texts': 0,
                                'prompts': 0, 'thinking_only': []}
                    mark('ok', ts)
        elif kind == 'prompt':
            for u in undelivered():
                links[u]['prompts'] += 1
        elif kind == 'think':
            blocks['think'] += 1
            if reminder == '':
                reminder = 'think'
            if HANDOVER_RE.search(data) and undelivered():
                window.append((ts, undelivered()))
        elif kind == 'text':
            last_text = ts
            blocks['text'] += 1
            if reminder in ('', 'think'):
                reminder = 'text'
            if compactions:
                compactions[-1]['after'] = True
            if '[INTAKE_DECISION]' in data:
                mark('intake_block', ts)
            # an interim block (review still running) is not the delivery block (LWC-2026-0025)
            if '[REVIEW_STATUS]' in data and re.search(r'independent_review:\s*(done|skipped)', data):
                mark('review', ts)
            for u in undelivered():
                if u in data:
                    links[u]['text'] = ts
                else:
                    links[u]['texts'] += 1
            window = [(t_ts, [u for u in urls if links[u]['text'] is None]) for t_ts, urls in window]
    close_reminder()
    return first, links, compactions, last_text, reminders, blocks


def yes(v):
    return 'yes' if v else 'no'


def before(a, b):
    """'yes' if event a happened and b did not happen or came later."""
    return yes(a and (not b or when(a) <= when(b)))


def report(path):
    first, links, compactions, last_text, reminders, blocks = audit(path)
    f = first.get
    print('session %s' % path.rsplit('/', 1)[-1].split('.')[0][:8])
    print('1 INTAKE_DECISION visible: %s  first_research: %s (%s)  visible_before_research: %s'
          % (f('intake_block', 'never'), f('research', 'none'),
             ','.join(k.split(':')[1] for k in first if k.startswith('research_tool:')) or '-',
             before(f('intake_block'), f('research'))))
    print('2 INTAKE_DECISION.md written: %s  written_before_research: %s'
          % (f('intake_file', 'never'), before(f('intake_file'), f('research'))))
    if not links:
        print('3 link HTTP_STATUS=200: never')
    for i, k in enumerate(links.values(), 1):
        delay = gap(k['ok'], k['text']) if k['text'] else 'n/a'
        think = k['thinking_only']
        print('3 link %d HTTP_STATUS=200: %s  first_visible_link: %s  delay: %s  between: %d tool calls,'
              ' %d visible texts, %d operator prompts  handover_in_thinking_only: %d%s  closed: %s'
              % (i, k['ok'], k['text'] or 'never', delay, k['tools'], k['texts'], k['prompts'],
                 len(think), (' (first %s)' % think[0]) if think else '', k['closed'] or 'no'))
    print('4 REVIEW_STATUS visible: %s  last_docx_pdf_build: %s  last_visible_text: %s'
          '  before_last_build: %s  before_last_text: %s'
          % (f('review', 'never'), f('last_build', 'none'), last_text or 'none',
             before(f('review'), f('last_build')) if f('last_build') else 'n/a', before(f('review'), last_text)))
    if not compactions:
        print('5 compactions: 0')
    for i, c in enumerate(compactions, 1):
        print('5 compaction %d: %s  reattached: %s  router_after: %s  activity_after: %s'
              % (i, c['ts'], ','.join(s for s in c['skills'] if s) or '-', c['router'] or 'no', yes(c['after'])))
    print('6 silent-turn reminders: %d  answered_in_text: %d  thinking_only: %d  neither: %d'
          '  (text blocks: %d, thinking blocks with text: %d)'
          % (sum(reminders.values()), reminders['text'], reminders['think'], reminders['none'],
             blocks['text'], blocks['think']))


def main(argv):
    if len(argv) < 2 or argv[1] in ('-h', '--help'):
        print(__doc__.strip())
        sys.exit(0 if len(argv) == 2 else 2)
    for i, path in enumerate(argv[1:]):
        if i:
            print()
        report(path)


if __name__ == '__main__':
    main(sys.argv)

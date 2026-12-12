#!/usr/bin/env python3
"""Intake audit of a Claude Code transcript or Codex rollout (feedback-refinement SKILL.md section 0).

Usage: intake_audit.py <session.jsonl> [...]

Reads the main thread of the transcript (subagent lines are skipped) and prints events, times
and yes/no answers only, never message content or file paths:

  1. first visible [INTAKE_DECISION] in an assistant text block, against the first research
     call (WebSearch, WebFetch, Agent, Task or any mcp__ tool); thinking does not count;
  2. whether a write to INTAKE_DECISION.md was requested, and when; file reads do not count;
  3. questionnaire links, one line each: the tool result showing HTTP_STATUS=200 (or "<url> 200"
     from status), any successful notice emitted by the questionnaire hook, the first
     assistant text block containing that link, the delay, and the tool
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

Codex: only assistant output_text in response_item messages counts as visible. Times are
reported as recorded. Comparisons use file and block order, even if timestamps match.
Unrecognized inputs or files without assistant/tool evidence print 证据不足 and exit 1.
Python standard library only.
"""
import json
import re
import shlex
import sys
from datetime import datetime, timezone

ROUTER = 'ai-for-china-legal-workflow'
RESEARCH = ('WebSearch', 'WebFetch', 'Agent', 'Task')
URL = r'https://[a-z0-9-]+\.trycloudflare\.com'
URL_RE = re.compile(URL)
OK_RE = re.compile(r'HTTP_STATUS=200\b|trycloudflare\.com/?\s+200\b')
LIVE_RES = (re.compile(r'QUESTIONNAIRE_URL=(%s)' % URL), re.compile(r'(%s)/?\s+200\b' % URL))
HANDOVER_RE = re.compile(r'问卷|問卷|链接|鏈接|questionnaire|link', re.I)
BUILD_RE = re.compile(r'\.(docx|pdf)\b')
BUILD_TOOLS = re.compile(r'pandoc\b.*\s-o\s|officecli\s+(create|add|set|batch)|--convert-to|\.save\(|reportlab|weasyprint')


class _Stamp(str):
    """Keep the existing string and JSON interface, plus the position of this block."""

    def __new__(cls, value, position):
        stamp = super().__new__(cls, value if when(value) else 'unknown')
        stamp.position = position
        return stamp


def when(ts):
    if not isinstance(ts, str) or not re.fullmatch(
            r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)?', ts):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    except (ValueError, OverflowError):
        return None


def gap(a, b):
    start, end = when(a), when(b)
    if not start or not end:
        return 'n/a'
    s = int((end - start).total_seconds())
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
    return name in RESEARCH or name in ('web_search_call', 'web_search', 'spawn_agent') or name.startswith('mcp__')


def _intake_path(value):
    return isinstance(value, str) and value.replace('\\', '/').rsplit('/', 1)[-1] == 'INTAKE_DECISION.md'


def _shell_writes(command):
    """Recognize common targets without executing the shell or scanning quoted text as commands."""
    if not isinstance(command, str) or 'INTAKE_DECISION.md' not in command:
        return False
    heredocs = []
    for line in command.splitlines():
        if heredocs:
            if line.lstrip('\t') == heredocs[0]:
                heredocs.pop(0)
            continue
        lexer = shlex.shlex(line, posix=True, punctuation_chars='<>|;&')
        lexer.whitespace_split = True
        try:
            tokens = list(lexer)
        except ValueError:
            continue
        args = []
        for i, token in enumerate(tokens + [';']):
            if token in ('<<', '<<-') and i + 1 < len(tokens):
                heredocs.append(tokens[i + 1].lstrip('-'))
            if token in ('>', '>>', '>|', '&>', '&>>') and i + 1 < len(tokens) and _intake_path(tokens[i + 1]):
                return True
            if token in (';', '|', '||', '&&', '&'):
                if args:
                    name = args[0].rsplit('/', 1)[-1]
                    if name == 'tee' and any(_intake_path(a) for a in args[1:]):
                        return True
                    if name in ('cp', 'mv', 'install') and _intake_path(args[-1]):
                        return True
                args = []
            else:
                args.append(token)
    return False


def writes_intake_file(name, inp):
    if name in ('Write', 'Edit', 'write_file', 'edit_file'):
        return _intake_path(inp.get('file_path') or inp.get('path'))
    if name == 'apply_patch':
        patch = str(inp.get('patch') or inp.get('input') or '')
        return any(_intake_path(target.strip()) for target in
                   re.findall(r'^\*\*\* (?:Add File|Update File|Move to): (.+)$', patch, re.M))
    if name == 'Bash':
        return _shell_writes(inp.get('command'))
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


def _codex_events(ts, payload):
    """Map response_item only. event_msg duplicates, reasoning and summaries are not visible."""
    kind = payload.get('type')
    if kind == 'message':
        if payload.get('channel') == 'analysis' or payload.get('phase') == 'analysis':
            return
        content = payload.get('content')
        for part in content if isinstance(content, list) else []:
            if not isinstance(part, dict) or not isinstance(part.get('text'), str):
                continue
            if payload.get('role') == 'assistant' and part.get('type') == 'output_text':
                yield ts, 'text', part['text']
            elif payload.get('role') == 'user' and part.get('type') == 'input_text':
                yield ts, 'prompt', None
    elif kind == 'web_search_call':
        yield ts, 'tool', (kind, {})
    elif kind in ('function_call_output', 'custom_tool_call_output'):
        yield ts, 'result', result_text({'content': payload.get('output')})
    elif kind in ('function_call', 'custom_tool_call'):
        name = payload.get('name')
        if not isinstance(name, str) or not name:
            return
        name = name.removeprefix('functions.')
        raw = payload.get('arguments', payload.get('input', {}))
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = {'patch': raw} if name == 'apply_patch' else {}
        args = raw if isinstance(raw, dict) else {}
        if name in ('exec_command', 'shell_command', 'shell'):
            cmd = args.get('cmd', args.get('command', ''))
            if isinstance(cmd, list) and all(isinstance(arg, str) for arg in cmd):
                cmd = cmd[-1] if len(cmd) >= 3 and cmd[-2] in ('-lc', '-c') else shlex.join(cmd)
            name, args = 'Bash', {'command': cmd}
        yield ts, 'tool', (name, args)


def events(path):
    """Yield (ts, kind, data) for the main thread, in file order."""
    with open(path, encoding='utf-8-sig') as lines:
        yield from _events(lines)


def _events(lines):
    for line in lines:
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict) or o.get('isSidechain') or o.get('isMeta') or o.get('isCompactSummary'):
            continue
        ts, t = o.get('timestamp') or '', o.get('type')
        if t == 'response_item' and isinstance(o.get('payload'), dict):
            yield from _codex_events(ts, o['payload'])
            continue
        if t == 'system' and o.get('subtype') == 'compact_boundary':
            yield ts, 'compact', None
            continue
        if t == 'attachment':
            a = o.get('attachment')
            if not isinstance(a, dict):
                continue
            if a.get('type') == 'hook_success' and a.get('hookEvent') == 'PostToolUse' and a.get('exitCode') == 0:
                try:
                    output = json.loads(a.get('stdout', ''))
                except (ValueError, TypeError):
                    continue
                notice = output.get('systemMessage') if isinstance(output, dict) else None
                if isinstance(notice, str) and notice.startswith('问卷已生成，链接可以访问'):
                    for link in URL_RE.findall(notice):
                        yield ts, 'notice', link
            elif a.get('type') == 'invoked_skills':
                skills = a.get('skills')
                if isinstance(skills, list):
                    yield ts, 'reattach', [s.get('name') for s in skills if isinstance(s, dict)]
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
            if c.get('type') == 'tool_use' and isinstance(c.get('name'), str) and c['name']:
                args = c.get('input')
                yield ts, 'tool', (c['name'], args if isinstance(args, dict) else {})
            elif c.get('type') == 'text' and isinstance(c.get('text'), str):
                yield ts, 'text', c['text']
            elif c.get('type') == 'thinking' and isinstance(c.get('thinking'), str) and c['thinking']:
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

    evidence = False
    for position, (ts, kind, data) in enumerate(events(path)):
        ts = _Stamp(ts, position)
        if kind == 'tool' or (kind == 'text' and data.strip()):
            evidence = True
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
                    links[u] = {'ok': ts, 'notice': None, 'text': None, 'closed': None, 'tools': 0, 'texts': 0,
                                'prompts': 0, 'thinking_only': []}
                    mark('ok', ts)
        elif kind == 'notice':
            if data in links and not links[data]['closed'] and not links[data]['notice']:
                links[data]['notice'] = ts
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
    if not evidence:
        first['insufficient_evidence'] = True
    return first, links, compactions, last_text, reminders, blocks


def yes(v):
    return 'yes' if v else 'no'


def before(a, b):
    """'yes' if event a happened and b did not happen or came later."""
    if not a or not b:
        return yes(a)
    if isinstance(a, _Stamp) and isinstance(b, _Stamp):
        return yes(a.position <= b.position)
    left, right = when(a), when(b)
    return yes(left <= right) if left and right else 'n/a'


def report(path):
    try:
        first, links, compactions, last_text, reminders, blocks = audit(path)
    except (OSError, UnicodeError, RecursionError):
        print('证据不足：无法读取会话转录。')
        return False
    if first.get('insufficient_evidence'):
        print('证据不足：未识别到 Claude Code 或 Codex 主线程的回复或工具调用。')
        return False
    f = first.get
    print('1 INTAKE_DECISION visible: %s  first_research: %s (%s)  visible_before_research: %s'
          % (f('intake_block', 'never'), f('research', 'none'),
             ','.join(k.split(':')[1] for k in first if k.startswith('research_tool:')) or '-',
             before(f('intake_block'), f('research')) if f('research') else 'n/a'))
    print('2 INTAKE_DECISION.md write requested: %s  written_before_research: %s'
          % (f('intake_file', 'never'), before(f('intake_file'), f('research')) if f('research') else 'n/a'))
    if not links:
        print('3 link HTTP_STATUS=200: never')
    for i, k in enumerate(links.values(), 1):
        delay = gap(k['ok'], k['text']) if k['text'] else 'n/a'
        think = k['thinking_only']
        print('3 link %d HTTP_STATUS=200: %s  first_visible_link: %s  delay: %s  between: %d tool calls,'
              ' %d visible texts, %d operator prompts  handover_in_thinking_only: %d%s  closed: %s  hook_notice: %s'
              % (i, k['ok'], k['text'] or 'never', delay, k['tools'], k['texts'], k['prompts'],
                 len(think), (' (first %s)' % think[0]) if think else '', k['closed'] or 'no', k['notice'] or 'none'))
    print('4 REVIEW_STATUS visible: %s  last_docx_pdf_build: %s  last_visible_text: %s'
          '  before_last_build: %s  before_last_text: %s'
          % (f('review', 'never'), f('last_build', 'none'), last_text or 'none',
             before(f('review'), f('last_build')) if f('last_build') else 'n/a', before(f('review'), last_text)))
    if not compactions:
        print('5 compactions: 0')
    for i, c in enumerate(compactions, 1):
        known = (ROUTER, 'legal-document-intake', 'research-gate', 'feedback-refinement')
        names = [s if s in known else 'other' for s in c['skills'] if s]
        print('5 compaction %d: %s  reattached: %s  router_after: %s  activity_after: %s'
              % (i, c['ts'], ','.join(names) or '-', c['router'] or 'no', yes(c['after'])))
    print('6 silent-turn reminders: %d  answered_in_text: %d  thinking_only: %d  neither: %d'
          '  (text blocks: %d, thinking blocks with text: %d)'
          % (sum(reminders.values()), reminders['text'], reminders['think'], reminders['none'],
             blocks['text'], blocks['think']))
    return True


def main(argv):
    if len(argv) < 2 or argv[1] in ('-h', '--help'):
        print(__doc__.strip())
        sys.exit(0 if len(argv) == 2 else 2)
    ok = True
    for i, path in enumerate(argv[1:]):
        if i:
            print()
        print('session %d' % (i + 1))
        if not report(path):
            ok = False
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main(sys.argv)

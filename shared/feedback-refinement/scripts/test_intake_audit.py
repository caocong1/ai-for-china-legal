"""Synthetic, local-only transcript regressions: python3 -m unittest test_intake_audit."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import intake_audit as audit


TS = '2026-12-12T10:00:00.000Z'
SECRET = 'PRIVATE-CANARY'
LINK = 'https://private-canary.trycloudflare.com'
INTAKE = '[INTAKE_DECISION]'
REVIEW = '[REVIEW_STATUS]\nindependent_review: done'


def message(*content, role='assistant', ts=TS, **options):
    return dict(type=role, timestamp=ts, message={'content': list(content)}, **options)


def text(value):
    return {'type': 'text', 'text': value}


def tool(name, **args):
    return {'type': 'tool_use', 'name': name, 'input': args}


def item(kind, ts=TS, **fields):
    return {'type': 'response_item', 'timestamp': ts, 'payload': dict(type=kind, **fields)}


def visible(value, **options):
    return item('message', role='assistant', content=[{'type': 'output_text', 'text': value}], **options)


class TestAudit(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, SECRET + '.jsonl')

    def write(self, *events):
        self.path.write_text('\n'.join(json.dumps(e) for e in events), encoding='utf-8')

    def report(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            audit.report(str(self.path))
        self.assertNotIn('PRIVATE', buf.getvalue().upper())
        return buf.getvalue()

    def cli(self):
        result = subprocess.run([sys.executable, audit.__file__, str(self.path)], capture_output=True, text=True)
        self.assertNotIn('PRIVATE', (result.stdout + result.stderr).upper())
        self.assertNotIn('Traceback', result.stderr)
        return result

    def test_same_timestamp_file_and_block_order(self):
        for reverse in (False, True):
            blocks = [text(INTAKE), tool('Edit', file_path='INTAKE_DECISION.md'), tool('WebSearch')]
            review = [text(REVIEW), tool('Write', file_path='out.pdf')]
            if reverse:
                blocks.reverse()
                review.reverse()
            self.write(message(*blocks), message(*review))
            result = audit.audit(str(self.path))
            self.assertEqual(len(result), 6)
            first, _, _, last, _, counts = result
            self.assertEqual(last, TS)
            self.assertEqual(counts['text'], 2)
            self.assertEqual(json.loads(json.dumps(result))[0]['research'], TS)
            expected = 'no' if reverse else 'yes'
            self.assertEqual(audit.before(first['intake_file'], first['research']), expected)
            output = self.report()
            for field in ('visible_before_research', 'written_before_research', 'before_last_build'):
                self.assertIn(field + ': ' + expected, output)
            self.assertIn('before_last_text: yes', output)

    def test_subsecond_and_invalid_timestamps(self):
        self.write(message(tool('WebFetch'), ts='2026-12-12T10:00:00.101Z'),
                   message(text(INTAKE), ts='2026-12-12T10:00:00.199Z'))
        self.assertIn('visible_before_research: no', self.report())
        self.write(message(text(INTAKE), ts=SECRET), message(tool('Agent'), ts=None))
        self.assertIn('visible_before_research: yes', self.report())
        self.assertEqual(audit.before('2026-12-12T10:00:00.199Z', TS), 'no')

    def test_shell_reads_and_writes(self):
        for cmd in ['cat INTAKE_DECISION.md', 'rg INTAKE_DECISION.md .', 'stat ./INTAKE_DECISION.md',
                    'test -e INTAKE_DECISION.md', 'ls -l INTAKE_DECISION.md', 'cat < INTAKE_DECISION.md',
                    'cat INTAKE_DECISION.md > other.md', 'echo "x > INTAKE_DECISION.md"',
                    'echo INTAKE_DECISION.md', 'cp INTAKE_DECISION.md backup.md',
                    'echo > OTHER_INTAKE_DECISION.md', 'cat "INTAKE_DECISION.md',
                    'cat <<EOF\n> INTAKE_DECISION.md\nEOF']:
            with self.subTest(cmd=cmd):
                self.assertFalse(audit.writes_intake_file('Bash', {'command': cmd}))
        for cmd in ['cat > "a b/INTAKE_DECISION.md" <<EOF\ntext\nEOF',
                    "cat <<'EOF' > 'INTAKE_DECISION.md'\ntext\nEOF",
                    'printf abc >>./INTAKE_DECISION.md', 'echo abc | tee -a "a b/INTAKE_DECISION.md"',
                    'cd work && cp draft.md INTAKE_DECISION.md']:
            with self.subTest(cmd=cmd):
                self.assertTrue(audit.writes_intake_file('Bash', {'command': cmd}))

    def test_claude_exclusions_links_reminders_and_compaction(self):
        self.write(message(text(INTAKE), isSidechain=True),
                   message(text(INTAKE), role='user'),
                   message({'type': 'tool_result', 'content': [text(INTAKE + '\n' + LINK + ' 200')]}, role='user'),
                   {'type': 'attachment', 'timestamp': TS, 'attachment': {'type': 'silent_turn_reminder'}},
                   message({'type': 'thinking', 'thinking': INTAKE + ' link'}),
                   message(tool('mcp__' + SECRET)),
                   {'type': 'system', 'subtype': 'compact_boundary', 'timestamp': TS},
                   {'type': 'attachment', 'timestamp': TS, 'attachment': {'type': 'invoked_skills',
                    'skills': [{'name': SECRET}, {'name': audit.ROUTER}]}},
                   message(tool('Skill', skill=audit.ROUTER), text(SECRET + LINK),
                           ts='2026-12-12T10:01:02Z'),
                   message({'type': 'tool_result', 'content': 'stopped'}, role='user'))
        first, links, compactions, _, reminders, counts = audit.audit(str(self.path))
        self.assertNotIn('intake_block', first)
        self.assertEqual(first['research_tool:mcp__'], TS)
        self.assertEqual(links[LINK]['thinking_only'], [TS])
        self.assertEqual(links[LINK]['closed'], TS)
        self.assertEqual(compactions[0]['router'], '2026-12-12T10:01:02Z')
        self.assertEqual(reminders['think'], 1)
        self.assertEqual(counts, {'text': 1, 'think': 1})
        self.assertIn('delay: 1m02s', self.report())
        self.assertEqual(self.cli().returncode, 0)

    def test_codex_visible_only_and_research(self):
        self.write(item('reasoning', summary=[text(INTAKE)]),
                   item('message', role='user', content=[{'type': 'input_text', 'text': INTAKE}]),
                   item('message', role='assistant', content=[text(INTAKE)]),
                   item('function_call_output', output=INTAKE + REVIEW + SECRET),
                   {'type': 'event_msg', 'timestamp': TS, 'payload': {'type': 'agent_message', 'message': INTAKE}},
                   item('web_search_call'), visible(INTAKE + SECRET), visible(REVIEW))
        first, _, _, _, _, counts = audit.audit(str(self.path))
        self.assertEqual(first['intake_block'], TS)
        self.assertEqual(first['review'], TS)
        self.assertEqual(counts['text'], 2)
        self.assertIn('visible_before_research: no', self.report())

    def test_codex_tool_arguments(self):
        for event in [item('custom_tool_call', name='apply_patch',
                           input='*** Begin Patch\n*** Add File: x/INTAKE_DECISION.md\n+abc\n*** End Patch'),
                      item('function_call', name='exec_command',
                           arguments=json.dumps({'cmd': 'echo x >> "./INTAKE_DECISION.md"'})),
                      item('function_call', name='shell',
                           arguments={'command': ['bash', '-lc', 'echo x > INTAKE_DECISION.md']})]:
            self.write(event, item('web_search_call'), visible(SECRET))
            self.assertIn('written_before_research: yes', self.report())
        self.write(item('function_call', name='exec_command', arguments='{"cmd":"cat INTAKE_DECISION.md"}'),
                   item('custom_tool_call', name='apply_patch', input='*** Add File: x.txt\n+INTAKE_DECISION.md'),
                   item('function_call', name='exec_command', arguments='not JSON'),
                   item('function_call_output', output='QUESTIONNAIRE_URL=' + LINK + '\nHTTP_STATUS=200'),
                   visible(SECRET + LINK))
        first, links, *_ = audit.audit(str(self.path))
        self.assertNotIn('intake_file', first)
        self.assertEqual(links[LINK]['text'], TS)
        self.assertIn('first_visible_link:', self.report())

    def test_notice_is_distinct_from_handoff_and_redacted(self):
        live = message({'type': 'tool_result', 'content': 'QUESTIONNAIRE_URL=' + LINK + '\nHTTP_STATUS=200'}, role='user')
        fields = dict(type='hook_success', hookEvent='PostToolUse', exitCode=0,
                      stdout=json.dumps({'systemMessage': '问卷已生成，链接可以访问：\n' + LINK}))
        notice = dict(type='attachment', timestamp=TS, attachment=fields)
        self.write(message(tool('Bash')), live, notice, message(tool('WebSearch')))
        link = audit.audit(self.path)[1][LINK]
        self.assertEqual(link['notice'], TS)
        self.assertIsNone(link['text'])
        self.assertIn('hook_notice: ' + TS, self.report())
        self.write(message(tool('Bash')), live, notice, message(tool('WebSearch')), message(text(LINK)))
        link = audit.audit(self.path)[1][LINK]
        self.assertEqual(link['text'], TS)
        self.assertEqual(link['tools'], 1)
        for bad in [dict(exitCode=1), dict(type='hook_additional_context'),
                    dict(stdout='invalid'), dict(stdout=json.dumps({'systemMessage': 'other ' + LINK}))]:
            self.write(message(tool('Bash')), live, dict(notice, attachment={**fields, **bad}))
            self.assertIsNone(audit.audit(self.path)[1][LINK]['notice'])

    def test_insufficient_evidence_and_unreadable_file(self):
        for raw in ['', 'not valid json', 'null\n[]\n{"type":"unrelated"}',
                    json.dumps(item('reasoning')), json.dumps(message(text('ignored'), isSidechain=True)),
                    json.dumps(item('function_call_output', output=INTAKE))]:
            self.path.write_text(raw, encoding='utf-8')
            result = self.cli()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('证据不足', result.stdout + result.stderr)
            self.assertNotIn('never', result.stdout)
            self.assertTrue(audit.audit(str(self.path))[0]['insufficient_evidence'])
        self.path.unlink()
        self.assertNotEqual(self.cli().returncode, 0)


if __name__ == '__main__':
    unittest.main()

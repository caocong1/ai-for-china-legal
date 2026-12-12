"""Synthetic-only tests for case_inventory.py. Run python3 -B -m unittest test_case_inventory."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name('case_inventory.py')
SECRET = 'PRIVATE-CANARY'
IDS = ['00000000-0000-4000-8000-%012d' % i for i in range(6)]
TAG = hashlib.sha256(IDS[2].encode()).hexdigest()[:12]
LINKED_TAG = hashlib.sha256(IDS[0].encode()).hexdigest()[:12]


class InventoryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix=SECRET)
        self.addCleanup(folder.cleanup)
        self.library = Path(folder.name, 'library')
        self.cases = self.library / 'cases'
        self.cases.mkdir(parents=True)
        self.sessions = Path(folder.name, 'sessions')
        self.sessions.mkdir()
        self.index = self.library / 'index.jsonl'
        self.table = self.library / 'INDEX.md'
        self.dispositions = self.library / 'session-dispositions.json'
        self.baseline = self.library / 'session-baseline.json'
        self.rows = []
        for i in range(3):
            key = 'LWC-2026-%04d' % (i + 1)
            record = 'cases/%s-%s.md' % (key, SECRET)
            (self.library / record).write_text('# %s %s\n' % (key, SECRET), encoding='utf-8')
            self.rows.append(dict(case_id=key, record=record, contains_raw_client_text=False,
                                  requires_human_review=True, human_feedback={'summary': SECRET}))
        self.rows[0]['claude_code_session_id'] = IDS[0]
        self.rows[1]['claude_code_session_id'] = IDS[:2]
        self.write_indices()
        self.linked = self.sessions / (IDS[0] + '.jsonl')
        self.linked.write_bytes(b'\xff')
        self.candidate = self.sessions / (IDS[2] + '.jsonl')
        self.candidate.write_bytes(b'\xff')

    def write_indices(self):
        self.index.write_text(''.join(json.dumps(row) + '\n' for row in self.rows), encoding='utf-8')
        self.table.write_text('# Cases\n| ID | Link |\n|---|---|\n' + ''.join(
            '| %s | [record](%s) |\n' % (r['case_id'], r['record']) for r in self.rows), encoding='utf-8')

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, str(SCRIPT), '--library', str(self.library),
                                 '--sessions', str(self.sessions), *args], text=True, capture_output=True)
        output = result.stdout + result.stderr
        for value in [SECRET, 'Traceback', *IDS, str(self.sessions), '.jsonl', 'cloudflare.com']:
            self.assertNotIn(value, output)
        self.assertEqual(result.returncode, code, output)
        if '--snapshot' in args and code == 0:
            self.assertFalse(result.stderr)
            return json.loads(result.stdout)
        if '--json' in args:
            report = json.loads(result.stdout)
            self.assertIs(report['ok'], code == 0)
            return report
        return output

    def test_metadata_only_deduplicates_sessions_and_skips_nested_files(self):
        (self.sessions / SECRET).mkdir()
        (self.sessions / SECRET / (IDS[3] + '.jsonl')).touch()
        (self.sessions / (SECRET + '.jsonl')).touch()
        report = self.cli('--json')
        self.assertEqual([report[k] for k in ('cases', 'cases_with_sessions', 'linked_session_ids',
                                             'matched_sessions', 'missing_sessions', 'local_sessions')],
                         [3, 2, 2, 1, 1, 2])
        self.assertEqual(len(report['candidates']), 1)
        item = report['candidates'][0]
        self.assertEqual(set(item), {'tag', 'date', 'bytes', 'reason'})
        self.assertEqual(item['reason'], 'new')
        self.assertEqual(item['tag'], TAG)
        self.assertEqual(item['bytes'], 1)
        self.assertRegex(item['date'], r'^\d{4}-\d{2}-\d{2}$')
        self.assertIn(TAG, self.cli())

    def test_snapshot_is_one_read_only_fragment_and_does_not_classify(self):
        snap = self.cli('--snapshot', TAG)
        self.assertEqual(snap, {TAG: {'bytes': 1, 'mtime_ns': self.candidate.stat().st_mtime_ns}})
        self.assertFalse(self.baseline.exists())
        self.assertFalse(self.dispositions.exists())
        self.baseline.write_text(json.dumps(snap), encoding='utf-8')
        # A matching baseline alone must not hide a new, unclassified session.
        result = self.cli('--json')
        self.assertEqual(result['candidates'][0]['reason'], 'new')
        self.assertEqual(result['needs_baseline'], [LINKED_TAG])
        self.assertIn(LINKED_TAG, self.cli())
        self.assertEqual(list(self.cli('--json', '--snapshot', LINKED_TAG)), [LINKED_TAG])
        self.assertEqual(json.loads(self.baseline.read_text(encoding='utf-8')), snap)
        self.assertFalse(self.dispositions.exists())

    def test_newly_archived_case_needs_a_baseline_without_scanning_its_content(self):
        self.rows[2]['claude_code_session_id'] = IDS[2]
        self.write_indices()
        report = self.cli('--json', '--audit')
        self.assertEqual(report['candidates'], [])
        self.assertEqual(report['needs_baseline'], sorted([TAG, LINKED_TAG]))
        self.baseline.write_text(json.dumps(self.cli('--snapshot', TAG)), encoding='utf-8')
        self.assertEqual(self.cli('--json')['needs_baseline'], [LINKED_TAG])

    def test_case_finds_only_matching_header_origins_and_handles_shared_sessions(self):
        notes = self.sessions / 'memory'
        notes.mkdir()
        header = '---\nmetadata:\n  originSessionId: %s\n---\n' % IDS[1]
        (notes / (SECRET + '-matter.md')).write_text(header + SECRET, encoding='utf-8')
        (notes / 'unrelated-matter.md').write_text('---\nname: demo\n---\n' + header, encoding='utf-8')
        (notes / 'global.md').write_text(header, encoding='utf-8')
        case = self.rows[1]['case_id']
        result = self.cli('--case', case, '--json')
        self.assertEqual(result['case_id'], case)
        shared, other = result['sources']
        self.assertTrue(shared['shared_session'])
        self.assertTrue(shared['transcript_available'])
        self.assertEqual(shared['memory_tags'], [])
        self.assertFalse(other['transcript_available'])
        self.assertFalse(other['shared_session'])
        self.assertEqual(len(other['memory_tags']), 1)
        self.assertIn(other['memory_tags'][0], self.cli('--case', case))
        self.assertEqual(self.cli('--case', self.rows[2]['case_id'], '--json')['sources'], [])
        self.cli('--case', 'LWC-2026-9999', '--json', code=1)
        self.cli('--case', SECRET, '--json', code=1)
        self.cli('--case', case, '--audit', code=2)

    def test_case_does_not_follow_symlinks_or_guess_origins(self):
        case = self.rows[0]['case_id']
        self.assertEqual(self.cli('--case', case, '--json')['sources'][0]['memory_tags'], [])
        memory = self.sessions / 'memory'
        memory.mkdir()
        (memory / 'test-matter.md').write_text('---\nname: ' + IDS[0] + '\n---\n', encoding='utf-8')
        self.assertEqual(self.cli('--case', case, '--json')['sources'][0]['memory_tags'], [])
        try:
            (memory / 'link-matter.md').symlink_to(self.index)
        except OSError:
            self.skipTest('symlinks unavailable')
        self.cli('--case', case, '--json', code=1)

    def test_invalid_or_absent_snapshot_target_and_audit_conflict(self):
        for tag in (SECRET, TAG.upper(), TAG + 'a', '111111111111'):
            self.cli('--snapshot', tag, code=1)
        self.cli('--audit', '--snapshot', TAG, code=2)
        self.assertFalse(self.baseline.exists())

    def test_changed_linked_and_maintenance_sessions_are_reported_until_reviewed(self):
        self.dispositions.write_text(json.dumps({TAG: 'maintenance'}), encoding='utf-8')
        snapshot = {**self.cli('--snapshot', LINKED_TAG), **self.cli('--snapshot', TAG)}
        self.baseline.write_text(json.dumps(snapshot), encoding='utf-8')
        self.assertEqual(self.cli('--json', '--audit')['candidates'], [])
        self.linked.write_text(SECRET, encoding='utf-8')
        # Changing only the mtime, even backwards, is enough. Preserve ns precision.
        snapshot[TAG]['mtime_ns'] -= 1
        self.baseline.write_text(json.dumps(snapshot), encoding='utf-8')
        result = self.cli('--json')
        self.assertEqual(result['excluded_sessions'], 0)
        self.assertEqual(result['matched_sessions'], 1)
        self.assertEqual({c['tag']: c['reason'] for c in result['candidates']},
                         {TAG: 'changed', LINKED_TAG: 'changed'})
        self.assertIn('changed', self.cli())
        self.assertEqual(json.loads(self.baseline.read_text(encoding='utf-8')), snapshot)
        self.assertEqual(len(self.cli('--json', '--audit', code=1)['candidates']), 2)
        snapshot.update(self.cli('--snapshot', LINKED_TAG))
        snapshot.update(self.cli('--snapshot', TAG))
        self.baseline.write_text(json.dumps(snapshot), encoding='utf-8')
        self.assertEqual(self.cli('--json')['candidates'], [])

    def test_size_only_and_clock_rollback_do_not_silently_skip(self):
        stamp = self.cli('--snapshot', LINKED_TAG)[LINKED_TAG]
        for changes in [{'bytes': stamp['bytes'] + 1}, {'mtime_ns': stamp['mtime_ns'] + 1}]:
            self.baseline.write_text(json.dumps({LINKED_TAG: {**stamp, **changes}}), encoding='utf-8')
            candidates = self.cli('--json')['candidates']
            self.assertEqual({c['tag']: c['reason'] for c in candidates}, {TAG: 'new', LINKED_TAG: 'changed'})

    def test_rejects_invalid_or_ambiguous_baselines(self):
        good = self.cli('--snapshot', TAG)[TAG]
        invalid = [None, [], {SECRET: good}, {TAG: 0}, {TAG: {'bytes': 0}},
                   {TAG: {**good, 'bytes': True}}, {TAG: {**good, 'mtime_ns': -1}},
                   {TAG: {**good, 'mtime_ns': 1.0}}, {TAG: {**good, 'path': SECRET}}]
        for raw in [json.dumps(v) for v in invalid] + ['{"%s":{},"%s":{}}' % (TAG, TAG), SECRET]:
            self.baseline.write_text(raw, encoding='utf-8')
            self.cli('--json', code=1)

    def test_classification_is_explicit_and_precedes_audit(self):
        self.dispositions.write_text(json.dumps({TAG: 'maintenance'}), encoding='utf-8')
        report = self.cli('--json', '--audit')
        self.assertEqual(report['excluded_sessions'], 1)
        self.assertEqual(report['candidates'], [])
        for invalid in ['[]', 'not JSON', json.dumps({TAG: SECRET}), json.dumps({SECRET: 'maintenance'})]:
            self.dispositions.write_text(invalid, encoding='utf-8')
            self.cli('--json', code=1)

    def test_audit_only_returns_counts_and_flags(self):
        url = 'https://private-canary.trycloudflare.com'
        def event(role, kind, **args):
            return json.dumps(dict(type=role, timestamp='2026-12-12T10:15:10Z',
                                   message=dict(content=[dict(type=kind, **args)])))
        events = [event('assistant', 'text', text=SECRET + ' [INTAKE_DECISION]'),
                  event('user', 'tool_result', content='QUESTIONNAIRE_URL=' + url + '\nHTTP_STATUS=200'),
                  event('assistant', 'text', text=url + ' [REVIEW_STATUS]\nindependent_review: skipped')]
        self.candidate.write_text('\n'.join(events), encoding='utf-8')
        result = self.cli('--json', '--audit')
        self.assertEqual(result['candidates'][0]['audit'], dict(intake_visible=True, review_status_visible=True,
                                                                links=1, visible_links=1, hook_notices=0,
                                                                delayed_links=0, intake_before_research='n/a'))
        events.insert(2, event('assistant', 'tool_use', name='WebSearch', input={}))
        self.candidate.write_text('\n'.join(events), encoding='utf-8')
        delayed = self.cli('--json', '--audit')['candidates'][0]['audit']
        self.assertEqual(delayed['delayed_links'], 1)
        self.assertEqual(delayed['intake_before_research'], 'yes')
        self.assertIn(TAG, self.cli('--audit'))

    def test_lack_of_evidence_is_not_a_negative_verdict(self):
        self.candidate.write_text('not JSON ' + SECRET, encoding='utf-8')
        result = self.cli('--json', '--audit', code=1)
        self.assertEqual(result['candidates'][0]['audit'], {'insufficient_evidence': True})
        self.assertIn('证据不足', self.cli('--audit', code=1))

    def test_errors_are_sanitized_and_other_candidates_survive(self):
        other = self.sessions / (IDS[3] + '.jsonl')
        other.write_text(json.dumps(dict(type='assistant', message={
            'content': [{'type': 'text', 'text': SECRET}]})), encoding='utf-8')
        report = self.cli('--json', '--audit', code=1)
        self.assertEqual(len(report['candidates']), 2)
        audit = next(c['audit'] for c in report['candidates'] if c['tag'] == TAG)
        self.assertEqual(audit, {'read_error': True})
        self.assertIn('读取失败', self.cli('--audit', code=1))
        self.cli('--' + SECRET, code=2)

    def test_malformed_rows_and_unsafe_labels_fail_closed(self):
        baseline = self.rows[0].copy()
        for field, value in [('case_id', SECRET), ('record', '../' + SECRET),
                            ('record', self.rows[1]['record']), ('claude_code_session_id', SECRET),
                            ('contains_raw_client_text', 0), ('requires_human_review', 1)]:
            with self.subTest(field=field):
                self.rows[0] = {**baseline, field: value}
                self.write_indices()
                self.cli('--json', code=1)
        for raw in ['null', SECRET, '{}', '{"case_id":"A","case_id":"B"}']:
            self.index.write_text(raw, encoding='utf-8')
            self.cli('--json', code=1)

    def test_duplicate_ids_in_json_or_table_and_invalid_link(self):
        original = self.table.read_text(encoding='utf-8')
        for text in [original + original, original.replace(self.rows[0]['record'], '../' + SECRET),
                     original.replace(self.rows[0]['record'], self.rows[1]['record']), '']:
            self.table.write_text(text, encoding='utf-8')
            self.cli('--json', code=1)
        self.rows.append(self.rows[0])
        self.write_indices()
        self.cli('--json', code=1)

    def test_unrecognized_extra_case_link_is_not_ignored(self):
        with self.table.open('a', encoding='utf-8') as table:
            table.write('| malformed | [extra](cases/' + SECRET + '.md) |\n')
        self.cli('--json', code=1)

    def test_extra_or_missing_record_and_wrong_heading(self):
        extra = self.cases / ('LWC-2026-0004-' + SECRET + '.md')
        extra.touch()
        self.cli('--json', code=1)
        extra.unlink()
        file = self.library / self.rows[0]['record']
        file.write_text('# LWC-2026-0002', encoding='utf-8')
        self.cli('--json', code=1)
        file.unlink()
        self.cli('--json', code=1)
        self.sessions.rename(self.library / 'moved')
        self.cli(code=1)

    def test_symlinks_are_not_followed(self):
        target = self.library / self.rows[0]['record']
        try:
            (self.sessions / (IDS[4] + '.jsonl')).symlink_to(target)
        except OSError:
            self.skipTest('creating test symlinks is unavailable')
        self.cli('--snapshot', hashlib.sha256(IDS[4].encode()).hexdigest()[:12], code=1)
        self.assertEqual(list(self.cli('--snapshot', TAG)), [TAG])
        self.cli('--json', code=1)
        (self.sessions / (IDS[4] + '.jsonl')).unlink()
        old = target.rename(self.library / SECRET)
        target.symlink_to(old)
        self.cli('--json', code=1)


if __name__ == '__main__':
    unittest.main()

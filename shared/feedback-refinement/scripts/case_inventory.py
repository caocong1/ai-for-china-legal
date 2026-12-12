#!/usr/bin/env python3
"""本地只读核对案例索引与 Claude 主会话。默认只取会话文件元数据。

new 表示尚未关联或分类，changed 表示已关联或已分类但与人工保存的基线不同。
needs_baseline 表示已关联或已分类但缺少基线，仅提醒核对，不自动审计内容。
--audit 只在本机检查这些候选的流程事件，不能据此判断是否成案或律师是否认可。
--snapshot 只输出指定标签的 JSON 片段，不更新基线。核对后再逐条合并到
session-baseline.json，保留整数精度，不能直接覆盖整个文件。
--case LWC-YYYY-NNNN 按来源编号核对某案的转录和事项记忆可用性。只检查
会话文件和记忆头部，不输出姓名、文件名、会话编号或原文。
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

CASE = r'LWC-[0-9]{4}-[0-9]{4}'
RECORD = re.compile(r'cases/(' + CASE + r')(?:-[a-zA-Z0-9_-]+)?\.md')
SESSION = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)
TAG = re.compile(r'[0-9a-f]{12}')
PROJECT = Path(__file__).resolve().parents[4] / 'inkstatute-suite'
LIBRARY = PROJECT / 'docs/legal-ops/case-library'
SESSIONS = Path.home() / '.claude/projects' / re.sub(r'[^a-zA-Z0-9]', '-', str(PROJECT))


class InventoryError(Exception):
    """Only fixed messages, validated LWC identifiers and line numbers may be displayed."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Invalid arguments can contain a client directory or an unquoted path.
        super().error('参数无效，使用 --help 查看用法')


def _check(condition, message):
    if not condition:
        raise InventoryError(message)


def _object(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs), 'JSON 中存在重复字段')
    return obj


def _read(path):
    _check(not path.is_symlink() and path.is_file(), '索引或分类文件缺失或类型不合法')
    return path.read_text(encoding='utf-8-sig')


def _records(library):
    records = {}
    linked = {}
    for number, line in enumerate(_read(library / 'index.jsonl').splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line, object_pairs_hook=_object)
        _check(isinstance(row, dict), '索引第 %d 行应为对象' % number)
        key = row.get('case_id')
        _check(isinstance(key, str) and re.fullmatch(CASE, key), '索引第 %d 行编号异常' % number)
        _check(key not in records, key + ' 重复登记')
        _check(row.get('contains_raw_client_text') is False and row.get('requires_human_review') is True,
               key + ' 缺少有效脱敏或人审标记')
        record = row.get('record')
        match = isinstance(record, str) and RECORD.fullmatch(record)
        _check(match and match[1] == key, key + ' 记录路径异常')
        records[key] = record

        # A single case may span several sessions. One session may cover multiple cases.
        ids = row.get('claude_code_session_id')
        if ids is not None:
            ids = ids if isinstance(ids, list) else [ids]
            _check(all(isinstance(s, str) and SESSION.fullmatch(s) for s in ids), key + ' 会话编号异常')
            if ids:
                linked[key] = {s.lower() for s in ids}
    return records, linked


def _check_files(library, records):
    table = {}
    for number, line in enumerate(_read(library / 'INDEX.md').splitlines(), 1):
        if not re.match(r'^\s*\|\s*LWC-', line) and '](cases/' not in line:
            continue
        match = re.match(r'^\s*\|\s*(' + CASE + r')\s*\|', line)
        _check(match, '表格第 %d 行编号异常' % number)
        key = match[1]
        _check(key not in table, key + ' 表格重复')
        links = re.findall(r'\]\(([^)]*)\)', line)
        _check(len(links) == 1 and records.get(key) == links[0], key + ' 表格链接异常')
        table[key] = links[0]
    _check(table == records, '表格与索引的案例编号不一致')

    cases = library / 'cases'
    _check(not cases.is_symlink() and cases.is_dir(), '案例目录缺失或类型不合法')
    files = {}
    for path in cases.iterdir():
        if path.name == '.DS_Store':
            continue
        record = 'cases/' + path.name
        match = RECORD.fullmatch(record)
        _check(match and not path.is_symlink() and path.is_file(), '存在非法案例文件或链接')
        key = match[1]
        _check(key not in files and records.get(key) == record, key + ' 案例文件重复或未登记')
        with path.open(encoding='utf-8-sig') as source:
            _check(re.match(r'^#\s+' + key + r'(?![0-9])', source.readline(512)), key + ' 标题编号不匹配')
        files[key] = record
    _check(files == records, '案例文件缺失')


def _session_map(path, valid):
    if not path.exists() and not path.is_symlink():
        return {}
    obj = json.loads(_read(path), object_pairs_hook=_object)
    _check(isinstance(obj, dict) and all(TAG.fullmatch(tag) and valid(value) for tag, value in obj.items()),
           '会话分类或基线格式异常')
    return obj


def _valid_stamp(value):
    return (isinstance(value, dict) and set(value) == {'bytes', 'mtime_ns'}
            and all(type(n) is int and n >= 0 for n in value.values()))


def _sessions(directory, selected=None):
    _check(not directory.is_symlink() and directory.is_dir(), '会话目录不可用')
    tags = set()
    for path in directory.iterdir():
        if path.suffix != '.jsonl' or not SESSION.fullmatch(path.stem):
            continue
        tag = hashlib.sha256(path.stem.encode()).hexdigest()[:12]
        if selected is not None and selected != tag:
            continue
        _check(tag not in tags, '会话标签不唯一')
        tags.add(tag)
        _check(not path.is_symlink() and path.is_file(), '主会话文件类型异常')
        stat = path.stat()
        yield path, tag, dict(bytes=stat.st_size, mtime_ns=stat.st_mtime_ns)


def snapshot(sessions, tag):
    """Read one selected file's metadata only, without changing the review baseline."""
    _check(TAG.fullmatch(tag), '标签应为 12 位小写十六进制数')
    matches = list(_sessions(sessions, tag))
    _check(len(matches) == 1, '没有与该标签对应的本地主会话')
    return {tag: matches[0][2]}


def _audit(path):
    import intake_audit
    try:
        first, links, *_ = intake_audit.audit(str(path))
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        return {'read_error': True}
    if first.get('insufficient_evidence'):
        return {'insufficient_evidence': True}
    before = intake_audit.before(first.get('intake_block'), first.get('research'))
    return dict(intake_visible='intake_block' in first,
                intake_before_research=before if 'research' in first else 'n/a',
                review_status_visible='review' in first, links=len(links),
                visible_links=sum(k['text'] is not None for k in links.values()),
                hook_notices=sum(bool(k.get('notice')) for k in links.values()),
                delayed_links=sum(k['text'] is not None and k['tools'] > 0 for k in links.values()))


def _origin(note):
    # Only accept one well-formed metadata entry before the closing delimiter.
    # Never match identifiers quoted by the note's body.
    origin = None
    with note.open(encoding='utf-8-sig') as stream:
        if stream.readline(16).strip() != '---':
            return None
        for _ in range(48):
            line = stream.readline(1025)
            if not line or len(line) > 1024:
                break
            if line.rstrip() == '---':
                return origin
            if line.lstrip().startswith('originSessionId:'):
                value = line.split(':', 1)[1].strip()
                if origin or not SESSION.fullmatch(value):
                    return None
                origin = value.lower()
    return None


def case_sources(library, sessions, case_id):
    """Report exact origin matches. One conversation may have several associated cases."""
    _check(not library.is_symlink() and library.is_dir(), '案例库目录不可用')
    records, linked = _records(library)
    _check(case_id in records, '未找到指定案例')
    ids = linked.get(case_id, set())
    if not ids:
        return dict(ok=True, case_id=case_id, sources=[])
    local = {p.stem.lower() for p, _, _ in _sessions(sessions)}
    memory = sessions / 'memory'
    tags = {sid: [] for sid in ids}
    _check(not memory.is_symlink(), '记忆目录不能是链接')
    if memory.exists():
        _check(memory.is_dir(), '记忆目录类型异常')
        for note in memory.glob('*-matter.md'):
            _check(not note.is_symlink() and note.is_file(), '事项记忆类型异常')
            sid = _origin(note)
            if sid in ids:
                tags[sid].append(hashlib.sha256(note.name.encode()).hexdigest()[:12])
    sources = [dict(tag=hashlib.sha256(sid.encode()).hexdigest()[:12],
                    transcript_available=sid in local, memory_tags=sorted(tags[sid]),
                    shared_session=sum(sid in others for others in linked.values()) > 1)
               for sid in sorted(ids)]
    return dict(ok=True, case_id=case_id, sources=sources)


def inventory(library, sessions, audit=False):
    """Return identifiers' counts and pseudonymous candidate metadata only."""
    _check(not library.is_symlink() and library.is_dir(), '案例库目录不可用')
    records, associations = _records(library)
    linked = set().union(*associations.values())
    _check_files(library, records)
    dispositions = _session_map(library / 'session-dispositions.json', lambda v: v == 'maintenance')
    baseline = _session_map(library / 'session-baseline.json', _valid_stamp)
    local = set()
    candidates = []
    needs_baseline = []
    excluded = 0
    for path, tag, stamp in _sessions(sessions):
        key = path.stem.lower()
        _check(key not in local, '主会话编号重复')
        local.add(key)
        known = key in linked or tag in dispositions
        if known and (tag not in baseline or baseline[tag] == stamp):
            if tag not in baseline:
                needs_baseline.append(tag)
            excluded += key not in linked
            continue
        day = datetime.fromtimestamp(stamp['mtime_ns'] // 1_000_000_000).date().isoformat()
        item = dict(tag=tag, date=day, bytes=stamp['bytes'], reason='changed' if known else 'new')
        if audit:
            item['audit'] = _audit(path)
        candidates.append(item)
    ok = not any('read_error' in c.get('audit', {}) or 'insufficient_evidence' in c.get('audit', {})
                 for c in candidates)
    return dict(ok=ok, cases=len(records), cases_with_sessions=len(associations), linked_session_ids=len(linked),
                matched_sessions=len(linked & local), missing_sessions=len(linked - local),
                local_sessions=len(local), excluded_sessions=excluded,
                needs_baseline=sorted(needs_baseline),
                candidates=sorted(candidates, key=lambda c: (c['date'], c['tag'])))


def _report(result):
    if 'error' in result:
        print('清点失败：' + result['error'])
        return
    if 'sources' in result:
        print(result['case_id'], '关联主会话数', len(result['sources']))
        for src in result['sources']:
            print(src['tag'], '有转录' if src['transcript_available'] else '本机未找到转录',
                  '事项记忆标签', ', '.join(src['memory_tags']) or '未匹配',
                  '多案共用，须逐案核对' if src['shared_session'] else '')
        return
    print('案例 {cases}，有关联的案例 {cases_with_sessions}，去重会话 {linked_session_ids}，'
          '本机匹配 {matched_sessions}，未找到 {missing_sessions}。'.format(**result))
    print('本地主会话 {local_sessions}，已分类排除 {excluded_sessions}，待核对 {count}。'.format(
        count=len(result['candidates']), **result))
    if result['needs_baseline']:
        print('以下会话未建立增量基线，核实后逐条记录：', ', '.join(result['needs_baseline']))
    for item in result['candidates']:
        detail = item.get('audit', {})
        if detail.get('insufficient_evidence'):
            flags = '证据不足'
        elif detail.get('read_error'):
            flags = '审计读取失败'
        else:
            flags = ' '.join('%s=%s' % pair for pair in detail.items())
        print('{date} {tag} {reason} {bytes} B'.format(**item), flags)


def main(argv=None):
    parser = _Parser(description=__doc__, prog='case_inventory.py', allow_abbrev=False)
    parser.add_argument('--library', type=Path, default=LIBRARY)
    parser.add_argument('--sessions', type=Path, default=SESSIONS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--audit', action='store_true', help='仅在本机检查候选会话的流程事件')
    mode.add_argument('--snapshot', metavar='TAG', help='仅输出一个已选会话的基线片段')
    mode.add_argument('--case', metavar='LWC-ID', help='只核对该案来源可用性，不展示原文')
    parser.add_argument('--json', action='store_true', help='输出 JSON')
    args = parser.parse_args(argv)
    try:
        if args.snapshot is not None:
            print(json.dumps(snapshot(args.sessions, args.snapshot)))
            return 0
        if args.case is not None:
            result = case_sources(args.library, args.sessions, args.case)
        else:
            result = inventory(args.library, args.sessions, args.audit)
    except InventoryError as exc:
        result = dict(ok=False, error=str(exc))
    except (OSError, ValueError, OverflowError, RecursionError, ImportError):
        result = dict(ok=False, error='文件读取或解析失败，请核对输入和工具版本')
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        _report(result)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.exit(main())

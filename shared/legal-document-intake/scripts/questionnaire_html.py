#!/usr/bin/env python3
"""Build a fill-in web questionnaire (one self-contained HTML file) from a JSON spec.

Usage:
  questionnaire_html.py <spec.json> <out.html> [--forbid-file <words.txt>]

The lawyer opens the page, ticks or types answers, taps 「生成回复文字」 and copies a
numbered reply (「1．B. ……」) into WeChat. The page stores nothing and sends nothing.

Spec (UTF-8 JSON):
{
  "title": "××项目法律备忘录待确认问题",            # page heading
  "subtitle": "致承办律师｜2026-11-05｜建议确认 2 题……",
  "reply_header": "【××项目问卷答复】",              # first line of the reply, followed by 「（共 N 题）」
  "notes": ["代称：A公司＝委托方；……"],              # optional lines under the fill-in instructions
  "sections": [
    {"heading": "建议确认", "questions": [
      {"id": 1, "kind": "choice", "tier": "should",    # tier: must | should
       "title": "短标题", "who": "客户可答",            # who: optional
       "text": "问题一句话", "background": "……", "impact": "……",
       "options": ["A. ……", "B. ……"], "recommended": "A",   # recommended: optional
       "if_unanswered": "正文写条件句", "note_placeholder": "补充说明（可不填）"}
    ]},
    {"heading": "可按默认处理", "questions": [{"id": 3, "kind": "default", "title": "……", "default": "默认：……"}]},
    {"heading": "请提供的材料", "questions": [{"id": 7, "kind": "material", "title": "文件名称", "purpose": "用途：……"}]},
    {"heading": "我们对材料的理解（如有误请指出）", "questions": [{"id": 12, "kind": "check", "text": "……"}]},
    {"heading": "其他", "questions": [{"id": 13, "kind": "text", "title": "……", "text": "……"}]}
  ]
}

Kinds and reply lines:
  choice    radio options; unanswered → 「未答（必须确认）」 (tier must), 「未答（按推荐 X）」, or 「未答（按未答复时处理）」
  default   「同意默认」 preselected / 「不同意或调整」
  material  「可提供」 / 「无」 / 「需问客户」
  check     「无误」 preselected / 「有误」
  text      free text only
Every question also has a one-line note box; a filled note is appended as 「｜note」.

Next to the page the script writes <out>.handover.txt: the message for the operator, with the
link left as <QUESTIONNAIRE_URL>, the code-name lines from "notes", the question counts by tier
and a line the operator can forward to the lawyer. serve_questionnaire.sh start fills in the link
and prints it once the page answers 200.

--forbid-file: one word per line (real party names, certificate numbers, people). The build
fails if any appears in the page. Keep that file local; it is the reverse of the code-name legend.
The build also fails on mobile numbers, 18-digit ID / credit-code strings and e-mail addresses.
"""
import html
import json
import re
import sys

KINDS = {'choice', 'default', 'material', 'check', 'text'}
AUTO_OPTIONS = {
    'default': [('同意默认', True), ('不同意或调整', False)],
    'material': [('可提供', False), ('无', False), ('需问客户', False)],
    'check': [('无误', True), ('有误', False)],
}
SENSITIVE = [
    (re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)'), 'mobile number'),
    (re.compile(r'(?<![0-9A-Z])[0-9A-Z]{18}(?![0-9A-Z])'), '18-character ID or credit code'),
    (re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+'), 'e-mail address'),
]

CSS = """
:root { --ink:#1f2328; --muted:#5b6470; --line:#d8dde3; --accent:#8a1c1c; --bg:#f6f7f9; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
       font: 16px/1.65 -apple-system, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif; }
main { max-width: 760px; margin: 0 auto; padding: 20px 16px 120px; }
h1 { font-size: 20px; margin: 8px 0 4px; }
.sub { color: var(--muted); font-size: 14px; margin-bottom: 16px; }
.note { background:#fff; border:1px solid var(--line); border-radius:8px; padding:12px 14px; font-size:14px; color:var(--muted); }
.note b { color: var(--ink); }
h2 { font-size: 17px; margin: 28px 0 10px; padding-bottom: 6px; border-bottom: 2px solid var(--accent); }
.q { background:#fff; border:1px solid var(--line); border-radius:8px; padding:14px; margin: 12px 0; }
.q .t { font-weight: 600; margin-bottom: 6px; }
.q .who { font-weight: 400; font-size: 13px; color: var(--accent); }
.q p { margin: 6px 0; font-size: 15px; }
.q p.k { color: var(--muted); }
.q p.k b { color: var(--ink); font-weight: 600; }
label.opt { display:flex; gap:10px; align-items:flex-start; padding:9px 10px; margin:6px 0;
            border:1px solid var(--line); border-radius:6px; cursor:pointer; }
label.opt input { margin-top: 5px; transform: scale(1.2); }
label.opt:has(input:checked) { border-color: var(--accent); background:#fbf3f3; }
.rec { color: var(--accent); font-size: 13px; }
textarea, input[type=text] { width:100%; font: inherit; font-size: 15px; padding:8px 10px;
            border:1px solid var(--line); border-radius:6px; margin-top:6px; }
textarea { min-height: 60px; resize: vertical; }
.row { display:flex; flex-wrap:wrap; gap:6px; margin-top:6px; }
.row label.opt { flex: 1 1 140px; margin: 0; }
.bar { position: fixed; left:0; right:0; bottom:0; background:#fff; border-top:1px solid var(--line);
       padding: 10px 16px; display:flex; justify-content:center; }
button { font: inherit; font-weight:600; padding: 10px 22px; border-radius: 8px; border: 0;
         background: var(--accent); color:#fff; cursor:pointer; }
button.ghost { background:#fff; color: var(--accent); border:1px solid var(--accent); }
#out, #outh { display:none; }
#reply { min-height: 260px; font-size: 14px; }
.ok { color:#1a7f37; font-size: 14px; margin-left: 10px; }
"""

JS = """
(function () {
  function val(n) { var e = document.querySelector('input[name="' + n + '"]:checked'); return e ? e.value : ''; }
  function note(n) { var e = document.querySelector('[name="' + n + '"]'); return e ? e.value.trim() : ''; }
  document.getElementById('gen').addEventListener('click', function () {
    var qs = document.querySelectorAll('.q');
    // Same count as the handover message: questions exclude material requests (LWC-2026-0024, 0025).
    var mat = document.querySelectorAll('.q[data-kind="material"]').length;
    var parts = [REPLY_HEADER + '（共 ' + (qs.length - mat) + ' 题' + (mat ? '，另需材料 ' + mat + ' 项' : '') + '）'];
    qs.forEach(function (q) {
      var id = q.getAttribute('data-id'), kind = q.getAttribute('data-kind');
      var head = q.getAttribute('data-head');
      if (head) parts.push('— ' + head + ' —');
      var v = kind === 'text' ? '' : val('q' + id), n = note('q' + id + 'note'), s;
      if (kind === 'text') s = n || '未答';
      else if (v) s = v;
      else if (kind === 'choice') {
        if (q.getAttribute('data-tier') === 'must') s = '未答（必须确认）';
        else s = q.getAttribute('data-rec') ? '未答（按推荐 ' + q.getAttribute('data-rec') + '）' : '未答（按未答复时处理）';
      } else s = '未答';
      parts.push(id + '．' + s + (kind !== 'text' && n ? '｜' + n : ''));
    });
    document.getElementById('reply').value = parts.join('\\n');
    document.getElementById('out').style.display = 'block';
    var h = document.getElementById('outh'); h.style.display = 'block'; h.scrollIntoView({ behavior: 'smooth' });
  });
  document.getElementById('copy').addEventListener('click', function () {
    var box = document.getElementById('reply'), ok = document.getElementById('ok');
    function done() { ok.textContent = '已复制，可粘贴到微信'; }
    function legacy() { box.removeAttribute('readonly'); box.select(); document.execCommand('copy'); box.setAttribute('readonly', ''); done(); }
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(box.value).then(done, legacy);
    else legacy();
  });
})();
"""


def e(s):
    return html.escape(str(s), quote=True)


def option_key(opt):
    m = re.match(r'\s*([A-Z])[.．、]', opt)
    return m.group(1) if m else None


def fail(msg):
    sys.exit('questionnaire_html: ' + msg)


def check_spec(spec):
    ids = []
    for sec in spec.get('sections', []):
        if not sec.get('questions'):
            fail('empty section: %s' % sec.get('heading'))
        for q in sec['questions']:
            if q.get('kind') not in KINDS:
                fail('question %s: unknown kind %r' % (q.get('id'), q.get('kind')))
            ids.append(q.get('id'))
            if q['kind'] == 'choice':
                if q.get('tier') not in ('must', 'should'):
                    fail('question %s: choice needs tier must|should' % q['id'])
                opts = q.get('options') or []
                if len(opts) < 2:
                    fail('question %s: choice needs 2+ options' % q['id'])
                keys = [option_key(o) for o in opts]
                if None in keys or len(set(keys)) != len(keys):
                    fail('question %s: options must start with distinct letters like "A. "' % q['id'])
                if q.get('recommended') and q['recommended'] not in keys:
                    fail('question %s: recommended %r not among options' % (q['id'], q['recommended']))
            if q['kind'] == 'default' and not q.get('default'):
                fail('question %s: default kind needs "default"' % q['id'])
    if ids != list(range(1, len(ids) + 1)):
        fail('question ids must run 1..N without gaps, got %s' % ids)
    for k in ('title', 'reply_header'):
        if not spec.get(k):
            fail('spec needs "%s"' % k)


def radio(qid, value, label, checked=False, extra=''):
    return ('<label class="opt"><input type="radio" name="q%s" value="%s"%s><span>%s%s</span></label>'
            % (qid, e(value), ' checked' if checked else '', e(label), extra))


def render_question(q, head):
    qid, kind = q['id'], q['kind']
    attrs = 'data-id="%s" data-kind="%s"' % (qid, kind)
    if head:
        attrs += ' data-head="%s"' % e(head)
    if kind == 'choice':
        attrs += ' data-tier="%s"' % q['tier']
        if q.get('recommended'):
            attrs += ' data-rec="%s"' % e(q['recommended'])
    out = ['<div class="q" %s>' % attrs]
    title = '%s．' % qid + ('【%s】' % e(q['title']) if q.get('title') else '')
    if q.get('who'):
        title += '<span class="who">（%s）</span>' % e(q['who'])
    out.append('<div class="t">%s</div>' % title)
    if q.get('text'):
        out.append('<p>%s</p>' % e(q['text']))
    for key, label in (('background', '背景'), ('impact', '影响'), ('purpose', '用途')):
        if q.get(key):
            body = q[key]
            if body.startswith(label + '：'):
                body = body[len(label) + 1:]
            out.append('<p class="k"><b>%s：</b>%s</p>' % (label, e(body)))
    if kind == 'default':
        out.append('<p>%s</p>' % e(q['default']))
    if kind == 'choice':
        for opt in q['options']:
            rec = ' <span class="rec">（推荐）</span>' if option_key(opt) == q.get('recommended') else ''
            out.append(radio(qid, opt, opt, extra=rec))
    elif kind in AUTO_OPTIONS:
        out.append('<div class="row">' + ''.join(radio(qid, lab, lab, chk) for lab, chk in AUTO_OPTIONS[kind]) + '</div>')
    placeholder = q.get('note_placeholder') or ('请填写' if kind == 'text' else '补充说明（可不填）')
    if kind == 'text':
        out.append('<textarea name="q%snote" placeholder="%s"></textarea>' % (qid, e(placeholder)))
    else:
        out.append('<input type="text" name="q%snote" placeholder="%s">' % (qid, e(placeholder)))
    if kind == 'choice':
        if q['tier'] == 'must':
            out.append('<p class="k">必须确认：未答复前，受影响的部分暂不定稿。</p>')
        elif q.get('if_unanswered'):
            out.append('<p class="k">未答复时：%s</p>' % e(q['if_unanswered']))
    out.append('</div>')
    return '\n'.join(out)


def render(spec):
    body = ['<h1>%s</h1>' % e(spec['title'])]
    if spec.get('subtitle'):
        body.append('<div class="sub">%s</div>' % e(spec['subtitle']))
    notes = ['<b>填写方式：</b>勾选或填写后，点底部「生成回复文字」，复制文字微信发回即可。页面不保存、不上传任何内容。'
             '「可按默认」的题不改即按默认处理；建议确认题不答的，按推荐或「未答复时」处理。']
    notes += [e(n) for n in spec.get('notes', [])]
    body.append('<div class="note">%s</div>' % '<br>'.join(notes))
    for sec in spec['sections']:
        body.append('<h2>%s</h2>' % e(sec['heading']))
        for i, q in enumerate(sec['questions']):
            body.append(render_question(q, sec['heading'] if i == 0 else ''))
    body.append('<h2 id="outh">生成的回复文字</h2><div id="out"><textarea id="reply" readonly></textarea>'
                '<div style="margin-top:10px"><button type="button" class="ghost" id="copy">复制文字</button>'
                '<span class="ok" id="ok"></span></div></div>')
    js = JS.replace('REPLY_HEADER', json.dumps(spec['reply_header'], ensure_ascii=False))
    return ('<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<meta name="robots" content="noindex, nofollow">\n<title>待确认问题清单</title>\n'
            '<style>%s</style>\n</head>\n<body>\n<main>\n%s\n</main>\n'
            '<div class="bar"><button type="button" id="gen">生成回复文字</button></div>\n'
            '<script>%s</script>\n</body>\n</html>\n') % (CSS, '\n'.join(body), js)


def check_private(page, forbid):
    text = re.sub(r'<[^>]+>', ' ', page)
    hits = [w for w in forbid if w and w in page]
    for rx, what in SENSITIVE:
        hits += ['%s: %s' % (what, m) for m in rx.findall(text)]
    if hits:
        fail('page contains words that should not leave the machine: %s' % ', '.join(hits))


def handover(spec):
    """Operator message (questionnaire-mode.md section 5); the link stays a placeholder."""
    qs = [q for sec in spec['sections'] for q in sec['questions']]
    tier = lambda q: q['tier'] if q['kind'] == 'choice' else q['kind']
    count = {k: sum(1 for q in qs if tier(q) == k) for k in ('must', 'should', 'default', 'check', 'text', 'material')}
    asked = len(qs) - count['material']
    parts = ['%s %d' % (label, count[k]) for k, label in
             (('must', '必须确认'), ('should', '建议确认'), ('default', '可按默认'),
              ('check', '理解核对'), ('text', '其他')) if count[k]]
    size = '共 %d 题（%s）' % (asked, '、'.join(parts))
    if count['material']:
        size += '，另需材料 %d 项' % count['material']
    must = ['第 %s 题【%s】' % (q['id'], q.get('title') or '') for q in qs if tier(q) == 'must']
    size += '。必须确认：%s。' % '、'.join(must) if must else '。'
    legend = [n for n in spec.get('notes', []) if n.startswith('代称')]
    legend = '页面用代称：%s。页面不保存、不上传内容。' % '；'.join(n.split('：', 1)[-1].rstrip('。；') for n in legend) \
        if legend else '页面不保存、不上传内容。'
    lines = ['<QUESTIONNAIRE_URL>', '问卷已生成，链接可以访问（临时链接，收到答复后关闭）。', legend, size, '',
             '可转发律师：',
             '「您好，开始起草前有 %d 个问题想请您确认%s。打开链接勾选后点"生成回复文字"，复制发我即可；'
             '默认题不改就按默认处理。」' % (asked, '，其中%s必须确认' % '、'.join(m.split('【')[0] for m in must) if must else '')]
    return '\n'.join(lines) + '\n'


def main(argv):
    if len(argv) not in (3, 5) or (len(argv) == 5 and argv[3] != '--forbid-file'):
        sys.exit(__doc__)
    spec = json.load(open(argv[1], encoding='utf-8'))
    check_spec(spec)
    page = render(spec)
    forbid = []
    if len(argv) == 5:
        forbid = [l.strip() for l in open(argv[4], encoding='utf-8') if l.strip() and not l.startswith('#')]
    check_private(page, forbid)
    open(argv[2], 'w', encoding='utf-8').write(page)
    draft = re.sub(r'\.html?$', '', argv[2]) + '.handover.txt'
    open(draft, 'w', encoding='utf-8').write(handover(spec))
    n = sum(len(s['questions']) for s in spec['sections'])
    print('wrote %s (%d questions) and %s' % (argv[2], n, draft))


if __name__ == '__main__':
    main(sys.argv)

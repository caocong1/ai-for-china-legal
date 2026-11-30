#!/usr/bin/env python3
"""PostToolUse hook (matcher "Bash"): show a questionnaire link to the operator the moment it answers 200.

Why: in 6 of the 7 questionnaire sessions audited on 2026-11-30, the model's first output after
HTTP_STATUS=200 was a progress update (a thinking block). Claude Code shows the operator only a
short summary of a progress update, marked "· summary", and none of 398 such summaries carried a
link. The link stayed in the collapsed Bash output.

Input (stdin): the documented PostToolUse JSON (tool_name, tool_input, tool_response; for Bash,
tool_response is an object with stdout and stderr, or a string for a failed call).
Output (stdout), only when the Bash output reports a live questionnaire link
(QUESTIONNAIRE_URL= with HTTP_STATUS=200, or "<url> 200" from status):
  systemMessage                          shown to the operator in the session
  hookSpecificOutput.additionalContext   read by the model next to the tool result
Installed from the frontmatter of ../SKILL.md, so it runs only in sessions that invoked the
intake skill. Otherwise prints nothing. Always exits 0 and never blocks. Python standard library only.

Reference: https://code.claude.com/docs/en/hooks (JSON output; PostToolUse input and decision control).
"""
import json
import re
import sys

URL = r'https://[a-z0-9-]+\.trycloudflare\.com'


def live_links(text):
    """Links the output reports as answering 200 and not stopped later in the same output."""
    ok = bool(re.search(r'HTTP_STATUS=200\b', text))
    found = []
    for line in text.splitlines():
        line = line.strip()
        if line == 'stopped':
            found = []
            continue
        m = re.match(r'QUESTIONNAIRE_URL=(%s)' % URL, line)
        if m and ok:
            found.append(m.group(1))
        m = re.match(r'(%s)/?[ \t]+200\b' % URL, line)
        if m:
            found.append(m.group(1))
    return list(dict.fromkeys(found))


def response_text(resp):
    if isinstance(resp, dict):
        return '\n'.join(str(resp.get(k) or '') for k in ('stdout', 'stderr'))
    return str(resp or '')


def notice(url):
    context = ('Questionnaire link %s answered HTTP 200. Claude Code showed it to the operator as a hook '
               'notice. The operator reads text blocks; a progress update reaches the operator only as a '
               'summary without links. Per legal-document-intake 必做三件事 item 2, the handover is a text '
               'reply whose first line is this link, sent before the next tool call.' % url)
    return {
        'systemMessage': '问卷已生成，链接可以访问：\n%s' % url,
        'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': context},
    }


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(data, dict) or data.get('tool_name') != 'Bash':
        return 0
    links = live_links(response_text(data.get('tool_response')))
    if links:
        print(json.dumps(notice(links[-1]), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())

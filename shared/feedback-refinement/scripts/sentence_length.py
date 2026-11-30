#!/usr/bin/env python3
"""Sentence-length check for a client memo or opinion (document-delivery-qa.md 5.5).

Usage: sentence_length.py <file.docx|file.txt> [--limit 60] [--author <name>]

Reads the body paragraphs of the DOCX (tables, footnotes and headings are skipped), or the lines of
a plain-text file, splits them into sentences at 。；！？, and prints: body characters, sentence
count, average and median length, and every sentence longer than the limit. Target for client
text: average within 40 characters; check each sentence over 60.
--author counts only text inserted as tracked changes (w:ins) by that author, so a revision round
on the lawyer's own draft can be measured apart from her text (LWC-2026-0025).
Python standard library only.
"""
import re
import sys
import zipfile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def body_paragraphs(path, author=None):
    if not path.lower().endswith('.docx'):
        with open(path, encoding='utf-8', errors='ignore') as f:
            for line in f:
                text = re.sub(r'\s', '', line)
                if text:
                    yield text
        return
    xml = zipfile.ZipFile(path).read('word/document.xml').decode('utf-8')
    body = xml[xml.index('<w:body>'):]
    body = re.sub(r'<w:tbl>.*?</w:tbl>', '', body, flags=re.S)   # tables
    for p in re.findall(r'<w:p[ >].*?</w:p>', body, flags=re.S):
        if author is not None:
            ins = re.findall(r'<w:ins [^>]*w:author="%s"[^>]*>(.*?)</w:ins>' % re.escape(author), p, flags=re.S)
            p = ''.join(ins)
        else:
            p = re.sub(r'<w:del [^>]*>.*?</w:del>', '', p, flags=re.S)   # deleted text is not body
        text = ''.join(re.findall(r'<w:t(?: [^>]*)?>([^<]*)</w:t>', p))
        text = re.sub(r'\s', '', text)
        if text:
            yield text


def is_heading(text):
    # 「一、出具依据」「（一）关于……」「1、……」 without a full stop
    return not re.search(r'[。；！？]', text) and len(text) <= 40


def option(argv, name, default=None):
    if name in argv:
        i = argv.index(name)
        if i + 1 >= len(argv):
            sys.exit(__doc__)
        return argv[i + 1]
    return default


def main(argv):
    if len(argv) == 2 and argv[1] in ('-h', '--help'):
        print(__doc__.strip())
        sys.exit(0)
    if len(argv) < 2 or argv[1].startswith('--'):
        sys.exit(__doc__)
    limit = int(option(argv, '--limit', 60))
    author = option(argv, '--author')
    if author is not None and not argv[1].lower().endswith('.docx'):
        sys.exit('--author needs a .docx (tracked changes)')
    sentences, chars = [], 0
    for text in body_paragraphs(argv[1], author):
        if is_heading(text):
            continue
        chars += len(text)
        text = re.sub(r'^[0-9]+[.．、]|^（[0-9一二三四五六七八九十]+）', '', text)
        sentences += [s for s in re.split(r'(?<=[。；！？])', text) if len(s) > 4]
    if not sentences:
        sys.exit('no body text found')
    lengths = sorted(len(s) for s in sentences)
    print('body %d chars, %d sentences, average %.0f, median %d'
          % (chars, len(sentences), sum(lengths) / len(lengths), lengths[len(lengths) // 2]))
    long = [s for s in sentences if len(s) > limit]
    print('%d sentences over %d characters%s' % (len(long), limit, ':' if long else ''))
    for s in long:
        print('  [%d] %s' % (len(s), s))


if __name__ == '__main__':
    main(sys.argv)

#!/usr/bin/env python3
"""逐字核对成稿里的引文：把「」“”内的引文与已落盘的官方原文比对（仅用 Python 标准库）。

用法：python3 quote_check.py <成稿.docx|.md|.txt> <原文文件或目录> [更多原文 ...] [--min 8]

- 成稿：DOCX 读正文与脚注；其他格式按 UTF-8 文本读。
- 原文：.txt / .md / .html / .htm / .docx，目录递归读取。HTML 去标签后比对。
- 比对前统一去掉空白和各种引号，全角数字、字母与标点统一为半角（PDF 文字层常见）；引文里有「……」的按节略处理：
  各片段须按顺序出现在同一份原文里。
- 少于 --min 个字（默认 8 字）的引号内容视为术语或简称，不比对。

输出：每条未在原文中找到的引文（位置、引文前 60 字），最后一行是统计。
找不到不等于引错：可能是原文没落盘、版本不同或引文是客户材料原话。逐条人工判断，
引错的改正，原文未落盘的补抓官方原文后重跑（`../references/source-policy.md` 第 1 条）。
"""
import html
import os
import re
import sys
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
QUOTE_RE = re.compile(r"「([^「」]{1,600})」|“([^“”]{1,600})”")
ELLIPSIS_RE = re.compile(r"…+|\.{3,}|⋯+")
PUNCT = str.maketrans({
    "，": ",", "。": ".", "；": ";", "：": ":", "？": "?", "！": "!",
    "（": "(", "）": ")", "〔": "(", "〕": ")", "［": "[", "］": "]", "【": "[", "】": "]", "、": ",",
    "‘": None, "’": None, "“": None, "”": None, "「": None, "」": None, "『": None, "』": None,
    "'": None, '"': None, "　": None,
})


def norm(text):
    text = unicodedata.normalize("NFKC", text).translate(PUNCT)
    return re.sub(r"\s+", "", text)


def docx_paragraphs(path):
    """(位置, 文本)：正文段落与脚注。"""
    out = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for part, label in (("word/document.xml", "正文"), ("word/footnotes.xml", "脚注")):
            if part not in names:
                continue
            root = ET.fromstring(z.read(part))
            n = 0
            for p in root.iter(W + "p"):
                text = "".join(t.text or "" for t in p.iter(W + "t"))
                if text.strip():
                    n += 1
                    out.append((f"{label}第{n}段", text))
    return out


def text_paragraphs(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        return [(f"第{i}行", line) for i, line in enumerate(f, 1) if line.strip()]


def source_text(path):
    low = path.lower()
    if low.endswith(".docx"):
        return "\n".join(t for _, t in docx_paragraphs(path))
    with open(path, encoding="utf-8", errors="ignore") as f:
        raw = f.read()
    if low.endswith((".html", ".htm")):
        raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", raw)
        raw = html.unescape(re.sub(r"<[^>]+>", "\n", raw))
    return raw


def load_sources(paths):
    exts = (".txt", ".md", ".html", ".htm", ".docx")
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                files += [os.path.join(root, n) for n in sorted(names) if n.lower().endswith(exts)]
        elif os.path.isfile(p):
            files.append(p)
    return [(f, norm(source_text(f))) for f in files]


def found(quote, sources):
    parts = [norm(x) for x in ELLIPSIS_RE.split(quote)]
    parts = [x for x in parts if x]
    if not parts:
        return True
    for _, text in sources:
        pos = 0
        for part in parts:
            i = text.find(part, pos)
            if i < 0:
                break
            pos = i + len(part)
        else:
            return True
    return False


def main(argv):
    args, min_len = [], 8
    i = 0
    while i < len(argv):
        if argv[i] == "--min" and i + 1 < len(argv):
            min_len = int(argv[i + 1])
            i += 2
            continue
        args.append(argv[i])
        i += 1
    if len(args) < 2:
        print(__doc__)
        return 2
    draft, src_paths = args[0], args[1:]
    paras = docx_paragraphs(draft) if draft.lower().endswith(".docx") else text_paragraphs(draft)
    sources = load_sources(src_paths)
    if not sources:
        print("没有读到任何原文文件。")
        return 2
    checked = missing = 0
    for where, text in paras:
        for m in QUOTE_RE.finditer(text):
            quote = m.group(1) or m.group(2)
            if len(norm(ELLIPSIS_RE.sub("", quote))) < min_len:
                continue
            checked += 1
            if not found(quote, sources):
                missing += 1
                print(f"未找到｜{where}｜{quote[:60]}{'…' if len(quote) > 60 else ''}")
    print(f"统计：比对引文 {checked} 条，原文中未找到 {missing} 条；原文文件 {len(sources)} 份。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

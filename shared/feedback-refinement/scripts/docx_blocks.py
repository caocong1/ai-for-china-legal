#!/usr/bin/env python3
"""把 DOCX 线性化为段落 / 表格行序列，供律师定稿比对使用（仅用 Python 标准库）。

用法：python3 docx_blocks.py <in.docx> <out.jsonl>

输出每行一个 JSON：
  {"k": "p", "lvl": 0|1|...|null, "style": "<样式名>", "t": "<文本，脚注引用写作 [^n]>"}
  {"k": "tbl", "rows": [["单元格", ...], ...]}
  {"k": "fn", "id": "<脚注 id>", "t": "<脚注文本>"}
标题层级取段落或样式的 outlineLvl，或样式名「heading N / 标题 N」。全文都没有时（律所模板常见），
按自动编号格式或段首手写编号推断：「一、」为 0，「（一）」为 1，「1.」为 2；只认 40 字以内、
不以句读结尾的段落，目录行、审阅文件清单、声明条款等不会被当成标题。
文本按接受全部修订后的视图读取（删除的文字不计，移动修订只在新位置计一次）；文件含未处理修订或批注的，
另打印一行计数，提醒操作员这不是净稿。
"""
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def style_map(z):
    out = {}
    if "word/styles.xml" not in z.namelist():
        return out
    for s in ET.fromstring(z.read("word/styles.xml")).iter(W + "style"):
        sid = s.get(W + "styleId")
        name_el = s.find(W + "name")
        name = name_el.get(W + "val") if name_el is not None else ""
        lvl = None
        npr = s.find(W + "pPr/" + W + "numPr")
        ol = s.find(W + "pPr/" + W + "outlineLvl")
        if ol is not None:
            lvl = int(ol.get(W + "val"))
        else:
            m = re.match(r"(?i)^(heading|标题)\s*(\d)$", name.strip())
            if m:
                lvl = int(m.group(2)) - 1
        out[sid] = (name, lvl, num_ref(npr))
    return out


CN_FMT = {"chineseCounting", "chineseCountingThousand", "chineseLegalSimplified",
          "ideographTraditional", "taiwaneseCounting", "taiwaneseCountingThousand", "japaneseCounting"}
CN_NUM = "一二三四五六七八九十百"


def num_ref(npr):
    if npr is None:
        return None
    nid, ilvl = npr.find(W + "numId"), npr.find(W + "ilvl")
    if nid is None:
        return None
    return nid.get(W + "val"), ilvl.get(W + "val") if ilvl is not None else "0"


def numbering_map(z):
    """numId -> {ilvl: (numFmt, lvlText)}，只用于判断编号格式。"""
    if "word/numbering.xml" not in z.namelist():
        return {}
    root = ET.fromstring(z.read("word/numbering.xml"))
    absn = {}
    for a in root.findall(W + "abstractNum"):
        lv = {}
        for l in a.findall(W + "lvl"):
            fmt, txt = l.find(W + "numFmt"), l.find(W + "lvlText")
            lv[l.get(W + "ilvl")] = (fmt.get(W + "val") if fmt is not None else "",
                                     txt.get(W + "val") if txt is not None else "")
        absn[a.get(W + "abstractNumId")] = lv
    out = {}
    for n in root.findall(W + "num"):
        a = n.find(W + "abstractNumId")
        out[n.get(W + "numId")] = absn.get(a.get(W + "val"), {}) if a is not None else {}
    return out


def numbered_level(text, ref, nums):
    """按编号格式推断标题层级；不像标题的段落返回 None。"""
    t = text.strip()
    if len(t) > 40 or re.search(r"[。；;：:，,]$", t) or re.search(r"\t\s*\d+$", t):
        return None
    if ref is not None:
        fmt, lt = nums.get(ref[0], {}).get(ref[1], ("", ""))
        if fmt in CN_FMT:
            return 1 if re.search(r"[（(]%\d[）)]", lt) else 0
        if fmt == "decimal" and re.fullmatch(r"%\d[.．、]", lt):
            return 2
        return None
    if re.match(r"[%s]+、" % CN_NUM, t):
        return 0
    if re.match(r"[（(][%s]+[）)]" % CN_NUM, t):
        return 1
    if re.match(r"\d+[.．、]\s*\S", t):
        return 2
    return None


def walk(el):
    """按文档顺序遍历，跳过移动修订的原位置（w:moveFrom）：接受修订后那段文字只在新位置出现。"""
    for ch in el:
        if ch.tag == W + "moveFrom":
            continue
        yield ch
        yield from walk(ch)


def ptext(p):
    parts = []
    for el in walk(p):
        if el.tag == W + "t":
            parts.append(el.text or "")
        elif el.tag == W + "tab":
            parts.append("\t")
        elif el.tag == W + "br" and el.get(W + "type") != "page":
            parts.append("\n")
        elif el.tag == W + "footnoteReference":
            parts.append("[^%s]" % el.get(W + "id"))
    return "".join(parts)


REV_TAGS = (("ins", "插入"), ("del", "删除"), ("moveTo", "移动"), ("rPrChange", "格式"), ("pPrChange", "段落格式"))


def review_marks(z):
    """未处理的修订与批注计数。比对读的是接受全部修订后的文本，有未处理修订时要告诉操作员。"""
    counts = {k: 0 for k, _ in REV_TAGS}
    for part in ("word/document.xml", "word/footnotes.xml"):
        if part in z.namelist():
            for el in ET.fromstring(z.read(part)).iter():
                tag = el.tag.replace(W, "")
                if tag in counts:
                    counts[tag] += 1
    comments = 0
    if "word/comments.xml" in z.namelist():
        comments = sum(1 for _ in ET.fromstring(z.read("word/comments.xml")).iter(W + "comment"))
    return counts, comments


def main(src, dst):
    z = zipfile.ZipFile(src)
    styles = style_map(z)
    nums = numbering_map(z)
    body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
    blocks, refs = [], []
    for el in body:
        if el.tag == W + "p":
            text = ptext(el)
            if not text.strip():
                continue
            ppr = el.find(W + "pPr")
            name, lvl, ref = "", None, None
            if ppr is not None:
                st = ppr.find(W + "pStyle")
                if st is not None:
                    name, lvl, ref = styles.get(st.get(W + "val"), ("", None, None))
                ol = ppr.find(W + "outlineLvl")
                if ol is not None and int(ol.get(W + "val")) < 9:
                    lvl = int(ol.get(W + "val"))
                ref = num_ref(ppr.find(W + "numPr")) or ref
            refs.append((len(blocks), ref))
            blocks.append({"k": "p", "lvl": lvl, "style": name, "t": text})
        elif el.tag == W + "tbl":
            rows = []
            for tr in el.findall(W + "tr"):
                rows.append(["\n".join(ptext(p) for p in tc.iter(W + "p")).strip() for tc in tr.findall(W + "tc")])
            blocks.append({"k": "tbl", "rows": rows})
    if not any(b.get("lvl") is not None for b in blocks):
        for i, ref in refs:
            blocks[i]["lvl"] = numbered_level(blocks[i]["t"], ref, nums)
    if "word/footnotes.xml" in z.namelist():
        for f in ET.fromstring(z.read("word/footnotes.xml")).findall(W + "footnote"):
            if f.get(W + "type") in ("separator", "continuationSeparator"):
                continue
            blocks.append({"k": "fn", "id": f.get(W + "id"), "t": "".join(t.text or "" for t in f.iter(W + "t")).strip()})
    with open(dst, "w", encoding="utf-8") as fh:
        for b in blocks:
            fh.write(json.dumps(b, ensure_ascii=False) + "\n")
    print("%s: %d blocks" % (src, len(blocks)))
    counts, comments = review_marks(z)
    if sum(counts.values()) or comments:
        detail = "、".join("%s %d" % (label, counts[k]) for k, label in REV_TAGS if counts[k])
        print("%s: 含未处理修订 %d 处（%s）、批注 %d 条；比对按接受全部修订后的文本进行，批注另行逐条阅读"
              % (src, sum(counts.values()), detail or "无", comments))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])

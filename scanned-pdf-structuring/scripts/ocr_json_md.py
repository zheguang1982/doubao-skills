# -*- coding: utf-8 -*-
"""扫描件 OCR 结果（ocr_pages.py 产出的 page_XXXX.json）→ Markdown。

适用：无文字层、单栏、以“篇名 + 板块小标题（教材解析/教学目标/教学建议/
教学设计举例…）”组织正文的教师教学用书一类读物。

用法：
    python ocr_json_md.py --config config.json

配置字段（json）：
{
  "book_title": "五年级上册教师教学用书",
  "workdir": "…/work_jsy",          # 含 ocr_pages/page_XXXX.json
  "outdir": "…",                    # 输出目录
  "md_dir": "",                      # 分章目录名，默认 <book_title>_Markdown
  "head_ratio": 0.075,               # 页眉区：y0 < H*head_ratio 丢弃
  "foot_ratio": 0.935,               # 页脚区：y0 > H*foot_ratio 丢弃
  "indent_px": 32,                   # 段首缩进阈值（相对本页左边基线）
  "section_words": ["教材解析","教学目标","教学建议","教学设计举例","教学资源",
                    "问题提示","原文","练习设计","板书设计","教学要点和课时安排",
                    "单元说明","内容解读","学情分析","教学关注","评价建议"]
}
"""

import argparse
import glob
import json
import os
import re
import statistics

SENT_END = "。！？…”』」）)】"


def load_pages(workdir):
    d = os.path.join(workdir, "ocr_pages")
    pages = []
    for p in sorted(glob.glob(os.path.join(d, "page_*.json"))):
        with open(p, encoding="utf-8") as f:
            o = json.load(f)
        pg = int(re.search(r"page_(\d+)", os.path.basename(p)).group(1))
        pages.append((pg, o))
    pages.sort(key=lambda x: x[0])
    return pages


HEAD_HINTS = ("教师教学用书", "义务教育教科书", "人民教育出版社", "目录")


def is_head(l, H):
    t = l["text"].strip()
    return l["y0"] < H * 0.06 and any(h in t for h in HEAD_HINTS)


def is_foot(l, H):
    t = l["text"].strip()
    return l["y0"] > H * 0.93 and (re.fullmatch(r"\d{1,3}", t) or "教师教学用书" in t
                                   or re.match(r"^\d?第[一二三四五六七八]单元", t))


def body_lines(o, cfg, H):
    """去页眉页脚，返回按阅读顺序排好的行。"""
    ls = [l for l in o["lines"] if l["text"].strip()]
    kept = [l for l in ls if not is_head(l, H) and not is_foot(l, H)]
    kept.sort(key=lambda l: (round(l["y0"] / 12), l["x0"]))
    return kept


def is_section(text, cfg):
    t = text.strip()
    for w in cfg["section_words"]:
        if t == w or t.startswith(w):
            return True
    return False


def find_anchor(o, cfg):
    """在一页里找“篇名 + 首个板块小标题”，返回 (标题, y0) 或 (None, None)。"""
    H = o["height"]
    ls = body_lines(o, cfg, H)
    for i, l in enumerate(ls):
        t = fix_text(l["text"].strip(), cfg)
        if not is_section(t, cfg):
            continue
        # 小标题之前的行即为篇名（最多 3 行、总长 <= 24 字）
        above = [x for x in ls[:i] if l["y0"] - x["y0"] < 400]
        name = "".join(x["text"].strip() for x in above)
        name = re.sub(r"\s+", "", name)
        # 课号可能被 OCR 拆成独立一行，甚至只剩数字
        num = None
        for x in above:
            t = x["text"].strip()
            m = re.fullmatch(r"(\d{1,2})\s*[*＊]?", t)
            if m:
                num = int(m.group(1))
                name = re.sub(r"^" + m.group(1), "", name)
                break
        if name and 0 < len(name) <= 24 and not re.search(r"[，。；：？！]", name):
            return {"name": name, "num": num,
                    "y": above[0]["y0"] if above else l["y0"]}
        return None


def detect_chapters(pages, cfg):
    chapters = []
    for pg, o in pages:
        a = find_anchor(o, cfg)
        if not a:
            continue
        name = a["name"]
        m = re.match(r"^第([一二三四五六七八九十])单元", name)
        if m:
            name = f"第{m.group(1)}单元 单元说明"
        no, star, title = a["num"], "*" in name or "＊" in name, name
        m2 = re.match(r"^(\d{1,2})\s*[*＊]?\s*(.*)$", name)
        if m2 and m2.group(2) and no is None:
            no, title = int(m2.group(1)), m2.group(2)
        chapters.append({"page": pg, "title": title.strip(), "no": no,
                         "star": star, "raw": name, "y": a["y"]})
    # 去重：同名相邻只留首个
    out, seen = [], set()
    for c in chapters:
        key = (c["page"], c["title"])
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


INLINE_HEAD = re.compile(r"^(?:[一二三四五六七八九十]{1,3}、|（[一二三四五六七八九十]{1,3}）|\d{1,2}[.．、])")


FIX_HITS = {}


def fix_text(t, cfg):
    """按配置的高置信校字表做定点替换（只放系统性误识，勿放生僻同音字）。"""
    for a, b in cfg.get("char_fixes", {}).items():
        if a in t:
            FIX_HITS[a] = FIX_HITS.get(a, 0) + t.count(a)
            t = t.replace(a, b)
    return t


def _join_flow(lines, base, cfg, out, drop_head_y=None):
    """把同一栏的行还原成段落，追加到 out。

    段落边界判据：①行首缩进；②上一行没顶到栏右界（行尾留白）。
    只有“短行 + 行内小标题格式”才升级为加粗小标题，避免把首行当标题切碎。
    """
    paras = []
    xs = [l["x1"] for l in lines if len(l["text"]) > 12]
    med_x1 = statistics.median(xs) if xs else max((l["x1"] for l in lines), default=0)
    short_gap = med_x1 - cfg.get("line_tail_gap", 150)
    prev_short = False
    for l in lines:
        t = fix_text(l["text"].strip(), cfg)
        if drop_head_y is not None and l["y0"] <= drop_head_y:
            continue
        if is_section(t, cfg) and len(t) <= 20:
            if paras:
                out.append("".join(paras))
                paras = []
            out.append("### " + t)
            out.append("")
            prev_short = True
            continue
        is_short = l["x1"] < short_gap
        if INLINE_HEAD.match(t) and len(t) <= 26 and is_short:
            if paras:
                out.append("".join(paras))
                paras = []
            out.append("**" + t + "**")
            out.append("")
            prev_short = True
            continue
        indent = l["x0"] - base > cfg.get("indent_px", 32)
        if paras and (indent or prev_short) and paras[-1][-1] in SENT_END:
            out.append("".join(paras))
            paras = [t]
        else:
            paras.append(t)
        prev_short = is_short
    if paras:
        out.append("".join(paras))


def render_pages(pages, start, end, cfg, ctitle="", drop_head_y=None):
    """把 [start, end] 页（含）渲染成段落列表；右栏窄栏按“旁批”收在页末。"""
    out = []
    for pg, o in pages:
        if pg < start or pg > end:
            continue
        H, W = o["height"], o["width"]
        ls = body_lines(o, cfg, H)
        if not ls:
            continue
        split = W * cfg.get("side_col_ratio", 0.68)
        main = [l for l in ls if l["x0"] < split]
        side = [l for l in ls if l["x0"] >= split]
        if len(side) < 3:                      # 不是通栏旁批页
            main, side = ls, []
        if main:
            xs = [l["x0"] for l in main if len(l["text"]) > 12]
            base = statistics.median(xs) if xs else min(l["x0"] for l in main)
            _join_flow(main, base, cfg, out,
                       drop_head_y if pg == start else None)
        if side:
            txt, buf = [], []
            for l in side:
                buf.append(fix_text(l["text"].strip(), cfg))
            txt = "".join(buf)
            out += ["", "*旁批*", "", "> " + txt, ""]
    # 清理连续空行
    res, blank = [], False
    for x in out:
        if x == "":
            if blank:
                continue
            blank = True
        else:
            blank = False
        res.append(fix_text(x, cfg) if x else x)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    cfg = json.load(open(args.config, encoding="utf-8"))
    title = cfg["book_title"]
    outdir = cfg["outdir"]
    pages = load_pages(cfg["workdir"])
    if not pages:
        raise SystemExit("未找到 ocr_pages/page_*.json")
    chapters = detect_chapters(pages, cfg)
    if not chapters:
        raise SystemExit("未识别到章节锚点，请检查 section_words 配置")
    print("pages", len(pages), "chapters", len(chapters), flush=True)
    for c in chapters:
        print("  p%-4d %s" % (c["page"], c["raw"]), flush=True)

    last = pages[-1][0]
    md_dir = os.path.join(outdir, cfg.get("md_dir") or f"{title}_Markdown")
    os.makedirs(md_dir, exist_ok=True)
    for old in glob.glob(os.path.join(md_dir, "*.md")):   # 清掉上次残留，避免重名堆积
        os.remove(old)
    idx = [f"# {title} · 索引", "",
           "| # | 篇目 | OCR 页 | 文件 |", "| --- | --- | --- | --- |"]
    body = [f"# {title}", "",
            f"> 扫描件经 OCR 识别后按“篇名 + 板块”切分，共 {len(chapters)} 篇、"
            f"全 {len(pages)} 页；OCR 存在字形误识，引用原文请回查 PDF。", ""]
    for i, c in enumerate(chapters, 1):
        nxt = chapters[i]["page"] if i < len(chapters) else last + 1
        head = (str(c["no"]) + ("*" if c["star"] else "") if c["no"] else "")
        head_txt = " ".join(x for x in (head, c["title"]) if x)
        md = ["### " + head_txt, "",
              f"> OCR 页 {c['page']}–{nxt - 1}", ""]
        md += render_pages(pages, c["page"], nxt - 1, cfg, c["title"], c.get("y"))
        md_s = "\n".join(md).rstrip() + "\n"
        body.append(f"## {head_txt}")
        body.append("")
        body.append(md_s)
        fn = f"{i:02d}_{re.sub(r'[\\\\/:*?\"<>|]', '', head_txt)[:30]}.md"
        open(os.path.join(md_dir, fn), "w", encoding="utf-8").write(md_s)
        idx.append(f"| {i} | {head_txt} | {c['page']}–{nxt - 1} | [{fn}]({fn}) |")
    fp = os.path.join(outdir, f"{title}.md")
    open(fp, "w", encoding="utf-8").write("\n".join(body).rstrip() + "\n")
    open(os.path.join(md_dir, "index.md"), "w", encoding="utf-8").write("\n".join(idx) + "\n")
    print("saved", fp, "| md dir", md_dir)


if __name__ == "__main__":
    main()

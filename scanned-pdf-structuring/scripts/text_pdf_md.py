"""有文字层 PDF → Markdown（不需要 OCR）。

扫描件走 ocr_pages.py；这个脚本只管本来就带文字层的电子教材、电子书、公文。
按目录页（或指定的章节锚点）切章，逐章输出 .md，并生成全书单文件与索引。

用法：
    python text_pdf_md.py --config config.json

配置（最少只有前四项）：
    pdf          源文件
    outdir       输出目录
    book_title   书名，用作文件名前缀与一级标题
    toc_pages    目录页，如 "4-5"（PDF 页号，从 1 起）；不填则按正文标题自动探测
    offset       None=自动求解（书页 = PDF 页 − offset）；也可直接给整数
    min_title_size  正文标题字号下限，默认 16
    drop_lines   整行丢弃的正则列表（页眉、水印、版权声明）
    sub_marks    视为“课文内小标题”的关键词（如 示儿、题临安邸），仅在目录解析时用于跳过子条目

输出：
    <书名>.md                 全书
    <书名>_Markdown/*.md      每章一个文件
    <书名>_Markdown/index.md  索引
"""
import argparse, json, os, re, statistics
import pymupdf

CJK = r"\u4e00-\u9fff"
TOC_RE = re.compile(r"^(?P<title>.*?)[.·…]{2,}\s*(?P<page>\d{1,3})\s*$")


def clean(t):
    return re.sub(r"[\u2003\u200b\t\u00a0]", " ", t).strip()


def lines_of(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        for l in b["lines"]:
            txt = clean("".join(s["text"] for s in l["spans"]))
            if not txt:
                continue
            size = max((s["size"] for s in l["spans"]), default=0)
            out.append({"text": txt, "x0": l["bbox"][0], "y0": l["bbox"][1],
                        "x1": l["bbox"][2], "size": size})
    return out


_LINE_CACHE = {}


def cached_lines(doc, pi):
    """每页只解析一次：重复解析是这类脚本最大的时间黑洞。"""
    if pi not in _LINE_CACHE:
        page = doc[pi]
        _LINE_CACHE[pi] = {"h": page.rect.height, "w": page.rect.width, "lines": lines_of(page)}
    return _LINE_CACHE[pi]


def parse_toc(doc, pages):
    """按“行”聚合目录：同一栏、同一高度的碎片拼成一行，再拆 标题 / 页码。"""
    rows = []
    for pi in pages:
        lines = cached_lines(doc, pi)["lines"]
        items = sorted(((0 if l["x0"] < 240 else 1), l["y0"], l["x0"], l["text"]) for l in lines)
        cur = None
        for col, y, x, t in items:
            if cur and cur["col"] == col and abs(cur["y"] - y) <= 6:
                cur["parts"].append((x, t))
            else:
                cur = {"col": col, "y": y, "parts": [(x, t)], "toc_page": pi + 1}
                rows.append(cur)
    out = []
    for r in rows:
        parts = [t for _, t in sorted(r["parts"])]
        text = clean(" ".join(parts))
        if not text or text in ("目录",):
            continue
        m = TOC_RE.match(text)
        title = clean(m.group("title")) if m else text
        page = int(m.group("page")) if m else None
        out.append({"title": title, "book_page": page, "x0": r["parts"][0][0],
                    "col": r["col"], "y": r["y"], "toc_page": r.get("toc_page", 0)})
    # 同一页同一栏内按 y 排序；跨页按页码顺序
    out.sort(key=lambda r: (r["toc_page"], r["col"], r["y"]))
    return out


def classify(rows):
    """把目录行整理成 单元 / 章节 两级。"""
    units, cur_unit, cur_sec, out = [], None, None, []
    prev_ch = None
    for r in rows:
        t = clean(r["title"])
        if not t:
            continue
        if re.match(r"^第[一二三四五六七八九十]+单元", t):
            cur_unit = re.match(r"^第[一二三四五六七八九十]+单元", t).group(0)
            units.append({"unit": cur_unit, "chapters": []})
            cur_sec, prev_ch = None, None
            continue
        if t in ("阅读", "习作", "例文", "口语交际", "综合性学习"):
            cur_sec, prev_ch = t, None
            continue
        if t.startswith("◎"):
            name = clean(t.lstrip("◎").strip())
            ty = "语文园地" if "语文园地" in name else ("快乐读书吧" if "快乐读书吧" in name else name)
            ch = {"title": name, "type": ty, "book_page": r["book_page"]}
        elif re.match(r"^\d{1,2}\s*\*?\s*\S", t):
            m = re.match(r"^(\d{1,2})\s*(\*)?\s*(.+)$", t)
            ch = {"no": int(m.group(1)), "star": bool(m.group(2)), "title": clean(m.group(3)),
                  "type": cur_sec or "阅读", "book_page": r["book_page"]}
        elif t.startswith("口语交际"):
            ch = {"title": clean(t[len("口语交际"):]) or t, "type": "口语交际",
                  "book_page": r["book_page"]}
        elif re.match(r"^(习作|例文|综合性学习)\s+\S", t):
            m2 = re.match(r"^(习作|例文|综合性学习)\s+(.+)$", t)
            ch = {"title": clean(m2.group(2)), "type": m2.group(1), "book_page": r["book_page"]}
        elif cur_sec in ("习作", "例文", "综合性学习") and r["book_page"]:
            ch = {"title": t, "type": cur_sec, "book_page": r["book_page"]}
        elif prev_ch and prev_ch["type"] == "快乐读书吧" and r["book_page"] and not prev_ch.get("book_page"):
            prev_ch["title"] = prev_ch["title"] + "·" + t
            prev_ch["book_page"] = r["book_page"]
            continue
        else:
            continue                      # 课文内小标题（古诗篇名等），跳过
        if not ch.get("book_page"):
            if ch["type"] == "快乐读书吧":
                prev_ch = ch
                if units:
                    units[-1]["chapters"].append(ch)
            continue
        if not units:
            units.append({"unit": None, "chapters": []})
        units[-1]["chapters"].append(ch)
        prev_ch = ch
    # 补齐快乐读书吧这类“标题与页码分行”的条目后，剔除仍无页码的占位
    for u in units:
        u["chapters"] = [c for c in u["chapters"] if c.get("book_page")]
    return [u for u in units if u["chapters"]]


def _paras_from_lines(rest, H, W, cfg):
    # 先把同一视觉行（y 相近）的碎片拼成“行”，注音把一行切成两块的因此复原
    rows = []
    for l in sorted(rest, key=lambda x: (x["y0"], x["x0"])):
        if rows and abs(rows[-1]["y"] - l["y0"]) <= 6:
            rows[-1]["parts"].append(l)
        else:
            rows.append({"y": l["y0"], "parts": [l]})
    for r in rows:
        ps = sorted(r["parts"], key=lambda x: x["x0"])
        r["text"] = "".join(p["text"] for p in ps).strip()
        r["x0"], r["x1"] = ps[0]["x0"], max(p["x1"] for p in ps)
        r["size"] = max(p["size"] for p in ps)

    base = min(r["x0"] for r in rows)
    # 右边界用中位数：有的页带插图、正文只占一半宽，用最大值会把整页切成一行一段
    right = statistics.median([r["x1"] for r in rows])
    paras, cur = [], []

    def flush():
        if cur:
            paras.append("\n".join(x["text"] for x in cur).replace("\n", ""))
            cur.clear()

    for l in rows:
        diff = l["x0"] - base
        is_note = bool(re.match(r"^[①②③④⑤⑥⑦⑧⑨⑩]", l["text"])) and l["size"] < 13
        is_bullet = bool(re.match(r"^([◇◈◆◎●○]|\d{1,2}[.、]|[（(]\d{1,2}[)）])", l["text"]))
        # 大字号短行 = 诗行、小标题，一行一段
        is_big = l["size"] >= 16 and (l["x1"] - l["x0"]) < W * 0.55
        # 页脚附近的“会认字/会写字”字表：短行、纯汉字，不要并进课文
        is_glyphs = (l["y"] > H * 0.74 and len(l["text"]) <= 14
                     and re.fullmatch(r"[\u4e00-\u9fff\s]+", l["text"]))
        if is_glyphs or is_note or is_big:
            flush()
            paras.append(l["text"])
            continue
        if not cur:
            cur.append(l)
            continue
        if is_bullet:                     # 课后练习条目，各自成段
            flush(); cur.append(l)
        elif diff > 45:                   # 行内注音导致的行首偏移
            cur.append(l)
        elif diff > 12:
            prev = cur[-1]
            ends = prev["text"].rstrip()[-1:] in "。！？；：”』》…"
            if ends or prev["x1"] < right - 40:
                flush(); cur.append(l)    # 上一行已收尾 → 新段
            else:
                cur.append(l)             # 悬垂缩进的续行，接回本段
        elif cur[-1]["x1"] > right - 40:  # 上一行顶到本页右边界 → 同一段
            cur.append(l)
        else:                             # 上一行短，说明本段结束
            flush(); cur.append(l)
    flush()
    return paras


def body_paragraphs(doc, pi, cfg, ctitle=""):
    """把一页还原成 (页首标题, 正文段落, 旁栏注释)。"""
    cache = _LINE_CACHE.get(pi)
    if cache:
        ls, H, W = cache["lines"], cache["h"], cache["w"]
    else:
        page = doc[pi]
        ls, H, W = lines_of(page), page.rect.height, page.rect.width
        _LINE_CACHE[pi] = {"lines": ls, "h": H, "w": W}
    drops = [re.compile(p) for p in cfg.get("drop_lines", [])]
    keep = []
    for l in ls:
        if l["y0"] > H * 0.935:          # 页脚页码
            continue
        if any(d.search(l["text"]) for d in drops):
            continue
        # 行首混进的拼音残片（如 "dJ[宋] 林 升"），去掉拉丁片段
        l["text"] = re.sub(r"^[A-Za-z\u0100-\u024f]{1,6}(?=[\u4e00-\u9fff\[（(])", "", l["text"]).strip()
        if not l["text"]:
            continue
        if l["size"] < 13 and re.fullmatch(r"[A-Za-z\u0100-\u024f\s'’\-]{1,12}", l["text"]):
            continue                      # 拼音注音、行内字母标注
        if l["size"] < 9:
            continue
        keep.append(l)
    if not keep:
        return [], [], []
    # 页首标题：只丢“重复的课名、课号、阅读/习作标记”，其他页首大字（如古诗篇名）保留
    norm = lambda s: re.sub(r"[\s\d*＊①-⑩]", "", s)
    ct = norm(ctitle)
    badges = {"阅读", "习作", "口语交际", "语文园地", "快乐读书吧", "例文", "综合性学习"}
    head, rest = [], []
    for l in keep:
        if l["y0"] < H * 0.13 and l["size"] >= cfg.get("min_title_size", 16):
            t = norm(l["text"])
            if not t or t in badges or (ct and (t in ct or ct in t)):
                head.append(l["text"])
                continue
        rest.append(l)
    if not rest:
        return head, [], []
    # 右半幅的“注释”旁栏：古诗、文言文常见
    left = [l for l in rest if l["x0"] <= W * 0.52]
    right_band = [l for l in rest if l["x0"] > W * 0.52 and clean(l["text"]) != "注释"]
    notes = []
    if left and len(right_band) >= 3 and statistics.median([l["x1"] for l in left]) < W * 0.58:
        rest, notes = left, right_band
    return head, _paras_from_lines(rest, H, W, cfg), _paras_from_lines(notes, H, W, cfg) if notes else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    pdf, outdir = cfg["pdf"], cfg["outdir"]
    title = cfg.get("book_title", "文档")
    os.makedirs(outdir, exist_ok=True)
    doc = pymupdf.open(pdf)
    n = len(doc)

    # 1) 目录
    if cfg.get("toc_pages"):
        s, e = cfg["toc_pages"].split("-") if "-" in str(cfg["toc_pages"]) else (cfg["toc_pages"],) * 2
        rows = parse_toc(doc, list(range(int(s) - 1, int(e))))
        units = classify(rows)
    else:
        units = [{"unit": None, "chapters": []}]
        for i in range(n):
            head, _, _ = body_paragraphs(doc, i, cfg)
            if head:
                units[0]["chapters"].append({"title": head[0], "type": "章节", "book_page": i + 1})

    chapters = [c for u in units for c in u["chapters"]]
    print("units", len(units), "chapters", len(chapters), flush=True)
    print("first 5:", [(c.get("no"), c["title"], c["book_page"]) for c in chapters[:5]], flush=True)

    # 2) 求偏移：优先用页脚页码（最省时、最准），没有页脚再比对标题
    def footers():
        fp = {}
        for i in range(n):
            for l in cached_lines(doc, i)["lines"]:
                if l["y0"] > cached_lines(doc, i)["h"] * 0.90 and re.fullmatch(r"\d{1,3}", l["text"]):
                    fp.setdefault(int(l["text"]), i)
        return fp

    def score(off):
        hit = 0
        for c in chapters:
            pi = c["book_page"] + off
            if 0 <= pi < n:
                head, _, _ = body_paragraphs(doc, pi, cfg)
                h = "".join(head)
                if h and (h in c["title"] or c["title"] in h):
                    hit += 1
        return hit

    if cfg.get("offset") is not None:
        off = int(cfg["offset"])
    else:
        fp = footers()
        hits = [(sum(1 for c in chapters if fp.get(c["book_page"]) == c["book_page"] + o), o)
                for o in range(-3, 20)]
        best_hit, off = max(hits)
        if best_hit < max(3, len(chapters) // 3):
            cands = [(score(o), o) for o in range(-2, 12)]
            off = max(cands)[1]
            print("footer 命中不足，改用标题比对：", sorted(cands, reverse=True)[:3], flush=True)
        print("footer 命中", best_hit, "/", len(chapters), flush=True)
    print("offset =", off, "matched", score(off), "/", len(chapters), flush=True)
    for c in chapters:
        c["pdf_page"] = c["book_page"] + off + 1     # 1 起

    # 3) 逐章渲染
    def render(ch, nxt, lv=3):
        num = ch.get("no")
        head_txt = (str(num) + ("*" if ch.get("star") else "")) if num else ""
        out = ["#" * lv + " " + " ".join(x for x in (head_txt, ch["title"]) if x).strip(), ""]
        end = (nxt - 1) if nxt else None
        rng = f"书页 {ch['book_page']}" + (f"–{end}" if end and end > ch["book_page"] else "")
        out.append(f"> {rng} · {ch.get('type', '')}")
        out.append("")
        stop = (nxt + off) if nxt else n
        for pi in range(ch["pdf_page"] - 1, stop):
            head, paras, notes = body_paragraphs(doc, pi, cfg, ch["title"])
            for p in paras:
                if re.match(r"^[①②③④⑤⑥⑦⑧⑨⑩]", p):
                    out.append("> " + p)
                    out.append("")
                else:
                    out.append(p)
                    out.append("")
            if notes:
                out.append("**注释**")
                out.append("")
                for p in notes:
                    out.append("> " + p)
                out.append("")
        return "\n".join(out).rstrip() + "\n"

    body = [f"# {title}", "",
            f"> 由带文字层的 PDF 直接抽取，共 {len(units)} 个单元、{len(chapters)} 篇；"
            "正文按页顺序还原，行首 `>` 为原书注释。", ""]
    md_dir = os.path.join(outdir, cfg.get("md_dir") or f"{title}_Markdown")
    os.makedirs(md_dir, exist_ok=True)
    idx = [f"# {title} · 索引", "", "| # | 单元 | 篇目 | 类型 | 书页 | 文件 |", "| --- | --- | --- | --- | --- | --- |"]
    files, i = [], 0
    for u in units:
        if u["unit"]:
            body += [f"## {u['unit']}", ""]
        for j, ch in enumerate(u["chapters"]):
            i += 1
            nxt = (u["chapters"][j + 1]["book_page"] if j + 1 < len(u["chapters"])
                   else (units[units.index(u) + 1]["chapters"][0]["book_page"]
                         if units.index(u) + 1 < len(units) else None))
            md = render(ch, nxt)
            body.append(render(ch, nxt, 3))
            fn = f"{i:02d}_{(u['unit'] or '正文')}_{re.sub(r'[\\\\/:*?\"<>|]', '', ch['title'])[:30]}.md"
            open(os.path.join(md_dir, fn), "w", encoding="utf-8").write(md)
            files.append((fn, u["unit"], ch))
            idx.append(f"| {i} | {u['unit'] or '-'} | {ch['title']} | {ch.get('type','')} | "
                       f"{ch['book_page']} | [{fn}]({fn}) |")
    fp = os.path.join(outdir, f"{title}.md")
    open(fp, "w", encoding="utf-8").write("\n".join(body).rstrip() + "\n")
    open(os.path.join(md_dir, "index.md"), "w", encoding="utf-8").write("\n".join(idx) + "\n")
    print("saved", fp, "| chapters", len(files), "| md dir", md_dir)


if __name__ == "__main__":
    main()

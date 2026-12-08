"""结构阶段：版面清洗 + 层级切分 + 字段抽取。

用法：
    python build_structure.py --config config.json

输出（workdir 下）：
    pages_clean.jsonl  每页清洗后的块流
    records.jsonl      题目级明细
    tasklist.jsonl     任务单级骨架
    materials.jsonl    选段素材
    words.jsonl        字词条目
    tips.jsonl         小贴士
    rewards.jsonl      奖励题
    outline.json       章节与页码对照（含书页偏移）
"""
import argparse, collections, json, os, re, statistics
import glob

DEFAULTS = {
    "header_patterns": ["小学语文家常课任务单", "年级上册", "年级下册"],
    "footer_regex": r"^\s*(\d{1,3})\s*$",
    "anchors": {
        "unit": r"^第[一二三四五六七八九十]+单元$",
        "unit_review": r"^第[一二三四五六七八九十]+单元复习任务单$",
        "period": r"^第[一二三四五六七八九十]课时$",
        "task": r"^[任住]?务\s*[一二三四五六七八九十]+\s*[（(]",
        "section": r"^[一二三四五六七八九十]+\s*、\s*\S",
        "item": r"^\d{1,2}\s*[.、]\s*\S",
        "tip": r"学习小贴士[：:]",
        "reward": r"^奖励题$",
    },
    "chapter_heads": {"习作": "习作", "语文园地": "语文园地", "后记": "后记"},
    "lesson_type": "课文",
    "material_sections": r"读第|细读|拓展阅读|齐读|自由读|读课文|读选段|读资料",
    "word_sections": r"读词语|读多音字|读拼音|抄写词语|拼写填空|听写|读字",
    "answer_hints": r"是为了|表现了|说明了|突出了|写出了|表达了|体现了|赞美了|告诉我们|让我们明白",
}

TERM = "。？！…”』」"

def jload(name, workdir):
    p = os.path.join(workdir, name)
    return [json.loads(l) for l in open(p, encoding="utf-8")] if os.path.exists(p) else []

def jdump(name, data, workdir):
    with open(os.path.join(workdir, name), "w", encoding="utf-8") as f:
        for d in data:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

def norm(t, fixes):
    t = t.replace("\u3000", " ").replace("\xa0", " ")
    t = re.sub(r"\s+", " ", t).strip()
    t = t.replace("．", ".").replace("‧", ".").replace("·", ".")
    t = re.sub(r"…{2,}", "…", t)
    t = re.sub(r"\.{3,}", "…", t)
    t = re.sub(r"-{3,}", "…", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff，。、；：？！“”‘’（）])\s+(?=[\u4e00-\u9fff，。、；：？！“”‘’（）])", "", t)
    for k, v in fixes.items():
        t = t.replace(k, v)
    return t.strip()

def is_term(t):
    return bool(t) and t[-1] in TERM

def split_columns(lines, W):
    xs = sorted(l["x0"] for l in lines)
    best = None
    for a, b in zip(xs, xs[1:]):
        gap = b - a
        if gap > W * 0.12 and a < W * 0.52 and b > W * 0.45 and (best is None or gap > best[1]):
            best = ((a + b) / 2, gap)
    if not best:
        return None
    left = [l for l in lines if l["x0"] < best[0]]
    right = [l for l in lines if l["x0"] >= best[0]]
    if len(left) > 3 and len(right) > 3:
        return sorted(left, key=lambda l: (l["y0"], l["x0"])) + sorted(right, key=lambda l: (l["y0"], l["x0"]))
    return None

def clean_pages(pages, cfg):
    A = cfg["anchors"]
    pat = {k: re.compile(v) for k, v in A.items()}
    hdr = [re.compile(p) for p in cfg["header_patterns"]]
    ftr = re.compile(cfg["footer_regex"])
    fixes = cfg.get("char_fixes", {})
    lesson_like = re.compile(cfg.get("lesson_like", r"^\d{1,2}\s*[＊*]?\s*[\u4e00-\u9fff“”《》〈〉·]{2,20}$"))
    clean, offs = [], []
    for pg in pages:
        H, W = pg["height"], pg["width"]
        body, footer = [], None
        for ln in pg["lines"]:
            t = norm(ln["text"], fixes)
            if not t:
                continue
            if ln["y0"] < H * 0.075 and len(t) <= 16 and any(h.search(t) for h in hdr):
                continue
            if ln["y0"] > H * 0.925 and ftr.match(t):
                footer = int(ftr.match(t).group(1))
                continue
            if len(t) <= 1 and not t.isdigit():
                continue
            body.append({**ln, "text": t})
        if not body:
            clean.append({"page": pg["page"], "book_page": footer, "height": H, "width": W, "blocks": []})
            continue
        order = split_columns(body, W) or sorted(body, key=lambda l: (l["y0"], l["x0"]))
        med = statistics.median([l["y1"] - l["y0"] for l in order]) or 30
        blocks, cur = [], None
        for ln in order:
            t = ln["text"]
            if len(t) <= 6 and re.fullmatch(r"(.)\1+", t):
                continue
            if ln["y1"] - ln["y0"] > 3 * med and len(t) <= 24:
                blocks.append({"type": "vertical", "text": t, "page": pg["page"], "x0": ln["x0"], "y0": ln["y0"]})
                cur = None
                continue
            kind = "para"
            if pat["task"].match(t):
                kind = "task"
            elif pat["period"].match(t):
                kind = "period"
            elif pat["tip"].match(t) and len(t) < 200:
                kind = "tip"
            elif pat["section"].match(t) and len(t) <= 44:
                kind = "section"
            elif pat["item"].match(t):
                kind = "item"
            elif pat["reward"].match(t):
                kind = "heading"
            elif any(re.match(r"^" + k + r"$", t) for k in cfg["chapter_heads"]):
                kind = "heading"
            elif pat["unit"].match(t):
                kind = "heading"
            elif lesson_like.match(t) and ln["y0"] < H * 0.32 and len(t) <= 22:
                kind = "lesson"
            merge = (cur is not None and kind == "para" and cur["type"] == "para"
                     and ln["x0"] <= cur["x0"] + 22 and ln["y0"] - cur["y1"] < med * 0.9)
            if merge:
                cur["text"] += t
                cur["x1"] = max(cur["x1"], ln["x1"]); cur["y1"] = ln["y1"]
                continue
            cur = {"type": kind, "text": t, "page": pg["page"], "x0": ln["x0"],
                   "y0": ln["y0"], "x1": ln["x1"], "y1": ln["y1"]}
            blocks.append(cur)
        # 页首短标题补判为课
        for i in range(min(3, len(blocks))):
            b = blocks[i]
            if (b["type"] in ("para", "heading") and b["y0"] < H * 0.3 and len(b["text"]) <= 22
                    and not re.search(r"[。，；：？！]", b["text"])
                    and not pat["task"].match(b["text"]) and not pat["section"].match(b["text"])
                    and not pat["item"].match(b["text"]) and not pat["tip"].match(b["text"])):
                nxt = blocks[i + 1]["text"] if i + 1 < len(blocks) else ""
                if pat["period"].match(nxt) or pat["task"].match(nxt):
                    b["type"] = "lesson"
                    break
        for b in blocks:
            if b["type"] != "lesson":
                continue
            if re.match(r"^(选自|节选|习作例文|作者)", b["text"]):
                b["type"] = "heading"; continue
            m = re.match(r"^(\d{1,2})?\s*[＊*]?\s*(.+)$", b["text"].replace(" ", ""))
            no = int(m.group(1)) if m.group(1) else None
            title = re.sub(r"\d{1,3}$", "", m.group(2)).strip()
            if len(title) < 2:
                b["type"] = "heading"; continue
            b["text"], b["lesson_no"] = title, no
        if footer:
            offs.append(pg["page"] - footer)
        clean.append({"page": pg["page"], "book_page": footer, "height": H, "width": W, "blocks": blocks})
    offset = cfg.get("book_offset", "auto")
    if offset == "auto":
        offset = statistics.mode(offs) if offs else 0
        if offset and offset < 0:
            offset = 0
    for c in clean:
        if c["book_page"] is None and c["page"] > 1:
            c["book_page"] = c["page"] - int(offset)
    return clean, int(offset)

def extract(clean, cfg):
    A = {k: re.compile(v) for k, v in cfg["anchors"].items()}
    CHAPTER = cfg["chapter_heads"]
    MAT = re.compile(cfg["material_sections"])
    WORD = re.compile(cfg["word_sections"])
    HINT = re.compile(cfg["answer_hints"])
    SKIP = re.compile(r"约|下同|节选|作者|选自|注|分钟|单元|课时|版|编|略")
    CN = "一 二 三 四 五 六 七 八 九 十".split()
    st = dict(unit="", lesson_no=None, printed_no=None, lesson="", chapter_type="",
              chapter_no=None, period="", task="", minutes="", section="")
    records, tasks, materials, words, tips, rewards = [], [], [], [], [], []
    cur_task = cur_item = None
    lesson_counter = 0
    unit_seq = [0]
    pending = False
    last_page = None
    seq = collections.Counter()
    task_no = collections.Counter()

    def flush():
        nonlocal cur_task
        if cur_task:
            tasks.append(cur_task); cur_task = None

    def answer(text):
        j = re.search(r"[（(]\s*(√|×|✔|✕|／|/|对|错)\s*[)）]", text)
        if j:
            v = j.group(1).replace("／", "/")
            return ("对" if v in ("√", "对") else "错" if v in ("×", "错") else "对" if "/" in v else v), "高"
        ls = re.findall(r"[（(]\s*([A-DＡ-Ｄ])\s*[)）]", text)
        if ls:
            return "、".join(ls), "高"
        m = HINT.search(text)
        if m:
            frag = text[m.end():]
            frag = re.split(r"[。；，！？]", frag)[0].strip()
            if 2 <= len(frag) <= 28:
                return frag, "中"
        ps = [p for p in re.findall(r"[（(]([^（）()]{2,18})[)）]", text) if not SKIP.search(p)]
        if ps:
            return "、".join(ps), "低"
        return "", "无"

    def add(text, rectype=""):
        nonlocal cur_item
        tid = cur_task["任务单ID"] if cur_task else "FREE"
        seq[tid] += 1
        rid = f"{tid}-Q{seq[tid]:02d}" if cur_task else f"FREE-{len(records)+1:03d}"
        ans, conf = answer(text)
        no = ""
        m = re.match(r"^(\d{1,2})\s*[.、]", text)
        if m:
            no = m.group(1)
        q = re.sub(r"^(\d{1,2}\s*[.、]\s*|[.．、\s]+)", "", text).strip()
        rec = {"记录ID": rid, "单元": st["unit"], "章节序号": st["chapter_no"],
               "章节类型": st["chapter_type"] or cfg["lesson_type"], "课序": st["lesson_no"],
               "书上课号": st["printed_no"], "课名": st["lesson"], "课时": st["period"],
               "任务单": st["task"], "建议时长分钟": st["minutes"], "板块": st["section"],
               "题序": no, "题型": rectype or classify(st["section"], text), "题干": q,
               "参考答案": ans, "答案状态": "已抽取（置信高）" if conf == "高" else
                             "已抽取（建议核对）" if conf in ("中", "低") else "待人工核对",
               "书页": last_page}
        records.append(rec); cur_item = rec
        if cur_task:
            cur_task["题目数"] += 1

    for pg in clean:
        page = pg["page"]
        for b in pg["blocks"]:
            t, typ = b["text"], b["type"]
            if page <= int(cfg.get("front_pages", 0)):
                continue
            switch = last_page is not None and page != last_page
            last_page = page
            if switch and cur_item is not None and typ == "para" and not is_term(cur_item["题干"]):
                cur_item["题干"] += t
                continue
            if A["tip"].search(t):
                i = t.find("学习小贴士")
                tail = t[i:] if i >= 0 else t
                tips.append({"单元": st["unit"], "课名": st["lesson"], "课时": st["period"],
                             "任务单": st["task"], "板块": st["section"], "原文": tail, "书页": last_page})
                if cur_task:
                    cur_task["学习小贴士"] = (cur_task["学习小贴士"] + tail) if cur_task["学习小贴士"] else tail
                continue
            if A["unit_review"].match(t):
                flush(); cur_item = None; lesson_counter += 1
                st.update(unit=t.replace("复习任务单", ""), lesson_no=None, printed_no=None,
                          chapter_no=lesson_counter, lesson=t, chapter_type="单元复习任务单",
                          period="第一课时", task="", minutes="", section="")
                continue
            if t in CHAPTER and typ != "lesson":
                if t == "习作":
                    pending = True; continue
                flush(); cur_item = None; lesson_counter += 1
                st.update(lesson_no=None, printed_no=None, chapter_no=lesson_counter, lesson=t,
                          chapter_type=CHAPTER[t], period="第一课时", task="", minutes="", section="")
                continue
            if A["unit"].match(t) and typ != "lesson":
                flush(); cur_item = None
                st.update(unit=t, lesson_no=None, printed_no=None, lesson="", chapter_type="",
                          chapter_no=None, period="", task="", minutes="", section="")
                unit_seq[0] = 0
                continue
            if typ == "lesson":
                flush(); cur_item = None
                printed = b.get("lesson_no")
                lesson_counter += 1
                ctype = "习作" if pending else cfg["lesson_type"]
                if ctype == cfg["lesson_type"]:
                    unit_seq[0] += 1
                    local = unit_seq[0]
                else:
                    local = None
                st.update(lesson_no=local, printed_no=printed, chapter_no=lesson_counter, lesson=t,
                          chapter_type=ctype, period="第一课时" if ctype != cfg["lesson_type"] else "",
                          task="", minutes="", section="")
                pending = False
                continue
            if typ == "period":
                st["period"] = t; continue
            if typ == "task":
                flush(); cur_item = None
                mm = re.search(r"约?\s*(\d+)\s*分钟", t)
                key = (st["unit"], st["chapter_no"], st["period"])
                task_no[key] += 1
                n = task_no[key]
                st["task"] = "任务" + CN[min(n - 1, 9)]
                st["minutes"] = mm.group(1) if mm else ""
                st["section"] = ""
                tid = f"{cfg.get('id_prefix','S')}-C{st['chapter_no']}-L{st['lesson_no'] or 'X'}-{st['period'] or '全课'}-{st['task']}"
                cur_task = {"任务单ID": tid, "单元": st["unit"], "章节序号": st["chapter_no"],
                            "章节类型": st["chapter_type"] or cfg["lesson_type"], "课序": st["lesson_no"],
                            "书上课号": st["printed_no"], "课名": st["lesson"], "课时": st["period"],
                            "任务单": st["task"], "建议时长分钟": st["minutes"], "板块": [],
                            "题目数": 0, "学习小贴士": "", "书页起": last_page}
                continue
            if typ == "heading" and A["reward"].match(t):
                flush(); cur_item = None
                st["task"], st["minutes"], st["section"] = "奖励题", "", "奖励题"
                continue
            if typ == "section":
                st["section"] = t; cur_item = None
                if cur_task:
                    cur_task["板块"].append(t)
                continue
            if typ == "item":
                add(t); continue
            if typ == "para":
                if st["task"] == "奖励题":
                    rewards.append({"单元": st["unit"], "课名": st["lesson"], "原文": t, "书页": last_page})
                    continue
                if MAT.search(st["section"]) and len(t) >= 55:
                    materials.append({"单元": st["unit"], "课名": st["lesson"], "课时": st["period"],
                                      "任务单": st["task"], "板块": st["section"],
                                      "类型": "拓展阅读" if "拓展" in st["section"] else "课文选段",
                                      "原文": t, "字数": len(t), "书页": last_page})
                    continue
                if cur_item is not None and (not is_term(cur_item["题干"]) or len(t) >= 30):
                    if not is_term(cur_item["题干"]) or len(cur_item["题干"]) <= 24:
                        cur_item["题干"] += t
                        continue
                if WORD.search(st["section"]):
                    words.append({"单元": st["unit"], "课名": st["lesson"], "课时": st["period"],
                                  "任务单": st["task"], "板块": st["section"], "内容": t, "书页": last_page})
                    continue
                if st["chapter_type"] == "习作" and len(t) >= 10:
                    add(t, "习作指导"); continue
                if len(t) >= 10:
                    add(t, "板块说明/无编号题")
                continue
        flush()
    return records, tasks, materials, words, tips, rewards

def classify(section, text):
    pairs = [("字词认读", r"读词语|读多音字|读拼音|读字|认读"),
             ("书写默写", r"抄写|听写|拼写|默写"),
             ("朗读", r"读课文|自由读|齐读|朗读|读第|读选段|读关键句|读句子|读资料"),
             ("思维导图/填表", r"思维导图|填表|表格"),
             ("选择判断", r"选择|辨读|判断"),
             ("填空", r"填空"),
             ("拓展阅读", r"拓展"),
             ("背诵积累", r"背诵|积累|日积月累"),
             ("写话习作", r"写话|习作|仿写|练笔"),
             ("口头表达", r"复述|讲故事|交流|讨论|说说")]
    for name, pat in pairs:
        if re.search(pat, section or "") or re.search(pat, text[:20]):
            return name
    return "其他"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    for k, v in DEFAULTS.items():
        if k not in cfg:
            cfg[k] = v
        elif isinstance(v, dict):
            cfg[k] = {**v, **cfg[k]}
    workdir = cfg["workdir"]
    pages = []
    for p in sorted(glob.glob(os.path.join(workdir, "ocr_pages", "page_*.json"))):
        pages.append(json.load(open(p, encoding="utf-8")))
    clean, offset = clean_pages(pages, cfg)
    jdump("pages_clean.jsonl", clean, workdir)
    records, tasks, materials, words, tips, rewards = extract(clean, cfg)
    jdump("records.jsonl", records, workdir)
    jdump("tasklist.jsonl", tasks, workdir)
    jdump("materials.jsonl", materials, workdir)
    jdump("words.jsonl", words, workdir)
    jdump("tips.jsonl", tips, workdir)
    jdump("rewards.jsonl", rewards, workdir)
    json.dump({"offset": offset, "pages": len(clean),
               "chapters": [list(x) for x in sorted({(r["单元"], r["章节序号"], r["课名"]) for r in records},
                                                    key=lambda t: (str(t[0]), str(t[1]), str(t[2])))]},
              open(os.path.join(workdir, "outline.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"pages={len(clean)} offset={offset} records={len(records)} tasks={len(tasks)} "
          f"materials={len(materials)} words={len(words)} tips={len(tips)} rewards={len(rewards)}")
    print("low_answers:", sum(1 for r in records if r["答案状态"] == "待人工核对"))

if __name__ == "__main__":
    main()

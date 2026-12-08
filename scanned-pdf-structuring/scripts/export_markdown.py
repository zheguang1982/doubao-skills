"""导出阶段（Markdown）：把结构化结果写成大模型直接可读的 Markdown。

用法：
    python export_markdown.py --config config.json

输出（<outdir> 下）：
    <书名>.md                       全书单文件，按 单元 → 课 → 课时 → 任务单 → 板块 → 题目 排列
    <书名>_Markdown/index.md        索引表，带每章链接与规模
    <书名>_Markdown/NN_单元_NN_课名.md   分章文件，便于按课检索后单独喂给模型

配置项（可选）：
    md_split   默认 true，是否另出分章文件
    md_dir     分章目录名，默认 "<书名>_Markdown"
"""
import argparse, collections, json, os, re

ANSWER_TAIL = {"已抽取（置信高）": "", "已抽取（建议核对）": "（建议核对）"}
# 这些题型本来就没有书面答案，没抽到答案时不必逐条写“待人工核对”，否则整篇都是噪声
NO_ANSWER_TYPES = {"朗读", "口头表达", "板块说明/无编号题"}


def load(name, workdir):
    p = os.path.join(workdir, name)
    return [json.loads(l) for l in open(p, encoding="utf-8")] if os.path.exists(p) else []


def one(t):
    """压成单行，避免题干里的换行把 Markdown 结构冲散。"""
    return re.sub(r"\s+", " ", str(t or "")).strip()


def safe(s, limit=50):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "", one(s))
    return (s or "未命名")[:limit]


def h(n, text):
    return "#" * n + " " + text


def minutes(t):
    v = str(t.get("建议时长分钟", ""))
    return int(v) if v.isdigit() else 0


def chap_key_of(t):
    return (t.get("单元") or "", t.get("章节序号"), t.get("课名") or "未命名章节",
            t.get("章节类型") or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    workdir, title = cfg["workdir"], cfg.get("book_title", "结构化数据")
    outdir = cfg.get("outdir") or workdir
    os.makedirs(outdir, exist_ok=True)

    records = load("records.jsonl", workdir)
    tasks = load("tasklist.jsonl", workdir)
    materials = load("materials.jsonl", workdir)
    words = load("words.jsonl", workdir)
    tips = load("tips.jsonl", workdir)
    rewards = load("rewards.jsonl", workdir)

    # ---- 组装章节 ----
    chapters = collections.OrderedDict()
    task_to_chap, chap_by_lesson, chap_by_unit_lesson = {}, {}, {}
    for t in tasks:
        k = chap_key_of(t)
        ch = chapters.setdefault(k, {"key": k, "tasks": [], "records": [], "materials": [],
                                     "words": [], "tips": [], "rewards": []})
        ch["tasks"].append(t)
        task_to_chap[t["任务单ID"]] = ch
        name = t.get("课名") or ""
        if name:
            chap_by_lesson.setdefault(name, ch)
            chap_by_unit_lesson.setdefault((t.get("单元") or "", name), ch)

    orphans = []

    def match(unit, lesson):
        return chap_by_unit_lesson.get((unit or "", lesson or "")) or chap_by_lesson.get(lesson or "")

    for r in records:
        base = re.sub(r"-Q\d+$", "", r["记录ID"])
        ch = task_to_chap.get(base) or match(r.get("单元"), r.get("课名"))
        (ch["records"] if ch else orphans).append(r)
    for bucket, rows in (("materials", materials), ("words", words), ("tips", tips), ("rewards", rewards)):
        for m in rows:
            ch = match(m.get("单元"), m.get("课名"))
            if ch:
                ch[bucket].append(m)

    total_q = len(records)
    answered = sum(1 for r in records if str(r.get("答案状态", "")).startswith("已抽取"))
    total_task = len(tasks)
    total_min = sum(minutes(t) for t in tasks)

    # ---- 章节渲染 ----
    def render_chapter(ch, lv, with_title=True):
        k = ch["key"]
        unit, no, lesson, ctype = k
        out = []
        pages = [t["书页起"] for t in ch["tasks"] if isinstance(t.get("书页起"), int)]
        pages += [r["书页"] for r in ch["records"] if isinstance(r.get("书页"), int)]
        p0, p1 = (min(pages), max(pages)) if pages else (None, None)
        n_min = sum(minutes(t) for t in ch["tasks"])
        meta = [x for x in (unit, ctype) if x]
        printed = next((t.get("书上课号") for t in ch["tasks"] if t.get("书上课号")), None)
        if printed:
            meta.append(f"书上课号 {printed}")
        if ch["tasks"]:
            meta.append(f"{len(ch['tasks'])} 个任务单")
        if ch["records"]:
            meta.append(f"{len(ch['records'])} 题")
        if n_min:
            meta.append(f"约 {n_min} 分钟")
        if p0:
            meta.append(f"书页 {p0}" if p0 == p1 else f"书页 {p0}–{p1}")
        if with_title:
            out.append(h(lv, lesson))
            if meta:
                out.append("")
                out.append("> " + " · ".join(meta))
            out.append("")

        # 任务单按课时分组
        by_period = collections.OrderedDict()
        for t in ch["tasks"]:
            by_period.setdefault((t.get("课时") or "").strip() or "全课", []).append(t)

        rec_by_task = collections.OrderedDict()
        for r in ch["records"]:
            rec_by_task.setdefault(re.sub(r"-Q\d+$", "", r["记录ID"]), []).append(r)

        for period, ts in by_period.items():
            show_period = len(by_period) > 1 or period not in ("", "全课")
            if show_period:
                out.append(h(lv + 1, period))
                out.append("")
            for t in ts:
                m = minutes(t)
                head = t.get("任务单") or "任务单"
                out.append(h(lv + 2, head + (f"（约 {m} 分钟）" if m else "")))
                out.append("")
                tip = one(t.get("学习小贴士"))
                if tip:
                    tip = re.sub(r"^学习小贴士[：:]\s*", "", tip)
                    out.append("> 学习小贴士：" + tip)
                    out.append("")
                rows = rec_by_task.get(t["任务单ID"], [])
                if not rows:
                    out.append("（本题单未抽取到编号题目，多为纯读、纯说或同桌互查活动）")
                    out.append("")
                section = None
                for i, r in enumerate(rows, 1):
                    sec = one(r.get("板块"))
                    if sec and sec != section:
                        out.append(f"**{sec}**")
                        out.append("")
                        section = sec
                    tag = f"【{r['题型']}】" if r.get("题型") else ""
                    page = f"（书页 {r['书页']}）" if r.get("书页") else ""
                    out.append(f"{i}. {tag}{one(r.get('题干'))}{page}")
                    st = str(r.get("答案状态", ""))
                    ans = one(r.get("参考答案"))
                    if ans:
                        out.append(f"   - 答案：{ans}{ANSWER_TAIL.get(st, '')}")
                    elif st == "待人工核对" and r.get("题型") not in NO_ANSWER_TYPES:
                        out.append("   - 答案：待人工核对（原书印在填空处，需回看原页）")
                    out.append("")

            # 素材、字词、小贴士、奖励题，挂在章末（按首次出现顺序）
        def block(name, items, fmt):
            if not items:
                return
            out.append(h(lv + 1, name))
            out.append("")
            for it in items:
                out.append(fmt(it))
            out.append("")

        block("选段素材", ch["materials"],
              lambda m: f"> **{m.get('类型') or '素材'}**（{m.get('课时') or '全课'} · {m.get('任务单') or ''}"
                        f"{' · ' + str(m.get('书页')) + ' 页' if m.get('书页') else ''}）\n>\n> "
                        + one(m.get("原文")).replace("\n", " "))
        block("字词", ch["words"],
              lambda w: f"- {('（' + w.get('课时') + '）') if w.get('课时') else ''}{one(w.get('内容'))}")
        block("学习小贴士", ch["tips"], lambda t: f"- {one(t.get('原文'))}")
        block("奖励题（分层作业）", ch["rewards"], lambda r: f"- {one(r.get('原文'))}")
        return "\n".join(out).rstrip() + "\n"

    # ---- 全书单文件 ----
    head = [
        h(1, title),
        "",
        f"> 由扫描件清洗得到：{len(chapters)} 个章节、{total_task} 个任务单、{total_q} 条题目；"
        f"建议时长合计 {total_min} 分钟；答案可直接抽取 {answered} 条（{answered / max(total_q, 1):.1%}）。",
        "",
        h(2, "使用说明"),
        "",
        "- 层级：单元 → 课 → 课时 → 任务单 → 板块 → 题目；题干后括号内为书内页码，可回查原图。",
        "- 答案行以 `- 答案：` 开头；标“待人工核对”的题目，原书把答案印在填空处，OCR 拆不开，不要直接当标准答案用。",
        "- 需要生成同类任务单时，把某一课的整段（含板块顺序、题量与时长）作为样例给模型，比只给单题更可控。",
        "",
        h(2, "目录"),
        "",
    ]
    toc, cur_unit = [], None
    for ch in chapters.values():
        unit, no, lesson, ctype = ch["key"]
        if unit and unit != cur_unit:
            toc.append(f"- **{unit}**")
            cur_unit = unit
        label = f"{no} {lesson}" if no is not None else lesson
        toc.append(f"  - {label}（{len(ch['tasks'])} 任务单 / {len(ch['records'])} 题）" if unit
                   else f"- {label}（{len(ch['tasks'])} 任务单 / {len(ch['records'])} 题）")
    body = head + toc + [""]
    cur_unit = None
    for ch in chapters.values():
        unit = ch["key"][0]
        if unit and unit != cur_unit:
            body += [h(2, unit), ""]
            cur_unit = unit
        body.append(render_chapter(ch, 3))
    if orphans:
        body += [h(2, "未归入章节的题目"), "",
                 "> 这些题目在原文里没有识别到所属课，先单独存放，核对后再归位。", ""]
        for i, r in enumerate(orphans, 1):
            body.append(f"{i}. 【{r.get('题型', '')}】{one(r.get('题干'))}（书页 {r.get('书页')}）")
        body.append("")
    body += [h(2, "版权与边界"), "",
             "清洗结果仅在授权范围内使用，不公开传播、不用于模型训练；识别存疑处一律以原页为准。", ""]
    fp = os.path.join(outdir, f"{title}.md")
    open(fp, "w", encoding="utf-8").write("\n".join(body).rstrip() + "\n")

    # ---- 分章文件 + 索引 ----
    md_dir = os.path.join(outdir, cfg.get("md_dir") or f"{title}_Markdown")
    files = []
    if cfg.get("md_split", True):
        os.makedirs(md_dir, exist_ok=True)
        for i, ch in enumerate(chapters.values(), 1):
            unit, no, lesson, ctype = ch["key"]
            fn = f"{i:02d}_{safe(unit or '未分单元', 8)}_{safe(lesson, 40)}.md"
            open(os.path.join(md_dir, fn), "w", encoding="utf-8").write(render_chapter(ch, 1))
            files.append((fn, ch))

        idx = [h(1, f"{title} · Markdown 索引"), "",
               f"> {len(chapters)} 章 / {total_task} 任务单 / {total_q} 题。全书单文件见 `{title}.md`；"
               "按课检索请直接打开对应分章文件。", "",
               "| # | 单元 | 课名 | 类型 | 任务单 | 题目 | 时长(分) | 文件 |",
               "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for i, (fn, ch) in enumerate(files, 1):
            unit, no, lesson, ctype = ch["key"]
            idx.append(f"| {i} | {unit or '-'} | {lesson} | {ctype or '-'} | {len(ch['tasks'])} | "
                       f"{len(ch['records'])} | {sum(minutes(t) for t in ch['tasks'])} | [{fn}]({fn}) |")
        idx += ["", "## 核对提示", "",
                f"- 答案可直接抽取 {answered} / {total_q} 条，其余标“待人工核对”。",
                "- 注音与声调、词语表顺序、思维导图与表格题，涉及处一律回看原页。", ""]
        open(os.path.join(md_dir, "index.md"), "w", encoding="utf-8").write("\n".join(idx))

    print("saved", fp)
    if files:
        print("md dir", md_dir, f"({len(files)} 章节 + index.md)")
    print(f"chapters={len(chapters)} tasks={total_task} records={total_q} orphans={len(orphans)}")


if __name__ == "__main__":
    main()
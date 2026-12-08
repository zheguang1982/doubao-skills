"""导出阶段：一个总库工作簿 + 大模型可用 JSONL + OCR 校样 + 质检摘要。

用法：
    python export_workbook.py --config config.json

输出（<outdir> 下）：
    <书名>_结构化总库.xlsx     一个文件装下全部表
    <书名>_数据集.jsonl        一行一个任务单（含题目与答案）
    <书名>_选段素材库.jsonl
    <书名>_OCR校样.txt
    <书名>_质检摘要.md
"""
import argparse, collections, json, os, re, statistics
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD_FILL = PatternFill("solid", fgColor="2F5597")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=11)

def load(name, workdir):
    p = os.path.join(workdir, name)
    return [json.loads(l) for l in open(p, encoding="utf-8")] if os.path.exists(p) else []

def sheet(wb, name, rows, widths, wrap=()):
    ws = wb.create_sheet(name)
    if not rows:
        ws["A1"] = "无数据"; return ws
    df = pd.DataFrame(rows)
    ws.append(list(df.columns))
    for c in range(1, len(df.columns) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = HEAD_FILL; cell.font = HEAD_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for rec in df.itertuples(index=False):
        ws.append(["" if (isinstance(v, float) and pd.isna(v)) else v for v in rec])
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for c in wrap:
        for row in ws.iter_rows(min_row=2, min_col=c, max_col=c):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    workdir = cfg["workdir"]
    outdir = cfg.get("outdir") or workdir
    title = cfg.get("book_title", "结构化数据")
    os.makedirs(outdir, exist_ok=True)

    records = load("records.jsonl", workdir)
    tasks = load("tasklist.jsonl", workdir)
    materials = load("materials.jsonl", workdir)
    words = load("words.jsonl", workdir)
    tips = load("tips.jsonl", workdir)
    rewards = load("rewards.jsonl", workdir)
    pages = load("pages_clean.jsonl", workdir)

    # 层级 JSONL
    by_task = collections.OrderedDict()
    for t in tasks:
        by_task[t["任务单ID"]] = {**{k: t.get(k) for k in
                                   ("任务单ID", "单元", "章节序号", "章节类型", "课序", "课名",
                                    "课时", "任务单", "板块", "学习小贴士", "书页起")},
                                 "建议时长分钟": int(t["建议时长分钟"]) if str(t["建议时长分钟"]).isdigit() else None,
                                 "题目": []}
    for r in records:
        base = re.sub(r"-Q\d+$", "", r["记录ID"])
        node = by_task.setdefault(base, {"任务单ID": base, "单元": r["单元"], "课名": r["课名"],
                                         "课时": r["课时"], "任务单": r["任务单"], "题目": []})
        node["题目"].append({"题序": r["题序"], "题型": r["题型"], "板块": r["板块"], "题干": r["题干"],
                             "参考答案": r["参考答案"], "答案状态": r["答案状态"], "书页": r["书页"]})
    jl = os.path.join(outdir, f"{title}_数据集.jsonl")
    with open(jl, "w", encoding="utf-8") as f:
        for v in by_task.values():
            f.write(json.dumps(v, ensure_ascii=False) + "\n")
    mj = os.path.join(outdir, f"{title}_选段素材库.jsonl")
    with open(mj, "w", encoding="utf-8") as f:
        for m in materials:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")

    # OCR 校样
    pf = os.path.join(outdir, f"{title}_OCR校样.txt")
    with open(pf, "w", encoding="utf-8") as f:
        for pg in pages:
            if not pg["blocks"]:
                continue
            f.write(f"\n===== PDF第{pg['page']}页 / 书页{pg['book_page']} =====\n")
            for b in pg["blocks"]:
                pre = {"task": "【任务单】", "section": "【板块】", "lesson": "【课】", "period": "【课时】",
                       "heading": "【标题】", "tip": "【小贴士】"}.get(b["type"], "")
                f.write(pre + b["text"] + "\n")

    # 统计
    chap = collections.OrderedDict()
    for t in tasks:
        k = (t["单元"], t["章节序号"], t["课名"], t["章节类型"])
        d = chap.setdefault(k, {"任务单数": 0, "题目数": 0, "时长": 0, "答案可抽": 0})
        d["任务单数"] += 1; d["题目数"] += t["题目数"]
        if str(t["建议时长分钟"]).isdigit():
            d["时长"] += int(t["建议时长分钟"])
    for r in records:
        k = (r["单元"], r["章节序号"], r["课名"], r["章节类型"])
        if k in chap and r["答案状态"].startswith("已抽取"):
            chap[k]["答案可抽"] += 1

    # 低置信度行
    low = []
    import glob
    for p in sorted(glob.glob(os.path.join(workdir, "ocr_pages", "page_*.json"))):
        o = json.load(open(p, encoding="utf-8"))
        bp = next((x["book_page"] for x in pages if x["page"] == o["page"]), None)
        for l in o["lines"]:
            if l["score"] < 0.80 and len(l["text"]) >= 8:
                low.append({"PDF页": o["page"], "书页": bp, "置信度": round(l["score"], 2), "文本": l["text"]})
    low.sort(key=lambda x: (x["PDF页"], -x["置信度"]))
    all_scores = []
    for p in sorted(glob.glob(os.path.join(workdir, "ocr_pages", "page_*.json"))):
        o = json.load(open(p, encoding="utf-8"))
        all_scores += [l["score"] for l in o["lines"]]

    n_chap, n_task, n_q = len(chap), len(tasks), len(records)
    answered = sum(1 for r in records if r["答案状态"].startswith("已抽取"))
    total_min = sum(int(t["建议时长分钟"]) for t in tasks if str(t["建议时长分钟"]).isdigit())

    wb = Workbook()
    ws0 = wb.active; ws0.title = "00_使用指南"
    ws0.column_dimensions["A"].width = 120
    guide = [
        ("这本表怎么用", "t"),
        (f"{title} 的结构化结果：{n_chap} 个章节、{n_task} 个任务单、{n_q} 条题目，另附素材、字词、小贴士、奖励题、统计、待校对行、全书原文与 JSON。", ""),
        ("", ""),
        ("三分钟上手", "h"),
        ("第 1 步：在“01_任务单清单”看“板块序列”一列，它是这堂课的结构骨架。", ""),
        ("第 2 步：到“03_选段素材”按课名筛选，取得课文原段作为语料。", ""),
        ("第 3 步：骨架 + 语料一起给模型，要求按同样板块顺序、题量、难度生成新任务单，答案单列。", ""),
        ("第 4 步：改造现成题，从“02_题目明细”按题型筛选，把题干与参考答案一起给模型。", ""),
        ("", ""),
        ("表清单", "h"),
        (f"01_任务单清单（{n_task} 行）：任务单骨架、板块序列、建议时长、题数、小贴士。", ""),
        (f"02_题目明细（{n_q} 行）：题型、板块、题干、参考答案、答案状态、书页。", ""),
        (f"03_选段素材（{len(materials)} 行）：课文原段与拓展阅读，命题语料。", ""),
        (f"04_字词表（{len(words)} 行）：词语、多音字、听写内容。", ""),
        (f"05_学习小贴士（{len(tips)} 行）：方法与提示语，可做答题支架。", ""),
        (f"06_奖励题（{len(rewards)} 行）：分层作业素材。", ""),
        (f"07_按课统计（{n_chap} 行）：任务单数、题数、时长、可抽答案数。", ""),
        (f"08_待校对行（{len(low)} 行）：OCR 置信度低于 0.80 的长行，按可信度升序，逐字校对优先清单。", ""),
        ("09_全书原文：逐页文本，带页码，用于原文检索与核对。", ""),
        ("10_任务单JSON：一行一个任务单的完整 JSON，可直接贴给模型或入库。", ""),
        ("11_清洗说明：字段口径、已知误差与使用边界。", ""),
        ("", ""),
        ("必须核对的部分", "h"),
        ("1. 参考答案：仅约 %.0f%% 题目能自动确认，其余标“待人工核对”——原书把答案印在原句空格处，OCR 拆不开，用前按“书页”回查原图。" % (answered / max(n_q, 1) * 100), ""),
        ("2. 注音、拼音声调识别不稳；词语表可能顺序打乱；思维导图与表格题建议以原页为准。", ""),
    ]
    r0 = 1
    for text, kind in guide:
        if kind == "t":
            c = ws0.cell(row=r0, column=1, value=text); c.font = Font(bold=True, size=16, color="2F5597")
        elif kind == "h":
            c = ws0.cell(row=r0, column=1, value=text); c.font = Font(bold=True, size=12, color="1F3864")
        elif text:
            c = ws0.cell(row=r0, column=1, value=text)
            c.font = Font(size=11); c.alignment = Alignment(wrap_text=True, vertical="top")
            ws0.row_dimensions[r0].height = max(18, 15 * (len(text) // 46 + 1))
        r0 += 1

    sheet(wb, "01_任务单清单", [{"任务单ID": t["任务单ID"], "单元": t["单元"], "章节序号": t["章节序号"],
                             "章节类型": t["章节类型"], "课名": t["课名"], "书上课号": t.get("书上课号"),
                             "课时": t["课时"], "任务单": t["任务单"],
                             "建议时长分钟": int(t["建议时长分钟"]) if str(t["建议时长分钟"]).isdigit() else None,
                             "板块数": len(t["板块"]), "板块序列": " ｜ ".join(t["板块"]),
                             "题目数": t["题目数"], "学习小贴士": t["学习小贴士"], "书页起": t["书页起"]} for t in tasks],
          [24, 10, 9, 13, 20, 8, 9, 8, 10, 7, 40, 7, 36, 8], wrap=(11, 13))
    sheet(wb, "02_题目明细", [{"记录ID": r["记录ID"], "单元": r["单元"], "课名": r["课名"],
                            "章节类型": r["章节类型"], "书上课号": r.get("书上课号"), "课时": r["课时"],
                            "任务单": r["任务单"], "建议时长分钟": r["建议时长分钟"], "板块": r["板块"],
                            "题序": r["题序"], "题型": r["题型"], "题干": r["题干"],
                            "参考答案": r["参考答案"], "答案状态": r["答案状态"], "书页": r["书页"]} for r in records],
          [26, 10, 18, 13, 8, 9, 8, 10, 26, 6, 12, 60, 18, 15, 7], wrap=(9, 12, 13))
    sheet(wb, "03_选段素材", [{"单元": m["单元"], "课名": m["课名"], "课时": m["课时"], "任务单": m["任务单"],
                            "板块": m["板块"], "类型": m["类型"], "字数": m["字数"], "原文": m["原文"],
                            "书页": m["书页"]} for m in materials], [10, 18, 9, 8, 26, 10, 7, 90, 7], wrap=(8,))
    sheet(wb, "04_字词表", [{"单元": w["单元"], "课名": w["课名"], "课时": w["课时"], "任务单": w["任务单"],
                          "板块": w["板块"], "内容": w["内容"], "书页": w["书页"]} for w in words],
          [10, 18, 9, 8, 26, 80, 7], wrap=(6,))
    sheet(wb, "05_学习小贴士", [{"单元": t["单元"], "课名": t["课名"], "课时": t["课时"], "任务单": t["任务单"],
                             "板块": t["板块"], "学习小贴士": t["原文"], "书页": t["书页"]} for t in tips],
          [10, 18, 9, 8, 26, 80, 7], wrap=(6,))
    sheet(wb, "06_奖励题", [{"单元": r["单元"], "课名": r["课名"], "内容": r["原文"], "书页": r["书页"]} for r in rewards],
          [10, 18, 90, 7], wrap=(3,))
    sheet(wb, "07_按课统计", [{"单元": k[0], "章节序号": k[1], "课名": k[2], "章节类型": k[3],
                            "任务单数": v["任务单数"], "题目数": v["题目数"],
                            "建议时长合计(分钟)": v["时长"], "答案可直接抽取题数": v["答案可抽"]}
                          for k, v in chap.items()], [10, 9, 20, 14, 9, 8, 16, 15])
    if low:
        sheet(wb, "08_待校对行", low, [8, 8, 8, 80], wrap=(4,))
    ws9 = wb.create_sheet("09_全书原文")
    ws9.append(["PDF页", "书页", "类型", "原文"])
    for cell in ws9[1]:
        cell.fill = HEAD_FILL; cell.font = HEAD_FONT
    TYPE_CN = {"task": "任务单", "section": "板块", "lesson": "课", "period": "课时",
               "heading": "标题", "tip": "小贴士", "item": "题目", "para": "正文", "vertical": "竖排"}
    for pg in pages:
        for b in pg["blocks"]:
            ws9.append([pg["page"], pg["book_page"], TYPE_CN.get(b["type"], b["type"]), b["text"]])
    for i, w in enumerate([8, 8, 9, 95], 1):
        ws9.column_dimensions[get_column_letter(i)].width = w
    for row in ws9.iter_rows(min_row=2, min_col=4, max_col=4):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws9.freeze_panes = "A2"
    ws10 = wb.create_sheet("10_任务单JSON")
    ws10.append(["任务单ID", "单元", "课名", "课时", "任务单", "JSON"])
    for cell in ws10[1]:
        cell.fill = HEAD_FILL; cell.font = HEAD_FONT
    for t in by_task.values():
        ws10.append([t.get("任务单ID"), t.get("单元"), t.get("课名"), t.get("课时"),
                     t.get("任务单"), json.dumps(t, ensure_ascii=False)])
    for i, w in enumerate([24, 10, 18, 9, 8, 120], 1):
        ws10.column_dimensions[get_column_letter(i)].width = w
    for row in ws10.iter_rows(min_row=2, min_col=6, max_col=6):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws10.freeze_panes = "A2"

    ws11 = wb.create_sheet("11_清洗说明")
    ws11.column_dimensions["A"].width = 120
    notes = [
        "字段口径",
        "章节序号：全书按出现顺序递增；课序：单元内课文序号（习作、语文园地为空）；书上课号：书上印刷的课序号，OCR 可能缺失或误读。",
        "任务单：同一课时内按出现顺序重排为任务一至任务四（原书序号 OCR 常缺字），奖励题单列。建议时长取卷面“（约X分钟）”。",
        "书页：书内页码；与 PDF 页号的偏移见 outline.json 的 offset。",
        "",
        "已知误差",
        f"全书文本行平均置信度 {statistics.mean(all_scores):.3f}，低置信度长行 {len(low)} 条，见“08_待校对行”。",
        "参考答案仅抽取可确定形态（选项字母、判断符号、提示词后分句），其余需按书页回查原图。",
        "注音与拼音声调、词语表排列顺序、思维导图与表格单元格归属均可能出错，涉及这些内容以原页为准。",
        "",
        "版权",
        "清洗结果仅在授权范围内使用，不公开传播、不用于模型训练或商业用途。",
    ]
    r = 1
    for text in notes:
        c = ws11.cell(row=r, column=1, value=text)
        if text in ("字段口径", "已知误差", "版权"):
            c.font = Font(bold=True, size=12, color="1F3864")
        elif text:
            c.font = Font(size=11); c.alignment = Alignment(wrap_text=True, vertical="top")
            ws11.row_dimensions[r].height = max(18, 15 * (len(text) // 46 + 1))
        r += 1

    xp = os.path.join(outdir, f"{title}_结构化总库.xlsx")
    wb.save(xp)

    # 质检摘要
    md = os.path.join(outdir, f"{title}_质检摘要.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(f"""# {title} 清洗质检摘要

- 页面：{len(pages)} 页；章节 {n_chap} 个；任务单 {n_task} 个；题目 {n_q} 条
- 素材 {len(materials)} 条；字词 {len(words)} 条；小贴士 {len(tips)} 条；奖励题 {len(rewards)} 条
- 建议时长合计 {total_min} 分钟；答案可直接抽取 {answered} 条（{answered / max(n_q, 1):.1%}）
- 文本行平均置信度 {statistics.mean(all_scores):.3f}；低置信度长行 {len(low)} 条

## 必须人工核对
1. 参考答案（约 {100 - answered / max(n_q, 1) * 100:.0f}% 题目）：原书答案印在题干空格处，OCR 无法拆分。
2. 注音与拼音声调。
3. 词语表顺序、思维导图与表格题结构。

## 建议的复核动作
- 随机抽 3 页对照原图，检查锚点（课/课时/任务单/板块）是否切对。
- 检查 outline.json 的 offset 是否全书一致。
- 先看“08_待校对行”前 50 行，判断是否属于系统性误差。
""")
    print("saved", xp)
    print("jsonl", jl, "| material jsonl", mj, "| proof", pf, "| qc", md)
    print(f"records={n_q} tasks={n_task} answered={answered} low_lines={len(low)}")

if __name__ == "__main__":
    main()

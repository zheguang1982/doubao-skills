# -*- coding: utf-8 -*-
"""读书会记录（学习心得）文档生成脚本。

用法：
    python fill_record.py content.json -o 输出文件.docx

content.json 字段（UTF-8）：
    name        姓名，如 "付鑫鑫"
    time        学习时间，如 "2026.12"（可省略，省略则自动取当月）
    topic       学习内容（读书会主题）
    excerpt     精彩内容摘录（约150字，单段）
    gains       学习收获（约400字；多段时用 \n 分隔，建议4-5段）
    confusion   困惑1条（以"困惑："开头，约30字）
    suggestion  建议1条（以"建议："开头，约30字）
    title       可选，覆盖标题；省略则沿用模板标题

输出：把内容写入模板表格，保留原字体（仿宋 小四/14pt）、1.5倍行距、首行缩进2字符与表格框线。
"""

import argparse
import copy
import datetime
import json
import os
import re
import sys

import docx
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.text.paragraph import Paragraph

FONT_NAME = "仿宋"        # 表头/标签字体
FONT_SIZE = Pt(14)        # 表头四号
BODY_FONT = "宋体"         # 正文（摘录/收获/困惑建议）
BODY_SIZE = Pt(12)        # 正文小四
BODY_INDENT = Pt(24)      # 正文首行缩进 2 字符
DEFAULT_TEMPLATE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "assets",
    "读书会记录模板.docx",
)

# 字数控制区间：(下限, 上限)
LIMITS = {
    "excerpt": (140, 170),
    "gains": (370, 460),
    "confusion": (26, 36),
    "suggestion": (26, 36),
}


def zh_len(text):
    """按去空白后的字符数统计字数（中文标点计入）。"""
    return len(re.sub(r"\s", "", text or ""))


def make_run(paragraph, text, font_name, size):
    run = paragraph.add_run(text)
    run.font.name = font_name
    run.font.size = size
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.insert(0, rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), font_name)
    return run


def fill_cell(cell, paragraphs, font_name=FONT_NAME, size=FONT_SIZE, first_indent=None):
    """用 paragraphs（字符串列表）填充单元格，保留原有段落格式。"""
    texts = [t for t in paragraphs if t is not None]
    if not texts:
        texts = [""]

    paras = cell.paragraphs
    for extra in paras[1:]:
        extra._element.getparent().remove(extra._element)
    first = cell.paragraphs[0]
    for run in list(first.runs):
        run._element.getparent().remove(run._element)
    if first_indent is not None:
        first.paragraph_format.first_line_indent = first_indent

    base = copy.deepcopy(first._element)
    make_run(first, texts[0], font_name, size)
    for text in texts[1:]:
        new_el = copy.deepcopy(base)
        cell._tc.append(new_el)
        make_run(Paragraph(new_el, cell), text, font_name, size)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("content", help="内容 JSON 文件路径")
    parser.add_argument("-o", "--output", required=True, help="输出 docx 路径")
    parser.add_argument("-t", "--template", default=DEFAULT_TEMPLATE, help="模板 docx 路径")
    args = parser.parse_args()

    with open(args.content, "r", encoding="utf-8") as f:
        data = json.load(f)

    for key in ("name", "topic", "excerpt", "gains", "confusion", "suggestion"):
        if not str(data.get(key, "")).strip():
            sys.exit(f"缺少必填字段：{key}")

    doc = docx.Document(args.template)
    table = doc.tables[0]

    # 可选：替换标题
    title = str(data.get("title", "")).strip()
    if title:
        head = doc.paragraphs[0]
        if head.runs:
            head.runs[0].text = title
            for run in head.runs[1:]:
                run.text = ""

    time_value = str(data.get("time", "")).strip()
    if not time_value:
        time_value = datetime.date.today().strftime("%Y.%m")

    # 第一行：姓名 / 学习时间 / 学习内容（表头值，沿用仿宋四号）
    fill_cell(table.rows[0].cells[1], [str(data["name"]).strip()])
    fill_cell(table.rows[0].cells[3], [time_value])
    fill_cell(table.rows[0].cells[5], [str(data["topic"]).strip()])

    # 精彩内容摘录（单段，宋体小四，首行缩进2字符）
    fill_cell(table.rows[1].cells[1], [str(data["excerpt"]).strip()],
              BODY_FONT, BODY_SIZE, BODY_INDENT)

    # 学习收获（多段）
    gains = [p.strip() for p in str(data["gains"]).split("\n") if p.strip()]
    fill_cell(table.rows[2].cells[1], gains, BODY_FONT, BODY_SIZE, BODY_INDENT)

    # 困惑与建议（两条，顶格）
    fill_cell(
        table.rows[3].cells[1],
        [str(data["confusion"]).strip(), str(data["suggestion"]).strip()],
        BODY_FONT, BODY_SIZE, Pt(0),
    )

    out_dir = os.path.dirname(os.path.abspath(args.output))
    os.makedirs(out_dir, exist_ok=True)

    # 行高改为随内容自适应，避免内容未填满时出现大片空白
    for row in table.rows:
        trpr = row._tr.trPr
        if trpr is None:
            continue
        for height in trpr.findall(qn("w:trHeight")):
            trpr.remove(height)

    doc.save(args.output)

    # 字数自检
    print(f"已生成：{args.output}")
    checks = [
        ("精彩内容摘录", zh_len(data["excerpt"]), LIMITS["excerpt"]),
        ("学习收获", zh_len(str(data["gains"])), LIMITS["gains"]),
        ("困惑", zh_len(data["confusion"]), LIMITS["confusion"]),
        ("建议", zh_len(data["suggestion"]), LIMITS["suggestion"]),
    ]
    ok = True
    for label, length, (low, high) in checks:
        flag = "OK" if low <= length <= high else "超范围"
        if flag != "OK":
            ok = False
        print(f"  {label}：{length} 字（建议 {low}-{high}）{flag}")
    print("  学习内容：%d 字" % zh_len(data["topic"]))
    if not ok:
        print("提示：字数超出建议区间，需回到正文调整后重新生成。")
        sys.exit(2)


if __name__ == "__main__":
    main()

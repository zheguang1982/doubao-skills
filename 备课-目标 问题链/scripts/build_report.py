#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""备课-目标 问题链：目标研制与四步诊断 Word 报告生成器。

用法:
  python build_report.py --data result.json --out 报告.docx [--steps 0,1,2,3,4]

步骤编号：step0=定标（五步三问法）、step1=透视、step2=诊断、step3=分层、step4=补阶。
"""

import argparse
import json
import os
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

HEI = "黑体"
SONG = "宋体"
KAI = "楷体"

C_TITLE = (0x1F, 0x1F, 0x1F)
C_MAIN = (0x26, 0x21, 0x5C)
C_SUB = (0x53, 0x4A, 0xB7)
C_BODY = (0x2C, 0x2C, 0x2A)
C_MUTE = (0x6B, 0x6A, 0x66)


def _font(run, name=SONG, size=11, bold=False, color=C_BODY, italic=False):
    run.font.name = name
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor(*color)
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(rf)
    rf.set(qn("w:eastAsia"), name)
    rf.set(qn("w:ascii"), name)
    rf.set(qn("w:hAnsi"), name)
    return run


def para(doc, text="", name=SONG, size=11, bold=False, color=C_BODY,
         align=None, space_before=0, space_after=4, indent=0, italic=False):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.4
    if indent:
        pf.left_indent = Pt(indent)
    if text:
        _font(p.add_run(text), name, size, bold, color, italic)
    return p


def h1(doc, text):
    return para(doc, text, HEI, 16, True, C_MAIN, space_before=16, space_after=8)


def h2(doc, text):
    return para(doc, text, HEI, 13, True, C_SUB, space_before=10, space_after=4)


def body(doc, text, indent=0, color=C_BODY, size=11, bold=False, space_before=0):
    return para(doc, text, SONG, size, bold, color, indent=indent, space_before=space_before)


def bullets(doc, items, marker="· ", indent=14, size=11, color=C_BODY):
    for it in items or []:
        if isinstance(it, dict):
            it = "　".join("%s：%s" % (k, v) for k, v in it.items() if v)
        para(doc, marker + str(it), SONG, size, False, color, indent=indent, space_after=2)


def table(doc, headers, rows, widths=None):
    if not rows:
        return
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        _font(hdr[i].paragraphs[0].add_run(str(h)), HEI, 10.5, True, C_MAIN)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            if i >= len(headers):
                break
            cells[i].text = ""
            _font(cells[i].paragraphs[0].add_run("" if v is None else str(v)), SONG, 10.5, False, C_BODY)
    if widths:
        for r in t.rows:
            for i, w in enumerate(widths):
                if i < len(r.cells):
                    r.cells[i].width = Pt(w)
    para(doc, "", space_after=2)


def kv(doc, pairs, key_color=C_SUB):
    for k, v in pairs:
        if not v:
            continue
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.4
        _font(p.add_run(k + "　"), HEI, 11, True, key_color)
        _font(p.add_run(str(v)), SONG, 11, False, C_BODY)


STEP_TITLES = {
    "step0": "步骤零 · 定标：五步三问法教学目标",
    "step1": "步骤一 · 透视：底层关联盲区与新解读视角",
    "step2": "步骤二 · 诊断：认知误区与核心探究点",
    "step3": "步骤三 · 分层：问题层级判定与现场改造",
    "step4": "步骤四 · 补阶：问题链跨度与过渡设计",
}


def build(doc, data, steps):
    meta = data.get("meta", {}) or {}

    para(doc, "备课目标与问题链诊断报告", HEI, 22, True, C_TITLE,
         align=WD_ALIGN_PARAGRAPH.CENTER, space_before=0, space_after=4)
    sub = "　".join(str(meta[k]) for k in ("课题", "年级册次", "版本", "单元") if meta.get(k))
    para(doc, sub, HEI, 12, False, C_MUTE, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    if meta.get("日期"):
        para(doc, meta["日期"], SONG, 10, False, C_MUTE,
             align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10)

    for step in steps:
        block = data.get(step)
        if not block:
            continue
        h1(doc, STEP_TITLES.get(step, step))

        if block.get("输入摘要"):
            para(doc, "输入材料：" + str(block["输入摘要"]), KAI, 10.5, False, C_MUTE, space_after=6)

        if step == "step0":
            _step0(doc, block)
        elif step == "step1":
            _step1(doc, block)
        elif step == "step2":
            _step2(doc, block)
        elif step == "step3":
            _step3(doc, block)
        elif step == "step4":
            _step4(doc, block)

    _check(doc, data.get("一致性核验"))


def _step0(doc, b):
    if b.get("五步留痕"):
        h2(doc, "A　五步留痕")
        table(doc, ["步", "结论", "依据"],
              [[x.get("步", ""), x.get("结论", ""), x.get("依据", "")] for x in b["五步留痕"]],
              widths=[70, 200, 190])

    if b.get("学习目标"):
        h2(doc, "B　学习目标")
        for i, x in enumerate(b["学习目标"], 1):
            kv(doc, [("目标%d" % i, x.get("目标", ""))], C_MAIN)
            tags = "　".join("〔%s〕" % t for t in (x.get("素养"), x.get("评价任务")) if t)
            if tags:
                para(doc, tags, KAI, 10, False, C_MUTE, indent=14, space_after=4)

    if b.get("三问拆解"):
        h2(doc, "C　三问拆解")
        table(doc, ["目标", "过程", "结果", "表现"],
              [[x.get("目标", ""), x.get("过程", ""), x.get("结果", ""), x.get("表现", "")]
               for x in b["三问拆解"]],
              widths=[60, 140, 130, 130])

    if b.get("五查"):
        h2(doc, "D　五查自检")
        table(doc, ["#", "查项", "结果", "说明"],
              [[x.get("编号", ""), x.get("查项", ""), x.get("结果", ""), x.get("说明", "")]
               for x in b["五查"]],
              widths=[24, 120, 50, 266])

    if b.get("评估任务"):
        h2(doc, "E　评估任务")
        bullets(doc, b["评估任务"])
    if b.get("备注"):
        para(doc, b["备注"], KAI, 10.5, False, C_MUTE, space_after=4)


def _check(doc, rows):
    if not rows:
        return
    h1(doc, "收口 · 目标—问题链一致性核验")
    table(doc, ["学习目标", "支撑它的探究点", "问题链末端表现任务", "结论"],
          [[x.get("目标", ""), x.get("探究点", ""), x.get("表现任务", ""), x.get("结论", "")]
           for x in rows],
          widths=[90, 130, 140, 60])


def _step1(doc, b):
    h2(doc, "A　底层关联盲区")
    for i, x in enumerate(b.get("盲区", []), 1):
        kv(doc, [("%d. %s" % (i, x.get("标题", "")), "")], C_MAIN)
        kv(doc, [
            ("你停留在", x.get("你停留在")),
            ("底下连着", x.get("底下连着")),
            ("对应素养", x.get("对应素养")),
            ("可补一句话", x.get("可补一句话")),
        ])
        para(doc, "", space_after=2)

    h2(doc, "B　两种新解读视角")
    for i, x in enumerate(b.get("视角", []), 1):
        kv(doc, [("视角 %d　%s" % (i, x.get("名称", "")), x.get("核心命题", ""))], C_MAIN)
        kv(doc, [
            ("文本证据", x.get("文本证据")),
            ("课堂落点", x.get("课堂落点")),
            ("边界", x.get("边界")),
        ])
        para(doc, "", space_after=2)


def _step2(doc, b):
    h2(doc, "A　典型认知误区与根源")
    rows = [[x.get("层级", ""), x.get("表现", ""), x.get("根源", "")] for x in b.get("误区", [])]
    table(doc, ["层级", "典型表现", "本质根源"], rows, widths=[90, 170, 180])

    if b.get("共同根"):
        kv(doc, [("共同根", b["共同根"])], C_MAIN)
    if b.get("矫正动作"):
        kv(doc, [("矫正动作", b["矫正动作"])], C_MAIN)
    para(doc, "", space_after=4)

    h2(doc, "B　核心探究点")
    cp = b.get("核心探究点") or {}
    if cp.get("主推"):
        kv(doc, [("主推", cp["主推"])], C_MAIN)
        if cp.get("理由"):
            body(doc, "理由：", bold=True, color=C_SUB)
            bullets(doc, cp["理由"])
        if cp.get("代价"):
            kv(doc, [("代价与防呆", cp["代价"])])
    if b.get("备选"):
        body(doc, "备选及代价：", bold=True, color=C_SUB, space_before=6)
        table(doc, ["备选问题", "代价"],
              [[x.get("问题", ""), x.get("代价", "")] for x in b["备选"]],
              widths=[200, 240])


def _step3(doc, b):
    h2(doc, "A　逐条判定")
    rows = [[x.get("编号", ""), x.get("问题", ""), x.get("判定", ""), x.get("理由", "")]
            for x in b.get("判定", [])]
    table(doc, ["#", "问题", "判定", "理由"], rows, widths=[24, 190, 48, 178])

    low = b.get("低阶清单", [])
    fake = b.get("伪高阶清单", [])
    if low:
        kv(doc, [("低阶问题（单挑）", "、".join(str(x) for x in low))], C_MAIN)
    if fake:
        kv(doc, [("伪高阶（更需警惕）", "、".join(str(x) for x in fake))], C_MAIN)
    if b.get("结构性问题"):
        body(doc, "结构性问题：", bold=True, color=C_SUB, space_before=6)
        bullets(doc, b["结构性问题"])
    para(doc, "", space_after=4)

    h2(doc, "B　现场改造")
    r = b.get("改造") or {}
    if r:
        kv(doc, [("原题", r.get("原题"))])
        if r.get("病灶"):
            body(doc, "病灶：", bold=True, color=C_SUB)
            bullets(doc, r["病灶"])
        kv(doc, [("改造后", r.get("改造后"))], C_MAIN)
        if r.get("追问链"):
            body(doc, "追问链：", bold=True, color=C_SUB)
            bullets(doc, r["追问链"])
        if r.get("逻辑"):
            body(doc, "改动逻辑：", bold=True, color=C_SUB)
            bullets(doc, r["逻辑"])


def _step4(doc, b):
    h2(doc, "A　问题链与思维动作")
    rows = [[x.get("编号", ""), x.get("问题", ""), x.get("思维动作", ""), x.get("产出", "")]
            for x in b.get("链", [])]
    table(doc, ["#", "问题", "思维动作", "学生产出"], rows, widths=[30, 210, 80, 120])

    h2(doc, "B　跨度诊断")
    if b.get("跨度判定"):
        table(doc, ["区间", "断点类型", "说明"],
              [[x.get("区间", ""), x.get("类型", ""), x.get("说明", "")] for x in b["跨度判定"]],
              widths=[70, 80, 290])
    if b.get("最大跨度"):
        kv(doc, [("跨度最大的一处", b["最大跨度"])], C_MAIN)
    if b.get("缺失的中间变量"):
        body(doc, "被省略的中间变量：", bold=True, color=C_SUB)
        bullets(doc, b["缺失的中间变量"])
    para(doc, "", space_after=4)

    h2(doc, "C　补充的过渡问题")
    for i, x in enumerate(b.get("补阶", []), 1):
        kv(doc, [("补 %d　%s" % (i, x.get("问题", "")), "")], C_MAIN)
        kv(doc, [("咬住", x.get("落点")), ("学生产出", x.get("产出"))])
    if b.get("补后效果"):
        kv(doc, [("补阶后答案预期", b["补后效果"])])
    if b.get("底层逻辑"):
        body(doc, "底层逻辑：", bold=True, color=C_SUB, space_before=6)
        bullets(doc, b["底层逻辑"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", default="")
    args = ap.parse_args()

    with open(args.data, "r", encoding="utf-8") as f:
        data = json.load(f)

    if args.steps:
        steps = ["step%s" % s.strip() for s in args.steps.split(",") if s.strip()]
    else:
        steps = [k for k in ("step0", "step1", "step2", "step3", "step4") if data.get(k)]

    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = SONG
    st.font.size = Pt(11)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), SONG)

    build(doc, data, steps)

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    doc.save(out)
    print(out)


if __name__ == "__main__":
    main()

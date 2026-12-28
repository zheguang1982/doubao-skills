#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稿件读取与推荐语字数校验工具。

用法：
    python docx_tools.py extract <稿件路径>        # 打印 docx/txt/md 的正文
    python docx_tools.py count "<推荐语文本>"      # 统计有效字数（不含标点、emoji）
    python docx_tools.py count --file <文本文件>

字数口径：只统计汉字、英文字母、数字；标点、空格、emoji 均不计。
"""

import sys
import unicodedata
from pathlib import Path

EXTRACT_LIMIT = 20000  # 单次输出的最大字符数，避免刷屏


def _para_text(paragraph):
    return paragraph.text.strip()


def extract_docx(path: Path) -> str:
    try:
        from docx import Document
    except ImportError:
        sys.exit("缺少 python-docx，请先执行：pip install python-docx")

    doc = Document(str(path))
    lines = []

    body = doc.element.body
    # 按文档顺序遍历段落与表格
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in body.iterchildren():
        tag = child.tag.split('}')[-1]
        if tag == 'p':
            text = _para_text(Paragraph(child, doc))
            if text:
                lines.append(text)
        elif tag == 'tbl':
            table = Table(child, doc)
            for row in table.rows:
                cells = [c.text.strip().replace('\n', ' ') for c in row.cells]
                if any(cells):
                    lines.append(" | ".join(cells))
    return "\n".join(lines)


def extract_plain(path: Path) -> str:
    for enc in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    sys.exit(f"无法识别文件编码：{path}")


def cmd_extract(target: str) -> None:
    path = Path(target)
    if not path.exists():
        sys.exit(f"文件不存在：{path}")
    suffix = path.suffix.lower()
    if suffix == ".docx":
        text = extract_docx(path)
    elif suffix in (".txt", ".md", ".markdown"):
        text = extract_plain(path)
    elif suffix == ".doc":
        sys.exit("暂不支持 .doc，请另存为 .docx 后再试")
    else:
        sys.exit(f"不支持的格式：{suffix}（支持 .docx/.txt/.md）")

    text = text.strip()
    if not text:
        sys.exit("稿件没有可读文字（可能是纯图片稿，请让用户直接粘贴正文）")
    if len(text) > EXTRACT_LIMIT:
        text = text[:EXTRACT_LIMIT] + "\n[已截断]"
    print(text)


def count_chars(text: str) -> int:
    total = 0
    for ch in text:
        if ch.isspace():
            continue
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "N"):
            total += 1
        elif cat == "Mn":  # 变体选择符、组合符
            continue
    return total


def cmd_count(arg: str) -> None:
    if arg == "--file":
        sys.exit("用法：count --file <文本文件>")
    if arg.startswith("--file="):
        text = extract_plain(Path(arg.split("=", 1)[1]))
    else:
        text = arg
    n = count_chars(text)
    if 60 <= n <= 80:
        verdict = "OK（60–80 字区间内）"
    elif n < 60:
        verdict = f"偏短，还需约 {60 - n} 字"
    else:
        verdict = f"偏长，需要删约 {n - 80} 字"
    print(f"{n} 字 | {verdict}")


def main() -> None:
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    cmd, arg = sys.argv[1], " ".join(sys.argv[2:])
    if cmd == "extract":
        cmd_extract(arg)
    elif cmd == "count":
        # 支持 count --file=path
        if arg.startswith("--file=") or (arg == "--file" and len(sys.argv) > 3):
            if arg == "--file":
                cmd_count("--file=" + sys.argv[3])
            else:
                cmd_count(arg)
        else:
            cmd_count(arg)
    else:
        print(__doc__)
        sys.exit(f"未知命令：{cmd}")


if __name__ == "__main__":
    main()

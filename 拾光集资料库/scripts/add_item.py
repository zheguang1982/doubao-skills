#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""向「拾光集」在线资料库网页（我的快乐资料库.html）追加条目 / 新建分类，
并同步页头的「共 N 篇 · 分 X 类」文案。只改数据，不负责发布。

用法示例：
  python add_item.py --file 我的快乐资料库.html --cat poem --name 语数对决 --url "https://v.douyin.com/xxx/"
  python add_item.py --file 我的快乐资料库.html --cat culture --new-cat-name 文化 --new-cat-char 文 \\
      --new-cat-color "#5B4A72" --after-cat history --name 文化里的羊 --url "https://v.douyin.com/xxx/"
"""
import argparse
import json
import re
import sys
from pathlib import Path

CN = "零一二三四五六七八九十"


def cn_num(n: int) -> str:
    if n <= 0:
        return "零"
    if n < 10:
        return CN[n]
    if n == 10:
        return "十"
    if n < 20:
        return "十" + CN[n - 10]
    if n % 10 == 0 and n < 100:
        return CN[n // 10] + "十"
    if n < 100:
        return CN[n // 10] + "十" + CN[n % 10]
    return str(n)


def js(value: str) -> str:
    """输出 JS 双引号字符串，保证中文原样、特殊字符安全。"""
    return json.dumps(value, ensure_ascii=False)


ITEMS_RE = re.compile(r"(const ITEMS = \\[\\n)(.*?)(\\n  \\];)", re.S)
CATS_RE = re.compile(r"(const CATS = \\[\\n)(.*?)(\\n  \\];)", re.S)
ITEM_LINE_RE = re.compile(r"^\\s*\\{cat:\\s*[\\"']", re.M)
CAT_ID_RE = re.compile(r"\\s*\\{cat:\\s*[\\"']([^\\"']+)[\\"']")
CAT_ENTRY_RE = re.compile(r"^\\s*\\{id:\\s*[\\"']([^\\"']+)[\\"']")


def normalize_commas(lines, line_re):
    """给匹配 line_re 的行补逗号，最后一个匹配行去掉逗号。"""
    idxs = [i for i, ln in enumerate(lines) if line_re.match(ln)]
    for i in idxs:
        lines[i] = lines[i].rstrip().rstrip(",").rstrip() + ","
    if idxs:
        last = idxs[-1]
        lines[last] = lines[last].rstrip().rstrip(",").rstrip()
    return lines


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True, help="网页 html 路径")
    ap.add_argument("--cat", required=True, help="分类 id，如 poem / dance / history")
    ap.add_argument("--name", required=True, help="条目名称")
    ap.add_argument("--url", required=True, help="超链接")
    ap.add_argument("--new-cat-name", help="分类不存在时新建，分类显示名")
    ap.add_argument("--new-cat-char", default="文", help="新分类的单字印章（如 文/影/诗）")
    ap.add_argument("--new-cat-color", default="#5B4A72", help="新分类主题色（古风低饱和）")
    ap.add_argument("--after-cat", help="新分类插在哪个分类之后（分类 id）")
    ap.add_argument("--force", action="store_true", help="同名同链接也强制追加")
    args = ap.parse_args()

    path = Path(args.file)
    if not path.is_file():
        sys.exit("找不到网页文件：%s" % path)
    text = path.read_text(encoding="utf-8")

    # --- 链接清洗：去掉抖音分享口令尾巴（空格后的 XmQ、日期等） ---
    m = re.match(r"https?://[^\\s，。、）】]+", args.url.strip())
    if not m:
        sys.exit("链接需以 http(s):// 开头，收到：%s" % args.url)
    url = m.group(0)
    name = args.name.strip()

    mi = ITEMS_RE.search(text)
    if not mi:
        sys.exit("未找到 ITEMS 数组，文件结构可能已被改动，请手工检查")

    if url in text and not args.force:
        sys.exit("该链接已存在：%s（如需重复加入请加 --force）" % url)

    # --- 分类处理：不存在则新建 ---
    mc = CATS_RE.search(text)
    if not mc:
        sys.exit("未找到 CATS 数组，文件结构可能已被改动，请手工检查")
    cats_lines = mc.group(2).split("\\n")
    existing = [CAT_ENTRY_RE.match(ln).group(1) for ln in cats_lines if CAT_ENTRY_RE.match(ln)]

    created_cat = False
    if args.cat not in existing:
        if not args.new_cat_name:
            sys.exit(
                "分类 id '%s' 不存在。现有分类：%s\\n如要新建，请补 --new-cat-name（可加 --new-cat-char/--new-cat-color/--after-cat）"
                % (args.cat, ", ".join(existing))
            )
        new_line = "    {id:%s,name:%s, char:%s, c:%s}," % (
            js(args.cat), js(args.new_cat_name), js(args.new_cat_char), js(args.new_cat_color)
        )
        if args.after_cat:
            insert_at = len(cats_lines)
            for i, ln in enumerate(cats_lines):
                mm = CAT_ENTRY_RE.match(ln)
                if mm and mm.group(1) == args.after_cat:
                    insert_at = i + 1
                    break
        else:
            last = [i for i, ln in enumerate(cats_lines) if CAT_ENTRY_RE.match(ln)]
            insert_at = last[-1] + 1 if last else len(cats_lines)
        cats_lines.insert(insert_at, new_line)
        normalize_commas(cats_lines, CAT_ENTRY_RE)
        text = text[: mc.start(2)] + "\\n".join(cats_lines) + text[mc.end(2):]
        mi = ITEMS_RE.search(text)
        created_cat = True

    # --- 插入条目 ---
    items_lines = mi.group(2).split("\\n")
    cat_of = [CAT_ID_RE.match(ln).group(1) if CAT_ID_RE.match(ln) else None for ln in items_lines]

    same = [i for i, c in enumerate(cat_of) if c == args.cat]
    new_line = "    {cat:%s, name:%s, url:%s}," % (js(args.cat), js(name), js(url))
    if same:
        insert_at = same[-1] + 1
    else:
        non_empty = [i for i, ln in enumerate(items_lines) if ln.strip()]
        insert_at = (non_empty[-1] + 1) if non_empty else len(items_lines)
    items_lines.insert(insert_at, new_line)
    normalize_commas(items_lines, ITEM_LINE_RE)
    text = text[: mi.start(2)] + "\\n".join(items_lines) + text[mi.end(2):]

    # --- 统计并回写页头 ---
    total = len(ITEM_LINE_RE.findall("\\n".join(items_lines)))
    ncat = len([ln for ln in cats_lines if CAT_ENTRY_RE.match(ln)])

    text = re.sub(r'(<b id="totalTip">)\\d+(</b>)', lambda mo: mo.group(1) + str(total) + mo.group(2), text)
    text = re.sub(r"分[零一二三四五六七八九十百\\d]+类藏之", "分%s类藏之" % cn_num(ncat), text)

    path.write_text(text, encoding="utf-8")

    mine = len([c for c in cat_of if c == args.cat])
    print("已写入：%s" % name)
    print("分类：%s%s（该类现有 %d 条）" % (args.cat, "（新建）" if created_cat else "", mine))
    print("合计：%d 条 / %d 个分类" % (total, ncat))
    print("下一步：用 lark-cli apps +deploy --app-id app_17mcrv1fcu5 重新发布")


if __name__ == "__main__":
    main()

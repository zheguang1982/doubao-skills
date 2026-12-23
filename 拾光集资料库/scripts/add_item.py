#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""向「拾光集」在线资料库网页（我的快乐资料库.html）追加条目 / 新建分类，
并同步页头的「共 N 篇 · 分 X 类」文案。只改数据，不负责发布。

用法示例：
  python add_item.py --file 我的快乐资料库.html --cat poem --name 语数对决 --url "https://v.douyin.com/xxx/"
  python add_item.py --file 我的快乐资料库.html --cat culture --new-cat-name 文化 --new-cat-char 文 --new-cat-color "#5B4A72" --after-cat history --name 文化里的羊 --url "https://v.douyin.com/xxx/"
"""
import argparse
import json
import sys
from pathlib import Path

NL = chr(10)
CN = "零一二三四五六七八九十"
CUT_CHARS = "，。、；）】》 \t"


def cn_num(n):
    if n <= 0:
        return "零"
    if n < 10:
        return CN[n]
    if n == 10:
        return "十"
    if n < 20:
        return "十" + CN[n - 10]
    if n < 100:
        head = CN[n // 10] if n >= 20 else ""
        tail = CN[n % 10] if n % 10 else ""
        return head + "十" + tail
    return str(n)


def js(value):
    """输出 JS 双引号字符串，中文原样、特殊字符安全。"""
    return json.dumps(value, ensure_ascii=False)


def block_span(text, header):
    """返回 header 之后到结尾「];」之前的内容区间。"""
    start = text.index(header) + len(header)
    end = text.index(NL + "  ];", start)
    return start, end


def id_of(line, prefix):
    """从 {cat:'xx'... 或 {id:'xx'... 取出 xx。"""
    s = line.strip()
    if not s.startswith(prefix):
        return None
    rest = s[len(prefix):].lstrip()
    if not rest or rest[0] not in "'\"":
        return None
    quote = rest[0]
    stop = rest.find(quote, 1)
    if stop < 0:
        return None
    return rest[1:stop]


def key_of(line, kind):
    return id_of(line, "{cat:" if kind == "item" else "{id:")


def fix_commas(lines, kind):
    idxs = [i for i, ln in enumerate(lines) if key_of(ln, kind)]
    for i in idxs:
        lines[i] = lines[i].rstrip().rstrip(",").rstrip() + ","
    if idxs:
        last = idxs[-1]
        lines[last] = lines[last].rstrip().rstrip(",").rstrip()
    return lines


def clean_url(raw):
    raw = raw.strip()
    if not raw.lower().startswith("http"):
        sys.exit("链接需以 http(s):// 开头，收到：%s" % raw)
    cut = len(raw)
    for ch in CUT_CHARS:
        pos = raw.find(ch)
        if 0 < pos < cut:
            cut = pos
    return raw[:cut].rstrip("，。、；：）】》")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True, help="网页 html 路径")
    ap.add_argument("--cat", required=True, help="分类 id，如 poem / dance / history")
    ap.add_argument("--name", required=True, help="条目名称")
    ap.add_argument("--url", required=True, help="超链接（可带抖音分享尾巴）")
    ap.add_argument("--new-cat-name", help="分类不存在时新建，分类显示名")
    ap.add_argument("--new-cat-char", default="文", help="新分类单字印章，如 文/影/诗")
    ap.add_argument("--new-cat-color", default="#5B4A72", help="新分类主题色，古风低饱和")
    ap.add_argument("--after-cat", help="新分类插在哪个分类之后（分类 id）")
    ap.add_argument("--force", action="store_true", help="链接已存在时强制追加")
    args = ap.parse_args()

    path = Path(args.file)
    if not path.is_file():
        sys.exit("找不到网页文件：%s" % path)
    text = path.read_text(encoding="utf-8")

    name = args.name.strip()
    url = clean_url(args.url)

    try:
        it_start, it_end = block_span(text, "const ITEMS = [")
        ct_start, ct_end = block_span(text, "const CATS = [")
    except ValueError:
        sys.exit("未找到 ITEMS/CATS 数组，文件结构可能已被改动，请手工检查")

    if url in text and not args.force:
        sys.exit("该链接已存在：%s（如需重复加入请加 --force）" % url)

    # ---------- 分类：不存在则新建 ----------
    cats_lines = text[ct_start:ct_end].split(NL)
    existing = [key_of(ln, "cat") for ln in cats_lines if key_of(ln, "cat")]

    created_cat = False
    if args.cat not in existing:
        if not args.new_cat_name:
            sys.exit("分类 id '%s' 不存在。现有分类：%s；如要新建请补 --new-cat-name（可加 --new-cat-char/--new-cat-color/--after-cat）"
                     % (args.cat, ", ".join(existing)))
        new_cat = "    {id:%s,name:%s, char:%s, c:%s}," % (
            js(args.cat), js(args.new_cat_name), js(args.new_cat_char), js(args.new_cat_color))
        insert_at = len(cats_lines)
        if args.after_cat:
            for i, ln in enumerate(cats_lines):
                if key_of(ln, "cat") == args.after_cat:
                    insert_at = i + 1
                    break
        else:
            marks = [i for i, ln in enumerate(cats_lines) if key_of(ln, "cat")]
            insert_at = marks[-1] + 1 if marks else len(cats_lines)
        cats_lines.insert(insert_at, new_cat)
        fix_commas(cats_lines, "cat")
        text = text[:ct_start] + NL.join(cats_lines) + text[ct_end:]
        created_cat = True
        it_start, it_end = block_span(text, "const ITEMS = [")
        ct_start, ct_end = block_span(text, "const CATS = [")

    # ---------- 插入条目 ----------
    items_lines = text[it_start:it_end].split(NL)
    same = [i for i, ln in enumerate(items_lines) if key_of(ln, "item") == args.cat]
    new_item = "    {cat:%s, name:%s, url:%s}," % (js(args.cat), js(name), js(url))
    if same:
        insert_at = same[-1] + 1
    else:
        filled = [i for i, ln in enumerate(items_lines) if ln.strip()]
        insert_at = (filled[-1] + 1) if filled else len(items_lines)
    items_lines.insert(insert_at, new_item)
    fix_commas(items_lines, "item")
    text = text[:it_start] + NL.join(items_lines) + text[it_end:]

    # ---------- 回写页头 ----------
    total = len([ln for ln in items_lines if key_of(ln, "item")])
    ncat = len([ln for ln in cats_lines if key_of(ln, "cat")])

    tip_key = '<b id="totalTip">'
    i = text.index(tip_key) + len(tip_key)
    j = text.index("</b>", i)
    text = text[:i] + str(total) + text[j:]

    tail_key = "类藏之"
    j = text.index(tail_key)
    p = text.rindex("分", 0, j)
    text = text[:p + 1] + cn_num(ncat) + text[j:]

    path.write_text(text, encoding="utf-8")

    mine = len([ln for ln in items_lines if key_of(ln, "item") == args.cat])
    print("已写入：%s" % name)
    print("分类：%s%s（该类现有 %d 条）" % (args.cat, "（新建）" if created_cat else "", mine))
    print("合计：%d 条 / %d 个分类" % (total, ncat))
    print("下一步：lark-cli apps +deploy --file-path \"./我的快乐资料库.html\" --app-id app_17mcrv1fcu5")


if __name__ == "__main__":
    main()

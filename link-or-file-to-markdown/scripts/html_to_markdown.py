#!/usr/bin/env python3
"""Convert a web page or local HTML file into clean, structure-preserving Markdown.

Usage:
    python html_to_markdown.py <url-or-local-html> [-o output.md] [--keep-images]

Behaviour:
    - fetches the URL (or reads the local file) with a desktop browser UA;
    - picks the main content block (#js_content for WeChat articles, then <article> /
      <main> / body);
    - drops scripts, styles, nav/footer/ad/qr-code/comment/share blocks;
    - rebuilds Markdown headings, paragraphs, lists, quotes and simple tables;
    - discards decorative images by default (WeChat pushes use them everywhere).

The output is plain body Markdown (no frontmatter). Review it before delivery:
the script guarantees text fidelity, not editorial polish.
"""
import argparse
import re
import sys
import urllib.request
from pathlib import Path

from lxml import html as LH

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

DROP_TAGS = {
    "script", "style", "noscript", "iframe", "svg", "canvas", "form", "button",
    "input", "select", "textarea", "nav", "footer", "header", "aside", "video",
    "audio", "source", "link", "meta", "template",
}
HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
BLOCK = {"p", "div", "section", "article", "main", "li", "blockquote", "td",
         "th", "tr", "table", "ul", "ol", "pre"}
NOISE_HINT = re.compile(
    r"(qrcode|qr_code|qr-|_qr|share|comment|recommend|related|reward|praise|"
    r"subscribe|follow|guide|footer|download|toolbar|banner|advert|adsbygoogle|"
    r"copyright|readmore|read_more|pay_|rich_media_tool|js_temp_bottom|"
    r"weui|aside|sidebar|nav)", re.I)


def fetch(url_or_path: str) -> str:
    if re.match(r"^https?://", url_or_path, re.I):
        req = urllib.request.Request(url_or_path, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
        for enc in ("utf-8", "gb18030"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", "replace")
    return Path(url_or_path).read_text(encoding="utf-8", errors="replace")


def pick_content(tree):
    for xpath in ("//*[@id='js_content']", "//*[@id='js_article']",
                  "//*[contains(@class,'rich_media_content')]",
                  "//article", "//main"):
        nodes = tree.xpath(xpath)
        if nodes:
            best = max(nodes, key=lambda n: len(n.text_content() or ""))
            if len((best.text_content() or "").strip()) > 200:
                return best
    body = tree.find("body")
    return body if body is not None else tree


def is_noise(el) -> bool:
    tag = (el.tag or "").lower()
    if tag in DROP_TAGS:
        return True
    if tag == "img":
        return False
    ident = " ".join(filter(None, [el.get("id"), el.get("class"), el.get("data-role")]))
    return bool(ident and NOISE_HINT.search(ident))


def clean_text(s: str) -> str:
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s+([，。！？；：、,.!?;:）】」』])", r"\1", s)
    return s.strip()


def inline(el, keep_images=False) -> str:
    """Render inline runs of an element (no child blocks)."""
    parts = []
    if el.text:
        parts.append(el.text)
    for child in el:
        tag = (child.tag or "").lower()
        if is_noise(child) and tag != "img":
            if child.tail:
                parts.append(child.tail)
            continue
        if tag == "br":
            parts.append("  \n")
        elif tag == "img":
            if keep_images:
                src = child.get("src") or child.get("data-src") or ""
                alt = clean_text(child.get("alt") or "")
                if src:
                    parts.append(f"![{alt}]({src})")
        elif tag in ("strong", "b"):
            inner = clean_text(inline(child, keep_images))
            parts.append(f"**{inner}**" if inner else "")
        elif tag in ("em", "i"):
            inner = clean_text(inline(child, keep_images))
            parts.append(f"*{inner}*" if inner else "")
        elif tag == "a":
            inner = clean_text(inline(child, keep_images))
            href = child.get("href") or ""
            parts.append(f"[{inner}]({href})" if inner and href.startswith("http") and inner != href else inner)
        else:
            parts.append(inline(child, keep_images))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def blocks(el, keep_images=False, ordered=False):
    """Yield Markdown blocks for an element and its children."""
    out = []
    own_inline = []
    ordered_counter = 0

    def flush_inline():
        nonlocal own_inline
        text = clean_text("".join(own_inline))
        if text:
            out.append(text)
        own_inline = []

    if el.text and clean_text(el.text):
        own_inline.append(el.text)

    for child in el:
        tag = (child.tag or "").lower()
        if is_noise(child):
            if child.tail and tag != "img":
                own_inline.append(child.tail)
            continue

        if tag in BLOCK:
            flush_inline()
            if tag in HEADINGS:
                text = clean_text(inline(child, keep_images))
                if text:
                    out.append(f"{'#' * HEADINGS[tag]} {text}")
            elif tag == "li":
                text = clean_text(inline(child, keep_images))
                ordered_counter += 1
                if text:
                    out.append(f"{ordered_counter}. {text}" if ordered else f"- {text}")
            elif tag == "blockquote":
                text = clean_text(inline(child, keep_images))
                if text:
                    out.append("> " + text)
            elif tag == "table":
                out.append(render_table(child, keep_images))
            elif tag == "pre":
                text = child.text_content().rstrip()
                if text:
                    out.append("```\n" + text + "\n```")
            elif tag in ("ul", "ol"):
                out.extend(blocks(child, keep_images, ordered=(tag == "ol")))
            else:
                out.extend(blocks(child, keep_images, ordered))
        else:
            own_inline.append(inline(child, keep_images))

        if child.tail and clean_text(child.tail):
            own_inline.append(child.tail)

    flush_inline()
    return out


def render_table(tbl, keep_images=False) -> str:
    rows = []
    for tr in tbl.iter("tr"):
        cells = [clean_text(inline(c, keep_images)) for c in tr
                 if (c.tag or "").lower() in ("td", "th")]
        cells = [c.replace("|", "\\|") for c in cells]
        if cells:
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    line = "| " + " | ".join(rows[0]) + " |"
    sep = "| " + " | ".join(["---"] * width) + " |"
    body = ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join([line, sep] + body)


CN_NUM = "一二三四五六七八九十"
HEAD_PATTERNS = [
    (re.compile(rf"^第[{CN_NUM}]+[编章节部]"), 2),
    (re.compile(rf"^[{CN_NUM}]+、"), 2),
    (re.compile(rf"^（[{CN_NUM}]+）"), 3),
    (re.compile(r"^（[一二三四五六七八九十]+）"), 3),
    (re.compile(r"^[0-9]+\.[^0-9]"), 4),
]


def heading_level(line: str) -> int:
    plain = line.strip()
    for pat, lvl in HEAD_PATTERNS:
        if pat.match(plain):
            return lvl
    return 3


def normalize(text: str) -> str:
    """Promote stand-alone bold short lines to headings (common in WeChat pushes)."""
    out = []
    for block in re.split(r"\n\n", text):
        s = block.strip()
        bold_only = re.fullmatch(r"\*\*(.+?)\*\*", s, re.S)
        if bold_only:
            inner = bold_only.group(1).strip()
            if len(inner) <= 45 and not re.search(r"[。；！？!?;]", inner):
                out.append(f"{'#' * heading_level(inner)} {inner}")
                continue
        if len(s) <= 45 and not re.search(r"[。；！？!?;]", s) and heading_level(s) < 4 \
                and re.match(rf"^(第[{CN_NUM}]+[编章节部]|[{CN_NUM}]+、|（[{CN_NUM}]+）)", s):
            out.append(f"{'#' * heading_level(s)} {s}")
            continue
        out.append(block)
    return "\n\n".join(out)


def title_of(tree) -> str:
    for xpath in ("//*[@id='activity-name']", "//h1", "//title"):
        nodes = tree.xpath(xpath)
        if nodes:
            text = clean_text(nodes[0].text_content())
            if text:
                return text
    return ""


def convert(url_or_path: str, keep_images=False, do_normalize=False) -> tuple[str, str]:
    doc = fetch(url_or_path)
    tree = LH.fromstring(doc)
    content = pick_content(tree)
    title = title_of(tree)
    parts = blocks(content, keep_images)
    md = "\n\n".join(p for p in parts if p.strip())
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    if do_normalize:
        md = normalize(md)
    return title, md


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="URL or local HTML path")
    ap.add_argument("-o", "--output", help="write Markdown to this file")
    ap.add_argument("--keep-images", action="store_true")
    ap.add_argument("--normalize", action="store_true",
                    help="promote bold-only short lines to Markdown headings")
    args = ap.parse_args()

    title, md = convert(args.source, args.keep_images, args.normalize)
    if args.output:
        Path(args.output).write_text((f"# {title}\n\n" if title else "") + md + "\n",
                                     encoding="utf-8")
        print(f"[ok] {args.output}")
    else:
        if title:
            print(f"# {title}\n")
        print(md)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"[error] {exc}", file=sys.stderr)
        sys.exit(1)

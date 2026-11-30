# -*- coding: utf-8 -*-
"""
连环画绘本 · A4 竖版 PDF 纯图片排版脚本

读取分镜清单 storyboard.json，把逐格生成的画面图按版式排成 A4 竖版绘本 PDF。
版式由分镜清单里每页的 layout 决定：
  single      整页一格（重点情节 / 高潮 / 转折 / 寓意落点）
  2-up-col    上下两格
  2x3         两列三行六格（并列 / 过场小场面，默认六格版式）
  3x2         三列两行六格（仅兼容旧清单，新分镜不再使用）
  2x2         四格（2×2）
  3-up-col    上下三格
  2-up-row    左右两格（仅兼容旧清单，新分镜不再使用）

文字承载说明：
  绘本中的旁白、对话、标题、署名、评语等文字，均由生图大模型随画面一起
  生成在图片内部；本脚本只负责把图片铺到对应格位，**不注册字体、不嵌入
  字体、不另排文字层、不绘制页码**。分镜清单里的 caption / dialogue /
  comment / author 等字段仅供生图阶段组织 Prompt 使用，脚本不读取渲染。

用法：
    python build_picturebook_pdf.py --storyboard storyboard.json --output 绘本.pdf
    python build_picturebook_pdf.py --storyboard storyboard.json --output 绘本.pdf --images-dir images

storyboard.json 结构见 references/storyboard-guide.md。
"""

import argparse
import io
import json
import os

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from PIL import Image

# ---------- 版面常量（A4 竖版，单位 mm） ----------
PAGE_W, PAGE_H = A4
MARGIN = 14 * mm
CONTENT_W = PAGE_W - 2 * MARGIN
CONTENT_TOP = PAGE_H - MARGIN
CONTENT_H = PAGE_H - 2 * MARGIN

GUTTER = 7 * mm
FRAME_COLOR = HexColor('#C9B79C')
PLACEHOLDER = HexColor('#EDE6DA')

# 插图嵌入前的压缩参数（避免 PDF 动辄上百 MB）
MAX_SIDE = 2200          # 长边像素上限（A4 单页印刷足够）
JPEG_QUALITY = 90
_image_cache = []        # 保持 JPEG 缓冲区存活，避免被 GC 回收


# ---------- 格位计算 ----------
def _rect(x, y, w, h):
    return {'x': x, 'y': y, 'w': w, 'h': h}


def layout_rects(layout, panel_count):
    """返回每格图片矩形列表（坐标原点为页面左下角）。"""
    gap = GUTTER
    cells = []

    if layout == 'single':
        cells.append(_rect(MARGIN, MARGIN, CONTENT_W, CONTENT_H))
        return cells

    if layout == '2-up-col':
        row_h = (CONTENT_H - gap) / 2
        for i in range(2):
            y_top = CONTENT_TOP - i * (row_h + gap)
            cells.append(_rect(MARGIN, y_top - row_h, CONTENT_W, row_h))
        return cells

    if layout == '3x2':
        col_w = (CONTENT_W - 2 * gap) / 3
        cell_h = col_w * 1.25  # 近方略竖，避免格位过窄长
        total_h = 2 * cell_h + gap
        y_cursor = CONTENT_TOP - (CONTENT_H - total_h) / 2  # 两行在内容区垂直居中
        for i in range(6):
            r, c = divmod(i, 3)
            x = MARGIN + c * (col_w + gap)
            y_top = y_cursor - r * (cell_h + gap)
            cells.append(_rect(x, y_top - cell_h, col_w, cell_h))
        return cells

    if layout == '2x2':
        col_w = (CONTENT_W - gap) / 2
        row_h = (CONTENT_H - gap) / 2
        for i in range(4):
            r, c = divmod(i, 2)
            x = MARGIN + c * (col_w + gap)
            y_top = CONTENT_TOP - r * (row_h + gap)
            cells.append(_rect(x, y_top - row_h, col_w, row_h))
        return cells

    if layout == '3-up-col':
        row_h = (CONTENT_H - 2 * gap) / 3
        for i in range(3):
            y_top = CONTENT_TOP - i * (row_h + gap)
            cells.append(_rect(MARGIN, y_top - row_h, CONTENT_W, row_h))
        return cells

    if layout == '2x3':
        col_w = (CONTENT_W - gap) / 2
        row_h = (CONTENT_H - 2 * gap) / 3
        for i in range(6):
            r, c = divmod(i, 2)
            x = MARGIN + c * (col_w + gap)
            y_top = CONTENT_TOP - r * (row_h + gap)
            cells.append(_rect(x, y_top - row_h, col_w, row_h))
        return cells

    if layout == '2-up-row':
        col_w = (CONTENT_W - gap) / 2
        for i in range(2):
            x = MARGIN + i * (col_w + gap)
            cells.append(_rect(x, MARGIN, col_w, CONTENT_H))
        return cells

    cells.append(_rect(MARGIN, MARGIN, CONTENT_W, CONTENT_H))
    return cells


# ---------- 绘制辅助 ----------
def draw_frame(c, rect):
    c.setStrokeColor(FRAME_COLOR)
    c.setLineWidth(0.7)
    c.rect(rect['x'], rect['y'], rect['w'], rect['h'], stroke=1, fill=0)


def _optimized_reader(img_path):
    """把 PNG 等大图转成限尺寸的 JPEG 再嵌入，控制 PDF 体积。"""
    try:
        im = Image.open(img_path)
    except Exception:
        return img_path
    im = im.convert('RGB')
    w, h = im.size
    longest = max(w, h)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / float(longest)
        im = im.resize((max(1, int(w * scale)), max(1, int(h * scale)),), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format='JPEG', quality=JPEG_QUALITY, optimize=True)
    buf.seek(0)
    _image_cache.append(buf)
    return ImageReader(buf)


def draw_image(c, img_path, rect, full_bleed=False):
    if img_path and os.path.exists(img_path):
        reader = _optimized_reader(img_path)
        c.drawImage(reader, rect['x'], rect['y'], rect['w'], rect['h'],
                    preserveAspectRatio=not full_bleed, anchor='c', mask='auto')
    else:
        # 缺图占位：纯色块，不绘制任何提示文字（脚本不嵌字体、不生成文字）
        c.setFillColor(PLACEHOLDER)
        c.rect(rect['x'], rect['y'], rect['w'], rect['h'], stroke=0, fill=1)
    if not full_bleed:
        draw_frame(c, rect)


def resolve_image(images_dir, panel, sb_dir=''):
    rel = panel.get('image') or ''
    if not rel:
        return ''
    if os.path.isabs(rel) and os.path.exists(rel):
        return rel
    bases = [sb_dir, images_dir, os.getcwd()]
    for base in bases:
        if not base:
            continue
        candidate = os.path.join(base, rel)
        if os.path.exists(candidate):
            return candidate
        candidate = os.path.join(base, os.path.basename(rel))
        if os.path.exists(candidate):
            return candidate
    return os.path.join(images_dir, rel)


# ---------- 页面渲染 ----------
def draw_content_page(c, page, images_dir, sb_dir):
    layout = page.get('layout', 'single')
    panels = page.get('panels', [])
    rects = layout_rects(layout, len(panels))
    for i, panel in enumerate(panels):
        if i >= len(rects):
            break
        draw_image(c, resolve_image(images_dir, panel, sb_dir), rects[i])


def main():
    ap = argparse.ArgumentParser(description='连环画绘本 A4 纯图片排版')
    ap.add_argument('--storyboard', required=True, help='分镜清单 JSON 路径')
    ap.add_argument('--output', required=True, help='输出 PDF 路径')
    ap.add_argument('--images-dir', default=None, help='画面图根目录，默认与 storyboard 同目录')
    args = ap.parse_args()

    with open(args.storyboard, encoding='utf-8') as f:
        sb = json.load(f)

    sb_dir = os.path.dirname(os.path.abspath(args.storyboard))
    images_dir = args.images_dir or os.path.join(sb_dir, 'images')

    c = canvas.Canvas(args.output, pagesize=A4)
    c.setTitle(sb.get('title', '连环画绘本'))

    page_no = 0

    # 封面：整页背景图（封面标题、署名、出版社、日期均由封面图本身承载）
    cover = sb.get('cover')
    if cover:
        draw_image(c, resolve_image(images_dir, cover, sb_dir),
                   _rect(0, 0, PAGE_W, PAGE_H), full_bleed=True)
        c.showPage()
        page_no += 1

    # 正文页
    for page in sb.get('pages', []):
        draw_content_page(c, page, images_dir, sb_dir)
        c.showPage()
        page_no += 1

    # 封底：整页背景图（评语由封底图本身承载）
    back = sb.get('backcover') or sb.get('ending')
    if back:
        draw_image(c, resolve_image(images_dir, back, sb_dir),
                   _rect(0, 0, PAGE_W, PAGE_H), full_bleed=True)
        c.showPage()
        page_no += 1

    c.save()
    print(f'已生成 PDF：{args.output}（共 {page_no} 页）')


if __name__ == '__main__':
    main()

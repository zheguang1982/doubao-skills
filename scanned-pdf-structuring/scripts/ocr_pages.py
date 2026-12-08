"""OCR 阶段：把扫描版 PDF 逐页渲染并识别为带坐标的文本行。

用法：
    python ocr_pages.py --config config.json [--pages 1-20] [--force]

输出：<workdir>/ocr_pages/page_0001.json
断点续跑：已存在的页会被跳过；--force 覆盖重跑。
"""
import argparse, gc, json, os, time, traceback
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("ORT_NUM_THREADS", "2")
import numpy as np
import pymupdf
from multiprocessing import Pool

_engine = None

def get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine

def page_file(workdir, i):
    return os.path.join(workdir, "ocr_pages", f"page_{i + 1:04d}.json")

def run_chunk(args):
    pdf, workdir, scale, start, end, force = args
    doc = pymupdf.open(pdf)
    eng = get_engine()
    done = 0
    for i in range(start, end):
        out = page_file(workdir, i)
        if os.path.exists(out) and not force:
            continue
        try:
            page = doc[i]
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
            res = None
            for attempt in range(2):
                try:
                    res, _ = eng(np.ascontiguousarray(img[:, :, ::-1]))
                    break
                except Exception:
                    gc.collect()
                    if attempt == 1:
                        raise
            lines = []
            for box, txt, score in (res or []):
                xs = [float(p[0]) for p in box]; ys = [float(p[1]) for p in box]
                lines.append({"text": str(txt).strip(),
                              "score": float(score) if score is not None else 0.0,
                              "x0": round(min(xs)), "y0": round(min(ys)),
                              "x1": round(max(xs)), "y1": round(max(ys))})
            with open(out, "w", encoding="utf-8") as f:
                json.dump({"page": i + 1, "width": pix.width, "height": pix.height, "lines": lines},
                          f, ensure_ascii=False)
            done += 1
        except Exception:
            with open(out + ".err", "w", encoding="utf-8") as f:
                f.write(traceback.format_exc())
    doc.close()
    return start, end, done

def parse_pages(spec, total):
    if not spec:
        return list(range(total))
    out = []
    for part in str(spec).split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            out += list(range(int(a) - 1, min(int(b), total)))
        else:
            out.append(int(part) - 1)
    return [p for p in out if 0 <= p < total]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--pages", default=None, help="如 1-20 或 3,5,7；省略为全书")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    pdf, workdir = cfg["pdf"], cfg["workdir"]
    scale = float(cfg.get("render_scale", 2.4))
    workers = int(cfg.get("workers", 4))
    os.makedirs(os.path.join(workdir, "ocr_pages"), exist_ok=True)

    total = pymupdf.open(pdf).page_count
    targets = parse_pages(a.pages or cfg.get("pages"), total)
    chunk = max(4, min(20, len(targets) // max(workers, 1) + 1))
    tasks = [(pdf, workdir, scale, s, min(s + chunk, targets[-1] + 1), a.force)
             for s in range(targets[0], targets[-1] + 1, chunk)] if targets else []
    tasks = [t for t in tasks if any(s in targets for s in range(t[3], t[4]))]

    print(f"pages={total} targets={len(targets)} workers={workers} scale={scale}")
    t0 = time.time()
    with Pool(processes=workers) as pool:
        for start, end, n in pool.imap_unordered(run_chunk, tasks):
            print(f"[{time.time()-t0:6.0f}s] {start+1:04d}-{end:04d} done={n}", flush=True)
    missing = [p + 1 for p in targets if not os.path.exists(page_file(workdir, p))]
    print("missing:", missing)

if __name__ == "__main__":
    main()

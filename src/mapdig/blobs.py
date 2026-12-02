"""Stage `jev-blobs` (idea 2): legend-only detection with no training: palette colour blobs + Jev.

Candidates: for each distinct main colour of the legend palette (read-palette, Opus), the pixels
within --tol (CIE76) of it; connected components (8-connected), both as they are and after a
1 px dilation (single strokes vs icons in parts); components 3-22 px a side, at least 8 px long
and 8 pixels are candidates; candidates within 5 px of an earlier one are dropped. Each candidate
is judged by Jev's adaptive class decision (verify.decide); kept when Jev names a class.
Writes --out (JSON): candidates with Jev's decision, coverage and the score.
"""
import json, math, os

def add_args(p):
    p.add_argument("--images", required=True, help="block-images folder")
    p.add_argument("--palette", required=True)
    p.add_argument("--symbols", required=True)
    p.add_argument("--classes", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--split-json", required=True)
    p.add_argument("--tol", type=float, default=12.0)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--repeat", type=int, default=0)
    p.add_argument("--cache", default="cache/api")
    p.add_argument("--api-mode", default="online", choices=["online", "offline", "refresh"])
    p.add_argument("--out", required=True)

def candidates(img, colours, tol):
    import numpy as np
    from scipy import ndimage
    from mapdig.palette import keep_mask
    out = []
    for c in colours:
        m = keep_mask(img, [c], tol)
        for dil in (0, 1):
            lab, _ = ndimage.label(ndimage.binary_dilation(m, iterations=dil) if dil else m, structure=np.ones((3, 3)))
            for i, s in enumerate(ndimage.find_objects(lab)):
                h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
                if 3 <= w <= 22 and 3 <= h <= 22 and max(w, h) >= 8 and int((m[s] & (lab[s] == i + 1)).sum()) >= 8:
                    out.append({"ix": (s[1].start + s[1].stop) / 2, "iy": (s[0].start + s[0].stop) / 2, "w": w, "h": h, "colour": c})
    keep = []
    for q in out:
        if all(math.hypot(q["ix"] - k["ix"], q["iy"] - k["iy"]) > 5 for k in keep):
            keep.append(q)
    return keep

def run(a):
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np
    from PIL import Image
    from mapdig.apicache import ApiCache
    from mapdig.blocks import to_map
    from mapdig.jev import Jev, PRICE_IN
    from mapdig.manifest import Manifest
    from mapdig.score import truth_by_block, match, prf
    from mapdig.verify import candidate_crop, decide, legend_options
    meta = json.load(open(os.path.join(a.images, "meta.json")))
    m_ = Manifest("jev-blobs", {"split": meta["split"], "condition": meta["condition"], "tol": a.tol, "repeat": a.repeat},
                  inputs=[os.path.join(a.images, "meta.json"), a.palette, a.symbols, a.classes])
    colours = sorted({e["colours"][0] for e in json.load(open(a.palette))["entries"]})
    opts, rc = legend_options(a.symbols, a.classes)
    truth = truth_by_block(a.labels, a.split_json, meta["split"])
    blocks, jobs = [], []
    for b in meta["blocks"]:
        img = np.asarray(Image.open(os.path.join(a.images, b["file"])).convert("RGB"))
        x0, y0, x1, y1 = b["window"]; dets = []
        for q in candidates(img, colours, a.tol):
            q["x"], q["y"] = to_map(b["A"], q["ix"], q["iy"])
            if x0 <= q["x"] < x1 and y0 <= q["y"] < y1:
                s = max(q["w"], q["h"], 14)
                dets.append(q); jobs.append((q, candidate_crop(img, q["ix"], q["iy"], s, s)))
        blocks.append({"id": b["id"], "det": dets})
    cache = ApiCache(a.cache, a.api_mode); jev = Jev(cache, repeat=a.repeat)
    def one(job):
        q, crop = job
        cls, ans, n = decide(jev, crop, opts, rc)
        q["jev"], q["jev_calls"], q["conf"] = cls, n, (ans[0]["top"] or 0)
        return sum(x["tokens"] for x in ans)
    with ThreadPoolExecutor(a.workers) as ex:
        tokens = sum(ex.map(one, jobs))
    T, cov, ntr = [0, 0, 0], 0, 0
    for b in blocks:
        tr = truth[b["id"]]; ntr += len(tr)
        cov += sum(any(math.hypot(t["px_x"] - q["x"], t["px_y"] - q["y"]) <= 7 for q in b["det"]) for t in tr)
        kept = [{**q, "cls": q["jev"]} for q in b["det"] if q["jev"] != "none"]
        tp, fp, fn, _ = match(kept, tr); T[0] += tp; T[1] += fp; T[2] += fn
    summ = {"candidates": len(jobs), "truth": ntr, "covered": cov, "calls": sum(q["jev_calls"] for q, _ in jobs),
            "usd": round(tokens * PRICE_IN, 4), "api_new_calls": cache.calls, "score": prf(*T)}
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump({"split": meta["split"], "condition": meta["condition"], "summary": summ, "blocks": blocks}, open(a.out, "w"), indent=1)
    m_.extra.update(summary=summ); m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out)])
    print(json.dumps(summ))

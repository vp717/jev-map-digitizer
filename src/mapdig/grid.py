"""Stage `jev-grid` (idea 3): find icons with Jev's yes/no answers on a numbered grid, not with Box.

Per block image: 160 px sub-tiles (step 160, from the block window's corner), each shown with a 16 px
border of the surrounding map, enlarged x4. Screening: one call per sub-tile, a Noul per legend row
("does the map contain this symbol?", present_batch). For each row with P >= --screen: one call with
a 8x8 magenta grid over the inner 160 px (20 px cells, rows A-H, columns 1-8 in a white margin) and
64 Nouls "is the centre of the symbol inside cell X?". Cells with P >= --cell are hits.
Position: the cell centre ("cell"), or refined ("refined") to the centre of the nearest blob of the
class's palette colour within the cell +-10 px. Same-class hits within 8 px are merged.
Writes --out (JSON): per block the screening, grid answers and detections; the summary scores both.
"""
import json, math, os

SUB, BORDER, K, N, MARGIN = 160, 16, 4, 8, 48
MAGENTA = (224, 33, 138)

def add_args(p):
    p.add_argument("--images", required=True, help="block-images folder")
    p.add_argument("--palette", required=True)
    p.add_argument("--symbols", required=True)
    p.add_argument("--classes", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--split-json", required=True)
    p.add_argument("--screen", type=float, default=0.3)
    p.add_argument("--cell", type=float, default=0.5)
    p.add_argument("--peak", action="store_true", help="keep a cell only if no neighbouring cell has a higher P")
    p.add_argument("--verify", action="store_true", help="also run Jev's class decision on each refined hit")
    p.add_argument("--tol", type=float, default=12.0)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--repeat", type=int, default=0)
    p.add_argument("--cache", default="cache/api")
    p.add_argument("--api-mode", default="online", choices=["online", "offline", "refresh"])
    p.add_argument("--out", required=True)

CELLS = [f"{'ABCDEFGH'[r]}{c + 1}" for r in range(N) for c in range(N)]

def cut(img, ox, oy):
    """The sub-tile at image px (ox, oy) with its border, as an array (padded with land colour)."""
    import numpy as np
    from mapdig.verify import LAND
    H, W = img.shape[:2]; s = SUB + 2 * BORDER
    arr = np.full((s, s, 3), LAND, np.uint8)
    x0, y0 = ox - BORDER, oy - BORDER
    u0, v0, u1, v1 = max(0, x0), max(0, y0), min(W, x0 + s), min(H, y0 + s)
    if u1 > u0 and v1 > v0:
        arr[v0 - y0:v1 - y0, u0 - x0:u1 - x0] = img[v0:v1, u0:u1]
    return arr

def screen_png(arr):
    from PIL import Image
    from mapdig.verify import png
    im = Image.fromarray(arr); return png(im.resize((im.width * K, im.height * K), Image.LANCZOS))

def grid_png(arr):
    from PIL import Image, ImageDraw, ImageFont
    from mapdig.verify import png
    im = Image.fromarray(arr); im = im.resize((im.width * K, im.height * K), Image.LANCZOS)
    c = Image.new("RGB", (im.width + MARGIN, im.height + MARGIN), (255, 255, 255)); c.paste(im, (MARGIN, MARGIN))
    d = ImageDraw.Draw(c); g0 = MARGIN + BORDER * K; cell = SUB * K // N
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 26)
    except OSError:
        font = ImageFont.load_default(size=26)
    for i in range(N + 1):
        d.line([(g0 + i * cell, g0), (g0 + i * cell, g0 + N * cell)], fill=MAGENTA, width=2)
        d.line([(g0, g0 + i * cell), (g0 + N * cell, g0 + i * cell)], fill=MAGENTA, width=2)
    for i in range(N):
        d.text((g0 + i * cell + cell / 2, MARGIN / 2), str(i + 1), fill=MAGENTA, font=font, anchor="mm")
        d.text((MARGIN / 2, g0 + i * cell + cell / 2), "ABCDEFGH"[i], fill=MAGENTA, font=font, anchor="mm")
    return png(c)

def refine(img, x, y, colour, tol):
    """Centre of the blob of `colour` nearest (x, y) within +-20 px (cell +-10), or None."""
    import numpy as np
    from scipy import ndimage
    from mapdig.palette import keep_mask
    H, W = img.shape[:2]; r = 20
    x0, y0, x1, y1 = max(0, int(x) - r), max(0, int(y) - r), min(W, int(x) + r), min(H, int(y) + r)
    m = keep_mask(img[y0:y1, x0:x1], [colour], tol)
    lab, n = ndimage.label(ndimage.binary_dilation(m, iterations=1), structure=np.ones((3, 3)))
    best, bd = None, 1e9
    for i, s in enumerate(ndimage.find_objects(lab)):
        if int((m[s] & (lab[s] == i + 1)).sum()) < 8:
            continue
        cx, cy = x0 + (s[1].start + s[1].stop) / 2, y0 + (s[0].start + s[0].stop) / 2
        dd = math.hypot(cx - x, cy - y)
        if dd < bd and dd <= 14:
            best, bd = (cx, cy), dd
    return best

def merge(dets, px=8.0):
    out = []
    for d in sorted(dets, key=lambda d: -d["conf"]):
        if all(not (o["cls"] == d["cls"] and math.hypot(o["x"] - d["x"], o["y"] - d["y"]) <= px) for o in out):
            out.append(d)
    return out

def run(a):
    import csv
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np
    from PIL import Image
    from mapdig.apicache import ApiCache
    from mapdig.blocks import to_map, to_img
    from mapdig.jev import Jev, PRICE_IN
    from mapdig.manifest import Manifest
    from mapdig.score import truth_by_block, match, prf
    from mapdig.verify import pad, png
    meta = json.load(open(os.path.join(a.images, "meta.json")))
    m_ = Manifest("jev-grid", {k: getattr(a, k) for k in ("screen", "cell", "tol", "repeat")} |
                  {"split": meta["split"], "condition": meta["condition"]},
                  inputs=[os.path.join(a.images, "meta.json"), a.palette, a.symbols, a.classes])
    row_class = {r["label"].strip().lower(): r.get("class_label") or r["label"] for r in csv.DictReader(open(a.classes))}
    colour = {e["label"]: e["colours"][0] for e in json.load(open(a.palette))["entries"]}
    sym = json.load(open(a.symbols)); sdir = os.path.dirname(a.symbols); rows = []
    for e in sym["entries"]:
        if e["crop"]:
            icon = Image.open(os.path.join(sdir, e["crop"])).convert("RGB")
            rows.append((e["label"], png(pad(icon.resize((icon.width * K, icon.height * K), Image.LANCZOS), 280)),
                         row_class.get(e["label"].strip().lower(), e["label"])))
    truth = truth_by_block(a.labels, a.split_json, meta["split"])
    cache = ApiCache(a.cache, a.api_mode); jev = Jev(cache, repeat=a.repeat)
    subs = []
    for b in meta["blocks"]:
        img = np.asarray(Image.open(os.path.join(a.images, b["file"])).convert("RGB"))
        wx, wy = to_img(b["A"], b["window"][0], b["window"][1])
        n = math.ceil((b["window"][2] - b["window"][0]) / SUB)
        for j in range(n):
            for i in range(n):
                ox, oy = int(round(wx)) + i * SUB, int(round(wy)) + j * SUB
                arr = cut(img, ox, oy)
                subs.append({"block": b["id"], "A": b["A"], "img": img, "ox": ox, "oy": oy,
                             "screen_png": screen_png(arr), "grid_png": grid_png(arr)})
    tokens = [0]
    def screen(s):
        e = jev.present_batch(s["screen_png"], [(lab, lp) for lab, lp, _ in rows])
        s["screen"] = {rows[i][0]: e["response"]["answers"][f"q{i:02d}"]["noul"] for i in range(len(rows))}
        return e["usage"].get("input_tokens") or 0
    with ThreadPoolExecutor(a.workers) as ex:
        tokens[0] += sum(ex.map(screen, subs))
    jobs = [(s, r) for s in subs for r in rows if s["screen"][r[0]] >= a.screen]
    def grid(job):
        s, (lab, lp, cls) = job
        e = jev.grid_cells(s["grid_png"], lp, lab, CELLS)
        s.setdefault("grid", {})[lab] = {c: e["response"]["answers"][c]["noul"] for c in CELLS}
        return e["usage"].get("input_tokens") or 0
    with ThreadPoolExecutor(a.workers) as ex:
        tokens[0] += sum(ex.map(grid, jobs))
    # detections
    cell = SUB / N; dets = {b["id"]: {"cell": [], "refined": []} for b in meta["blocks"]}
    rc = {lab: cls for lab, _, cls in rows}
    for s in subs:
        for lab, ans in s.get("grid", {}).items():
            for c, p in ans.items():
                if p < a.cell:
                    continue
                r_, c_ = "ABCDEFGH".index(c[0]), int(c[1:]) - 1
                if a.peak and any(ans.get(f"{'ABCDEFGH'[r_ + dr]}{c_ + dc + 1}", 0) > p for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                                  if (dr or dc) and 0 <= r_ + dr < N and 0 <= c_ + dc < N):
                    continue
                ix, iy = s["ox"] + (c_ + 0.5) * cell, s["oy"] + (r_ + 0.5) * cell
                x, y = to_map(s["A"], ix, iy)
                dets[s["block"]]["cell"].append({"x": x, "y": y, "cls": rc[lab], "conf": p, "cell": c, "sub": [s["ox"], s["oy"]]})
                q = refine(s["img"], ix, iy, colour.get(lab, "#000000"), a.tol)
                if q:
                    x, y = to_map(s["A"], *q)
                jx, jy = q or (ix, iy)
                dets[s["block"]]["refined"].append({"x": x, "y": y, "cls": rc[lab], "conf": p, "cell": c, "snapped": bool(q),
                                                    "ix": jx, "iy": jy, "img": s["img"]})
    # screening and cell recall against the truth
    scr_hit = scr_n = cell_hit = 0
    for s in subs:
        for t in truth[s["block"]]:
            ix, iy = to_img(s["A"], t["px_x"], t["px_y"])
            if not (s["ox"] <= ix < s["ox"] + SUB and s["oy"] <= iy < s["oy"] + SUB):
                continue
            labs = [lab for lab, _, cls in rows if cls == t["label"]]
            scr_n += 1; inn = [lab for lab in labs if s["screen"][lab] >= a.screen]; scr_hit += bool(inn)
            c = f"{'ABCDEFGH'[int((iy - s['oy']) // cell)]}{int((ix - s['ox']) // cell) + 1}"
            cell_hit += any(s.get("grid", {}).get(lab, {}).get(c, 0) >= a.cell for lab in inn)
    summ = {"subtiles": len(subs), "screen_calls": len(subs), "grid_calls": len(jobs), "usd": round(tokens[0] * PRICE_IN, 4),
            "api_new_calls": cache.calls, "truth_icons": scr_n, "screened_in": scr_hit, "cell_yes": cell_hit}
    win = {b["id"]: b["window"] for b in meta["blocks"]}
    for mode in ("cell", "refined"):
        T = [0, 0, 0]
        for bid, d in dets.items():
            x0, y0, x1, y1 = win[bid]
            kept = [q for q in merge(d[mode]) if x0 <= q["x"] < x1 and y0 <= q["y"] < y1]
            dets[bid][mode + "_kept"] = kept
            tp, fp, fn, _ = match(kept, truth[bid]); T[0] += tp; T[1] += fp; T[2] += fn
        summ[mode] = prf(*T)
    if a.verify:   # Jev's class decision on each merged, refined hit; keep when it agrees with the grid's class
        from mapdig.verify import candidate_crop, decide, legend_options
        opts, vrc = legend_options(a.symbols, a.classes)
        cand = [q for d in dets.values() for q in d["refined_kept"]]
        def one(q):
            cls, ans, n = decide(jev, candidate_crop(q["img"], q["ix"], q["iy"], 14, 14), opts, vrc)
            q["jev"] = cls; return sum(x["tokens"] for x in ans)
        with ThreadPoolExecutor(a.workers) as ex:
            tokens[0] += sum(ex.map(one, cand))
        T = [0, 0, 0]
        for bid, d in dets.items():
            tp, fp, fn, _ = match([q for q in d["refined_kept"] if q["jev"] == q["cls"]], truth[bid]); T[0] += tp; T[1] += fp; T[2] += fn
        summ["refined+verify"] = prf(*T); summ["usd"] = round(tokens[0] * PRICE_IN, 4); summ["api_new_calls"] = cache.calls
    for d in dets.values():
        for mode in ("refined", "refined_kept"):
            for q in d[mode]:
                q.pop("img", None)
    out_subs = [{k: v for k, v in s.items() if k not in ("img", "screen_png", "grid_png", "A")} for s in subs]
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump({"split": meta["split"], "condition": meta["condition"], "summary": summ, "subtiles": out_subs,
               "detections": dets}, open(a.out, "w"), indent=1)
    m_.extra.update(summary=summ); m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out)])
    print(json.dumps(summ))

"""Stage `jev-labelbox` (idea 4): label association as a Choice among numbered candidate text boxes.

For every true icon of the split (so the association is tested on its own, apart from detection):
candidates are text-like blobs near the icon in the colour of its class (carto prints a POI's name in
its icon colour): pixels within --tol of the class's palette colour inside +-60 px, joined
horizontally (1x9) into lines, 4-16 px tall, 6-110 px wide and at least 1.5x as wide as tall (not icons), not containing the icon centre;
stacked lines (gap <= 4 px, overlapping) are also offered merged. Boxes are grown 2 px (as the truth
boxes were). At most --max-boxes, nearest first. The crop (128 px, x4) shows the icon with magenta
corner brackets and the candidates as blue numbered boxes; Jev picks a box or "none".
Baseline "below": the nearest candidate whose centre is within 12 px of the icon's x and whose top is
2-16 px below the icon centre (openstreetmap-carto places names centred below the icon).
Outcomes per icon: hit (box IoU >= 0.5 with the true label box), wrong box, false label (a box when
there is no label), missed label (none when there is one), correct no.
"""
import json, math, os

R, CROP, K, BLUE = 60, 128, 4, (0, 110, 255)

def add_args(p):
    p.add_argument("--images", required=True, help="block-images folder")
    p.add_argument("--palette", required=True)
    p.add_argument("--symbols", required=True)
    p.add_argument("--classes", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--split-json", required=True)
    p.add_argument("--tol", type=float, default=25.0)
    p.add_argument("--prompt", default="box-v2", help="jev.BOX_PROMPTS version")
    p.add_argument("--max-boxes", type=int, default=8)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--repeat", type=int, default=0)
    p.add_argument("--cache", default="cache/api")
    p.add_argument("--api-mode", default="online", choices=["online", "offline", "refresh"])
    p.add_argument("--out", required=True)

def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1])); i = ix * iy
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-9)

def candidates(img, x, y, colour, tol):
    import numpy as np
    from scipy import ndimage
    from mapdig.palette import keep_mask
    H, W = img.shape[:2]
    x0, y0, x1, y1 = max(0, int(x) - R), max(0, int(y) - R), min(W, int(x) + R), min(H, int(y) + R)
    ink = keep_mask(img[y0:y1, x0:x1], [colour], tol)
    lab, _ = ndimage.label(ndimage.binary_dilation(ink, structure=np.ones((1, 9))), structure=np.ones((3, 3)))
    lines = []
    for s in ndimage.find_objects(lab):
        h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
        bx = [x0 + s[1].start - 2, y0 + s[0].start - 2, x0 + s[1].stop + 2, y0 + s[0].stop + 2]
        if 4 <= h <= 16 and 6 <= w <= 110 and w >= 1.5 * h and not (bx[0] <= x <= bx[2] and bx[1] <= y <= bx[3]):
            lines.append(bx)
    out = list(lines)
    for a in lines:
        grp = [a]
        for b in sorted(lines, key=lambda b: b[1]):
            g = grp[-1]
            if b is not a and 0 <= b[1] - g[3] <= 4 and min(b[2], g[2]) - max(b[0], g[0]) > 0:
                grp.append(b)
        if len(grp) > 1:
            m = [min(g[0] for g in grp), min(g[1] for g in grp), max(g[2] for g in grp), max(g[3] for g in grp)]
            if m not in out:
                out.append(m)
    return sorted(out, key=lambda b: math.hypot((b[0] + b[2]) / 2 - x, (b[1] + b[3]) / 2 - y))

def below(cands, x, y):
    ok = [b for b in cands if abs((b[0] + b[2]) / 2 - x) <= 12 and 2 <= b[1] + 2 - y <= 16]
    return min(ok, key=lambda b: b[1]) if ok else None

def crop_png(img, x, y, boxes):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from mapdig.verify import LAND, png
    H, W = img.shape[:2]; x0, y0 = int(round(x)) - CROP // 2, int(round(y)) - CROP // 2
    arr = np.full((CROP, CROP, 3), LAND, np.uint8)
    u0, v0, u1, v1 = max(0, x0), max(0, y0), min(W, x0 + CROP), min(H, y0 + CROP)
    arr[v0 - y0:v1 - y0, u0 - x0:u1 - x0] = img[v0:v1, u0:u1]
    im = Image.fromarray(arr).resize((CROP * K, CROP * K), Image.LANCZOS); d = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 18)
    except OSError:
        font = ImageFont.load_default(size=18)
    cx, cy, h, L = (x - x0) * K, (y - y0) * K, 9 * K, 4 * K
    for sx in (-1, 1):
        for sy in (-1, 1):
            X, Y = cx + sx * h, cy + sy * h
            d.line([(X, Y), (X - sx * L, Y)], fill=(224, 33, 138), width=3); d.line([(X, Y), (X, Y - sy * L)], fill=(224, 33, 138), width=3)
    for i, b in enumerate(boxes):
        r = [(b[0] - x0) * K, (b[1] - y0) * K, (b[2] - x0) * K, (b[3] - y0) * K]
        d.rectangle(r, outline=BLUE, width=2)
        t = str(i + 1); tx, ty = r[0] - 20, r[1] - 10
        d.rectangle([tx, ty, tx + 18, ty + 22], fill=BLUE); d.text((tx + 9, ty + 11), t, fill=(255, 255, 255), font=font, anchor="mm")
    return png(im)

def run(a):
    import csv
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np
    from PIL import Image
    from mapdig.apicache import ApiCache
    from mapdig.blocks import to_img
    from mapdig.jev import Jev, PRICE_IN
    from mapdig.manifest import Manifest
    from mapdig.score import truth_by_block
    from mapdig.verify import pad, png
    meta = json.load(open(os.path.join(a.images, "meta.json")))
    m_ = Manifest("jev-labelbox", {"split": meta["split"], "condition": meta["condition"], "tol": a.tol,
                                   "max_boxes": a.max_boxes, "prompt": a.prompt, "repeat": a.repeat},
                  inputs=[os.path.join(a.images, "meta.json"), a.palette, a.symbols, a.classes, a.labels])
    colour = {e["label"]: e["colours"][0] for e in json.load(open(a.palette))["entries"]}
    row_class = {r["label"].strip().lower(): r.get("class_label") or r["label"] for r in csv.DictReader(open(a.classes))}
    sym = json.load(open(a.symbols)); sdir = os.path.dirname(a.symbols); legend = {}
    for e in sym["entries"]:
        cls = row_class.get(e["label"].strip().lower(), e["label"])
        if e["crop"] and cls not in legend:
            icon = Image.open(os.path.join(sdir, e["crop"])).convert("RGB")
            legend[cls] = (e["label"], png(pad(icon.resize((icon.width * 8, icon.height * 8), Image.LANCZOS))), colour.get(e["label"]))
    truth = truth_by_block(a.labels, a.split_json, meta["split"])
    pts = []
    for b in meta["blocks"]:
        img = np.asarray(Image.open(os.path.join(a.images, b["file"])).convert("RGB"))
        for t in truth[b["id"]]:
            x, y = to_img(b["A"], t["px_x"], t["px_y"])
            tb = None
            if t.get("has_label"):
                p0, p1 = to_img(b["A"], *t["text_box"][:2]), to_img(b["A"], *t["text_box"][2:])
                tb = [p0[0], p0[1], p1[0], p1[1]]
            row, lpng, col = legend[t["label"]]
            cands = candidates(img, x, y, col or "#000000", a.tol)[:a.max_boxes]
            pts.append({"block": b["id"], "fid": t["fid"], "cls": t["label"], "x": x, "y": y, "truth_box": tb, "boxes": cands,
                        "oracle": bool(tb) and any(iou(c, tb) >= 0.5 for c in cands), "below": below(cands, x, y),
                        "_png": crop_png(img, x, y, cands) if cands else None, "_row": row, "_leg": lpng})
    cache = ApiCache(a.cache, a.api_mode); jev = Jev(cache, repeat=a.repeat)
    def ask(p):
        if not p["boxes"]:
            p["jev"] = None; return 0
        e = jev.which_box(p["_png"], p["_leg"], p["_row"], len(p["boxes"]), version=a.prompt)
        w = e["response"]["answers"]["which"]; p["jev_probs"] = w.get("probabilities")
        p["jev"] = None if w["choice"] == "none" else p["boxes"][int(w["choice"]) - 1]
        return e["usage"].get("input_tokens") or 0
    with ThreadPoolExecutor(a.workers) as ex:
        tokens = sum(ex.map(ask, pts))
    def outcomes(key):
        o = {"hit": 0, "wrong_box": 0, "false_label": 0, "missed_label": 0, "correct_no": 0}
        for p in pts:
            b, tb = p[key], p["truth_box"]
            if tb is None:
                o["false_label" if b else "correct_no"] += 1
            elif b is None:
                o["missed_label"] += 1
            else:
                o["hit" if iou(b, tb) >= 0.5 else "wrong_box"] += 1
        said = o["hit"] + o["wrong_box"] + o["false_label"]; lab = sum(p["truth_box"] is not None for p in pts)
        pr, rc = o["hit"] / max(said, 1), o["hit"] / max(lab, 1)
        o.update(precision=round(pr, 3), recall=round(rc, 3), f1=round(2 * pr * rc / max(pr + rc, 1e-9), 3),
                 yes_no_accuracy=round(sum((p[key] is not None) == (p["truth_box"] is not None) for p in pts) / len(pts), 3))
        return o
    summ = {"icons": len(pts), "labelled": sum(p["truth_box"] is not None for p in pts),
            "candidate_recall": sum(p["oracle"] for p in pts), "calls": sum(bool(p["boxes"]) for p in pts),
            "usd": round(tokens * PRICE_IN, 4), "api_new_calls": cache.calls, "jev": outcomes("jev"), "below": outcomes("below")}
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump({"split": meta["split"], "condition": meta["condition"], "summary": summ,
               "points": [{k: v for k, v in p.items() if not k.startswith("_")} for p in pts]}, open(a.out, "w"), indent=1)
    if pts:   # a few example crops next to the output, for the report
        ex = os.path.splitext(a.out)[0] + "_examples"; os.makedirs(ex, exist_ok=True)
        for p in [p for p in pts if p["_png"] and p["truth_box"]][:6] + [p for p in pts if p["_png"] and not p["truth_box"]][:3]:
            open(os.path.join(ex, f"{p['fid']}.png"), "wb").write(p["_png"])
    m_.extra.update(summary=summ); m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out)])
    print(json.dumps(summ))

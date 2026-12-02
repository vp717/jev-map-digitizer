"""Stage `jev-label`: does each detected icon have its own name label, and where is it? (Jev)

Points come from detect-yolo (--source yolo: detections >= --cutoff, with YOLO's class) or from
the ground truth (--source truth: true icons, true class), inside the blocks of one split.
Per point: a --crop px square of the map centred on it (--mark top: icon a quarter from the top), enlarged --k x, optionally with magenta
corner brackets around the icon (--mark corners; brackets rather than a ring, so no line crosses
the label text just below the icon). Jev sees the crop and the legend excerpt for the class and
answers Noul "has its own label?" and Box "where is that label's text?" in one call.

Scoring against label-truth (labels.json): a YOLO point takes the label truth of the nearest
true icon within --match-px (any class; none: a false detection, no label). A point is a hit
when Jev says yes (P >= --threshold), the icon has a label and IoU(Jev box, true text box)
>= --iou. Jev saying yes elsewhere is a false label; a labelled icon not hit is a missed label.
Writes --outdir/results.json (per point and summary) and the exact crops sent (crops/).
"""
import io, json, math, os

LAND = (242, 239, 233)

def add_args(p):
    p.add_argument("--map", required=True)
    p.add_argument("--symbols", required=True, help="read-legend symbols.json (legend crops next to it)")
    p.add_argument("--classes", required=True)
    p.add_argument("--labels", required=True, help="label-truth labels.json")
    p.add_argument("--split-json", required=True)
    p.add_argument("--split", required=True, choices=["train", "val", "test"])
    p.add_argument("--source", required=True, choices=["yolo", "truth"])
    p.add_argument("--detections", help="detect-yolo JSON (for --source yolo)")
    p.add_argument("--cutoff", type=float, default=0.25, help="YOLO confidence cutoff")
    p.add_argument("--crop", type=int, default=128)
    p.add_argument("--k", type=int, default=4)
    p.add_argument("--mark", choices=["none", "corners", "top"], default="none",
                   help="top: corner brackets, and the icon a quarter of the crop from the top instead of centred")
    p.add_argument("--prompt-version", default="label-v1")
    p.add_argument("--threshold", type=float, default=0.5)
    p.add_argument("--iou", type=float, default=0.5)
    p.add_argument("--match-px", type=float, default=7)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--repeat", type=int, default=0)
    p.add_argument("--cache", default="cache/api")
    p.add_argument("--api-mode", default="online", choices=["online", "offline", "refresh"])
    p.add_argument("--outdir", required=True)

def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix * iy
    return ix * iy / u if u > 0 else 0.0

def run(a):
    import csv
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np, rasterio
    from PIL import Image, ImageDraw
    from rasterio.windows import Window
    from mapdig.apicache import ApiCache
    from mapdig.jev import Jev, PRICE_IN
    from mapdig.manifest import Manifest
    m_ = Manifest("jev-label", {k: getattr(a, k) for k in ("split", "source", "cutoff", "crop", "k", "mark", "prompt_version",
                                                            "threshold", "iou", "match_px", "repeat")},
                  inputs=[a.map, a.symbols, a.labels, a.split_json] + ([a.detections] if a.detections else []))
    os.makedirs(os.path.join(a.outdir, "crops"), exist_ok=True)
    blocks = [b for b in json.load(open(a.split_json))["blocks"] if b["split"] == a.split]
    inside = lambda x, y: any(b["window"][0] <= x < b["window"][2] and b["window"][1] <= y < b["window"][3] for b in blocks)
    truth = [p for p in json.load(open(a.labels))["points"] if inside(p["px_x"], p["px_y"])]

    # legend excerpt per class: the first legend row of that class (the CSV says which rows belong to it)
    row_class = {r["label"].strip().lower(): r.get("class_label") or r["label"] for r in csv.DictReader(open(a.classes))}
    sym = json.load(open(a.symbols)); sdir = os.path.dirname(a.symbols)
    legend = {}
    for e in sym["entries"]:
        cls = row_class.get(e["label"].strip().lower())
        if e["crop"] and cls and cls not in legend:
            icon = Image.open(os.path.join(sdir, e["crop"])).convert("RGB")
            icon = icon.resize((icon.width * a.k, icon.height * a.k), Image.LANCZOS)
            side = max(280, icon.width + 8, icon.height + 8)
            c = Image.new("RGB", (side, side), LAND); c.paste(icon, ((side - icon.width) // 2, (side - icon.height) // 2))
            b = io.BytesIO(); c.save(b, "PNG"); legend[cls] = b.getvalue()

    if a.source == "yolo":
        pts = [{"x": d["x"], "y": d["y"], "w": d["w"], "h": d["h"], "cls": d["cls"], "conf": d["conf"]}
               for b in json.load(open(a.detections))["blocks"] for d in b["det"] if d["conf"] >= a.cutoff]
    else:
        pts = [{"x": p["px_x"], "y": p["px_y"], "w": 14, "h": 14, "cls": p["label"], "fid": p["fid"]} for p in truth]
    for p in pts:   # label truth of the nearest true icon within match_px
        n = min(truth, key=lambda t: math.hypot(t["px_x"] - p["x"], t["px_y"] - p["y"]))
        ok = math.hypot(n["px_x"] - p["x"], n["px_y"] - p["y"]) <= a.match_px
        p["true_icon"] = n["fid"] if ok else None
        p["has_label"] = bool(ok and n["has_label"])
        p["text_box"] = n.get("text_box") if ok else None

    src = rasterio.open(a.map); R = a.crop // 2; K = a.k
    def crop_png(p):
        x0, y0 = int(round(p["x"])) - R, int(round(p["y"])) - (a.crop // 4 if a.mark == "top" else R)
        arr = np.full((a.crop, a.crop, 3), LAND, np.uint8)
        u0, v0, u1, v1 = max(0, x0), max(0, y0), min(src.width, x0 + a.crop), min(src.height, y0 + a.crop)
        arr[v0 - y0:v1 - y0, u0 - x0:u1 - x0] = np.moveaxis(src.read((1, 2, 3), window=Window(u0, v0, u1 - u0, v1 - v0)), 0, -1)
        im = Image.fromarray(arr).resize((a.crop * K, a.crop * K), Image.LANCZOS)
        if a.mark in ("corners", "top"):   # brackets 2 map px outside the icon box, arms 4 map px, 2 image px wide
            d = ImageDraw.Draw(im); col = (224, 33, 138)
            hx, hy = (p["w"] / 2 + 2) * K, (p["h"] / 2 + 2) * K; cx, cy = (p["x"] - x0) * K, (p["y"] - y0) * K; L = 4 * K
            for sx in (-1, 1):
                for sy in (-1, 1):
                    X, Y = cx + sx * hx, cy + sy * hy
                    d.line([(X, Y), (X - sx * L, Y)], fill=col, width=2); d.line([(X, Y), (X, Y - sy * L)], fill=col, width=2)
        b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue(), (x0, y0)

    cache = ApiCache(a.cache, a.api_mode); jev = Jev(cache, repeat=a.repeat)
    crops = []   # cut every crop first: a GDAL dataset must not be read from several threads
    for i, p in enumerate(pts):
        png, origin = crop_png(p)
        open(os.path.join(a.outdir, "crops", f"{i:04d}.png"), "wb").write(png)
        crops.append((png, origin))
    def ask(ip):
        i, p = ip
        png, (x0, y0) = crops[i]
        name = f"{i:04d}.png"
        r = jev.label_and_box(png, legend[p["cls"]], p["cls"], mark=a.mark, version=a.prompt_version)
        ans = r["response"]["answers"]
        bx = ans["label_box"]["box"]
        box = [x0 + bx["left"] * a.crop, y0 + bx["top"] * a.crop, x0 + bx["right"] * a.crop, y0 + bx["bottom"] * a.crop]
        return {**p, "crop": f"crops/{name}", "crop_origin": [x0, y0], "p_label": ans["has_label"]["noul"],
                "box": [round(v, 1) for v in box], "box_conf": ans["label_box"].get("confidence"),
                "tokens": r["usage"].get("input_tokens") or 0}
    with ThreadPoolExecutor(a.workers) as ex:
        res = list(ex.map(ask, enumerate(pts)))

    tp = fp_none = fp_box = fn = 0
    for q in res:
        q["says"] = q["p_label"] >= a.threshold
        q["iou"] = round(iou(q["box"], q["text_box"]), 3) if q["text_box"] else None
        if q["says"] and q["has_label"] and q["iou"] >= a.iou: q["outcome"] = "hit"; tp += 1
        elif q["says"] and q["has_label"]: q["outcome"] = "wrong box"; fp_box += 1; fn += 1
        elif q["says"]: q["outcome"] = "false label"; fp_none += 1
        elif q["has_label"]: q["outcome"] = "missed label"; fn += 1
        else: q["outcome"] = "correct no"
    P = tp / max(tp + fp_none + fp_box, 1); Rc = tp / max(tp + fn, 1)
    yesno = sum(q["says"] == q["has_label"] for q in res) / max(len(res), 1)
    hits = sorted(q["iou"] for q in res if q["outcome"] == "hit")
    tokens = sum(q["tokens"] for q in res)
    summ = {"points": len(res), "labelled": sum(q["has_label"] for q in res), "said_yes": sum(q["says"] for q in res),
            "hit": tp, "wrong_box": fp_box, "false_label": fp_none, "missed_label": fn - fp_box,
            "precision": round(P, 3), "recall": round(Rc, 3), "f1": round(2 * P * Rc / max(P + Rc, 1e-9), 3),
            "yes_no_accuracy": round(yesno, 3), "median_iou_hits": hits[len(hits) // 2] if hits else None,
            "calls": len(res), "usd": round(tokens * PRICE_IN, 4), "api_new_calls": cache.calls, "api_cache_hits": cache.hits}
    json.dump({"settings": {k: v for k, v in vars(a).items() if k != "stage"}, "summary": summ, "points": res},
              open(os.path.join(a.outdir, "results.json"), "w"), indent=1)
    m_.extra.update(summary=summ)
    m_.write(os.path.join(a.outdir, "manifest.json"), outputs=["results.json", "crops/"])
    print(json.dumps(summ))

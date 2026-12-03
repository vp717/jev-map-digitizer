"""Stage `jev-areas` (idea 5): which legend fill is each area painted with?

Area classes: the openstreetmap-carto fills (v5.9.0, style/landcover.mss etc.) that cover >= 0.3% of
the val+test blocks (AREA_FILLS). Truth: a pixel of the clean block image whose colour is exactly one
of the fills has that class; every other pixel (roads, text, lines, symbols, anti-aliasing) is ignored.
For degraded images the truth is warped with the image's own affine.
Regions: median filter (5 px), then flood-fill region growing (4-connected, neighbour difference
<= --diff per channel); regions of >= --min-px are classified, the rest left unlabelled.
Methods per region (its median colour):
  nearest     the fill nearest in CIE Lab (none if > --max-de)
  nearest_wb  the same after a white balance (each channel scaled so its 99th percentile is 255)
  jev         Choice among the fill swatches (+ "none"): crop of 96 px around the region's most interior
              point, x4, with the region outlined in magenta. Regions with nearest ΔE > --max-de are not asked.
Score: pixel accuracy over truth pixels (unlabelled pixels count as wrong) and the mean per-class accuracy.
"""
import json, os

AREA_FILLS = {   # class -> carto fill
    "Residential": "#e0dfdf", "Building": "#d9d0c9", "Forest": "#add19e", "Industrial / railway": "#ebdbe8",
    "School / college / hospital grounds": "#ffffe5", "Sports centre / stadium": "#dffce2", "Park": "#c8facc",
    "Commercial": "#f2dad9", "Grass / meadow / garden": "#cdebb0", "Allotments": "#c9e1bf", "Water": "#aad3df",
    "Parking": "#eeeeee", "Construction / brownfield": "#c7c7b4", "Pitch / track": "#88e0be", "Orchard / vineyard": "#aedfa3",
    "Scrub": "#c8d7ab", "Land (no land use)": "#f2efe9", "Cemetery": "#aacbaf",
}
CROP, K = 96, 4

def add_args(p):
    p.add_argument("--images", required=True, help="block-images folder")
    p.add_argument("--clean", required=True, help="the clean block-images folder of the same split (for the truth)")
    p.add_argument("--diff", type=int, default=2)
    p.add_argument("--min-px", type=int, default=400)
    p.add_argument("--max-de", type=float, default=30.0)
    p.add_argument("--no-jev", action="store_true")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--repeat", type=int, default=0)
    p.add_argument("--cache", default="cache/api")
    p.add_argument("--api-mode", default="online", choices=["online", "offline", "refresh"])
    p.add_argument("--out", required=True)

def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))

def lab(rgb):
    import cv2, numpy as np
    a = np.asarray(rgb, np.float32).reshape(-1, 1, 3) / 255.0
    return cv2.cvtColor(a, cv2.COLOR_RGB2Lab).reshape(-1, 3)

def segment(img, diff):
    import cv2, numpy as np
    f = cv2.medianBlur(np.ascontiguousarray(img), 5); H, W = f.shape[:2]
    out = np.zeros((H, W), np.int32); n = 0
    for y in range(0, H, 2):
        for x in range(0, W, 2):
            if out[y, x]:
                continue
            m = np.zeros((H + 2, W + 2), np.uint8)
            _, _, m, (rx, ry, rw, rh) = cv2.floodFill(f.copy(), m, (x, y), 0, (diff,) * 3, (diff,) * 3,
                                                      4 | cv2.FLOODFILL_MASK_ONLY | (1 << 8))
            n += 1; sub = m[1 + ry:1 + ry + rh, 1 + rx:1 + rx + rw] > 0; o = out[ry:ry + rh, rx:rx + rw]
            o[sub & (o == 0)] = n
    return out, f

def truth_map(clean_img, M, shape):
    """Class index per pixel (-1: ignored) in the clean image, warped by M (clean px -> image px)."""
    import cv2, numpy as np
    t = np.full(clean_img.shape[:2], -1, np.int16)
    for i, h in enumerate(AREA_FILLS.values()):
        t[(clean_img == np.array(hex_rgb(h), np.uint8)).all(-1)] = i
    if M is None:
        return t
    return cv2.warpAffine(t.astype(np.float32), M[:2], (shape[1], shape[0]), flags=cv2.INTER_NEAREST,
                          borderValue=-1).astype(np.int16)

def swatch(h):
    from PIL import Image, ImageDraw
    from mapdig.verify import png
    im = Image.new("RGB", (280, 280), hex_rgb(h)); ImageDraw.Draw(im).rectangle([0, 0, 279, 279], outline=(150, 150, 150), width=2)
    return png(im)

def region_crop(img, reg, cx, cy):
    import cv2, numpy as np
    from PIL import Image
    from mapdig.verify import LAND, png
    H, W = img.shape[:2]; x0, y0 = int(cx) - CROP // 2, int(cy) - CROP // 2
    arr = np.full((CROP, CROP, 3), LAND, np.uint8); mk = np.zeros((CROP, CROP), np.uint8)
    u0, v0, u1, v1 = max(0, x0), max(0, y0), min(W, x0 + CROP), min(H, y0 + CROP)
    arr[v0 - y0:v1 - y0, u0 - x0:u1 - x0] = img[v0:v1, u0:u1]; mk[v0 - y0:v1 - y0, u0 - x0:u1 - x0] = reg[v0:v1, u0:u1]
    big = cv2.resize(arr, (CROP * K, CROP * K), interpolation=cv2.INTER_LANCZOS4)
    mkb = cv2.resize(mk, (CROP * K, CROP * K), interpolation=cv2.INTER_NEAREST)
    cs, _ = cv2.findContours(mkb, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    big = np.ascontiguousarray(big); cv2.drawContours(big, cs, -1, (224, 33, 138), 3)
    return png(Image.fromarray(big))

def run(a):
    from concurrent.futures import ThreadPoolExecutor
    import cv2, numpy as np
    from PIL import Image
    from mapdig.apicache import ApiCache
    from mapdig.jev import Jev, PRICE_IN
    from mapdig.manifest import Manifest
    meta = json.load(open(os.path.join(a.images, "meta.json"))); cmeta = {b["id"]: b for b in json.load(open(os.path.join(a.clean, "meta.json")))["blocks"]}
    m_ = Manifest("jev-areas", {"split": meta["split"], "condition": meta["condition"], "diff": a.diff, "min_px": a.min_px,
                                "max_de": a.max_de, "repeat": a.repeat}, inputs=[os.path.join(a.images, "meta.json")])
    names = list(AREA_FILLS); flab = lab([hex_rgb(h) for h in AREA_FILLS.values()])
    opts = [(n, swatch(h)) for n, h in AREA_FILLS.items()]
    blocks, jobs = [], []
    for b in meta["blocks"]:
        img = np.asarray(Image.open(os.path.join(a.images, b["file"])).convert("RGB"))
        cb = cmeta[b["id"]]; clean = np.asarray(Image.open(os.path.join(a.clean, cb["file"])).convert("RGB"))
        Ad, Ac = np.vstack([b["A"], [0, 0, 1]]), np.vstack([cb["A"], [0, 0, 1]])
        M = Ad @ np.linalg.inv(Ac); M = None if np.allclose(M, np.eye(3)) else M
        truth = truth_map(clean, M, img.shape)
        reg, f = segment(img, a.diff)
        wb = np.clip(img.astype(np.float32) * (255.0 / np.maximum(np.percentile(img.reshape(-1, 3), 99, axis=0), 1)), 0, 255)
        sizes = np.bincount(reg.ravel()); regions = []
        for r in np.nonzero(sizes >= a.min_px)[0]:
            if r == 0:
                continue
            m = reg == r
            col = np.median(f[m], axis=0); colw = np.median(wb[m], axis=0)
            d = np.linalg.norm(flab - lab([col])[0], axis=1); dw = np.linalg.norm(flab - lab([colw])[0], axis=1)
            q = {"id": int(r), "px": int(sizes[r]), "colour": [int(v) for v in col],
                 "nearest": names[int(d.argmin())] if d.min() <= a.max_de else None,
                 "nearest_wb": names[int(dw.argmin())] if dw.min() <= a.max_de else None, "de": round(float(d.min()), 1)}
            if d.min() <= a.max_de and not a.no_jev:
                dt = cv2.distanceTransform(np.pad(m, 1).astype(np.uint8), cv2.DIST_L2, 5)[1:-1, 1:-1]
                cy, cx = np.unravel_index(dt.argmax(), dt.shape)
                jobs.append((q, region_crop(img, m.astype(np.uint8), cx, cy)))
            else:
                q["jev"] = None
            regions.append(q)
        blocks.append({"id": b["id"], "regions": regions, "_reg": reg, "_truth": truth})
    print(f"{len(jobs)} regions to ask Jev (about ${len(jobs) * 11000 * PRICE_IN:.2f})", flush=True)
    cache = ApiCache(a.cache, a.api_mode); jev = Jev(cache, repeat=a.repeat)
    def ask(job):
        q, crop = job
        e = jev.which_fill(crop, opts)
        w = e["response"]["answers"]["which"]; q["jev"] = None if w["choice"] == "none" else w["choice"]
        q["jev_top"] = max((w.get("probabilities") or {"": 0}).values())
        return e["usage"].get("input_tokens") or 0
    with ThreadPoolExecutor(a.workers) as ex:
        tokens = sum(ex.map(ask, jobs))
    summ = {"regions": sum(len(b["regions"]) for b in blocks), "jev_calls": len(jobs), "usd": round(tokens * PRICE_IN, 4),
            "api_new_calls": cache.calls}
    for meth in ("nearest", "nearest_wb") + (() if a.no_jev else ("jev",)):
        ok = np.zeros(len(names)); tot = np.zeros(len(names))
        for b in blocks:
            pred = np.full(b["_reg"].shape, -1, np.int16); lut = {}
            for q in b["regions"]:
                if q.get(meth):
                    lut[q["id"]] = names.index(q[meth])
            if lut:
                ids = np.array(list(lut)); vals = np.array(list(lut.values()), np.int16)
                full = np.full(b["_reg"].max() + 1, -1, np.int16); full[ids] = vals; pred = full[b["_reg"]]
            t = b["_truth"]; v = t >= 0
            tot += np.bincount(t[v], minlength=len(names)); ok += np.bincount(t[v][pred[v] == t[v]], minlength=len(names))
        has = tot > 0
        summ[meth] = {"pixel_acc": round(float(ok.sum() / tot.sum()), 4), "mean_class_acc": round(float((ok[has] / tot[has]).mean()), 4),
                      "per_class": {names[i]: round(float(ok[i] / tot[i]), 3) for i in np.nonzero(has)[0]}}
    summ["truth_px"] = int(tot.sum())
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump({"split": meta["split"], "condition": meta["condition"], "summary": summ,
               "blocks": [{k: v for k, v in b.items() if not k.startswith("_")} for b in blocks]}, open(a.out, "w"), indent=1)
    m_.extra.update(summary={k: v for k, v in summ.items()}); m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out)])
    print(json.dumps({k: (v if not isinstance(v, dict) else {kk: vv for kk, vv in v.items() if kk != "per_class"}) for k, v in summ.items()}))

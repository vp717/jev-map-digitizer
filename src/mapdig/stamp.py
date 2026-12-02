"""Stages `stamp` and `real-tiles`: YOLO datasets for the legend-stamped and real-label models.

stamp (legend-only): Opus's legend crops are pasted at random onto clean backgrounds (the map
render with every class icon hidden), DIGMAPPER-style (arXiv 2506.16006 §2.4): random
positions, stamps never overlap each other, no augmentation. A legend crop is a rectangle
cut from the legend sheet, so its corners are legend background. Each crop is turned into a
sprite with an alpha channel using only legend information: the sheet's background colour and
the palette Opus read for that entry (stage read-palette). A pixel's alpha is its share of the
nearest palette colour on the line between background and that colour; pixels that fit no such
line (a blend of two palette colours) stay opaque. So a stamp blends into whatever it lands
on, like a drawn icon, instead of arriving on a beige square.

Patches come from the blocks of one split only (`--split train|val`), each patch inside a single
block, so no background is shared between splits.

real-tiles (reference model): the real map (map.tif) cut into patches inside train/val blocks,
labelled with the render-diff ground truth.

Both write a YOLO dataset: images/<split>/*.png, labels/<split>/*.txt (class cx cy w h,
normalised), plus classes.json. Class ids follow the class order in the classes CSV (one id per
class; variant rows such as the grey Picnic table share their class's id).
"""
import csv, json, os

def add_args(p):
    p.add_argument("--clean", required=True, help="clean.tif (every class icon hidden)")
    p.add_argument("--split-json", required=True)
    p.add_argument("--split", required=True, choices=["train", "val", "test"])
    p.add_argument("--symbols", required=True, help="legend_read symbols.json (Opus crops)")
    p.add_argument("--palette", required=True, help="palette.json from read-palette")
    p.add_argument("--classes", required=True)
    p.add_argument("--patch", type=int, default=640)
    p.add_argument("--per-row", type=int, default=3000, help="stamped instances per legend row")
    p.add_argument("--stamps", nargs=2, type=int, default=[20, 40], metavar=("MIN", "MAX"))
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--outdir", required=True)

def add_args_real(p):
    p.add_argument("--map", required=True)
    p.add_argument("--gt", required=True)
    p.add_argument("--split-json", required=True)
    p.add_argument("--split", required=True, choices=["train", "val", "test"])
    p.add_argument("--classes", required=True)
    p.add_argument("--patch", type=int, default=640)
    p.add_argument("--outdir", required=True)

def class_ids(classes_csv):
    """class label -> id, in CSV order, one per class (variant rows share)."""
    ids = {}
    for row in csv.DictReader(open(classes_csv)):
        lab = row.get("class_label") or row["label"]
        ids.setdefault(lab, len(ids))
    return ids

def sprite(crop_rgb, bg_rgb, palette_hex, min_alpha=0.04, seg=18.0):
    """RGBA sprite from a legend crop: alpha from the legend background and the entry's palette."""
    import numpy as np
    from mapdig.palette import hex_rgb
    p = crop_rgb.astype(float); bg = np.array(bg_rgb, float)
    best_a = np.zeros(p.shape[:2]); best_c = np.zeros(p.shape); best_r = np.full(p.shape[:2], np.inf)
    for h in palette_hex:
        c = np.array(hex_rgb(h), float); v = c - bg; vv = (v * v).sum() + 1e-6
        if np.sqrt(vv) < 8:   # palette colour indistinguishable from the background
            continue
        a = np.clip(((p - bg) * v).sum(-1) / vv, 0, 1)
        r = np.linalg.norm(p - (bg + a[..., None] * v), axis=-1)
        better = r < best_r
        best_a[better], best_r[better], best_c[better] = a[better], r[better], c
    on_bg = np.abs(p - bg).max(-1) <= 8
    fits = best_r <= seg
    alpha = np.where(on_bg, 0.0, np.where(fits, best_a, 1.0))
    rgb = np.where((fits & ~on_bg)[..., None], best_c, p)
    alpha[alpha < min_alpha] = 0
    return np.dstack([rgb, alpha * 255]).round().astype(np.uint8)

def _write(outdir, split, name, img, labels):
    from PIL import Image
    Image.fromarray(img).save(os.path.join(outdir, "images", split, name + ".png"))
    with open(os.path.join(outdir, "labels", split, name + ".txt"), "w") as fh:
        fh.writelines(f"{c} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}\n" for c, cx, cy, w, h in labels)

def _blocks(split_json, split, patch):
    bl = [b for b in json.load(open(split_json))["blocks"] if b["split"] == split]
    ok = [b for b in bl if b["window"][2] - b["window"][0] >= patch and b["window"][3] - b["window"][1] >= patch]
    return bl, ok

def run(a):
    import numpy as np
    from osgeo import gdal
    from PIL import Image
    from mapdig.manifest import Manifest
    gdal.UseExceptions()
    m_ = Manifest("stamp", {k: getattr(a, k) for k in ("split", "patch", "per_row", "stamps", "seed")},
                  inputs=[a.clean, a.split_json, a.symbols, a.palette, a.classes])
    for d in ("images", "labels"):
        os.makedirs(os.path.join(a.outdir, d, a.split), exist_ok=True)
    ids = class_ids(a.classes)
    sym = json.load(open(a.symbols)); sdir = os.path.dirname(a.symbols)
    pal = json.load(open(a.palette))
    pal_by_label = {e["label"]: e["colours"] for e in pal["entries"]}
    bg = tuple(int(pal["background"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    # Opus's label text names the legend row; the classes CSV says which class that row belongs to.
    # (symbols.json's gt_* fields come from the true legend boxes and are for evaluation only.)
    row_class = {r["label"].strip().lower(): r.get("class_label") or r["label"] for r in csv.DictReader(open(a.classes))}
    rows = []
    for e in sym["entries"]:
        if not e["crop"]:
            continue
        crop = np.asarray(Image.open(os.path.join(sdir, e["crop"])).convert("RGB"))
        cls = row_class.get(e["label"].strip().lower())
        if cls is None:
            raise SystemExit(f"Opus read a legend label {e['label']!r} that matches no row of {a.classes}")
        rows.append({"label": e["label"], "cls": ids[cls], "sprite": sprite(crop, bg, pal_by_label[e["label"]])})
    os.makedirs(os.path.join(a.outdir, "sprites"), exist_ok=True)
    for i, r in enumerate(rows):
        Image.fromarray(r["sprite"]).resize((r["sprite"].shape[1] * 8, r["sprite"].shape[0] * 8), Image.NEAREST) \
            .save(os.path.join(a.outdir, "sprites", f"{i:02d}.png"))

    clean = gdal.Open(a.clean)
    _, blocks = _blocks(a.split_json, a.split, a.patch)
    if not blocks:
        raise SystemExit(f"no {a.split} block fits a {a.patch} px patch")
    rng = np.random.default_rng(a.seed + {"train": 0, "val": 1, "test": 2}[a.split])
    counts = np.zeros(len(rows), int)
    n_patch, skipped = 0, 0
    while counts.min() < a.per_row:
        b = blocks[rng.integers(len(blocks))]
        x0 = int(rng.integers(b["window"][0], b["window"][2] - a.patch + 1))
        y0 = int(rng.integers(b["window"][1], b["window"][3] - a.patch + 1))
        img = np.stack([clean.GetRasterBand(k + 1).ReadAsArray(x0, y0, a.patch, a.patch) for k in range(3)], -1).astype(float)
        taken = np.zeros((a.patch, a.patch), bool)
        labels = []
        for _ in range(int(rng.integers(a.stamps[0], a.stamps[1] + 1))):
            j = int(np.flatnonzero(counts == counts.min())[rng.integers((counts == counts.min()).sum())]) \
                if rng.random() < 0.5 else int(rng.integers(len(rows)))   # keep rows balanced
            s = rows[j]["sprite"]; h, w = s.shape[:2]
            for _try in range(30):
                px, py = int(rng.integers(0, a.patch - w + 1)), int(rng.integers(0, a.patch - h + 1))
                if not taken[max(py - 1, 0):py + h + 1, max(px - 1, 0):px + w + 1].any():
                    break
            else:
                skipped += 1; continue
            al = s[..., 3:4] / 255.0
            img[py:py + h, px:px + w] = al * s[..., :3] + (1 - al) * img[py:py + h, px:px + w]
            taken[py:py + h, px:px + w] = True
            labels.append((rows[j]["cls"], (px + w / 2) / a.patch, (py + h / 2) / a.patch, w / a.patch, h / a.patch))
            counts[j] += 1
        _write(a.outdir, a.split, f"{a.split}_{n_patch:05d}_x{x0}_y{y0}", img.round().astype(np.uint8), labels)
        n_patch += 1
    json.dump({"names": {v: k for k, v in ids.items()}, "rows": [r["label"] for r in rows]},
              open(os.path.join(a.outdir, "classes.json"), "w"), indent=1)
    m_.extra.update(patches=n_patch, instances=int(counts.sum()), per_row_min=int(counts.min()),
                    per_row_max=int(counts.max()), skipped_no_room=skipped, blocks=len(blocks))
    m_.write(os.path.join(a.outdir, f"manifest_{a.split}.json"), outputs=[f"images/{a.split}/", f"labels/{a.split}/"])
    print(f"{a.split}: {n_patch} patches, {counts.sum()} stamps ({counts.min()}-{counts.max()} per row) from {len(blocks)} blocks")

def run_real(a):
    import numpy as np
    from osgeo import gdal, ogr
    from mapdig.manifest import Manifest
    gdal.UseExceptions(); ogr.UseExceptions()
    m_ = Manifest("real-tiles", {"split": a.split, "patch": a.patch}, inputs=[a.map, a.gt, a.split_json, a.classes])
    for d in ("images", "labels"):
        os.makedirs(os.path.join(a.outdir, d, a.split), exist_ok=True)
    ids = class_ids(a.classes)
    ds = gdal.Open(a.map)
    gds = ogr.Open(a.gt)
    pts = [(f.GetField("px_x"), f.GetField("px_y"), f.GetField("bbox_w"), f.GetField("bbox_h"), f.GetField("label"))
           for f in gds.GetLayer("gt")]
    all_blocks, _ = _blocks(a.split_json, a.split, a.patch)
    n_img = n_lab = 0
    for b in all_blocks:   # patches covering the block, each inside it (corners), plus the block's own icons only
        bx0, by0, bx1, by1 = b["window"]
        xs = sorted({bx0, max(bx0, bx1 - a.patch)}); ys = sorted({by0, max(by0, by1 - a.patch)})
        for x0 in xs:
            for y0 in ys:
                pw, ph = min(a.patch, bx1 - x0), min(a.patch, by1 - y0)
                img = np.full((a.patch, a.patch, 3), 255, np.uint8)
                img[:ph, :pw] = np.stack([ds.GetRasterBand(k + 1).ReadAsArray(x0, y0, pw, ph) for k in range(3)], -1)
                labels = [(ids[lab], (cx - x0) / a.patch, (cy - y0) / a.patch, w / a.patch, h / a.patch)
                          for cx, cy, w, h, lab in pts
                          if x0 <= cx < x0 + pw and y0 <= cy < y0 + ph and lab in ids]
                _write(a.outdir, a.split, f"{a.split}_{b['id']}_{x0}_{y0}", img, labels)
                n_img += 1; n_lab += len(labels)
    json.dump({"names": {v: k for k, v in ids.items()}}, open(os.path.join(a.outdir, "classes.json"), "w"), indent=1)
    m_.extra.update(images=n_img, labels=n_lab, blocks=len(all_blocks))
    m_.write(os.path.join(a.outdir, f"manifest_{a.split}.json"), outputs=[f"images/{a.split}/", f"labels/{a.split}/"])
    print(f"{a.split}: {n_img} real patches, {n_lab} labelled icons from {len(all_blocks)} blocks")

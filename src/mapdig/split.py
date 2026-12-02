"""Stage `split`: assign square map blocks to train / val / test.

Blocks are `--block-m` Web Mercator metres on a side, aligned to the global EPSG:3857 grid so a
block's identity doesn't depend on the area's bbox. Edge blocks are clipped to the map; blocks
with less than half their area on the map are dropped. Blocks are shuffled with `--seed` and the
first round(fraction * n) go to each split in the order train, val, test (test takes the rest).
Writes --out (JSON): block windows in map pixels, their split, and ground-truth icons per split.
"""
import json, math, os

def add_args(p):
    p.add_argument("--map", required=True, help="map.tif (size and geotransform)")
    p.add_argument("--gt", required=True, help="gt.gpkg, to count icons per split")
    p.add_argument("--block-m", type=float, default=500)
    p.add_argument("--fractions", nargs=3, type=float, default=[0.6, 0.2, 0.2], metavar=("TRAIN", "VAL", "TEST"))
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--out", required=True)

def run(a):
    import numpy as np
    from osgeo import gdal, ogr
    from mapdig.manifest import Manifest
    gdal.UseExceptions(); ogr.UseExceptions()
    m_ = Manifest("split", {"block_m": a.block_m, "fractions": a.fractions, "seed": a.seed}, inputs=[a.map, a.gt])
    ds = gdal.Open(a.map)
    x0m, res, _, y1m, _, nres = ds.GetGeoTransform()
    W, H = ds.RasterXSize, ds.RasterYSize
    x1m, y0m = x0m + W * res, y1m + H * nres
    bm = a.block_m
    blocks = []
    for gy in range(math.floor(y0m / bm), math.ceil(y1m / bm)):
        for gx in range(math.floor(x0m / bm), math.ceil(x1m / bm)):
            # block extent in map pixels (y grows downwards), clipped to the map
            px0 = max(0, round((gx * bm - x0m) / res)); px1 = min(W, round(((gx + 1) * bm - x0m) / res))
            py0 = max(0, round((y1m - (gy + 1) * bm) / res)); py1 = min(H, round((y1m - gy * bm) / res))
            full = (bm / res) ** 2
            if px1 > px0 and py1 > py0 and (px1 - px0) * (py1 - py0) >= 0.5 * full:
                blocks.append({"id": f"{gx}_{gy}", "window": [px0, py0, px1, py1]})
    rng = np.random.default_rng(a.seed)
    order = rng.permutation(len(blocks))
    n = len(blocks)
    n_tr, n_va = round(a.fractions[0] * n), round(a.fractions[1] * n)
    for rank, i in enumerate(order):
        blocks[i]["split"] = "train" if rank < n_tr else "val" if rank < n_tr + n_va else "test"
    blocks.sort(key=lambda b: (b["window"][1], b["window"][0]))

    # ground-truth icons per split (icons outside every kept block are counted as "none")
    gds = ogr.Open(a.gt); lyr = gds.GetLayer("gt")   # keep the datasource alive while iterating
    counts = {}
    for f in lyr:
        x, y = f.GetField("px_x"), f.GetField("px_y")
        sp = next((b["split"] for b in blocks
                   if b["window"][0] <= x < b["window"][2] and b["window"][1] <= y < b["window"][3]), "none")
        lab = f.GetField("label") + ("" if f.GetField("appearance") in (None, "", "unknown") or "@" not in f.GetField("appearance") else " (faded)")
        counts.setdefault(lab, {"train": 0, "val": 0, "test": 0, "none": 0})[sp] += 1
    out = {"map": a.map, "size_px": [W, H], "block_m": bm, "block_px": bm / res, "seed": a.seed,
           "fractions": a.fractions, "n_blocks": {s: sum(b["split"] == s for b in blocks) for s in ("train", "val", "test")},
           "blocks": blocks, "icons": dict(sorted(counts.items()))}
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1)
    m_.extra.update(n_blocks=out["n_blocks"])
    m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out)])
    tot = {s: sum(c[s] for c in counts.values()) for s in ("train", "val", "test", "none")}
    print(f"{n} blocks of {bm:g} m ({bm / res:.0f} px): {out['n_blocks']}; icons {tot}")
    for lab, c in out["icons"].items():
        flag = "  <- none in test" if c["test"] == 0 else ""
        print(f"  {lab:<32} train {c['train']:4d}  val {c['val']:4d}  test {c['test']:4d}{flag}")

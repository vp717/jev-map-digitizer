"""Stage `label-truth`: which class icons have a visible name label, and where it is (render diff).

Re-render the map exactly as map.tif (checked: no pixel may differ), then again with every
TextSymbolizer whose rule filter names one of our classes' features at opacity 0 (text and
halo). Opacity 0 still takes part in collision/placement, so nothing else moves; the changed
pixels are the hidden labels. Some of those rules also cover POIs outside our classes (e.g. all
shops), so a text blob counts as a class icon's label only where openstreetmap-carto puts one:
centred under the icon (|dx| <= --max-dx) with its top --dy-min..--dy-max px below the icon centre.
A class icon with no such blob has no visible label (no name, or the label lost a collision).
Writes --out (JSON): per ground-truth icon (gt.gpkg FID) has_label and the text box in map px,
plus the blobs not given to any icon; and nolabels.tif beside it.
"""
import json, os, re

def add_args(p):
    p.add_argument("--map", required=True, help="map.tif (the render to reproduce)")
    p.add_argument("--gt", required=True)
    p.add_argument("--classes", required=True)
    p.add_argument("--zoom", type=int, required=True)
    p.add_argument("--scale", type=float, required=True)
    p.add_argument("--hide-faded", action="store_true", help="as for groundtruth (must match map.tif)")
    p.add_argument("--diff-threshold", type=int, default=8)
    p.add_argument("--merge-px", type=int, default=2, help="dilation that joins letters, words and lines")
    p.add_argument("--max-dx", type=float, default=3)
    p.add_argument("--dy-min", type=float, default=4)
    p.add_argument("--dy-max", type=float, default=13)
    p.add_argument("--out", required=True)

def run(a):
    import csv, xml.etree.ElementTree as ET
    import numpy as np
    from scipy import ndimage
    from osgeo import gdal, ogr
    from mapdig.manifest import Manifest
    from mapdig.renderlib import STYLE_XML, render_array, write_geotiff
    gdal.UseExceptions(); ogr.UseExceptions()
    m_ = Manifest("label-truth", {k: getattr(a, k) for k in ("zoom", "scale", "hide_faded", "diff_threshold", "merge_px",
                                                              "max_dx", "dy_min", "dy_max")},
                  inputs=[a.map, a.gt, a.classes])
    ds = gdal.Open(a.map); g = ds.GetGeoTransform(); W, H = ds.RasterXSize, ds.RasterYSize
    bb = (g[0], g[3] + H * g[5], g[0] + W * g[1], g[3])
    base = np.stack([ds.GetRasterBand(k + 1).ReadAsArray() for k in range(3)], -1).astype(np.int16)
    files = {r["file"] for r in csv.DictReader(open(a.classes))}
    root = ET.fromstring(open(STYLE_XML).read())
    if a.hide_faded:   # as in groundtruth
        for ms in root.iter("MarkersSymbolizer"):
            if ms.get("file") in files and ms.get("opacity") and float(ms.get("opacity")) < 1:
                ms.set("opacity", "0")
    same = render_array(bb, a.zoom, a.scale, xml=ET.tostring(root, encoding="unicode"))[..., :3]
    n_diff = int((np.abs(same.astype(np.int16) - base).max(-1) > 0).sum())
    if n_diff:
        raise SystemExit(f"re-render differs from {a.map} in {n_diff} px: settings don't match")
    feat = set()
    for ru in root.iter("Rule"):
        ms = ru.find("MarkersSymbolizer")
        if ms is not None and ms.get("file") in files:
            feat |= set(re.findall(r"\[feature\] = '([a-z_]+)'", ru.findtext("Filter") or ""))
    n_ts = 0
    for ru in root.iter("Rule"):
        if set(re.findall(r"\[feature\] = '([a-z_]+)'", ru.findtext("Filter") or "")) & feat:
            for ts in ru.findall("TextSymbolizer"):
                ts.set("opacity", "0"); ts.set("halo-opacity", "0"); n_ts += 1
    nol = render_array(bb, a.zoom, a.scale, xml=ET.tostring(root, encoding="unicode"))[..., :3]
    write_geotiff(nol, bb, os.path.join(os.path.dirname(a.out), "nolabels.tif"), {"nolabels": "class-feature text hidden"})
    diff = np.abs(nol.astype(np.int16) - base).max(-1) > a.diff_threshold
    lab, nb = ndimage.label(ndimage.binary_dilation(diff, iterations=a.merge_px))
    blobs = []
    for i, s in enumerate(ndimage.find_objects(lab)):
        yy, xx = np.nonzero(diff[s] & (lab[s] == i + 1))
        if not len(xx):
            continue
        x0, y0 = s[1].start + xx.min(), s[0].start + yy.min()
        blobs.append({"box": [int(x0), int(y0), int(s[1].start + xx.max() + 1), int(s[0].start + yy.max() + 1)], "n_px": int(len(xx))})

    gds = ogr.Open(a.gt); lyr = gds.GetLayer("gt")
    pts = [{"fid": f.GetFID(), "label": f.GetField("label"), "px_x": f.GetField("px_x"), "px_y": f.GetField("px_y")} for f in lyr]
    # each blob -> the closest icon whose label slot it fills; each icon gets at most one blob
    cand = []
    for j, b in enumerate(blobs):
        cx, top = (b["box"][0] + b["box"][2]) / 2, b["box"][1]
        for i, p in enumerate(pts):
            dx, dy = cx - p["px_x"], top - p["px_y"]
            if abs(dx) <= a.max_dx and a.dy_min <= dy <= a.dy_max:
                cand.append((abs(dx) + abs(dy - 7) / 4, i, j))
    used_p, used_b = set(), set()
    for _, i, j in sorted(cand):
        if i not in used_p and j not in used_b:
            used_p.add(i); used_b.add(j); pts[i]["text_box"] = blobs[j]["box"]; pts[i]["text_px"] = blobs[j]["n_px"]
    for p in pts:
        p["has_label"] = "text_box" in p
    out = {"map": a.map, "text_symbolizers_hidden": n_ts, "changed_px": int(diff.sum()), "blobs": len(blobs),
           "points": pts, "unassigned_blobs": [b for j, b in enumerate(blobs) if j not in used_b]}
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1)
    by = {}
    for p in pts:
        by.setdefault(p["label"], [0, 0])[p["has_label"]] += 1
    m_.extra.update(labelled=sum(p["has_label"] for p in pts), icons=len(pts), blobs=len(blobs),
                    unassigned_blobs=len(out["unassigned_blobs"]))
    m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out), "nolabels.tif"])
    print(f"{n_ts} text symbolizers hidden; {len(blobs)} text blobs; {m_.extra['labelled']} of {len(pts)} icons labelled; "
          f"{len(out['unassigned_blobs'])} blobs unassigned")
    for k, (no, yes) in sorted(by.items(), key=lambda kv: -kv[1][1]):
        print(f"  {k:<30} labelled {yes:4d} of {yes + no:4d}")

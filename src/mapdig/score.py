"""Shared scoring for the block experiments: truth per split, one-to-one matching, P/R/F1.

Truth comes from label-truth's labels.json (every ground-truth icon, map px, class label);
an icon belongs to the block whose window holds its centre. Matching: detections in
descending confidence, each takes the nearest unmatched true icon of the same class within
--match-px (7 px); everything in map px.
"""
import json, math

def truth_by_block(labels_json, split_json, split):
    pts = json.load(open(labels_json))["points"]
    blocks = [b for b in json.load(open(split_json))["blocks"] if b["split"] == split]
    out = {b["id"]: [] for b in blocks}
    for p in pts:
        for b in blocks:
            x0, y0, x1, y1 = b["window"]
            if x0 <= p["px_x"] < x1 and y0 <= p["px_y"] < y1:
                out[b["id"]].append(p); break
    return out

def match(dets, truth, match_px=7.0, key="conf"):
    """dets: dicts with x, y, cls (and key); truth: dicts with px_x, px_y, label.
    Returns (tp, fp, fn, pairs) with pairs = [(det, truth_point, dist)]."""
    d = sorted(dets, key=lambda x: -(x.get(key) or 0)); used = set(); pairs = []
    for x in d:
        best, bd = None, 1e9
        for i, g in enumerate(truth):
            if i in used or g["label"] != x["cls"]:
                continue
            dd = math.hypot(g["px_x"] - x["x"], g["px_y"] - x["y"])
            if dd <= match_px and dd < bd:
                best, bd = i, dd
        if best is not None:
            used.add(best); pairs.append((x, truth[best], bd))
    tp = len(pairs)
    return tp, len(d) - tp, len(truth) - tp, pairs

def prf(tp, fp, fn):
    p = tp / max(tp + fp, 1); r = tp / max(tp + fn, 1)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4),
            "f1": round(2 * p * r / max(p + r, 1e-9), 4)}

def score_blocks(det_blocks, truth, filt=lambda x: True, match_px=7.0, key="conf"):
    """det_blocks: [{"id", "det": [...]}]; truth: {block id: [points]}. Totals over blocks."""
    T = [0, 0, 0]
    for b in det_blocks:
        tp, fp, fn, _ = match([x for x in b["det"] if filt(x)], truth[b["id"]], match_px, key)
        T[0] += tp; T[1] += fp; T[2] += fn
    return prf(*T)

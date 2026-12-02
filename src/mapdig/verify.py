"""Jev as judge: the adaptive class decision on candidate points (ideas 1 and 2, docs/research/notes.md).

Helpers:
  legend_options(symbols, classes, k)  legend rows as Choice options, and row -> class
  candidate_crop(img, x, y, w, h)       the crop Jev judges: the candidate box + margin, enlarged, padded
  decide(jev, crop, opts, row_class)    Choice "which legend symbol is at the centre?" (+ "none of these");
                                        asked again (up to 5) when the top probability is under 0.95
Stage `jev-verify` (idea 1): YOLO proposes candidates (down to --min-conf) on block images, Jev
decides each; the summary scores several keep rules against the ground truth.
"""
import collections, io, json, os

LAND = (242, 239, 233)

def png(im):
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()

def pad(im, side_min=280):
    from PIL import Image
    side = max(side_min, im.width, im.height)
    c = Image.new("RGB", (side, side), LAND); c.paste(im, ((side - im.width) // 2, (side - im.height) // 2)); return c

def legend_options(symbols, classes, k=8):
    import csv
    from PIL import Image
    row_class = {r["label"].strip().lower(): r.get("class_label") or r["label"] for r in csv.DictReader(open(classes))}
    sym = json.load(open(symbols)); sdir = os.path.dirname(symbols)
    opts, rc = [], {}
    for e in sym["entries"]:
        if not e["crop"]:
            continue
        icon = Image.open(os.path.join(sdir, e["crop"])).convert("RGB")
        opts.append((e["label"], png(pad(icon.resize((icon.width * k, icon.height * k), Image.LANCZOS)))))
        rc[e["label"]] = row_class.get(e["label"].strip().lower(), e["label"])
    return opts, rc

def candidate_crop(img, x, y, w, h, margin=3, k=8):
    """img: HxWx3 uint8 array; (x, y, w, h): box centre and size in that image's px."""
    import numpy as np
    from PIL import Image
    H, W = img.shape[:2]
    x0, y0 = int(np.floor(x - w / 2)) - margin, int(np.floor(y - h / 2)) - margin
    x1, y1 = int(np.ceil(x + w / 2)) + margin, int(np.ceil(y + h / 2)) + margin
    arr = np.full((y1 - y0, x1 - x0, 3), LAND, np.uint8)
    u0, v0, u1, v1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if u1 > u0 and v1 > v0:
        arr[v0 - y0:v1 - y0, u0 - x0:u1 - x0] = img[v0:v1, u0:u1]
    im = Image.fromarray(arr)
    return png(pad(im.resize((im.width * k, im.height * k), Image.LANCZOS)))

def decide(jev, crop, opts, row_class, threshold=0.95):
    """Adaptive Choice (Change 7). Returns (class or 'none', answers, calls)."""
    ans = []
    def ask(k):
        e = jev.which_symbol(crop, opts, repeat=k)
        w = e["response"]["answers"]["which"]; probs = w.get("probabilities") or {}
        pbc = collections.defaultdict(float)
        for lab, p in probs.items():
            pbc[row_class.get(lab, "none")] += p
        ans.append({"cls": row_class.get(w["choice"], "none"), "top": max(probs.values()) if probs else None,
                    "p": dict(pbc), "tokens": e["usage"].get("input_tokens") or 0})
    def vote(xs):
        cnt = collections.Counter(x["cls"] for x in xs); ps = collections.defaultdict(float)
        for x in xs:
            for c, p in x["p"].items():
                ps[c] += p
        best = max(cnt, key=lambda c: (cnt[c], ps.get(c, 0.0))); return best, cnt[best]
    ask(0)
    if ans[0]["top"] is not None and ans[0]["top"] >= threshold:
        return ans[0]["cls"], ans, 1
    ask(1); ask(2)
    c3, k3 = vote(ans)
    if k3 >= 2:
        return c3, ans, 3
    ask(3); ask(4)
    return vote(ans)[0], ans, 5

def add_args(p):
    p.add_argument("--detections", required=True, help="detect-yolo JSON")
    p.add_argument("--images", required=True, help="block-images folder the detections came from")
    p.add_argument("--symbols", required=True)
    p.add_argument("--classes", required=True)
    p.add_argument("--labels", required=True, help="label-truth labels.json (all true icons), for scoring")
    p.add_argument("--split-json", required=True)
    p.add_argument("--min-conf", type=float, default=0.001)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--repeat", type=int, default=0)
    p.add_argument("--cache", default="cache/api")
    p.add_argument("--api-mode", default="online", choices=["online", "offline", "refresh"])
    p.add_argument("--out", required=True)

RULES = {   # keep rule -> (filter, class) on a candidate with Jev's decision `jev`
    "yolo@0.25": lambda d: (d["conf"] >= 0.25, d["cls"]),
    "agree": lambda d: (d["jev"] == d["cls"], d["cls"]),
    "relabel": lambda d: (d["jev"] != "none", d["jev"]),
    "yolo0.25+agree": lambda d: (d["conf"] >= 0.25 or d["jev"] == d["cls"], d["cls"]),
}

def score_rules(blocks, truth):
    from mapdig.score import match, prf
    out = {}
    for name, rule in RULES.items():
        T = [0, 0, 0]
        for b in blocks:
            dets = []
            for d in b["det"]:
                keep, cls = rule(d)
                if keep:
                    dets.append({**d, "cls": cls})
            tp, fp, fn, _ = match(dets, truth[b["id"]]); T[0] += tp; T[1] += fp; T[2] += fn
        out[name] = prf(*T)
    return out

def run(a):
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np
    from PIL import Image
    from mapdig.apicache import ApiCache
    from mapdig.jev import Jev, PRICE_IN
    from mapdig.manifest import Manifest
    from mapdig.score import truth_by_block
    D = json.load(open(a.detections)); meta = {b["id"]: b for b in json.load(open(os.path.join(a.images, "meta.json")))["blocks"]}
    m_ = Manifest("jev-verify", {"split": D["split"], "condition": D["condition"], "min_conf": a.min_conf, "repeat": a.repeat},
                  inputs=[a.detections, os.path.join(a.images, "meta.json"), a.symbols, a.classes])
    opts, rc = legend_options(a.symbols, a.classes)
    jobs = []
    for b in D["blocks"]:
        img = np.asarray(Image.open(os.path.join(a.images, meta[b["id"]]["file"])).convert("RGB"))
        b["det"] = [d for d in b["det"] if d["conf"] >= a.min_conf]
        for d in b["det"]:
            jobs.append((d, candidate_crop(img, d["ix"], d["iy"], d["w"], d["h"])))
    cache = ApiCache(a.cache, a.api_mode); jev = Jev(cache, repeat=a.repeat)
    def one(job):
        d, crop = job
        cls, ans, n = decide(jev, crop, opts, rc)
        d["jev"], d["jev_calls"] = cls, n
        d["jev_answers"] = [{"cls": x["cls"], "top": x["top"]} for x in ans]
        return sum(x["tokens"] for x in ans)
    with ThreadPoolExecutor(a.workers) as ex:
        tokens = sum(ex.map(one, jobs))
    truth = truth_by_block(a.labels, a.split_json, D["split"])
    summ = {"candidates": len(jobs), "calls": sum(d["jev_calls"] for d, _ in jobs), "usd": round(tokens * PRICE_IN, 4),
            "api_new_calls": cache.calls, "rules": score_rules(D["blocks"], truth)}
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump({"split": D["split"], "condition": D["condition"], "summary": summ, "blocks": D["blocks"]}, open(a.out, "w"), indent=1)
    m_.extra.update(summary=summ); m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out)])
    print(json.dumps(summ))

"""Stage `detect-yolo`: run a trained YOLO model on every block of one split.

Each block is read with --context px of surrounding map (so icons cut by the block border are
seen whole) and run whole at --scale x its size (imgsz rounded up to 32; training used 640 px
patches at imgsz 1280, i.e. 2x). Only detections centred inside the block are kept.
Writes --out (JSON): per block its window and detections in map px (centre, size, class, conf).
"""
import json, math, os

def add_args(p):
    p.add_argument("--model", required=True, help="weights, e.g. .../models/stamped/weights/best.pt")
    p.add_argument("--map", required=True)
    p.add_argument("--split-json", required=True)
    p.add_argument("--split", required=True, choices=["train", "val", "test"])
    p.add_argument("--context", type=int, default=32)
    p.add_argument("--scale", type=float, default=2.0)
    p.add_argument("--conf", type=float, default=0.05, help="keep detections down to this confidence")
    p.add_argument("--iou", type=float, default=0.5, help="NMS IoU")
    p.add_argument("--out", required=True)

def run(a):
    import numpy as np, rasterio
    from rasterio.windows import Window
    from ultralytics import YOLO
    from mapdig.apicache import sha256_bytes
    from mapdig.manifest import Manifest
    m_ = Manifest("detect-yolo", {k: getattr(a, k) for k in ("split", "context", "scale", "conf", "iou")},
                  inputs=[a.model, a.map, a.split_json])
    model = YOLO(a.model)
    src = rasterio.open(a.map)
    blocks = [b for b in json.load(open(a.split_json))["blocks"] if b["split"] == a.split]
    out = []
    for b in blocks:
        x0, y0, x1, y1 = b["window"]
        e0, f0 = max(0, x0 - a.context), max(0, y0 - a.context)
        e1, f1 = min(src.width, x1 + a.context), min(src.height, y1 + a.context)
        rgb = np.moveaxis(src.read((1, 2, 3), window=Window(e0, f0, e1 - e0, f1 - f0)), 0, -1)
        sz = math.ceil(a.scale * max(e1 - e0, f1 - f0) / 32) * 32
        r = model.predict(np.ascontiguousarray(rgb[..., ::-1]), imgsz=sz, conf=a.conf, iou=a.iou, max_det=1000,
                          verbose=False)[0]   # numpy input is BGR for Ultralytics
        det = []
        for (u0, v0, u1, v1), c, p in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist()):
            cx, cy = e0 + (u0 + u1) / 2, f0 + (v0 + v1) / 2
            if x0 <= cx < x1 and y0 <= cy < y1:
                det.append({"x": round(cx, 2), "y": round(cy, 2), "w": round(u1 - u0, 2), "h": round(v1 - v0, 2),
                            "cls": r.names[int(c)], "conf": round(float(p), 4)})
        out.append({"id": b["id"], "window": b["window"], "image": [e0, f0, e1, f1], "imgsz": sz,
                    "secs": round(sum(r.speed.values()) / 1000, 3), "det": det})
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump({"split": a.split, "model": a.model, "blocks": out}, open(a.out, "w"), indent=1)
    m_.extra.update(blocks=len(out), detections=sum(len(b["det"]) for b in out),
                    model_sha256=sha256_bytes(open(a.model, "rb").read()))
    m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out)])
    print(f"{a.split}: {len(out)} blocks, {m_.extra['detections']} detections >= {a.conf}")

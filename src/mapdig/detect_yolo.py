"""Stage `detect-yolo`: run a trained YOLO model on the block images of one split and condition.

Input: a `block-images` folder (block PNGs with --context px of surrounding map, clean or
degraded, and meta.json with each image's affine). Each image is run whole at --scale x its size
(imgsz rounded up to 32; training used 640 px patches at imgsz 1280, i.e. 2x). Detections are
mapped back to map px; only those centred inside their block are kept.
Writes --out (JSON): per block its window and detections in map px (centre, size, class, conf).
"""
import json, math, os

def add_args(p):
    p.add_argument("--model", required=True, help="weights, e.g. .../models/stamped/weights/best.pt")
    p.add_argument("--images", required=True, help="block-images folder (meta.json + PNGs)")
    p.add_argument("--scale", type=float, default=2.0)
    p.add_argument("--conf", type=float, default=0.001, help="keep detections down to this confidence")
    p.add_argument("--iou", type=float, default=0.5, help="NMS IoU")
    p.add_argument("--out", required=True)

def run(a):
    import numpy as np
    from PIL import Image
    from ultralytics import YOLO
    from mapdig.apicache import sha256_bytes
    from mapdig.blocks import to_map
    from mapdig.manifest import Manifest
    meta = json.load(open(os.path.join(a.images, "meta.json")))
    m_ = Manifest("detect-yolo", {"split": meta["split"], "condition": meta["condition"], "scale": a.scale,
                                  "conf": a.conf, "iou": a.iou},
                  inputs=[a.model, os.path.join(a.images, "meta.json")])
    model = YOLO(a.model)
    out = []
    for b in meta["blocks"]:
        x0, y0, x1, y1 = b["window"]
        rgb = np.asarray(Image.open(os.path.join(a.images, b["file"])).convert("RGB"))
        sz = math.ceil(a.scale * max(rgb.shape[:2]) / 32) * 32
        r = model.predict(np.ascontiguousarray(rgb[..., ::-1]), imgsz=sz, conf=a.conf, iou=a.iou, max_det=1000,
                          verbose=False)[0]   # numpy input is BGR for Ultralytics
        det = []
        for (u0, v0, u1, v1), c, p in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist()):
            cx, cy = to_map(b["A"], (u0 + u1) / 2, (v0 + v1) / 2)
            if x0 <= cx < x1 and y0 <= cy < y1:
                det.append({"x": round(cx, 2), "y": round(cy, 2), "w": round(u1 - u0, 2), "h": round(v1 - v0, 2),
                            "ix": round((u0 + u1) / 2, 2), "iy": round((v0 + v1) / 2, 2),
                            "cls": r.names[int(c)], "conf": round(float(p), 4)})
        out.append({"id": b["id"], "window": b["window"], "imgsz": sz,
                    "secs": round(sum(r.speed.values()) / 1000, 3), "det": det})
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump({"split": meta["split"], "condition": meta["condition"], "images": a.images, "model": a.model,
               "blocks": out}, open(a.out, "w"), indent=1)
    m_.extra.update(blocks=len(out), detections=sum(len(b["det"]) for b in out),
                    model_sha256=sha256_bytes(open(a.model, "rb").read()))
    m_.write(os.path.splitext(a.out)[0] + "_manifest.json", outputs=[os.path.basename(a.out)])
    print(f"{meta['split']} {meta['condition']}: {len(out)} blocks, {m_.extra['detections']} detections >= {a.conf}")

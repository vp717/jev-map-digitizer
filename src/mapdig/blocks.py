"""Stage `block-images`: the val/test blocks as images, clean or with one synthetic print-and-scan effect.

Each block is cut with --context px of surrounding map. --condition is `clean` or
`<effect>_<level>` with level 1-3 (docs/yolo-pipeline.md, test 2): blur, noise, jpeg, colour
(fade toward paper white plus a colour cast), geometry (slight rotation and scale about the image
centre), paper (low-frequency paper texture), stains (brownish blotches), creases (fold lines).
Seeded per block and condition, so every method sees identical images.
Writes --outdir/<block>.png and --outdir/meta.json: per block its window (map px), the affine A
(2x3, map px -> image px) and the file. Scorers map image px back to map px with A's inverse.
"""
import json, os

EFFECTS = ["blur", "noise", "jpeg", "colour", "geometry", "paper", "stains", "creases"]
LEVELS = {   # strength per level 1, 2, 3
    "blur": [0.6, 1.0, 1.5],            # Gaussian sigma, px
    "noise": [4, 8, 14],                # Gaussian sensor noise sigma, grey levels
    "jpeg": [50, 30, 15],               # JPEG quality
    "colour": [0.12, 0.25, 0.4],        # fade toward paper white; cast scales with it
    "geometry": [(0.5, 1.02), (1.5, 1.05), (3.0, 1.10)],   # rotation degrees, scale
    "paper": [0.04, 0.08, 0.14],        # texture amplitude (fraction of brightness)
    "stains": [2, 4, 7],                # number of blotches
    "creases": [1, 2, 4],               # number of fold lines
}
PAPER = (246, 243, 236)

def add_args(p):
    p.add_argument("--map", required=True)
    p.add_argument("--split-json", required=True)
    p.add_argument("--split", required=True, choices=["train", "val", "test"])
    p.add_argument("--condition", default="clean", help="clean or <effect>_<level>, e.g. blur_2")
    p.add_argument("--context", type=int, default=32)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--outdir", required=True)

def degrade(rgb, effect, level, rng):
    """Returns (image, A3x3 for the image's own coordinates: input px -> output px)."""
    import cv2, numpy as np
    h, w = rgb.shape[:2]
    eye = np.eye(3)
    s = LEVELS[effect][level - 1]
    img = rgb.astype(np.float32)
    if effect == "blur":
        img = cv2.GaussianBlur(img, (0, 0), s)
    elif effect == "noise":
        img = img + rng.normal(0, s, img.shape)
    elif effect == "jpeg":
        ok, enc = cv2.imencode(".jpg", np.ascontiguousarray(rgb[..., ::-1]), [cv2.IMWRITE_JPEG_QUALITY, s])
        img = cv2.imdecode(enc, cv2.IMREAD_COLOR)[..., ::-1].astype(np.float32)
    elif effect == "colour":
        cast = 1 + rng.uniform(-0.6, 0.6, 3) * s * 0.25
        img = (img * (1 - s) + np.array(PAPER, np.float32) * s) * cast
    elif effect == "geometry":
        deg, sc = s
        deg *= rng.choice([-1, 1])
        M = cv2.getRotationMatrix2D((w / 2, h / 2), deg, sc)
        img = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=PAPER)
        eye = np.vstack([M, [0, 0, 1]])
    elif effect == "paper":
        low = cv2.resize(rng.normal(0, 1, (max(2, h // 40), max(2, w // 40))).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
        fine = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 0.8)
        tex = 1 + s * (0.7 * low / (np.abs(low).max() + 1e-6) + 0.3 * fine / (np.abs(fine).max() + 1e-6))
        img = img * tex[..., None]
    elif effect == "stains":
        yy, xx = np.mgrid[0:h, 0:w]
        for _ in range(s):
            cx, cy = rng.uniform(0, w), rng.uniform(0, h)
            rx, ry = rng.uniform(20, 90), rng.uniform(20, 90)
            d = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
            a = rng.uniform(0.2, 0.45) * np.clip(1.2 - d, 0, 1) ** 0.6
            ring = np.exp(-((np.sqrt(d) - 1) ** 2) / 0.004) * 0.25   # darker tide-mark edge
            tint = np.array([0.80, 0.68, 0.50], np.float32)
            img = img * (1 - (a + ring)[..., None] * (1 - tint))
    elif effect == "creases":
        for _ in range(s):
            ang = rng.uniform(0, np.pi); px, py = rng.uniform(0, w), rng.uniform(0, h)
            nx, ny = -np.sin(ang), np.cos(ang)
            yy, xx = np.mgrid[0:h, 0:w]
            dist = (xx - px) * nx + (yy - py) * ny
            shade = -28 * np.exp(-(dist / 1.2) ** 2) + 14 * np.exp(-((dist - 3) / 2.5) ** 2)
            img = img + shade[..., None]
    else:
        raise SystemExit(f"unknown effect {effect}")
    return np.clip(img, 0, 255).round().astype(np.uint8), eye

def run(a):
    import numpy as np, rasterio
    from PIL import Image
    from rasterio.windows import Window
    from mapdig.manifest import Manifest
    m_ = Manifest("block-images", {k: getattr(a, k) for k in ("split", "condition", "context", "seed")},
                  inputs=[a.map, a.split_json])
    os.makedirs(a.outdir, exist_ok=True)
    if a.condition != "clean":
        effect, level = a.condition.rsplit("_", 1); level = int(level)
        if effect not in EFFECTS or level not in (1, 2, 3):
            raise SystemExit(f"bad condition {a.condition}")
    src = rasterio.open(a.map)
    blocks = [b for b in json.load(open(a.split_json))["blocks"] if b["split"] == a.split]
    meta = []
    for bi, b in enumerate(blocks):
        x0, y0, x1, y1 = b["window"]
        e0, f0 = max(0, x0 - a.context), max(0, y0 - a.context)
        e1, f1 = min(src.width, x1 + a.context), min(src.height, y1 + a.context)
        rgb = np.moveaxis(src.read((1, 2, 3), window=Window(e0, f0, e1 - e0, f1 - f0)), 0, -1)
        A = np.array([[1, 0, -e0], [0, 1, -f0], [0, 0, 1]], float)
        if a.condition != "clean":
            seed = [a.seed, bi, sorted(LEVELS).index(effect), level]
            rgb, M = degrade(rgb, effect, level, np.random.default_rng(seed))
            A = M @ A
        Image.fromarray(rgb).save(os.path.join(a.outdir, f"{b['id']}.png"))
        meta.append({"id": b["id"], "window": b["window"], "file": f"{b['id']}.png", "size": [int(e1 - e0), int(f1 - f0)],
                     "A": [[round(v, 6) for v in r] for r in A[:2].tolist()]})
    json.dump({"split": a.split, "condition": a.condition, "blocks": meta}, open(os.path.join(a.outdir, "meta.json"), "w"), indent=1)
    m_.write(os.path.join(a.outdir, "manifest.json"), outputs=["meta.json"] + [m["file"] for m in meta])
    print(f"{a.split} {a.condition}: {len(meta)} block images")

def to_map(A, x, y):
    """image px -> map px for a 2x3 affine A (map px -> image px)."""
    import numpy as np
    M = np.vstack([np.array(A, float), [0, 0, 1]])
    u = np.linalg.solve(M, [x, y, 1.0])
    return float(u[0]), float(u[1])

def to_img(A, x, y):
    return (A[0][0] * x + A[0][1] * y + A[0][2], A[1][0] * x + A[1][1] * y + A[1][2])

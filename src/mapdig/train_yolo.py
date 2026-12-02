"""Stage `train-yolo`: train an Ultralytics YOLO detector on a dataset from `stamp` or `real-tiles`.

The dataset folder holds images/{train,val}, labels/{train,val} and classes.json. YOLO picks its
best epoch on the val split of that same folder: synthetic val for the legend-only model, real
val for the real-label model (docs/yolo-pipeline.md). Starting weights are COCO-pretrained
(`--weights`, pinned by sha256 in the manifest). Small icons (12-14 px): `--imgsz 1280` upscales
the 640 px patches 2x inside YOLO.
Writes into --outdir: data.yaml, weights/best.pt, results.csv and YOLO's plots, manifest.json.
"""
import json, os

def add_args(p):
    p.add_argument("--data-dir", required=True)
    p.add_argument("--weights", required=True, help="starting weights, e.g. data/weights/yolov8s.pt")
    p.add_argument("--imgsz", type=int, default=1280)
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--patience", type=int, default=20, help="stop after this many epochs without val improvement")
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--outdir", required=True)

def run(a):
    import shutil
    from ultralytics import YOLO
    # WSL2 limits CUDA pinned (page-locked) host memory: the loaders' pin-memory thread failed with
    # "CUDA error: out of memory" twice. Ultralytics 8.4 has no switch for it, so the detect trainer
    # and validator get a build_dataloader that never pins. Slightly slower transfers, no failures.
    import ultralytics.data.build as ub
    import ultralytics.models.yolo.detect.train as dtrain, ultralytics.models.yolo.detect.val as dval
    def _unpinned(*args, **kw):
        kw["pin_memory"] = False
        return ub.build_dataloader(*args, **kw)
    dtrain.build_dataloader = dval.build_dataloader = _unpinned
    from mapdig.apicache import sha256_bytes
    from mapdig.manifest import Manifest
    m_ = Manifest("train-yolo", {k: getattr(a, k) for k in ("imgsz", "epochs", "patience", "batch", "seed")},
                  inputs=[os.path.join(a.data_dir, "classes.json"), a.weights])
    os.makedirs(a.outdir, exist_ok=True)
    names = {int(k): v for k, v in json.load(open(os.path.join(a.data_dir, "classes.json")))["names"].items()}
    data_yaml = os.path.join(a.outdir, "data.yaml")
    with open(data_yaml, "w") as fh:   # JSON is valid YAML
        json.dump({"path": os.path.abspath(a.data_dir), "train": "images/train", "val": "images/val",
                   "names": names}, fh, indent=1)
    model = YOLO(a.weights)
    # no augmentation that changes what a symbol looks like (design: plain stamps, noise comes later);
    # mosaic/translate only move patches around.
    model.train(data=data_yaml, imgsz=a.imgsz, epochs=a.epochs, patience=a.patience, batch=a.batch,
                seed=a.seed, deterministic=True, workers=a.workers, project=os.path.abspath(a.outdir),
                name="run", exist_ok=True, plots=True, verbose=False,
                hsv_h=0.0, hsv_s=0.0, hsv_v=0.0, degrees=0.0, scale=0.0, shear=0.0, perspective=0.0,
                fliplr=0.0, flipud=0.0, mixup=0.0, copy_paste=0.0, erasing=0.0, auto_augment=None)
    run_dir = os.path.join(a.outdir, "run")
    os.makedirs(os.path.join(a.outdir, "weights"), exist_ok=True)
    shutil.copy(os.path.join(run_dir, "weights", "best.pt"), os.path.join(a.outdir, "weights", "best.pt"))
    shutil.copy(os.path.join(run_dir, "results.csv"), os.path.join(a.outdir, "results.csv"))
    m_.extra["weights_sha256"] = sha256_bytes(open(a.weights, "rb").read())
    m_.write(os.path.join(a.outdir, "manifest.json"), outputs=["weights/best.pt", "results.csv", "data.yaml"])
    print(f"trained -> {a.outdir}/weights/best.pt")

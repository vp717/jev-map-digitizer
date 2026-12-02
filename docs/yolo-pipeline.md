# Design: legend-stamped YOLO vs Jev, digital and printed-scanned

Agreed 2026-12-02 (grilling session). Background: [DIGMAPPER's synthetic point data](research/notes.md) (notes, 2026-12-02) and the overall [design](design.md).

## Question

Can a detector trained **only from the legend** (symbols stamped onto symbol-free map backgrounds) find point symbols as well as Jev, on the digital map and on a printed, damaged and scanned copy of it? How much does skipping real labels cost?

## Scope

- **Map:** OpenStreetMap, openstreetmap-carto v5.9.0, Freiburg centre, z17, scale 1. Rural area later.
- **Scans** are printed copies of these same OSM maps, damaged by hand. Other paper maps (topographic sheets, historical scans) are out of scope for now.
- **Faded "restricted access" variants are removed everywhere.** Every map used (training backgrounds, digital test tiles, noise tests, printed pages) is rendered with them hidden by the opacity-0 trick. The legend has **27 rows**: 26 classes plus the grey Picnic table (scored as Picnic site / table). This removes a confound rather than solving it.
- **Classes:** `config/osm_classes_z17_v2.csv` without the 4 faded rows.

## Data split

800 m blocks (Web Mercator) over Freiburg centre, seed 17: **train 60%, val 20%, test 20%**.

| Set | Legend-only YOLO | Real-label YOLO | Jev |
|---|---|---|---|
| Train | backgrounds for stamping | real tiles + render-diff labels | not used |
| Val | synthetic val (choices); real labels only for the oracle diagnostic | real val (choices) | not used (thresholds stay as in Changes 1–8) |
| Test (holdout) | final scores only | final scores only | final scores only |

Nothing is chosen from the test blocks. Printed pages and noise tests come from test blocks only.

## Methods

### 1. Legend-only YOLO (the method under test)

Follows DIGMAPPER (arXiv 2506.16006, §2.4), except that symbols are removed by the renderer instead of by masking annotations.

- **Symbols:** Opus 5.5 reads the 27-row legend sheet; crops are cut from its boxes (the existing `read-legend` stage). No perfect crops.
- **Backgrounds:** train-block renders with **only our classes' icons** hidden by the renderer. Other POI icons, shop dots and text stay, because they will be on the printed map too.
- **Stamping:** random positions, 20–40 stamps per patch, stamps never overlap each other (they may land on roads, text or other icons). No rotation, scaling, blur or colour augmentation in the first model.
- **Volume:** about 3,000 stamped instances per legend row (about 2,500–4,000 patches of 640 px).
- **Model:** YOLOv8s, 640 px tiles upscaled to 1280 inside YOLO (`imgsz 1280`) because icons are only 12–14 px, 100 epochs, seed 17. Native 640 is an ablation if time allows.
- **Validation (legend-only):** synthetic patches stamped onto **val-block** backgrounds with a different seed. Used to pick the best epoch (`best.pt`, early stopping) and the confidence cutoff, tuned for F1 under the scoring rule below.
- **Oracle diagnostic:** the same model with the cutoff tuned on the val blocks' **real** labels. Always reported beside the legend-only result and labelled as not legend-only. A big gap means the cutoff, not the detector, is the weakness.

### 2. Real-label YOLO (reference ceiling)

Same model and settings, trained on the real train-block tiles with render-diff labels and validated on real val labels. Shows what real labelling buys over stamping.

### 3. Jev

The best current setup: per-row two-stage search, then the adaptive class decision ("ask again when unsure"). Mean of 3 runs. Same tiles as YOLO.

### 4. Noise-trained YOLO

Method 1 retrained with the synthetic print-and-scan effects below as training augmentation.

## Tests

All on the test blocks, scored **one-to-one, same class, within 7 px** (strict and gentle as before for Jev's class decision).

1. **Digital:** methods 1, 2 and 3 (plus the oracle diagnostic).
2. **Synthetic stress test:** 8 effects at 3 strengths each, applied to test images only, fixed seed, identical images for every method: blur, sensor noise, JPEG compression, colour fade or shift, slight rotation and scale, paper texture, stains or blotches, creases. YOLO gets all 24 conditions; Jev only the medium strength of each (cost).
3. **Noise-trained YOLO:** method 4 on tests 1 and 2.
4. **Print, damage, scan:** below.

## Print, damage, scan

- **Pages:** each test block (7) on its own A4 page, **in colour**, enlarged to about 0.25 mm per map pixel (an icon about 3.5 mm). Block ID and four corner crosses printed in the margin.
- **Legend page:** one separate page with the 27-row legend at the same scale, assumed to be the legend for every map page. Its damage is a separate choice.
- **Damage:** one page left clean (print-and-scan baseline); the others each get one or two kinds of damage: creasing or folding, crumpling, a coffee or water stain, pen or highlighter marks, sun fading, a small tear. Which page got what is logged.
- **Scanning:** colour, 600 dpi, auto-enhance, sharpening and descreening off, PNG or TIFF.
- **Georeferencing:** each scan is registered to the georeferenced render by feature matching and warped onto the render grid with a smooth warp (folds, curls); corner crosses are a fallback. YOLO and Jev both run on the warped scan, so they see identical input and the ground truth applies unchanged. This is easier than real georeferencing (the reference is the same map); the paper says so.
- **On the scans:**
  - **Jev** uses crops that Opus reads from the scanned legend page.
  - **YOLO** runs as trained on the digital legend (main result).
  - **Variant:** YOLO retrained from crops Opus reads from the scanned legend page.

## Outputs and reporting

- Per test condition: precision, recall, F1, per-class table, median error in metres; Jev also cost and calls.
- Each new method and each test gets a run-log tab with exact before and after, as for Changes 1–8.
- Everything runs as Snakemake stages through the `mapdig` CLI, cached and seeded.

## Stages to build

1. `render` / `groundtruth` with faded variants hidden; 27-row legend sheet.
2. `split`: 800 m blocks (Web Mercator).
3. `clean-background`: renders with our class icons hidden.
4. `stamp`: synthetic train and val patches with YOLO labels.
5. `train`: YOLOv8 in the `ml` container (legend-only, real-label, noise-trained).
6. `detect-yolo`, `tune-cutoff` (synthetic and oracle), `evaluate` on test blocks.
7. `degrade`: the 8 × 3 synthetic effects.
8. `print-pages`: A4 PDFs with block ID, corner crosses, and the legend page.
9. `register-scan`: georeference scans onto the render grid.
10. Jev on test blocks, degraded tiles and scans.

## Settled after the design session

- **Block size:** 800 m in Web Mercator units (EPSG:3857, the render's own grid): 670 map px, about 535 m on the ground at 48°N. First set to 500 m (419 px), changed while building so a 640 px patch fits inside one block. 35 blocks: 21 train, 7 val, 7 test (7 printed pages). The user had no preference.
- **Legend page:** scanned both undamaged and damaged, as separate test conditions.
- **Jev's cost** over the test blocks and stress tests is estimated before running.

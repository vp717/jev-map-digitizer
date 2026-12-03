# Five Jev ideas for map digitization (December 2026)

Five ways to use Jev in its strengths: judging (yes/no, picking from options) rather than drawing boxes.
Each idea was piloted on the 7 val blocks, then run once on the 7 test blocks of the Freiburg z17 map
(openstreetmap-carto v5.9.0, 27 legend rows), clean and with synthetic print-and-scan damage
(stage `block-images`: blur, noise, JPEG, colour fade, geometry, paper, stains, creases; levels 1-3).
Scoring: one-to-one, same class, within 7 px (`src/mapdig/score.py`). Jev model jev-1.14.0.

| # | Idea | Stage | Report | Headline (test) | Cost |
|---|---|---|---|---|---|
| 1 | YOLO proposes, Jev verifies | `jev-verify` | [01](01-yolo-proposes-jev-verifies.md) | blur 2: F1 0.745 → 0.840; JPEG 3: 0.862 → 0.897; clean unchanged | $2.37 |
| 2 | Colour blobs + Jev, no training | `jev-blobs` | [02](02-colour-blobs-jev.md) | clean F1 0.876 (YOLO 0.990, Jev search ≈ 0.74) | $2.40 |
| 3 | Grid yes/no localisation | `jev-grid` | [03](03-grid-localisation.md) | clean F1 0.828 with a class check; the grid alone 0.52 | $2.80 |
| 4 | Labels as a Choice | `jev-labelbox` | [04](04-labels-as-choice.md) | right label box 37/54 (Box prompts: 0-2/43); F1 0.69 | $0.05 |
| 5 | Area fills | `jev-areas` | [05](05-area-fills.md) | nearest colour wins except under colour fade (0.47 vs 0.31) | $2.50 |

Total $10.12. Raw results: `out/osm_yolo/ideas/<idea>/<split>_<condition>_r0.json` (git-ignored; rebuild with Snakemake).

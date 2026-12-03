# Idea 5: area fills

**Question.** Can Jev name the legend fill of each area of the map (residential, forest, park ...),
and does it beat matching the nearest legend colour, especially on damaged images?

**Method** (stage `jev-areas`, `src/mapdig/areas.py`)
- 18 area classes: the carto fills covering ≥ 0.3% of the val+test blocks (residential, building,
  forest, industrial/railway, school grounds, sports centre, park, commercial, grass, allotments, water,
  parking, construction, pitch, orchard, scrub, plain land, cemetery).
- Truth: a pixel of the clean render whose colour is exactly a fill has that class (carto paints each
  with one colour); all other pixels are ignored. Warped with the image's affine for damaged images.
- Regions: median filter 5 px, flood-fill region growing (neighbour difference ≤ 2, or 3 for JPEG and
  noise), regions ≥ 400 px. About 190 per block.
- Methods per region: **nearest** legend colour (CIE Lab, from the region's median colour; none if
  ΔE > 30), **nearest_wb** (after scaling each channel so its 99th percentile is white), and **Jev**:
  Choice among the 18 swatches + "none", on a 96 px crop ×4 with the region outlined in magenta.

  ![region](img/areas_example_colour3.png)

- Score: share of truth pixels labelled correctly (pixel accuracy), and mean per-class accuracy.
  Pixels in regions under 400 px count as wrong, so even a perfect classifier scores about 0.86.

**Results** (pixel accuracy / mean class accuracy)

| Split / condition | Nearest colour | Nearest + white balance | **Jev** | Cost |
|---|---|---|---|---|
| val clean | 0.860 / 0.847 | 0.860 / 0.847 | 0.616 / 0.502 | $0.30 |
| val colour 3 | 0.296 / 0.244 | 0.187 / 0.272 | **0.437 / 0.338** | $0.29 |
| test clean | 0.860 / 0.826 | 0.860 / 0.826 | 0.571 / 0.475 | $0.29 |
| test colour 2 | 0.312 / 0.372 | 0.212 / 0.431 | **0.468 / 0.446** | $0.29 |
| test colour 3 | 0.198 / 0.164 | 0.137 / 0.254 | **0.328 / 0.369** | $0.28 |
| test stains 3 | 0.776 / 0.747 | 0.776 / 0.746 | 0.515 / 0.433 | $0.30 |
| test paper 3 | 0.861 / 0.832 | 0.861 / 0.832 | 0.568 / 0.476 | $0.30 |
| test JPEG 3 | 0.596 / 0.487 | 0.597 / 0.483 | 0.437 / 0.308 | $0.20 |
| test blur 2 | 0.703 / 0.612 | 0.703 / 0.608 | 0.425 / 0.373 | $0.26 |

Per class on clean test (nearest → Jev): Jev is good where the colour is distinctive (pitch 0.90,
construction 0.93, building 0.76, school grounds 0.78) and poor among similar greens and greys
(forest 0.15, orchard 0.00, scrub 0.00, allotments 0.35, parking 0.12, sports centre 0.33).

**Findings**
- When colours are true to the legend, nearest colour is simply better (0.86 vs 0.57): Jev cannot tell
  close fills apart (several greens, several light greys).
- Under a colour fade/cast, nearest colour collapses (0.20-0.31) and Jev degrades less (0.33-0.47):
  it compares the area with its surroundings rather than with absolute colours. A simple white
  balance does not rescue nearest colour.
- Under stains, paper, JPEG and blur, nearest colour stays ahead.
- A hybrid (nearest colour, with Jev only when the image's colours are off) is the obvious next step.

**Limits.** One run; simple segmentation (14% of truth pixels sit in regions too small to classify);
the truth is defined by exact colours, so it covers fills only, not what carto draws on top of them.

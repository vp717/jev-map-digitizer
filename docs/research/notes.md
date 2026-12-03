# Research notes

A running lab notebook for the map-digitizer project: findings, numbers, surprises and open questions as they happen. The newest entries are at the top. Each entry points to the evidence: commit, output file, cache or log. Design decisions live in [../design.md](../design.md) and [../pipeline-spec.md](../pipeline-spec.md). This file records *what we observed*.

---

## 2026-12-02: YOLO comparison, stage 1: renders without faded icons, split, legend, stamping

- **Renders** (`config/experiments/osm_yolo.yaml`, classes v3 = 27 legend rows): 11 faded symbolizers of our class icons set to opacity 0 in every render. Freiburg centre now has **1,211** drawn class icons (1,388 with faded). `clean.tif` = the same render with every class icon hidden (YOLO backgrounds); opacity 0 keeps placement, so nothing else moves.
- **Blocks changed from 500 m to 800 m (Web Mercator, 670 px)** so a 640 px training patch fits inside one block and no background crosses splits. 35 blocks: 21 train, 7 val, 7 test (so 7 printed test pages). Icons: train 633, val 268, test 247 (63 in dropped edge slivers). **No test icons for Chalet, Museum, Taxi rank** (Chalet has 1 icon in the whole area), so they get no test score.
- **Legend:** Opus read all 27 rows, labels exact, crops pixel-identical to the true boxes ($0.025); palette read $0.044.
- **Stamping detail not in DIGMAPPER:** a legend crop is a rectangle of legend background. Pasting it as-is would put a beige square under every stamp, a shortcut YOLO could learn. Each crop becomes an RGBA sprite using legend information only: alpha = the pixel's share of its nearest Opus palette colour against the legend background; blends of two palette colours stay opaque. Holes in symbols (the medical crosses) come out transparent, as on the real map.
- **Opus label -> class** uses the label text and the classes CSV, not symbols.json's `gt_*` fields (those come from the true legend boxes).
- **Training:** COCO-pretrained YOLOv8s (Ultralytics 8.4.216, weights sha256 `1f47a78b...`), imgsz 1280, 100 epochs, patience 20, batch 8. Colour, flip, scale, rotation and mixup augmentation **off** (plain stamps; noise is a later step); mosaic and translate stay on.

---

## 2026-12-02: Legend-stamped YOLO comparison agreed; design in ../yolo-pipeline.md

- New comparison pipeline: YOLO trained only on Opus legend crops stamped onto renderer-cleaned train-block backgrounds (DIGMAPPER-style), against Jev and a real-label YOLO, on digital test blocks, synthetic print-and-scan damage, and printed, hand-damaged and scanned A4 pages. Full decisions in [../yolo-pipeline.md](../yolo-pipeline.md).
- **YOLO setting noted as requested:** YOLOv8s, 640 px tiles upscaled to **1280 inside YOLO** (`imgsz 1280`), 100 epochs, seed 17. Reason: icons are only 12–14 px at z17, near YOLO's smallest scale (stride 8) at native size. Native 640 is an ablation. This choice affects every YOLO number, so state it in the paper.
- **Faded "restricted access" variants are now removed everywhere** for this work (hidden in every render, dropped from the legend: 27 rows), not just excluded from scoring.
- Validation for the legend-only model is synthetic (val-block backgrounds); a real-val "oracle" cutoff is reported only as a diagnostic. Test blocks are the holdout.

---

## 2026-12-02: How DIGMAPPER made its synthetic point-symbol training data

Read from [arXiv 2506.16006v1](https://arxiv.org/html/2506.16006v1), §2.4, for the planned legend-stamped YOLO pipeline.

- **Backgrounds:** map content areas (found by their layout module), with *annotated* symbol regions masked out. So the masking used ground-truth annotations, not a detector. How masked areas were filled (inpainting, colour, white) is not stated. Removal of text and lines is not stated.
- **Symbols:** cropped from an official symbol standard by a GPT-based table reader, then "randomly overlaid" with random rotation, rescaling and blur. No placement or overlap rules; the authors note random placement ignores context such as nearby lines. Random numbers are placed beside bedding symbols.
- **Scale:** 1,000 × 1,000 px patches; "10,000 synthetic patches, ~3,000 per class" (these don't reconcile for 5 or 12 classes). Trained YOLOv8 on synthetic plus human labels from 100 USGS maps. Image size, epochs: not stated.
- **Effect:** overall F1 0.79 → 0.82 with synthetic data added. Rare classes gained most (lineation 0 → 0.13).
- **Map sources (checked 2026-12-02):** the paper never says how many maps are scanned and how many born-digital. Its input is "a scanned map" (Fig. 2), and it mentions scanning artifacts (§2.2.1). Its quality tiers group "digitally born and high-resolution scanned maps" together (§2.4.2), so the DARPA-USGS geologic maps look like a mix, but that is an inference. The base maps for stamping are those same annotated USGS maps, medium not stated. **The stamped symbols come from a digital standard** (FGDC geologic symbolization, ref [58]), not from the maps' own legends. Point results are best on "digital-born and high-resolution scanned maps".
- **Implication for us:** their masking needs annotations. On OSM our render-diff truth gives exact masks (close to a clean render); for scans it would need labels, so it is not a legend-only method there.

---

## 2026-11-20: Run-to-run noise of the whole search, with and without the colour mask

**Setup.**
- New `--repeat R` on `demo-tile` and `exp-vote` puts the run number in every Jev call's cache key; the requests are byte-identical.
- 3 runs each of the unmasked and unmix-masked search on the demo tile, then the adaptive class decision (`--lazy`: only the calls it needs). r0 replays the original runs.
- Stage `noise-summary`, output `out/osm_phase1_v2/noise/summary.json`. Faded icons excluded (87 true).
- 2991 new calls, $0.78.

| | r0 loop / adaptive F1 | r1 | r2 | mean loop F1 | mean adaptive F1 |
|---|---|---|---|---|---|
| no mask | 0.816 / 0.870 | 0.764 / 0.792 | 0.772 / 0.805 | 0.784 | 0.822 |
| unmix mask | 0.817 / 0.835 | 0.805 / 0.810 | 0.810 / 0.815 | **0.811** | 0.82 |

**Findings.**
- **The original unmasked run (r0) was its best of three.** The single-run Change 8 conclusion, that the mask is slightly worse, was noise. Over three runs **the mask is better in the search loop** (0.811 vs 0.784) and **ties after the class decision** (0.820 vs 0.822).
- **The mask makes the search far more stable.** Loop F1 range was 0.805–0.817 masked against 0.764–0.816 unmasked. Icons found only sometimes: masked 6 (Traffic signals 3), unmasked 10 (Traffic signals 9).
- **Box centres are stable:** median 0.53 px and 90th percentile about 1.15 px between runs, in both versions. The noise is in the yes/no answers (screening, loop continue/stop) and in the class decision, not in box placement.
- **Screening gave the same verdicts in every run.** Unmasked it missed Bust, Dance venue and Shelter; masked only Shelter.
- **Method note:** single-tile, single-run comparisons can swing loop F1 by about 0.05 and class-decision F1 by about 0.08. Compare means over at least 3 runs (or more tiles) before drawing conclusions.

---

## 2026-11-20: Faded symbols put on hold; Change 8 rescored without them

The user has put the faded "restricted access" variants on hold. Rescored from the stored results, with no new calls: the 4 faded Parking icons were removed from the tile's truth (87 left), and detections on them or from faded legend rows were ignored.

| | Loop F1 | F1 after adaptive Choice |
|---|---|---|
| no mask | 0.816 | **0.870** |
| core mask | 0.805 | 0.808 |
| unmix mask | 0.817 | 0.835 |

The ranking is unchanged. The faded icons weren't what held the mask back: all 4 were found with no mask and with the unmix mask. The gap comes from Memorial / Stolperstein and Traffic signals.

---

## 2026-11-20: Change 8: colour-mask the search images to each symbol's palette

**Idea (user).** Opus reads the minimal colour palette of each legend symbol. Before Jev searches for that symbol, every other pixel is whited out.

**Setup.**
- Stage `read-palette`: Opus 5.5, all 31 legend crops (×8, nearest-neighbour), $0.038. It returned one colour for 24 rows and two for 7 (white for the crosses and Traffic signals; light blue for Guest house and Chalet). Every true fill colour was in its palette; the largest miss was Traffic signals at #666666 against the true #545454, ΔE 7.4.
- `palette.mask_image`: keep pixels within ΔE 12 (CIE76) of a palette colour, paint the rest white. Applied per legend row in `demo-tile --mask-palette` to the screening tile, the search sub-tiles and the legend excerpt. The Choice crop stays unmasked.
- Two rules were needed:
  1. **Drop palette colours within tolerance of the paint colour.** Keeping white let the roads through, up to 80% of the tile kept. After the fix, the medical masks keep 0.26% of the tile and all of each icon.
  2. **Keep anti-aliased edges ("unmix").** Without this, thin-line symbols break up: only 32 of 101 Supermarket cart pixels survived. A pixel is also kept if it lies on the blend line between a palette colour and the local background (median of a 15 px window), with palette share ≥ 0.2, within 18 RGB units of that line, and within 2 px of a core pixel.
- My first free check (`palette-check`) missed problem 2. It compared masked icons against a *masked* legend, so both lost the same pixels. Measure against the unmasked legend instead.
- Same tile, same Choice and adaptive class decision as Change 7. Cost about $0.59 for both masked runs together.

| Search images | Loop found / wrong | Loop P / R / F1 | F1 after adaptive Choice |
|---|---|---|---|
| no mask (Change 7) | 77 / 19 | 0.802 / 0.846 / **0.824** | 0.876 |
| core-colour mask | 70 / 12 | 0.854 / 0.769 / **0.809** | 0.81 |
| unmix mask | 73 / 14 | 0.839 / 0.802 / **0.82** | 0.843 |

**Findings.**
- **Screening improves.** Classes on the tile that were missed: no mask had Bust, Shelter and Dance venue; unmix had only Shelter. Bust and Dance were found unforced. (Screening's per-row `n_true` counts the whole class, so the faded rows look "missed" but have no icons on the tile.)
- **Fewer wrong claims in the loop: 19 → 14.** Statue 5 → 1, Pharmacy 2 → 0.
- **Losses in dense classes:** Memorial / Stolperstein 20 → 17, Traffic signals 11 → 7. The cause hasn't been examined yet.
- **Net effect is a tie in the loop** (0.824 vs 0.820) and slightly worse after the class decision (0.876 vs 0.843). Both differences are within single-tile noise.
- **Same-colour symbols of other classes survive the mask.** On the Supermarket mask, purple shop dots and the purple bag icon remain. This is the same kind of look-alike problem as Fitness/Dance.
- The faded "restricted access" palettes are pale and close to the land colours: faded Drinking water keeps only about 25% of each icon. That's untested here because there are no faded icons on the tile.

**Next.** Look at why the Memorial and Traffic-signal losses happen. Try the mask for screening only, which is where it clearly helps, and keep unmasked images for the loop.

---

## 2026-11-20: Change 7: ask the Choice again when Jev is unsure

Stage `exp-vote`, output `out/osm_phase1_v2/exp_vote/`. It uses the 96 Change 5 demo-tile detections, with identical crops and 31 options. Each detection gets up to 5 byte-identical Choice calls; call 1 is Change 5's own stored answer. 376 new calls, about $0.13.

**Adaptive rule:** keep call 1 if its top probability is at least 0.95. Otherwise vote over 3 calls, and over 5 if no class gets 2 of the 3. Ties are broken by summed probability.

| Class decision | Calls | Strict TP | Strict P / R / F1 | Gentle F1 |
|---|---|---|---|---|
| 1 call (Change 5) | 96 | 69 | 0.945 / 0.758 / **0.841** | 0.846 |
| ask again when unsure | 156 | 74 | 0.949 / 0.813 / **0.876** | 0.859 |
| 3-call vote on all | 288 | 73 | 0.948 / 0.802 / **0.869** | 0.859 |
| 5-call vote on all | 480 | 75 | 0.949 / 0.824 / **0.882** | 0.865 |

- 29 of 96 first answers were below 0.95; one needed 5 calls.
- **The adaptive rule recovered 5 correct detections for 60 extra calls (+63%).** The 5-call vote on everything recovered 6, for 384 extra calls. The recovered detections were Doctors answered Pharmacy or none, a Pharmacy answered Hospital, and a Museum and an Artwork answered none.
- **Repeating never removed a wrong claim.** The 4 wrong claims the strict rule keeps (Memorial, Hotel, Christian place of worship, Charging station) are answered as their claimed class on 4–5 of 5 calls. They are confidently wrong, so they need a different fix (crop, re-centring, or a check of the ground truth).
- The 3-call vote overruled a confident correct Hotel with two "none" answers. Keeping confident answers avoids this.
- **Adopt the adaptive rule as the default class decision.** Strict F1 0.841 → 0.876, best so far.

---

## 2026-11-20: Do Jev's wrong Choice answers look less confident?

Read from cached responses only (offline, no new calls). Top-option probability per answer, 31-row Choice, medical icons:

| | right: median top-prob | wrong: median (IQR) | wrong with top-prob < 0.6 |
|---|---|---|---|
| names, first answers (92 right / 27 wrong) | 1.00 | 0.81 (0.66–1.00) | 19% |
| codes, first answers (101 / 18) | 1.00 | 0.88 (0.62–0.98) | 22% |
| names, 30x repeats (232 / 68) | 0.99 | 0.81 (0.65–0.99) | 15% |
| codes, 30x repeats (229 / 71) | 1.00 | 0.75 (0.65–1.00) | 17% |

- Right answers are almost always about 1.00 confident. Wrong answers are less confident **on average**, but about a quarter of them are still at about 1.00, so they are confidently wrong.
- The best single cutoff (top-prob 0.95) labels 88% (names) and 91% (codes) of answers correctly as right or wrong, against 77% and 85% from trusting every answer.
- Correction to the flakiness entry: the per-call confidence does carry signal. A low top-prob is a useful trigger to ask again. It just can't catch the confidently wrong answers, which voting still handles.

---

## 2026-11-20: Jev is non-deterministic: identical calls give different answers

**Setup.**
- Stage `exp-repeat`, output `out/osm_phase1_v2/exp_repeat/`. 580 new calls, $0.20.
- The 10 most uncertain medical icons from the Change 6 119-icon test (lowest P on the true class in either mode); all 10 are Doctor / clinic.
- Each asked the same 31-row Choice **30 times, byte-identical**, under both names and codes. The repeat number lives only in the cache key.

**Results.**
- **Every icon gets several different answers.** 4–15 distinct responses per 30 identical calls. The probability on the true class swings across the **full 0.0–1.0 range** for every icon.
- **Single-call accuracy is about 77% in both modes:** names 232/300, codes 229/300. Each icon is right 20–27 times out of 30. So all 10 "wrong" answers in Change 6 were the minority answer of a flaky call, not a stable mistake.
- **Names vs codes shift *which* wrong answer appears, not how often.**
  - names: Hospital 24, Museum 21, none 11
  - codes: Hospital 1, Museum 35, none 28

  The name "clinic" does pull toward Hospital; codes trade that for Museum and "none".
- **Majority vote fixes most of it.** Simulated from the 30 answers:

| Voting calls | names | codes |
|---|---|---|
| 1 (single call) | 77% | 76% |
| 3 | 86% | 85% |
| 5 | 92% | 91% |
| 7 | 96% | 96% |

**Implications.**
1. Single-call comparisons in Changes 2–6 carry this noise. Differences of a few detections between conditions are within it, so the Change 6 names-vs-codes Choice result in particular isn't significant.
2. A single response's probability or confidence isn't a stable per-item score; it can't be used as a threshold without averaging.
3. Use 3–5 repeated calls with a majority vote for the class decision (about 3–5× Choice cost, roughly $0.0003 per call). The search loop's yes/no answers are presumably equally flaky, and repeated "present?" questions could steady screening too.

---

## 2026-11-20: Change 6: legend names vs arbitrary codes (medical classes)

**Hypothesis (user).** The thematic meaning of class names may pollute Jev's judgement.

**Setup.**
- Stage `exp-anon`, config `osm_phase1_v2`. Medical classes only: Doctor / clinic, Pharmacy, Hospital.
- 8 non-overlapping 640 px tiles of Freiburg centre: every tile with a Hospital, then the tiles with the most medical icons (66 medical icons in total).
- Per tile and condition: screening and search loop for the medical classes, then a Choice over all 31 legend rows.
- Plus all 119 medical icons in Freiburg centre, cropped from their true box, each asked the 31-row Choice under both conditions.
- *codes*: every label replaced by `symbol NN` from a seeded permutation, everywhere Jev sees a label. Images, prompts and thresholds are identical.
- Cost about $0.37.

| | names | codes |
|---|---|---|
| Screening correct / 24 | 20 | 20 |
| Search loop P / R / F1 | 0.821 / 0.97 / 0.889 | 0.9 / 0.955 / **0.926** |
| After Choice, strict F1 | **0.929** | 0.838 |
| After Choice, gentle F1 | **0.93** | 0.871 |
| 119 icons classed right | 92 | **101** |

**Findings.**
- **Names pollute the yes/no search.** The Pharmacy loop's wrong claims (mostly on Doctor icons) fell from **11 with names to 3 with codes**.
- **Names can mislead the class decision.** Names produced 12 "Doctor / clinic → Hospital" answers on the 119-icon test; codes produced 0.
- **But a single Choice answer is noisy.** 37 of 119 icons (31%) flip between conditions. Codes sent 8 tile Doctors to "Museum", and lost more Pharmacies (11/18 against 16/18).
- Screening was unaffected.

**Next.** Search with codes. For the class decision, use a vote over several looks (crops or option orders) before settling names vs codes. Also check the recurring Doctor→Museum confusion visually.

---

## 2026-11-20: Change 5: full class names + legend rows for appearance variants

**Setup.**
- Config `osm_phase1_v2`, with classes in `config/osm_classes_z17_v2.csv`: 26 classes, 31 legend rows.
- Six classes renamed to cover every tag that renders to their icon:
  - Doctor / clinic
  - Fitness centre / station
  - Memorial / Stolperstein
  - Picnic site / table
  - Christian place of worship
  - Dance venue
- Five legend rows added, one per appearance variant drawn in Freiburg centre: faded restricted access for Parking, Charging station, Playground and Drinking water, and the grey Picnic table. Each is scored as its class.
- The search loop runs per legend row, and detections are merged by class.
- New stage `choice-check`: 31 rows + "none"; a pick counts for that row's class.
- Ground truth records appearance.
- Same pinned tile and same 91 true icons as Change 4. Dance was **not** forced.
- Cost: 229 new loop/screening calls ($0.140 for the tile), Opus $0.028, Choice $0.033 (96 calls, about 8,246 tokens each).

**Results (vs Change 4).**

| Stage | Change 4 F1 | Change 5 P / R / F1 |
|---|---|---|
| Search loop | 0.804 | 0.802 / 0.846 / **0.824** |
| Choice, strict | 0.827 | 0.945 / 0.758 / 0.841 |
| Choice, gentle | 0.828 | 0.881 / 0.813 / **0.846** (best so far) |

- **Faded Parking: 4 of 4 found, up from 1 of 4.** Full colour stays at 2 of 2. Adding the variant to the legend fixes the miss.
- Every Fitness claim on a Dance icon was answered "Dance venue" by the Choice check and removed.
- Screening still misses Bust (0.44), Shelter (0.16) and Dance venue (0.41; the rename didn't help, 0.42 before). Unforced, Dance is missed again. "Charging station, restricted access" at 0.37 is correct: none on the tile.
- **Regression:** under the Choice check, 2 correct Doctors were picked as "Pharmacy" and 1 as "none", and a correct Pharmacy as "Hospital". These were kept in Change 3. Names and options changed together, so the cause is confounded. Next: an ablation with new names but no variant rows (or the reverse) on cached detections, or a Choice among the health group only.

---

## 2026-11-20: Icon audit: everything that renders to our 26 icons

Full table in [icon-audit.md](icon-audit.md), produced by `mapdig icon-audit`.
- **The ground truth catches every draw.** All uses of the 26 icon files are `MarkersSymbolizer`s in `amenity-points`, so the render diff captures every draw of each class, whatever tag produced it.
- **Hidden appearance variants.** Ground-truth points now record `appearance` and `variant_rules`. **61% of drawn Parking in Freiburg centre is the faded access-restricted variant** (opacity 0.33), which the legend doesn't show. On the demo tile, faded Parking was found 1 of 4 and full-colour 2 of 2. Picnic site is mostly the grey `picnic_table` variant (4 of 5), while the legend shows the green `picnic_site`.
- **Name gaps:**
  - Doctor also covers `clinic`.
  - Fitness is mostly gyms (`fitness_centre`).
  - Memorial is overwhelmingly **Stolpersteine** (490 of about 506 in Freiburg centre).
  - Church covers any Christian place of worship.

  The proposed labels are in `config/osm_classes_z17_v2.csv`. They are not yet used, because new labels mean new prompts.
- **Open decision:** how the legend and the scoring should treat appearance variants.

---

## 2026-11-20: Change 4: the Fitness "hallucinations" were Dance icons

**Trigger.** The user suspected a dance-studio icon. Looking at the two baseline Fitness false positives confirmed it: they are openstreetmap-carto's **Dance** icon (`leisure/dance.svg`), drawn in the same green `#0c8416` at the same size as Fitness (`leisure/fitness.svg`). Dance wasn't one of our 25 classes, so it was missing from the ground truth and from the Choice options.

**Setup.**
- New config `config/experiments/osm_phase1_dance.yaml`: 26 classes (+ Dance), Freiburg centre only, demo tile pinned to the baseline tile.
- Opus re-read the 26-entry legend (26/26 exact, $0.023).
- Ground truth: 7 Dance and 19 Fitness icons in Freiburg centre; 2 of each on the tile.
- Dance screened at **P = 0.42** (missed), so the Dance loop was forced with `--force-classes Dance`.
- Stage `exp-dance`: the Choice check with 26 options (tight box crop) on the tile's detections, plus every Fitness and Dance icon in the area asked as a 26-way and as a 2-way Choice.
- Controlled change: 569 of 570 baseline calls replayed byte-identical from the cache. New calls: 29 for the Dance loop, 146 Choice calls, $0.044 in total.

**Results.**
- **The single-symbol loops conflate the two figures.** The Fitness loop claimed 2 Fitness + 2 Dance; the Dance loop claimed 2 Dance + 2 Fitness. The yes/no "one like this?" passes a same-colour look-alike despite the prompt's "same shape and colour".
- **A Choice between legend symbols separates them perfectly.** All 4 wrong claims were rejected and all 4 right ones kept, with P 0.97–0.99. Area-wide: **0 Fitness↔Dance swaps** in 52 questions (26 icons × 2). Two-way: 25/26 correct (1 Fitness → "none"). 26-way: 24/26 (1 Fitness → none, 1 Dance → Charging station).
- **Tile, 26 classes** (91 true icons): loop P 0.776 / R 0.835 / F1 0.804. After Choice, strict: **P 0.944** / R 0.736 / F1 0.827. Gentle: P 0.867 / R 0.791 / F1 0.828.

**Implications.**
1. Architecture: per-class loops as **candidate finders**, then a Choice among **all** legend symbols to **assign the class**.
2. **An incomplete legend produces apparent hallucinations on look-alikes.** This matters for real maps.
3. Screening has now missed 3 present classes on this tile (Bust 0.44, Shelter 0.16, Dance 0.42). Its threshold and prompt need tuning.
4. Label issue: "Fitness station" should read "Fitness (gym or station)", because fitness.svg also marks `fitness_centre`. Left unchanged here.

---

## 2026-11-20: Corrected false-positive breakdown (baseline single-tile run)

**Why.** The user noticed run-log cards showing the right icon (Memorial ×3, Doctor ×3 in Jev's answers) marked "false positive". The card layout mixed three different judgements: what the loop claimed, how that claim was scored, and what Jev's Choice said. Checking the cards also showed my earlier categorisation was wrong.

**Rule now used everywhere** (runlog builder `fp_reason`):
- **duplicate:** a true icon of the same class is within 7 px but already matched by another detection.
- **wrong class:** the nearest true icon within 7 px is a different class.
- **off-centre:** the nearest same-class icon is 7–15 px away.
- **nothing nearby:** none of the above.

**Corrected counts (20 false positives):** 8 wrong class, 5 off-centre, 5 nothing nearby, **2 duplicates** (Memorial, Traffic signals). It was not "10 cross-class".

**New issue: duplicates.**
- The demo merges same-class points within only 4 px, which is less than an icon's width (about 12–14 px).
- A first, off-centre box leaves part of the icon un-inpainted, and a later pass finds the remainder about 7 px away.
- **Fix to try:** merge radius ≈ icon size, or a larger inpaint margin when the box is smaller than the legend icon.

The Change 2 conclusion still holds: the Choice check removed all 8 wrong-class false positives.

---

## 2026-11-20: Change 3: tighter crops for the Choice check

**Setup.** Stage `exp-crop`, output in `out/osm_phase1/exp_crop/`. 183 new calls, about $0.05. Same 94 demo-tile detections, same Choice question and 26 options as Change 2; only the crop image changes:
- **wide:** 40 px ×8 (the Change 2 crop).
- **box:** Jev's loop box + 3 px (median 18.5 × 20 px), ×8, padded to 280 px with the land colour.
- **sq20:** 20 px square, ×8, padded to 280 px.

The padding mirrors how the legend options are built, so the icon appears at the same scale in crop and options.

| Crop | Rule | Precision | Recall | F1 | FP removed / 20 | Correct lost |
|---|---|---|---|---|---|---|
| none | – | 0.787 | 0.831 | 0.809 | – | – |
| wide | strict | 0.883 | 0.764 | 0.819 | 11 | 6 |
| **box** | **strict** | **0.908** | **0.775** | **0.836** | 13 | 5 |
| sq20 | strict | 0.918 | 0.753 | 0.827 | 14 | 7 |
| box | gentle | 0.839 | 0.820 | 0.830 | 6 | **1** |

**Findings.**
- Cropping to Jev's own box is best, but the gain is small: +0.017 F1, about two detections, so it is within noise on 94 detections. The cost is the same (about 6,750 tokens per call, dominated by the 25 option images).
- **The Choice answers are noisy.** 17 correct detections were rejected by at least one crop, but rarely by all three. "None of these" answers rise as crops get tighter (7 → 11 → 11). Next idea: a majority vote across crops, or two calls.
- **The surviving false positives are mostly the right class, just off-centre** (8–12 px): Hotel, Charging station, Traffic signals, Memorial. Choice can't fix these. They need re-centring, e.g. template-snapping the point inside Jev's box.
- Both Fitness station "hallucinations" were confirmed by all three crops (wide, box, sq20). That strengthens the case for a real fitness-like icon the ground truth doesn't count. Check by eye.

---

## 2026-11-20: Multi-image calls: batched screening and a Choice check on detections

**Setup.** Stage `exp-multiimage`. Outputs: `out/osm_phase1/exp_multiimage/{summary.json,screening.csv,choice.csv}`. This run made 275 new calls (about $0.07).
- **A. Screening.** 8 non-overlapping 640 px tiles in Freiburg centre (the demo tile plus 7 seeded random ones), 25 classes each, giving 200 class–tile pairs (93 present, 107 absent). Two methods:
  - *single*: 25 calls per tile, one legend excerpt each.
  - *batch*: 1 call per tile with all 25 excerpts attached and 25 Noul questions.
- **B. Choice check.** Each of the demo tile's 94 detections is cropped (40 px, enlarged ×8). Jev picks one option out of 26: the 25 legend excerpts as image options, plus "none of these". A detection is kept only if the pick is its own class.

**A. Batched screening: same overall quality, ~10× cheaper, ~20× faster.**

| | Accuracy @0.5 | AUC | Missed present | False present | Calls | Tokens | Cost | Latency (sequential) |
|---|---|---|---|---|---|---|---|---|
| single | 0.855 | 0.907 | 19/93 | 10/107 | 200 | 963,579 | $0.0405 | 111 s |
| batch | 0.865 | 0.899 | 18/93 | 9/107 | 8 | 93,565 | **$0.0039** | **5.0 s** |

- Agreement at the 0.5 threshold: 97%. Correlation of P: 0.97. Mean |ΔP| = 0.029.
- **Token split** (from the two call shapes): a 1280 px tile costs about 4,530 tokens, and each 280 px legend excerpt about 286 tokens. A batched call is about 11,700 tokens.
- **One severe batch failure.** On tile 6, batch gave **Doctor P = 0.07 against single 0.77, with 9 Doctors present**. Pharmacy also dropped (0.64 to 0.06; it was absent). The other 23 answers on that tile agree, so this is not an answer-ordering bug. Batching can occasionally miss a class that single calls catch, so it needs a larger sample before it replaces single calls.
- **Screening quality in general:** across random tiles, single-call screening misses 19 of 93 present classes (20%). That is far worse than on the dense demo tile, where it missed 2 of 20, and it limits recall upstream of the loop. The threshold and prompt need tuning on validation tiles.

**B. Choice check: precision up, recall down, F1 about the same.**

| | Predictions | Correct | Precision | Recall | F1 |
|---|---|---|---|---|---|
| before | 94 | 74 | 0.787 | 0.831 | 0.809 |
| after Choice | 77 | 68 | **0.883** | 0.764 | 0.819 |

- It removed 11 of 20 false positives:
  - all the look-alike confusions: Statue→Artwork ×3, Statue→Bust, Pharmacy→Doctor, Taxi→Bus stop, Church→Statue;
  - plus 4 that it labelled "none of these".
- It lost 6 correct detections: 4 to "none of these", Traffic signals→Parking, and Artwork→Statue.
- It kept the Fitness station "hallucinations" with P(own) 0.93–0.95. **Open question:** is there really a fitness-like icon there that the ground truth lacks, such as another class using a similar runner symbol? Check visually.
- Cost: 94 calls, about 6,800 tokens each, $0.027, 22 s total. That is about +$0.0003 per detection, so cheap relative to the loop.
- **Better rule to try:** reject only when Jev picks a *different legend class*, and keep the detection when it picks "none of these". That would keep the 4 correct detections lost to "none" and still remove the 7 cross-class false positives.

---

## 2026-11-20: Call-level trace of the single-tile run

**What.** Every call for Doctor, Statue and Parking (92 loop calls), all 25 screening calls and the Opus call were traced. `mapdig demo-tile --trace-classes ... --api-mode offline` writes the exact PNG bytes sent, the prompt text and the raw answers to `out/osm_phase1/demo_tile_trace/`.

**Verification.** The replay ran offline: 569 cache hits, 0 calls. The SHA-256 of every rebuilt image matched its cached request (122 of 122, including the Opus input). So the traced images are exactly what the models saw.

**Observations.**
- **Parking misses are "not present" answers, not bad boxes.** Every sub-tile containing a missed pale-blue Parking icon got P(present) 0.16–0.31 on its first pass. **Hypothesis:** prompt v1 says *"Only count symbols drawn exactly like it (same shape and colour)"*, which tells Jev to reject colour variants. Next, test a prompt without "and colour", or one that names colour variants as the same class, on these sub-tiles. It costs cents and the cache keeps both versions.
- The Doctor sequence shows the loop working as designed: each detection is followed by a call on the inpainted sub-tile that returns "not present".

---

## 2026-11-20: First end-to-end run on one tile (Opus legend + two-stage Jev loop)

**Setup.**
- Stages `read-legend` and `demo-tile`. Outputs: `out/osm_phase1/{legend_read,demo_tile}/`.
- Tile: Freiburg centre, origin (1856, 960) map px, 640 px (about 511 m on the ground). It was chosen automatically as the window with the most classes: 20 classes, 89 icons.
- Legend: Opus 5.5 reads the sheet (enlarged ×3, effort high, structured JSON); code tightens each crop to the icon's non-background pixels.
- Screening: Noul on the tile enlarged ×2, all 25 classes, threshold 0.5.
- Search loop: 160 px sub-tiles (step 120, 25 per tile) enlarged ×8, Noul + Box; stop if P < 0.5 or the box is on an inpainted area; cv2 Telea inpainting of the box (±1 px) in a per-class working copy; at most 8 passes.
- Scoring: one-to-one, same class, ≤ 7 px.

**Legend reading (Opus).**
- All 25 entries found, all 25 labels exact.
- Opus box IoU against the truth: median 0.88 (min about 0.70, Statue).
- After code tightening, all 25 crops equal the true icon boxes pixel for pixel. The Opus-read legend is therefore identical to the perfect control at s1.
- $0.023 (2,751 input / 580 output tokens), 8.9 s.

**Screening (stage 1).**
- 18 of 18 classes present in the tile were screened in.
- The 5 classes absent from the tile were screened out: Viewpoint 0.24, Picnic 0.24, Guest house 0.41, Chalet 0.03, Hospital 0.33.
- 2 present classes were missed: **Bust** (1 icon, P = 0.44) and **Shelter** (1 icon, P = 0.16).
- Screening cost 25 calls, so it is close to free. It did not save much here, because this tile is unusually dense.

**Detection.**

| Precision | Recall | F1 | Median error |
|---|---|---|---|
| 0.787 (74/94) | 0.831 (74/89) | **0.809** | 1.48 px ≈ **1.2 m** |

- Perfect classes: Doctor 8/8, Artwork 4/4, Supermarket 4/4, Bicycle rental 3/3, Museum, Bus stop, Playground and Drinking water.
- Memorial: 20/21 recall, 20/22 precision.

**Error analysis** (20 false positives, 15 misses):
1. **Cross-class confusion is the largest source: 10 of 20 false positives.** *(Corrected later the same day: 8 of 20. The Memorial→Memorial and Traffic signals→Traffic signals cases counted here were duplicates, not cross-class. See the entry "Corrected false-positive breakdown".)* Each class is searched independently, so one icon can be claimed by several look-alike classes:
   - **Statue fired on Artwork ×4 and on Bust ×1.** All three are brown, tall and thin. Statue had 6 predictions for 1 true icon.
   - Pharmacy fired on Doctor ×2 (both red crosses).
   - Taxi rank fired on Bus stop.

   *Fix to try:* resolve conflicts between classes at the same location, by keeping the higher-P class or by asking a Jev Choice among the candidate classes for that crop.
2. **Off by 8–12 px: 5 false positives and about 5 misses are the same icons**, boxed slightly off-centre (Memorial 12 px, Hotel 11 px, Charging station 8 px, Traffic signals 9–12 px). These are probably partial icons at sub-tile edges and boxes spanning two adjacent icons. A 12 px tolerance would turn them into hits, F1 ≈ 0.86. *Fix to try:* re-centre each detection with a crop around the box, or snap to the template.
3. **The pale-blue Parking variant was never found: 3 of 6 Parking icons.** All 3 misses are the light-blue private-parking variant (darkest pixel about RGB 145,187,201), which the legend doesn't show. This confirms the legend–map mismatch predicted on 2026-11-19. It is a realistic failure mode to report.
4. **Dense clusters of Traffic signals: 7 of 18 missed** around junctions where signals sit about 12 px apart. Likely causes: boxes landing between icons, and inpainting of one box clipping its neighbour.
5. **About 5 hallucinations:** Fitness station ×2 (with high box confidence 0.87–0.90), Church ×2, Traffic signals ×1. **Box confidence did not separate these from true hits.**

**Cost and time.**
- 569 Jev calls (25 screening + 544 loop), 2.89 M input tokens, **$0.121**. Opus $0.023. **Total $0.14 for 0.26 km²**, about $0.55/km² in this very dense tile.
- 448 of the 569 calls were "stop: not present" answers, so most of the cost goes on confirming absence.
- Sequential loop time: 188 s (about 0.33 s per call, warm).
- Of the loop steps, 94 detect-and-inpaint, 448 stop on "not present", and 2 stop on "box on removed area".

**Caveats.** One tile, chosen for density, thresholds untuned (0.5 and 0.5). Not a paper result.

---

## 2026-11-20: Coverage per dollar: exhaustive vs two-stage search

**Method.** Call counts estimated from the ground truth, assuming a perfect detector: presence is always right, the loop finds each icon once, and one final "none left" call. Price per call is $0.000213 (about 5,080 tokens × $0.042 per million). All 25 classes.
- **Exhaustive:** 160 px tiles, 128 px step, every class in every tile.
- **Two-stage:** presence check on 640 px tiles (576 px step) for every class, then the Box loop on 160 px sub-tiles (120 px step) only for tile–class pairs that contain the class.

| Area | Icons | Exhaustive | Two-stage | km² per $1 (exh. / two-stage) |
|---|---|---|---|---|
| Freiburg centre, 10.3 km² | 1,381 | 27,120 calls, $5.79 ($0.56/km²) | 15,322 calls, $3.27 ($0.32/km²) | 1.8 / **3.2** |
| Hinterzarten rural, 33.4 km² | 257 | 81,255 calls, $17.34 ($0.52/km²) | 9,111 calls, $1.94 ($0.06/km²) | 1.9 / **17.2** |

**Findings.**
- Exhaustive cost depends on area: about $0.52–0.56/km² whatever is on the map.
- Two-stage cost depends on icon density. It saves about 1.8× in the dense city (459 tile–class pairs need the loop) and about 9× in the rural area (178 pairs). In the city the sub-tile loop dominates (25 sub-tiles per positive pair). A middle stage (320 px) might cut it further.

**Caveats.** False positives in the presence check add sub-tile calls, and missed icons lower the cost but also the recall. The real cost is therefore uncertain until the larger pilot.

---

## 2026-11-20: Jev localisation pilot: how big must an icon be?

**Question.** Can Jev's Box question place a small legend symbol on an OSM render? At what on-screen icon size does it become reliable?

**Setup.**
- Stage `pilot-jev`, commit `c61f780`.
- Outputs: `out/osm_phase1/pilot_jev/{calls,summary}.csv`. Responses are in `cache/api/typesafe/`.
- Data: Freiburg centre, z17, scale 1. Native icons are 6–14 px; the classes tested are about 12–14 px.
- Classes: Doctor (red), Parking (blue "P"), Church (black cross).
- One Jev call per tile, `jev-1.14.0`, prompt `v1`, with two questions: Noul "present?" and Box "where?".
- The legend symbol is enlarged by the same k as the tile, then padded to 280 px.
- Per class and setup: 10 tiles that contain the class (an instance placed at a random offset) and 5 random tiles without it. Seed 17.

**Results** (ranges across the three classes):

| Map px per tile × k | Image sent | Icon size as seen by Jev | Icon as % of image width | Box contains an icon | Box centre ≤ 7 map px from an icon | Median centre error (map px) |
|---|---|---|---|---|---|---|
| 640 × 2 | 1280 px | ~28 px | ~2.2% | 50–80% | 20–40% | 7.5–20.9 |
| 320 × 4 | 1280 px | ~56 px | ~4.4% | 70–90% | 50–90% | 2.8–6.8 |
| 160 × 8 | 1280 px | ~112 px | ~8.8% | **100%** | **80–100%** | **1.2–2.0** |

**Findings.**
1. **Minimum icon size for reliable localisation: about 100 px as seen by Jev (about 9% of the image width).** At about 112 px the box centre falls within 1–2 map px of the true icon. That is far inside the 7 px (about 5.6 m) matching rule. Box sizes (11–14 map px) also match the real icon size. At about 56 px the results are mixed. At about 28 px the box is usually wrong: for example, a 288 × 51 px box with confidence 0.05 that contained none of the 8 Doctors in the tile.
2. **"Is it present?" works at every magnification, but "where is it?" does not.** The Noul separated tiles with and without the class perfectly (AUC 1.0) in all 9 class × setup cells, even at 640 × 2. There, mean P(present) was 0.76–0.95 on tiles with the class and 0.07–0.20 on tiles without it. Jev can tell a small symbol is there well before it can box it. **Implication:** a cheap presence check on large tiles, then Box on small enlarged sub-tiles (two-stage search).
3. **Cost per call is constant: about 5,080 input tokens**, regardless of tile area, magnification or class. Output tokens are about 36. Latency is about 0.8 s. So cost scales with the number of calls, not image content: about $0.0002 per call at $0.042 per million input tokens.

**Caveats.**
- Small samples (10 + 5 per cell). These are directional results, not paper numbers.
- The tiles without the class were random tiles. Tiles with look-alike icons were not tested, so the presence AUC is optimistic.
- Single calls only. The search loop (inpaint, repeat, stop) is untested.
- Only 3 of the 25 classes.

**Confound to resolve.** The image size was 1280 px in every setup, so three things changed together: the icon's absolute size in the image, the icon's fraction of the image, and how much map context the tile shows. We do not yet know which one Jev actually needs. **Planned ablation:**
- Same k, different image sizes: e.g. 160 × 4 (a 640 px image with ~56 px icons at 8.8% of the width) against 320 × 4 (a 1280 px image with ~56 px icons at 4.4%).
- Same icon fraction, different absolute sizes: e.g. 80 × 8 against 160 × 8. This needs ≥ 280 px images, so 80 × 4 = 320 px against 160 × 4.

This matters for scans (phase 3). If absolute size is what counts, low-resolution scans need enlarging. If the fraction is what counts, small tiles alone may be enough.

**Cost implication** (exhaustive search, 25 classes, 160 px tiles, 128 px step):
- 43.7 km² (Freiburg 10.3 km² + Hinterzarten 33.4 km²) → 4,233 tiles → about 105,800 first-pass calls → **about $23, or about $0.52 per km²**.
- A 1:25k sheet (about 130 km²) would cost about $65.
- The rural area is 76% of the calls but only 16% of the icons (257 of 1,638). This motivates the two-stage search.

---

## 2026-11-20: TypeSafe SDK facts (typesafe-sdk 0.7.5, read from installed source)

- `TypeSafeClient(model=..., headers=...)`, `client.system_one(state, questions, model=..., assets=...)`.
- Images: `Image(bytes|path)`. Put the image directly in `state` (e.g. `{"map": Image(...)}`), or reference it inside question text via `with client.attach_assets(img): ... f"... {img} ..."`. `str(img)` is a `<image:hex>` reference.
- `BoxAnswer.box` = `{top, bottom, left, right}` as fractions of the image, plus `confidence` (0–1 or None). `NoulAnswer.noul` = P(yes). `response.usage` = `{input_tokens, output_tokens}`.
- Images and Box need the header `TypeSafe-Danger-Zone-Images: true`, and Box needs `jev-1.14.0`. Images must be 280–1568 px per side (docs.typesafe.ai).

---

## 2026-11-20: Pipeline reproducibility checks

- A Snakemake run reproduced the earlier hand-run renders and ground truth **pixel- and point-identically** for both areas (1,381 and 257 icons). Commit `53bdd65`.
- The API cache makes paid stages free to replay: re-running the pilot from committed code gave 135 cache hits and 0 calls. The manifest is clean (`dirty: false`).

---

## 2026-11-19: OSM rendering and ground-truth findings

1. **Renders are non-deterministic unless PostgreSQL parallel query is off.** Two renders of the same style differed by about 2,200–5,400 pixels, because rows arrive in a different order, which changes label and icon collision. With `max_parallel_workers_per_gather=0` the renders are identical. This is essential for render-diff ground truth, and worth a sentence in the paper's methods.
2. **Collision dropping is large in dense areas.** In Freiburg centre at z17, the counts drawn against the candidates from the database (before collision) were:
   - Memorial: 189 of 506 (63% dropped, mostly Stolpersteine).
   - Doctor: 96 of 124.
   - Guest house: 2 of 12.

   Ground truth taken straight from the database would count many correct "misses" as errors. Planned side result: quantify that overstatement.
3. **At z17, openstreetmap-carto draws restaurants, cafés, bars and most shops as 4 px colour dots, not icons.** They become icons only at z18 (e.g. café 153, clothes 139 in the study areas). So z17 classes exclude them. Possible z18 extension.
4. **The same icon can appear in two colours.** Parking also appears pale blue (private access) with the same SVG. Ground truth counts both as Parking, but the legend only shows dark blue. This is a realistic legend–map mismatch and will affect Parking results.
5. **Touching icons merge in the render diff.** For example, 19 merged components for Traffic signals in Freiburg, and stacked Parking pairs. They are split using the legend icon size; 0 remain suspect after splitting.
6. **One openstreetmap-carto SVG uses `<clip-path>`, which Mapnik does not support.** It is not yet confirmed whether any of the 25 classes is affected.
7. **Ground resolution.** z17 at 48°N is about 0.80 m/px on the ground (1.194 m/px in Web Mercator), so the 7 px matching distance is about 5.6 m.

## 2026-11-19: Data provenance

- Geofabrik moved the extract into a sub-folder (`.../freiburg-regbez/freiburg-regbez-latest.osm.pbf`; the old URL returns a 308 redirect). It no longer publishes `.md5` files for it.
- The snapshot is pinned by our own md5 `68650c43…` and the OSM replication timestamp **2026-11-18T21:21:02Z**. The "latest" file changes daily, so the `.pbf` must be archived with the paper.
- openstreetmap-carto's `get-fonts.sh` fails (the Noto Emoji zip is invalid), so we use Ubuntu's Noto packages instead. Noto Emoji is missing, which only affects emoji in labels.

## 2026-12-02: YOLO models trained, first look on real val icons

- Legend-only (stamped): stopped early at epoch 59, best epoch 39, synthetic val mAP50-95 0.994 (flat from about epoch 15: synthetic val can't tell epochs apart). Real-label: 100 epochs, best 98 (probably still improving; rerun with more epochs before calling it the ceiling).
- Both models run on the **real val blocks** (26 patches, 268 icons; Ultralytics' own IoU scoring, P/R at its best-F1 confidence, so a cutoff chosen on these labels = oracle-like):

| Model | P | R | mAP50 | mAP50-95 |
|---|---|---|---|---|
| Legend-only (stamped) | 0.987 | 0.987 | 0.989 | 0.964 |
| Real-label | 0.906 | 0.953 | 0.959 | 0.916 |

- The legend-only model beats the real-label model on real icons. Likely reasons: on the digital render the map icons are pixel-identical to the legend crops, and the stamped set has ~3,000 examples per row against ~600 real icons in total. Digital is the easy case; the scans are the real test. Not test-block numbers: test scoring (one-to-one, 7 px) comes with the evaluate stage.

## 2026-12-02: Legend-only YOLO on the holdout blocks, first look

- Viewer: private artifact "Legend-only YOLO holdout" (https://claude.ai/artifact/Q2cyRvair31YLNmWuv7MTS), with a cutoff slider and live scoring. Scripts and data are in `out/osm_yolo/yolo/holdout_view/` (one-off, not a pipeline stage yet).
- Setup: each of the 7 test blocks is run whole at 2× (imgsz ≈ 2 × image size, as in training), with detections kept down to 0.05. Scored one-to-one, same class, within 7 px.
- **Block edges matter.** Running each block on its own, at the default cutoff 0.25, gave F1 0.982: 245/247 found, 7 false alarms. 5 of those 9 errors were icons cut by the block border. Fix: run with 32 px of surrounding map as context, count only detections centred inside the block, and score only true icons centred inside it. Then **F1 0.990: 246/247 found, 4 false alarms.** The evaluate stage will do the same. Caveat: this fix was prompted by looking at test errors, but it is a scoring correction and nothing was tuned to the scores.
- The remaining errors at 0.25: railway-track hatching read as Traffic signals; the curve of a place label read as Shelter; a Hostel icon read as Hotel; a swimming-pool icon read as Playground. The two look-alikes are OSM icons that aren't in our classes. One Memorial is missed where two memorial icons overlap.
- Cutoffs: 0.5 gives F1 0.992, 0.7 gives 0.994. These are not choices: the cutoff will come from synthetic val (legend-only) and real val (oracle).

## 2026-12-02: Legend-only YOLO vs Jev on the 7 holdout blocks (digital)

- Comparison page: private artifact "YOLO vs Jev holdout" (https://claude.ai/artifact/C9BarKb3UkpY89oK3ckxvL). Builder: `out/osm_yolo/compare_view/build.py`; Jev runs: Snakemake rules `jev_test_search` / `jev_test_vote` (`out/osm_yolo/jev_test/<block>/r<rep>/`).
- Same input for both: each block with 32 px of context; only detections and true icons centred inside the block count. Scored one-to-one, same class, within 7 px. 247 true icons.
- Jev setup: colour-masked (unmix) two-stage search, then the adaptive class decision; 3 runs.

| | Found | Missed | False | P | R | F1 | Cost | Time |
|---|---|---|---|---|---|---|---|---|
| Legend-only YOLO, cutoff 0.25 (untuned) | 246 | 1 | 4 | 0.984 | 0.996 | **0.990** | $0 (≈2 h GPU training, once) | 0.4 s |
| Jev strict, mean of 3 runs | 148.3 | 98.7 | 4.3 | 0.972 | 0.601 | **0.742** (runs 0.736–0.748) | $0.68/run | ≈12 min sequential |

- Jev's gentle rule and search-only results also average 0.742; the class decision trades a few false alarms for a few hits.
- **Jev's weakness is recall, and it is in the search loop**: of 99 misses per run only 8 are screened out (all 6 Shelters, and 2 Traffic signals). Traffic signals (67 of the 247 test icons) lose 38 per run, Memorial / Stolperstein 18 of 43, Parking 9 of 12. The demo tile (F1 ≈ 0.82) had fewer Traffic signals, so the test blocks are harder for Jev.
- Latency: Jev's median call takes 0.27 s; a block's run is about 400 calls in sequence. With 6 Snakemake jobs in parallel, all 21 block runs took 7.5 min of wall time, with no rate limiting.
- Caveat: the digital render favours YOLO, because the icons are pixel-identical to the legend crops. The print-and-scan test is the real comparison.

## 2026-12-02: Label association: plan, and label ground truth

- **Idea (user's):** YOLO finds the icons. For each one, crop enough surrounding map to include a label, show Jev the crop and the legend icon, and ask whether the point at the centre has a text label; if so, box it. Agreed: all 26 classes (Jev must also say "no label"); "centre only" versus "thin ring around the icon" decided on the **val** blocks, then run once on test; run on YOLO detections end to end and on the true icon positions.
- **Jev can't read text.** typesafe-sdk 0.7.5 has only `Noul`, `Choice`, `Box` and `Score`, so no free-text answer. Reading the label is a separate step (Opus on Jev's box, scored against the OSM `name`), planned after boxing works.
- **Stage `label-truth`:** re-render with every TextSymbolizer of our classes' features at opacity 0 (text and halo; 85 symbolizers, all in `text-point`); the diff is the label text. The base re-render equals `map.tif` exactly, so nothing moves. A text blob counts as an icon's label if it is centred under the icon (|dx| ≤ 3 px) with its top 4–13 px below the icon centre (carto `text-dy` 10–13). 276 blobs; **250 of 1,211 icons labelled**; 26 blobs unassigned (two neighbouring labels merged, or text of POIs outside our classes).
- Labelled icons: train 144 of 633, **val 43 of 268, test 54 of 247**. Mostly Memorial / Stolperstein, Artwork, Doctor, Bus stop. Traffic signals, Parking, Playground, Supermarket are almost never labelled at z17 (carto prints shop names only from z18), so there are plenty of honest "no label" cases.
- carto's placement is fixed (centred, just below the icon), so a "text directly below the icon" rule is a strong baseline on OSM. Jev has to beat that rule here; its real test is the scans and maps with less regular placement.

## 2026-12-02: Label association, val pilot: Jev answers yes/no well, but boxes the icon

- Stages `detect-yolo` (the legend-only model on every block of a split, 32 px context; reproduces the holdout detections exactly) and `jev-label` (one Jev call per YOLO detection at cutoff 0.25: a 128 px crop enlarged 4×, plus the legend excerpt; Noul "has its own label?" + Box "where?"). Scored against `label-truth`: a hit needs yes, a true label, and IoU ≥ 0.5.
- Val blocks: 262 detections, 43 with a label. Five variants, about $0.02 each ($0.09 in total):

| Prompt / mark | yes/no accuracy | labels said yes (of 43) | false yes | hits (IoU ≥ 0.5) |
|---|---|---|---|---|
| v1, centred, no mark | 0.924 | 31 | 8 | 0 |
| v1, centred, corner brackets | 0.931 | 31 | 6 | 0 |
| v2 (box "only the letters, not the symbol"), no mark | 0.924 | 31 | 8 | 0 |
| v2, corner brackets | 0.924 | 28 | 5 | 2 |
| v3, icon a quarter from the top, brackets | 0.924 | 29 | 6 | 0 |

- **Yes/no works.** About 72% of labels are recognised, and Jev says yes for about 6 of 219 unlabelled icons. Always answering "no" would score 0.836.
- **The box doesn't.** Jev's box is about the right size and horizontally right, but sits 11–17 map px too high, enclosing the icon (in 16–28 of about 30 cases). Saying "not the symbol itself" and moving the icon to the top of the crop didn't change this. The box anchors on the symbol the question refers to, not on the text. (Its icon boxes in the search loop are accurate, so this is not a coordinate bug: crops with both boxes drawn confirm it.)
- Rings were replaced by corner brackets so no line crosses the label, which starts 4–13 px below the icon centre.

## 2026-12-02: Five Jev ideas, part 1: degrade stage, idea 1 (YOLO proposes, Jev verifies), idea 2 started

- **Stage `block-images`:** val/test blocks with 32 px of context, clean or one of 8 effects × 3 levels (blur σ 0.6/1.0/1.5; noise σ 4/8/14; JPEG q 50/30/15; colour fade 0.12/0.25/0.4 plus a colour cast; geometry 0.5°/1.5°/3° rotation with scale 1.02/1.05/1.10; paper texture; 2/4/7 stains; 1/2/4 creases). Seeded; each image's affine is stored so the truth maps onto it. `detect-yolo` now reads these images (confidence down to 0.001).
- **Legend-only YOLO under the effects (test, cutoff 0.25):** robust to noise, colour, geometry, paper, stains and creases (F1 0.97–0.99). It breaks on **blur** (level 2: 0.745; level 3: 0.148) and **JPEG** (level 2: 0.917; level 3: 0.862). Precision stays ≥ 0.94; the loss is recall. At conf 0.001 the missing icons mostly come back as low-confidence candidates (blur 2: 149 → 229 found, with 30 false).
- **Idea 1 (stage `jev-verify`): YOLO candidates down to 0.001, Jev's adaptive class decision on each.** Rule chosen on val: keep YOLO ≥ 0.25 **plus** low-confidence candidates whose class Jev agrees with. Test F1 (YOLO@0.25 → rule): clean 0.990 → 0.986; blur_2 0.745 → **0.840**; blur_3 0.148 → **0.314**; jpeg_2 0.917 → **0.942**; jpeg_3 0.862 → **0.897**; other medium effects ±0.004. Using Jev as the only judge ("agree") is worse (it rejects real icons on blurred crops). $2.38 for 14 runs.
- **Idea 2 (stage `jev-blobs`): palette colour blobs as candidates, Jev judges, no training.** Val clean: 1,240 candidates cover 239/268 icons (missed: mainly Traffic signals clustered at junctions); **F1 0.852** (P 0.857, R 0.847), $0.81.
- **TypeSafe credits ran out** during the idea 2 test runs (HTTP 402). Calls made before that are cached.

## 2026-12-03: Five Jev ideas, part 2: all five done, reports in docs/research/ideas/

- **Idea 1 (YOLO proposes, Jev verifies):** final as in part 1. A single val-tuned YOLO cutoff (0.2) does not get Jev's gains (blur 2: 0.767 vs 0.840).
- **Idea 2 (colour blobs + Jev, no training):** test clean F1 **0.876** (P 0.869, R 0.883), blur 2 0.590. Beats Jev's own search, well below YOLO.
- **Idea 3 (grid yes/no localisation, `jev-grid`):** the grid alone is imprecise (refined F1 0.52; Jev says yes to many wrong cells). With palette snapping and a class check: test clean **0.828** (P 0.973), blur 2 0.511.
- **Idea 4 (labels as a Choice, `jev-labelbox`):** class-colour text candidates cover 49/54 test labels. Jev picks the right box for **37/54** (F1 0.692), against 0-2/43 with Box prompts and 0.333 for carto's "below" rule. Prompt box-v1 had excluded street names and so rejected bus-stop names; box-v2 fixed that. Damage breaks the candidates (12-16/54 under blur 2 / JPEG 3).
- **Idea 5 (area fills, `jev-areas`):** nearest legend colour beats Jev on true colours (0.86 vs 0.57 pixel accuracy). Jev wins under colour fade (colour 2: 0.47 vs 0.31; colour 3: 0.33 vs 0.20). Jev confuses similar greens and greys.
- Fix: ApiCache temp files are now unique per process and thread (two runs writing the same key crashed).
- Cost of part 2: about $7.7; all five ideas $10.12.

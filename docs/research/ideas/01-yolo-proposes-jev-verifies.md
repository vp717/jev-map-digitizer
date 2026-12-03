# Idea 1: YOLO proposes, Jev verifies

**Question.** Legend-only YOLO keeps its precision under damage but loses recall (blur, JPEG). Its
missed icons are mostly still there as low-confidence detections. Can Jev, which is good at judging a
centred crop, pick the real ones out?

**Method** (stage `jev-verify`, `src/mapdig/verify.py`)
- YOLO (legend-only "stamped" model) on each block image at 2×, detections kept down to confidence 0.001.
- For every candidate: crop the box + 3 px, ×8, padded to 280 px; Jev's adaptive class decision:
  a Choice over the 27 legend rows + "none of these", asked again (3, then 5 votes) when the top
  probability is under 0.95.
- Keep rules, compared on val: `agree` (Jev names YOLO's class), `relabel` (Jev's class unless "none"),
  `yolo0.25+agree` (YOLO's confident detections, plus low-confidence ones Jev agrees with).
- Baselines: YOLO at 0.25, and YOLO at 0.2 (the single cutoff with the best mean val F1 over all 25 conditions).

**Val pilot** (F1, YOLO@0.25 → yolo0.25+agree): clean 0.981 → 0.974, blur 2 0.790 → 0.868,
JPEG 3 0.759 → 0.780. `agree` and `relabel` alone were worse than YOLO everywhere: Jev rejects or
relabels real icons on blurred crops. Rule chosen: **yolo0.25+agree**.

**Test** (F1; 247 icons in 7 blocks)

| Condition | YOLO@0.25 | YOLO@0.2 | Jev agree | Jev relabel | **YOLO@0.25 + Jev agree** |
|---|---|---|---|---|---|
| clean | 0.990 | 0.988 | 0.971 | 0.950 | 0.986 |
| blur 2 | 0.745 | 0.767 | 0.764 | 0.699 | **0.840** |
| blur 3 | 0.148 | 0.162 | 0.300 | 0.321 | **0.314** |
| JPEG 2 | 0.917 | 0.912 | 0.862 | 0.814 | **0.942** |
| JPEG 3 | 0.862 | 0.855 | 0.647 | 0.568 | **0.897** |
| noise 2 | 0.988 | 0.988 | 0.956 | 0.925 | 0.986 |
| colour 2 | 0.992 | 0.992 | 0.969 | 0.959 | 0.992 |
| geometry 2 | 0.984 | 0.984 | 0.965 | 0.945 | 0.984 |
| paper 2 | 0.990 | 0.988 | 0.969 | 0.954 | 0.986 |
| stains 2 | 0.990 | 0.988 | 0.971 | 0.950 | 0.986 |
| creases 2 | 0.990 | 0.988 | 0.967 | 0.942 | 0.986 |

Cost: 260-350 candidates per condition, about 2.5 Jev calls each, $0.12-0.30 per condition (7 blocks);
$2.37 for all 14 runs.

**Findings**
- Where YOLO is already right, Jev adds nothing (±0.004). Where YOLO loses recall, Jev's agreement
  recovers a good part of it: +0.095 F1 on blur 2, +0.025 on JPEG 2, +0.035 on JPEG 3, and more than
  doubles blur 3 (still poor at 0.31). A tuned YOLO cutoff does not get these gains.
- Jev should not be the only judge: on its own it rejects too many real but blurred icons, and as a
  relabeller it is worse than YOLO's own class.
- The combination is cheap to run selectively: only candidates under 0.25 need Jev.

**Limits.** One run (r0); single-run F1 differences of about 0.01-0.02 are within noise. Synthetic damage, not a real scan.

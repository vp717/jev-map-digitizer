# Idea 2: colour blobs + Jev (no training)

**Question.** Jev judges well but finds icons poorly. Can a training-free proposer, the legend's own
colours, supply the candidates, and Jev's class decision do the rest?

**Method** (stage `jev-blobs`, `src/mapdig/blobs.py`)
- Colours: the 8 distinct main colours of the legend palette that Opus read (`read-palette`).
- Per colour: pixels within ΔE (CIE76) `--tol` (12 clean, 30 damaged); 8-connected components both
  as they are and after a 1 px dilation (single strokes vs icons drawn in parts); components 3-22 px a
  side, ≥ 8 px long and ≥ 8 pixels; candidates within 5 px of an earlier one dropped.
- Each candidate: the same crop and adaptive Choice as idea 1; kept when Jev names a class.

**Candidate design on val (free).** Dilated components only: 222/268 icons covered; without dilation
Traffic signals improve but Playground and Artwork break apart; the union of both covers **239/268**
with 1,240 candidates. Still missed: Traffic signals that sit in clusters at junctions (merged blobs)
and grey Shelters (grey is also the colour of many lines).

**Results**

| Split / condition | Candidates | Icons covered | Precision | Recall | **F1** | Cost |
|---|---|---|---|---|---|---|
| val clean | 1,240 | 239 / 268 | 0.857 | 0.847 | 0.852 | $0.81 |
| test clean | 1,068 | 225 / 247 | 0.869 | 0.883 | **0.876** | $0.64 |
| test blur 2 | 1,120 | 214 / 247 | 0.578 | 0.603 | **0.590** | $0.94 |

For comparison on test: legend-only YOLO 0.990 (clean) and 0.745 (blur 2); Jev's own Box search with
class vote, earlier, about 0.74 (clean).

**Findings**
- With no training at all, colour blobs + Jev beat Jev's own search by a wide margin on clean images
  (0.876 vs ≈ 0.74): the proposer fixes Jev's weak localisation.
- It stays well below a trained detector (0.990), and damage hurts it more than YOLO (blur 2: 0.590 vs
  0.745). Candidates still cover 87% of icons under blur; the loss is in Jev's decisions on blurred
  crops (109 false positives).
- Cost is about 2-3 Jev calls per candidate and most candidates are not icons: about $0.1 per block.

**Limits.** One run; the palette tolerance was set by hand on val; Opus's palette must be right.

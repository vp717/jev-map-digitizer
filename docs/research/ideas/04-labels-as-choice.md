# Idea 4: labels as a Choice

**Question.** Asked to draw a box around an icon's name label, Jev boxed the icon itself (0-2 right
boxes of 43, prompts label-v1 to v3). Does it do better when it only has to pick among numbered
candidate boxes?

**Method** (stage `jev-labelbox`, `src/mapdig/labelbox.py`)
- Every true icon of the split (testing association apart from detection).
- Candidates: carto prints a name in its icon's colour, so: pixels within ΔE `--tol` (25 clean, 35
  damaged) of the class's palette colour within ±60 px; joined horizontally (1×9) into lines, 4-16 px
  tall, 6-110 px wide, ≥ 1.5× as wide as tall, not containing the icon centre; stacked lines also
  offered merged; grown 2 px; at most 8, nearest first.
- Crop 128 px ×4: icon marked with magenta corner brackets, candidates as blue numbered boxes.
  Jev Choice: box 1..n or "none".

  ![example](img/labelbox_example2.png)

- Baseline "below": the nearest candidate centred within 12 px of the icon and starting 2-16 px below
  its centre (carto's placement rule).
- Outcome: hit = chosen box IoU ≥ 0.5 with the true label box.

**Candidate design (free).** A brightness-contrast ink mask covered only 19-22 of 43 val labels; the
class-colour mask with wider word joining covers **41/43** with a median of 3-4 candidates.

**Prompt.** box-v1 told Jev that street names are not the icon's name, so it rejected bus-stop names
like "Albertstraße" (val: 19 hits, 20 labels missed, F1 0.535). box-v2 says the name is in the
symbol's colour, usually centred below, and may look like a street name: **30 hits**, F1 0.659.

**Results** (box-v2)

| Split / condition | Labelled | Candidates contain the label | Hit | Wrong box | False label | Missed | **F1** | Yes/no acc. | "below" F1 |
|---|---|---|---|---|---|---|---|---|---|
| val clean | 43 | 41 | 30 | 8 | 10 | 5 | 0.659 | 0.944 | 0.433 |
| test clean | 54 | 49 | 37 | 10 | 6 | 7 | **0.692** | 0.947 | 0.333 |
| test blur 2 | 54 | 12 | 9 | 3 | 2 | 42 | 0.265 | 0.822 | 0.177 |
| test JPEG 3 | 54 | 16 | 13 | 6 | 3 | 35 | 0.342 | 0.846 | 0.244 |

Cost: about 200 calls and $0.01 per run.

**Findings**
- Reframing as a Choice works: from 0-2 right boxes of 43 to **37 of 54** on test, and twice the F1
  of the carto placement rule. Jev uses the content of the boxes (colour, nearby other icons) sensibly.
- The method is limited by candidate generation under damage: blur and JPEG break the colour mask
  (12-16 of 54 labels covered), and with no good box Jev correctly answers "none".
- Next: let Opus read the text in the chosen box (not run here).

**Limits.** One run; tolerances set on val; truth icons, not detections.

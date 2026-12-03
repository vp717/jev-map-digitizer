# Idea 3: grid yes/no localisation

**Question.** Jev's boxes snap to the wrong place, but its yes/no answers are good. Can it localise by
answering "is the centre of the symbol in cell C5?" for every cell of a labelled grid?

**Method** (stage `jev-grid`, `src/mapdig/grid.py`)
- Per block: 160 px sub-tiles (25 per block), each shown with a 16 px border of surrounding map, ×4.
- Screening: one call per sub-tile with a Noul per legend row ("does the map contain this symbol?").
- Grid: for each row screened in (P ≥ 0.3), one call with an 8×8 magenta grid (20 px cells, rows A-H,
  columns 1-8 in a white margin) and 64 Nouls, one per cell. Cells with P ≥ 0.5 are hits.

  ![grid](img/grid_example.png)

- Position: the cell centre, or **refined** to the nearest blob of the class's palette colour within
  ±20 px. Same-class hits within 8 px merged.
- Optional **class check**: Jev's adaptive class decision (idea 1) on each refined hit; kept if it agrees.

**Results** (val pilot, then test)

| Split / condition | Icons screened in | Right cell said yes | Cell centre F1 | Refined F1 | **Refined + class check** | Cost |
|---|---|---|---|---|---|---|
| val clean | 240 / 266 | 191 | 0.219 | 0.523 | 0.797 (P 0.989, R 0.668) | $0.71 |
| test clean | 223 / 247 | 188 | 0.176 | 0.521 | **0.828** (P 0.973, R 0.721) | $0.81 |
| test blur 2 | 206 / 247 | 154 | 0.121 | 0.319 | **0.511** (P 0.729, R 0.393) | $1.28 |

Tuning on val (from the cache, free): cell cutoff 0.7 gives refined F1 0.557, 0.9 collapses recall
(0.16); keeping only cells that beat all 8 neighbours does not help (0.535).

**Findings**
- Jev answers the grid question well enough to put the right cell among its yes answers for 72-76% of
  icons on clean images, but it also says yes to many wrong cells (neighbours, other icons): the grid
  alone has precision 0.13-0.17.
- Snapping to the class colour and a final class check turn it into a usable detector: **0.828** on
  clean test, at 0.97 precision. That is better than Jev's Box search (≈ 0.74) but below the colour
  blobs of idea 2 (0.876) and far below YOLO (0.990).
- It costs more than idea 2 (screening + about 2.7 grid calls per sub-tile) and degrades badly under blur.

**Limits.** One run; one grid size (8×8 of 20 px) and one prompt wording tried.

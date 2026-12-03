"""mapdig command line: one subcommand per pipeline stage (Snakemake calls these)."""
import argparse, importlib

# subcommand -> (module, add-args function, run function, help)
STAGES = {
    "fetch":         ("mapdig.data", "add_fetch_args", "fetch", "download the OSM extract, pinned by md5"),
    "extract-info":  ("mapdig.data", "add_info_args", "extract_info", "record the extract's snapshot timestamp"),
    "import-db":     ("mapdig.data", "add_import_args", "import_db", "load the extract into PostGIS"),
    "render":        ("mapdig.render", "add_args", "run", "render an area to GeoTIFF"),
    "count-classes": ("mapdig.counts", "add_args", "run", "count icon classes per area (before collision)"),
    "legend":        ("mapdig.legend", "add_args", "run", "build the legend sheet, true boxes and control crops"),
    "groundtruth":   ("mapdig.groundtruth", "add_args", "run", "base render + render-diff ground truth"),
    "split":         ("mapdig.split", "add_args", "run", "assign map blocks to train / val / test"),
    "stamp":         ("mapdig.stamp", "add_args", "run", "legend-stamped YOLO patches on clean backgrounds (one split)"),
    "real-tiles":    ("mapdig.stamp", "add_args_real", "run_real", "real map patches with ground-truth labels (one split)"),
    "label-truth":   ("mapdig.label_truth", "add_args", "run", "which class icons have a visible name label, and its text box"),
    "block-images":  ("mapdig.blocks", "add_args", "run", "val/test blocks as images, clean or with one synthetic print-and-scan effect"),
    "jev-verify":    ("mapdig.verify", "add_args", "run", "idea 1: YOLO proposes candidates, Jev decides each (adaptive Choice)"),
    "jev-blobs":     ("mapdig.blobs", "add_args", "run", "idea 2: palette colour blobs as candidates, Jev decides each (no training)"),
    "jev-grid":      ("mapdig.grid", "add_args", "run", "idea 3: Jev yes/no per cell of a numbered grid, instead of Box"),
    "jev-labelbox":  ("mapdig.labelbox", "add_args", "run", "idea 4: label association as a Choice among numbered text boxes"),
    "jev-areas":     ("mapdig.areas", "add_args", "run", "idea 5: legend fill per region, Jev Choice vs nearest colour"),
    "detect-yolo":   ("mapdig.detect_yolo", "add_args", "run", "run a trained YOLO model on the blocks of one split"),
    "jev-label":     ("mapdig.jev_label", "add_args", "run", "Jev: does each icon have its own name label, and where (scored)"),
    "train-yolo":    ("mapdig.train_yolo", "add_args", "run", "train a YOLO detector on a stamped or real dataset"),
    "overlay":       ("mapdig.overlay", "add_args", "run", "draw ground truth over a map crop"),
    "read-legend":   ("mapdig.legend_read", "add_args", "run", "Claude Opus reads the legend; code crops symbols"),
    "demo-tile":     ("mapdig.demo", "add_args", "run", "whole Jev pipeline on one tile, with intermediate images"),
    "exp-multiimage": ("mapdig.exp_multi", "add_args", "run", "batched screening and Choice check vs current method"),
    "exp-crop":      ("mapdig.exp_crop", "add_args", "run", "Choice check with tighter crops (change 3)"),
    "exp-dance":     ("mapdig.exp_dance", "add_args", "run", "Fitness vs Dance differentiation (change 4)"),
    "icon-audit":    ("mapdig.icon_audit", "add_args", "run", "every tag/colour variant that renders to each class icon"),
    "choice-check":  ("mapdig.choice_check", "add_args", "run", "Choice among all legend rows per detection, scored by class"),
    "exp-anon":      ("mapdig.exp_anon", "add_args", "run", "legend names vs arbitrary codes on medical classes (change 6)"),
    "exp-repeat":    ("mapdig.exp_repeat", "add_args", "run", "repeat identical Choice calls to measure Jev flakiness"),
    "exp-vote":      ("mapdig.exp_vote", "add_args", "run", "repeat the Choice when unsure; adaptive vs full votes (change 7)"),
    "read-palette":  ("mapdig.palette", "add_args_read", "run_read", "Opus reads each legend symbol's minimal colour palette"),
    "palette-check": ("mapdig.palette", "add_args_check", "run_check", "how much of each icon / the map survives the colour mask"),
    "noise-summary": ("mapdig.noise_summary", "add_args", "run", "run-to-run spread of repeated searches (faded excluded)"),
    "runlog":        ("mapdig.runlog", "add_args", "run", "build the run-log page (one tab per run/change)"),
    "pilot-jev":     ("mapdig.pilot", "add_args", "run", "small Jev localisation pilot across magnifications"),
}

def main(argv=None):
    ap = argparse.ArgumentParser(prog="mapdig", description=__doc__)
    sub = ap.add_subparsers(dest="stage", required=True)
    for name, (mod, add, _, help_) in STAGES.items():
        p = sub.add_parser(name, help=help_)
        getattr(importlib.import_module(mod), add)(p)
    a = ap.parse_args(argv)
    mod, _, run, _ = STAGES[a.stage]
    getattr(importlib.import_module(mod), run)(a)

if __name__ == "__main__":
    main()

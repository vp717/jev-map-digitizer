"""TypeSafe Jev client for legend-symbol questions on map tiles, routed through the API cache."""
from mapdig.apicache import sha256_bytes

MODEL = "jev-1.14.0"
PRICE_IN = 0.042e-6   # $/input token (docs.typesafe.ai/models, checked 2026-11-19); output tokens free
IMAGE_HEADER = {"TypeSafe-Danger-Zone-Images": "true"}   # images and Box are opt-in ("Dreamer-ready")

def _symbol_phrase(label, legend_ref, use_label):
    return (f"the map symbol shown in this legend excerpt {legend_ref}, which the legend labels '{label}'"
            if use_label else f"the map symbol shown in this legend excerpt {legend_ref}")

PROMPTS = {   # versioned: changing the wording changes the cache key and must bump the version
    "v1": {
        "present": "Does `map` contain at least one instance of {symbol}? Only count symbols drawn exactly "
                   "like it (same shape and colour); ignore patches of plain background.",
        "where": "One instance in `map` of {symbol}.",
    },
}

LABEL_PROMPTS = {   # label association (stage jev-label); versioned like PROMPTS
    "label-v1": {
        "has": "`map` is a crop of a map centred on one drawn instance of {symbol}{mark}. Does that symbol at the "
               "centre have its own text label: a name printed for it, usually just below or beside it? Answer no "
               "if there is no text near it, or if the nearby text belongs to a different symbol, a street, an area "
               "or a house number.",
        "where": "The text label that belongs to the symbol at the centre of `map`: one box around all lines of "
                 "that label's text and nothing else.",
        "mark": {"none": "", "corners": " (marked by four small magenta corner brackets)"},
    },
    "label-v2": {   # v1's box landed on the symbol itself (20-28 of 31 boxes held the icon centre)
        "has": "`map` is a crop of a map centred on one drawn instance of {symbol}{mark}. Does that symbol at the "
               "centre have its own text label: a name printed for it, usually just below or beside it? Answer no "
               "if there is no text near it, or if the nearby text belongs to a different symbol, a street, an area "
               "or a house number.",
        "where": "In `map`, {symbol} is drawn at the centre{mark}. Find the name text printed for it. Box only the "
                 "letters of that name, all of its lines. Do not include the symbol itself, other symbols or any "
                 "other text.",
        "mark": {"none": "", "corners": " (marked by four small magenta corner brackets)"},
    },
    "label-v3": {   # mark "top": the icon sits a quarter from the top (v2's boxes stayed ~one label height too high)
        "has": "`map` is a crop of a map. One drawn instance of {symbol} is near the top of `map`, marked by four "
               "small magenta corner brackets. Does that marked symbol have its own text label: a name printed for "
               "it, usually just below or beside it? Answer no if there is no text near it, or if the nearby text "
               "belongs to a different symbol, a street, an area or a house number.",
        "where": "In `map`, {symbol} is drawn near the top, marked by four small magenta corner brackets. Find the "
                 "name text printed for that marked symbol. Box only the letters of that name, all of its lines. Do "
                 "not include the symbol itself, other symbols or any other text.",
        "mark": {"top": ""},
    },
}

GRID_PROMPTS = {   # idea 3 (stage jev-grid)
    "grid-v1": {
        "cell": "`map` is a map excerpt with a magenta grid drawn over it. Rows are labelled A-H down the left edge and "
                "columns 1-8 along the top, so each cell has a name such as C5. Is the centre of a drawn {symbol} "
                "inside grid cell {cell}? Answer yes only if the symbol's centre lies in that cell, not if only part "
                "of the symbol reaches into it.",
    },
}

BOX_PROMPTS = {   # idea 4 (stage jev-labelbox)
    "box-v1": {
        "q": "`map` is a crop of a map. At its centre one drawn {symbol} is marked by four small magenta corner "
             "brackets. Blue numbered boxes mark pieces of text near it. Which box holds the name printed for the "
             "marked symbol? Text that belongs to a street, an area, a house number or another symbol is not its name.",
        "box": "Box {i} holds the name printed for the marked symbol.",
        "none": "None of the numbered boxes holds a name printed for the marked symbol: it has no name, or its name "
                "is not boxed.",
    },
    "box-v2": {   # v1 rejected bus-stop names that are street names ("Albertstrasse")
        "q": "`map` is a crop of a map. At its centre one drawn {symbol} is marked by four small magenta corner "
             "brackets. Blue numbered boxes mark pieces of text near it. Which box holds the name printed for the "
             "marked symbol? Its name is printed in the same colour as the symbol, usually centred just below it; it "
             "may look like a street or place name (a bus stop is often named after its street). Text in a "
             "different colour, house numbers, and text clearly closer to another symbol are not its name.",
        "box": "Box {i} holds the name printed for the marked symbol.",
        "none": "None of the numbered boxes holds a name printed for the marked symbol: it has no name, or its name "
                "is not boxed.",
    },
}

class Jev:
    def __init__(self, cache, model=MODEL, prompt_version="v1", repeat=0):
        self.repeat = repeat   # run-level repeat number: cache key only, the request sent is unchanged
        from typesafe_sdk import TypeSafeClient
        self.client = TypeSafeClient(model=model, headers=IMAGE_HEADER)
        self.cache, self.model, self.pv = cache, model, prompt_version

    def present(self, tile_png: bytes, legend_png: bytes, label: str, use_label=True):
        """One Noul question only (stage-1 presence screening). Returns the cache entry."""
        from typesafe_sdk import Image, Noul
        p = PROMPTS[self.pv]
        request = {"model": self.model, "prompt_version": self.pv, "questions": ["present"],
                   "tile_sha256": sha256_bytes(tile_png), "legend_sha256": sha256_bytes(legend_png),
                   "label": label if use_label else None}
        if self.repeat:
            request["repeat"] = self.repeat

        def call():
            tile, legend = Image(tile_png), Image(legend_png)
            symbol = _symbol_phrase(label, str(legend), use_label)
            with self.client.attach_assets(legend):
                r = self.client.system_one(state={"map": tile},
                                           questions={"present": Noul(instructions=p["present"].format(symbol=symbol))},
                                           model=self.model)
            return r.model_dump(mode="json"), r.usage.model_dump(mode="json")

        return self.cache.get_or_call("typesafe", request, call)

    def present_batch(self, tile_png: bytes, legends, use_label=True):
        """One call, one map image, many legend excerpts: a Noul per (label, legend_png). Returns the cache entry.
        Answers are keyed q00, q01, ... in the order given."""
        from typesafe_sdk import Image, Noul
        p = PROMPTS[self.pv]
        request = {"model": self.model, "prompt_version": self.pv, "questions": "present_batch",
                   "tile_sha256": sha256_bytes(tile_png),
                   "legends": [[lab if use_label else None, sha256_bytes(b)] for lab, b in legends]}

        def call():
            tile = Image(tile_png)
            imgs = [Image(b) for _, b in legends]
            qs = {f"q{i:02d}": Noul(instructions=p["present"].format(symbol=_symbol_phrase(lab, str(img), use_label)))
                  for i, ((lab, _), img) in enumerate(zip(legends, imgs))}
            with self.client.attach_assets(imgs):
                r = self.client.system_one(state={"map": tile}, questions=qs, model=self.model)
            return r.model_dump(mode="json"), r.usage.model_dump(mode="json")

        return self.cache.get_or_call("typesafe", request, call)

    def which_symbol(self, crop_png: bytes, options, none_label="none of these", repeat=0):
        """Choice: which legend excerpt is drawn at the centre of `crop`? options: [(label, legend_png)].
        Adds a text option for 'none of these'. Returns the cache entry."""
        from typesafe_sdk import Choice, Image
        request = {"model": self.model, "prompt_version": self.pv, "questions": "which_symbol",
                   "crop_sha256": sha256_bytes(crop_png), "options": [[lab, sha256_bytes(b)] for lab, b in options],
                   "none": none_label}
        if self.repeat:   # cache-key only: the request sent to Jev is identical for every repeat
            request["repeat"] = f"run{self.repeat}-{repeat}"
        elif repeat:
            request["repeat"] = repeat

        def call():
            crop = Image(crop_png)
            criteria = {lab: Image(b) for lab, b in options}
            criteria[none_label] = "The centre of `crop` shows none of these symbols (background, text, or another symbol)."
            r = self.client.system_one(
                state={"crop": crop},
                questions={"which": Choice(instructions="Which of these legend symbols is drawn at the centre of `crop`?",
                                           criteria=criteria)},
                model=self.model)
            return r.model_dump(mode="json"), r.usage.model_dump(mode="json")

        return self.cache.get_or_call("typesafe", request, call)

    def present_and_where(self, tile_png: bytes, legend_png: bytes, label: str, use_label=True):
        """One call with two questions: Noul 'present?' and Box 'where?'. Returns the cache entry."""
        from typesafe_sdk import Box, Image, Noul
        p = PROMPTS[self.pv]
        request = {"model": self.model, "prompt_version": self.pv, "questions": ["present", "where"],
                   "tile_sha256": sha256_bytes(tile_png), "legend_sha256": sha256_bytes(legend_png),
                   "label": label if use_label else None}
        if self.repeat:
            request["repeat"] = self.repeat

        def call():
            tile, legend = Image(tile_png), Image(legend_png)
            symbol = _symbol_phrase(label, str(legend), use_label)
            with self.client.attach_assets(legend):
                r = self.client.system_one(
                    state={"map": tile},
                    questions={"present": Noul(instructions=p["present"].format(symbol=symbol)),
                               "where": Box(instructions=p["where"].format(symbol=symbol))},
                    model=self.model)
            return r.model_dump(mode="json"), r.usage.model_dump(mode="json")

        return self.cache.get_or_call("typesafe", request, call)

    def grid_cells(self, tile_png: bytes, legend_png: bytes, label: str, cells, version="grid-v1"):
        """Idea 3: one call, a Noul per grid cell: 'is the centre of the symbol inside cell <c>?'.
        cells: names such as 'C5' (row letter, column number). Answers keyed by cell name."""
        from typesafe_sdk import Image, Noul
        p = GRID_PROMPTS[version]
        request = {"model": self.model, "prompt_version": version, "questions": "grid_cells", "cells": list(cells),
                   "tile_sha256": sha256_bytes(tile_png), "legend_sha256": sha256_bytes(legend_png), "label": label}
        if self.repeat:
            request["repeat"] = self.repeat

        def call():
            tile, legend = Image(tile_png), Image(legend_png)
            symbol = _symbol_phrase(label, str(legend), True)
            qs = {c: Noul(instructions=p["cell"].format(symbol=symbol, cell=c)) for c in cells}
            with self.client.attach_assets(legend):
                r = self.client.system_one(state={"map": tile}, questions=qs, model=self.model)
            return r.model_dump(mode="json"), r.usage.model_dump(mode="json")

        return self.cache.get_or_call("typesafe", request, call)

    def which_fill(self, crop_png: bytes, options, version="fill-v1"):
        """Idea 5: Choice among legend fill swatches [(name, png)] + 'none' for the area outlined in magenta."""
        from typesafe_sdk import Choice, Image
        request = {"model": self.model, "prompt_version": version, "questions": "which_fill",
                   "crop_sha256": sha256_bytes(crop_png), "options": [[n, sha256_bytes(b)] for n, b in options]}
        if self.repeat:
            request["repeat"] = self.repeat

        def call():
            criteria = {n: Image(b) for n, b in options}
            criteria["none"] = "The outlined area is not painted with any of these fills: it is a road, path, line, text or symbol."
            r = self.client.system_one(
                state={"map": Image(crop_png)},
                questions={"which": Choice(instructions="`map` is a crop of a map with one area outlined in magenta. Which "
                                                        "of these legend fill colours is that area painted with?",
                                           criteria=criteria)},
                model=self.model)
            return r.model_dump(mode="json"), r.usage.model_dump(mode="json")

        return self.cache.get_or_call("typesafe", request, call)

    def which_box(self, crop_png: bytes, legend_png: bytes, label: str, n: int, version="box-v2"):
        """Idea 4: Choice among numbered candidate text boxes ('1'..'n') and 'none'. Returns the cache entry."""
        from typesafe_sdk import Choice, Image
        p = BOX_PROMPTS[version]
        request = {"model": self.model, "prompt_version": version, "questions": "which_box", "n": n,
                   "crop_sha256": sha256_bytes(crop_png), "legend_sha256": sha256_bytes(legend_png), "label": label}
        if self.repeat:
            request["repeat"] = self.repeat

        def call():
            crop, legend = Image(crop_png), Image(legend_png)
            symbol = _symbol_phrase(label, str(legend), True)
            criteria = {str(i): p["box"].format(i=i) for i in range(1, n + 1)}
            criteria["none"] = p["none"]
            with self.client.attach_assets(legend):
                r = self.client.system_one(state={"map": crop},
                                           questions={"which": Choice(instructions=p["q"].format(symbol=symbol), criteria=criteria)},
                                           model=self.model)
            return r.model_dump(mode="json"), r.usage.model_dump(mode="json")

        return self.cache.get_or_call("typesafe", request, call)

    def label_and_box(self, crop_png: bytes, legend_png: bytes, label: str, mark="none", version="label-v1"):
        """Noul 'does the centre symbol have its own text label?' + Box 'where is that label?'. Returns the cache entry."""
        from typesafe_sdk import Box, Image, Noul
        p = LABEL_PROMPTS[version]
        request = {"model": self.model, "prompt_version": version, "questions": ["has_label", "label_box"], "mark": mark,
                   "crop_sha256": sha256_bytes(crop_png), "legend_sha256": sha256_bytes(legend_png), "label": label}
        if self.repeat:
            request["repeat"] = self.repeat

        def call():
            crop, legend = Image(crop_png), Image(legend_png)
            symbol = _symbol_phrase(label, str(legend), True)
            with self.client.attach_assets(legend):
                r = self.client.system_one(
                    state={"map": crop},
                    questions={"has_label": Noul(instructions=p["has"].format(symbol=symbol, mark=p["mark"][mark])),
                               "label_box": Box(instructions=p["where"].format(symbol=symbol, mark=p["mark"][mark]))},
                    model=self.model)
            return r.model_dump(mode="json"), r.usage.model_dump(mode="json")

        return self.cache.get_or_call("typesafe", request, call)

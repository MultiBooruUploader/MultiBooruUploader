"""Scores -> tags. Pure Python: scores come in as a plain sequence.

- Hydra: each tag's own threshold from one of Hydra's presets (balanced, f1.0@0.1, is the
  export's tags.json; careful, moderate and strict are in hydra_presets.json, computed the same
  way from Hydra's calibration data) or one number from the settings; then, as Hydra's
  "inherit" mode, every chosen
  tag also adds every tag it implies (through chains), whatever that tag's own score, and an
  implied tag takes the higher of the two scores.
- WD v3: one threshold for general tags, one for characters.
- Only general, species, character and copyright tags; never ratings, artists, meta or lore.
- Tags in exclude_tags are dropped. The result is sorted by score, highest first.
"""
from __future__ import annotations

import json
import math
from collections.abc import Sequence
from pathlib import Path

SUGGESTED = frozenset({"general", "species", "character", "copyright"})
HYDRA_RATINGS = frozenset({"safe", "questionable", "explicit"})  # listed as general tags
WD_CATEGORIES = {0: "general", 3: "copyright", 4: "character", 9: "rating"}
PRESETS_FILE = Path(__file__).with_name("hydra_presets.json")


def norm(tag: str) -> str:
    """How tags are compared: case and underscores/spaces don't matter."""
    return tag.strip().lower().replace(" ", "_")


def _result(chosen: dict[int, float], names, categories) -> list[dict]:
    out = [{"name": names[i], "category": categories[i], "score": round(float(s), 4)}
           for i, s in chosen.items()]
    out.sort(key=lambda t: (-t["score"], t["name"]))
    return out


def load_presets(path: Path = PRESETS_FILE) -> dict[str, list[float]]:
    """{preset: one threshold per tag, in tags.json's order}; math.inf means never added."""
    data = json.loads(path.read_text(encoding="utf-8"))
    table = data["thresholds"]
    return {name: [math.inf if i is None else float(table[i]) for i in p["levels"]]
            for name, p in data["presets"].items()}


class HydraTags:
    def __init__(self, meta: dict, presets: dict[str, list[float]] | None = None):
        """meta: the export's tags.json. presets: load_presets(); without them, only
        "balanced" (tags.json's own thresholds) and single numbers work."""
        tags = meta["tags"]
        self.names = [t["name"] for t in tags]
        index = {n.lower(): i for i, n in enumerate(self.names)}
        self.categories = ["rating" if n.lower() in HYDRA_RATINGS else t["category"]
                           for n, t in zip(self.names, tags, strict=True)]
        # A missing threshold means the calibration never found a good one: never chosen.
        self.thresholds = [t["threshold"] if isinstance(t.get("threshold"), (int, float))
                           and math.isfinite(t["threshold"]) else math.inf for t in tags]
        self.implies = [[index[x.lower()] for x in t.get("implies", ()) if x.lower() in index]
                        for t in tags]
        self.presets = {**(presets or {}), "balanced": self.thresholds}
        if any(len(v) != len(self.names) for v in self.presets.values()):
            raise ValueError("the presets don't match the tag list")

    def choose(self, probs: Sequence[float], threshold: str | float = "balanced",
               exclude: Sequence[str] = ()) -> list[dict]:
        """threshold: a preset's name, or one number for every tag."""
        if len(probs) != len(self.names):
            raise ValueError("score count doesn't match the tag list")
        if isinstance(threshold, str):
            if threshold not in self.presets:
                raise ValueError("unknown preset")
            limits = self.presets[threshold]
            start = [i for i, p in enumerate(probs) if p >= limits[i]]
        else:
            start = [i for i, p in enumerate(probs) if p >= threshold]
        chosen: dict[int, float] = {}
        # Highest first, so an implied tag inherits the highest score among its sources.
        stack = sorted(start, key=lambda i: probs[i])
        scores = {i: float(probs[i]) for i in start}
        while stack:
            i = stack.pop()
            if i in chosen and chosen[i] >= scores[i]:
                continue
            chosen[i] = scores[i]
            for j in self.implies[i]:
                if scores.get(j, -1.0) < scores[i]:
                    scores[j] = max(scores[i], float(probs[j]))
                    stack.append(j)
        dropped = {norm(t) for t in exclude}
        keep = {i: s for i, s in chosen.items()
                if self.categories[i] in SUGGESTED and norm(self.names[i]) not in dropped}
        return _result(keep, self.names, self.categories)


class WdTags:
    def __init__(self, rows: Sequence[dict]):
        """rows: selected_tags.csv as dicts (name, category)."""
        self.names = [r["name"] for r in rows]
        self.categories = [WD_CATEGORIES.get(int(r["category"]), "other") for r in rows]

    def choose(self, probs: Sequence[float], general: float = 0.35, character: float = 0.85,
               exclude: Sequence[str] = ()) -> list[dict]:
        if len(probs) != len(self.names):
            raise ValueError("score count doesn't match the tag list")
        dropped = {norm(t) for t in exclude}
        chosen = {}
        for i, p in enumerate(probs):
            cat = self.categories[i]
            limit = general if cat == "general" else character if cat == "character" else None
            if limit is not None and p >= limit and norm(self.names[i]) not in dropped:
                chosen[i] = p
        return _result(chosen, self.names, self.categories)

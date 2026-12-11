"""Drug lexicon: surface forms (generic, brand, abbreviation, combination)
mapped to ingredient-level ontology concepts.

Matching is exact on word boundaries, case-insensitive. There is deliberately
no fuzzy matching: 'hydroxyzine' must never resolve to 'hydralazine'.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

from medguard.ontology import MedicationConcept


@dataclass(frozen=True)
class Mention:
    surface: str
    ingredient_ids: tuple[str, ...]
    start: int
    end: int


class Lexicon:
    def __init__(self, data: dict) -> None:
        self.meta = data.get("_meta", {})
        self.concepts: dict[str, MedicationConcept] = {}
        self.lookalikes: dict[str, list[str]] = {}
        self._surface: dict[str, tuple[str, ...]] = {}
        for ing in data["ingredients"]:
            c = MedicationConcept(
                id=ing["id"],
                name=ing["name"],
                rxcui=ing.get("rxcui"),
                dim=ing.get("dim", "mass"),
                strengths=ing.get("strengths", []),
                strength_unit=ing.get("strength_unit", "mg"),
                routes=ing.get("routes", []),
            )
            self.concepts[c.id] = c
            self.lookalikes[c.id] = ing.get("lookalike", [])
            for s in [ing["name"], *ing.get("brands", []), *ing.get("abbrev", [])]:
                self._surface[s.lower()] = (c.id,)
        for combo in data.get("combinations", []):
            self._surface[combo["brand"].lower()] = tuple(combo["ingredients"])
        forms = sorted(self._surface, key=len, reverse=True)
        self._pattern = re.compile(
            r"(?<![A-Za-z])(" + "|".join(re.escape(f) for f in forms) + r")(?![A-Za-z])",
            re.IGNORECASE,
        )

    # -- lookups ------------------------------------------------------------
    def resolve(self, name: str | None) -> tuple[str, ...]:
        """Exact resolution of a drug name to ingredient ids; () if unknown."""
        if not name:
            return ()
        key = name.strip().lower()
        if key in self._surface:
            return self._surface[key]
        # tolerate trailing salt / formulation words: "metoprolol succinate ER"
        mentions = self.find_mentions(name)
        if mentions:
            ids: list[str] = []
            for m in mentions:
                ids.extend(i for i in m.ingredient_ids if i not in ids)
            return tuple(ids)
        return ()

    def find_mentions(self, text: str) -> list[Mention]:
        return [Mention(m.group(0), self._surface[m.group(0).lower()], m.start(), m.end()) for m in self._pattern.finditer(text)]

    def concept(self, ingredient_id: str) -> MedicationConcept:
        return self.concepts[ingredient_id]

    def surface_forms(self, ingredient_id: str) -> list[str]:
        return [s for s, ids in self._surface.items() if ingredient_id in ids]


@lru_cache(maxsize=4)
def load_lexicon(path: str | None = None) -> Lexicon:
    if path:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    else:
        data = json.loads(resources.files("medguard.data").joinpath("lexicon.json").read_text(encoding="utf-8"))
    return Lexicon(data)

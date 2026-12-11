"""Fill RxNorm identifiers and marketed strengths into the seed lexicon.

Input: the RxNorm *Current Prescribable Content* release (public domain, no
licence needed). Download the zip from
https://www.nlm.nih.gov/research/umls/rxnorm/docs/rxnormfiles.html
and pass its path:

    python scripts/build_rxnorm_lexicon.py --zip RxNorm_full_prescribe_MMDDYYYY.zip

What it does, for every ingredient in src/medguard/data/lexicon.json:
  * rxcui      <- RXNCONSO row with SAB=RXNORM, TTY=IN and the same name
  * strengths  <- single-ingredient SCD names ("metformin hydrochloride 500 MG Oral Tablet")
  * brands     <- kept as curated; brand names found as TTY=BN are reported, not added
It writes a new lexicon file and a report of every change for review in a PR.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import zipfile
from pathlib import Path

# RXNCONSO.RRF columns (RxNorm technical documentation, section 12.5)
COLS = [
    "RXCUI", "LAT", "TS", "LUI", "STT", "SUI", "ISPREF", "RXAUI", "SAUI",
    "SCUI", "SDUI", "SAB", "TTY", "CODE", "STR", "SRL", "SUPPRESS", "CVF",
]  # fmt: skip
_STRENGTH = re.compile(r"(\d+(?:\.\d+)?)\s*(MG|MCG|UNT)\b")


def read_conso(lines: io.TextIOBase) -> list[dict[str, str]]:
    rows = []
    for rec in csv.reader(lines, delimiter="|", quoting=csv.QUOTE_NONE):
        if len(rec) < len(COLS):
            continue
        row = dict(zip(COLS, rec, strict=False))
        if row["SAB"] == "RXNORM" and row["SUPPRESS"] in ("", "N"):
            rows.append(row)
    return rows


def build(rows: list[dict[str, str]], lexicon: dict) -> tuple[dict, list[str]]:
    ingredients = {r["STR"].lower(): r["RXCUI"] for r in rows if r["TTY"] == "IN"}
    scd = [r["STR"] for r in rows if r["TTY"] == "SCD" and " / " not in r["STR"]]
    brands = {r["STR"].lower() for r in rows if r["TTY"] == "BN"}
    report = []
    for ing in lexicon["ingredients"]:
        name = ing["name"].lower()
        rxcui = ingredients.get(name)
        if rxcui and rxcui != ing.get("rxcui"):
            report.append(f"{name}: rxcui {ing.get('rxcui')} -> {rxcui}")
            ing["rxcui"] = rxcui
        elif not rxcui:
            report.append(f"{name}: NOT FOUND as TTY=IN - check spelling")
        found: set[float] = set()
        if ing.get("dim", "mass") == "mass":  # unit-dosed drugs (insulin) have no fixed strengths
            for s in scd:
                if s.lower().startswith(name + " "):
                    for value, unit in _STRENGTH.findall(s):
                        if unit == "MG":
                            v = float(value)
                            found.add(round(v * 1000, 3) if ing.get("strength_unit") == "mcg" else v)
        if found:
            new = sorted(found)
            if new != sorted(ing.get("strengths", [])):
                report.append(f"{name}: strengths {ing.get('strengths')} -> {new}")
                ing["strengths"] = new
        for b in ing.get("brands", []):
            if b.lower() not in brands:
                report.append(f"{name}: curated brand '{b}' not found as TTY=BN in this release")
    lexicon["_meta"]["version"] = "rxnorm-filled"
    lexicon["_meta"]["status"] = "rxcui and strengths filled from RxNorm Current Prescribable Content; review the report"
    return lexicon, report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--lexicon", default="src/medguard/data/lexicon.json")
    ap.add_argument("--out", default="src/medguard/data/lexicon.rxnorm.json")
    args = ap.parse_args()
    with zipfile.ZipFile(args.zip) as z:
        name = next(n for n in z.namelist() if n.endswith("RXNCONSO.RRF"))
        with z.open(name) as f:
            rows = read_conso(io.TextIOWrapper(f, encoding="utf-8"))
    lexicon = json.loads(Path(args.lexicon).read_text())
    lexicon, report = build(rows, lexicon)
    Path(args.out).write_text(json.dumps(lexicon, indent=2) + "\n")
    Path(args.out).with_suffix(".report.txt").write_text("\n".join(report) + "\n")
    print(f"wrote {args.out} ({len(report)} changes/notes)")


if __name__ == "__main__":
    main()

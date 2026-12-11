"""The RxNorm lexicon builder parses RXNCONSO rows correctly (tiny synthetic fixture)."""

from __future__ import annotations

import io
import json
from pathlib import Path

from scripts.build_rxnorm_lexicon import build, read_conso


def _row(rxcui, tty, s, sab="RXNORM"):
    cols = [rxcui, "ENG", "", "", "", "", "", "", "", "", "", sab, tty, rxcui, s, "0", "N", ""]
    return "|".join(cols) + "|"


def test_build_fills_rxcui_and_strengths():
    text = "\n".join(
        [
            _row("111", "IN", "metformin"),
            _row("222", "SCD", "metformin hydrochloride 500 MG Oral Tablet"),
            _row("223", "SCD", "metformin hydrochloride 750 MG Extended Release Oral Tablet"),
            _row("333", "IN", "levothyroxine"),
            _row("334", "SCD", "levothyroxine sodium 0.088 MG Oral Tablet"),
            _row("444", "BN", "Glucophage"),
            _row("999", "IN", "metformin", sab="OTHER"),
        ]
    )
    rows = read_conso(io.StringIO(text))
    lex = json.loads(Path("src/medguard/data/lexicon.json").read_text())
    out, report = build(rows, lex)
    by = {i["id"]: i for i in out["ingredients"]}
    assert by["metformin"]["rxcui"] == "111"
    assert by["metformin"]["strengths"] == [500.0, 750.0]
    assert by["levothyroxine"]["strengths"] == [88.0]  # MG converted to the mcg strength unit
    assert by["insulin_glargine"]["strengths"] == []
    assert any("NOT FOUND" in r for r in report)

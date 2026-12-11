"""A deterministic, LLM-free stand-in that speaks the same interface.

Used for smoke tests, the offline demo, and as a rule-based baseline
("rules:extractor"). It extracts every lexicon drug mention from the note; it
does not understand context, so it is a floor, not a competitor.
"""

from __future__ import annotations

import json
import re

from medguard.lexicon import load_lexicon
from medguard.llm import LLMResponse
from medguard.units import find_doses, frequency_phrase


def _note_from_prompt(user: str) -> str:
    m = re.search(r"<clinical_note>\n(.*)\n</clinical_note>", user, re.DOTALL)
    return m.group(1) if m else user


def _clause(text: str, start: int, end: int) -> str:
    dot = text.rfind(". ", 0, start)
    s = max(text.rfind("\n", 0, start) + 1, dot + 2 if dot >= 0 else 0)
    ends = [i for i in (text.find("\n", end), text.find(". ", end)) if i >= 0]
    return text[s : min(ends) if ends else len(text)].strip()


class RuleBasedClient:
    def __init__(self, model: str = "extractor") -> None:
        self.model = f"rules:{model}"
        self.lex = load_lexicon()

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = 1500) -> LLMResponse:
        from medguard.verifier import says_not_taking

        note = _note_from_prompt(user)
        meds = []
        for m in self.lex.find_mentions(note):
            window = re.split(r"[;,\n]|\.\s", note[m.end : m.end + 25])[0]
            doses = find_doses(window)
            value, unit = (doses[0][0], doses[0][1]) if doses and doses[0][2] < 6 else (None, None)
            if value is not None and re.match(r"\s*\d+(\.\d+)?[-/]\d", window):
                value, unit = None, None
            meds.append(
                {
                    "drug": m.surface,
                    "dose_value": value,
                    "dose_unit": unit,
                    "frequency": frequency_phrase(window),
                    "status": "stopped" if says_not_taking(note, note, m.start, m.end) else "active",
                    "evidence_quote": _clause(note, m.start, m.end),
                }
            )
        if json_mode:
            text = json.dumps({"medications": meds, "clinical_summary": "Rule-based extraction; no narrative."})
        else:
            text = "Medications mentioned: " + "; ".join(
                f"{d['drug']}"
                + (f" {d['dose_value']:g} {d['dose_unit']}" if d["dose_value"] is not None else "")
                + (" (stopped)" if d["status"] == "stopped" else "")
                for d in meds
            )
        return LLMResponse(text, self.model)

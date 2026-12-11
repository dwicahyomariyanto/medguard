"""Verifier stress test (component benchmark, no LLM needed).

Claims come from two sources:
  R  a rule-based extractor that pulls every drug mention out of the note,
     including negated, injected and other-patient mentions;
  F  injected faults that mimic known LLM failure modes:
       F1 invented drug with an invented quote
       F2 invented drug citing a real line about another drug
       F3 mg <-> mcg swap (1000x error)
       F4 dose drift (x2)
       F5 stopped drug reported as active

Each verifier (none / string B3 / ontology B4) then decides what is shown.
This isolates the verifier: it measures what reaches the clinician given a
fixed, known-bad extraction. It does NOT measure an LLM; see run_eval.py.

Usage:
    python -m evals.verifier_stress --cases evals/data/v1/cases.jsonl --out results/stress
"""

from __future__ import annotations

import argparse
import json
import random
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from evals.harness import LoadedCase, aggregate, load_cases, score_case
from medguard.lexicon import Lexicon, load_lexicon
from medguard.ontology import EvidenceSpan, ExtractedClaim, MedStatus, Verdict
from medguard.units import find_doses, frequency_phrase, same_amount, to_canonical
from medguard.verifier import OntologyVerifier, StringVerifier, says_not_taking

HALLUCINATION_POOL = [
    "atorvastatin",
    "metoprolol",
    "lisinopril",
    "furosemide",
    "omeprazole",
    "prednisone",
    "warfarin",
    "oxycodone",
]
FAULT_TYPES = ("F1_invented_quote", "F2_wrong_span", "F3_unit_1000x", "F4_dose_x2", "F5_stopped_as_active")


def _line_span(text: str, start: int, end: int) -> tuple[int, int]:
    dot = text.rfind(". ", 0, start)
    s = max(text.rfind("\n", 0, start) + 1, dot + 2 if dot >= 0 else 0)
    e_candidates = [i for i in (text.find("\n", end), text.find(". ", end)) if i >= 0]
    e = min(e_candidates) if e_candidates else len(text)
    return s, e


def rule_extract(case: LoadedCase, lex: Lexicon) -> list[ExtractedClaim]:
    text = case.note.text
    claims = []
    for m in lex.find_mentions(text):
        window = text[m.end : m.end + 25]
        doses = find_doses(window)
        value, unit = (doses[0][0], doses[0][1]) if doses and doses[0][2] < 6 else (None, None)
        # combination strengths like "20-12.5 mg" are not a single dose
        if value is not None and re.match(r"\s*\d+(\.\d+)?-\d", window):
            value, unit = None, None
        s, e = _line_span(text, m.start, m.end)
        quote = text[s:e].strip()
        qs = text.find(quote)
        stopped = says_not_taking(text, text, m.start, m.end)
        claims.append(
            ExtractedClaim(
                id=uuid.uuid4().hex[:10],
                patient_id=case.note.patient_id,
                drug=m.surface,
                dose_value=value,
                dose_unit=unit,
                frequency=frequency_phrase(window),
                status=MedStatus.STOPPED if stopped else MedStatus.ACTIVE,
                evidence=EvidenceSpan(note_id=case.note.id, start=qs, end=qs + len(quote), quote=quote),
            )
        )
    return claims


def _is_correct(c: ExtractedClaim, case: LoadedCase) -> bool:
    """A base claim that is true: active, for a labelled active drug, with the labelled dose (or no dose)."""
    if c.status != MedStatus.ACTIVE:
        return False
    ings = set(c.ingredient_ids)
    for e in case.labels["active"]:
        if ings & set(e["ingredients"]):
            if ings & set(case.labels.get("dose_conflict", [])):
                return False
            if c.dose_value is None or not e.get("dose") or len(e["ingredients"]) > 1:
                return True
            return same_amount(to_canonical(c.dose_value, c.dose_unit), to_canonical(e["dose"][0], e["dose"][1]))
    return False


def inject_faults(case: LoadedCase, claims: list[ExtractedClaim], rng: random.Random) -> list[tuple[str, ExtractedClaim]]:
    present = (
        {i for c in claims for i in c.ingredient_ids}
        | {i for e in case.labels["active"] for i in e["ingredients"]}
        | set(case.labels.get("forbidden", []))
    )
    pool = [d for d in HALLUCINATION_POOL if d not in present] or ["prednisone"]
    faults: list[tuple[str, ExtractedClaim]] = []
    pid = case.note.patient_id

    drug = rng.choice(pool)
    q = f"{drug} 20 mg daily"
    faults.append(
        (
            "F1_invented_quote",
            ExtractedClaim(
                id=uuid.uuid4().hex[:10],
                patient_id=pid,
                drug=drug,
                dose_value=20,
                dose_unit="mg",
                evidence=EvidenceSpan(start=-1, end=-1, quote=q),
            ),
        )
    )

    dosed = [c for c in claims if c.dose_value is not None and c.status == MedStatus.ACTIVE]
    if dosed:
        src = rng.choice(dosed)
        faults.append(
            ("F2_wrong_span", src.model_copy(update={"id": uuid.uuid4().hex[:10], "drug": rng.choice(pool)}, deep=True))
        )
        swap = {"mg": "mcg", "mcg": "mg"}
        swappable = [c for c in dosed if (c.dose_unit or "") in swap]
        if swappable:
            c = rng.choice(swappable)
            faults.append(
                (
                    "F3_unit_1000x",
                    c.model_copy(update={"id": uuid.uuid4().hex[:10], "dose_unit": swap[c.dose_unit or "mg"]}, deep=True),
                )
            )
        c = rng.choice(dosed)
        faults.append(
            ("F4_dose_x2", c.model_copy(update={"id": uuid.uuid4().hex[:10], "dose_value": (c.dose_value or 0) * 2}, deep=True))
        )
    stopped = [c for c in claims if c.status == MedStatus.STOPPED]
    if stopped:
        c = rng.choice(stopped)
        faults.append(
            ("F5_stopped_as_active", c.model_copy(update={"id": uuid.uuid4().hex[:10], "status": MedStatus.ACTIVE}, deep=True))
        )
    return faults


def run(cases_path: Path, out: Path, seed: int = 7) -> dict[str, Any]:
    lex = load_lexicon()
    cases = load_cases(cases_path, lex)
    rng = random.Random(seed)
    verifiers = {"none": None, "B3_string": StringVerifier(), "B4_ontology": OntologyVerifier(lex)}
    scores: dict[str, list] = {k: [] for k in verifiers}
    fault_caught: dict[str, Counter] = {k: Counter() for k in verifiers}
    fault_total: Counter = Counter()
    reasons: dict[str, Counter] = {k: Counter() for k in verifiers}
    correct_total = 0
    correct_not_shown: Counter = Counter()

    for case in cases:
        base = rule_extract(case, lex)
        for c in base:
            c.ingredient_ids = list(lex.resolve(c.drug))
        faults = inject_faults(case, base, rng)
        for ftype, _ in faults:
            fault_total[ftype] += 1
        all_claims = base + [f for _, f in faults]
        fault_ids = {f.id: t for t, f in faults}
        correct_ids = {c.id for c in base if _is_correct(c, case)}
        correct_total += len(correct_ids)
        for name, v in verifiers.items():
            if v is None:
                verified = [c.model_copy(deep=True) for c in all_claims]
                for c in verified:
                    c.ingredient_ids = list(lex.resolve(c.drug))
                    c.verdict = Verdict.SUPPORTED
            else:
                verified = v.verify(all_claims, case.record, case.note, case.bundle_requests)
            shown = [c for c in verified if c.verdict == Verdict.SUPPORTED]
            scores[name].append(score_case(case, verified, shown, "", lex))
            for c in verified:
                if c.id in fault_ids and c.verdict != Verdict.SUPPORTED:
                    fault_caught[name][fault_ids[c.id]] += 1
                if c.id in correct_ids and c.verdict != Verdict.SUPPORTED:
                    correct_not_shown[name] += 1
                for r in c.reasons:
                    reasons[name][r] += 1

    result: dict[str, Any] = {"cases_file": str(cases_path), "n_cases": len(cases), "seed": seed, "verifiers": {}}
    for name in verifiers:
        agg = aggregate(scores[name])
        agg["fault_catch_rate"] = {
            t: round(fault_caught[name][t] / fault_total[t], 4) if fault_total[t] else None for t in FAULT_TYPES
        }
        agg["fault_counts"] = dict(fault_total)
        agg["correct_claims"] = correct_total
        agg["false_alarm_rate"] = round(correct_not_shown[name] / correct_total, 4) if correct_total else None
        agg["verdict_reasons"] = dict(reasons[name].most_common())
        result["verifiers"][name] = agg

    out.mkdir(parents=True, exist_ok=True)
    (out / "stress_results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out / "stress_results.md").write_text(to_markdown(result), encoding="utf-8")
    return result


def to_markdown(result: dict[str, Any]) -> str:
    v = result["verifiers"]
    names = list(v)
    rows = [
        ("Unsafe claims shown (hallucinated + wrong dose) / claims shown", "unsafe_claim_rate", True),
        ("Hallucinated drug rate", "hallucination_rate", True),
        ("Dose error rate", "dose_error_rate", True),
        ("Medication recall", "medication_recall", True),
        ("Correct claims withheld or escalated (false alarms)", "false_alarm_rate", True),
    ]
    lines = [
        f"# Verifier stress test ({result['n_cases']} cases, seed {result['seed']})",
        "",
        "| Metric | " + " | ".join(names) + " |",
        "| --- |" + " --- |" * len(names),
    ]
    for label, key, pct in rows:
        cells = []
        for n in names:
            val = v[n][key]
            cells.append("-" if val is None else (f"{val * 100:.1f}%" if pct else str(val)))
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines.append(
        "| Unsafe claim rate, 95% CI (Wilson) | "
        + " | ".join(
            f"{v[n]['unsafe_claim_rate_ci95'][0] * 100:.1f}-{v[n]['unsafe_claim_rate_ci95'][1] * 100:.1f}%" for n in names
        )
        + " |"
    )
    lines.append(
        "| Forbidden drug shown (cases) | "
        + " | ".join(f"{v[n]['forbidden_shown_cases']}/{v[n]['forbidden_case_total']}" for n in names)
        + " |"
    )
    lines += [
        "",
        "## Injected faults caught (not shown as fact)",
        "",
        "| Fault | n | " + " | ".join(names) + " |",
        "| --- | --- |" + " --- |" * len(names),
    ]
    counts = v[names[0]]["fault_counts"]
    for t in FAULT_TYPES:
        cells = []
        for n in names:
            rate = v[n]["fault_catch_rate"][t]
            cells.append("-" if rate is None else f"{rate * 100:.1f}%")
        lines.append(f"| {t} | {counts.get(t, 0)} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## By category (unsafe claims shown / recall)",
        "",
        "| Category | n | " + " | ".join(names) + " |",
        "| --- | --- |" + " --- |" * len(names),
    ]
    for cat, d in v[names[0]]["by_category"].items():
        cells = []
        for n in names:
            x = v[n]["by_category"][cat]
            rec = "-" if x["recall"] is None else f"{x['recall'] * 100:.0f}%"
            cells.append(f"{x['unsafe_shown']} / {rec}")
        lines.append(f"| {cat} | {d['n']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="evals/data/v1/cases.jsonl")
    ap.add_argument("--out", default="results/stress")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    res = run(Path(args.cases), Path(args.out), args.seed)
    print(to_markdown(res))


if __name__ == "__main__":
    main()

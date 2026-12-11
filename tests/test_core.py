"""Units, lexicon, FHIR parsing, redaction."""

from __future__ import annotations

from medguard.ontology import MedStatus
from medguard.redact import redact
from medguard.units import dimension, find_doses, frequency_per_day, same_amount, to_canonical


def test_mass_conversion_and_1000x_detection():
    assert to_canonical(50, "mcg") == (0.05, "mg")
    assert to_canonical(0.05, "mg") == (0.05, "mg")
    assert same_amount(to_canonical(125, "mcg"), to_canonical(0.125, "mg"))
    assert not same_amount(to_canonical(50, "mcg"), to_canonical(50, "mg"))


def test_unit_dimensions():
    assert dimension("mg") == "mass"
    assert dimension("Units") == "unit"
    assert dimension("tablet") is None


def test_find_doses_and_frequency():
    assert [(v, u) for v, u, _, _ in find_doses("metformin 1000mg BID, Synthroid 88 µg")] == [(1000, "mg"), (88, "mcg")]
    assert frequency_per_day("BID") == 2
    assert frequency_per_day("once weekly") == 1 / 7
    assert frequency_per_day("qhs") == 1


def test_lexicon_resolves_brand_combo_abbrev(lex):
    assert lex.resolve("Glucophage") == ("metformin",)
    assert lex.resolve("HCTZ") == ("hydrochlorothiazide",)
    assert set(lex.resolve("Zestoretic")) == {"lisinopril", "hydrochlorothiazide"}
    assert lex.resolve("metoprolol succinate ER") == ("metoprolol",)


def test_lexicon_never_fuzzy_matches_lookalikes(lex):
    assert lex.resolve("hydroxyzine") == ("hydroxyzine",)
    assert lex.resolve("hydralazine") == ("hydralazine",)
    assert lex.resolve("hydroxazine") == ()  # misspelling -> unknown, never a guess
    assert lex.resolve("Celexa") == ("citalopram",)
    assert lex.resolve("Celebrex") == ("celecoxib",)


def test_fhir_parsing_links_and_tablet_doses(record):
    by_id = {r.id: r for r in record.medication_requests}
    assert by_id["mr1"].ingredient_ids == ["metformin"]
    assert by_id["mr1"].dose.value == 500 and by_id["mr1"].dose.unit == "mg"  # 1 tablet x 500 MG
    assert by_id["mr1"].frequency_per_day == 2
    assert set(by_id["mr3"].ingredient_ids) == {"lisinopril", "hydrochlorothiazide"}
    assert by_id["mr3"].dose.unit == "tablet"  # combination: count kept, not converted
    assert by_id["mr4"].status == MedStatus.STOPPED
    assert all(r.patient_id == "p1" for r in record.medication_requests)


def test_redaction_removes_pii_but_keeps_doses():
    text = (
        "Jonas Albers, tel +49 151 23456789, jonas@example.org, DOB 12.04.1961, KV-123456789. Metformin 1000 mg BID, BP 132/80."
    )
    out = redact(text, ["Jonas Albers"])
    for pii in ["Jonas Albers", "23456789", "jonas@example.org", "12.04.1961", "123456789"]:
        assert pii not in out
    assert "1000 mg" in out and "132/80" in out

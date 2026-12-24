import json

import pytest

from clinical_ai.engine import DATA, Engine, load_patients, patient_facts
from clinical_ai.vocabulary import load


@pytest.fixture(scope="module")
def engine():
    return Engine.load()


def test_test_names_are_not_in_training():
    known = {n.lower() for c in load() for n in (c.label, *c.names)}
    held_out = {n.lower() for c in load() for n in c.held_out}
    assert not known & held_out


def test_note_status_and_units(engine):
    facts = {f["concept"]: f for f in engine.read_note(
        "Has HTN. Denies chest pain or fever. Family history: father had a stroke. Glucose 10 mmol/L, creatinine 150 umol/L.")["facts"]}
    assert facts["htn"]["status"] == "present"
    assert facts["cp"]["status"] == facts["fever"]["status"] == "absent"
    assert facts["stroke"]["status"] == "family"
    assert facts["glucose"]["value"] == 180 and facts["glucose"]["converted"]
    assert facts["creat"]["value"] == pytest.approx(1.7)


def test_impossible_lab_value_is_not_used(engine):
    patient = {"id": 1, "age": 30, "gender": "Male", "note": "Glucose 9500 mg/dL."}
    assert patient_facts(engine, patient)["labs"] == {}


def test_unknown_words_are_reported_not_ignored(engine):
    parsed = engine.understand("asthmatic men with purple elephants")
    assert [u["text"] for u in parsed["unsure"]] == ["purple elephants"]


def test_exclusion_changes_the_result(engine):
    patients = [patient_facts(engine, p) for p in load_patients()]
    both = {p["id"] for p in engine.search("hypertension", patients)["patients"]}
    without = {p["id"] for p in engine.search("hypertension not on losartan", patients)["patients"]}
    assert without < both


def test_saved_metrics_meet_the_bar():
    metrics = json.loads((DATA / "metrics.json").read_text())
    new = metrics["matching"]["new_names"]
    assert new["trained_encoder"]["top1"] > new["character_tfidf"]["top1"]
    assert metrics["search"]["semantic"]["precision_at_10"] > 1.5 * metrics["search"]["keyword_bm25"]["precision_at_10"]
    assert metrics["monitor"]["false_alarms"] <= 0.01 * metrics["monitor"]["clean_feed_checks"]


@pytest.mark.parametrize("phrase, excluded", [
    ("not taking losartan", True), ("not on losartan", True), ("without losartan", True), ("not currently taking losartan", True),
    ("no losartan", True), ("except losartan", True), ("taking losartan", False), ("on losartan", False),
    ("with no fever but taking losartan", False), ("not on aspirin or losartan", True)])
def test_exclusion_wording(engine, phrase, excluded):
    rules = engine.understand("hypertension " + phrase)["rules"]
    assert [r["exclude"] for r in rules if r.get("concept") == "losartan"] == [excluded]
    assert [r["exclude"] for r in rules if r.get("concept") == "htn"] == [False]


def test_saved_facts_are_up_to_date(engine):
    saved = json.loads((DATA.parents[1] / "docs" / "demo" / "patients.json").read_text())
    assert saved == [patient_facts(engine, p) for p in load_patients()], "Run python -m clinical_ai.export_demo"


def test_overview_matches_the_records():
    from clinical_ai.export_demo import OUT, revenue
    saved = json.loads((OUT / "revenue.json").read_text())
    assert saved == revenue(), "Run python -m clinical_ai.export_demo"
    paid = saved["bills"]["columns"].index("paid")
    assert round(sum(row[paid] for row in saved["bills"]["rows"]), 2) == 13353632.74
    assert len(saved["claims"]["rows"]) == 1500

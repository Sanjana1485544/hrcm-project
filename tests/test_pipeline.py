"""Checks that need neither Django nor Docker."""
import pandas as pd
import pytest

from analytics import load_query, query_names
from generate_outcomes import build_database, score
from medical_records.synthetic import END_DATE, generate


@pytest.fixture(scope="module")
def pipeline():
    data, inflated = generate()
    claims, bills, predictions, metrics = score(data)
    return data, inflated, claims, bills, metrics, build_database(data, bills, predictions)


def test_generator_is_deterministic():
    assert generate(patients=50, claims=20, billings=20) == generate(patients=50, claims=20, billings=20)


def test_records_are_consistent(pipeline):
    data = pipeline[0]
    patients = {p["id"] for p in data["Patient"]}
    assert len({p["email"] for p in data["Patient"]}) == len(patients)
    assert len({p["phone_number"] for p in data["Patient"]}) == len(patients)
    for name, rows in data.items():
        assert all(row.get("patient_id", 1) in patients for row in rows), name
    assert all(0 <= b["amount_paid"] <= b["total_amount"] for b in data["Billing"])
    assert all(a["status"] != "Completed" or a["appointment_date"].date() <= END_DATE for a in data["Appointment"])


@pytest.mark.parametrize("name", query_names())
def test_query_returns_rows(pipeline, name):
    frame = pd.read_sql_query(load_query(name), pipeline[-1])
    assert len(frame) and not frame.isna().any().any()


def test_sql_matches_pandas(pipeline):
    _, _, claims, bills, _, connection = pipeline
    denial = pd.read_sql_query(load_query("denial_rate"), connection).iloc[0, 0]
    assert denial == pytest.approx(100 * (1 - claims["approved"].mean()), abs=0.051)
    monthly = pd.read_sql_query(load_query("monthly_revenue"), connection)
    assert monthly["billed"].sum() == pytest.approx(bills["total_amount"].sum(), abs=len(monthly))


def test_model_beats_majority_baseline(pipeline):
    models = pipeline[4]["models"]
    assert models["logistic_regression"]["roc_auc"] > 0.75
    assert models["logistic_regression"]["accuracy"] > models["majority_baseline"]["accuracy"]


def test_anomaly_flags(pipeline):
    inflated, bills = pipeline[1], pipeline[3]
    flagged = bills[bills["is_flagged"]]
    assert len(flagged) == 45
    assert flagged["total_amount"].min() > bills["total_amount"].median()
    assert len(set(flagged["id"]) & inflated) >= 0.7 * len(inflated)

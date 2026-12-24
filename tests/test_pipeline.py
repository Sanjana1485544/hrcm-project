"""Checks that need neither Django nor Docker."""
import pandas as pd
import pytest

from analytics import load_query, query_names
from generate_outcomes import build_database, score
from medical_records.synthetic import END_DATE, generate
from ml.billing_anomaly import flag_bills


@pytest.fixture(scope="module")
def pipeline():
    data, inflated = generate()
    claims, bills, predictions, metrics = score(data)
    return data, inflated, claims, bills, metrics, build_database(data, bills, predictions)


def test_generator_is_deterministic():
    assert generate(patients=50, claims=20) == generate(patients=50, claims=20)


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


def test_linked_claims_catch_every_inflated_bill(pipeline):
    """Size alone misses some. A bill ten times its own claim stands out once the two are linked."""
    inflated, bills = pipeline[1], pipeline[3]
    assert inflated <= set(bills.loc[bills["is_flagged"], "id"])
    assert len(set(bills.loc[flag_bills(bills)[1], "id"]) & inflated) < len(inflated)


def test_the_cycle_happens_in_order(pipeline):
    data = pipeline[0]
    bills = {b["id"]: b for b in data["Billing"]}
    visits = {a["id"]: a for a in data["Appointment"]}
    for claim in data["InsuranceClaim"]:
        bill = bills[claim["bill_id"]]
        assert visits[bill["appointment_id"]]["appointment_date"].date() < bill["bill_date"] < claim["claim_date"]
        assert claim["claim_amount"] < bill["total_amount"] and claim["patient_id"] == bill["patient_id"]
    received = {}
    for payment in data["Payment"]:
        received[payment["bill_id"]] = received.get(payment["bill_id"], 0) + payment["amount"]
        assert payment["payment_date"] > bills[payment["bill_id"]]["bill_date"]
    assert all(b["amount_paid"] == pytest.approx(received.get(b["id"], 0)) for b in bills.values())

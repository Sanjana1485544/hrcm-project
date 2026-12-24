"""Write the data files used by the browser app:  python -m clinical_ai.export_demo"""
import base64
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.claims_model import denial_threshold, explain_parameters

from . import engine as e
from .encoder import BUCKETS, DIM
from . import pipeline, scans, vision
from .quality import FEED_LABS, SITES
from .vocabulary import CHILDREN

OUT = Path(__file__).resolve().parents[1] / "docs" / "demo"


def revenue():
    """Visits, bills and claims as compact rows, with the month as a position in `months`."""
    read = lambda name: pd.read_csv(OUT.parents[1] / "data" / f"{name}.csv")
    visits, bills, claims = read("Appointment"), read("Billing"), read("InsuranceClaim")
    claims = claims.join(read("Patient").set_index("id")["age"], on="patient_id")
    dates = [visits["appointment_date"], bills["bill_date"], claims["claim_date"]]
    months = sorted(set(bills["bill_date"].str[:7]) | set(claims["claim_date"].str[:7]))
    for frame, date in zip((visits, bills, claims), dates):
        frame["month"] = date.str[:7].map({m: i for i, m in enumerate(months)})
    visits = visits.dropna(subset=["month"]).astype({"month": int})

    def table(frame, **columns):
        return {"columns": list(columns), "rows": json.loads(frame[list(columns.values())].to_json(orient="values"))}

    return {
        "months": months,
        "visits": table(visits, month="month", purpose="purpose", status="status"),
        "bills": table(bills, id="id", month="month", amount="total_amount", paid="amount_paid", flagged="is_flagged"),
        "claims": table(claims, id="id", month="month", amount="claim_amount", age="age", preAuth="has_pre_auth",
                        hospital="hospital_type", insurer="provider", approved="approved"),
    }


def main():
    engine = e.Engine.load()
    saved = np.load(e.DATA / "encoder.npz")
    claims = pd.read_csv(OUT.parents[1] / "insurance_claims.csv")
    model = {
        "buckets": BUCKETS, "dim": DIM, "scale": float(saved["scale"]),
        "weights": base64.b64encode(saved["weights"].tobytes()).decode(),
        "concepts": [{"id": c.id, "kind": c.kind, "system": c.system, "code": c.code, "label": c.label,
                      "names": c.names} for c in engine.concepts.values()],
        "children": CHILDREN, "sure": e.SURE, "stop": sorted(e.STOP), "generic": sorted(e.GENERIC), "inner": sorted(e.INNER),
        "negators": e.NEGATORS, "labs": e.LABS, "over": e.OVER, "under": e.UNDER,
        "sites": SITES, "feedLabs": FEED_LABS,
        "claims": {**explain_parameters(claims), **denial_threshold(claims)},
        "metrics": json.loads((e.DATA / "metrics.json").read_text()),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "model.json").write_text(json.dumps(model, separators=(",", ":")))
    cnn = scans.load()
    advanced = {
        "cnn": {k: base64.b64encode(v.astype("<f4").tobytes()).decode() for k, v in cnn.w.items()},
        "chars": vision.CHARS, "sureCharacter": vision.SURE_CHARACTER, "form": vision.FORM,
        "messages": pipeline.messages(engine),
        "newNames": [[n, c.id] for c in engine.concepts.values() for n in c.held_out],
        "related": [c.related for c in engine.concepts.values()],
    }
    (OUT / "advanced.json").write_text(json.dumps(advanced, separators=(",", ":")))
    patients = [e.patient_facts(engine, p) for p in e.load_patients()]
    (OUT / "patients.json").write_text("[\n" + ",\n".join(json.dumps(p) for p in patients) + "\n]\n")
    (OUT / "revenue.json").write_text(json.dumps(revenue(), separators=(",", ":")))
    print({k: v for k, v in model["claims"].items() if not isinstance(v, dict)})


if __name__ == "__main__":
    main()

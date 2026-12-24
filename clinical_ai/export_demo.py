"""Write the data files used by the browser app:  python -m clinical_ai.export_demo"""
import base64
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from analytics.revenue_cycle import journeys, overview
from medical_records.synthetic import MODEL_ORDER, table_name
from ml.claims_model import denial_threshold, explain_parameters

from . import engine as e
from .encoder import BUCKETS, DIM
from . import pipeline, scans, vision
from .quality import FEED_LABS, SITES
from .vocabulary import CHILDREN

OUT = Path(__file__).resolve().parents[1] / "docs" / "demo"


def revenue():
    """The same answers the live API gives, worked out from the CSV files with the same SQL."""
    connection = sqlite3.connect(":memory:")
    for name in [*MODEL_ORDER, "ClaimPrediction"]:
        pd.read_csv(OUT.parents[1] / "data" / f"{name}.csv").to_sql(table_name(name), connection, index=False)

    def run(sql, params=()):
        cursor = connection.execute(sql.replace("%s", "?"), params)
        return [c[0] for c in cursor.description], cursor.fetchall()

    return overview(run), journeys(run)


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
    cycle, bills = revenue()
    (OUT / "revenue.json").write_text(json.dumps(cycle, separators=(",", ":")))
    (OUT / "bills.json").write_text(json.dumps(bills, separators=(",", ":")))
    print({k: v for k, v in model["claims"].items() if not isinstance(v, dict)})


if __name__ == "__main__":
    main()

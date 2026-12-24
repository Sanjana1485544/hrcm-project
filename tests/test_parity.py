"""The browser engine must give the same answers as the Python engine."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from clinical_ai import corpus, quality
from clinical_ai.engine import Engine
from ml.claims_model import build, features

DEMO = Path(__file__).resolve().parents[1] / "docs" / "demo"
SCRIPT = """
const E = require(process.argv[1] + '/engine.js'), fs = require('fs');
const e = new E(JSON.parse(fs.readFileSync(process.argv[1] + '/model.json')));
const i = JSON.parse(fs.readFileSync(0));
console.log(JSON.stringify({
  ranks: i.phrases.map(p => e.rank(p)), notes: i.notes.map(n => e.readNote(n)), questions: i.questions.map(q => e.understand(q)),
  alerts: i.feeds.map(f => e.checkFeed(f, 20)), risks: i.claims.map(c => e.claimRisk(c).risk)}));
"""
QUESTIONS = [
    "diabetic women over 50 with a1c above 8 not on insulin", "heart attack patients on blood thinners",
    "sugar disease between 40 and 60", "elderly men with weak heart, no swelling", "wheezing kids with purple elephants",
    "high glucose or low hemoglobin", "LDL > 160 and chest tightness", "people without covid under 30",
    "high blood pressure not taking losartan", "asthma, not currently taking albuterol"]


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_browser_engine_matches_python():
    engine = Engine.load()
    phrases = [n for c in engine.concepts.values() for n in c.held_out]
    notes = [p["note"] for p in corpus.build(engine.concepts, count=80, seed=77, names="unseen")]
    notes.append("Mrs. Asha Rao, MRN 44521, seen 12/03/2026, call +91 00000 12345. Glucose 11.2 mmol/L, creatinine 150 umol/L.")
    base = quality.make_feed(seed=3)
    feeds = [base] + [quality.break_feed(base, f, "Central", "glucose", 20) for f in quality.FAULTS]
    table = pd.read_csv(DEMO.parents[1] / "insurance_claims.csv")
    claims = [{"amount": r.claim_amount, "age": r.patient_age, "preAuth": bool(r.has_pre_auth),
               "hospital": r.hospital_type, "insurer": r.provider} for r in table.head(50).itertuples()]
    run = subprocess.run(["node", "-e", SCRIPT, str(DEMO)], text=True, capture_output=True, check=True, input=json.dumps(
        {"phrases": phrases, "notes": notes, "questions": QUESTIONS, "feeds": feeds, "claims": claims}))
    js = json.loads(run.stdout)

    for phrase, theirs in zip(phrases, js["ranks"]):
        ours = engine.rank(phrase)
        assert [c for c, _ in ours] == [c for c, _ in theirs], phrase
        assert np.allclose([s for _, s in ours], [s for _, s in theirs], atol=1e-6)
    assert [engine.read_note(n) for n in notes] == js["notes"]
    assert [engine.understand(q) for q in QUESTIONS] == js["questions"]
    strip = lambda alerts: [(a["site"], a["lab"], a["kind"]) for a in alerts]  # noqa: E731
    assert [strip(quality.check_feed(f, 20)) for f in feeds] == [strip(a) for a in js["alerts"]]
    fitted = build().fit(features(table), table["approved"])
    assert np.allclose(1 - fitted.predict_proba(features(table.head(50)))[:, 1], js["risks"], atol=2e-3)

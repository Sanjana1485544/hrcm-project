"""Vision, pipeline, study and trend checks, in Python and in the browser port."""
import json
import random
import shutil
import subprocess

import numpy as np
import pytest

from clinical_ai import pipeline, quality, scans, study, vision
from clinical_ai.engine import DATA, Engine

from test_parity import DEMO

SCRIPT = """
const E = require(process.argv[1] + '/engine.js'), A = require(process.argv[1] + '/advanced.js'), fs = require('fs');
const load = f => JSON.parse(fs.readFileSync(process.argv[1] + '/' + f)), adv = load('advanced.json');
const e = new E(load('model.json')), i = JSON.parse(fs.readFileSync(0)), reader = new A.Reader(adv);
const pages = i.pages.map(p => { const r = reader.read(Uint8Array.from(Buffer.from(p.data, 'base64')), p.h, p.w); return {lines: r.lines, private: r.private, tilt: r.tilt, weak: r.weak}; });
const run = (safe, at) => { const p = new A.Pipeline(e, adv.messages, safe); while (p.at + 1 < at) p.step(); if (at) { p.crash(); p.restart(); } while (!p.done) p.step(); return {ready: p.ready(), clean: p.work.clean.length, bad: p.work.quarantine.length, repeated: p.repeated()}; };
const rows = i.study, w = A.weights(rows, [0, 1, 2]);
console.log(JSON.stringify({pages, safe: run(true, 0), crashed: run(true, 137), unsafe: run(false, 137), adjusted: A.change(rows, w), simple: A.change(rows, rows.map(() => 1)),
  balance: A.imbalance(rows, w), trend: i.feeds.map(f => A.checkTrend(f, 20))}));
"""


@pytest.fixture(scope="module")
def engine():
    return Engine.load()


@pytest.fixture(scope="module")
def pages():
    """Damaged reports in the generator's fonts, or None where those fonts are missing."""
    rng, out = random.Random(8), []
    for level in ("clean", "all together"):
        lines, private, labs = scans.report(rng)
        out.append((lines, private, labs, scans.damage(scans.draw(lines, "Liberation Mono"), rng, **scans.LEVELS[level])))
    return out


def test_crash_and_restart_loses_and_repeats_nothing(engine):
    source = pipeline.messages(engine)
    clean = pipeline.create()
    pipeline.run(clean, engine, source)
    broken = pipeline.create()
    with pytest.raises(pipeline.Crash):
        pipeline.run(broken, engine, source, crash_at=137)
    assert broken.execute("SELECT position FROM checkpoint").fetchone() == (100,)
    pipeline.run(broken, engine, source)
    assert pipeline.counts(broken) == pipeline.counts(clean)
    assert broken.execute("SELECT * FROM ready").fetchall() == clean.execute("SELECT * FROM ready").fetchall()
    traced = pipeline.trace(clean, clean.execute("SELECT record FROM clean WHERE converted = 1").fetchone()[0])
    assert traced["raw_unit"] != "" and traced["raw_value"] != traced["value"]


def test_adjusting_recovers_the_true_effect():
    result = study.estimate(study.simulate(n=6000, seed=2))
    assert result["simple"] > 0 > result["truth"]
    assert result["adjusted"] == pytest.approx(result["truth"], abs=0.05)
    data = study.simulate(n=6000, seed=2)
    assert max(map(abs, study.imbalance(data["x"], data["b"], study.weights(data["x"], data["b"])))) < 0.1


def test_trend_check_sees_slow_change():
    feed = quality.make_feed(seed=3)
    assert len(quality.check_trend(feed, 20)) <= 1  # about 1 in 130 healthy feeds alarms
    alerts = quality.check_trend(quality.creep(feed, "North", "glucose", 20, 0.25), 20)
    assert ("North", "glucose") in [(a["site"], a["lab"]) for a in alerts]


def test_saved_metrics():
    m = json.loads((DATA / "metrics.json").read_text())
    assert m["recovery"]["safe_identical"] == m["recovery"]["crashes"]
    assert all(v["wrong_without_warning"] == 0 for v in m["scans"].values())


@pytest.mark.skipif(not shutil.which("fc-match") or "Liberation" not in subprocess.run(
    ["fc-match", "Liberation Mono"], capture_output=True, text=True).stdout, reason="Needs the Liberation Mono font")
@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_vision_and_browser_agree(engine, pages):
    import base64
    cnn, ours = scans.load(), []
    for lines, private, _, gray in pages:
        page = vision.read_page(cnn, gray)
        ours.append(page)
        text = "\n".join(page["lines"])
        assert vision.edit_distance(text, "\n".join(lines)) < 0.03 * len(text)
        assert len(page["private"]) == 5
    data = study.simulate(n=500, seed=4)
    rows = [{"x": x, "b": int(b), "time": t, "happened": bool(h)} for x, b, t, h in
            zip(data["x"].tolist(), data["b"], data["time"].tolist(), data["happened"])]
    feeds = [quality.creep(quality.make_feed(seed=s), "South", "creatinine", 20, 0.2) for s in (1, 2, 3)]
    payload = {"pages": [{"h": g.shape[0], "w": g.shape[1], "data": base64.b64encode(g.tobytes()).decode()} for *_, g in pages],
               "study": rows, "feeds": feeds}
    out = subprocess.run(["node", "-e", SCRIPT, str(DEMO)], input=json.dumps(payload), capture_output=True, text=True, check=True).stdout
    js = json.loads(out)
    for a, b in zip(ours, js["pages"]):
        assert a["lines"] == b["lines"] and [list(p) for p in a["private"]] == b["private"]
        assert a["tilt"] == pytest.approx(b["tilt"])
    source = pipeline.messages(engine)
    db = pipeline.create()
    pipeline.run(db, engine, source)
    ready = [{"lab": k, "records": n, "typical": t} for k, n, t in db.execute("SELECT * FROM ready ORDER BY lab")]
    assert js["safe"] == js["crashed"]
    assert [(r["lab"], r["records"]) for r in js["safe"]["ready"]] == [(r["lab"], r["records"]) for r in ready]
    assert np.allclose([r["typical"] for r in js["safe"]["ready"]], [r["typical"] for r in ready], atol=0.011)  # halves round differently
    assert js["unsafe"]["repeated"] > js["safe"]["repeated"] == 0
    w = study.weights(data["x"], data["b"])
    assert js["adjusted"] == pytest.approx(study.risk_change(data, w), abs=1e-6)
    assert np.allclose(js["balance"], study.imbalance(data["x"], data["b"], w), atol=1e-6)
    assert [[(a["site"], a["lab"]) for a in f] for f in js["trend"]] == [[(a["site"], a["lab"]) for a in quality.check_trend(f, 20)] for f in feeds]

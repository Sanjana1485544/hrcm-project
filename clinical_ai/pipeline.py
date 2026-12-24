"""A small raw -> clean -> ready pipeline in SQLite that survives crashes.

raw         every message exactly as it arrived, keyed by its position in the source
clean       one row per lab record, with standard names and units; newer versions replace older
quarantine  messages that cannot be trusted, with the reason
ready       one summary row per lab, rebuilt from clean

Each batch and its checkpoint are saved in one transaction, so after a crash the batch is
either fully saved or not saved at all. `safe=False` shows what goes wrong without that.
"""
import random
import sqlite3
from statistics import median

from .corpus import UNITS
from .engine import LABS

SITES = ["North", "Central", "South"]
TYPICAL = {"a1c": 6.2, "glucose": 112, "creat": 1.0, "hgb": 13.4, "ldl": 108, "potassium": 4.3, "tsh": 2.3}
SCHEMA = """
CREATE TABLE raw (position INTEGER PRIMARY KEY, site TEXT, record TEXT, version INT, patient TEXT, name TEXT, value REAL, unit TEXT);
CREATE TABLE clean (record TEXT, version INT, patient TEXT, lab TEXT, value REAL, position INT, converted INT);
CREATE TABLE quarantine (position INTEGER, reason TEXT);
CREATE TABLE ready (lab TEXT PRIMARY KEY, records INT, typical REAL);
CREATE TABLE checkpoint (id INTEGER PRIMARY KEY CHECK (id = 1), position INT);
INSERT INTO checkpoint VALUES (1, 0);
"""


class Crash(RuntimeError):
    pass


def messages(engine, count=600, seed=4):
    """Lab messages with planted repeats, corrections, odd units, missing patients and impossible values."""
    rng, out = random.Random(seed), []
    while len(out) < count:
        lab = rng.choice(list(TYPICAL))
        m = {"site": rng.choice(SITES), "record": f"R{len(out) + 1:04d}", "version": 1, "patient": f"P{rng.randint(1, 200):03d}",
             "name": rng.choice(engine.concepts[lab].names), "value": round(TYPICAL[lab] * rng.uniform(0.8, 1.3), 2), "unit": UNITS[lab]}
        chance = rng.random()
        if chance < 0.05 and LABS[lab][5]:
            unit, factor = next(iter(LABS[lab][5].items()))
            m["value"], m["unit"] = round(m["value"] / factor, 2), unit
        elif chance < 0.08:
            m["patient"] = None
        elif chance < 0.11:
            m["value"] = 99999.0
        elif chance < 0.13:
            m["name"] = "XQ panel 7"
        out.append(m)
        if rng.random() < 0.05:
            out.append(dict(m))
        elif rng.random() < 0.04:
            out.append({**m, "version": 2, "value": round(m["value"] * 1.02, 2)})
    return [{"position": i + 1, **m} for i, m in enumerate(out[:count])]


def clean(engine, m):
    """Return (row, None) or (None, reason)."""
    if not m["patient"]:
        return None, "No patient"
    lab, score = engine.rank(m["name"], 1)[0]
    if score < 0.75 or lab not in LABS:
        return None, "Unknown test name"
    _, low, high, _, _, conversions = LABS[lab]
    factor = conversions.get(m["unit"].lower(), 1.0)
    value = round(m["value"] * factor, 2)
    if not low <= value <= high:
        return None, "Impossible value"
    return {"record": m["record"], "version": m["version"], "patient": m["patient"], "lab": lab, "value": value,
            "position": m["position"], "converted": int(factor != 1.0)}, None


def create(path=":memory:"):
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript(SCHEMA)
    return db


def run(db, engine, source, batch=50, crash_at=None, safe=True):
    """Process everything after the checkpoint. `crash_at` stops halfway through that message's batch."""
    start = db.execute("SELECT position FROM checkpoint").fetchone()[0]
    for i in range(start, len(source), batch):
        rows = source[i:i + batch]
        if safe:
            db.execute("BEGIN")
        for m in rows:
            if crash_at == m["position"]:
                if safe:
                    db.execute("ROLLBACK")
                raise Crash(f"Stopped at message {crash_at}")
            save(db, engine, m, safe)
        db.execute("UPDATE checkpoint SET position = ?", (rows[-1]["position"],))
        if safe:
            db.execute("COMMIT")
    summarise(db)


def save(db, engine, m, safe):
    db.execute("INSERT OR IGNORE INTO raw VALUES (:position, :site, :record, :version, :patient, :name, :value, :unit)", m)
    row, reason = clean(engine, m)
    if reason:
        db.execute("INSERT INTO quarantine VALUES (?, ?)", (m["position"], reason))
        return
    if safe:
        old = db.execute("SELECT version FROM clean WHERE record = ?", (row["record"],)).fetchone()
        if old and old[0] >= row["version"]:
            return  # a repeat of something already stored
        db.execute("DELETE FROM clean WHERE record = ?", (row["record"],))
    db.execute("INSERT INTO clean VALUES (:record, :version, :patient, :lab, :value, :position, :converted)", row)


def summarise(db):
    groups = {}
    for lab, value in db.execute("SELECT lab, value FROM clean"):
        groups.setdefault(lab, []).append(value)
    db.execute("BEGIN")
    db.execute("DELETE FROM ready")
    db.executemany("INSERT INTO ready VALUES (?, ?, ?)", [(k, len(v), round(median(v), 2)) for k, v in sorted(groups.items())])
    db.execute("COMMIT")


def counts(db):
    return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("raw", "clean", "quarantine")} | {
        "repeated_records": db.execute("SELECT COUNT(*) - COUNT(DISTINCT record) FROM clean").fetchone()[0]}


def trace(db, record):
    """Follow one clean value back to the message it came from."""
    lab, value, position, converted = db.execute("SELECT lab, value, position, converted FROM clean WHERE record = ?", (record,)).fetchone()
    raw = db.execute("SELECT site, name, value, unit, version FROM raw WHERE position = ?", (position,)).fetchone()
    return {"lab": lab, "value": value, "converted": bool(converted), "position": position,
            **dict(zip(("site", "name", "raw_value", "raw_unit", "version"), raw))}

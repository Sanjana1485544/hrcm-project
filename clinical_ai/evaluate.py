"""Measure every model and write clinical_ai/data/metrics.json.

    python -m clinical_ai.evaluate

Held-out names were never used for training, thresholds or lookup.
"""
import difflib
import json
import math
import random
from collections import Counter

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from . import corpus, learn, pipeline, quality, study
from .encoder import add_typo
from .engine import DATA, SURE, Engine, patient_facts, words
from .vocabulary import CHILDREN


class CharacterMatcher:
    """Baseline: character n-gram TF-IDF, with no learning from synonyms."""
    def __init__(self, engine):
        self.model = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 4))
        self.table = self.model.fit_transform([n for n, _ in engine.names])
        self.owner = engine.owner

    def rank(self, phrase, limit=3):
        best = {}
        for cid, s in zip(self.owner, (self.table @ self.model.transform([phrase]).T).toarray()[:, 0]):
            best[cid] = max(best.get(cid, -1), float(s))
        return sorted(best.items(), key=lambda i: (-i[1], i[0]))[:limit]


def edit_rank(engine, phrase, limit=3):
    best = {}
    for name, cid in engine.names:
        s = difflib.SequenceMatcher(None, phrase.lower(), name.lower()).ratio()
        best[cid] = max(best.get(cid, 0), s)
    return sorted(best.items(), key=lambda i: (-i[1], i[0]))[:limit]


def matching(engine):
    rng = np.random.default_rng(99)
    sets = {
        "new_names": [(n, c.id) for c in engine.concepts.values() for n in c.held_out],
        "typos": [(add_typo(n, rng), c.id) for c in engine.concepts.values() for n in c.names if len(n) >= 6],
    }
    characters = CharacterMatcher(engine)
    methods = {"edit_distance": lambda p: edit_rank(engine, p), "character_tfidf": characters.rank, "trained_encoder": engine.rank}
    out = {}
    for name, cases in sets.items():
        out[name] = {"cases": len(cases)}
        for method, rank in methods.items():
            ranked = [([c for c, _ in rank(p)], truth) for p, truth in cases]
            out[name][method] = {"top1": np.mean([r[0] == t for r, t in ranked]).item(),
                                 "top3": np.mean([t in r for r, t in ranked]).item()}
        tops = [(engine.rank(p, 1)[0], t) for p, t in cases]
        sure = [(c == t) for (c, s), t in tops if s >= SURE]
        out[name]["automatic"] = {"share": len(sure) / len(cases), "correct": float(np.mean(sure))}
    return out


def reading(engine, patients):
    tp = fp = fn = wrong_status = excluded = 0
    lab_right = lab_total = 0
    for p in patients:
        found = patient_facts(engine, p)
        got, truth = set(found["present"]), set(p["truth"]["present"])
        tp, fp, fn = tp + len(got & truth), fp + len(got - truth), fn + len(truth - got)
        not_theirs = (set(p["truth"]["absent"]) | set(p["truth"]["family"])) - truth
        excluded += len(not_theirs)
        wrong_status += len(got & not_theirs)
        lab_total += len(p["truth"]["labs"])
        lab_right += sum(found["labs"].get(k) == v for k, v in p["truth"]["labs"].items())
    precision, recall = tp / (tp + fp), tp / (tp + fn)
    return {"notes": len(patients), "precision": precision, "recall": recall, "f1": 2 * precision * recall / (precision + recall),
            "denied_or_family": excluded, "denied_or_family_mistaken": wrong_status, "lab_values_correct": lab_right / lab_total}


class Bm25:
    def __init__(self, texts, k=1.5, b=0.75):
        self.docs = [Counter(w for w, _, _ in words(t)) for t in texts]
        self.k, self.b = k, b
        self.size = np.array([sum(d.values()) for d in self.docs])
        self.df = Counter(w for d in self.docs for w in d)

    def scores(self, query):
        n, total = len(self.docs), np.zeros(len(self.docs))
        for w, _, _ in words(query):
            idf = math.log(1 + (n - self.df[w] + 0.5) / (self.df[w] + 0.5))
            tf = np.array([d[w] for d in self.docs])
            total += idf * tf * (self.k + 1) / (tf + self.k * (1 - self.b + self.b * self.size / self.size.mean()))
        return total


def searching(engine, patients):
    """One query per held-out name. Relevant means the patient really has it, per the answer key."""
    facts = [patient_facts(engine, p) for p in patients]
    bm25 = Bm25([p["note"] for p in patients])
    rows = {"keyword_bm25": [], "semantic": [], "semantic_with_one_click": []}
    asked = queries = 0
    for concept in engine.concepts.values():
        if concept.kind == "lab":
            continue
        wanted = {concept.id, *CHILDREN.get(concept.id, [])}
        relevant = {p["id"] for p in patients if wanted & set(p["truth"]["present"])}
        if len(relevant) < 5:
            continue
        for query in concept.held_out:
            queries += 1

            def grade(ids):
                ids = list(ids)
                hits = [i in relevant for i in ids]
                p10 = sum(hits[:10]) / 10
                cut = hits[:len(relevant)]
                return p10, sum(cut) / len(relevant)

            scores = bm25.scores(query)
            order = [i for i in np.argsort(-scores, kind="stable") if scores[i] > 0]
            rows["keyword_bm25"].append(grade(patients[i]["id"] for i in order))
            result = engine.search(query, facts)
            answered = grade(p["id"] for p in result["patients"]) if not result["unsure"] else (0, 0)
            rows["semantic"].append(answered)
            if result["unsure"]:
                # The app offers the closest concepts; count it if the right one is offered.
                asked += 1
                offered = [o["concept"] for u in result["unsure"] for o in u["options"]]
                if concept.id in offered:
                    rule = {"type": "concept", "concept": concept.id, "exclude": False}
                    answered = grade(p["id"] for p in facts if engine.matches(rule, p))
            rows["semantic_with_one_click"].append(answered)
    out = {"queries": queries, "asked_for_help": asked}
    for name, values in rows.items():
        out[name] = {"precision_at_10": float(np.mean([v[0] for v in values])), "r_precision": float(np.mean([v[1] for v in values]))}
    return out


def monitoring(trials=60):
    rng = random.Random(2024)
    day, clean_alerts, faults = 20, 0, {}
    for t in range(trials):
        clean_alerts += len(quality.check_feed(quality.make_feed(seed=1000 + t), day))
    for fault in quality.FAULTS:
        caught = others = 0
        for t in range(trials):
            lab = rng.choice([k for k, v in quality.FEED_LABS.items() if fault != "units" or v[3]])
            site = rng.choice(quality.SITES)
            alerts = quality.check_feed(quality.break_feed(quality.make_feed(seed=5000 + t), fault, site, lab, day, t), day)
            hit = [a for a in alerts if (a["site"], a["lab"], a["kind"]) == (site, lab, fault)]
            caught += bool(hit)
            others += len(alerts) - len(hit)
        faults[fault] = {"trials": trials, "caught": caught, "other_alerts": others}
    feeds = trials * len(quality.SITES) * len(quality.FEED_LABS)
    return {"clean_feed_checks": feeds, "false_alarms": clean_alerts, "faults": faults}


def slow_changes(trials=100):
    """Slow drifts over five days: the daily check alone against the daily check plus the trend check."""
    rng, day = random.Random(7), 20
    out = {"trials": trials, "false_alarms": 0, "clean_feed_checks": trials * len(quality.SITES) * len(quality.FEED_LABS)}
    for t in range(trials):
        out["false_alarms"] += len(quality.check_trend(quality.make_feed(seed=9000 + t), day))
    for size in (0.1, 0.2):
        daily = both = 0
        for t in range(trials):
            site, lab = rng.choice(quality.SITES), rng.choice(list(quality.FEED_LABS))
            feed = quality.creep(quality.make_feed(seed=20000 + t), site, lab, day, size)
            # The daily check gets a fair chance on every one of the five days.
            seen = any((a["site"], a["lab"]) == (site, lab) and a["kind"] == "drift" for d in range(day - 4, day + 1) for a in quality.check_feed(feed, d))
            daily += seen
            both += seen or any((a["site"], a["lab"]) == (site, lab) for a in quality.check_trend(feed, day))
        out[f"{size:.0%}"] = {"daily_check": daily, "with_trend_check": both}
    return out


def recovery(engine, crashes=40):
    """Crash at random points, restart, and compare with a run that never crashed."""
    source, rng = pipeline.messages(engine), random.Random(3)

    def finish(safe, crash_at):
        db = pipeline.create()
        if crash_at:
            try:
                pipeline.run(db, engine, source, crash_at=crash_at, safe=safe)
            except pipeline.Crash:
                pass
        pipeline.run(db, engine, source, safe=safe)
        return pipeline.counts(db), db.execute("SELECT * FROM ready ORDER BY lab").fetchall()

    perfect, points = finish(True, None), [rng.randint(2, len(source)) for _ in range(crashes)]
    points = [p for p in points if (p - 1) % 50] or [27]
    safe = [finish(True, p) == perfect for p in points]
    unsafe = [finish(False, p) == finish(False, None) for p in points]
    return {"messages": len(source), "crashes": len(points), "safe_identical": sum(safe), "unsafe_identical": sum(unsafe), **perfect[0]}


def main():
    engine = Engine.load()
    metrics = {
        "concepts": len(engine.concepts), "threshold": SURE,
        "matching": matching(engine),
        "reading_known_names": reading(engine, corpus.build(engine.concepts, seed=101)),
        "reading_new_names": reading(engine, corpus.build(engine.concepts, seed=102, names="unseen")),
        "search": searching(engine, corpus.build(engine.concepts)),
        "monitor": monitoring(),
        "slow_changes": slow_changes(),
        "recovery": recovery(engine),
        "study": study.evaluate(),
        "review": learn.review_queue(engine),
        "learning": learn.experiment(),
        "scans": json.loads((DATA / "scan_metrics.json").read_text()),
    }
    (DATA / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps(metrics, indent=1))


if __name__ == "__main__":
    main()

"""Synthetic clinical notes with an answer key.

`names="known"` writes notes with training names plus typos. `names="unseen"` writes them
with held-out names, to test reading on wording the model has never met.
"""
import random

from medical_records.synthetic import generate

from .encoder import add_typo

MEDICINE = {"t2dm": ["metformin", "insulin"], "t1dm": ["insulin"], "htn": ["lisinopril", "losartan", "amlodipine"],
            "hld": ["atorva"], "cad": ["aspirin", "atorva"], "mi": ["aspirin", "atorva"], "hf": ["furosemide"],
            "afib": ["warfarin", "apixaban"], "dvt": ["warfarin", "apixaban"], "stroke": ["aspirin"],
            "asthma": ["albuterol", "pred"], "copd": ["albuterol", "pred"], "dep": ["sertraline"], "anx": ["sertraline"],
            "hypo": ["levo"], "gerd": ["omep"], "ra": ["pred"]}
OLDER = {"htn": 5, "t2dm": 4, "hld": 4, "cad": 2, "mi": 1.5, "hf": 1.5, "afib": 1.5, "ckd": 2, "stroke": 1, "copd": 1.5, "osteo": 3}
ANY = {"t1dm": .6, "asthma": 2, "pna": 1, "tb": .6, "dep": 2, "anx": 2, "migraine": 1.5, "epi": .7, "hypo": 1.5, "anemia": 1.5,
       "gerd": 2, "ra": .8, "uti": 1, "obesity": 2, "dvt": .7, "covid": 1}
SYMPTOMS = ["cp", "sob", "fever", "cough", "fatigue", "dizzy", "edema"]


class _Random:
    """Give add_typo the two methods it needs from a standard random.Random."""
    def __init__(self, rng):
        self.choice, self.integers = rng.choice, rng.randrange


def labs_for(rng, conditions):
    values = {
        "a1c": rng.gauss(8.2, 1.3) if {"t1dm", "t2dm"} & conditions else rng.gauss(5.4, 0.35),
        "glucose": rng.gauss(190, 45) if {"t1dm", "t2dm"} & conditions else rng.gauss(98, 12),
        "creat": rng.gauss(2.4, 0.7) if "ckd" in conditions else rng.gauss(0.95, 0.15),
        "hgb": rng.gauss(9.6, 0.9) if "anemia" in conditions else rng.gauss(14, 1),
        "ldl": rng.gauss(158, 20) if "hld" in conditions else rng.gauss(104, 18),
        "potassium": rng.gauss(4.3, 0.4),
        "tsh": rng.gauss(8.5, 2) if "hypo" in conditions else rng.gauss(2.2, 0.7),
    }
    limits = {"a1c": 4.2, "glucose": 62, "creat": 0.5, "hgb": 7, "ldl": 45, "potassium": 3, "tsh": 0.3}
    likely = [k for k, c in (("a1c", {"t1dm", "t2dm"}), ("creat", {"ckd"}), ("hgb", {"anemia"}), ("ldl", {"hld"}),
                             ("tsh", {"hypo"})) if c & conditions]
    chosen = list(dict.fromkeys(likely + rng.sample(list(values), 2)))[:3]
    return {k: round(max(limits[k], values[k]), 0 if k in ("glucose", "ldl") else 1) for k in chosen}


UNITS = {"a1c": "%", "glucose": "mg/dL", "creat": "mg/dL", "hgb": "g/dL", "ldl": "mg/dL", "potassium": "mmol/L", "tsh": "mIU/L"}


def join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def build(concepts, count=600, seed=11, names="known"):
    rng = random.Random(seed)
    people = generate()[0]["Patient"][:count]

    def say(cid, plain=False):
        concept = concepts[cid]
        if names == "unseen":
            return rng.choice(concept.held_out)
        text = rng.choice(concept.names)
        return add_typo(text, _Random(rng)) if not plain and rng.random() < 0.08 else text

    patients = []
    for person in people:
        weights = {k: v * (max(0.1, (person["age"] - 25) / 35)) for k, v in OLDER.items()} | ANY
        conditions = []
        for _ in range(rng.choice([1, 2, 2, 3])):
            pick = rng.choices(list(weights), list(weights.values()))[0]
            if pick not in conditions and not (pick in ("t1dm", "t2dm") and {"t1dm", "t2dm"} & set(conditions)):
                conditions.append(pick)
        drugs = []
        for condition in conditions:
            if condition in MEDICINE and rng.random() < 0.85:
                drug = rng.choice(MEDICINE[condition])
                if drug not in drugs:
                    drugs.append(drug)
        symptoms = rng.sample(SYMPTOMS, 3)
        labs = labs_for(rng, set(conditions))
        absent = {symptoms[2]}
        noun = "woman" if person["gender"] == "Female" else "man"
        parts = [rng.choice([f"{person['age']} year old {noun} with {join([say(c) for c in conditions])}.",
                             f"{person['age']}yo {noun}, known {join([say(c) for c in conditions])}, here for review."]),
                 rng.choice(["Reports {} and {}. Denies {}.", "Complains of {} and {}. No {}."]).format(*map(say, symptoms))]
        if rng.random() < 0.35:
            other = rng.choice([c for c in ("mi", "pna", "dvt", "stroke", "tb", "uti") if c not in conditions])
            parts.append(f"No evidence of {say(other)}.")
            absent.add(other)
        relative = None
        if rng.random() < 0.4:
            relative = rng.choice([c for c in ("mi", "t2dm", "stroke", "htn", "asthma") if c not in conditions])
            parts.append(f"Family history: {rng.choice(['father', 'mother'])} had {say(relative)}.")
        if drugs:
            parts.append(f"{rng.choice(['Current medications', 'Taking'])}: {', '.join(say(d) for d in drugs)}.")
        parts.append(", ".join(f"{say(k, plain=True)} {v:g} {UNITS[k]}".replace(" %", "%") for k, v in labs.items()) + ".")
        patients.append({"id": person["id"], "age": person["age"], "gender": person["gender"], "note": " ".join(parts),
                         "truth": {"present": sorted({*conditions, *drugs, *symptoms[:2]}), "absent": sorted(absent),
                                   "family": [relative] if relative else [], "labs": labs}})
    return patients

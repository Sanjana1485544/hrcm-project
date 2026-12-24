"""Concept matching, note reading and patient search. engine.js is a port of this file."""
import json
import re
from pathlib import Path

import numpy as np

from .encoder import Encoder
from .vocabulary import CHILDREN, load

DATA = Path(__file__).parent / "data"
SURE = 0.75  # below this a person is asked; chosen on validation names, see evaluate.py

STOP = set("""a an the and or of in on at to for with without is are was were be been has have had having who whose
that this these those his her their he she they it as by from into about than then also not no denies denied never
patient patients people person persons show find list all any me give get which what taking takes take using use
history reports report reported complains presents started continue continues current currently today daily twice
mg ml tablet once visit follow up review plan family father mother brother sister known recent recently since years
year old man woman men women male female males females over under above below between older younger aged age least
more less greater high low elevated reduced normal test tests result results level levels level's when doctor clinic
stable well good advised some suffering suffers evidence negative excluding except but however cannot can does do did adult adults
prescribed treated diagnosed ago weeks week months month days day new here seen exam unremarkable""".split())
# Too vague to mean anything alone, so a phrase made only of these is never matched by similarity.
GENERIC = set("""disease disorder infection attack pain blood sugar heart lung kidney failure chronic acute syndrome
problem pressure condition illness medication medications medicine medicines drug drugs pill pills chest head brain
body bone leg feet foot stomach trouble bad serum plasma raised raise attacks recurrent severe side one two type
urine joint joints weight energy time times lots very""".split())
INNER = {"of", "in", "the", "is", "too", "to", "for", "not", "a", "that", "since", "low", "high", "level", "test"}
NEGATORS = ("no evidence of", "negative for", "not taking", "not on", "ruled out for", "denies", "denied", "without",
            "excluding", "except", "never had", "not", "no")
SCOPE_END = re.compile(r"[.;:\n]|\b(but|however|with|who|reports|presents|plan"
                       r"|(?<!not )(?<!not currently )taking|(?<!not )currently)\b")

# lab: (unit, plausible low, plausible high, low cut-off, high cut-off, {other unit: multiplier})
LABS = {
    "a1c": ("%", 3, 20, 4.0, 6.5, {}),
    "glucose": ("mg/dL", 20, 1000, 70, 180, {"mmol/l": 18.0}),
    "creat": ("mg/dL", 0.1, 20, 0.5, 1.3, {"umol/l": 1 / 88.4}),
    "hgb": ("g/dL", 3, 25, 12.0, 17.5, {"g/l": 0.1}),
    "ldl": ("mg/dL", 10, 500, 40, 130, {"mmol/l": 38.67}),
    "potassium": ("mmol/L", 1.5, 10, 3.5, 5.1, {}),
    "tsh": ("mIU/L", 0.005, 150, 0.4, 4.5, {}),
}
PRIVATE = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    ("phone", re.compile(r"(?<!\w)\+?\d[\d -]{8,}\d")),
    ("record number", re.compile(r"\b(?:MRN|UHID)[:# ]*\d+", re.I)),
    ("date", re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")),
    ("name", re.compile(r"\b(?:Mr|Mrs|Ms|Dr)\.? [A-Z][a-z]+(?: [A-Z][a-z]+)?")),
]
OVER = r"(?:over|above|older than|greater than|more than|at least|>=?)"
UNDER = r"(?:under|below|younger than|less than|at most|<=?)"


def words(text):
    return [(m.group(), m.start(), m.end()) for m in re.finditer(r"[a-z0-9]+", text.lower().replace("'", " "))]


class Engine:
    def __init__(self, encoder):
        self.concepts = {c.id: c for c in load()}
        self.encoder = encoder
        self.names = [(name, c.id) for c in self.concepts.values() for name in (c.label, *c.names)]
        self.exact = {}
        for name, cid in self.names:
            self.exact.setdefault(" ".join(w for w, _, _ in words(name)), cid)
        self.vectors = encoder.encode([name for name, _ in self.names])
        self.owner = [cid for _, cid in self.names]

    @classmethod
    def load(cls):
        saved = np.load(DATA / "encoder.npz")
        return cls(Encoder(saved["weights"].astype(np.float64) * float(saved["scale"])))

    def rank(self, phrase, limit=3):
        """Closest concepts to a phrase, best first, as (concept id, similarity)."""
        similarity = self.vectors @ self.encoder.encode([phrase])[0]
        best = {}
        for cid, score in zip(self.owner, similarity):
            best[cid] = max(best.get(cid, -1), float(score))
        exact = self.exact.get(" ".join(w for w, _, _ in words(phrase)))
        if exact:
            best[exact] = 1.0
        return sorted(best.items(), key=lambda item: (-item[1], item[0]))[:limit]

    def link(self, text, floor=SURE, classes=True):
        """Find non-overlapping medical phrases in text."""
        found = words(text)
        options = []
        for i in range(len(found)):
            for n in range(1, 6):
                window = found[i:i + n]
                if len(window) < n or re.search(r"[.;:,\n]", text[window[0][1]:window[-1][2]]):
                    break
                phrase = " ".join(w for w, _, _ in window)
                cid = self.exact.get(phrase)
                if cid:
                    options.append((1.0 + 0.04 * n, i, n, cid, 1.0))
                    continue
                if window[0][0] in STOP or window[-1][0] in STOP and window[-1][0] not in {"level", "high"}:
                    continue
                if any(w in STOP and w not in INNER for w, _, _ in window) or len(phrase) < 4 \
                        or window[-1][0].isdigit() or any(re.fullmatch(r"\d{2,}", w) for w, _, _ in window):
                    continue
                if all(w in GENERIC or w in STOP for w, _, _ in window) and n == 1:
                    continue
                cid, score = self.rank(phrase, 1)[0]
                if self.concepts[cid].kind == "class" and not classes:
                    continue
                if score >= floor:
                    options.append((score + 0.04 * n, i, n, cid, score))
        options.sort(key=lambda o: (-o[0], o[1], o[2]))
        used, chosen = set(), []
        for _, i, n, cid, score in options:
            span = set(range(i, i + n))
            if not span & used:
                used |= span
                chosen.append({"concept": cid, "score": round(score, 3), "start": found[i][1], "end": found[i + n - 1][2],
                               "text": text[found[i][1]:found[i + n - 1][2]]})
        return sorted(chosen, key=lambda m: m["start"])

    @staticmethod
    def negated(text, start):
        """A negating phrase earlier in the same clause, with nothing closing its scope since."""
        before = text[:start].lower()
        ends = [m.end() for m in SCOPE_END.finditer(before)]
        clause = before[ends[-1] if ends else 0:]
        return any(re.search(rf"\b{cue}\b", clause) for cue in NEGATORS)

    def read_note(self, text):
        """Turn a free-text note into coded facts."""
        family = [(m.start(), m.end()) for m in re.finditer(r"family history[^.]*\.?", text, re.I)]
        facts = []
        for mention in self.link(text, classes=False):
            kind = self.concepts[mention["concept"]].kind
            status = "present"
            if any(a <= mention["start"] < b for a, b in family):
                status = "family"
            elif self.negated(text, mention["start"]):
                status = "absent"
            fact = {**mention, "kind": kind, "status": status}
            if kind == "lab":
                fact.update(self.lab_value(mention["concept"], text[mention["end"]:]))
            facts.append(fact)
        private = [{"type": name, "start": m.start(), "end": m.end()}
                   for name, pattern in PRIVATE for m in pattern.finditer(text)]
        return {"facts": facts, "private": private}

    @staticmethod
    def lab_value(cid, rest):
        match = re.match(r"\s*(?:level|of|is|was|at|:|=)*\s*(\d+(?:\.\d+)?)\s*(%|[a-zµ]+/[a-z]+)?", rest, re.I)
        if not match:
            return {}
        unit, low, high, _, _, conversions = LABS[cid]
        value, given = float(match.group(1)), (match.group(2) or unit).replace("µ", "u")
        factor = conversions.get(given.lower(), 1.0)
        standard = round(value * factor, 2)
        return {"raw": match.group(0).strip(), "value": standard, "unit": unit,
                "converted": factor != 1.0, "plausible": low <= standard <= high}

    def understand(self, question):
        """Split a question into structured rules and phrases that need a human."""
        text = question.lower()
        rules, unsure = [], []

        def blank(start, end):
            nonlocal text
            text = text[:start] + " " * (end - start) + text[end:]

        for mention in reversed(self.link(text)):
            cid = mention["concept"]
            if self.concepts[cid].kind != "lab":
                continue
            after = re.match(rf"\s*(?:level|is|of)?\s*(?:({OVER})|({UNDER}))\s*(\d+(?:\.\d+)?)\s*%?", text[mention["end"]:])
            before = re.search(r"(high|elevated|raised|abnormal|low|reduced)\s*$", text[:mention["start"]])
            low_cut, high_cut = LABS[cid][3:5]
            if after:
                rules.append({"type": "lab", "concept": cid, "op": ">" if after.group(1) else "<",
                              "value": float(after.group(3))})
                blank(mention["start"], mention["end"] + after.end())
            elif before:
                is_low = before.group(1) in ("low", "reduced")
                rules.append({"type": "lab", "concept": cid, "op": "<" if is_low else ">",
                              "value": low_cut if is_low else high_cut})
                blank(before.start(), mention["end"])
        age = re.search(r"between (\d{1,3}) (?:and|to) (\d{1,3})", text)
        if age:
            rules.append({"type": "age", "op": ">", "value": int(age.group(1)) - 1})
            rules.append({"type": "age", "op": "<", "value": int(age.group(2)) + 1})
            blank(*age.span())
        for op, pattern in ((">", OVER), ("<", UNDER)):
            match = re.search(rf"(?:aged?\s*)?{pattern}\s*(\d{{1,3}})(?:\s*(?:years?|yrs?)(?: old)?)?", text)
            if match:
                rules.append({"type": "age", "op": op, "value": int(match.group(1))})
                blank(*match.span())
        for op, value, pattern in (("<", 18, r"\b(kids?|child|children|minors?)\b"), (">", 64, r"\b(elderly|seniors?)\b")):
            match = re.search(pattern, text)
            if match:
                rules.append({"type": "age", "op": op, "value": value})
                blank(*match.span())
        for value, pattern in (("Female", r"\b(women|woman|females?|ladies)\b"), ("Male", r"\b(men|man|males?)\b")):
            match = re.search(pattern, text)
            if match:
                rules.append({"type": "gender", "value": value})
                blank(*match.span())
        for mention in self.link(text):
            rules.append({"type": "concept", "concept": mention["concept"], "exclude": self.negated(text, mention["start"]),
                          "text": mention["text"], "score": mention["score"]})
        masked = text
        for mention in self.link(text):
            masked = masked[:mention["start"]] + "|" * (mention["end"] - mention["start"]) + masked[mention["end"]:]
        for run in re.finditer(r"[a-z][a-z0-9' -]*", masked):
            kept = [w for w, _, _ in words(run.group()) if w not in STOP]
            if len(kept) == 1 and kept[0] in GENERIC and any(r["type"] == "concept" for r in rules):
                continue  # one vague leftover word, such as "trouble", beside a phrase already understood
            if kept and len("".join(kept)) > 2:
                unsure.append({"text": " ".join(kept), "options": [
                    {"concept": c, "score": round(s, 3)} for c, s in self.rank(" ".join(kept)) if s >= 0.2]})
        order = {"concept": 0, "lab": 1, "age": 2, "gender": 3}
        rules.sort(key=lambda r: (order[r["type"]], r.get("exclude", False)))
        return {"rules": rules, "unsure": unsure}

    @staticmethod
    def matches(rule, patient):
        if rule["type"] == "age":
            return patient["age"] > rule["value"] if rule["op"] == ">" else patient["age"] < rule["value"]
        if rule["type"] == "gender":
            return patient["gender"] == rule["value"]
        if rule["type"] == "lab":
            value = patient["labs"].get(rule["concept"])
            if value is None:
                return False
            return value > rule["value"] if rule["op"] == ">" else value < rule["value"]
        wanted = {rule["concept"], *CHILDREN.get(rule["concept"], [])}
        return bool(wanted & set(patient["present"])) != rule["exclude"]

    def search(self, question, patients):
        parsed = self.understand(question)
        found = [p for p in patients if parsed["rules"] and all(self.matches(r, p) for r in parsed["rules"])]
        return {**parsed, "patients": found}


def patient_facts(engine, patient):
    """Facts for search come from reading the note, not from the generator's answer key."""
    facts = engine.read_note(patient["note"])["facts"]
    return {"id": patient["id"], "age": patient["age"], "gender": patient["gender"], "note": patient["note"],
            "present": sorted({f["concept"] for f in facts if f["status"] == "present" and f["kind"] != "lab"}),
            "labs": {f["concept"]: f["value"] for f in facts if f["kind"] == "lab" and f.get("plausible")}}


def load_patients():
    return json.loads((DATA / "patients.json").read_text(encoding="utf-8"))

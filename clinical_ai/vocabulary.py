from dataclasses import dataclass
from pathlib import Path

CHILDREN = {
    "anticoag": ["warfarin", "apixaban"],
    "diabetes": ["t1dm", "t2dm"],
    "bpmed": ["lisinopril", "losartan", "amlodipine"],
}


@dataclass(frozen=True)
class Concept:
    id: str
    kind: str
    system: str
    code: str
    label: str
    names: tuple
    held_out: tuple
    related: str


def load():
    path = Path(__file__).parent / "data" / "vocabulary.txt"
    concepts = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            cid, kind, system, code, label, names, held, related = line.split("|")
            concepts.append(Concept(cid, kind, system, code, label,
                                    tuple(n.strip() for n in names.split(";")),
                                    tuple(n.strip() for n in held.split(";")), related))
    return concepts

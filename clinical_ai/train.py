"""Train the encoder and rebuild the note collection:  python -m clinical_ai.train"""
import json

import numpy as np

from .corpus import build
from .encoder import Encoder
from .engine import DATA
from .vocabulary import load


def main():
    concepts = load()
    encoder = Encoder.train([[c.label, *c.names] for c in concepts], [c.related for c in concepts],
                            steps=300, temperature=0.2)
    weights, scale = encoder.quantised()
    np.savez_compressed(DATA / "encoder.npz", weights=weights, scale=scale)
    patients = build({c.id: c for c in concepts})
    (DATA / "patients.json").write_text("[\n" + ",\n".join(json.dumps(p) for p in patients) + "\n]\n", encoding="utf-8")
    print(f"Trained on {sum(len(c.names) + 1 for c in concepts)} names of {len(concepts)} concepts; wrote {len(patients)} notes.")


if __name__ == "__main__":
    main()

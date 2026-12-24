"""Compare the home-trained encoder with pretrained transformers on the same held-out names.

    pip install sentence-transformers && python -m scripts.compare_transformers
"""
import time

import numpy as np

from clinical_ai.engine import Engine

MODELS = {"MiniLM (general English)": "sentence-transformers/all-MiniLM-L6-v2",
          "SapBERT (medical names)": "cambridgeltl/SapBERT-from-PubMedBERT-fulltext"}


def score(encode, engine, cases):
    """Top-1 and top-3 accuracy, and milliseconds per phrase when encoded one at a time."""
    table = encode([name for name, _ in engine.names])
    owner, concepts = np.array(engine.owner), list(engine.concepts)
    phrases = [p for p, _ in cases]
    started = time.perf_counter()
    queries = np.vstack([encode([p]) for p in phrases])
    speed = 1000 * (time.perf_counter() - started) / len(phrases)
    similarity = queries @ table.T
    best = np.stack([similarity[:, owner == c].max(1) for c in concepts], 1)
    order = np.argsort(-best, 1)
    truth = np.array([concepts.index(c) for _, c in cases])
    return (order[:, 0] == truth).mean(), (order[:, :3] == truth[:, None]).any(1).mean(), speed


def main():
    engine = Engine.load()
    cases = [(n, c.id) for c in engine.concepts.values() for n in c.held_out]
    print(f"Matching {len(cases)} held-out names\n\n| Model | Correct | In top 3 | Time per phrase | Weights |\n|---|---|---|---|---|")

    def row(name, encode, weights):
        top1, top3, speed = score(encode, engine, cases)
        print(f"| {name} | {top1:.1%} | {top3:.1%} | {speed:.2f} ms | {weights:,} |", flush=True)

    row("CareQuery encoder", engine.encoder.encode, engine.encoder.weights.size)
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        print("\nInstall sentence-transformers to add the pretrained models.")
        return
    for name, path in MODELS.items():
        model = SentenceTransformer(path)
        row(name, lambda t, m=model: m.encode(t, normalize_embeddings=True, show_progress_bar=False),
            sum(p.numel() for p in model.parameters()))


if __name__ == "__main__":
    main()

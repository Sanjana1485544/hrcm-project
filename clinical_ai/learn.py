"""Where do human corrections pay off?

One held-out name per concept is a question a person could answer. The other two are the
test, and are never trained on.
"""
import numpy as np

from .encoder import Encoder, add_typo
from .vocabulary import load


def split(concepts):
    return [c.held_out[0] for c in concepts], [(n, i) for i, c in enumerate(concepts) for n in c.held_out[1:]]


def similarities(encoder, names, queries):
    flat = [(n, i) for i, group in enumerate(names) for n in group]
    s = encoder.encode(queries) @ encoder.encode([n for n, _ in flat]).T
    owner = np.array([i for _, i in flat])
    return np.stack([s[:, owner == i].max(1) for i in range(len(names))], 1)


def accuracy(encoder, names, test):
    return float((similarities(encoder, names, [n for n, _ in test]).argmax(1) == [i for _, i in test]).mean())


def confusion(encoder, names, queries):
    """High when the best two concepts are close, or nothing is close at all."""
    top = np.sort(similarities(encoder, names, queries), 1)
    return -(top[:, -1] - top[:, -2]) - top[:, -1]


def review_queue(engine):
    """If a person checks only some new names, how many of the model's mistakes do they find?"""
    concepts = list(engine.concepts.values())
    names, truth = zip(*[(n, i) for i, c in enumerate(concepts) for n in c.held_out])
    known = [[c.label, *c.names] for c in concepts]
    wrong = similarities(engine.encoder, known, names).argmax(1) != np.array(truth)
    order = np.argsort(-confusion(engine.encoder, known, names), kind="stable")
    checked = [0, 10, 20, 30, 45, 60, 90, len(names)]
    return {"names": len(names), "mistakes": int(wrong.sum()), "checked": checked,
            "most_confusing": [int(wrong[order[:k]].sum()) for k in checked],
            "random": [round(float(wrong.sum() * k / len(names)), 1) for k in checked]}


def experiment(seeds=4, steps=300):
    """Teach one new name per concept, then test misspelt versions of it and names nobody taught."""
    concepts = load()
    base, related = [[c.label, *c.names] for c in concepts], [c.related for c in concepts]
    pool, untouched = split(concepts)
    taught = [[*g, p] for g, p in zip(base, pool)]
    rows = {"before": [], "added_to_lookup": [], "retrained": []}
    for seed in range(seeds):
        rng = np.random.default_rng(500 + seed)
        misspelt = [(add_typo(p, rng), i) for i, p in enumerate(pool) if len(p) >= 6 for _ in range(3)]
        old = Encoder.train(base, related, steps=steps, temperature=0.2, seed=seed)
        new = Encoder.train(taught, related, steps=steps, temperature=0.2, seed=seed)
        for key, model, names in (("before", old, base), ("added_to_lookup", old, taught), ("retrained", new, taught)):
            rows[key].append([accuracy(model, names, misspelt), accuracy(model, names, untouched)])
    return {"runs": seeds, **{k: dict(zip(("misspelt_taught_names", "untouched_names"), np.mean(v, 0).round(4).tolist())) for k, v in rows.items()}}

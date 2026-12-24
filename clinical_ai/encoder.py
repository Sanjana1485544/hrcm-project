"""A small text encoder trained on clinical synonyms.

Text becomes hashed words, word pairs and character n-grams. Each feature owns a learned
vector; a phrase is their normalised sum. Training pulls names of the same concept together
and pushes other concepts away (a contrastive InfoNCE loss with hand-written gradients).
"""
import re

import numpy as np
from scipy import sparse

BUCKETS, DIM = 8192, 48


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", ""))


def _hash(text):
    """32-bit FNV-1a, reproduced exactly by engine.js."""
    value = 2166136261
    for char in text:
        value = ((value ^ ord(char)) * 16777619) & 0xFFFFFFFF
    return value % BUCKETS


def features(text):
    words = tokens(text)
    out = {}
    for word in words:
        out[_hash("w:" + word)] = out.get(_hash("w:" + word), 0) + 2.0
        padded = f"<{word}>"
        for size in (3, 4):
            for i in range(len(padded) - size + 1):
                key = _hash("c:" + padded[i:i + size])
                out[key] = out.get(key, 0) + 1.0
    for a, b in zip(words, words[1:]):
        key = _hash(f"b:{a}_{b}")
        out[key] = out.get(key, 0) + 1.0
    return out


def matrix(texts):
    rows, cols, values = [], [], []
    for r, text in enumerate(texts):
        for c, v in features(text).items():
            rows.append(r), cols.append(c), values.append(v)
    return sparse.csr_matrix((values, (rows, cols)), shape=(len(texts), BUCKETS))


def unit(z):
    return z / np.maximum(np.linalg.norm(z, axis=-1, keepdims=True), 1e-9)


def add_typo(text, rng):
    """Drop, double or swap one letter in a word long enough to stay recognisable."""
    spots = [i for i, c in enumerate(text) if c.isalpha() and i > 0]
    if len(text) < 6 or not spots:
        return text
    i = int(rng.choice(spots))
    kind = rng.integers(3)
    if kind == 0:
        return text[:i] + text[i + 1:]
    if kind == 1 or i + 1 >= len(text):
        return text[:i] + text[i] + text[i:]
    return text[:i] + text[i + 1] + text[i] + text[i + 2:]


class Encoder:
    def __init__(self, weights):
        self.weights = weights

    def encode(self, texts):
        return unit(np.asarray(matrix(texts) @ self.weights))

    @classmethod
    def train(cls, names, related, steps=700, temperature=0.08, rate=0.01, seed=7):
        """names: list of name lists, one per concept. related: one string of words per concept."""
        rng = np.random.default_rng(seed)
        weights = rng.normal(0, 0.05, (BUCKETS, DIM))
        m, v = np.zeros_like(weights), np.zeros_like(weights)
        seen = np.zeros(BUCKETS, dtype=bool)
        labels = np.arange(len(names))

        def view(i):
            if rng.random() < 0.3:
                words = related[i].split()
                return " ".join(rng.choice(words, min(3, len(words)), replace=False))
            name = str(rng.choice(names[i]))
            return add_typo(name, rng) if rng.random() < 0.35 else name

        for step in range(1, steps + 1):
            xa, xb = matrix([view(i) for i in labels]), matrix([view(i) for i in labels])
            seen[np.unique(np.r_[xa.indices, xb.indices])] = True
            ra, rb = np.asarray(xa @ weights), np.asarray(xb @ weights)
            na, nb = (np.maximum(np.linalg.norm(r, axis=1, keepdims=True), 1e-9) for r in (ra, rb))
            za, zb = ra / na, rb / nb
            logits = za @ zb.T / temperature
            pa = np.exp(logits - logits.max(1, keepdims=True)); pa /= pa.sum(1, keepdims=True)
            pb = np.exp(logits - logits.max(0, keepdims=True)); pb /= pb.sum(0, keepdims=True)
            grad = (pa + pb - 2 * np.eye(len(labels))) / (2 * len(labels) * temperature)
            ga, gb = grad @ zb, grad.T @ za
            # Derivative of x / |x| removes the part of the gradient along the vector itself.
            ga = (ga - (ga * za).sum(1, keepdims=True) * za) / na
            gb = (gb - (gb * zb).sum(1, keepdims=True) * zb) / nb
            total = np.asarray(xa.T @ ga + xb.T @ gb)
            m = 0.9 * m + 0.1 * total
            v = 0.999 * v + 0.001 * total ** 2
            weights -= rate * (m / (1 - 0.9 ** step)) / (np.sqrt(v / (1 - 0.999 ** step)) + 1e-8)
        weights[~seen] = 0  # features never trained carry no signal
        return cls(weights)

    def quantised(self):
        """int8 copy, small enough to run in a browser."""
        scale = np.abs(self.weights).max() / 127
        return np.round(self.weights / scale).astype(np.int8), float(scale)

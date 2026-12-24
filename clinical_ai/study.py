"""Compare two treatments when sicker patients are more likely to get one of them.

The patients are simulated, so the true effect is known and the method can be checked
against it. Drug A and Drug B are invented.
"""
import numpy as np

HORIZON = 365


def hazard(age, kidney, prior, on_b, effect):
    return 0.0011 * np.exp(0.03 * (age - 62) + 0.7 * kidney + 0.4 * prior + np.log(effect) * on_b)


def simulate(n=1500, bias=1.0, effect=0.7, seed=0):
    """effect is the hazard ratio for Drug B: 0.7 means 30% lower risk at any moment."""
    rng = np.random.default_rng(seed)
    age = np.clip(rng.normal(62, 12, n), 25, 95)
    kidney = (rng.random(n) < 1 / (1 + np.exp(-(age - 70) / 12))).astype(float)
    prior = rng.poisson(0.8, n).astype(float)
    sickness = (age - 62) / 12 * 0.6 + (kidney - 0.35) * 1.2 + (prior - 0.8) * 0.7
    on_b = (rng.random(n) < 1 / (1 + np.exp(-bias * sickness))).astype(float)
    event = rng.exponential(1 / hazard(age, kidney, prior, on_b, effect))
    end = np.minimum(rng.uniform(150, 700, n), HORIZON)
    x = np.column_stack([age, kidney, prior])
    truth = float((np.exp(-HORIZON * hazard(age, kidney, prior, 0, effect)) - np.exp(-HORIZON * hazard(age, kidney, prior, 1, effect))).mean())
    return {"x": x, "b": on_b, "time": np.minimum(event, end), "happened": event <= end, "truth": truth}


def propensity(x, b, steps=8):
    """Chance of getting Drug B from what is known, by logistic regression (Newton's method)."""
    z = np.column_stack([np.ones(len(x)), (x - x.mean(0)) / np.maximum(x.std(0), 1e-9)])
    w = np.zeros(z.shape[1])
    for _ in range(steps):
        p = 1 / (1 + np.exp(-z @ w))
        w += np.linalg.solve((z * (p * (1 - p))[:, None]).T @ z + 1e-6 * np.eye(len(w)), z.T @ (b - p))
    return 1 / (1 + np.exp(-z @ w))


def weights(x, b):
    p = np.clip(propensity(x, b), 0.03, 0.97)
    return np.where(b == 1, b.mean() / p, (1 - b.mean()) / (1 - p))


def survival(time, happened, w):
    """Weighted Kaplan-Meier: days and the share still free of readmission."""
    order = np.argsort(time, kind="stable")
    t, d, w = time[order], happened[order], w[order]
    at_risk = np.cumsum(w[::-1])[::-1]
    return t, np.cumprod(np.where(d, 1 - w / at_risk, 1.0))


def risk_change(data, w):
    """Readmission risk at one year on Drug B minus Drug A."""
    ends = [survival(data["time"][g], data["happened"][g], w[g])[1][-1] for g in (data["b"] == 0, data["b"] == 1)]
    return float(ends[0] - ends[1])


def imbalance(x, b, w):
    """Standardised difference between groups for each patient feature; under 0.1 is usually fine."""
    out = []
    for column in x.T:
        m = [np.average(column[b == g], weights=w[b == g]) for g in (0, 1)]
        out.append(float((m[1] - m[0]) / np.sqrt((column[b == 0].var() + column[b == 1].var()) / 2)))
    return out


def estimate(data, known=(0, 1, 2), rounds=0, seed=0):
    x = data["x"][:, list(known)]
    out = {"truth": data["truth"], "simple": risk_change(data, np.ones(len(x))), "adjusted": risk_change(data, weights(x, data["b"]))}
    if rounds:
        rng, values = np.random.default_rng(seed), []
        for _ in range(rounds):
            pick = rng.integers(0, len(x), len(x))
            d = {"time": data["time"][pick], "happened": data["happened"][pick], "b": data["b"][pick]}
            values.append(risk_change(d, weights(x[pick], d["b"])))
        out["low"], out["high"] = (float(v) for v in np.percentile(values, [2.5, 97.5]))
    return out


def evaluate(studies=200, rounds=100):
    full = [estimate(simulate(seed=s), rounds=rounds, seed=s) for s in range(studies)]
    blind = [estimate(simulate(seed=s), known=(0,)) for s in range(studies)]
    return {"studies": studies, "patients": 1500, "true_change": float(np.mean([r["truth"] for r in full])),
            "simple": float(np.mean([r["simple"] for r in full])), "adjusted": float(np.mean([r["adjusted"] for r in full])),
            "adjusted_age_only": float(np.mean([r["adjusted"] for r in blind])),
            "interval_contains_truth": float(np.mean([r["low"] <= r["truth"] <= r["high"] for r in full])),
            "simple_wrong_direction": float(np.mean([r["simple"] * r["truth"] < 0 for r in full]))}

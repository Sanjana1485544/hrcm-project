"""Watch a daily lab feed for broken data. engine.js is a port of `check_feed`.

A record is {"id", "day", "site", "lab", "value"}. History is assumed clean.
"""
import math
import random
from statistics import median

SITES = ["North", "Central", "South"]
FEED_LABS = {  # typical value, log spread, plausible range, {unit a site may send by mistake: divisor}
    "glucose": (110, 0.22, (20, 1000), {"mmol/L": 18.0}),
    "creatinine": (1.0, 0.25, (0.1, 20), {"umol/L": 1 / 88.4}),
    "hemoglobin": (13.5, 0.11, (3, 25), {"g/L": 0.1}),
    "a1c": (6.1, 0.17, (3, 20), {}),
}
FAULTS = ["missing", "duplicate", "units", "renamed", "impossible", "drift"]
TREND_DAYS = 5


def make_feed(seed=1, days=21, per_day=25):
    rng, records = random.Random(seed), []
    for day in range(days):
        for site in SITES:
            for lab, (typical, spread, _, _) in FEED_LABS.items():
                for _ in range(max(5, round(rng.gauss(per_day, math.sqrt(per_day))))):
                    records.append({"id": len(records) + 1, "day": day, "site": site, "lab": lab,
                                    "value": round(typical * math.exp(rng.gauss(0, spread)), 2)})
    return records


def break_feed(records, fault, site, lab, day, seed=1):
    """Return a copy with one fault in one site's lab on one day."""
    rng, out = random.Random(seed), []
    for record in records:
        record = dict(record)
        if (record["site"], record["lab"], record["day"]) != (site, lab, day):
            out.append(record)
            continue
        if fault == "missing":
            continue
        if fault == "units":
            record["value"] = round(record["value"] / next(iter(FEED_LABS[lab][3].values())), 2)
        elif fault == "renamed":
            record["result_value"] = record["value"]
            record["value"] = None
        elif fault == "impossible" and rng.random() < 0.15:
            record["value"] = -1 if rng.random() < 0.5 else 99999
        elif fault == "drift":
            record["value"] = round(record["value"] * 1.2, 2)
        out.append(record)
        if fault == "duplicate" and rng.random() < 0.4:
            out.append(dict(record))
    return out


def creep(records, site, lab, day, size=0.2, days=TREND_DAYS):
    """Raise values a little more each day, reaching `size` on the last day."""
    return [{**r, "value": round(r["value"] * (1 + size * (r["day"] - day + days) / days), 2)}
            if (r["site"], r["lab"]) == (site, lab) and day - days < r["day"] <= day else dict(r) for r in records]


def check_trend(records, day, days=TREND_DAYS):
    """Compare the last few days together with the days before them, to catch slow change."""
    groups = {}
    for r in records:
        if r["day"] <= day and r["value"] is not None and r["value"] > 0:
            groups.setdefault((r["site"], r["lab"]), {}).setdefault(r["day"], []).append(r["value"])
    alerts = []
    for (site, lab), by_day in sorted(groups.items()):
        logs = {d: math.log(median(v)) for d, v in by_day.items()}
        before, recent = [v for d, v in logs.items() if d <= day - days], [v for d, v in logs.items() if d > day - days]
        if len(before) < 7 or len(recent) < days - 1:
            continue
        centre = sum(before) / len(before)
        spread = math.sqrt(sum((v - centre) ** 2 for v in before) / (len(before) - 1))
        jump = sum(recent) / len(recent) - centre
        z = jump / (max(spread, 0.01) * math.sqrt(1 / len(recent) + 1 / len(before)))
        if abs(z) > 3.2:
            alerts.append({"site": site, "lab": lab, "kind": "trend", "severity": 2,
                           "detail": f"The last {days} days average {100 * (math.exp(jump) - 1):+.0f}% against the {len(before)} days before."})
    return alerts


def check_feed(records, day):
    """Compare one day with the days before it; return alerts, worst first."""
    groups = {}
    for r in records:
        if r["day"] <= day:
            groups.setdefault((r["site"], r["lab"]), {}).setdefault(r["day"], []).append(r)
    alerts = []
    for (site, lab), by_day in sorted(groups.items()):
        today = by_day.get(day, [])
        past = [by_day[d] for d in sorted(by_day) if d < day]
        usual = median(len(rows) for rows in past)

        def alert(kind, severity, detail):
            alerts.append({"site": site, "lab": lab, "kind": kind, "severity": severity, "detail": detail})

        if not today:
            alert("missing", 3, f"No records arrived. This feed usually sends about {usual:g} a day.")
            continue
        repeats = len(today) - len({r["id"] for r in today})
        if repeats:
            alert("duplicate", 2, f"{repeats} records arrived more than once.")
        if len(today) - repeats < 0.4 * usual:
            alert("missing", 3, f"Only {len(today) - repeats} records arrived, against about {usual:g} a day.")
        empty = [r for r in today if r["value"] is None]
        if len(empty) > 0.05 * len(today):
            extra = sorted({k for r in empty for k in r} - {"id", "day", "site", "lab", "value"})
            hint = f" The numbers look to be in a new field, '{extra[0]}'." if extra else ""
            alert("renamed", 3, f"{len(empty)} records have no value.{hint}")
        values = [r["value"] for r in today if r["value"] is not None]
        if len(values) < 5:
            continue
        low, high = FEED_LABS[lab][2]
        good = [v for v in values if low <= v <= high]
        # A unit mistake moves every value by a known factor, so test for that before anything else.
        daily = [math.log(median(r["value"] for r in rows)) for rows in past]
        centre = median(daily)
        wobble = max(0.02, 1.4826 * median(abs(d - centre) for d in daily))
        positive = [v for v in values if v > 0]
        jump = math.log(median(positive)) - centre
        unit = next((u for u, factor in FEED_LABS[lab][3].items() if abs(jump + math.log(factor)) < 0.25), None)
        if unit:
            alert("units", 3, f"Values look like {unit}. Typical value moved from {math.exp(centre):.1f} to {median(positive):.1f}.")
            continue
        if len(good) < len(values):
            alert("impossible", 3, f"{len(values) - len(good)} values are outside {low:g} to {high:g}.")
        if len(good) >= 5:
            jump = math.log(median(good)) - centre
            if abs(jump) > max(4 * wobble, 0.1):
                alert("drift", 1, f"Typical value moved {100 * (math.exp(jump) - 1):+.0f}% from the usual {math.exp(centre):.1f}.")
    return sorted(alerts, key=lambda a: (-a["severity"], a["site"], a["lab"]))

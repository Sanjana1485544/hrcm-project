"""The linked revenue cycle: visit, bill, claim, payments.

The API passes a function that runs SQL on the live database. `clinical_ai/export_demo.py` passes
one that runs it on the CSV files, for the copy of the app that works without a server.
"""
from pathlib import Path

FOLDER = Path(__file__).parent / "cycle"
TRUE_OR_FALSE = {"pre_auth", "approved", "unusual"}
MONEY = {"billed", "collected", "claimed", "insurer_paid", "amount", "owed", "paid"}


def _load(name, where=""):
    return (FOLDER / f"{name}.sql").read_text(encoding="utf-8").replace("\n{where}", f"\n{where}")


def _clean(column, value):
    """Databases differ: PostgreSQL returns Decimal and dates, SQLite returns numbers and text."""
    if value is None:
        return None
    if column in TRUE_OR_FALSE:
        return bool(value)
    if column in MONEY:
        return round(float(value), 2)
    if column.endswith("_date"):
        return str(value)[:10]
    return round(value, 4) if isinstance(value, float) else value


def _rows(run, name, where="", params=()):
    columns, rows = run(_load(name, where), params)
    return [{c: _clean(c, v) for c, v in zip(columns, row)} for row in rows]


def overview(run):
    """Totals by month, small enough to send whole, so choosing a month needs no second request."""
    return {name: _rows(run, name) for name in ("visits", "bills", "claims", "denied", "unusual")}


def _journey(rows, payments):
    first = rows[0]
    pick = lambda row, *names: {name: row[name] for name in names}  # noqa: E731
    return {
        "bill": pick(first, "bill_id", "bill_date", "billed", "paid", "unusual"),
        "owed": round(first["billed"] - first["paid"], 2),
        "patient": pick(first, "age", "gender"),  # never a name or contact detail
        "visit": pick(first, "visit_date", "purpose", "doctor") if first["visit_date"] else None,
        "claims": [pick(r, "claim_id", "claim_date", "claimed", "insurer", "pre_auth", "hospital", "approved",
                        "approval_probability") for r in rows if r["claim_id"] is not None],
        "payments": [pick(p, "payer", "amount", "payment_date") for p in payments],
    }


def journey(run, bill_id):
    rows = _rows(run, "journeys", "WHERE b.id = %s", [bill_id])
    return _journey(rows, _rows(run, "payments", "WHERE b.bill_id = %s", [bill_id])) if rows else None


def journeys(run):
    """Every bill at once, for the offline copy."""
    paid, bills = {}, {}
    for row in _rows(run, "payments"):
        paid.setdefault(row["bill_id"], []).append(row)
    for row in _rows(run, "journeys"):
        bills.setdefault(row["bill_id"], []).append(row)
    return [_journey(rows, paid.get(bill, [])) for bill, rows in bills.items()]

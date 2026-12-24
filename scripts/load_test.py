"""Measure the running server and prove that simultaneous retries are safe.

    DJANGO_SUPERUSER_PASSWORD=... python scripts/load_test.py

Standard library only. The client shares the machine with the server, so real capacity is
somewhat higher than these numbers.
"""
import http.client
import json
import os
import platform
import random
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
URL = urlparse(os.environ.get("DJANGO_URL", "http://localhost:8000"))
START, END = "<!-- load:start -->", "<!-- load:end -->"
SECONDS = float(os.environ.get("LOAD_SECONDS", 8))


class Client:
    def __init__(self, token=None):
        self.connection = http.client.HTTPConnection(URL.hostname, URL.port, timeout=30)
        self.headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}

    def call(self, method, path, body=None, **headers):
        try:
            self.connection.request(method, path, json.dumps(body) if body else None, {**self.headers, **headers})
            response = self.connection.getresponse()
            return response.status, response.read()
        except (OSError, http.client.HTTPException):
            self.connection.close()
            return 0, b""


BILLS = []  # filled by make_bills, large enough that no payment is refused for being too much


def payment(bill=None):
    return {"bill": bill or random.choice(BILLS), "payment_date": "2026-01-01", "amount": "1.00"}


def make_bills(client, count, total):
    body = {"patient": 1, "bill_date": "2026-01-01", "total_amount": total}
    return [json.loads(client.call("POST", "/api/billing/", body)[1])["id"] for _ in range(count)]


CASES = {
    "List claims": lambda c: c.call("GET", "/api/claims/"),
    "Revenue cycle overview": lambda c: c.call("GET", "/api/cycle/"),
    "Monthly revenue report": lambda c: c.call("GET", "/api/analytics/monthly_revenue/"),
    "Semantic search": lambda c: c.call("POST", "/api/ai/search/", {"question": "failing heart, not on aspirin"}),
    "Save a payment": lambda c: c.call("POST", "/api/payments/", payment(), **{"Idempotency-Key": uuid.uuid4().hex}),
}


def measure(token, case, people):
    times, failures, lock, stop = [], {}, threading.Lock(), time.perf_counter() + SECONDS

    def person():
        client, mine, bad = Client(token), [], []
        while time.perf_counter() < stop:
            started = time.perf_counter()
            status, _ = case(client)
            mine.append(1000 * (time.perf_counter() - started))
            if not 200 <= status < 300:
                bad.append(status)  # 0 means the connection dropped
        with lock:
            times.extend(mine)
            for status in bad:
                failures[status] = failures.get(status, 0) + 1

    began = time.perf_counter()
    threads = [threading.Thread(target=person) for _ in range(people)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    times.sort()
    pick = lambda q: round(times[min(len(times) - 1, int(q * len(times)))], 1)  # noqa: E731
    return {"people": people, "requests": len(times), "failed": sum(failures.values()), "failure_statuses": failures, "per_second": round(len(times) / (time.perf_counter() - began)),
            "p50_ms": pick(0.5), "p95_ms": pick(0.95), "p99_ms": pick(0.99)}


def same_payment_at_once(token, copies=50):
    """Send one payment 50 times together. Exactly one should be stored."""
    count = lambda: json.loads(Client(token).call("GET", "/api/payments/")[1])["count"]  # noqa: E731
    before, key, body, codes = count(), uuid.uuid4().hex, payment(), []
    gate = threading.Barrier(copies)

    def send():
        client = Client(token)
        gate.wait()
        codes.append(client.call("POST", "/api/payments/", body, **{"Idempotency-Key": key})[0])

    threads = [threading.Thread(target=send) for _ in range(copies)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return {"sent": copies, "succeeded": codes.count(201), "stored": count() - before}


def too_many_payments_at_once(token, copies=50, total=10):
    """Send 50 different payments of 1 rupee to a bill of 10 rupees together. Exactly 10 should be taken."""
    bill, codes, gate = make_bills(Client(token), 1, f"{total}.00")[0], [], threading.Barrier(copies)

    def send():
        client = Client(token)
        gate.wait()
        codes.append(client.call("POST", "/api/payments/", payment(bill), **{"Idempotency-Key": uuid.uuid4().hex})[0])

    threads = [threading.Thread(target=send) for _ in range(copies)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    paid = float(json.loads(Client(token).call("GET", f"/api/billing/{bill}/")[1])["amount_paid"])
    return {"sent": copies, "bill": total, "accepted": codes.count(201), "refused": codes.count(400), "paid": paid}


def main():
    login = {"username": os.environ.get("DJANGO_SUPERUSER_USERNAME", "admin"), "password": os.environ["DJANGO_SUPERUSER_PASSWORD"]}
    status, body = Client().call("POST", "/api/token/", login)
    if status != 200:
        raise SystemExit(f"Login failed with status {status}.")
    token = json.loads(body)["access"]
    results = {"date": date.today().isoformat(), "cpus": os.cpu_count(), "system": platform.system(), "seconds_each": SECONDS, "cases": {}}
    BILLS.extend(make_bills(Client(token), 50, "9000000.00"))
    results["same_payment_at_once"] = same_payment_at_once(token)
    print("Same payment at once:", results["same_payment_at_once"], flush=True)
    results["too_many_payments_at_once"] = many = too_many_payments_at_once(token)
    print("Too many payments at once:", many, flush=True)
    for name, case in CASES.items():
        results["cases"][name] = [measure(token, case, people) for people in (1, 10, 50)]
        for row in results["cases"][name]:
            print(name, row, flush=True)

    folder = ROOT / "docs" / "results"
    (folder / "load_test.json").write_text(json.dumps(results, indent=2) + "\n")
    lines = [f"Measured on {results['date']} on a GitHub Actions machine with {results['cpus']} CPUs, shared by the server, "
             "PostgreSQL, Metabase and the test itself.", "",
             "| Request | People at once | Requests per second | Median | 95% finish within | Failed |", "|---|---|---|---|---|---|"]
    for name, rows in results["cases"].items():
        lines += [f"| {name} | {r['people']} | {r['per_second']} | {r['p50_ms']:.0f} ms | {r['p95_ms']:.0f} ms | {r['failed']} |" for r in rows]
    once = results["same_payment_at_once"]
    lines += ["", f"**Retry test:** the same payment sent {once['sent']} times at the same moment. All {once['succeeded']} got an answer; "
              f"{once['stored']} payment was stored.", "",
              f"**Overpayment test:** {many['sent']} different payments of ₹1 sent together to one bill of ₹{many['bill']}. "
              f"{many['accepted']} were accepted, {many['refused']} were refused, and the bill shows ₹{many['paid']:.0f} paid."]
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    if START in text:
        before, rest = text.split(START)
        readme.write_text(before + START + "\n" + "\n".join(lines) + "\n" + END + rest.split(END)[1], encoding="utf-8")
    if many["accepted"] != many["bill"] or many["paid"] != many["bill"] or once["stored"] != 1 or once["succeeded"] != once["sent"] or any(r["failed"] for rows in results["cases"].values() for r in rows):
        raise SystemExit("Some requests failed, or payments were stored wrongly.")


if __name__ == "__main__":
    main()

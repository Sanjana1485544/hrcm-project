"""Create the HRCM dashboard in Metabase through its API. Safe to run again.

    python metabase/provision.py
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analytics import load_query  # noqa: E402
from client import STATE_FILE, Metabase, load_env_file  # noqa: E402


def chart(dimension, metrics, y_title, **extra):
    return {"graph.dimensions": [dimension], "graph.metrics": metrics,
            "graph.y_axis.title_text": y_title, "graph.show_values": len(metrics) == 1, **extra}


DASHBOARD_NAME = "Healthcare Revenue Cycle"

# (query, title, display, settings, column, row, width, height) on Metabase's 24-column grid
CARDS = [
    ("total_billed", "Total billed (₹)", "scalar", {}, 0, 0, 6, 3),
    ("total_collected", "Total collected (₹)", "scalar", {}, 6, 0, 6, 3),
    ("collection_rate", "Collection rate (%)", "scalar", {}, 12, 0, 6, 3),
    ("denial_rate", "Claim denial rate (%)", "scalar", {}, 18, 0, 6, 3),
    ("monthly_revenue", "Billed and collected by month", "line",
     chart("bill_month", ["billed", "collected"], "₹"), 0, 3, 24, 7),
    ("approval_by_insurer", "Claim approval rate by insurer", "bar",
     chart("insurer", ["approval_rate_pct"], "Approved (%)"), 0, 10, 12, 7),
    ("approval_by_preauth", "Approval rate with and without pre-authorisation", "bar",
     chart("hospital_type", ["with_pre_auth_pct", "without_pre_auth_pct"], "Approved (%)"), 12, 10, 12, 7),
    ("appointments_by_purpose", "Appointments by purpose and status", "bar",
     chart("purpose", ["completed", "scheduled", "cancelled"], "Appointments",
           **{"stackable.stack_type": "stacked"}), 0, 17, 12, 7),
    ("prediction_bands", "Actual approval rate by predicted probability", "bar",
     chart("band", ["actual_approval_rate_pct"], "Approved (%)"), 12, 17, 12, 7),
    ("outstanding_by_outcome", "Still owed, by claim outcome", "bar",
     chart("claim_outcome", ["billed", "still_owed"], "₹"), 0, 24, 8, 8),
    ("flagged_bills", "Bills flagged for review", "table", {}, 8, 24, 16, 8),
]


def main():
    load_env_file()
    metabase = Metabase()
    metabase.wait_until_ready()
    metabase.sign_in()

    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    if state:
        try:
            metabase.call("GET", f"/api/dashboard/{state['dashboard']}")
        except RuntimeError:
            state = {}  # state belongs to a deleted Metabase volume

    if not state:
        database = metabase.call("POST", "/api/database", {
            "name": "HRCM", "engine": "postgres",
            "details": {
                "host": os.environ.get("METABASE_DB_HOST", "db"), "port": 5432,
                "dbname": os.environ.get("POSTGRES_DB", "hrcm"),
                "user": os.environ.get("POSTGRES_USER", "hrcm"),
                "password": os.environ["POSTGRES_PASSWORD"], "ssl": False,
            },
        })
        dashboard = metabase.call("POST", "/api/dashboard", {
            "name": DASHBOARD_NAME, "description": "Synthetic data from the HRCM project."})
        state = {"database": database["id"], "dashboard": dashboard["id"], "cards": {}}

    for query, title, display, settings, *_ in CARDS:
        body = {
            "name": title, "display": display, "visualization_settings": settings,
            "dataset_query": {"type": "native", "database": state["database"],
                              "native": {"query": load_query(query)}},
        }
        if query in state["cards"]:
            metabase.call("PUT", f"/api/card/{state['cards'][query]}", body)
        else:
            state["cards"][query] = metabase.call("POST", "/api/card", {"type": "question", **body})["id"]
        result = metabase.call("POST", f"/api/card/{state['cards'][query]}/query")
        if result.get("status") != "completed" or not result["data"]["rows"]:
            raise SystemExit(f"Query '{query}' failed or returned no rows: {result.get('error')}")
        print(f"  {title}: {len(result['data']['rows'])} rows")

    metabase.call("PUT", f"/api/dashboard/{state['dashboard']}", {"dashcards": [
        {"id": -index, "card_id": state["cards"][query], "col": column, "row": row,
         "size_x": width, "size_y": height, "parameter_mappings": [], "visualization_settings": {}}
        for index, (query, _, _, _, column, row, width, height) in enumerate(CARDS, start=1)
    ]})
    STATE_FILE.write_text(json.dumps(state, indent=2))
    print(f"Dashboard ready: {metabase.url}/dashboard/{state['dashboard']}")


if __name__ == "__main__":
    main()

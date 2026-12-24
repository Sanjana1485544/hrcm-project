"""Reproduce the figures and tables in docs/ from the seeded synthetic data.

Uses the same generator, SQL and models as the app, on an in-memory SQLite database, so it
needs neither Django nor Docker:  python scripts/generate_outcomes.py
"""
import csv
import json
import sqlite3
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analytics import load_query, query_names  # noqa: E402
from medical_records.synthetic import generate, table_name  # noqa: E402
from ml.billing_anomaly import flag_bills  # noqa: E402
from ml.claims_model import evaluate, out_of_fold_probabilities  # noqa: E402

BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({
    "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlepad": 12,
    "axes.axisbelow": True, "grid.color": GRID, "ytick.major.size": 0, "xtick.major.size": 0,
})


def score(data):
    claims = pd.DataFrame(data["InsuranceClaim"])
    ages = pd.DataFrame(data["Patient"]).set_index("id")["age"]
    claims["patient_age"] = claims["patient_id"].map(ages)
    bills = pd.DataFrame(data["Billing"])
    metrics = evaluate(claims)
    probability = out_of_fold_probabilities(claims)
    claimed = bills["id"].map(claims.groupby("bill_id")["claim_amount"].sum())
    size_only = flag_bills(bills)[1]
    bills["anomaly_score"], bills["is_flagged"] = flag_bills(bills.assign(claimed=claimed))
    metrics["flagged_by_size_only"] = set(bills.loc[size_only, "id"])
    predictions = pd.DataFrame({
        "claim_id": claims["id"], "source": "sklearn", "approval_probability": probability,
        "predicted_approved": probability >= 0.5})
    return claims, bills, predictions, metrics


def build_database(data, bills, predictions):
    connection = sqlite3.connect(":memory:")
    for model, rows in data.items():
        frame = bills if model == "Billing" else pd.DataFrame(rows)
        for column in frame.columns:
            if "date" in column:
                frame[column] = frame[column].astype(str)
        frame.to_sql(table_name(model), connection, index=False)
    predictions.to_sql(table_name("ClaimPrediction"), connection, index=False)
    return connection


def bars(ax, labels, values, color=BLUE, offset=0.0, width=0.5, label=None, fmt="{:.0f}%"):
    positions = np.arange(len(labels))
    drawn = ax.bar(positions + offset, values, width, color=color, label=label)
    ax.bar_label(drawn, [fmt.format(v) for v in values], padding=3, color=INK, fontsize=9)
    ax.set_xticks(positions, labels)
    ax.set_yticks([])


def save(fig, name, note):
    fig.text(0.01, 0.005, note, color=MUTED, fontsize=8)
    fig.savefig(ROOT / "docs" / "images" / name, dpi=140, facecolor="white")
    plt.close(fig)


def overview_figure(results):
    fig = plt.figure(figsize=(13, 11.5))
    grid = fig.add_gridspec(4, 12, height_ratios=[0.45, 1, 1, 1], hspace=0.62, wspace=1.0,
                            left=0.05, right=0.98, top=0.92, bottom=0.06)
    fig.suptitle("Revenue cycle overview, synthetic data", x=0.05, y=0.975, ha="left", fontsize=16, fontweight="bold")
    one = {name: results[name].iloc[0, 0] for name in
           ("total_billed", "total_collected", "collection_rate", "denial_rate")}
    tiles = [("Total billed", f"₹{one['total_billed'] / 1e7:.2f} crore"),
             ("Total collected", f"₹{one['total_collected'] / 1e7:.2f} crore"),
             ("Collection rate", f"{one['collection_rate']:.1f}%"),
             ("Claim denial rate", f"{one['denial_rate']:.1f}%")]
    for i, (label, value) in enumerate(tiles):
        ax = fig.add_subplot(grid[0, i * 3:i * 3 + 3])
        ax.axis("off")
        ax.text(0, 0.75, label, color=MUTED, fontsize=10)
        ax.text(0, 0.1, value, fontsize=21, fontweight="bold")

    monthly = results["monthly_revenue"]
    ax = fig.add_subplot(grid[1, :])
    x = np.arange(len(monthly))
    for column, color in (("billed", BLUE), ("collected", ORANGE)):
        ax.plot(x, monthly[column] / 1e5, color=color, lw=2, marker="o", ms=5, label=column.capitalize())
    ax.set_xticks(x, pd.to_datetime(monthly["bill_month"]).dt.strftime("%b %y"))
    ax.set_ylim(0)
    ax.grid(axis="y")
    ax.set_title("Billed and collected by month (₹ lakh; first and last months are partial)")
    ax.legend(frameon=False, ncols=2, loc="upper right", bbox_to_anchor=(1, 1.2))

    insurer = results["approval_by_insurer"]
    ax = fig.add_subplot(grid[2, :6])
    bars(ax, insurer["insurer"], insurer["approval_rate_pct"])
    ax.set_title("Claim approval rate by insurer")

    auth = results["approval_by_preauth"]
    ax = fig.add_subplot(grid[2, 6:])
    bars(ax, auth["hospital_type"], auth["with_pre_auth_pct"], BLUE, -0.18, 0.33, "With pre-authorisation")
    bars(ax, auth["hospital_type"], auth["without_pre_auth_pct"], ORANGE, 0.18, 0.33, "Without")
    ax.set_title("Approval rate by hospital type and pre-authorisation")
    ax.set_ylim(0, 118)
    ax.legend(frameon=False, ncols=2, loc="upper right", bbox_to_anchor=(1, 1.08), fontsize=9)

    visits = results["appointments_by_purpose"].copy()
    total = visits[["completed", "scheduled", "cancelled"]].sum(axis=1)
    ax = fig.add_subplot(grid[3, :6])
    bars(ax, visits["purpose"], total, fmt="{:.0f}")
    ax.set_title("Appointments by purpose")

    bands = results["prediction_bands"]
    ax = fig.add_subplot(grid[3, 6:])
    bars(ax, bands["band"], bands["actual_approval_rate_pct"])
    ax.set_xlabel("Predicted approval probability")
    ax.set_title("Actual approval rate in each prediction band")
    save(fig, "analytics_overview.png",
         "Drawn with matplotlib from analytics/queries/*.sql. This is not a Metabase screenshot.")


def model_figure(metrics):
    fig, (left, right) = plt.subplots(1, 2, figsize=(12, 4.9), gridspec_kw={"width_ratios": [1.15, 1]})
    fig.subplots_adjust(left=0.07, right=0.97, top=0.86, bottom=0.17, wspace=0.35)
    for kind, color in (("logistic_regression", BLUE), ("random_forest", ORANGE)):
        model = metrics["models"][kind]
        left.plot(model["roc_curve"]["fpr"], model["roc_curve"]["tpr"], color=color, lw=2,
                  label=f"{kind.replace('_', ' ').capitalize()} (AUC {model['roc_auc']:.3f})")
    left.plot([0, 1], [0, 1], color="#9c9c9c", lw=1, ls="--", label="Chance (AUC 0.500)")
    left.set(xlabel="False positive rate", ylabel="True positive rate", title="ROC on held-out claims")
    left.grid()
    left.legend(frameon=False, loc="lower right")
    matrix = np.array(metrics["models"]["logistic_regression"]["confusion_matrix"])
    right.imshow(matrix, cmap="Blues", vmin=0, vmax=matrix.max() * 1.3)
    for (row, column), value in np.ndenumerate(matrix):
        right.text(column, row, value, ha="center", va="center", fontsize=18, fontweight="bold",
                   color="white" if value > matrix.max() * 0.7 else INK)
    right.set_xticks([0, 1], ["Denied", "Approved"])
    right.set_yticks([0, 1], ["Denied", "Approved"])
    right.set(xlabel="Predicted", ylabel="Actual", title="Logistic regression, held-out claims")
    save(fig, "claim_model.png", f"Trained on {metrics['train_rows']} synthetic claims, tested on {metrics['test_rows']}.")


def anomaly_figure(bills):
    fig, ax = plt.subplots(figsize=(12, 4.6))
    fig.subplots_adjust(left=0.08, right=0.98, top=0.86, bottom=0.17)
    dates = pd.to_datetime(bills["bill_date"])
    for flagged, color, size, label in ((False, BLUE, 12, "Not flagged"), (True, ORANGE, 42, "Flagged for review")):
        chosen = bills["is_flagged"] == flagged
        ax.scatter(dates[chosen], bills.loc[chosen, "total_amount"], s=size, color=color, edgecolor="white",
                   linewidth=0.5, label=f"{label} ({chosen.sum():,})")
    ax.set_xlim(dates.min() - pd.Timedelta(days=8), dates.max() + pd.Timedelta(days=8))
    ax.set_yscale("log")
    ax.set_yticks([1e3, 1e4, 1e5], ["₹1,000", "₹10,000", "₹1,00,000"])
    ax.minorticks_off()
    ax.grid(axis="y")
    ax.set_title("Bills flagged by the Isolation Forest (log scale)")
    ax.legend(frameon=False, ncols=2, loc="upper right", bbox_to_anchor=(1, 1.16))
    save(fig, "billing_anomalies.png", "Synthetic data. Each point is one bill.")


def main():
    for folder in ("images", "results"):
        (ROOT / "docs" / folder).mkdir(parents=True, exist_ok=True)
    data, inflated = generate()
    claims, bills, predictions, metrics = score(data)
    caught = set(bills.loc[bills["is_flagged"], "id"]) & inflated
    metrics["billing_anomaly"] = {
        "bills": len(bills), "flagged": int(bills["is_flagged"].sum()),
        "deliberately_inflated": len(inflated), "inflated_and_flagged": len(caught),
        "inflated_and_flagged_without_the_link": len(metrics.pop("flagged_by_size_only") & inflated)}

    connection = build_database(data, bills, predictions)
    results = {name: pd.read_sql_query(load_query(name), connection) for name in query_names()}
    folder = ROOT / "data"
    folder.mkdir(exist_ok=True)
    for model, rows in data.items():
        (bills if model == "Billing" else pd.DataFrame(rows)).to_csv(folder / f"{model}.csv", index=False)
    predictions.to_csv(folder / "ClaimPrediction.csv", index=False)
    for name, frame in results.items():
        frame.to_csv(ROOT / "docs" / "results" / f"{name}.csv", index=False)

    overview_figure(results)
    model_figure(metrics)
    anomaly_figure(bills)
    for model in metrics["models"].values():
        del model["roc_curve"]
    (ROOT / "docs" / "results" / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")

    with open(ROOT / "insurance_claims.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["claim_amount", "patient_age", "has_pre_auth", "hospital_type", "approved", "provider"])
        for row in claims.itertuples():
            writer.writerow([row.claim_amount, row.patient_age, int(row.has_pre_auth), row.hospital_type,
                             int(row.approved), row.provider])
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()

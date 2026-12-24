"""Flag bills whose amount is unusual, using an Isolation Forest."""
import numpy as np
from sklearn.ensemble import IsolationForest

REVIEW_SHARE = 0.03  # share of bills a reviewer can look at


def flag_bills(bills, review_share=REVIEW_SHARE):
    """Return (scores, flags). A higher score is more unusual; only unusually large bills are flagged."""
    log_total = np.log1p(bills["total_amount"].astype(float).to_numpy())
    model = IsolationForest(n_estimators=300, random_state=42).fit(log_total.reshape(-1, 1))
    scores = -model.score_samples(log_total.reshape(-1, 1))
    large = log_total > np.median(log_total)
    budget = max(1, round(review_share * len(bills)))
    cutoff = np.sort(scores[large])[-min(budget, large.sum())]
    return scores, large & (scores >= cutoff)

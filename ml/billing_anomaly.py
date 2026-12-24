"""Flag bills that look wrong, using an Isolation Forest."""
import numpy as np
from sklearn.ensemble import IsolationForest

REVIEW_SHARE = 0.03  # share of bills a reviewer can look at


def flag_bills(bills, review_share=REVIEW_SHARE):
    """Return (scores, flags). A higher score is more unusual; only unusually large bills are flagged.

    Looks at the size of the bill and, when the linked claim is known, at how many times larger
    than the claim it is. A big bill can be right; one ten times its own claim rarely is.
    """
    total = bills["total_amount"].astype(float).to_numpy()
    features = [np.log1p(total)]
    if "claimed" in bills:
        claimed = bills["claimed"].astype(float).fillna(bills["total_amount"].astype(float)).to_numpy()
        features.append(np.log(total / claimed))
    table = np.column_stack(features)
    scores = -IsolationForest(n_estimators=300, random_state=42).fit(table).score_samples(table)
    large = total > np.median(total)
    budget = max(1, round(review_share * len(bills)))
    cutoff = np.sort(scores[large])[-min(budget, large.sum())]
    return scores, large & (scores >= cutoff)

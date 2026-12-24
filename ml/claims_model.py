"""Claim approval prediction with scikit-learn."""
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, roc_auc_score, roc_curve
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

NUMERIC = ["log_claim_amount", "patient_age", "has_pre_auth"]
CATEGORICAL = ["hospital_type", "provider"]


def features(claims):
    return pd.DataFrame({
        "log_claim_amount": np.log1p(claims["claim_amount"].astype(float)),
        "patient_age": claims["patient_age"].astype(float),
        "has_pre_auth": claims["has_pre_auth"].astype(int),
        "hospital_type": claims["hospital_type"],
        "provider": claims["provider"],
    })


def build(kind="logistic_regression"):
    estimators = {
        "majority_baseline": DummyClassifier(strategy="prior"),
        "logistic_regression": LogisticRegression(max_iter=1000),
        "random_forest": RandomForestClassifier(n_estimators=300, min_samples_leaf=10, random_state=42),
    }
    encode = ColumnTransformer([
        ("numeric", StandardScaler(), NUMERIC),
        ("categorical", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
    ])
    return make_pipeline(encode, estimators[kind])


def evaluate(claims):
    """Fit each model on 75% of claims and score it on the held-out 25%."""
    X, y = features(claims), claims["approved"].astype(int)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.25, stratify=y, random_state=42)
    result = {"train_rows": len(X_train), "test_rows": len(X_test), "models": {}}
    for kind in ("majority_baseline", "logistic_regression", "random_forest"):
        probability = build(kind).fit(X_train, y_train).predict_proba(X_test)[:, 1]
        predicted = probability >= 0.5
        fpr, tpr, _ = roc_curve(y_test, probability)
        result["models"][kind] = {
            "roc_auc": float(roc_auc_score(y_test, probability)),
            "accuracy": float(accuracy_score(y_test, predicted)),
            "f1": float(f1_score(y_test, predicted)),
            "confusion_matrix": confusion_matrix(y_test, predicted).tolist(),
            "roc_curve": {"fpr": fpr.tolist(), "tpr": tpr.tolist()},
        }
    return result


def out_of_fold_probabilities(claims):
    """Each claim is scored by a model that was not trained on it."""
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    return cross_val_predict(build(), features(claims), claims["approved"].astype(int),
                             cv=folds, method="predict_proba")[:, 1]


def denial_threshold(claims, target_recall=0.75):
    """Highest cut-off that still catches the target share of denials, using training claims only.

    Returns the cut-off and the held-out result with it.
    """
    X, y = features(claims), claims["approved"].astype(int)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.25, stratify=y, random_state=42)
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    risk = 1 - cross_val_predict(build(), X_train, y_train, cv=folds, method="predict_proba")[:, 1]
    cutoff = float(np.quantile(risk[y_train == 0], 1 - target_recall))
    flagged = 1 - build().fit(X_train, y_train).predict_proba(X_test)[:, 1] >= cutoff
    denied = (y_test == 0).to_numpy()
    return {"cutoff": cutoff, "denied": int(denied.sum()), "caught": int((flagged & denied).sum()),
            "flagged": int(flagged.sum()), "tested": len(y_test)}


def explain_parameters(claims):
    """Coefficients in a plain form, so any client can score a claim and show each reason."""
    model = build().fit(features(claims), claims["approved"].astype(int))
    encode, regression = model[0], model[-1]
    scaler, one_hot = encode.named_transformers_["numeric"], encode.named_transformers_["categorical"]
    weights = regression.coef_[0]
    numeric = {name: {"mean": float(m), "scale": float(s), "weight": float(w)}
               for name, m, s, w in zip(NUMERIC, scaler.mean_, scaler.scale_, weights)}
    position, categorical = len(NUMERIC), {}
    for column, values in zip(CATEGORICAL, one_hot.categories_):
        categorical[column] = {str(v): float(weights[position + i]) for i, v in enumerate(values)}
        position += len(values)
    average = {c: float(claims[c].map(categorical[c]).mean()) for c in CATEGORICAL}
    return {"intercept": float(regression.intercept_[0]), "numeric": numeric, "categorical": categorical, "average": average}

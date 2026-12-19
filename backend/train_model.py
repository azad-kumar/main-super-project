"""
Train the loan-evaluation XGBoost model on the synthetic credit analyst DB.

One training row = one loan application snapshot: customer profile fields
joined to the loan's own features (amount, tenure), with the loan's
`is_default` as the target. This mirrors the credit-risk project's pattern:
SimpleImputer + LabelEncoder + feature_columns.pkl + metrics.json.

Artifacts written to models/:
  xgb_model.pkl, feature_columns.pkl, label_encoders.pkl,
  num_imputer.pkl, cat_imputer.pkl, metrics.json

Usage:
    python train_model.py
"""
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "credit_analyst.db"
MODELS_DIR = ROOT / "models"

# These are exactly the fields the bank's loan-evaluation form collects,
# plus the loan's own requested amount/tenure. Keep in sync with api_loan.
FORM_FEATURES = [
    "age", "gender", "country", "state", "education", "occupation",
    "employment_status", "monthly_income", "credit_score",
    "active_loans", "total_outstanding", "max_overdue_days",
    "requested_amount", "requested_tenure",
]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build_dataset() -> pd.DataFrame:
    log(f"Reading {DB_PATH} ...")
    conn = _sqlite_conn()
    cust = pd.read_sql("select * from customers", conn)
    loans = pd.read_sql(
        "select loan_id, customer_id, amount, tenure_months, is_default from loans", conn
    )
    ds = loans.merge(
        cust.drop(columns=["name"]),
        on="customer_id",
        how="inner",
    ).drop(columns=["customer_id", "loan_id"])
    ds = ds.rename(columns={"amount": "requested_amount", "tenure_months": "requested_tenure"})
    log(f"  training rows={len(ds)}  default_rate={ds['is_default'].mean():.4f}")
    return ds


_conn = None


def _sqlite_conn():
    global _conn
    import sqlite3

    if _conn is None:
        _conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True, check_same_thread=False)
    return _conn


def main() -> None:
    ds = build_dataset()
    y = ds["is_default"].to_numpy()
    X = ds[FORM_FEATURES]
    log(f"  class balance -> 0: {(y == 0).sum()}, 1: {(y == 1).sum()}")

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    NUMERIC_COLS = [
        "age", "monthly_income", "credit_score", "active_loans",
        "total_outstanding", "max_overdue_days", "requested_amount", "requested_tenure",
    ]
    CAT_COLS = [
        "gender", "country", "state", "education", "occupation", "employment_status",
    ]
    num_cols = [c for c in NUMERIC_COLS if c in X_train.columns]
    cat_cols = [c for c in CAT_COLS if c in X_train.columns]
    log(f"  numeric={len(num_cols)} categorical={len(cat_cols)}")

    num_imputer = SimpleImputer(strategy="median").fit(X_train[num_cols])
    cat_imputer = SimpleImputer(strategy="most_frequent").fit(X_train[cat_cols])
    label_encoders = {}
    for col in cat_cols:
        le = LabelEncoder()
        label_encoders[col] = le.fit(X_train[col].astype(str).fillna("NA"))

    def prepare(frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        out[num_cols] = num_imputer.transform(out[num_cols].astype(float))
        cats = cat_imputer.transform(out[cat_cols])
        for col in cat_cols:
            s = pd.Series(cats[:, cat_cols.index(col)], index=out.index)
            missing = s.isna()
            if missing.any():
                s = s.mask(missing, "NA")
            out[col] = label_encoders[col].transform(s.astype(str))
        return out

    feature_columns = sorted(X_train.columns.tolist())
    Xtr = prepare(X_train)[feature_columns]
    Xte = prepare(X_test)[feature_columns]

    log("Training XGBoost ...")
    t0 = time.time()
    xgb = XGBClassifier(
        n_estimators=400,
        max_depth=6,
        learning_rate=0.1,
        subsample=0.8,
        colsample_bytree=0.8,
        objective="binary:logistic",
        eval_metric="auc",
        n_jobs=-1,
        tree_method="hist",
    )
    xgb.fit(Xtr, y_train)
    log(f"  done in {time.time() - t0:.1f}s")

    proba = xgb.predict_proba(Xte)[:, 1]
    pred = (proba >= 0.5).astype(int)
    metrics = {
        "XGBoost": {
            "accuracy": round(float(accuracy_score(y_test, pred)), 4),
            "precision": round(float(precision_score(y_test, pred, zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, pred, zero_division=0)), 4),
            "f1": round(float(f1_score(y_test, pred, zero_division=0)), 4),
            "roc_auc": round(float(roc_auc_score(y_test, proba)), 4),
        }
    }
    log("=== Model metrics ===")
    print(json.dumps(metrics, indent=2))

    imp = pd.Series(xgb.feature_importances_, index=xgb.get_booster().feature_names)
    log("Top 10 features:")
    print(imp.sort_values(ascending=False).head(10).to_string())

    MODELS_DIR.mkdir(exist_ok=True)
    joblib.dump(xgb, MODELS_DIR / "xgb_model.pkl")
    joblib.dump(label_encoders, MODELS_DIR / "label_encoders.pkl")
    joblib.dump(num_imputer, MODELS_DIR / "num_imputer.pkl")
    joblib.dump(cat_imputer, MODELS_DIR / "cat_imputer.pkl")
    joblib.dump(feature_columns, MODELS_DIR / "feature_columns.pkl")
    (MODELS_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))
    log(f"Artifacts written to {MODELS_DIR}/")

    auc = metrics["XGBoost"]["roc_auc"]
    if auc < 0.78:
        log(f"WARNING: ROC-AUC {auc} < 0.78 target — model quality is weak")


if __name__ == "__main__":
    main()

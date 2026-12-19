"""
Load the trained loan-evaluation model + preprocessing artifacts, and expose
`predict_application(form) -> dict` that mirrors the credit-risk project's
predictor pattern (same imputation/label-encoding path as training).
"""
import os
import time
from pathlib import Path

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parent
MODELS_DIR = Path(os.environ.get("CREDIT_ANALYST_MODELS_DIR", str(ROOT / "models")))

_t0 = time.time()
model = joblib.load(MODELS_DIR / "xgb_model.pkl")
feature_columns = joblib.load(MODELS_DIR / "feature_columns.pkl")
label_encoders = joblib.load(MODELS_DIR / "label_encoders.pkl")
num_imputer = joblib.load(MODELS_DIR / "num_imputer.pkl")
cat_imputer = joblib.load(MODELS_DIR / "cat_imputer.pkl")
_loaded_in = time.time() - _t0

NUM_COLS = [c for c in num_imputer.feature_names_in_]
CAT_COLS = [c for c in cat_imputer.feature_names_in_]

# Per-column mode from the cat imputer: fallback for values never seen in
# training (e.g. a new country/state in the bank form) so LabelEncoder does
# not crash on an unknown class.
_CAT_MODES = {
    col: v for col, v in zip(CAT_COLS, cat_imputer.statistics_)
}


def predict_application(form: dict) -> dict:
    """Run the loan-evaluation model on a raw application-form dict.

    Returns {default_probability, risk_class, decision, top_factors}.
    `top_factors` ranks the request's most risk-relevant fields by the
    model's global feature importances.
    """
    row = pd.DataFrame([form])
    row = row.drop(columns=["customer_id", "name"], errors="ignore")
    # API form uses requested_tenure_months; the model feature is requested_tenure
    if "requested_tenure_months" in row.columns:
        row = row.rename(columns={"requested_tenure_months": "requested_tenure"})

    row[NUM_COLS] = num_imputer.transform(row[NUM_COLS].astype(float))
    cats = pd.DataFrame(cat_imputer.transform(row[CAT_COLS]), columns=CAT_COLS, index=row.index)
    for col in CAT_COLS:
        s = cats[col]
        missing = s.isna()
        if missing.any():
            cats[col] = s.mask(missing, "NA")
    for col, enc in label_encoders.items():
        if col in cats.columns:
            known = set(enc.classes_)
            vals = cats[col].astype(str)
            cats[col] = vals.map(lambda v: v if v in known else _CAT_MODES.get(col, "NA"))
            cats[col] = enc.transform(cats[col])
    prepared = row
    prepared[CAT_COLS] = cats
    prepared = prepared[feature_columns]

    probability = float(model.predict_proba(prepared)[0][1])
    proba = round(probability, 4)

    try:
        imp = model.get_booster().get_score(importance_type="gain")
        if not imp:
            imp = dict(zip(feature_columns, model.feature_importances_))
    except AttributeError:
        imp = dict(zip(feature_columns, model.feature_importances_))
    ranked = sorted(imp.items(), key=lambda kv: -kv[1])
    top_factors = [
        {"feature": name, "gain": round(gain / max(max(imp.values()), 1e-9), 4)}
        for name, gain in ranked[:6]
        if gain > 0
    ]

    from pricing import decision, risk_class  # local import to avoid cycle at startup

    return {
        "default_probability": proba,
        "risk_class": risk_class(probability),
        "decision": decision(probability),
        "top_factors": top_factors,
    }

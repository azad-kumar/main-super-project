"""
Generate a synthetic customer + loan database for the Super Credit Analyst.

Tables written to data/credit_analyst.db:
  customers - one row per customer with profile + bureau aggregates + masked CX fields
  loans     - current + historical loans per customer

Fully vectorized so generation finishes in seconds for 50k customers / 150k loans.

Usage:
    python data_generator.py
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "credit_analyst.db"
N_CUSTOMERS = 50_000
SEED = 42
TODAY = pd.Timestamp("2026-06-30")

# Macro snapshot (per country) used by the pricing engine.
MACRO_SNAPSHOT = {
    "USA": {"policy_rate": 4.5, "cpi_yoy": 2.6, "unemployment": 4.1},
    "India": {"policy_rate": 6.5, "cpi_yoy": 4.9, "unemployment": 7.6},
    "Germany": {"policy_rate": 2.9, "cpi_yoy": 2.2, "unemployment": 3.8},
    "Brazil": {"policy_rate": 11.5, "cpi_yoy": 4.4, "unemployment": 7.9},
    "UK": {"policy_rate": 4.0, "cpi_yoy": 2.7, "unemployment": 4.4},
    "France": {"policy_rate": 3.4, "cpi_yoy": 2.3, "unemployment": 7.1},
    "Japan": {"policy_rate": 0.8, "cpi_yoy": 1.8, "unemployment": 2.6},
    "Mexico": {"policy_rate": 8.5, "cpi_yoy": 4.1, "unemployment": 2.9},
    "Australia": {"policy_rate": 3.85, "cpi_yoy": 2.5, "unemployment": 4.2},
    "South Africa": {"policy_rate": 7.25, "cpi_yoy": 3.8, "unemployment": 31.8},
}

# Country -> (states, per-capita monthly income USD median, default risk multiplier)
COUNTRIES = {
    "USA": (["California", "Texas", "New York", "Florida", "Illinois", "Washington", "Ohio", "Georgia"], 4200, 1.0),
    "India": (["Maharashtra", "Karnataka", "Delhi", "Tamil Nadu", "Uttar Pradesh", "Gujarat"], 320, 1.25),
    "Germany": (["Berlin", "Bavaria", "Hamburg", "Hessen", "North Rhine-Westphalia"], 4000, 0.85),
    "Brazil": (["Sao Paulo", "Rio de Janeiro", "Minas Gerais", "Bahia", "Pernambuco"], 900, 1.4),
    "UK": (["England", "Scotland", "Wales", "Northern Ireland"], 3800, 0.95),
    "France": (["Ile-de-France", "Auvergne-Rhone-Alpes", "Occitanie", "Normandy"], 3600, 1.0),
    "Japan": (["Tokyo", "Osaka", "Hokkaido", "Kyoto"], 3900, 0.75),
    "Mexico": (["Mexico City", "Jalisco", "Nuevo Leon", "Baja California"], 700, 1.35),
    "Australia": (["New South Wales", "Victoria", "Queensland", "Western Australia"], 4500, 0.9),
    "South Africa": (["Gauteng", "Western Cape", "KwaZulu-Natal", "Eastern Cape"], 750, 1.5),
}
COUNTRY_NAMES = list(COUNTRIES.keys())

EDUCATION = ["Primary", "Secondary", "Bachelor", "Master", "PhD"]
OCCUPATION = ["Engineer", "Doctor", "Teacher", "IT Professional", "Finance",
              "Skilled Labor", "Civil Servant", "Self-employed", "Artist", "Retired"]
EMPLOYMENT_STATUS = ["Employed", "Self-employed", "Retired", "Unemployed", "Businessman"]
GENDERS = ["Male", "Female"]
EDU_MULT = {"Primary": 0.7, "Secondary": 1.0, "Bachelor": 1.35, "Master": 1.6, "PhD": 1.8}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def write_macro_snapshot() -> None:
    out = {
        country: {**values, "as_of_date": TODAY.strftime("%Y-%m-%d")}
        for country, values in MACRO_SNAPSHOT.items()
    }
    path = DB_PATH.parent / "macro_snapshot.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2))
    log(f"  macro snapshot -> {path}")


def _emi(amount: float, annual_rate: float, months: int) -> float:
    """Monthly payment for a reducing-balance loan."""
    rate = annual_rate / 100 / 12
    if rate == 0:
        return amount / months
    return amount * rate * (1 + rate) ** months / ((1 + rate) ** months - 1)


def _mask_phone(phone_str: str) -> str:
    s = str(phone_str)
    if len(s) <= 4:
        return s
    return "XXX-XXX-" + s[-4:]


def _mask_address(addr_str: str) -> str:
    s = str(addr_str)
    if not s or s.strip() == "":
        return "---"
    # Simple masking: show first 3 chars of city, state
    parts = s.split(",")
    city_part = parts[0] if parts else s
    state_part = parts[-1] if len(parts) > 1 else ""
    city_masked = ("XXX" + city_part[-3:]) if len(city_part) > 3 else city_part
    return f"{city_masked}, {state_part}"


def gen_customers(rng: np.random.Generator, n: int) -> pd.DataFrame:
    country = rng.choice(COUNTRY_NAMES, size=n, p=None)
    state = np.array([rng.choice(COUNTRIES[c][0]) for c in country])
    income_med = np.array([COUNTRIES[c][1] for c in country])
    risk_mult = np.array([COUNTRIES[c][2] for c in country])

    age = np.clip(rng.normal(44, 13, size=n), 18, 82).astype(int)
    gender = rng.choice(GENDERS, size=n, p=[0.55, 0.45])
    education = rng.choice(EDUCATION, size=n, p=[0.12, 0.28, 0.36, 0.17, 0.07])
    occupation = rng.choice(OCCUPATION, size=n,
                            p=[0.14, 0.08, 0.13, 0.15, 0.11, 0.10, 0.08, 0.10, 0.04, 0.07])
    employment_status = rng.choice(EMPLOYMENT_STATUS, size=n, p=[0.42, 0.16, 0.12, 0.14, 0.16])

    edu_mult = np.array([EDU_MULT[e] for e in education])
    emp_mult = np.select(
        [(employment_status == "Retired"), (employment_status == "Unemployed"), (employment_status == "Self-employed")],
        [0.8, 0.35, 1.1], default=1.0,
    )
    age_mult = np.clip(0.8 + (age - 20) * 0.012, 0.8, 1.9)
    noise = np.exp(rng.normal(0, 0.45, size=n))
    monthly_income = np.round(income_med * edu_mult * emp_mult * age_mult * noise, 2)

    base_score = (
        520
        + np.clip((np.log(monthly_income + 1) - 4.6) * 45, -60, 90)
        + np.select([(employment_status == "Unemployed"), (employment_status == "Retired")],
                    [-70, -15], default=20)
        + np.clip((age - 21) * 1.2, 0, 30)
        + rng.normal(0, 70, size=n)
        - risk_mult * 15
    )
    credit_score = np.clip(base_score, 300, 850).astype(int)
    risk_hist = (850 - credit_score) / 550
    historical_overdue_depth = (
        rng.poisson(0.4 + risk_hist * 6.0, size=n) * rng.integers(1, 120, size=n)
    )
    max_overdue_days = np.where(
        rng.random(n) < 0.15 + risk_hist * 0.55,
        np.clip(historical_overdue_depth, 1, 365),
        0,
    ).astype(int)

    # Masked phone: keep last 4 digits, mask the rest
    phones = [_mask_phone(p) for p in rng.choice(["555-123-4567", "202-555-0123", "310-555-0199", "718-555-1234", "312-555-1234"], size=n)]

    addresses = [_mask_address(a) for a in rng.choice([
        "123 Main St, Anytown, USA",
        "456 Oak Ave, Boston, MA",
        "789 Pine Rd, Chicago, IL",
        "101 Maple Dr, Denver, CO",
        "202 Summit Dr, Seattle, WA"
    ], size=n)]

    return pd.DataFrame({
        "customer_id": np.arange(1, n + 1),
        "name": [f"Cust_{i:05d}" for i in np.arange(1, n + 1)],
        "age": age, "gender": gender, "country": country, "state": state,
        "education": education, "occupation": occupation,
        "employment_status": employment_status,
        "monthly_income": monthly_income, "credit_score": credit_score,
        "max_overdue_days": max_overdue_days,
        "phone": phones,
        "address": addresses,
        "previous_loans": rng.integers(0, 5, size=n),
    })


def gen_loans(rng: np.random.Generator, customers: pd.DataFrame):
    """Vectorized: 1-6 loans per customer, mix of current + historical."""
    c = customers.set_index("customer_id")
    n_loans = rng.integers(1, 7, size=len(c))
    customer_ids = np.repeat(c.index.values, n_loans)
    m = len(customer_ids)
    sub = c.loc[customer_ids].reset_index()

    tenures = np.array([12, 24, 36, 48, 60, 84, 120, 180])
    tenure_p = np.array([0.15, 0.20, 0.20, 0.15, 0.12, 0.08, 0.06, 0.04])
    tenure = rng.choice(tenures, size=m, p=tenure_p)

    amount = np.round(
        np.clip(sub["monthly_income"].to_numpy() * rng.uniform(3, 30, size=m), 500, 400_000), -2
    )
    risk01 = (850 - sub["credit_score"].to_numpy()) / 550
    interest_rate = np.round(
        np.clip(4.0 + risk01 * 18 + rng.normal(0, 1.0, size=m), 1.5, 24.0), 2
    )
    monthly_payment = np.round(
        np.vectorize(_emi)(amount, interest_rate, tenure), 2
    )

    # newest loan (j==0) per customer is the "current" one; mark it via group order.
    is_current = np.zeros(m, dtype=bool)
    for grp_idx in np.split(np.arange(m), np.cumsum(n_loans)[:-1]):
        is_current[grp_idx[0]] = True

    age_months = np.empty(m, dtype=int)
    cur_age = rng.integers(0, 30, size=m)
    hist_age = rng.integers(1, 36, size=m)
    age_months[is_current] = np.minimum(cur_age[is_current], tenure[is_current])
    age_months[~is_current] = hist_age[~is_current]
    disbursed_days = (age_months + np.where(is_current, 0, tenure)) * 30.44
    disbursed_date = (TODAY - pd.to_timedelta(disbursed_days, unit="D")).strftime("%Y-%m-%d")

    # Latent risk at disbursement: credit quality + debt load + past
    # delinquency history + country risk. Outcome is nearly deterministic
    # (default if latent risk above the 90th percentile) with mild noise,
    # which is how real credit datasets behave — it keeps the default rate
    # ~10% and gives the XGBoost model a learnable signal.
    emi = monthly_payment
    dti_frac = emi / np.maximum(sub["monthly_income"].to_numpy(), 1.0)
    past_overdue = sub["max_overdue_days"].to_numpy().astype(float)
    country_risk = np.array([COUNTRIES[c][2] for c in sub["country"]])
    latent = (
        -(sub["credit_score"].to_numpy() - 500) / 350.0
        + np.clip(dti_frac - 0.2, -0.1, 1.5) * 0.9
        + np.minimum(past_overdue, 365) / 365.0 * 0.8
        + (country_risk - 0.75) * 0.35
        + rng.normal(0, 0.4, m)
    )
    threshold = np.percentile(latent, 90)
    defaulted = latent > threshold
    overdue_now = defaulted & is_current
    matured = is_current & ~defaulted & (age_months >= tenure)
    active = is_current & ~defaulted & ~matured
    paid = ~is_current & ~defaulted

    status = np.empty(m, dtype=object)
    status[defaulted & ~is_current] = "defaulted"
    status[overdue_now] = "overdue"
    status[matured] = "paid"
    status[active] = "active"
    status[paid] = "paid"
    is_default = defaulted.astype(int)

    balance = np.zeros(m)
    live = active | overdue_now
    progress = np.clip(age_months[live] / tenure[live], 0, 1)
    balance[live] = np.round(np.maximum(amount[live] * (1 - progress), amount[live] * 0.05), 2)

    loans = pd.DataFrame({
        "loan_id": np.arange(1, m + 1),
        "customer_id": customer_ids,
        "amount": amount,
        "interest_rate": interest_rate,
        "tenure_months": tenure,
        "disbursed_date": disbursed_date,
        "status": status,
        "monthly_payment": monthly_payment,
        "outstanding_balance": balance,
        "is_default": is_default,
    })

    # Backfill customer bureau aggregates
    cust = c.copy()
    cust["active_loans"] = 0
    cust["total_outstanding"] = 0.0
    # max_overdue_days already carries the customer's PAST history from
    # gen_customers; add this loan's current overdue days if it's overdue now.
    cust["max_overdue_days"] = cust["max_overdue_days"].fillna(0).astype(int)
    now_overdue = loans[loans["status"] == "overdue"].copy()
    now_overdue["cur_days"] = now_overdue["outstanding_balance"].map(lambda b: 30)  # ~1 payment cycle
    cust.loc[cust.index.isin(now_overdue["customer_id"]), "max_overdue_days"] = np.maximum(
        cust["max_overdue_days"],
        now_overdue.groupby("customer_id")["cur_days"].max().reindex(cust.index, fill_value=0),
    )
    live_df = loans[loans["status"].isin(["active", "overdue"])]
    agg = live_df.groupby("customer_id").agg(
        active_loans=("loan_id", "count"),
        total_outstanding=("outstanding_balance", "sum"),
    )
    cust["active_loans"] = agg["active_loans"].reindex(cust.index, fill_value=0).astype(int)
    cust["total_outstanding"] = agg["total_outstanding"].reindex(cust.index, fill_value=0.0).round(2)
    return cust.reset_index(), loans


def main() -> None:
    log(f"Generating {N_CUSTOMERS} synthetic customers + loans ...")
    rng = np.random.default_rng(SEED)
    customers = gen_customers(rng, N_CUSTOMERS)
    t0 = time.time()
    customers, loans = gen_loans(rng, customers)
    log(f"  customers={len(customers)} loans={len(loans)} (gen {time.time()-t0:.1f}s)")
    log(f"  default rate={loans['is_default'].mean():.4f}")
    log(f"  active/overdue loans={loans['status'].isin(['active','overdue']).mean():.4f}")
    write_macro_snapshot()

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    engine = create_engine(f"sqlite:///{DB_PATH.as_posix()}")
    with engine.begin() as conn:
        customers.to_sql("customers", conn, if_exists="replace", index=False, chunksize=10_000)
        loans.to_sql("loans", conn, if_exists="replace", index=False, chunksize=10_000)
        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_loans_customer ON loans(customer_id)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_customers_country ON customers(country, state)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_customers_age ON customers(age)"))
    log(f"Done -> {DB_PATH}")


if __name__ == "__main__":
    main()
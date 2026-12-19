"""
Generate a synthetic customer + loan database for the Super Credit Analyst.

Tables written to data/credit_analyst.db:
  customers  - one row per customer with profile + bureau aggregates
  loans      - current + historical loans per customer

Usage:
    python data_generator.py
"""
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "credit_analyst.db"
N_CUSTOMERS = 50_000
SEED = 42

# Country -> (states, per-capita monthly income USD median, default risk multiplier)
COUNTRIES = {
    "USA": (
        ["California", "Texas", "New York", "Florida", "Illinois", "Washington", "Ohio", "Georgia"],
        4200, 1.0,
    ),
    "India": (
        ["Maharashtra", "Karnataka", "Delhi", "Tamil Nadu", "Uttar Pradesh", "Gujarat"],
        320, 1.25,
    ),
    "Germany": (
        ["Berlin", "Bavaria", "Hamburg", "Hessen", "North Rhine-Westphalia"],
        4000, 0.85,
    ),
    "Brazil": (
        ["Sao Paulo", "Rio de Janeiro", "Minas Gerais", "Bahia", "Pernambuco"],
        900, 1.4,
    ),
    "UK": (
        ["England", "Scotland", "Wales", "Northern Ireland"],
        3800, 0.95,
    ),
    "France": (
        ["Ile-de-France", "Auvergne-Rhone-Alpes", "Occitanie", "Normandy"],
        3600, 1.0,
    ),
    "Japan": (
        ["Tokyo", "Osaka", "Hokkaido", "Kyoto"],
        3900, 0.75,
    ),
    "Mexico": (
        ["Mexico City", "Jalisco", "Nuevo Leon", "Baja California"],
        700, 1.35,
    ),
    "Australia": (
        ["New South Wales", "Victoria", "Queensland", "Western Australia"],
        4500, 0.9,
    ),
    "South Africa": (
        ["Gauteng", "Western Cape", "KwaZulu-Natal", "Eastern Cape"],
        750, 1.5,
    ),
}
COUNTRY_NAMES = list(COUNTRIES.keys())

EDUCATION = ["Primary", "Secondary", "Bachelor", "Master", "PhD"]
OCCUPATION = [
    "Engineer", "Doctor", "Teacher", "IT Professional", "Finance",
    "Skilled Labor", "Civil Servant", "Self-employed", "Artist", "Retired",
]
EMPLOYMENT_STATUS = ["Employed", "Self-employed", "Retired", "Unemployed", "Businessman"]
GENDERS = ["Male", "Female"]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def gen_customers(rng: np.random.Generator, n: int) -> pd.DataFrame:
    country = rng.choice(COUNTRY_NAMES, size=n, p=None)  # uniform
    state = np.array([rng.choice(COUNTRIES[c][0]) for c in country])
    income_med = np.array([COUNTRIES[c][1] for c in country])

    age = np.clip(rng.normal(44, 13, size=n), 18, 82).astype(int)
    gender = rng.choice(GENDERS, size=n, p=[0.55, 0.45])

    edu_prob = [0.12, 0.28, 0.36, 0.17, 0.07]
    education = rng.choice(EDUCATION, size=n, p=edu_prob)
    occupation = rng.choice(OCCUPATION, size=n,
                            p=[0.14, 0.08, 0.13, 0.15, 0.11, 0.10, 0.08, 0.10, 0.04, 0.07])
    emp_prob = [0.42, 0.16, 0.12, 0.14, 0.16]
    employment_status = rng.choice(EMPLOYMENT_STATUS, size=n, p=emp_prob)

    # Income: lognormal around country median, adjusted by education/employment/age
    edu_factor = np.array(["Primary", "Secondary", "Bachelor", "Master", "PhD"]).index(
        [education[i] for i in range(n)]
    )
    edu_mult = np.array([0.7, 1.0, 1.35, 1.6, 1.8])[edu_factor]
    emp_mult = np.select(
        [
            (employment_status == "Retired"),
            (employment_status == "Unemployed"),
            (employment_status == "Self-employed"),
        ],
        [0.8, 0.35, 1.1],
        default=1.0,
    )
    age_mult = np.clip(0.8 + (age - 20) * 0.012, 0.8, 1.9)
    noise = np.exp(rng.normal(0, 0.45, size=n))
    monthly_income = np.round(income_med * edu_mult * emp_mult * age_mult * noise, 2)

    # Credit score 300-850: driven by income, employment, age, country risk + noise
    risk_mult = np.array([COUNTRIES[c][2] for c in country])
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

    df = pd.DataFrame(
        {
            "customer_id": np.arange(1, n + 1),
            "name": [f"Cust_{i:05d}" for i in np.arange(1, n + 1)],
            "age": age,
            "gender": gender,
            "country": country,
            "state": state,
            "education": education,
            "occupation": occupation,
            "employment_status": employment_status,
            "monthly_income": monthly_income,
            "credit_score": credit_score,
        }
    )
    return df


def _emi(amount: float, annual_rate: float, months: int) -> float:
    """Monthly payment for a reducing-balance (reducing) loan."""
    r = annual_rate / 100 / 12
    if r == 0:
        return amount / months
    return amount * r * (1 + r) ** months / ((1 + r) ** months - 1)


def gen_loans(rng: np.random.Generator, customers: pd.DataFrame) -> pd.DataFrame:
    """1-6 loans per customer; mix of current and historical."""
    rows = []
    loan_id = 1
    today = pd.Timestamp("2026-06-30")

    for _, c in customers.iterrows():
        n_loans = int(rng.integers(1, 7))  # 1..6
        active_now = 0
        outstanding = 0.0
        max_overdue = 0
        for j in range(n_loans):
            is_current = j == 0  # newest loan first, may still be active
            tenure = int(rng.choice([12, 24, 36, 48, 60, 84, 120, 180], p=[0.15, 0.2, 0.2, 0.15, 0.12, 0.08, 0.06, 0.04]))
            amount = float(np.clip(c["monthly_income"] * rng.uniform(3, 30), 500, 400_000))
            amount = round(amount, -2)  # round to nearest 100
            # Rates: base on risk + country risk premium + macro-ish component
            risk01 = (850 - c["credit_score"]) / 550
            base_rate = 4.0 + risk01 * 18 + rng.normal(0, 1.0)
            interest_rate = float(np.clip(base_rate, 1.5, 24.0))
            monthly_payment = round(_emi(amount, interest_rate, tenure), 2)

            if is_current:
                age_months = int(rng.integers(0, min(tenure, 30)))
                disbursed = today - pd.DateOffset(months=age_months)
                if age_months >= tenure:
                    status = "paid"
                    balance = 0.0
                else:
                    balance = round(max(amount * (1 - age_months / tenure), amount * 0.05), 2)
                    active_now += 1
                    outstanding += balance
                    status = "active"
                    if rng.random() < 0.12 * (1 + risk01):
                        status = "overdue"
                        overdue_days = int(rng.integers(7, 90))
                        max_overdue = max(max_overdue, overdue_days)
                    else:
                        overdue_days = 0
                is_default = 0
            else:
                # historical loan: closed before today, older than current
                age_months = int(rng.integers(1, 36))
                disbursed = today - pd.DateOffset(months=age_months + tenure)
                # outcome driven by risk profile
                p_default = 0.04 + risk01 * 0.22
                is_default = int(rng.random() < p_default)
                if is_default:
                    status = "defaulted"
                    balance = 0.0
                    max_overdue = max(max_overdue, int(rng.integers(90, 365)))
                else:
                    status = "paid"
                    balance = 0.0
                    overdue_days = 0

            rows.append(
                {
                    "loan_id": loan_id,
                    "customer_id": c["customer_id"],
                    "amount": amount,
                    "interest_rate": round(interest_rate, 2),
                    "tenure_months": tenure,
                    "disbursed_date": str(disbursed.date()),
                    "status": status,
                    "monthly_payment": monthly_payment,
                    "outstanding_balance": balance,
                    "is_default": is_default,
                }
            )
            loan_id += 1

    loans = pd.DataFrame(rows)

    # backfill customer bureau aggregates
    cust = customers.set_index("customer_id")
    cust["active_loans"] = 0
    cust["total_outstanding"] = 0.0
    cust["max_overdue_days"] = 0
    for cid, grp in loans.groupby("customer_id"):
        live = grp[grp["status"].isin(["active", "overdue"])]
        cust.loc[cid, "active_loans"] = len(live)
        cust.loc[cid, "total_outstanding"] = round(float(live["outstanding_balance"].sum()), 2)
        cust.loc[cid, "max_overdue_days"] = int(grp["is_default"].max() * 365)
    return cust.reset_index(), loans


def main() -> None:
    log(f"Generating {N_CUSTOMERS} synthetic customers + loans ...")
    rng = np.random.default_rng(SEED)
    customers = gen_customers(rng, N_CUSTOMERS)
    customers, loans = gen_loans(rng, customers)

    log(f"  customers={len(customers)} loans={len(loans)}")
    log(f"  default rate={loans['is_default'].mean():.4f}")
    log(f"  active loans={(loans['status'].isin(['active', 'overdue'])).mean():.4f} of loans")

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    engine = create_engine(f"sqlite:///{DB_PATH.as_posix()}")
    with engine.begin() as conn:
        customers.to_sql("customers", conn, if_exists="replace", index=False, chunksize=10_000)
        loans.to_sql("loans", conn, if_exists="replace", index=False, chunksize=10_000)
        from sqlalchemy import text

        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_loans_customer ON loans(customer_id)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_customers_country ON customers(country, state)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_customers_age ON customers(age)"))
    log(f"Done -> {DB_PATH}")


if __name__ == "__main__":
    main()

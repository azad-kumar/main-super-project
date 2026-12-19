"""
Database configuration for the Super Credit Analyst backend.

Uses a local SQLite store (data/credit_analyst.db) created by data_generator.
To use PostgreSQL instead, set CREDIT_ANALYST_DATABASE_URL, e.g.

    postgresql+psycopg2://USER:PASSWORD@localhost:5432/credit_analyst_db

Never hardcode credentials in source files.
"""
import os
from pathlib import Path

from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parent
DEFAULT_SQLITE_URL = "sqlite:///" + str((ROOT / "data" / "credit_analyst.db").as_posix())

DATABASE_URL = os.environ.get("CREDIT_ANALYST_DATABASE_URL", DEFAULT_SQLITE_URL)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)


def init_schema() -> None:
    """Create tables if they do not exist (idempotent)."""
    ddl = [
        """
        CREATE TABLE IF NOT EXISTS customers (
            customer_id        INTEGER PRIMARY KEY,
            name               TEXT NOT NULL,
            age               INTEGER NOT NULL,
            gender            TEXT NOT NULL,
            country           TEXT NOT NULL,
            state             TEXT NOT NULL,
            education         TEXT NOT NULL,
            occupation        TEXT NOT NULL,
            employment_status TEXT NOT NULL,
            monthly_income    REAL NOT NULL,
            credit_score      INTEGER NOT NULL,
            active_loans      INTEGER NOT NULL DEFAULT 0,
            total_outstanding REAL NOT NULL DEFAULT 0,
            max_overdue_days  INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS loans (
            loan_id          INTEGER PRIMARY KEY,
            customer_id      INTEGER NOT NULL REFERENCES customers(customer_id),
            amount           REAL NOT NULL,
            interest_rate    REAL NOT NULL,
            tenure_months    INTEGER NOT NULL,
            disbursed_date   TEXT NOT NULL,
            status           TEXT NOT NULL,
            monthly_payment  REAL NOT NULL,
            outstanding_balance REAL NOT NULL,
            is_default       INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS decision_audit (
            decision_id INTEGER PRIMARY KEY,
            created_at TEXT NOT NULL,
            applicant_name TEXT,
            customer_id INTEGER,
            model_version TEXT NOT NULL,
            requested_amount REAL NOT NULL,
            recommended_amount REAL NOT NULL,
            default_probability REAL NOT NULL,
            risk_class TEXT NOT NULL,
            decision TEXT NOT NULL,
            decision_reasons TEXT,
            credit_score INTEGER,
            monthly_income REAL,
            max_overdue_days INTEGER,
            country TEXT,
            state TEXT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_loans_customer ON loans(customer_id)",
        "CREATE INDEX IF NOT EXISTS idx_loans_disbursed ON loans(disbursed_date)",
        "CREATE INDEX IF NOT EXISTS idx_customers_country ON customers(country, state)",
    ]
    with engine.connect() as conn:
        for stmt in ddl:
            conn.execute(__import__("sqlalchemy").text(stmt))
        conn.commit()


def get_engine():
    return engine

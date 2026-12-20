import os
import sys
from datetime import date, timedelta

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text

import api_dashboard
import loan_tracking
import app as backend_app


def test_dashboard_filters_include_analyst_ranges():
    filters = {
        "country": "USA",
        "state": "California",
        "age_min": 25,
        "age_max": 60,
        "credit_score_min": 650,
        "credit_score_max": 800,
        "overdue_days_min": 0,
        "overdue_days_max": 30,
        "loan_amount_min": 5_000,
        "loan_amount_max": 25_000,
        "risk_class": "Low",
        "status": "active",
        "from_date": date(2025, 1, 1),
        "to_date": date(2025, 12, 31),
    }

    clauses, params = api_dashboard._where_clauses(filters)

    assert len(clauses) == 14
    assert params["credit_score_min"] == 650
    assert params["overdue_days_max"] == 30
    assert params["loan_amount_min"] == 5_000
    assert params["from_date"] == date(2025, 1, 1)


def test_loan_amount_filter_restricts_dashboard_customer_scope(monkeypatch):
    test_engine = create_engine("sqlite+pysqlite:///:memory:")
    with test_engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE customers (
                customer_id INTEGER, country TEXT, state TEXT, age INTEGER,
                credit_score INTEGER, max_overdue_days INTEGER
            )
        """))
        conn.execute(text("""
            CREATE TABLE loans (
                loan_id INTEGER, customer_id INTEGER, amount REAL,
                outstanding_balance REAL, interest_rate REAL, status TEXT,
                is_default INTEGER
            )
        """))
        conn.execute(text(
            "INSERT INTO customers VALUES "
            "(1, 'USA', 'CA', 40, 720, 10), (2, 'USA', 'CA', 35, 620, 45)"
        ))
        conn.execute(text(
            "INSERT INTO loans VALUES "
            "(101, 1, 12000, 4000, 8, 'active', 0), "
            "(102, 2, 2000, 1000, 12, 'active', 0)"
        ))
    monkeypatch.setattr(api_dashboard, "engine", test_engine)
    api_dashboard.clear_cache()

    result = api_dashboard.kpis(
        country=None, state=None, age_min=None, age_max=None,
        credit_score_min=None, credit_score_max=None,
        overdue_days_min=None, overdue_days_max=None,
        loan_amount_min=5_000, loan_amount_max=None, risk_class=None,
        status=None, from_date=None, to_date=None,
    )

    assert result["customers_in_scope"] == 1
    assert result["live_loans"] == 1


def test_tracking_filters_apply_customer_loan_and_dpd_ranges(monkeypatch):
    test_engine = create_engine("sqlite+pysqlite:///:memory:")
    today = date.today()
    with test_engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE customers (
                customer_id INTEGER, name TEXT, country TEXT, state TEXT,
                age INTEGER, credit_score INTEGER, max_overdue_days INTEGER
            )
        """))
        conn.execute(text("""
            CREATE TABLE loans (
                loan_id INTEGER, customer_id INTEGER, amount REAL,
                outstanding_balance REAL, monthly_payment REAL, interest_rate REAL,
                tenure_months INTEGER, status TEXT, disbursed_date TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE loan_installments (
                loan_id INTEGER, due_date TEXT, amount_due REAL, amount_paid REAL
            )
        """))
        conn.execute(text(
            "INSERT INTO customers VALUES "
            "(1, 'Analyst Match', 'USA', 'CA', 40, 720, 10), "
            "(2, 'Other Customer', 'USA', 'CA', 35, 620, 45)"
        ))
        conn.execute(text(
            "INSERT INTO loans VALUES "
            "(101, 1, 12000, 4000, 100, 8, 48, 'overdue', '2025-01-15'), "
            "(102, 2, 8000, 3000, 80, 12, 36, 'active', '2025-02-15')"
        ))
        conn.execute(
            text(
                "INSERT INTO loan_installments VALUES "
                "(101, :past, 100, 0), (101, :future, 100, 0), "
                "(102, :next, 80, 0)"
            ),
            {
                "past": (today - timedelta(days=40)).isoformat(),
                "future": (today + timedelta(days=20)).isoformat(),
                "next": (today + timedelta(days=30)).isoformat(),
            },
        )
    monkeypatch.setattr(loan_tracking, "engine", test_engine)

    rows = loan_tracking._tracked_loans(
        country="USA",
        status="overdue",
        credit_score_min=700,
        loan_amount_min=10_000,
        from_date=date(2025, 1, 1),
    )
    matched = loan_tracking._filter_tracked_rows(
        rows,
        classification="sma_1",
        days_past_due_min=31,
        overdue_amount_min=50,
        outstanding_min=3_000,
    )

    assert [row["loan_id"] for row in matched] == [101]
    assert matched[0]["credit_score"] == 720
    assert matched[0]["days_past_due"] == 40


def test_dashboard_cache_can_be_invalidated():
    calls = []

    def produce():
        calls.append(True)
        return {"value": len(calls)}

    assert api_dashboard._cached("test-filter-cache", produce) == {"value": 1}
    assert api_dashboard._cached("test-filter-cache", produce) == {"value": 1}
    api_dashboard.clear_cache()
    assert api_dashboard._cached("test-filter-cache", produce) == {"value": 2}


def test_tracking_cache_reuses_and_clears_results():
    loan_tracking.clear_tracking_cache()
    calls = []

    def produce():
        calls.append(True)
        return {"value": len(calls)}

    assert loan_tracking._cached_tracking("test", {}, produce) == {"value": 1}
    assert loan_tracking._cached_tracking("test", {}, produce) == {"value": 1}
    assert len(calls) == 1

    loan_tracking.clear_tracking_cache()
    assert loan_tracking._cached_tracking("test", {}, produce) == {"value": 2}


def test_tracking_list_includes_summary_for_same_filtered_cohort(monkeypatch):
    row = {
        "loan_id": 101,
        "customer_id": 1,
        "name": "Analyst Match",
        "asset_class_code": "npa",
        "days_past_due": 100,
        "overdue_amount": 200.0,
        "outstanding_balance": 900.0,
        "oldest_unpaid_due_date": None,
        "next_due_date": None,
    }
    monkeypatch.setattr(loan_tracking, "_ensure_schedule_horizon", lambda: None)
    monkeypatch.setattr(loan_tracking, "_tracked_loans", lambda **_: [row.copy()])
    loan_tracking.clear_tracking_cache()

    response = TestClient(backend_app.app).get("/api/loans/tracking")

    assert response.status_code == 200
    result = response.json()
    assert result["total"] == 1
    assert result["summary"]["loans_tracked"] == 1
    assert result["summary"]["npa_count"] == 1
    assert result["summary"]["buckets"][-1]["loan_count"] == 1

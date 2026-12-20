import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text

import loan_tracking
from loan_tracking import PaymentBody, classify_dpd


def test_dpd_classification_ladder_boundaries():
    cases = [
        (0, "standard"),
        (1, "sma_0"),
        (30, "sma_0"),
        (31, "sma_1"),
        (60, "sma_1"),
        (61, "sma_2"),
        (90, "sma_2"),
        (91, "npa"),
    ]
    for dpd, expected in cases:
        assert classify_dpd(dpd)["code"] == expected


def test_npa_asset_bucket_has_no_upper_dpd_limit():
    bucket = classify_dpd(3650)
    assert bucket["code"] == "npa"
    assert bucket["max_dpd"] is None


def test_record_payment_clears_installment_and_updates_balance(monkeypatch):
    test_engine = create_engine("sqlite+pysqlite:///:memory:")
    with test_engine.begin() as conn:
        conn.execute(text("CREATE TABLE customers (customer_id INTEGER, name TEXT, country TEXT, state TEXT)"))
        conn.execute(
            text(
                """
                CREATE TABLE loans (
                    loan_id INTEGER, customer_id INTEGER, amount REAL,
                    outstanding_balance REAL, monthly_payment REAL, interest_rate REAL,
                    tenure_months INTEGER, status TEXT
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE loan_installments (
                    installment_id INTEGER PRIMARY KEY, loan_id INTEGER,
                    installment_number INTEGER, due_date TEXT, amount_due REAL,
                    amount_paid REAL, status TEXT
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE loan_payments (
                    payment_id INTEGER PRIMARY KEY, loan_id INTEGER, paid_at TEXT,
                    amount REAL, reference TEXT, applied_principal REAL,
                    applied_interest REAL, created_at TEXT
                )
                """
            )
        )
        conn.execute(text("INSERT INTO customers VALUES (1, 'Test', 'USA', 'CA')"))
        # A coherent schedule: balance == sum of remaining installments (3 x 100).
        conn.execute(text("INSERT INTO loans VALUES (1, 1, 300, 300, 100, 12, 3, 'overdue')"))
        from datetime import timedelta

        today = date.today()
        conn.execute(
            text("INSERT INTO loan_installments VALUES (1, 1, 1, :due, 100, 0, 'scheduled')"),
            {"due": today.isoformat()},
        )
        conn.execute(
            text("INSERT INTO loan_installments VALUES (2, 1, 2, :due, 100, 0, 'scheduled')"),
            {"due": (today + timedelta(days=30)).isoformat()},
        )
        conn.execute(
            text("INSERT INTO loan_installments VALUES (3, 1, 3, :due, 100, 0, 'scheduled')"),
            {"due": (today + timedelta(days=60)).isoformat()},
        )
    monkeypatch.setattr(loan_tracking, "engine", test_engine)
    loan_tracking._TRACKING_CACHE["stale-result"] = (0, {"items": []})

    updated = loan_tracking.record_payment(
        1,
        PaymentBody(amount=100, paid_at=date.today(), reference="receipt-1"),
    )

    # The payment clears the past-due installment; the balance is the schedule's
    # remaining sum (2 unpaid future installments) so the two always reconcile.
    assert updated["days_past_due"] == 0
    assert updated["amount_due_now"] == 0
    assert updated["loan"]["outstanding_balance"] == 200
    assert updated["loan"]["status"] == "active"
    assert updated["payments"][0]["amount"] == 100
    assert loan_tracking._TRACKING_CACHE == {}

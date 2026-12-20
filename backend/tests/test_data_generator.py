"""Tests for the synthetic data preparation used by deployments."""
import json
import os
import sqlite3
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import data_generator


def test_generated_customers_and_loans_have_required_features():
    customers = data_generator.gen_customers(np.random.default_rng(42), 32)

    assert customers["max_overdue_days"].between(0, 365).all()
    assert customers["phone"].str.startswith("XXX-XXX-").all()
    assert customers["address"].str.startswith("XXX").all()

    _, loans = data_generator.gen_loans(np.random.default_rng(43), customers)
    assert (loans["monthly_payment"] > 0).all()


def test_generator_main_creates_database_and_macro_snapshot(monkeypatch, tmp_path):
    database_path = tmp_path / "data" / "credit_analyst.db"
    monkeypatch.setattr(data_generator, "DB_PATH", database_path)
    monkeypatch.setattr(data_generator, "N_CUSTOMERS", 32)

    data_generator.main()

    with sqlite3.connect(database_path) as connection:
        customer_count = connection.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        loan_count = connection.execute("SELECT COUNT(*) FROM loans").fetchone()[0]
    snapshot = json.loads((database_path.parent / "macro_snapshot.json").read_text())

    assert customer_count == 32
    assert loan_count >= customer_count
    assert "USA" in snapshot
    assert snapshot["USA"]["as_of_date"] == data_generator.TODAY.strftime("%Y-%m-%d")

"""
Customer profile + loan history endpoints.

    GET /api/customers?q=...&limit=N   customer directory (search by name/id)
    GET /api/customers/{customer_id}   full profile + all loans + status summary
"""
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import text

from db import engine

router = APIRouter(prefix="/api/customers")

CUSTOMER_QUERY = """
    select c.customer_id, c.name, c.age, c.gender, c.country, c.state,
           c.education, c.occupation, c.employment_status, c.monthly_income,
           c.credit_score, c.active_loans, c.total_outstanding, c.max_overdue_days
    from customers c
"""

LOANS_QUERY = """
    select loan_id, amount, interest_rate, tenure_months, disbursed_date,
           status, monthly_payment, outstanding_balance, is_default
    from loans
    where customer_id = :cid
    order by disbursed_date desc, loan_id desc
"""


def _customer_row(row) -> dict:
    return {
        "customer_id": int(row[0]),
        "name": row[1],
        "age": int(row[2]),
        "gender": row[3],
        "country": row[4],
        "state": row[5],
        "education": row[6],
        "occupation": row[7],
        "employment_status": row[8],
        "monthly_income": float(row[9]),
        "credit_score": int(row[10]),
        "active_loans": int(row[11]),
        "total_outstanding": float(row[12]),
        "max_overdue_days": int(row[13]),
    }


def _loan_row(row) -> dict:
    return {
        "loan_id": int(row[0]),
        "amount": float(row[1]),
        "interest_rate": float(row[2]),
        "tenure_months": int(row[3]),
        "disbursed_date": row[4],
        "status": row[5],
        "monthly_payment": float(row[6]),
        "outstanding_balance": float(row[7]),
        "is_default": bool(row[8]),
    }


@router.get("")
def search_customers(
    q: str = Query(default="", description="name substring or exact customer id"),
    limit: int = Query(default=20, le=100),
) -> dict:
    """Small customer directory for the profile page: name/id lookup."""
    params: dict = {"lim": limit}
    where = ""
    if q:
        params["pat"] = f"%{q}%"
        params["cid"] = q
        where = (
            " where lower(c.name) like lower(:pat) "
            "or cast(c.customer_id as text) = :cid"
        )
    with engine.connect() as conn:
        rows = conn.execute(
            text(CUSTOMER_QUERY + where + " order by c.customer_id limit :lim"),
            params,
        ).fetchall()
    return {"customers": [_customer_row(r) for r in rows]}


@router.get("/{customer_id}")
def get_customer(customer_id: int) -> dict:
    """Full customer profile plus the complete loan ledger for the customer."""
    with engine.connect() as conn:
        row = conn.execute(
            text(CUSTOMER_QUERY + " where c.customer_id = :cid"),
            {"cid": customer_id},
        ).fetchone()
        if row is None:
            raise HTTPException(404, f"customer {customer_id} not found in database")
        loans = [
            _loan_row(r)
            for r in conn.execute(text(LOANS_QUERY), {"cid": customer_id}).fetchall()
        ]

    profile = _customer_row(row)
    current = [l for l in loans if l["status"] in ("active", "overdue")]
    status_counts: dict[str, int] = {}
    for l in loans:
        status_counts[l["status"]] = status_counts.get(l["status"], 0) + 1

    return {
        "profile": profile,
        "loans": loans,
        "summary": {
            "total_loans": len(loans),
            "current_loans": len(current),
            "defaulted_loans": sum(1 for l in loans if l["is_default"]),
            "total_disbursed": round(sum(l["amount"] for l in loans), 2),
            "active_monthly_emi": round(sum(l["monthly_payment"] for l in current), 2),
            "exposure_outstanding": round(
                sum(l["outstanding_balance"] for l in current), 2
            ),
            "status_counts": status_counts,
        },
    }

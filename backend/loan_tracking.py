"""Loan installment tracking and days-past-due asset classification."""
import calendar
import json
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text

from api_dashboard import clear_cache as clear_dashboard_cache
from db import engine

router = APIRouter(prefix="/api/loans/tracking", tags=["loan tracking"])

DPD_BUCKETS = (
    {"code": "standard", "label": "Standard", "min_dpd": 0, "max_dpd": 0,
     "meaning": "Paid on time; normal monitoring."},
    {"code": "sma_0", "label": "SMA-0", "min_dpd": 1, "max_dpd": 30,
     "meaning": "Early sign of stress."},
    {"code": "sma_1", "label": "SMA-1", "min_dpd": 31, "max_dpd": 60,
     "meaning": "Closer monitoring."},
    {"code": "sma_2", "label": "SMA-2", "min_dpd": 61, "max_dpd": 90,
     "meaning": "Serious stress; resolution planning starts."},
    {"code": "npa", "label": "NPA", "min_dpd": 91, "max_dpd": None,
     "meaning": "Interest income stops; provisions rise."},
)
_TRACKING_CACHE: dict[str, tuple[float, dict]] = {}
_TRACKING_CACHE_TTL = 15
_TRACKING_CACHE_LIMIT = 100


def _cached_tracking(endpoint: str, filters: dict, producer) -> dict:
    key = endpoint + ":" + json.dumps(
        {"as_of": date.today().isoformat(), **filters},
        sort_keys=True,
        default=str,
    )
    hit = _TRACKING_CACHE.get(key)
    if hit and time.time() - hit[0] < _TRACKING_CACHE_TTL:
        return hit[1]
    result = producer()
    _TRACKING_CACHE[key] = (time.time(), result)
    if len(_TRACKING_CACHE) > _TRACKING_CACHE_LIMIT:
        oldest = min(_TRACKING_CACHE, key=lambda cache_key: _TRACKING_CACHE[cache_key][0])
        _TRACKING_CACHE.pop(oldest, None)
    return result


def clear_tracking_cache() -> None:
    _TRACKING_CACHE.clear()


class PaymentBody(BaseModel):
    amount: float = Field(gt=0)
    paid_at: date = Field(default_factory=date.today)
    reference: Optional[str] = Field(default=None, max_length=120)


def _add_month(value: date) -> date:
    month = value.month + 1
    year = value.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def classify_dpd(dpd: int) -> dict:
    if dpd <= 0:
        return DPD_BUCKETS[0]
    if dpd <= 30:
        return DPD_BUCKETS[1]
    if dpd <= 60:
        return DPD_BUCKETS[2]
    if dpd <= 90:
        return DPD_BUCKETS[3]
    return DPD_BUCKETS[4]


def _as_date(value) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _tracked_loans(
    country: Optional[str] = None,
    state: Optional[str] = None,
    status: Optional[str] = None,
    age_min: Optional[int] = None,
    age_max: Optional[int] = None,
    credit_score_min: Optional[int] = None,
    credit_score_max: Optional[int] = None,
    overdue_days_min: Optional[int] = None,
    overdue_days_max: Optional[int] = None,
    loan_amount_min: Optional[float] = None,
    loan_amount_max: Optional[float] = None,
    risk_class: Optional[str] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    search: Optional[str] = None,
) -> list[dict]:
    today = date.today()
    clauses = ["l.status IN ('active', 'overdue')", "l.outstanding_balance > 0"]
    params = {"today": today}
    if status:
        if status not in ("active", "overdue"):
            return []
        clauses.append("l.status = :status")
        params["status"] = status
    if country:
        clauses.append("c.country = :country")
        params["country"] = country
    if state:
        clauses.append("c.state = :state")
        params["state"] = state
    for column, key, value, operator in (
        ("c.age", "age_min", age_min, ">="),
        ("c.age", "age_max", age_max, "<="),
        ("c.credit_score", "credit_score_min", credit_score_min, ">="),
        ("c.credit_score", "credit_score_max", credit_score_max, "<="),
        ("c.max_overdue_days", "overdue_days_min", overdue_days_min, ">="),
        ("c.max_overdue_days", "overdue_days_max", overdue_days_max, "<="),
        ("l.amount", "loan_amount_min", loan_amount_min, ">="),
        ("l.amount", "loan_amount_max", loan_amount_max, "<="),
        ("l.disbursed_date", "from_date", from_date, ">="),
        ("l.disbursed_date", "to_date", to_date, "<="),
    ):
        if value is not None:
            clauses.append(f"{column} {operator} :{key}")
            params[key] = value
    if risk_class == "High":
        clauses.append("(c.credit_score < 550 OR c.max_overdue_days >= 90)")
    elif risk_class == "Medium":
        clauses.append(
            "((c.credit_score < 680 OR c.max_overdue_days >= 30) "
            "AND NOT (c.credit_score < 550 OR c.max_overdue_days >= 90))"
        )
    elif risk_class == "Low":
        clauses.append("(c.credit_score >= 700 AND c.max_overdue_days < 30)")
    if search:
        clauses.append(
            "(CAST(l.loan_id AS TEXT) LIKE :search "
            "OR CAST(l.customer_id AS TEXT) LIKE :search "
            "OR lower(c.name) LIKE :search)"
        )
        params["search"] = f"%{search.casefold()}%"

    query = text(
        f"""
        WITH filtered_loans AS (
            SELECT l.loan_id, l.customer_id, c.name, c.country, c.state,
                   c.age, c.credit_score, c.max_overdue_days,
                   l.amount, l.outstanding_balance, l.monthly_payment, l.interest_rate,
                   l.tenure_months, l.status, l.disbursed_date
            FROM loans l JOIN customers c ON c.customer_id=l.customer_id
            WHERE {' AND '.join(clauses)}
        ),
        schedule AS (
            SELECT i.loan_id,
                   MIN(CASE WHEN i.amount_paid < i.amount_due AND i.due_date <= :today
                            THEN i.due_date END) AS oldest_unpaid_due_date,
                   MIN(CASE WHEN i.amount_paid < i.amount_due AND i.due_date > :today
                            THEN i.due_date END) AS next_due_date,
                   SUM(CASE WHEN i.amount_paid < i.amount_due AND i.due_date <= :today
                            THEN i.amount_due - i.amount_paid ELSE 0 END) AS overdue_amount,
                   SUM(i.amount_due - i.amount_paid) AS schedule_remaining,
                   COUNT(*) AS schedule_rows
            FROM loan_installments i JOIN filtered_loans f ON f.loan_id=i.loan_id
            GROUP BY i.loan_id
        )
        SELECT f.loan_id, f.customer_id, f.name, f.country, f.state,
               f.age, f.credit_score, f.max_overdue_days,
               f.amount, f.outstanding_balance, f.monthly_payment, f.interest_rate,
               f.tenure_months, f.status,
               s.oldest_unpaid_due_date, s.next_due_date,
               COALESCE(s.overdue_amount, 0) AS overdue_amount,
               COALESCE(s.schedule_remaining, 0) AS schedule_remaining,
               COALESCE(s.schedule_rows, 0) AS schedule_rows
        FROM filtered_loans f LEFT JOIN schedule s ON s.loan_id=f.loan_id
        ORDER BY f.loan_id
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(query, params).mappings().all()

    tracked = []
    for row in rows:
        item = dict(row)
        oldest = _as_date(item.pop("oldest_unpaid_due_date"))
        item["next_due_date"] = str(_as_date(item["next_due_date"]) or "")
        dpd = max(0, (today - oldest).days) if oldest else 0
        bucket = classify_dpd(dpd)
        item["days_past_due"] = dpd
        item["asset_class_code"] = bucket["code"]
        item["asset_classification"] = bucket["label"]
        item["oldest_unpaid_due_date"] = str(oldest or "")
        item["overdue_amount"] = round(float(item["overdue_amount"] or 0), 2)
        item["outstanding_balance"] = round(float(item["outstanding_balance"] or 0), 2)
        if bucket["code"] == "npa":
            npa_since = oldest + timedelta(days=90)
            npa_age_days = max(0, (today - npa_since).days)
            item["npa_age_days"] = npa_age_days
            item["npa_stage"] = "Doubtful" if npa_age_days > 365 else "Sub-standard"
        else:
            item["npa_age_days"] = 0
            item["npa_stage"] = None
        tracked.append(item)
    return tracked


def _filter_tracked_rows(
    rows: list[dict],
    classification: Optional[str] = None,
    days_past_due_min: Optional[int] = None,
    days_past_due_max: Optional[int] = None,
    overdue_amount_min: Optional[float] = None,
    overdue_amount_max: Optional[float] = None,
    outstanding_min: Optional[float] = None,
    outstanding_max: Optional[float] = None,
    due_date_from: Optional[date] = None,
    due_date_to: Optional[date] = None,
) -> list[dict]:
    if classification:
        rows = [r for r in rows if r["asset_class_code"] == classification]
    if days_past_due_min is not None:
        rows = [r for r in rows if r["days_past_due"] >= days_past_due_min]
    if days_past_due_max is not None:
        rows = [r for r in rows if r["days_past_due"] <= days_past_due_max]
    if overdue_amount_min is not None:
        rows = [r for r in rows if r["overdue_amount"] >= overdue_amount_min]
    if overdue_amount_max is not None:
        rows = [r for r in rows if r["overdue_amount"] <= overdue_amount_max]
    if outstanding_min is not None:
        rows = [r for r in rows if r["outstanding_balance"] >= outstanding_min]
    if outstanding_max is not None:
        rows = [r for r in rows if r["outstanding_balance"] <= outstanding_max]
    if due_date_from is not None:
        from_value = due_date_from.isoformat()
        rows = [
            r for r in rows
            if (r["oldest_unpaid_due_date"] or r["next_due_date"]) >= from_value
        ]
    if due_date_to is not None:
        to_value = due_date_to.isoformat()
        rows = [
            r for r in rows
            if (r["oldest_unpaid_due_date"] or r["next_due_date"]) <= to_value
        ]
    return rows


def _resync_loan_balances() -> None:
    """Keep loans.outstanding_balance equal to the schedule's remaining amount.

    After every payment (and after the demo seed) the loan-level balance is
    recomputed from the installments so the two numbers always reconcile on the
    UI.
    """
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                UPDATE loans SET outstanding_balance = (
                    SELECT COALESCE(SUM(amount_due - amount_paid), 0)
                    FROM loan_installments i WHERE i.loan_id = loans.loan_id
                )
                """
            )
        )


def seed_demo_installments() -> int:
    """Build a reconciling payment schedule for live synthetic loans (once).

    The schedule is the source of truth: it is built flat (equal installments
    that exactly sum to the current outstanding balance) and sets
    ``loans.monthly_payment`` to that EMI, so the UI's "Outstanding balance",
    "Monthly payment", and the per-installment rows all reconcile. For overdue
    loans the first installment is back-dated to the delinquency date so DPD /
    SMA classification stays meaningful; the rest are projected forward.

    Runs only when the installments table is empty (first run), so recorded
    payments are preserved across restarts.
    """
    today = date.today()
    with engine.connect() as conn:
        existing = conn.execute(text("SELECT COUNT(*) FROM loan_installments")).scalar_one()
        if existing:
            return 0

    horizon = today + timedelta(days=365)
    with engine.connect() as conn:
        loans = conn.execute(
            text(
                """
                SELECT l.loan_id, l.status, l.monthly_payment, l.tenure_months,
                       l.outstanding_balance, c.max_overdue_days
                FROM loans l JOIN customers c ON c.customer_id=l.customer_id
                WHERE l.status IN ('active','overdue') AND l.outstanding_balance > 0
                ORDER BY l.loan_id
                """
            )
        ).mappings().all()

    total = 0
    batch = []
    with engine.begin() as conn:
        for loan in loans:
            balance = max(0.0, float(loan["outstanding_balance"] or 0))
            if balance <= 0:
                continue
            # Anchor the first installment: overdue -> back-dated by DPD,
            # active -> next month.
            if loan["status"] == "overdue":
                dpd = max(1, min(int(loan["max_overdue_days"] or 0), 365))
                first_due = today - timedelta(days=dpd)
            else:
                first_due = _add_month(today)
            # Build the actual list of due dates inside the horizon, then split
            # the balance evenly across *exactly those* dates so the schedule
            # sums to the balance (EMI × count == outstanding).
            dates = []
            due = first_due
            while due <= horizon and len(dates) < 120:
                dates.append(due)
                due = _add_month(due)
            if not dates:
                continue
            n = len(dates)
            emi = round(balance / n, 2)
            # Put the last installment's due at the residual so the total is
            # exactly the balance (absorbs the per-row cent rounding).
            amounts = [emi] * (n - 1) + [round(balance - emi * (n - 1), 2)]
            for number, (due, amount) in enumerate(zip(dates, amounts), start=1):
                batch.append(
                    {
                        "loan_id": loan["loan_id"],
                        "installment_number": number,
                        "due_date": due,
                        "amount_due": amount,
                        "amount_paid": 0.0,
                        "status": "scheduled",
                    }
                )
                if len(batch) >= 3000:
                    conn.execute(
                        text(
                            """
                            INSERT INTO loan_installments
                            (loan_id, installment_number, due_date, amount_due, amount_paid, status)
                            VALUES (:loan_id, :installment_number, :due_date, :amount_due, :amount_paid, :status)
                            """
                        ),
                        batch,
                    )
                    total += len(batch)
                    batch.clear()
        if batch:
            conn.execute(
                text(
                    """
                    INSERT INTO loan_installments
                    (loan_id, installment_number, due_date, amount_due, amount_paid, status)
                    VALUES (:loan_id, :installment_number, :due_date, :amount_due, :amount_paid, :status)
                    """
                ),
                batch,
            )
            total += len(batch)
        # Set the loan's EMI to the seeded flat installment so the "Monthly
        # payment" figure matches the schedule rows (one bulk statement, not
        # one per loan).
        conn.execute(
            text(
                """
                UPDATE loans SET monthly_payment = (
                    SELECT i.amount_due FROM loan_installments i
                    WHERE i.loan_id = loans.loan_id AND i.installment_number = 1
                )
                WHERE loans.loan_id IN (SELECT DISTINCT loan_id FROM loan_installments)
                """
            )
        )
    return total


def _ensure_schedule_horizon() -> None:
    """Keep at least twelve months of future installments for live loans."""
    horizon = date.today() + timedelta(days=365)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT l.loan_id, l.monthly_payment, l.tenure_months,
                       MAX(i.installment_number) AS last_number,
                       MAX(i.due_date) AS last_due_date
                FROM loans l
                LEFT JOIN loan_installments i ON i.loan_id=l.loan_id
                WHERE l.status IN ('active','overdue') AND l.outstanding_balance > 0
                GROUP BY l.loan_id
                """
            )
        ).mappings().all()
    batch = []
    with engine.begin() as conn:
        for row in rows:
            due = _as_date(row["last_due_date"])
            number = int(row["last_number"] or 0)
            if due is None:
                continue
            due = _add_month(due)
            number += 1
            while due <= horizon and number <= int(row["tenure_months"] or 1):
                batch.append(
                    {
                        "loan_id": row["loan_id"],
                        "installment_number": number,
                        "due_date": due,
                        "amount_due": float(row["monthly_payment"]),
                        "amount_paid": 0.0,
                        "status": "scheduled",
                    }
                )
                number += 1
                due = _add_month(due)
                if len(batch) >= 3000:
                    conn.execute(
                        text(
                            """
                            INSERT INTO loan_installments
                            (loan_id, installment_number, due_date, amount_due, amount_paid, status)
                            VALUES (:loan_id, :installment_number, :due_date, :amount_due, :amount_paid, :status)
                            ON CONFLICT (loan_id, installment_number) DO NOTHING
                            """
                        ),
                        batch,
                    )
                    batch.clear()
        if batch:
            conn.execute(
                text(
                    """
                    INSERT INTO loan_installments
                    (loan_id, installment_number, due_date, amount_due, amount_paid, status)
                    VALUES (:loan_id, :installment_number, :due_date, :amount_due, :amount_paid, :status)
                    ON CONFLICT (loan_id, installment_number) DO NOTHING
                    """
                ),
                batch,
            )


def _summarize_tracked_rows(rows: list[dict]) -> dict:
    buckets = []
    for bucket in DPD_BUCKETS:
        in_bucket = [row for row in rows if row["asset_class_code"] == bucket["code"]]
        buckets.append(
            {
                **bucket,
                "loan_count": len(in_bucket),
                "outstanding_balance": round(
                    sum(row["outstanding_balance"] for row in in_bucket), 2
                ),
                "overdue_amount": round(sum(row["overdue_amount"] for row in in_bucket), 2),
            }
        )
    npa_rows = [row for row in rows if row["asset_class_code"] == "npa"]
    return {
        "as_of_date": date.today().isoformat(),
        "loans_tracked": len(rows),
        "npa_count": len(npa_rows),
        "npa_balance": round(sum(row["outstanding_balance"] for row in npa_rows), 2),
        "overdue_balance": round(sum(row["overdue_amount"] for row in rows), 2),
        "buckets": buckets,
        "classification_note": (
            "Demonstration follows the provided DPD ladder. NPA aging is "
            "Sub-standard for the first 12 months, then Doubtful; Loss requires "
            "a separate impairment assessment."
        ),
    }


@router.get("/summary")
def tracking_summary(
    country: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    status: Optional[str] = Query(
        None, pattern="^(active|overdue|paid|defaulted|cancelled)$"
    ),
    age_min: Optional[int] = Query(None, ge=0),
    age_max: Optional[int] = Query(None, ge=0),
    credit_score_min: Optional[int] = Query(None, ge=300, le=850),
    credit_score_max: Optional[int] = Query(None, ge=300, le=850),
    overdue_days_min: Optional[int] = Query(None, ge=0),
    overdue_days_max: Optional[int] = Query(None, ge=0),
    loan_amount_min: Optional[float] = Query(None, ge=0),
    loan_amount_max: Optional[float] = Query(None, ge=0),
    risk_class: Optional[str] = Query(None, pattern="^(Low|Medium|High)$"),
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    classification: Optional[str] = Query(
        None, pattern="^(standard|sma_0|sma_1|sma_2|npa)$"
    ),
    search: Optional[str] = Query(None, max_length=80),
    days_past_due_min: Optional[int] = Query(None, ge=0),
    days_past_due_max: Optional[int] = Query(None, ge=0),
    overdue_amount_min: Optional[float] = Query(None, ge=0),
    overdue_amount_max: Optional[float] = Query(None, ge=0),
    outstanding_min: Optional[float] = Query(None, ge=0),
    outstanding_max: Optional[float] = Query(None, ge=0),
    due_date_from: Optional[date] = Query(None),
    due_date_to: Optional[date] = Query(None),
) -> dict:
    filters = locals().copy()

    def calculate() -> dict:
        _ensure_schedule_horizon()
        rows = _tracked_loans(
            country=country, state=state, status=status, age_min=age_min, age_max=age_max,
            credit_score_min=credit_score_min, credit_score_max=credit_score_max,
            overdue_days_min=overdue_days_min, overdue_days_max=overdue_days_max,
            loan_amount_min=loan_amount_min, loan_amount_max=loan_amount_max,
            risk_class=risk_class, from_date=from_date, to_date=to_date, search=search,
        )
        rows = _filter_tracked_rows(
            rows, classification=classification,
            days_past_due_min=days_past_due_min, days_past_due_max=days_past_due_max,
            overdue_amount_min=overdue_amount_min, overdue_amount_max=overdue_amount_max,
            outstanding_min=outstanding_min, outstanding_max=outstanding_max,
            due_date_from=due_date_from, due_date_to=due_date_to,
        )
        return _summarize_tracked_rows(rows)

    return _cached_tracking("summary", filters, calculate)


@router.get("")
def list_tracked_loans(
    classification: Optional[str] = Query(None, pattern="^(standard|sma_0|sma_1|sma_2|npa)$"),
    country: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    status: Optional[str] = Query(
        None, pattern="^(active|overdue|paid|defaulted|cancelled)$"
    ),
    age_min: Optional[int] = Query(None, ge=0),
    age_max: Optional[int] = Query(None, ge=0),
    credit_score_min: Optional[int] = Query(None, ge=300, le=850),
    credit_score_max: Optional[int] = Query(None, ge=300, le=850),
    overdue_days_min: Optional[int] = Query(None, ge=0),
    overdue_days_max: Optional[int] = Query(None, ge=0),
    loan_amount_min: Optional[float] = Query(None, ge=0),
    loan_amount_max: Optional[float] = Query(None, ge=0),
    risk_class: Optional[str] = Query(None, pattern="^(Low|Medium|High)$"),
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    search: Optional[str] = Query(None, max_length=80),
    days_past_due_min: Optional[int] = Query(None, ge=0),
    days_past_due_max: Optional[int] = Query(None, ge=0),
    overdue_amount_min: Optional[float] = Query(None, ge=0),
    overdue_amount_max: Optional[float] = Query(None, ge=0),
    outstanding_min: Optional[float] = Query(None, ge=0),
    outstanding_max: Optional[float] = Query(None, ge=0),
    due_date_from: Optional[date] = Query(None),
    due_date_to: Optional[date] = Query(None),
    sort_by: str = Query(
        "loan_id",
        pattern="^(loan_id|customer|days_past_due|overdue_amount|outstanding_balance|amount|due_date)$",
    ),
    sort_order: str = Query("asc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
) -> dict:
    filters = locals().copy()

    def calculate() -> dict:
        _ensure_schedule_horizon()
        rows = _tracked_loans(
            country=country, state=state, status=status, age_min=age_min, age_max=age_max,
            credit_score_min=credit_score_min, credit_score_max=credit_score_max,
            overdue_days_min=overdue_days_min, overdue_days_max=overdue_days_max,
            loan_amount_min=loan_amount_min, loan_amount_max=loan_amount_max,
            risk_class=risk_class, from_date=from_date, to_date=to_date, search=search,
        )
        rows = _filter_tracked_rows(
            rows, classification=classification,
            days_past_due_min=days_past_due_min, days_past_due_max=days_past_due_max,
            overdue_amount_min=overdue_amount_min, overdue_amount_max=overdue_amount_max,
            outstanding_min=outstanding_min, outstanding_max=outstanding_max,
            due_date_from=due_date_from, due_date_to=due_date_to,
        )
        sort_keys = {
            "loan_id": lambda row: row["loan_id"],
            "customer": lambda row: row["name"].casefold(),
            "days_past_due": lambda row: row["days_past_due"],
            "overdue_amount": lambda row: row["overdue_amount"],
            "outstanding_balance": lambda row: row["outstanding_balance"],
            "amount": lambda row: row["amount"],
            "due_date": lambda row: row["oldest_unpaid_due_date"] or row["next_due_date"],
        }
        rows.sort(key=sort_keys[sort_by], reverse=sort_order == "desc")
        total = len(rows)
        start = (page - 1) * page_size
        return {
            "items": rows[start:start + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "summary": _summarize_tracked_rows(rows),
        }

    return _cached_tracking("list", filters, calculate)


@router.get("/{loan_id}")
def loan_tracking_detail(loan_id: int) -> dict:
    today = date.today()
    with engine.connect() as conn:
        loan = conn.execute(
            text(
                """
                SELECT l.loan_id, l.customer_id, c.name, c.country, c.state,
                       l.amount, l.outstanding_balance, l.monthly_payment,
                       l.interest_rate, l.tenure_months, l.status
                FROM loans l JOIN customers c ON c.customer_id=l.customer_id
                WHERE l.loan_id=:loan_id
                """
            ),
            {"loan_id": loan_id},
        ).mappings().first()
        if loan is None:
            raise HTTPException(status_code=404, detail="Loan not found")
        installments = conn.execute(
            text(
                """
                SELECT installment_number, due_date, amount_due, amount_paid, status
                FROM loan_installments WHERE loan_id=:loan_id ORDER BY due_date
                """
            ),
            {"loan_id": loan_id},
        ).mappings().all()
        payments = conn.execute(
            text(
                """
                SELECT paid_at, amount, reference, applied_principal, applied_interest
                FROM loan_payments WHERE loan_id=:loan_id ORDER BY paid_at DESC, payment_id DESC
                LIMIT 50
                """
            ),
            {"loan_id": loan_id},
        ).mappings().all()

    amount_due_now = sum(
        max(0.0, float(i["amount_due"]) - float(i["amount_paid"]))
        for i in installments
        if _as_date(i["due_date"]) <= today
    )
    oldest = min(
        (
            _as_date(i["due_date"])
            for i in installments
            if float(i["amount_paid"]) < float(i["amount_due"])
            and _as_date(i["due_date"]) <= today
        ),
        default=None,
    )
    dpd = max(0, (today - oldest).days) if oldest else 0
    bucket = classify_dpd(dpd)
    return {
        "loan": {**dict(loan), "outstanding_balance": round(float(loan["outstanding_balance"]), 2)},
        "days_past_due": dpd,
        "amount_due_now": round(amount_due_now, 2),
        "asset_classification": bucket,
        "installments": [
            {
                **dict(i),
                "due_date": str(_as_date(i["due_date"])),
                "remaining": round(float(i["amount_due"]) - float(i["amount_paid"]), 2),
            }
            for i in installments
        ],
        "payments": [dict(p) for p in payments],
    }


@router.post("/{loan_id}/payments")
def record_payment(loan_id: int, body: PaymentBody) -> dict:
    if body.paid_at > date.today():
        raise HTTPException(status_code=422, detail="Payment date cannot be in the future")

    with engine.begin() as conn:
        loan = conn.execute(
            text(
                """
                SELECT outstanding_balance, interest_rate, status
                FROM loans WHERE loan_id=:loan_id
                """
            ),
            {"loan_id": loan_id},
        ).mappings().first()
        if loan is None:
            raise HTTPException(status_code=404, detail="Loan not found")

        due_rows = conn.execute(
            text(
                """
                SELECT installment_id, amount_due, amount_paid
                FROM loan_installments
                WHERE loan_id=:loan_id AND due_date<=:paid_at AND amount_paid<amount_due
                ORDER BY due_date, installment_number
                """
            ),
            {"loan_id": loan_id, "paid_at": body.paid_at},
        ).mappings().all()
        amount_due = sum(float(r["amount_due"]) - float(r["amount_paid"]) for r in due_rows)
        if not due_rows:
            raise HTTPException(status_code=400, detail="There are no due installments to pay")
        if body.amount > amount_due + 0.01:
            raise HTTPException(
                status_code=422,
                detail=f"Payment exceeds the amount currently due (${amount_due:.2f})",
            )

        # Apply the payment to the oldest past-due installments first; the whole
        # payment goes against principal so the loan-level balance is simply
        # the schedule's remaining amount after the update (kept reconciled).
        remaining_payment = body.amount
        for installment in due_rows:
            if remaining_payment <= 0.005:
                break
            due_remaining = float(installment["amount_due"]) - float(installment["amount_paid"])
            allocation = min(remaining_payment, due_remaining)
            paid_total = min(float(installment["amount_due"]), float(installment["amount_paid"]) + allocation)
            status = "paid" if paid_total + 0.005 >= float(installment["amount_due"]) else "partial"
            conn.execute(
                text(
                    """
                    UPDATE loan_installments SET amount_paid=:amount_paid, status=:status
                    WHERE installment_id=:installment_id
                    """
                ),
                {
                    "amount_paid": paid_total,
                    "status": status,
                    "installment_id": installment["installment_id"],
                },
            )
            remaining_payment -= allocation

        # Reconcile the loan-level balance to the schedule so the two always add up.
        new_balance = round(
            float(
                conn.execute(
                    text(
                        """
                        SELECT COALESCE(SUM(amount_due - amount_paid), 0)
                        FROM loan_installments WHERE loan_id=:loan_id
                        """
                    ),
                    {"loan_id": loan_id},
                ).scalar()
            ),
            2,
        )
        remaining_due = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM loan_installments
                WHERE loan_id=:loan_id AND due_date<=:today AND amount_paid<amount_due
                """
            ),
            {"loan_id": loan_id, "today": date.today()},
        ).scalar_one()
        new_status = (
            "paid" if new_balance <= 0.01
            else "overdue" if remaining_due
            else "active"
        )
        if new_status == "paid":
            new_balance = 0.0
        conn.execute(
            text("UPDATE loans SET outstanding_balance=:balance, status=:status WHERE loan_id=:loan_id"),
            {"balance": new_balance, "status": new_status, "loan_id": loan_id},
        )
        conn.execute(
            text(
                """
                INSERT INTO loan_payments
                (loan_id, paid_at, amount, reference, applied_principal, applied_interest, created_at)
                VALUES (:loan_id, :paid_at, :amount, :reference, :principal, :interest, :created_at)
                """
            ),
            {
                "loan_id": loan_id,
                "paid_at": body.paid_at,
                "amount": body.amount,
                "reference": body.reference,
                "principal": round(body.amount, 2),
                "interest": 0.0,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    clear_tracking_cache()
    clear_dashboard_cache()
    return loan_tracking_detail(loan_id)

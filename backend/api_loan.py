"""POST /api/loan/evaluate - loan decision + recommended amount/rate."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from db import engine
from model_loader import predict_application
import pricing

router = APIRouter(prefix="/api/loan")


class LoanApplication(BaseModel):
    customer_id: int | None = None  # optional: fetch profile + live EMI from DB
    name: str = "New Applicant"
    # No defaults: the API caller must supply either customer_id OR the fields.
    age: int | None = Field(default=None, ge=18, le=90)
    gender: str = "Male"
    country: str = "USA"
    state: str = "California"
    education: str = "Secondary"
    occupation: str = "Skilled Labor"
    employment_status: str = "Employed"
    monthly_income: float | None = Field(default=None, gt=0)
    credit_score: int | None = Field(default=None, ge=300, le=850)
    active_loans: int = Field(default=0, ge=0)
    total_outstanding: float = Field(default=0.0, ge=0.0)
    max_overdue_days: int = Field(default=0, ge=0)
    requested_amount: float = Field(gt=0)
    requested_tenure_months: int = Field(default=48, ge=1, le=240)


@router.post("/evaluate")
def evaluate(body: LoanApplication):
    """Evaluate a loan application: risk decision + optimal amount & rate.

    Two modes:
      - customer_id set: profile + bureau aggregates + live EMI are pulled
        from the DB (form fields for those are ignored).
      - no customer_id: the caller must supply age, monthly_income and
        credit_score explicitly.
    """
    existing_emi = 0.0
    form = body.model_dump()
    if body.customer_id is not None:
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    select c.age, c.monthly_income, c.credit_score,
                           c.active_loans, c.total_outstanding, c.max_overdue_days,
                           coalesce(sum(l.monthly_payment), 0) as existing_emi
                    from customers c
                    left join loans l
                      on l.customer_id = c.customer_id
                     and l.status in ('active','overdue')
                    where c.customer_id = :cid
                    group by c.customer_id
                    """
                ),
                {"cid": body.customer_id},
            ).fetchone()
            if row is None:
                raise HTTPException(404, "customer_id not found in database")
            # SELECT order: age, monthly_income, credit_score, active_loans,
            # total_outstanding, max_overdue_days, existing_emi
            form["age"] = int(row[0])
            form["monthly_income"] = float(row[1])
            form["credit_score"] = int(row[2])
            form["active_loans"] = int(row[3])
            form["total_outstanding"] = float(row[4])
            form["max_overdue_days"] = int(row[5])
            existing_emi = float(row[6])
    else:
        missing = [k for k in ("age", "monthly_income", "credit_score") if form.get(k) is None]
        if missing:
            raise HTTPException(
                422,
                f"missing required fields for a new applicant (or pass customer_id): {missing}",
            )

    result = predict_application(form)
    proba = result["default_probability"]

    # Pricing: optimal amount (DTI-capped, score-banded) and risk/macro rate
    macro = pricing.load_macro(body.country)
    live_fx = pricing.fetch_live_fx()
    if abs(live_fx - 1.0) > 0.001:
        macro.fx_index = live_fx
        macro.notes.append(f"live FX basket index={live_fx}")

    # Rate first: the amount must be affordability-checked at the rate the
    # customer will actually be charged (DTI consistency).
    recommended_rate = pricing.recommended_rate(
        default_probability=proba,
        credit_score=form["credit_score"],
        requested_tenure_months=body.requested_tenure_months,
        macro=macro,
    )
    recommended_amount = pricing.recommended_amount(
        monthly_income=form["monthly_income"],
        existing_emi=existing_emi,
        requested_amount=body.requested_amount,
        requested_tenure_months=body.requested_tenure_months,
        credit_score=form["credit_score"],
        reference_rate=recommended_rate,
    )

    return {
        "customer_id": body.customer_id,
        "name": body.name,
        **result,
        "existing_monthly_emi": round(existing_emi, 2),
        "recommended_amount": recommended_amount,
        "recommended_rate": recommended_rate,
        "requested_amount": body.requested_amount,
        "requested_tenure_months": body.requested_tenure_months,
        "amount_reduction": round(
            max(0.0, body.requested_amount - recommended_amount), 2
        ),
        "macro_used": {
            "country": body.country,
            "as_of_date": macro.as_of_date,
            "policy_rate": macro.policy_rate,
            "cpi_yoy": macro.cpi_yoy,
            "unemployment": macro.unemployment,
            "fx_index": macro.fx_index,
            "source": macro.source,
        },
    }

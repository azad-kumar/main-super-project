"""POST /api/loan/evaluate - loan decision + recommended amount/rate."""
import json
from datetime import datetime, timezone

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
    requested_amount: float = Field(gt=0, le=100_000_000)
    requested_tenure_months: int = Field(default=48, ge=1, le=240)


class BatchLoanApplications(BaseModel):
    applications: list[LoanApplication] = Field(min_length=1, max_length=500)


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
                           c.gender, c.country, c.state, c.education,
                           c.occupation, c.employment_status,
                           c.name,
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
            # total_outstanding, max_overdue_days, gender, country, state,
            # education, occupation, employment_status, name, existing_emi
            form["age"] = int(row[0])
            form["monthly_income"] = float(row[1])
            form["credit_score"] = int(row[2])
            form["active_loans"] = int(row[3])
            form["total_outstanding"] = float(row[4])
            form["max_overdue_days"] = int(row[5])
            # Auto-fill the remaining profile fields from the customer record
            # so macro data / guardrails use the customer's own attributes,
            # not the request's defaults.
            form["gender"] = row[6]
            form["country"] = row[7]
            form["state"] = row[8]
            form["education"] = row[9]
            form["occupation"] = row[10]
            form["employment_status"] = row[11]
            form["name"] = row[12]
            existing_emi = float(row[13])
    else:
        missing = [k for k in ("age", "monthly_income", "credit_score") if form.get(k) is None]
        if missing:
            raise HTTPException(
                422,
                f"missing required fields for a new applicant (or pass customer_id): {missing}",
            )

    result = predict_application(form)
    proba = pricing.affordability_adjusted_probability(
        result["default_probability"],
        form,
    )
    probability_details = pricing.affordability_probability_details(
        result["default_probability"],
        form,
    )
    result["default_probability"] = proba
    result["risk_class"] = pricing.risk_class(proba)
    result["decision"] = pricing.decision(proba)

    # Pricing: optimal amount (DTI-capped, score-banded) and risk/macro rate.
    # Use form (the auto-filled country in customer_id mode), not the request body.
    macro = pricing.load_macro(form["country"])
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
    guardrails = pricing.application_guardrails(
        default_probability=proba,
        form=form,
        recommended_amount=recommended_amount,
    )

    response = {
        "customer_id": body.customer_id,
        "name": form.get("name", body.name),
        **result,
        # Echo the full profile actually used (typed by the CS for new
        # applicants, fetched from the DB for existing customers) so the UI
        # can show exactly what the decision was based on.
        "customer_profile": {
            "name": form.get("name", body.name),
            "age": form.get("age"),
            "gender": form.get("gender"),
            "country": form.get("country"),
            "state": form.get("state"),
            "education": form.get("education"),
            "occupation": form.get("occupation"),
            "employment_status": form.get("employment_status"),
            "monthly_income": form.get("monthly_income"),
            "credit_score": form.get("credit_score"),
            "active_loans": form.get("active_loans"),
            "total_outstanding": form.get("total_outstanding"),
            "max_overdue_days": form.get("max_overdue_days"),
            "existing_monthly_emi": round(existing_emi, 2),
        },
        "risk_class": guardrails["risk_class"],
        "decision": guardrails["decision"],
        "decision_reasons": guardrails["reasons"],
        "warnings": pricing.application_warnings(form),
        "probability_details": probability_details,
        "existing_monthly_emi": round(existing_emi, 2),
        "recommended_amount": recommended_amount,
        "recommended_rate": recommended_rate,
        "requested_amount": body.requested_amount,
        "requested_tenure_months": body.requested_tenure_months,
        "amount_reduction": round(
            max(0.0, body.requested_amount - recommended_amount), 2
        ),
        "macro_used": {
            "country": form.get("country", body.country),
            "as_of_date": macro.as_of_date,
            "policy_rate": macro.policy_rate,
            "cpi_yoy": macro.cpi_yoy,
            "unemployment": macro.unemployment,
            "fx_index": macro.fx_index,
            "source": macro.source,
        },
    }

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO decision_audit (
                    created_at, applicant_name, customer_id, model_version,
                    requested_amount, recommended_amount, default_probability,
                    risk_class, decision, decision_reasons, credit_score,
                    monthly_income, max_overdue_days, country, state
                ) VALUES (
                    :created_at, :applicant_name, :customer_id, :model_version,
                    :requested_amount, :recommended_amount, :default_probability,
                    :risk_class, :decision, :decision_reasons, :credit_score,
                    :monthly_income, :max_overdue_days, :country, :state
                )
                """
            ),
            {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "applicant_name": body.name,
                "customer_id": body.customer_id,
                "model_version": "xgb-calibrated-v1",
                "requested_amount": body.requested_amount,
                "recommended_amount": recommended_amount,
                "default_probability": proba,
                "risk_class": guardrails["risk_class"],
                "decision": guardrails["decision"],
                "decision_reasons": json.dumps(guardrails["reasons"]),
                "credit_score": form["credit_score"],
                "monthly_income": form["monthly_income"],
                "max_overdue_days": form["max_overdue_days"],
                "country": form.get("country", body.country),
                "state": form.get("state", body.state),
            },
        )
    return response


@router.post("/evaluate/batch")
def evaluate_batch(body: BatchLoanApplications):
    """Score up to 500 applications and return a portfolio-level summary."""
    responses = [evaluate(application) for application in body.applications]
    expected_loss = sum(
        item["default_probability"] * 0.886 * item["recommended_amount"]
        for item in responses
    )
    approved = [item for item in responses if item["decision"] == "approve"]
    return {
        "applications": responses,
        "summary": {
            "applications": len(responses),
            "approved": len(approved),
            "manual_review": sum(item["decision"] == "manual_review" for item in responses),
            "declined": sum(item["decision"] == "decline" for item in responses),
            "recommended_exposure": round(
                sum(item["recommended_amount"] for item in responses), 2
            ),
            "expected_loss_lgd886": round(expected_loss, 2),
        },
    }

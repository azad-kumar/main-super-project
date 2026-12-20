"""Unit tests for the pure pricing engine (no DB, no network)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pricing import (
    DTI_LIMIT,
    MacroContext,
    affordability_adjusted_probability,
    application_guardrails,
    application_warnings,
    decision,
    macro_band,
    principal_for_emi,
    recommended_amount,
    recommended_rate,
    risk_class,
)


def _macro() -> MacroContext:
    return MacroContext(policy_rate=4.5, cpi_yoy=2.6, unemployment=4.1,
                       as_of_date="2026-06-30", source="test")


def test_rate_monotonic_in_default_probability():
    m = _macro()
    rates = [recommended_rate(p, 700, 48, m) for p in (0.0, 0.1, 0.25, 0.4, 0.55, 0.7, 0.9, 1.0)]
    assert all(a <= b for a, b in zip(rates, rates[1:])), rates


def test_rate_strictly_rises_with_risk_when_others_equal():
    m = _macro()
    assert recommended_rate(0.05, 700, 36, m) < recommended_rate(0.45, 700, 36, m)


def test_rate_within_bounds():
    m = _macro()
    for p in (0.0, 0.5, 1.0):
        for score in (300, 850):
            r = recommended_rate(p, score, 120, m)
            assert 1.5 <= r <= 22.0, (p, score, r)


def test_higher_score_discounts_rate():
    m = _macro()
    assert recommended_rate(0.2, 800, 48, m) < recommended_rate(0.2, 500, 48, m)


def test_longer_tenure_raises_rate():
    m = _macro()
    assert recommended_rate(0.2, 700, 60, m) > recommended_rate(0.2, 700, 24, m)


def test_macro_tightening_raises_rate():
    loose = MacroContext(2.0, 1.0, 3.0, "t", source="t")
    tight = MacroContext(6.0, 5.0, 8.0, "t", source="t")
    assert recommended_rate(0.2, 700, 48, tight) > recommended_rate(0.2, 700, 48, loose)


def test_fx_stress_raises_rate():
    base = MacroContext(4.5, 2.6, 4.0, "t", fx_index=1.0, source="t")
    stressed = MacroContext(4.5, 2.6, 4.0, "t", fx_index=1.2, source="t")
    assert recommended_rate(0.2, 700, 48, stressed) > recommended_rate(0.2, 700, 48, base)


def _emi(amount: float, annual_rate: float, months: int) -> float:
    r = annual_rate / 100 / 12
    return amount * r * (1 + r) ** months / ((1 + r) ** months - 1)


def test_amount_respects_dti_cap():
    income = 4_000
    existing_emi = 1_000
    headroom = income * DTI_LIMIT - existing_emi  # 1400
    amount = recommended_amount(income, existing_emi, 500_000, 48, 700)
    # the engine prices affordability at 10%; the EMI at 10% must fit headroom
    emi = _emi(amount, 10.0, 48)
    assert emi <= headroom + 1e-6, (amount, emi, headroom)


def test_amount_zero_when_no_headroom():
    assert recommended_amount(1_000, 400, 50_000, 48, 700) == 0.0


def test_amount_below_rounding_increment_is_not_rounded_to_zero():
    assert recommended_amount(5_000, 0, 50, 48, 645) == 50.0


def test_amount_never_exceeds_request_or_score_cap():
    assert recommended_amount(10_000, 0, 2_000, 48, 800) <= 2_000
    # poor score band caps at 25k even with huge income
    assert recommended_amount(50_000, 0, 500_000, 48, 400) <= 25_000


def test_score_caps_increase_with_quality():
    vals = [recommended_amount(50_000, 0, 500_000, 48, s) for s in (400, 600, 700, 820)]
    assert vals[0] <= vals[1] <= vals[2] <= vals[3], vals


def test_risk_class_and_decision_bands():
    assert risk_class(0.10) == "Low"
    assert risk_class(0.25) == "Medium"
    assert risk_class(0.50) == "High"
    assert decision(0.30) == "approve"
    assert decision(0.40) == "manual_review"
    assert decision(0.60) == "decline"


def test_affordability_adjusts_very_large_request_probability():
    form = {
        "monthly_income": 5000,
        "requested_amount": 25_000_000,
        "requested_tenure_months": 48,
    }
    adjusted = affordability_adjusted_probability(0.0752, form)
    assert adjusted >= 0.95
    assert risk_class(adjusted) == "High"


def test_affordability_does_not_risk_up_normal_request():
    form = {
        "monthly_income": 5000,
        "requested_amount": 25_000,
        "requested_tenure_months": 48,
    }
    adjusted = affordability_adjusted_probability(0.05, form)
    assert adjusted == 0.05


def test_guardrails_decline_severe_out_of_range_request():
    form = {
        "credit_score": 680,
        "max_overdue_days": 0,
        "requested_amount": 25_000_000,
    }
    result = application_guardrails(0.012, form, 70_700)
    assert result["decision"] == "decline"
    assert result["risk_class"] == "High"
    assert any("training range" in reason for reason in result["reasons"])


def test_guardrails_decline_no_affordable_amount():
    form = {
        "credit_score": 680,
        "max_overdue_days": 0,
        "requested_amount": 25_000,
    }
    result = application_guardrails(0.05, form, 0)
    assert result["decision"] == "decline"
    assert any("DTI" in reason for reason in result["reasons"])


def test_guardrails_manual_review_past_delinquency():
    form = {
        "credit_score": 700,
        "max_overdue_days": 54,
        "requested_amount": 20_000,
    }
    result = application_guardrails(0.05, form, 20_000)
    assert result["decision"] == "manual_review"
    assert result["risk_class"] == "Medium"
    assert result["reasons"] == [
        "Maximum overdue history is 54 days (30-day manual-review threshold)."
    ]


def test_active_loan_training_range_warning_is_non_blocking():
    form = {
        "customer_id": None,
        "active_loans": 100,
        "credit_score": 680,
        "max_overdue_days": 0,
        "requested_amount": 25_000,
    }

    warnings = application_warnings(form)
    assert len(warnings) == 1
    assert "100" in warnings[0]
    assert "training range (maximum 1)" in warnings[0]
    assert "assumed to be $0" in warnings[0]
    assert application_warnings({**form, "active_loans": 1}) == []
    assert application_guardrails(0.05, form, 25_000) == application_guardrails(
        0.05, {**form, "active_loans": 1}, 25_000
    )


def test_existing_customer_active_loan_warning_does_not_assume_missing_emi():
    warnings = application_warnings({"customer_id": 42, "active_loans": 2})

    assert len(warnings) == 1
    assert "training range (maximum 1)" in warnings[0]
    assert "assumed to be $0" not in warnings[0]


def test_macro_band():
    assert macro_band(400) == "poor"
    assert macro_band(580) == "fair"
    assert macro_band(700) == "good"
    assert macro_band(800) == "excellent"


def _emi_at(amount: float, annual_rate: float, months: int) -> float:
    r = annual_rate / 100 / 12
    return amount * r * (1 + r) ** months / ((1 + r) ** months - 1)


def test_amount_dti_consistent_at_reference_rate():
    """The recommended amount's EMI at the rate it's priced with must stay
    within the DTI headroom (regression: was priced at a hardcoded 10%)."""
    from pricing import _tenure_factor

    income, existing, tenure = 4_000, 500, 48
    for ref_rate in (4.0, 10.0, 18.0, 22.0):
        amount = recommended_amount(income, existing, 500_000, tenure, 800,
                                    reference_rate=ref_rate)
        headroom = income * DTI_LIMIT - existing
        assert _emi_at(amount, ref_rate, tenure) <= headroom * _tenure_factor(tenure) + 1e-6


def test_tenure_factor_respects_floor():
    from pricing import _tenure_factor

    for t in (1, 6, 11, 12, 24):
        assert _tenure_factor(t) >= 0.6 - 1e-9, (t, _tenure_factor(t))


def test_load_macro_fallback_when_snapshot_missing(monkeypatch):
    import pricing

    monkeypatch.setattr(
        pricing, "MACRO_SNAPSHOT_PATH",
        type(pricing.MACRO_SNAPSHOT_PATH)(str(pricing.ROOT / "data" / "does_not_exist.json")),
    )
    ctx = pricing.load_macro("USA")
    assert ctx.source == "fallback:hardcoded-defaults"
    assert ctx.policy_rate == 4.0


def test_load_macro_unknown_country_gives_blend():
    import pricing

    ctx = pricing.load_macro("Atlantis")
    assert ctx.source == "snapshot:global-blend"
    assert ctx.policy_rate > 0


def test_fetch_live_fx_falls_back_to_neutral(monkeypatch):
    import httpx
    import pricing

    def _raise(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(httpx, "get", _raise)
    assert pricing.fetch_live_fx() == 1.0

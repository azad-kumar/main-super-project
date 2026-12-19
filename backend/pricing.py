"""
Pricing engine: recommends the optimal loan amount and interest rate for a
customer, given their profile, the model's default probability, and macro
economics data (bundled snapshot; optionally upgraded with live FX).

Pure functions only - no I/O except loading the macro snapshot, so the whole
engine is trivially unit-testable.
"""
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MACRO_SNAPSHOT_PATH = ROOT / "data" / "macro_snapshot.json"

# --- tunables ---------------------------------------------------------------
DTI_LIMIT = 0.35            # max fraction of income that total EMI may consume
TENURE_FACTOR_RANGE = (0.6, 1.0)  # affordability scales down for short tenures
SCORE_LINE_CAP = {          # max recommended amount per credit-score band
    "poor": 25_000,         # 300-549
    "fair": 60_000,         # 550-649
    "good": 120_000,        # 650-749
    "excellent": 250_000,   # 750+
}
RATE_FLOOR = 1.5
RATE_CEILING = 22.0
RISK_PREMIUM_MAX = 12.0     # bps-spread added at p_default = 1.0
QUALITY_DISCOUNT_MAX = 4.0  # spread removed at score = 850


def macro_band(score: int) -> str:
    if score >= 750:
        return "excellent"
    if score >= 650:
        return "good"
    if score >= 550:
        return "fair"
    return "poor"


def _tenure_factor(tenure_months: int) -> float:
    lo, hi = TENURE_FACTOR_RANGE
    if tenure_months >= 60:
        return hi
    # Linear ramp 12->60 months, clamped to the documented [lo, hi] range so
    # tenures under 12 months still respect the floor.
    return max(lo, lo + (hi - lo) * (tenure_months - 12) / 48)


@dataclass
class MacroContext:
    """Real-time global economics input to the pricing engine."""
    policy_rate: float          # central bank policy rate (%)
    cpi_yoy: float             # headline inflation (%)
    unemployment: float         # (%)
    as_of_date: str
    fx_index: float = 1.0      # USD index; >1 means USD stronger -> +3bp/pt
    source: str = "snapshot"
    notes: list = field(default_factory=list)

    @property
    def base_rate(self) -> float:
        """Real risk-free-ish base: policy rate + inflation drag + FX stress."""
        return self.policy_rate + self.cpi_yoy * 0.35 + max(0.0, self.fx_index - 1.0) * 0.3


_FALLBACK_MACRO = {
    "policy_rate": 4.0,
    "cpi_yoy": 3.0,
    "unemployment": 5.0,
    "as_of_date": "unknown",
}


def load_macro(country: str | None = None) -> MacroContext:
    """Load the bundled macro snapshot; `country=None` gives a global blend.

    A missing or corrupt snapshot file must never take the loan API down —
    fall back to neutral hardcoded macro assumptions.
    """
    try:
        snap = json.loads(MACRO_SNAPSHOT_PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return MacroContext(
            **_FALLBACK_MACRO,
            source="fallback:hardcoded-defaults",
            notes=["macro snapshot missing or corrupt; using neutral defaults"],
        )
    if country in snap:
        row = snap[country]
        return MacroContext(
            policy_rate=row["policy_rate"],
            cpi_yoy=row["cpi_yoy"],
            unemployment=row["unemployment"],
            as_of_date=row["as_of_date"],
            source=f"snapshot:{country}",
        )
    rows = list(snap.values())
    n = len(rows)
    return MacroContext(
        policy_rate=round(sum(r["policy_rate"] for r in rows) / n, 2),
        cpi_yoy=round(sum(r["cpi_yoy"] for r in rows) / n, 2),
        unemployment=round(sum(r["unemployment"] for r in rows) / n, 2),
        as_of_date=max(r["as_of_date"] for r in rows),
        source="snapshot:global-blend",
        notes=["country not in snapshot; using global blend"],
    )


def fetch_live_fx() -> float:
    """Best-effort live USD index from the open.er-api.com API (no key needed).

    Returns a ratio around 1.0: 1.0 = neutral, 1.05 = USD 5% stronger.
    Falls back to 1.0 on any failure so pricing always works offline.
    """
    import httpx

    # open.er-api.com returns FORWARD rates (units per 1 USD). The basket
    # mean is dominated by JPY (~150) and INR (~83): a typical neutral value
    # is ~48 units/USD. A stronger USD (fewer units per USD) lowers the
    # basket mean -> fx_index > 1 -> +rate stress.
    FX_BASKET_NEUTRAL = 48.0

    try:
        r = httpx.get("https://open.er-api.com/v6/latest/USD", timeout=5)
        r.raise_for_status()
        rates = r.json()["rates"]
        basket = [rates[c] for c in ("EUR", "GBP", "JPY", "INR", "BRL") if c in rates]
        if not basket:
            return 1.0
        mean_fwd = sum(basket) / len(basket)
        return round(FX_BASKET_NEUTRAL / mean_fwd, 3)
    except Exception:
        return 1.0


# --- amount -----------------------------------------------------------------
def recommended_amount(
    monthly_income: float,
    existing_emi: float,
    requested_amount: float,
    requested_tenure_months: int,
    credit_score: int,
    reference_rate: float = 10.0,
    max_amount_override: float | None = None,
) -> float:
    """The largest loan the customer can service without breaching DTI cap.

    = min(affordability, DTI cap, score band cap, requested, override)
    Rounded down to the nearest 100.

    `reference_rate` must be the annual rate the loan would actually be
    charged (e.g. the engine's own recommended_rate), so the affordability
    EMI check is DTI-consistent: the recommended amount's EMI at that rate
    never pushes total EMI past DTI_LIMIT.
    """
    tf = _tenure_factor(requested_tenure_months)
    dti_headroom = monthly_income * DTI_LIMIT - existing_emi
    if dti_headroom <= 0:
        return 0.0
    # Affordability: the max EMI the customer can add = DTI headroom scaled by
    # tenure factor; convert that EMI back to principal at the loan's actual rate.
    target_emi = dti_headroom * tf
    affordability = principal_for_emi(
        target_emi, annual_rate=reference_rate, months=requested_tenure_months
    )
    cap = SCORE_LINE_CAP[macro_band(credit_score)]
    if max_amount_override is not None:
        cap = min(cap, max_amount_override)
    amount = min(affordability, cap, requested_amount)
    # Floor (never round up) so the DTI cap is never breached by rounding.
    return float(max(0.0, math.floor(amount / 100.0) * 100.0))


def principal_for_emi(emi: float, annual_rate: float, months: int) -> float:
    r = annual_rate / 100 / 12
    if r == 0:
        return emi * months
    return emi * ((1 - (1 + r) ** (-months)) / r)


# --- rate -------------------------------------------------------------------
def recommended_rate(
    default_probability: float,
    credit_score: int,
    requested_tenure_months: int,
    macro: MacroContext,
) -> float:
    """Risk-based rate: macro base + tenor adj + risk premium - quality discount.

    Monotonic: higher default probability -> strictly higher rate (all else equal).
    """
    base = macro.base_rate
    tenor_adj = 0.0 if requested_tenure_months <= 36 else min(
        1.5, (requested_tenure_months - 36) * 0.03
    )
    risk_premium = RISK_PREMIUM_MAX * default_probability ** 2
    quality_discount = QUALITY_DISCOUNT_MAX * max(0.0, (credit_score - 600)) / 250.0
    rate = base + tenor_adj + risk_premium - quality_discount
    return round(max(RATE_FLOOR, min(RATE_CEILING, rate)), 2)


def risk_class(p: float) -> str:
    if p >= 0.35:
        return "High"
    if p >= 0.15:
        return "Medium"
    return "Low"


def decision(p: float) -> str:
    if p >= 0.5:
        return "decline"
    if p >= 0.35:
        return "manual_review"
    return "approve"

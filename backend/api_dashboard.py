"""GET /api/dashboard/* - portfolio health KPIs + series, all filterable.

Risk class business rule (deterministic, SQL-filterable, documented for the bank):
  High   : credit_score < 550 OR max_overdue_days >= 90
  Medium : credit_score < 680 OR max_overdue_days >= 30
  Low    : credit_score >= 700 AND max_overdue_days < 30

All endpoints accept the same optional filters:
  country, state, age_min, age_max, risk_class (Low|Medium|High),
  status (active|overdue|paid|defaulted|cancelled), from_date, to_date
"""
import json
import time
from typing import Optional

from fastapi import APIRouter, Query
from sqlalchemy import text

from db import engine

router = APIRouter(prefix="/api/dashboard")

# Tiny TTL cache for KPI/series queries (same pattern as the data-analyzer project)
_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_TTL = 120


_RISK_SQL = {
    "High": "(c.credit_score < 550 OR c.max_overdue_days >= 90)",
    "Medium": "((c.credit_score < 680 OR c.max_overdue_days >= 30) AND NOT (c.credit_score < 550 OR c.max_overdue_days >= 90))",
    "Low": "(c.credit_score >= 700 AND c.max_overdue_days < 30)",
}


def _where_clauses(f: dict) -> tuple[list[str], dict]:
    """Return (clauses, params). Customer filters use `c.`, loan filters use `l.`."""
    clauses: list[str] = []
    params: dict = {}
    if f["country"]:
        clauses.append("c.country = :country")
        params["country"] = f["country"]
    if f["state"]:
        clauses.append("c.state = :state")
        params["state"] = f["state"]
    if f["age_min"] is not None:
        clauses.append("c.age >= :age_min")
        params["age_min"] = f["age_min"]
    if f["age_max"] is not None:
        clauses.append("c.age <= :age_max")
        params["age_max"] = f["age_max"]
    if f["risk_class"]:
        clauses.append(_RISK_SQL[f["risk_class"]])
    if f["status"]:
        clauses.append("l.status = :status")
        params["status"] = f["status"]
    if f["from_date"]:
        clauses.append("l.disbursed_date >= :from_date")
        params["from_date"] = f["from_date"]
    if f["to_date"]:
        clauses.append("l.disbursed_date <= :to_date")
        params["to_date"] = f["to_date"]
    return clauses, params


def _join(f: dict, use_loan_filters: bool) -> tuple[str, str, dict]:
    """Return (from_clause, where_clause, params).

    `where_clause` is the bare condition string ("a = 1 and b = 2") or "" -
    callers add the " where " / " and " keywords themselves.
    """
    clauses, params = _where_clauses(f)
    # Without a loans join, loan-level clauses can't apply - drop them.
    if not use_loan_filters:
        params = {k: v for k, v in params.items() if k not in ("status", "from_date", "to_date")}
        clauses = [c for c in clauses if not c.startswith("l.")]
    from_clause = (
        "from loans l join customers c on c.customer_id = l.customer_id"
        if use_loan_filters else "from customers c"
    )
    return from_clause, " and ".join(clauses), params


def _cached(key: str, producer) -> dict:
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < _CACHE_TTL:
        return hit[1]
    out = producer()
    _CACHE[key] = (time.time(), out)
    if len(_CACHE) > 300:
        _CACHE.pop(min(_CACHE, key=lambda k: _CACHE[k][0]), None)
    return out


def _cache_key(endpoint: str, f: dict) -> str:
    return f"{endpoint}:" + json.dumps(f, sort_keys=True, default=str)


def _where_kw(clause: str) -> str:
    return f" where {clause}" if clause else ""


def _and_kw(clause: str) -> str:
    return f" and {clause}" if clause else ""


@router.get("/kpis")
def kpis(
    country: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    age_min: Optional[int] = Query(None, ge=0),
    age_max: Optional[int] = Query(None, ge=0),
    risk_class: Optional[str] = Query(None, pattern="^(Low|Medium|High)$"),
    status: Optional[str] = Query(None, pattern="^(active|overdue|paid|defaulted|cancelled)$"),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
) -> dict:
    """Portfolio health KPIs for the filtered customer population.

    Customer filters shape who is in scope; `status`/date filters additionally
    shape the loan-level aggregates.
    """
    f = dict(country=country, state=state, age_min=age_min, age_max=age_max,
             risk_class=risk_class, status=status, from_date=from_date, to_date=to_date)
    cust_from, cust_where, cust_params = _join(f, use_loan_filters=False)
    loan_from, loan_where, loan_params = _join(f, use_loan_filters=True)
    # loan_where carries ALL conditions (customer + loan-level status/date),
    # so every KPI below is internally consistent with the active filters.
    live_cond = "l.status in ('active','overdue')" + _and_kw(loan_where)
    all_cond = "l.status != 'cancelled'" + _and_kw(loan_where)

    def run() -> dict:
        with engine.connect() as conn:
            cust_rows = conn.execute(
                text(f"""
                    select count(*), round(coalesce(avg(c.max_overdue_days),0),1)
                    {cust_from}{_where_kw(cust_where)}
                """), cust_params,
            ).fetchone()

            live = conn.execute(
                text(f"""
                    select count(*),
                           coalesce(sum(l.outstanding_balance),0),
                           coalesce(sum(case when l.status in ('overdue','defaulted')
                                             then l.outstanding_balance else 0 end),0),
                           round(coalesce(avg(l.interest_rate),0),2)
                    {loan_from} where {live_cond}
                """), loan_params,
            ).fetchone()

            all_loans = conn.execute(
                text(f"""
                    select count(*),
                           coalesce(sum(case when l.is_default=1 then 1 else 0 end),0)
                    {loan_from} where {all_cond}
                """), loan_params,
            ).fetchone()

            at_risk = conn.execute(
                text(f"""
                    select coalesce(sum(l.outstanding_balance),0)
                    {loan_from}
                    where l.status in ('active','overdue')
                      and (c.credit_score < 680 or c.max_overdue_days >= 30)
                """ + _and_kw(loan_where)),
                loan_params,
            ).fetchone()

            balance = float(live[1] or 0)
            npl = float(live[2] or 0)
            n_all, n_def = int(all_loans[0] or 0), int(all_loans[1] or 0)
            return {
                "active_balance": round(balance, 2),
                "live_loans": int(live[0] or 0),
                "npl_ratio_pct": round(100.0 * npl / max(balance, 1.0), 2),
                "avg_portfolio_rate": float(live[3] or 0),
                "default_rate_pct": round(100.0 * n_def / max(n_all, 1), 2),
                "approval_rate_pct": round(100.0 * (n_all - n_def) / max(n_all, 1), 2),
                "customers_in_scope": int(cust_rows[0] or 0),
                "avg_overdue_days": float(cust_rows[1] or 0),
                "loans_at_risk_balance": round(float(at_risk[0] or 0), 2),
            }

    return _cached(_cache_key("kpis", f), run)


@router.get("/series")
def series(
    country: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    age_min: Optional[int] = Query(None, ge=0),
    age_max: Optional[int] = Query(None, ge=0),
    risk_class: Optional[str] = Query(None, pattern="^(Low|Medium|High)$"),
    status: Optional[str] = Query(None, pattern="^(active|overdue|paid|defaulted|cancelled)$"),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
) -> dict:
    """Charts: risk mix, NPL by country, disbursement trend - all filtered."""
    f = dict(country=country, state=state, age_min=age_min, age_max=age_max,
             risk_class=risk_class, status=status, from_date=from_date, to_date=to_date)
    loan_from, loan_where, loan_params = _join(f, use_loan_filters=True)
    live_cond = "l.status in ('active','overdue')" + _and_kw(loan_where)
    # Trend honors the user's date filters; no hardcoded window, so historical
    # windows return data instead of an empty chart.
    trend_cond = "l.status != 'cancelled'" + _and_kw(loan_where)

    def run() -> dict:
        with engine.connect() as conn:
            mix = conn.execute(
                text(f"""
                    select case
                        when c.credit_score < 550 or c.max_overdue_days >= 90 then 'High'
                        when c.credit_score < 680 or c.max_overdue_days >= 30 then 'Medium'
                        else 'Low' end as risk_class,
                           count(*),
                           round(coalesce(sum(l.outstanding_balance),0),2)
                    {loan_from} where {live_cond}
                    group by 1
                """), loan_params,
            ).fetchall()

            by_country = conn.execute(
                text(f"""
                    select c.country,
                           round(coalesce(sum(case when l.status in ('overdue','defaulted')
                                                   then l.outstanding_balance else 0 end),0),2),
                           round(coalesce(sum(l.outstanding_balance),0),2)
                    {loan_from} where {live_cond}
                    group by c.country order by c.country
                """), loan_params,
            ).fetchall()

            trend = conn.execute(
                text(f"""
                    select strftime('%Y-%m', l.disbursed_date) as month,
                           count(*),
                           round(coalesce(sum(l.amount),0),2)
                    {loan_from} where {trend_cond}
                    group by 1 order by 1
                """), loan_params,
            ).fetchall()

            return {
                "risk_mix": [
                    {"risk_class": r[0], "loans": int(r[1]), "balance": float(r[2] or 0)} for r in mix
                ],
                "npl_by_country": [
                    {"country": r[0], "npl_balance": float(r[1] or 0), "total_balance": float(r[2] or 0)}
                    for r in by_country
                ],
                "disbursement_trend": [
                    {"month": r[0], "loans": int(r[1]), "disbursed": float(r[2] or 0)} for r in trend
                ],
            }

    return _cached(_cache_key("series", f), run)


@router.get("/filters/meta")
def filter_meta() -> dict:
    """Country/state/option lists for the frontend filter bar."""
    with engine.connect() as conn:
        countries = [r[0] for r in conn.execute(text("select distinct country from customers order by country"))]
        states = {
            c: [x[0] for x in conn.execute(
                text("select distinct state from customers where country = :c order by state"),
                {"c": c},
            )]
            for c in countries
        }
    return {
        "countries": countries,
        "states": states,
        "statuses": ["active", "overdue", "paid", "defaulted", "cancelled"],
        "risk_classes": ["Low", "Medium", "High"],
        "age_range": [18, 85],
    }

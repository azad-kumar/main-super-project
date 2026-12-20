"""
FastAPI entrypoint for the Super Credit Analyst backend.

Run:
    uvicorn app:app --reload --port 8000

Routers:
  /api/loan/evaluate       POST  loan decision + recommended amount/rate
  /api/dashboard/kpis      GET   portfolio KPIs (filterable)
  /api/dashboard/series    GET   charts (filterable)
  /api/dashboard/filters/meta GET  filter option lists
  /api/chat                POST  AI analyst assistant
"""
import os
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from cors_config import get_cors_origins
from api_loan import router as loan_router
from api_dashboard import router as dashboard_router
from api_chat import router as chat_router
from api_customer import router as customer_router
from loan_tracking import router as loan_tracking_router, seed_demo_installments
from db import init_schema

# db.py prints a banner on import; silence SQLAlchemy echo noise
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

app = FastAPI(
    title="Super Credit Analyst",
    description="Loan evaluation, portfolio dashboard, pricing & AI assistant",
    version="1.0",
)

# Ensure the schema exists even if the DB file is fresh/renamed (idempotent:
# CREATE TABLE IF NOT EXISTS), so pointing CREDIT_ANALYST_DATABASE_URL at an
# empty SQLite/Postgres does not produce 'no such table' 500s.
init_schema()

# Allow local development and the configured Render frontend to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(os.environ.get("CORS_ORIGINS", "")),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(loan_router)
app.include_router(dashboard_router)
app.include_router(chat_router)
app.include_router(customer_router)
app.include_router(loan_tracking_router)


@app.on_event("startup")
def initialize_loan_tracking() -> None:
    seeded = seed_demo_installments()
    if seeded:
        logging.getLogger(__name__).info(
            "Seeded %s demo loan installments for DPD monitoring", seeded
        )


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "title": "Super Credit Analyst"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)

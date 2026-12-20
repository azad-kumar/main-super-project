# Super Credit Analyst

An end-to-end credit platform that combines three features:

1. **Loan Evaluation** — a bank staff member fills out an applicant form, the XGBoost
   risk model decides **approve / manual review / decline**, and the pricing engine
   recommends the **optimal loan amount** (DTI-capped, credit-score-banded) and the
   **interest rate** (macro + risk + quality based).
2. **AI Portfolio Dashboard** — org-level KPIs and charts with live multi-dimensional
   filters (country → state cascade, age range, risk class, loan status, date range).
3. **AI Analyst Chat** — ask the model about any evaluation, answered by an LLM
   (Inception Labs `mercury-3`, OpenAI-compatible endpoint). Falls back to a
   deterministic template when no LLM key is configured.
4. **Loan Tracking** — track installment schedules and payments, calculate DPD
   from the oldest unpaid installment, and classify accounts as Standard,
   SMA-0, SMA-1, SMA-2, or NPA.

## Data
The app ships with a **synthetic** customers + loans database (50k customers, ~174k
loans, ~10% default rate). Regenerate it with:

```bash
python backend/data_generator.py
```

This writes `backend/data/credit_analyst.db` and `backend/data/macro_snapshot.json`.
The default labels are produced by a hidden latent-risk formula (credit quality +
debt load + past delinquency + country risk), so the XGBoost model has a real signal
to learn — ROC-AUC ~0.95 on the held-out 20%.

## Tech stack
- **Backend:** Python 3.11 · FastAPI · SQLAlchemy · SQLite · pandas · XGBoost · joblib
- **Frontend:** React 19 · Vite · Tailwind v4 · Recharts · Zustand
- **LLM:** Inception Labs `mercury-3` (OpenAI-compatible; same as the data-analyzer project)

## Credit-risk controls

- Out-of-time model validation (oldest 70% train, middle 15% calibration, newest 15% test)
- Isotonic probability calibration
- ROC-AUC, Brier score, log loss, precision, recall, and F1 reporting
- Local SHAP risk factors for explainable applicant decisions
- DTI, credit score, delinquency, affordability, and out-of-domain guardrails
- Expected-loss and portfolio stress-test endpoints
- Protected attributes excluded from model features
- Post-model fairness reporting
- Immutable decision-audit table with model version and reason codes
- Batch scoring endpoint for up to 500 applications
- Docker and GitHub Actions CI

## Quick start

### 1. Backend
```bash
cd main_super_project
python -m venv .venv && .venv\Scripts\activate        # Windows
pip install -r backend/requirements.txt
python backend/data_generator.py                        # build the DB + macro snapshot
python backend/train_model.py                           # train XGBoost -> backend/models/
python -m pytest backend/tests -q                       # run pricing tests
uvicorn app:app --app-dir backend --port 8000           # start the API
```
API docs: <http://localhost:8000/docs>

### 2. Frontend
```bash
cd main_super_project/frontend
npm install
npm run dev                                             # http://localhost:5173 (proxies /api -> :8000)
```

### Render short-term deployment
The repository pins Render to Python 3.11.9 in `.python-version`. For a Python web
API service with the repository root as its root directory, use:

```bash
pip install -r backend/requirements.txt && python backend/data_generator.py && python backend/train_model.py
```

Use `uvicorn app:app --app-dir backend --host 0.0.0.0 --port $PORT` as the start
command and `/health` as the health check path. The build command generates the
synthetic database and model files that are excluded from Git. This service runs
the API; deploy the Vite frontend separately as a Render Static Site:

- Root Directory: `frontend`
- Build Command: `npm install && npm run build`
- Publish Directory: `dist`
- Environment variable: `VITE_BACKEND_URL=https://<your-api-service>.onrender.com`

After creating the Static Site, set `CORS_ORIGINS` on the API service to its
Render URL (for example, `https://<your-frontend>.onrender.com`) and redeploy
the API.

### 3. (Optional) Enable the AI chat
Copy your Inception Labs key into `backend/.env`:
```
INCEPTION_API_KEY=sk_...
```
Without it, the chat panel still works using a template fallback.

## API

| Method | Path | Description |
| --- | --- | --- |
| POST | `/api/loan/evaluate` | Risk decision + recommended amount/rate + macro used |
| GET | `/api/dashboard/kpis` | Portfolio KPIs (filterable) |
| GET | `/api/dashboard/series` | Charts: risk mix, NPL by country, disbursement trend |
| GET | `/api/dashboard/filters/meta` | Country/state/status option lists |
| POST | `/api/chat` | AI analyst answer |
| GET | `/api/loans/tracking/summary` | DPD bucket counts and balances |
| GET | `/api/loans/tracking` | Searchable/paginated live-account tracking |
| GET | `/api/loans/tracking/{loan_id}` | Installment and payment history |
| POST | `/api/loans/tracking/{loan_id}/payments` | Record a payment against due installments |

The portfolio dashboard includes a DPD asset-classification chart. The
**Loan Tracking** tab shows the ladder, account-level DPD, schedule, and
payment history. The supplied synthetic portfolio is initialized with
demonstration installment schedules; recording a payment appends a payment
ledger entry and updates the installment and loan balance. The displayed
SMA/NPA ladder is jurisdiction-dependent and should be configured to the
applicable regulator before production use.

All dashboard endpoints accept optional query filters: `country`, `state`,
`age_min`, `age_max`, `risk_class` (Low/Medium/High), `status`, `from_date`, `to_date`.

## Risk-class business rule
```
High   : credit_score < 550 OR max_overdue_days >= 90
Medium : credit_score < 680 OR max_overdue_days >= 30
Low    : credit_score >= 700 AND max_overdue_days < 30
```

## Layout
```
main_super_project/
├── backend/
│   ├── app.py            # FastAPI entry
│   ├── db.py             # engine + schema
│   ├── data_generator.py # synthetic customers + loans + macro snapshot
│   ├── train_model.py    # XGBoost training -> models/
│   ├── model_loader.py   # load artifacts + predict_application()
│   ├── pricing.py        # pure amount + rate engine
│   ├── llm.py            # Inception Labs client (mercury-3)
│   ├── api_loan.py       # POST /api/loan/evaluate
│   ├── api_dashboard.py  # GET /api/dashboard/*
│   ├── api_chat.py       # POST /api/chat
│   └── tests/            # pytest for the pricing engine
├── frontend/             # Vite React app
└── .venv/                # Python env (gitignored)
```

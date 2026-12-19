# Architecture

```text
React/Vite UI
      |
      v
FastAPI scoring, dashboard, batch, and governance APIs
      |
      +--> SQLite or PostgreSQL
      +--> Calibrated XGBoost model artifacts
      +--> Pricing and guardrail engine
      +--> SHAP/local explanations
      +--> Decision audit table
```

## Core Flow

1. The API validates the application.
2. XGBoost estimates default probability.
3. Isotonic calibration adjusts probability.
4. DTI, credit-band, delinquency, and out-of-domain guardrails constrain decisions.
5. The pricing engine calculates affordable amount and risk-adjusted rate.
6. The decision and model inputs are written to the audit table.

## Deployment

Docker builds the API and model artifacts. GitHub Actions runs backend tests and
the frontend production build. PostgreSQL can replace SQLite through
`CREDIT_ANALYST_DATABASE_URL`.

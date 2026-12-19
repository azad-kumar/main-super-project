# Model Card

## Purpose

Super Credit Analyst estimates the probability of loan default and provides:

- approve, manual-review, or decline decisions;
- recommended loan amount and interest rate;
- local SHAP-style risk factors;
- guardrails for out-of-domain and unaffordable requests.

## Data

The demonstration database contains 50,000 synthetic customers and approximately
174,000 loan records. The generator uses a hidden latent-risk formula combining
credit quality, debt load, delinquency history, and country risk. Synthetic data
must not be presented as evidence of real customer performance.

## Model

- Algorithm: calibrated XGBoost
- Calibration: isotonic
- Training: 70% oldest loans
- Calibration: next 15%
- Test: newest 15%
- Protected attributes: excluded from model features
- Metrics: accuracy, precision, recall, F1, ROC-AUC, Brier score, and log loss

## Intended Use

Decision support for loan applications and analyst demonstrations.

## Out-of-Scope / Limitations

- Not approved for real lending decisions.
- Synthetic relationships are not representative of real populations.
- The model can fail for values outside the generated feature range.
- External macroeconomic values are snapshots or best-effort live FX data.
- Fairness monitoring does not remove all sources of historical bias.

## Monitoring

Monitor PSI/CSI-style feature drift, default-rate drift, calibration, score
distribution, adverse-action reason stability, and recalibration need.

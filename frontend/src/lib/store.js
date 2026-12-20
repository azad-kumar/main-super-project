import { create } from 'zustand'

// Dashboard filter state shared across KPI + chart widgets.
export const useFilters = create((set) => ({
  country: '',
  state: '',
  age_min: null,
  age_max: null,
  credit_score_min: null,
  credit_score_max: null,
  overdue_days_min: null,
  overdue_days_max: null,
  loan_amount_min: null,
  loan_amount_max: null,
  risk_class: '',
  status: '',
  from_date: '',
  to_date: '',
  set: (patch) => set((s) => ({ ...s, ...patch, ...(patch.country !== undefined ? { state: '' } : {}) })),
  reset: () =>
    set({
      country: '', state: '', age_min: null, age_max: null,
      credit_score_min: null, credit_score_max: null,
      overdue_days_min: null, overdue_days_max: null,
      loan_amount_min: null, loan_amount_max: null,
      risk_class: '', status: '', from_date: '', to_date: '',
    }),
}))

// Loan evaluation form state
export const useLoanForm = create((set) => ({
  form: {
    name: '',
    age: 38,
    gender: 'Male',
    country: 'USA',
    state: 'California',
    education: 'Secondary',
    occupation: 'Skilled Labor',
    employment_status: 'Employed',
    monthly_income: 5000,
    credit_score: 680,
    active_loans: 0,
    total_outstanding: 0,
    max_overdue_days: 0,
    requested_amount: 25000,
    requested_tenure_months: 48,
  },
  result: null,
  error: null,
  setForm: (patch) => set((s) => ({ form: { ...s.form, ...patch } })),
  setResult: (result) => set({ result, error: null }),
  setError: (error) => set({ error, result: null }),
}))

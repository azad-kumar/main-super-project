import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useLoanForm } from '../lib/store'
import { useFilters } from '../lib/store'
import AmortizationSchedule from '../components/AmortizationSchedule'
import LTVBadge from '../components/LTVBanner'
import RateSensitivityTable from '../components/RateSensitivityTable'

const FIELD_LABELS = {
  name: 'Full name',
  age: 'Age',
  monthly_income: 'Monthly income',
  credit_score: 'Credit score',
  active_loans: 'Active loans',
  total_outstanding: 'Outstanding balance',
  max_overdue_days: 'Max overdue days',
  requested_amount: 'Requested amount',
  requested_tenure_months: 'Tenure',
}

function validateLoanForm(form) {
  const errors = {}
  const finiteNumber = (value) => typeof value === 'number' && Number.isFinite(value)
  const wholeNumber = (value) => finiteNumber(value) && Number.isInteger(value)

  if (!wholeNumber(form.age) || form.age < 18 || form.age > 90) {
    errors.age = 'Enter a whole-number age from 18 to 90.'
  }
  if (!finiteNumber(form.monthly_income) || form.monthly_income <= 0 || form.monthly_income > 1000000) {
    errors.monthly_income = 'Enter monthly income greater than 0 and no more than $1,000,000.'
  }
  if (!wholeNumber(form.credit_score) || form.credit_score < 300 || form.credit_score > 850) {
    errors.credit_score = 'Enter a credit score from 300 to 850.'
  }
  if (!wholeNumber(form.active_loans) || form.active_loans < 0 || form.active_loans > 100) {
    errors.active_loans = 'Enter 0 to 100 active loans.'
  }
  if (!finiteNumber(form.total_outstanding) || form.total_outstanding < 0 || form.total_outstanding > 100000000) {
    errors.total_outstanding = 'Enter an outstanding balance from $0 to $100,000,000.'
  }
  if (!wholeNumber(form.max_overdue_days) || form.max_overdue_days < 0 || form.max_overdue_days > 3650) {
    errors.max_overdue_days = 'Enter 0 to 3,650 overdue days.'
  }
  if (!finiteNumber(form.requested_amount) || form.requested_amount <= 0 || form.requested_amount > 100000000) {
    errors.requested_amount = 'Enter a requested amount greater than $0 and no more than $100,000,000.'
  }
  if (![12, 24, 36, 48, 60, 84, 120, 180].includes(form.requested_tenure_months)) {
    errors.requested_tenure_months = 'Select a valid tenure.'
  }
  return errors
}

function formatApiError(error) {
  if (!error?.detail) return error?.message || 'Unable to evaluate this application.'

  const detail = error.detail?.detail ?? error.detail
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      const field = item.loc?.find((part) => part !== 'body')
      const label = FIELD_LABELS[field] || field || 'This field'
      const message = item.msg || 'has an invalid value'
      return `${label}: ${message}`
    }).join(' ')
  }
  if (typeof detail === 'string') return detail
  return 'Please correct the highlighted form values.'
}

const DECISION_STYLE = {
  approve: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  manual_review: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  decline: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
}

// Fields shown in the "Applicant profile" card after an evaluation.
const PROFILE_ROWS = [
  { key: 'name', label: 'Full name' },
  { key: 'age', label: 'Age' },
  { key: 'gender', label: 'Gender' },
  { key: 'country', label: 'Country' },
  { key: 'state', label: 'State / Region' },
  { key: 'education', label: 'Education' },
  { key: 'occupation', label: 'Occupation' },
  { key: 'employment_status', label: 'Employment' },
  { key: 'monthly_income', label: 'Monthly income', render: (p) => fmtMoney(p.monthly_income) },
  { key: 'credit_score', label: 'Credit score' },
  { key: 'active_loans', label: 'Active loans' },
  { key: 'total_outstanding', label: 'Outstanding balance', render: (p) => fmtMoney(p.total_outstanding) },
  { key: 'max_overdue_days', label: 'Max overdue days' },
  { key: 'existing_monthly_emi', label: 'Existing EMI', render: (p) => fmtMoney(p.existing_monthly_emi) },
]

function Field({ label, error, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-400">{label}</span>
      {children}
      {error && <span className="mt-1 block text-xs leading-4 text-rose-400">{error}</span>}
    </label>
  )
}

const inputCls =
  'w-full rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-500'
const invalidInputCls =
  'w-full rounded-lg border border-rose-500 bg-slate-800 px-3 py-2 text-sm text-slate-100 outline-none focus:border-rose-400'

export default function LoanEvaluation() {
  const { form, setForm, result, error, setResult, setError } = useLoanForm()
  const { countries, states, setStatus, setCountry } = useFilterMeta()
  const [busy, setBusy] = useState(false)
  const [fieldErrors, setFieldErrors] = useState({})

  // Existing-customer quick evaluate
  const [custBusy, setCustBusy] = useState(false)
  const [custError, setCustError] = useState(null)
  const [custId, setCustId] = useState('')
  const [custAmount, setCustAmount] = useState('')
  const [custTenure, setCustTenure] = useState(48)

  // Which input panel to show: 'new' (full application form) or 'existing' (CX id + loan only)
  const [cxMode, setCxMode] = useState('new')

  async function evaluateExisting() {
    if (!custId.trim()) {
      setCustError('Enter an existing customer ID (the rest of the profile is pulled from the database).')
      return
    }
    const amount = Number(custAmount)
    if (!Number.isFinite(amount) || amount <= 0) {
      setCustError('Enter the loan amount the customer wants (greater than 0).')
      return
    }
    setCustBusy(true)
    setCustError(null)
    try {
      const r = await api.evaluateLoan({
        customer_id: Number(custId),
        requested_amount: amount,
        requested_tenure_months: custTenure,
      })
      setResult(r)
    } catch (e) {
      setCustError(formatApiError(e))
    } finally {
      setCustBusy(false)
    }
  }

  const [question, setQuestion] = useState(
    'Summarize this decision and suggest a counter-offer.'
  )
  const [chat, setChat] = useState(null)
  const [chatBusy, setChatBusy] = useState(false)

  async function evaluate() {
    const validationErrors = validateLoanForm(form)
    setFieldErrors(validationErrors)
    if (Object.keys(validationErrors).length) {
      setError('Please correct the highlighted fields before evaluating.')
      setBusy(false)
      return
    }

    setBusy(true)
    try {
      const r = await api.evaluateLoan(form)
      setResult(r)
    } catch (e) {
      setError(formatApiError(e))
    } finally {
      setBusy(false)
    }
  }

  function updateField(patch) {
    const nextForm = { ...form, ...patch }
    setForm(patch)
    setFieldErrors(validateLoanForm(nextForm))
    setError(null)
  }

  async function ask() {
    setChatBusy(true)
    setChat(null)
    try {
      const r = await api.chat(question, result)
      setChat(r)
    } catch (e) {
      setChat({ answer: `Chat error: ${e.message}`, engine: 'error' })
    } finally {
      setChatBusy(false)
    }
  }

  const riskPct = result ? result.default_probability * 100 : 0
  const riskPctLabel =
    riskPct > 0 && riskPct < 1 ? riskPct.toFixed(2) : riskPct.toFixed(1)

  function softLTV(requestedAmount, monthlyIncome) {
    if (!monthlyIncome || monthlyIncome <= 0) return null
    return (requestedAmount / (monthlyIncome * 12 * 2.5)).toFixed(2)
  }

  function fmtMoney(n) {
    return '$' + Number(n || 0).toLocaleString()
  }
  function humanize(f) {
    return f.replace(/_/g, ' ')
  }

  // Segmented toggle between the two customer entry modes
  function ModeToggle() {
    const items = [
      { key: 'new', label: 'New customer' },
      { key: 'existing', label: 'Existing customer' },
    ]
    return (
      <div className="inline-flex rounded-lg border border-slate-700 bg-slate-800/60 p-1">
        {items.map((it) => (
          <button
            key={it.key}
            onClick={() => setCxMode(it.key)}
            className={
              'rounded-md px-3 py-1.5 text-sm font-medium transition ' +
              (cxMode === it.key
                ? 'bg-indigo-600 text-white'
                : 'text-slate-300 hover:text-white')
            }
          >
            {it.label}
          </button>
        ))}
      </div>
    )
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
      {/* Left column: pick customer type, then the matching form */}
      <div className="space-y-4">
        <ModeToggle />

        {cxMode === 'existing' ? (
      <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <h2 className="text-base font-semibold">Existing customer</h2>
        <p className="mb-3 text-xs text-slate-500">
          Already a customer? Just enter the customer ID and the loan they want — income,
          credit score, delinquency and active-loan profile are pulled from the database
          automatically.
        </p>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Customer ID">
            <input
              className={inputCls}
              placeholder="e.g. 1234"
              value={custId}
              onChange={(e) => setCustId(e.target.value)}
            />
          </Field>
          <Field label="Loan amount">
            <input
              className={inputCls}
              type="number"
              min="1"
              step="100"
              placeholder="e.g. 50000"
              value={custAmount}
              onChange={(e) => setCustAmount(e.target.value)}
            />
          </Field>
          <Field label="Tenure (months)">
            <select
              className={inputCls}
              value={custTenure}
              onChange={(e) => setCustTenure(+e.target.value)}
            >
              {[12, 24, 36, 48, 60, 84, 120, 180].map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </Field>
        </div>
        <button
          onClick={evaluateExisting}
          disabled={custBusy}
          className="mt-3 w-full rounded-lg bg-slate-800 px-4 py-2 text-sm font-semibold text-slate-100 transition hover:bg-slate-700 disabled:opacity-50"
        >
          {custBusy ? 'Evaluating…' : 'Evaluate Loan'}
        </button>
        {custError && (
          <div role="alert" className="mt-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {custError}
          </div>
        )}
      </section>
        ) : (
      <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <h2 className="mb-4 text-base font-semibold">Loan Application</h2>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Full name">
            <input className={inputCls} value={form.name || ''} onChange={(e) => setForm({ name: e.target.value })} placeholder="Applicant name" />
          </Field>
          <Field label="Age" error={fieldErrors.age}>
            <input type="number" className={fieldErrors.age ? invalidInputCls : inputCls} value={Number.isNaN(form.age) ? '' : form.age} onChange={(e) => updateField({ age: e.target.value === '' ? NaN : Number(e.target.value) })} min={18} max={90} step={1} aria-invalid={Boolean(fieldErrors.age)} />
          </Field>
          <Field label="Gender">
            <select className={inputCls} value={form.gender} onChange={(e) => setForm({ gender: e.target.value })}>
              <option>Male</option>
              <option>Female</option>
            </select>
          </Field>
          <Field label="Country">
            <select className={inputCls} value={form.country} onChange={(e) => setForm({ country: e.target.value, state: states?.[e.target.value]?.[0] || '' })}>
              {(countries || []).map((c) => <option key={c}>{c}</option>)}
            </select>
          </Field>
          <Field label="State / Region">
            <select className={inputCls} value={form.state} onChange={(e) => setForm({ state: e.target.value })}>
              {(states?.[form.country] || []).map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="Education">
            <select className={inputCls} value={form.education} onChange={(e) => setForm({ education: e.target.value })}>
              {['Primary', 'Secondary', 'Bachelor', 'Master', 'PhD'].map((x) => <option key={x}>{x}</option>)}
            </select>
          </Field>
          <Field label="Occupation">
            <select className={inputCls} value={form.occupation} onChange={(e) => setForm({ occupation: e.target.value })}>
              {['Engineer', 'Doctor', 'Teacher', 'IT Professional', 'Finance', 'Skilled Labor', 'Civil Servant', 'Self-employed', 'Artist', 'Retired'].map((x) => <option key={x}>{x}</option>)}
            </select>
          </Field>
          <Field label="Employment status">
            <select className={inputCls} value={form.employment_status} onChange={(e) => setForm({ employment_status: e.target.value })}>
              {['Employed', 'Self-employed', 'Retired', 'Unemployed', 'Businessman'].map((x) => <option key={x}>{x}</option>)}
            </select>
          </Field>
          <Field label="Monthly income (USD)" error={fieldErrors.monthly_income}>
            <input type="number" className={fieldErrors.monthly_income ? invalidInputCls : inputCls} value={Number.isNaN(form.monthly_income) ? '' : form.monthly_income} onChange={(e) => updateField({ monthly_income: e.target.value === '' ? NaN : Number(e.target.value) })} min={0.01} max={1000000} step="0.01" aria-invalid={Boolean(fieldErrors.monthly_income)} />
          </Field>
          <Field label="Credit score (300-850)" error={fieldErrors.credit_score}>
            <input type="number" className={fieldErrors.credit_score ? invalidInputCls : inputCls} value={Number.isNaN(form.credit_score) ? '' : form.credit_score} onChange={(e) => updateField({ credit_score: e.target.value === '' ? NaN : Number(e.target.value) })} min={300} max={850} step={1} aria-invalid={Boolean(fieldErrors.credit_score)} />
          </Field>
          <Field label="Active loans" error={fieldErrors.active_loans}>
            <input type="number" className={fieldErrors.active_loans ? invalidInputCls : inputCls} value={Number.isNaN(form.active_loans) ? '' : form.active_loans} onChange={(e) => updateField({ active_loans: e.target.value === '' ? NaN : Number(e.target.value) })} min={0} max={100} step={1} aria-invalid={Boolean(fieldErrors.active_loans)} />
          </Field>
          <Field label="Outstanding balance" error={fieldErrors.total_outstanding}>
            <input type="number" className={fieldErrors.total_outstanding ? invalidInputCls : inputCls} value={Number.isNaN(form.total_outstanding) ? '' : form.total_outstanding} onChange={(e) => updateField({ total_outstanding: e.target.value === '' ? NaN : Number(e.target.value) })} min={0} max={100000000} step="0.01" aria-invalid={Boolean(fieldErrors.total_outstanding)} />
          </Field>
          <Field label="Max overdue days (history)" error={fieldErrors.max_overdue_days}>
            <input type="number" className={fieldErrors.max_overdue_days ? invalidInputCls : inputCls} value={Number.isNaN(form.max_overdue_days) ? '' : form.max_overdue_days} onChange={(e) => updateField({ max_overdue_days: e.target.value === '' ? NaN : Number(e.target.value) })} min={0} max={3650} step={1} aria-invalid={Boolean(fieldErrors.max_overdue_days)} />
          </Field>
          <Field label="Requested amount" error={fieldErrors.requested_amount}>
            <input type="number" className={fieldErrors.requested_amount ? invalidInputCls : inputCls} value={Number.isNaN(form.requested_amount) ? '' : form.requested_amount} onChange={(e) => updateField({ requested_amount: e.target.value === '' ? NaN : Number(e.target.value) })} min={0.01} max={100000000} step={100} aria-invalid={Boolean(fieldErrors.requested_amount)} />
          </Field>
          <Field label="Tenure (months)" error={fieldErrors.requested_tenure_months}>
            <select className={fieldErrors.requested_tenure_months ? invalidInputCls : inputCls} value={form.requested_tenure_months} onChange={(e) => updateField({ requested_tenure_months: +e.target.value })} aria-invalid={Boolean(fieldErrors.requested_tenure_months)}>
              {[12, 24, 36, 48, 60, 84, 120, 180].map((m) => <option key={m}>{m}</option>)}
            </select>
          </Field>
        </div>
        <button
          onClick={evaluate}
          disabled={busy}
          className="mt-4 w-full rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
        >
          {busy ? 'Evaluating…' : 'Evaluate Application'}
        </button>
        {error && (
          <div role="alert" aria-live="polite" className="mt-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2">
            <p className="text-sm font-semibold text-rose-300">Unable to evaluate application</p>
            <p className="mt-1 text-xs leading-5 text-rose-200">{error}</p>
          </div>
        )}
      </section>
        )}

        {/* Applicant profile shown in the left column, once an evaluation has run */}
        <ApplicantProfileCard
          profile={result?.customer_profile}
          applicantId={result?.customer_id}
          applicantName={result?.name}
        />
      </div>

      {/* Result */}
      <section className="space-y-5">
        {!result ? (
          <div className="flex h-full min-h-[200px] items-center justify-center rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-8 text-center text-sm text-slate-500">
            Fill the application and press <b className="text-slate-300">Evaluate</b> to see the decision, recommended amount, and rate.
          </div>
        ) : (
          <>
            <div className={`rounded-xl border p-5 ${DECISION_STYLE[result.decision] || 'border-slate-700 bg-slate-900/50'}`}>
              {result.name && (
                <p className="mb-3 text-xs text-slate-400">
                  {result.customer_id ? `Applicant #${result.customer_id} · ` : 'Applicant · '}
                  <span className="font-medium text-slate-200">{result.name}</span>
                </p>
              )}
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-xs uppercase tracking-wider opacity-70">Decision</p>
                  <p className="text-2xl font-bold capitalize">{result.decision.replace('_', ' ')}</p>
                </div>
                <div className="text-right">
                  <p className="text-xs uppercase tracking-wider opacity-70">Risk class</p>
                  <p className="text-lg font-semibold">{result.risk_class}</p>
                </div>
              </div>
              <div className="mt-4">
                <div className="mb-1 flex justify-between text-xs text-slate-400">
                  <span>Model-estimated default probability</span>
                  <span>{riskPctLabel}%</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-emerald-500 via-amber-400 to-rose-500"
                    style={{ width: `${Math.min(100, riskPct)}%` }}
                  />
                </div>
              </div>
              {result.probability_details?.adjusted_for_affordability && (
                <p className="mt-3 text-xs text-slate-300">
                  Base model PD {((result.probability_details.base_model_probability || 0) * 100).toFixed(1)}%
                  {' · '}estimated payment-to-income {(result.probability_details.payment_to_income_ratio * 100).toFixed(1)}%
                  {' · '}DTI limit {(result.probability_details.dti_limit * 100).toFixed(0)}%
                </p>
              )}
            </div>

            {result.warnings?.length > 0 && (
              <div role="status" aria-live="polite" className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-amber-300">
                  Data coverage warning
                </p>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-100">
                  {result.warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              </div>
            )}

            {result.decision_reasons?.length > 0 && (
              <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-amber-300">
                  Decision guardrails
                </p>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-100">
                  {result.decision_reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            )}

            {result.local_shap?.length > 0 && (
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Top local risk factors
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  Model contributions only; decision guardrails are applied separately.
                </p>
                <div className="mt-3 space-y-2">
                  {result.local_shap.map((factor) => (
                    <div key={factor.feature} className="flex items-center justify-between text-sm">
                      <span className="text-slate-300">{factor.feature.replace(/_/g, ' ')}</span>
                      <span className={factor.impact > 0 ? 'text-rose-300' : 'text-emerald-300'}>
                        {factor.direction} · {factor.impact > 0 ? '+' : ''}
                        {factor.impact.toFixed(4)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="grid grid-cols-2 gap-4">
              <Card label="Recommended amount" value={fmtMoney(result.recommended_amount)} sub={`requested ${fmtMoney(result.requested_amount)}`} />
              <Card label="Recommended rate" value={`${result.recommended_rate}%`} sub="per year" />
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
              <p className="mb-1 font-semibold uppercase tracking-wider text-slate-300">Soft LTV</p>
              <LTVBadge
                ltv={softLTV(
                  result.requested_amount,
                  result.customer_profile?.monthly_income ?? result.monthly_income,
                )}
              />
            </div>

            <AmortizationSchedule
              amount={result.requested_amount}
              annualRate={result.recommended_rate}
              tenureMonths={result.requested_tenure_months}
              earlyDefaultMonth={result.risk_class === 'High' ? 12 : null}
            />

            <RateSensitivityTable
              amount={result.requested_amount}
              tenureMonths={result.requested_tenure_months}
            />

            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 text-xs text-slate-400">
              <p className="mb-1 font-semibold text-slate-300">Macro input ({result.macro_used.country}, as of {result.macro_used.as_of_date})</p>
              <p>
                Policy {result.macro_used.policy_rate}% · CPI {result.macro_used.cpi_yoy}% · Unemployment {result.macro_used.unemployment}% · FX {result.macro_used.fx_index} · {result.macro_used.source}
              </p>
            </div>

            {/* AI chat */}
            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
              <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                AI Analyst <span className="ml-2 rounded bg-slate-800 px-2 py-0.5 text-[10px] normal-case">Inception Labs · mercury-3</span>
              </p>
              <textarea
                className={inputCls + ' mb-2 h-16 resize-none'}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask the analyst about this decision…"
              />
              <button
                onClick={ask}
                disabled={chatBusy}
                className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-100 hover:bg-slate-700 disabled:opacity-50"
              >
                {chatBusy ? 'Thinking…' : 'Ask'}
              </button>
              {chat && (
                <div className="mt-3 whitespace-pre-line rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm text-slate-200">
                  {chat.answer}
                </div>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  )
}

function Card({ label, value, sub }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <p className="text-xs uppercase tracking-wider text-slate-400">{label}</p>
      <p className="mt-1 text-2xl font-bold">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </div>
  )
}

// Applicant profile card — the same data used to make the decision, echoed back.
function ApplicantProfileCard({ profile, applicantId, applicantName }) {
  if (!profile) return null
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
        Applicant profile
        {applicantId ? (
          <span className="ml-2 font-normal normal-case text-slate-500">#{applicantId} · {applicantName}</span>
        ) : null}
      </p>
      <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm md:grid-cols-3">
        {PROFILE_ROWS.map((row) => (
          <div key={row.key}>
            <p className="text-xs text-slate-500">{row.label}</p>
            <p className="text-slate-200">
              {row.render
                ? row.render(profile)
                : profile[row.key] ?? '—'}
            </p>
          </div>
        ))}
      </div>
    </div>
  )
}
function fmtMoney(n) {
  return '$' + Number(n || 0).toLocaleString()
}
function humanize(f) {
  return f.replace(/_/g, ' ')
}
// Small hook: load country/state meta for the form selects
function useFilterMeta() {
  const [meta, setMeta] = useState(null)
  useEffect(() => {
    api.filterMeta().then(setMeta).catch(() => {})
  }, [])
  return {
    countries: meta?.countries,
    states: meta?.states,
    setStatus: () => {},
    setCountry: () => {},
  }
}
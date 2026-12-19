import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useLoanForm } from '../lib/store'
import { useFilters } from '../lib/store'

const DECISION_STYLE = {
  approve: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  manual_review: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  decline: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
}

function Field({ label, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-400">{label}</span>
      {children}
    </label>
  )
}

const inputCls =
  'w-full rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-500'

export default function LoanEvaluation() {
  const { form, setForm, result, error, setResult, setError } = useLoanForm()
  const { countries, states, setStatus, setCountry } = useFilterMeta()
  const [busy, setBusy] = useState(false)

  const [question, setQuestion] = useState(
    'Summarize this decision and suggest a counter-offer.'
  )
  const [chat, setChat] = useState(null)
  const [chatBusy, setChatBusy] = useState(false)

  async function evaluate() {
    setBusy(true)
    try {
      const r = await api.evaluateLoan(form)
      setResult(r)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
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

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
      {/* Form */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <h2 className="mb-4 text-base font-semibold">Loan Application</h2>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Full name">
            <input className={inputCls} value={form.name || ''} onChange={(e) => setForm({ name: e.target.value })} placeholder="Applicant name" />
          </Field>
          <Field label="Age">
            <input type="number" className={inputCls} value={form.age} onChange={(e) => setForm({ age: +e.target.value })} min={18} max={90} />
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
          <Field label="Monthly income (USD)">
            <input type="number" className={inputCls} value={form.monthly_income} onChange={(e) => setForm({ monthly_income: +e.target.value })} />
          </Field>
          <Field label="Credit score (300-850)">
            <input type="number" className={inputCls} value={form.credit_score} onChange={(e) => setForm({ credit_score: +e.target.value })} min={300} max={850} />
          </Field>
          <Field label="Active loans">
            <input type="number" className={inputCls} value={form.active_loans} onChange={(e) => setForm({ active_loans: +e.target.value })} min={0} />
          </Field>
          <Field label="Outstanding balance">
            <input type="number" className={inputCls} value={form.total_outstanding} onChange={(e) => setForm({ total_outstanding: +e.target.value })} min={0} />
          </Field>
          <Field label="Max overdue days (history)">
            <input type="number" className={inputCls} value={form.max_overdue_days} onChange={(e) => setForm({ max_overdue_days: +e.target.value })} min={0} />
          </Field>
          <Field label="Requested amount">
            <input type="number" className={inputCls} value={form.requested_amount} onChange={(e) => setForm({ requested_amount: +e.target.value })} min={0} step={100} />
          </Field>
          <Field label="Tenure (months)">
            <select className={inputCls} value={form.requested_tenure_months} onChange={(e) => setForm({ requested_tenure_months: +e.target.value })}>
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
        {error && <p className="mt-3 text-sm text-rose-400">{error}</p>}
      </section>

      {/* Result */}
      <section className="space-y-5">
        {!result ? (
          <div className="flex h-full min-h-[200px] items-center justify-center rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-8 text-center text-sm text-slate-500">
            Fill the application and press <b className="text-slate-300">Evaluate</b> to see the decision, recommended amount, and rate.
          </div>
        ) : (
          <>
            <div className={`rounded-xl border p-5 ${DECISION_STYLE[result.decision] || 'border-slate-700 bg-slate-900/50'}`}>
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
                  <span>Default probability</span>
                  <span>{riskPct.toFixed(1)}%</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-emerald-500 via-amber-400 to-rose-500"
                    style={{ width: `${Math.min(100, riskPct)}%` }}
                  />
                </div>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <Card label="Recommended amount" value={fmtMoney(result.recommended_amount)} sub={`requested ${fmtMoney(result.requested_amount)}`} />
              <Card label="Recommended rate" value={`${result.recommended_rate}%`} sub="per year" />
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
              <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Top risk drivers</p>
              <div className="flex flex-wrap gap-2">
                {(result.top_factors || []).map((f) => (
                  <span key={f.feature} className="rounded-full border border-slate-700 bg-slate-800 px-3 py-1 text-xs">
                    {humanize(f.feature)} <span className="text-slate-500">· {f.gain}</span>
                  </span>
                ))}
              </div>
            </div>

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

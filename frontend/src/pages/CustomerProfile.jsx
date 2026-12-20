import { useEffect, useState } from 'react'
import { api } from '../lib/api'

const STATUS_STYLE = {
  active: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  overdue: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  paid: 'bg-sky-500/15 text-sky-300 border-sky-500/40',
  defaulted: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
}

function fmtMoney(n) {
  return '$' + Number(n || 0).toLocaleString()
}

export default function CustomerProfile() {
  const [inputId, setInputId] = useState('')
  const [customerId, setCustomerId] = useState('')
  const [selected, setSelected] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  function searchCustomer() {
    const id = inputId.trim()
    if (!id) {
      setError('Enter a customer ID to load their profile.')
      return
    }
    setCustomerId(id)
  }

  // Load the customer's full profile + loan ledger when an ID is set.
  useEffect(() => {
    if (!customerId) {
      setSelected(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    api
      .customerProfile(customerId)
      .then((r) => !cancelled && setSelected(r))
      .catch((e) => !cancelled && setError(e.detail?.detail || e.message))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [customerId])

  const overdueLoans = selected?.loans.filter((loan) => loan.status === 'overdue') || []

  return (
    <div className="space-y-6">
      {/* CX ID search */}
      <section className="sca-panel rounded-xl border p-5">
        <div className="mb-4 flex items-end justify-between gap-4">
          <div>
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-indigo-300">Identity lookup</p>
            <h2 className="text-base font-semibold text-slate-100">Customer search</h2>
          </div>
          <span className="hidden text-xs text-slate-500 sm:inline">Profile and loan ledger</span>
        </div>
        <p className="mb-3 text-xs leading-5 text-slate-400">
          Enter a customer ID to load their full profile, active and past loans, and status.
        </p>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <input
            className="w-full max-w-xs rounded-lg border border-slate-700/80 bg-slate-950/55 px-3 py-2.5 text-sm text-slate-100 outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-500/15"
            placeholder="Customer ID, e.g. 4821"
            value={inputId}
            onChange={(e) => setInputId(e.target.value.replace(/[^0-9]/g, ''))}
            onKeyDown={(e) => e.key === 'Enter' && searchCustomer()}
          />
          <button
            onClick={searchCustomer}
            className="rounded-lg border border-indigo-400/30 bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm shadow-indigo-950/30 transition hover:border-indigo-300/40 hover:bg-indigo-500"
          >
            Search
          </button>
        </div>
        {error && (
          <div role="alert" className="mt-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}
      </section>

      {/* Profile */}
      {selected ? (
        <div className="grid min-w-0 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <div className="min-w-0 space-y-4">
            <div className="sca-panel min-w-0 max-w-full rounded-xl border p-4 sm:p-5">
              <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-500">Customer identity</p>
                  <h3 className="text-lg font-semibold text-slate-100">
                    {selected.profile.name}{' '}
                    <span className="ml-1 text-xs font-normal text-slate-500">#{selected.profile.customer_id}</span>
                  </h3>
                </div>
                <ScoreBadge score={selected.profile.credit_score} />
              </div>
              <dl className="grid grid-cols-1 gap-x-5 gap-y-3 text-sm sm:grid-cols-2">
                <Info label="Age" value={`${selected.profile.age}`} />
                <Info label="Gender" value={selected.profile.gender} />
                <Info label="Country" value={selected.profile.country} />
                <Info label="State / Region" value={selected.profile.state} />
                <Info label="Education" value={selected.profile.education} />
                <Info label="Occupation" value={selected.profile.occupation} />
                <Info label="Employment" value={selected.profile.employment_status} />
                <Info label="Mobile number" value="**********" masked />
                <Info label="Address" value="*********" masked />
                <Info
                  label="Historical max overdue days"
                  value={String(selected.profile.max_overdue_days)}
                />
                <Info label="Monthly income" value={fmtMoney(selected.profile.monthly_income)} />
                <Info
                  label="Outstanding balance"
                  value={fmtMoney(selected.profile.total_outstanding)}
                />
              </dl>
            </div>

            {selected.summary && (
              <div className="sca-panel min-w-0 max-w-full rounded-xl border p-4 sm:p-5">
                <h3 className="mb-4 text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-400">Loan book summary</h3>
                <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
                  <SummaryCard
                    label="Total loans"
                    value={String(selected.summary.total_loans)}
                    sub={`${Object.entries(selected.summary.status_counts || {})
                      .map(([k, v]) => `${v} ${k}`)
                      .join(' · ') || 'no loans'}`}
                  />
                  <SummaryCard
                    label="Active monthly EMI"
                    value={fmtMoney(selected.summary.active_monthly_emi)}
                    sub={`${selected.summary.current_loans} current loan(s)`}
                  />
                  <SummaryCard
                    label="Total disbursed"
                    value={fmtMoney(selected.summary.total_disbursed)}
                    sub="lifetime"
                  />
                  <SummaryCard
                    label="Outstanding exposure"
                    value={fmtMoney(selected.summary.exposure_outstanding)}
                    sub={selected.summary.defaulted_loans
                      ? `${selected.summary.defaulted_loans} defaulted loan(s)`
                      : 'no defaults'}
                  />
                </div>
              </div>
            )}
          </div>

          <div className="min-w-0 space-y-4">
            <h3 className="text-sm font-semibold text-slate-200">
              Loan history{' '}
              <span className="ml-1 text-xs font-normal text-slate-500">
                ({selected.loans.length} loan(s), newest first)
              </span>
            </h3>
            {selected.profile.max_overdue_days >= 30 && (
              <div
                role="note"
                className={
                  'rounded-xl border p-4 ' +
                  (selected.profile.max_overdue_days >= 90
                    ? 'border-rose-500/40 bg-rose-500/10'
                    : 'border-amber-500/40 bg-amber-500/10')
                }
              >
                <p className="text-sm font-semibold text-slate-100">
                  Historical delinquency used in loan evaluation
                </p>
                <p className="mt-1 text-xs leading-5 text-slate-300">
                  Customer-level maximum overdue history: {selected.profile.max_overdue_days} days.
                  The evaluator may require manual review at 30+ days and decline at 90+ days.
                  The source does not link this historical maximum to a specific loan, so it
                  cannot identify which loan caused it.
                </p>
                <p className="mt-1 text-xs text-slate-300">
                  {overdueLoans.length > 0
                    ? `Currently overdue loan(s): ${overdueLoans
                        .map((loan) => `#${loan.loan_id}`)
                        .join(', ')}.`
                    : 'None of the loans listed below is currently marked overdue.'}
                </p>
              </div>
            )}
            {selected.loans.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-8 text-center text-sm text-slate-500">
                No loans on record for this customer yet.
              </div>
            ) : (
              <div className="sca-table-wrap overflow-x-auto rounded-xl border">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="bg-slate-900 text-xs uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="px-3 py-2">Loan</th>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2">Amount</th>
                      <th className="px-3 py-2">Rate</th>
                      <th className="px-3 py-2">Tenure</th>
                      <th className="px-3 py-2">Disbursed</th>
                      <th className="px-3 py-2">Monthly pmt</th>
                      <th className="px-3 py-2">Outstanding</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70 bg-slate-950/40">
                    {selected.loans.map((l) => (
                      <tr key={l.loan_id}>
                        <td className="px-3 py-2 text-slate-300">#{l.loan_id}</td>
                        <td className="px-3 py-2">
                          <span
                            className={
                              'rounded-full border px-2 py-0.5 text-xs capitalize ' +
                              (STATUS_STYLE[l.status] ||
                                'border-slate-700 bg-slate-800 text-slate-300')
                            }
                          >
                            {l.status}
                          </span>
                        </td>
                        <td className="px-3 py-2">{fmtMoney(l.amount)}</td>
                        <td className="px-3 py-2">{l.interest_rate}%</td>
                        <td className="px-3 py-2">{l.tenure_months}m</td>
                        <td className="px-3 py-2 text-slate-400">{l.disbursed_date}</td>
                        <td className="px-3 py-2">{fmtMoney(l.monthly_payment)}</td>
                        <td className="px-3 py-2 text-slate-400">
                          {fmtMoney(l.outstanding_balance)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      ) : (
        !loading && (
          <div className="flex h-40 items-center justify-center rounded-xl border border-dashed border-slate-800 bg-slate-900/30 text-center text-sm text-slate-500">
            Select a customer above to view their profile and loan history.
          </div>
        )
      )}
      {loading && (
        <div className="flex h-40 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/30 text-sm text-slate-400">
          Loading customer…
        </div>
      )}
    </div>
  )
}

function Info({ label, value, masked = false }) {
  return (
    <div>
      <dt className="text-xs text-slate-500">{label}</dt>
      {masked ? (
        <dd className="sca-privacy-mask mt-0.5 text-sm" aria-label={`${label}: masked`}>{value}</dd>
      ) : (
        <dd className="mt-0.5 text-slate-200">{value}</dd>
      )}
    </div>
  )
}

function SummaryCard({ label, value, sub }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-3">
      <p className="text-xs uppercase tracking-wider text-slate-500">{label}</p>
      <p className="mt-1 text-lg font-bold text-slate-100">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </div>
  )
}

function ScoreBadge({ score }) {
  const cls =
    score >= 700
      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
      : score >= 550
        ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
        : 'bg-rose-500/15 text-rose-300 border-rose-500/40'
  return (
    <span className={`rounded-full border px-3 py-1 text-xs font-semibold ${cls}`}>
      {score} credit score
    </span>
  )
}

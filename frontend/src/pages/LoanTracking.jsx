import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'

const DPD_LABELS = {
  standard: 'Standard',
  sma_0: 'SMA-0',
  sma_1: 'SMA-1',
  sma_2: 'SMA-2',
  npa: 'NPA',
}
const DPD_COLORS = {
  standard: 'text-emerald-300',
  sma_0: 'text-sky-300',
  sma_1: 'text-amber-300',
  sma_2: 'text-orange-300',
  npa: 'text-rose-300',
}
const control =
  'rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-500'

export default function LoanTracking() {
  const [summary, setSummary] = useState(null)
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [classification, setClassification] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [selectedId, setSelectedId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [payment, setPayment] = useState({ amount: '', paid_at: new Date().toISOString().slice(0, 10), reference: '' })
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const reload = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const filters = { classification, search, page, page_size: 25 }
      const [nextSummary, nextLoans] = await Promise.all([
        api.trackingSummary(),
        api.trackedLoans(filters),
      ])
      setSummary(nextSummary)
      setItems(nextLoans.items)
      setTotal(nextLoans.total)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [classification, search, page])

  useEffect(() => {
    reload()
  }, [reload])

  async function openLoan(loanId) {
    setSelectedId(loanId)
    setDetail(null)
    setError('')
    try {
      const next = await api.trackingDetail(loanId)
      setDetail(next)
      const due = items.find((item) => item.loan_id === loanId)?.overdue_amount || 0
      setPayment((current) => ({ ...current, amount: due > 0 ? String(due) : '' }))
    } catch (e) {
      setError(e.message)
    }
  }

  async function submitPayment(event) {
    event.preventDefault()
    if (!selectedId) return
    setSaving(true)
    setError('')
    try {
      const updated = await api.recordLoanPayment(selectedId, {
        amount: Number(payment.amount),
        paid_at: payment.paid_at,
        reference: payment.reference || null,
      })
      setDetail(updated)
      await reload()
      const updatedLoan = await api.trackingDetail(selectedId)
      setDetail(updatedLoan)
      setPayment((current) => ({ ...current, amount: '' }))
    } catch (e) {
      setError(e.message)
    } finally {
      setSaving(false)
    }
  }

  const pages = Math.max(1, Math.ceil(total / 25))
  const todayIso = new Date().toISOString().slice(0, 10)
  const nextDue = detail ? nextUpcomingDue(detail, todayIso) : null
  const pastDueCount = detail
    ? detail.installments.filter((i) => installmentState(i, todayIso) === 'past_due').length
    : 0

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">Loan Tracking</h2>
          <p className="mt-1 text-sm text-slate-400">
            Monitor installments, days past due, asset classification, and recorded payments.
          </p>
        </div>
        <p className="text-xs text-slate-500">As of {summary?.as_of_date || '—'}</p>
      </header>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Metric label="Loans tracked" value={summary?.loans_tracked?.toLocaleString() ?? '—'} />
        <Metric label="NPA accounts" value={summary?.npa_count?.toLocaleString() ?? '—'} tone="text-rose-300" />
        <Metric label="NPA outstanding" value={money(summary?.npa_balance)} tone="text-rose-300" />
        <Metric label="Overdue installments" value={money(summary?.overdue_balance)} tone="text-amber-300" />
      </div>

      <section className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[740px] text-left text-sm">
            <thead className="bg-slate-800/70 text-xs uppercase text-slate-400">
              <tr>
                <th className="px-4 py-3">DPD</th>
                <th className="px-4 py-3">Classification</th>
                <th className="px-4 py-3">Loans</th>
                <th className="px-4 py-3">Outstanding</th>
                <th className="px-4 py-3">Overdue</th>
                <th className="px-4 py-3">What it means</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {(summary?.buckets || []).map((bucket) => (
                <tr key={bucket.code}>
                  <td className="px-4 py-3 text-slate-300">
                    {bucket.max_dpd == null ? 'More than 90' : bucket.min_dpd === bucket.max_dpd ? bucket.min_dpd : `${bucket.min_dpd}–${bucket.max_dpd}`}
                  </td>
                  <td className={`px-4 py-3 font-semibold ${DPD_COLORS[bucket.code]}`}>{bucket.label}</td>
                  <td className="px-4 py-3">{bucket.loan_count.toLocaleString()}</td>
                  <td className="px-4 py-3">{money(bucket.outstanding_balance)}</td>
                  <td className="px-4 py-3">{money(bucket.overdue_amount)}</td>
                  <td className="px-4 py-3 text-slate-400">{bucket.meaning}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="border-t border-slate-800 px-4 py-3 text-xs leading-5 text-slate-500">
          {summary?.classification_note} This demo ladder is jurisdiction-dependent; confirm local policy before real lending use.
        </p>
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900/50">
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-800 p-4">
          <h3 className="mr-auto text-sm font-semibold">Live accounts</h3>
          <input
            className={control}
            aria-label="Search loans"
            placeholder="Search loan, customer ID, or name"
            value={search}
            onChange={(event) => { setSearch(event.target.value); setPage(1) }}
          />
          <select
            className={control}
            aria-label="Filter by classification"
            value={classification}
            onChange={(event) => { setClassification(event.target.value); setPage(1) }}
          >
            <option value="">All classifications</option>
            {Object.entries(DPD_LABELS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
          </select>
        </div>
        {error && <p role="alert" className="m-4 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">{error}</p>}
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Loan</th>
                <th className="px-4 py-3">Customer</th>
                <th className="px-4 py-3">DPD / class</th>
                <th className="px-4 py-3">Oldest unpaid due</th>
                <th className="px-4 py-3">Overdue amount</th>
                <th className="px-4 py-3">Outstanding</th>
                <th className="px-4 py-3"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {items.map((loan) => (
                <tr key={loan.loan_id} className={selectedId === loan.loan_id ? 'bg-indigo-500/5' : ''}>
                  <td className="px-4 py-3 font-medium">#{loan.loan_id}</td>
                  <td className="px-4 py-3">
                    <span>{loan.name}</span>
                    <span className="block text-xs text-slate-500">{loan.country} · {loan.state}</span>
                  </td>
                  <td className={`px-4 py-3 ${DPD_COLORS[loan.asset_class_code]}`}>
                    {loan.days_past_due} days · {loan.asset_classification}
                    {loan.npa_stage && <span className="block text-xs">{loan.npa_stage}</span>}
                  </td>
                  <td className="px-4 py-3 text-slate-400">{loan.oldest_unpaid_due_date || '—'}</td>
                  <td className="px-4 py-3">{money(loan.overdue_amount)}</td>
                  <td className="px-4 py-3">{money(loan.outstanding_balance)}</td>
                  <td className="px-4 py-3">
                    <button className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium hover:bg-indigo-500" onClick={() => openLoan(loan.loan_id)}>
                      Track
                    </button>
                  </td>
                </tr>
              ))}
              {!items.length && (
                <tr><td colSpan="7" className="px-4 py-8 text-center text-slate-500">{loading ? 'Loading loans…' : 'No accounts match these filters.'}</td></tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="flex items-center justify-between border-t border-slate-800 px-4 py-3 text-xs text-slate-400">
          <span>{total.toLocaleString()} accounts</span>
          <div className="flex items-center gap-2">
            <button className={control} disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>Previous</button>
            <span>Page {page} of {pages}</span>
            <button className={control} disabled={page >= pages} onClick={() => setPage((p) => Math.min(pages, p + 1))}>Next</button>
          </div>
        </div>
      </section>

      {selectedId && (
        <section className="rounded-xl border border-indigo-500/30 bg-slate-900/70 p-4">
          {!detail ? <p className="text-sm text-slate-400">Loading loan details…</p> : (
            <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
              <div>
                <div className="mb-3 flex items-start justify-between gap-3">
                  <div>
                    <h3 className="font-semibold">Loan #{detail.loan.loan_id} · {detail.loan.name}</h3>
                    <p className="mt-1 text-sm text-slate-400">
                      {detail.days_past_due} days past due · <span className={DPD_COLORS[detail.asset_classification.code]}>{detail.asset_classification.label}</span>
                    </p>
                  </div>
                  <button className="text-xs text-slate-400 hover:text-white" onClick={() => { setSelectedId(null); setDetail(null) }}>Close</button>
                </div>
                <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
                  <Fact
                    label="Original loan"
                    value={money(detail.loan.amount)}
                    sub={`${detail.loan.interest_rate}% · ${detail.loan.tenure_months} mo`}
                  />
                  <Fact label="Monthly payment (EMI)" value={money(detail.loan.monthly_payment)} />
                  <Fact
                    label="Outstanding balance"
                    value={money(detail.loan.outstanding_balance)}
                    tone={detail.loan.outstanding_balance > 0 ? 'text-amber-300' : 'text-emerald-300'}
                  />
                  <Fact
                    label="Amount past due"
                    value={money(detail.amount_due_now)}
                    tone={detail.amount_due_now > 0 ? 'text-rose-300' : 'text-emerald-300'}
                  />
                </div>
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
                  <p>
                    Payment schedule{' '}
                    <span className="text-slate-600">
                      ({detail.installments.length} of {detail.loan.tenure_months} installments)
                    </span>
                  </p>
                  <p>
                    <span className="text-rose-300">{pastDueCount} past due</span>
                    {nextDue && <span className="ml-3">next due {nextDue}</span>}
                  </p>
                </div>
                <div className="max-h-80 overflow-auto rounded-lg border border-slate-800">
                  <table className="w-full text-left text-xs">
                    <thead className="sticky top-0 bg-slate-800 text-slate-400">
                      <tr><th className="px-3 py-2">Installment</th><th className="px-3 py-2">Due date</th><th className="px-3 py-2">Due</th><th className="px-3 py-2">Paid</th><th className="px-3 py-2">Remaining</th><th className="px-3 py-2">Status</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800">
                      {detail.installments.map((installment) => {
                        const state = installmentState(installment, todayIso)
                        const badge = INSTALLMENT_BADGE[state]
                        return (
                          <tr key={installment.installment_number}>
                            <td className="px-3 py-2">{installment.installment_number}</td>
                            <td className="px-3 py-2">{installment.due_date}</td>
                            <td className="px-3 py-2">{money(installment.amount_due)}</td>
                            <td className="px-3 py-2">{money(installment.amount_paid)}</td>
                            <td className="px-3 py-2">{money(installment.remaining)}</td>
                            <td className="px-3 py-2">
                              <span className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${badge.cls}`}>
                                {badge.label}
                              </span>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
              <div className="space-y-4">
                <form onSubmit={submitPayment} className="space-y-3 rounded-lg border border-slate-800 p-3">
                  <h4 className="text-sm font-semibold">Record a payment</h4>
                  {detail.amount_due_now > 0 && (
                    <p className="text-xs text-slate-400">
                      {money(detail.amount_due_now)} currently past due (installments due on or before today that are still owing).
                    </p>
                  )}
                  <label className="block text-xs text-slate-400">
                    Payment amount (applies to the oldest past-due installments first)
                    <input className={`${control} mt-1 w-full`} type="number" min="0.01" step="0.01" max={items.find((loan) => loan.loan_id === selectedId)?.overdue_amount} required value={payment.amount} onChange={(event) => setPayment({ ...payment, amount: event.target.value })} />
                  </label>
                  <label className="block text-xs text-slate-400">
                    Payment date
                    <input className={`${control} mt-1 w-full`} type="date" max={new Date().toISOString().slice(0, 10)} required value={payment.paid_at} onChange={(event) => setPayment({ ...payment, paid_at: event.target.value })} />
                  </label>
                  <label className="block text-xs text-slate-400">
                    Reference (optional)
                    <input className={`${control} mt-1 w-full`} maxLength={120} value={payment.reference} onChange={(event) => setPayment({ ...payment, reference: event.target.value })} placeholder="Receipt / transaction ID" />
                  </label>
                  <button className="w-full rounded-lg bg-emerald-700 px-3 py-2 text-sm font-semibold hover:bg-emerald-600 disabled:opacity-50" disabled={saving || !(detail.amount_due_now > 0)}>
                    {saving ? 'Saving payment…' : 'Apply payment'}
                  </button>
                  {!detail.amount_due_now && <p className="text-xs text-slate-500">No installments are currently due on this account.</p>}
                </form>
                <div className="rounded-lg border border-slate-800 p-3">
                  <h4 className="mb-2 text-sm font-semibold">Recent payments</h4>
                  {detail.payments.length ? detail.payments.map((p, index) => (
                    <div key={`${p.paid_at}-${index}`} className="flex justify-between border-t border-slate-800 py-2 text-xs">
                      <span className="text-slate-400">{String(p.paid_at).slice(0, 10)} · {p.reference || 'No reference'}</span>
                      <span>{money(p.amount)}</span>
                    </div>
                  )) : <p className="text-xs text-slate-500">No payments recorded yet.</p>}
                </div>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  )
}

function Metric({ label, value, tone = 'text-slate-100' }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <p className="text-xs uppercase tracking-wide text-slate-400">{label}</p>
      <p className={`mt-1 text-xl font-bold ${tone}`}>{value ?? '—'}</p>
    </div>
  )
}

function money(value) {
  if (value == null || value === '') return '—'
  return '$' + Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })
}

// Derive a financially-meaningful status per installment from its payment
// state and due date, instead of showing the raw stored "scheduled" flag
// (which is wrong for installments that are already past due).
const INSTALLMENT_BADGE = {
  paid: { label: 'Paid', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40' },
  past_due: { label: 'Past due', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/40' },
  upcoming: { label: 'Upcoming', cls: 'bg-slate-500/15 text-slate-300 border-slate-500/40' },
}

function installmentState(inst, todayIso) {
  if (inst.amount_due - inst.amount_paid <= 0.005) return 'paid'
  return inst.due_date < todayIso ? 'past_due' : 'upcoming'
}

// Next installments still owing from today onward (earliest first).
function nextUpcomingDue(detail, todayIso) {
  return (
    detail.installments
      .filter((i) => i.remaining > 0.005 && i.due_date >= todayIso)
      .map((i) => i.due_date)
      .sort()[0] || null
  )
}

function Fact({ label, value, tone = 'text-slate-100', sub }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-3">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className={`mt-1 text-lg font-semibold ${tone}`}>{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </div>
  )
}

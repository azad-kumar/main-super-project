import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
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

const DEFAULT_FILTERS = {
  search: '',
  classification: '',
  status: '',
  country: '',
  state: '',
  risk_class: '',
  age_min: null,
  age_max: null,
  credit_score_min: null,
  credit_score_max: null,
  overdue_days_min: null,
  overdue_days_max: null,
  loan_amount_min: null,
  loan_amount_max: null,
  days_past_due_min: null,
  days_past_due_max: null,
  overdue_amount_min: null,
  overdue_amount_max: null,
  outstanding_min: null,
  outstanding_max: null,
  from_date: '',
  to_date: '',
  due_date_from: '',
  due_date_to: '',
}

export default function LoanTracking() {
  const [summary, setSummary] = useState(null)
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [filters, setFilters] = useState(DEFAULT_FILTERS)
  const [searchDraft, setSearchDraft] = useState('')
  const [meta, setMeta] = useState(null)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)
  const [sortBy, setSortBy] = useState('days_past_due')
  const [sortOrder, setSortOrder] = useState('desc')
  const [selectedId, setSelectedId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [payment, setPayment] = useState({ amount: '', paid_at: new Date().toISOString().slice(0, 10), reference: '' })
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const requestSequence = useRef(0)

  const requestFilters = useMemo(
    () => ({ ...filters, page, page_size: pageSize, sort_by: sortBy, sort_order: sortOrder }),
    [filters, page, pageSize, sortBy, sortOrder]
  )

  const updateFilters = useCallback((patch) => {
    setFilters((current) => {
      if (Object.entries(patch).every(([key, value]) => current[key] === value)) return current
      return { ...current, ...patch }
    })
    setPage(1)
  }, [])

  useEffect(() => {
    api.filterMeta().then(setMeta).catch((e) => setError(e.message))
  }, [])

  useEffect(() => {
    const timer = setTimeout(() => updateFilters({ search: searchDraft.trim() }), 250)
    return () => clearTimeout(timer)
  }, [searchDraft, updateFilters])

  const reload = useCallback(async () => {
    const sequence = ++requestSequence.current
    setLoading(true)
    setError('')
    try {
      const nextLoans = await api.trackedLoans(requestFilters)
      if (sequence !== requestSequence.current) return
      setSummary(nextLoans.summary)
      setItems(nextLoans.items)
      setTotal(nextLoans.total)
    } catch (e) {
      if (sequence === requestSequence.current) setError(e.message)
    } finally {
      if (sequence === requestSequence.current) setLoading(false)
    }
  }, [filters, requestFilters])

  useEffect(() => {
    reload()
    return () => { requestSequence.current += 1 }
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

  const pages = Math.max(1, Math.ceil(total / pageSize))
  const activeFilters = Object.values(filters).filter((value) => value !== '' && value != null).length
  const clearFilters = () => {
    setFilters(DEFAULT_FILTERS)
    setSearchDraft('')
    setPage(1)
  }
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
            value={searchDraft}
            onChange={(event) => setSearchDraft(event.target.value)}
          />
          <select
            className={control}
            aria-label="Filter by current loan status"
            value={filters.status}
            onChange={(event) => updateFilters({ status: event.target.value })}
          >
            <option value="">All live statuses</option>
            <option value="active">Active</option>
            <option value="overdue">Currently overdue</option>
          </select>
          <select
            className={control}
            aria-label="Filter by classification"
            value={filters.classification}
            onChange={(event) => updateFilters({ classification: event.target.value })}
          >
            <option value="">All classifications</option>
            {Object.entries(DPD_LABELS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
          </select>
          <select
            className={control}
            aria-label="Filter by country"
            value={filters.country}
            onChange={(event) => updateFilters({ country: event.target.value, state: '' })}
          >
            <option value="">All countries</option>
            {(meta?.countries || []).map((country) => <option key={country}>{country}</option>)}
          </select>
          <select
            className={control}
            aria-label="Filter by state or region"
            value={filters.state}
            disabled={!filters.country}
            onChange={(event) => updateFilters({ state: event.target.value })}
          >
            <option value="">All states</option>
            {(meta?.states?.[filters.country] || []).map((state) => <option key={state}>{state}</option>)}
          </select>
          <button
            className={control}
            aria-expanded={advancedOpen}
            onClick={() => setAdvancedOpen((open) => !open)}
          >
            {advancedOpen ? 'Hide advanced' : 'Advanced'}
          </button>
          {activeFilters > 0 && (
            <button className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800" onClick={clearFilters}>
              Clear all ({activeFilters})
            </button>
          )}
        </div>
        {advancedOpen && (
          <div className="grid gap-3 border-b border-slate-800 p-4 sm:grid-cols-2 xl:grid-cols-4">
            <RangeFilter label="Customer age" min={filters.age_min} max={filters.age_max}
              onMin={(value) => updateFilters({ age_min: value })} onMax={(value) => updateFilters({ age_max: value })}
              minBound={18} maxBound={100} />
            <RangeFilter label="Credit score" min={filters.credit_score_min} max={filters.credit_score_max}
              onMin={(value) => updateFilters({ credit_score_min: value })} onMax={(value) => updateFilters({ credit_score_max: value })}
              minBound={300} maxBound={850} />
            <RangeFilter label="Historical overdue days" min={filters.overdue_days_min} max={filters.overdue_days_max}
              onMin={(value) => updateFilters({ overdue_days_min: value })} onMax={(value) => updateFilters({ overdue_days_max: value })}
              minBound={0} maxBound={3650} />
            <RangeFilter label="Days past due (current)" min={filters.days_past_due_min} max={filters.days_past_due_max}
              onMin={(value) => updateFilters({ days_past_due_min: value })} onMax={(value) => updateFilters({ days_past_due_max: value })}
              minBound={0} maxBound={3650} />
            <RangeFilter label="Original loan amount ($)" min={filters.loan_amount_min} max={filters.loan_amount_max}
              onMin={(value) => updateFilters({ loan_amount_min: value })} onMax={(value) => updateFilters({ loan_amount_max: value })}
              minBound={0} maxBound={100000000} step={100} />
            <RangeFilter label="Overdue amount ($)" min={filters.overdue_amount_min} max={filters.overdue_amount_max}
              onMin={(value) => updateFilters({ overdue_amount_min: value })} onMax={(value) => updateFilters({ overdue_amount_max: value })}
              minBound={0} maxBound={100000000} step={100} />
            <RangeFilter label="Outstanding balance ($)" min={filters.outstanding_min} max={filters.outstanding_max}
              onMin={(value) => updateFilters({ outstanding_min: value })} onMax={(value) => updateFilters({ outstanding_max: value })}
              minBound={0} maxBound={100000000} step={100} />
            <DateRangeFilter label="Disbursement date" from={filters.from_date} to={filters.to_date}
              onFrom={(value) => updateFilters({ from_date: value })} onTo={(value) => updateFilters({ to_date: value })} />
            <DateRangeFilter label="Payment due date" from={filters.due_date_from} to={filters.due_date_to}
              onFrom={(value) => updateFilters({ due_date_from: value })} onTo={(value) => updateFilters({ due_date_to: value })} />
            <label className="block text-xs text-slate-400">
              Customer risk class
              <select className={`${control} mt-1 w-full`} value={filters.risk_class}
                onChange={(event) => updateFilters({ risk_class: event.target.value })}>
                <option value="">All risk classes</option>
                <option value="Low">Low</option>
                <option value="Medium">Medium</option>
                <option value="High">High</option>
              </select>
            </label>
            <label className="block text-xs text-slate-400">
              Sort by
              <select className={`${control} mt-1 w-full`} value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
                <option value="days_past_due">Days past due</option>
                <option value="overdue_amount">Overdue amount</option>
                <option value="outstanding_balance">Outstanding balance</option>
                <option value="due_date">Due date</option>
                <option value="amount">Original loan amount</option>
                <option value="customer">Customer name</option>
                <option value="loan_id">Loan ID</option>
              </select>
            </label>
            <label className="block text-xs text-slate-400">
              Sort direction
              <select className={`${control} mt-1 w-full`} value={sortOrder} onChange={(event) => setSortOrder(event.target.value)}>
                <option value="desc">Highest / latest first</option>
                <option value="asc">Lowest / earliest first</option>
              </select>
            </label>
          </div>
        )}
        {error && <p role="alert" className="m-4 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">{error}</p>}
        <div className="flex items-center justify-between px-4 pt-3 text-xs text-slate-500">
          <span>{total.toLocaleString()} matching accounts{loading ? ' · updating…' : ''}</span>
          <label className="flex items-center gap-2">
            Rows
            <select className={control} value={pageSize} onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1) }}>
              {[25, 50, 100].map((size) => <option key={size} value={size}>{size}</option>)}
            </select>
          </label>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1080px] text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Loan</th>
                <th className="px-4 py-3">Customer</th>
                <th className="px-4 py-3">Credit score</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">DPD / class</th>
                <th className="px-4 py-3">Due date</th>
                <th className="px-4 py-3">Original amount</th>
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
                  <td className="px-4 py-3">{loan.credit_score ?? '—'}</td>
                  <td className="px-4 py-3 capitalize">{loan.status}</td>
                  <td className={`px-4 py-3 ${DPD_COLORS[loan.asset_class_code]}`}>
                    {loan.days_past_due} days · {loan.asset_classification}
                    {loan.npa_stage && <span className="block text-xs">{loan.npa_stage}</span>}
                  </td>
                  <td className="px-4 py-3 text-slate-400">{loan.oldest_unpaid_due_date || loan.next_due_date || '—'}</td>
                  <td className="px-4 py-3">{money(loan.amount)}</td>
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
                <tr><td colSpan="10" className="px-4 py-8 text-center text-slate-500">{loading ? 'Loading loans…' : 'No accounts match these filters.'}</td></tr>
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

function RangeFilter({
  label,
  min,
  max,
  onMin,
  onMax,
  minBound = 0,
  maxBound,
  step = 1,
}) {
  const parse = (value) => value === '' ? null : Number(value)
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1 text-xs text-slate-400">{label}</legend>
      <div className="grid grid-cols-2 gap-2">
        <input aria-label={`${label} minimum`} type="number" className={`${control} min-w-0`}
          placeholder="Min" min={minBound} max={maxBound} step={step} value={min ?? ''}
          onChange={(event) => onMin(parse(event.target.value))} />
        <input aria-label={`${label} maximum`} type="number" className={`${control} min-w-0`}
          placeholder="Max" min={minBound} max={maxBound} step={step} value={max ?? ''}
          onChange={(event) => onMax(parse(event.target.value))} />
      </div>
    </fieldset>
  )
}

function DateRangeFilter({ label, from, to, onFrom, onTo }) {
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1 text-xs text-slate-400">{label}</legend>
      <div className="grid grid-cols-2 gap-2">
        <input aria-label={`${label} from`} type="date" className={`${control} min-w-0`}
          value={from || ''} onChange={(event) => onFrom(event.target.value)} />
        <input aria-label={`${label} to`} type="date" className={`${control} min-w-0`}
          value={to || ''} onChange={(event) => onTo(event.target.value)} />
      </div>
    </fieldset>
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

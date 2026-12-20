import { useEffect, useMemo, useState } from 'react'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Line, LineChart,
  Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { api } from '../lib/api'
import { useFilters } from '../lib/store'

const selectCls =
  'rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-500'

const RISK_COLORS = { High: '#f43f5e', Medium: '#f59e0b', Low: '#10b981' }

export default function Dashboard() {
  const f = useFilters()
  const [meta, setMeta] = useState(null)
  const [kpis, setKpis] = useState(null)
  const [series, setSeries] = useState(null)
  const [assetSummary, setAssetSummary] = useState(null)
  const [loading, setLoading] = useState(false)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [error, setError] = useState('')

  const filterValues = useMemo(
    () => Object.fromEntries(
      Object.entries(f).filter(([key, value]) =>
        !['set', 'reset'].includes(key) && value !== '' && value != null
      )
    ),
    [f]
  )
  const activeFilters = Object.keys(filterValues).length

  useEffect(() => {
    api.filterMeta().then(setMeta).catch((e) => setError(e.message))
  }, [])

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError('')
    Promise.all([
      api.kpis(filterValues),
      api.series(filterValues),
      api.trackingSummary(filterValues),
    ])
      .then(([k, s, assets]) => {
        if (!alive) return
        setKpis(k)
        setSeries(s)
        setAssetSummary(assets)
      })
      .catch((e) => alive && setError(e.message))
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [filterValues])

  return (
    <div className="space-y-5">
      {/* Filter bar */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <FilterLabel>Filters</FilterLabel>
          <select className={selectCls} value={f.country} onChange={(e) => f.set({ country: e.target.value })}>
            <option value="">All countries</option>
            {(meta?.countries || []).map((c) => <option key={c}>{c}</option>)}
          </select>
          <select className={selectCls} value={f.state} disabled={!f.country}
            onChange={(e) => f.set({ state: e.target.value })}>
            <option value="">All states</option>
            {(meta?.states?.[f.country] || []).map((s) => <option key={s}>{s}</option>)}
          </select>
          <select className={selectCls} value={f.risk_class} onChange={(e) => f.set({ risk_class: e.target.value })}>
            <option value="">All risk</option>
            {(meta?.risk_classes || ['Low', 'Medium', 'High']).map((r) => <option key={r}>{r}</option>)}
          </select>
          <select className={selectCls} value={f.status} onChange={(e) => f.set({ status: e.target.value })}>
            <option value="">All statuses</option>
            {(meta?.statuses || []).map((s) => <option key={s}>{s}</option>)}
          </select>
          <button
            onClick={() => setAdvancedOpen((open) => !open)}
            className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
            aria-expanded={advancedOpen}
          >
            {advancedOpen ? 'Hide advanced' : 'Advanced filters'}
          </button>
          {activeFilters > 0 && (
            <button onClick={f.reset} className="ml-auto rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800">
              Clear all ({activeFilters})
            </button>
          )}
        </div>
        {advancedOpen && (
          <div className="mt-4 grid gap-3 border-t border-slate-800 pt-4 sm:grid-cols-2 xl:grid-cols-4">
            <DateRange
              label="Disbursement date"
              from={f.from_date}
              to={f.to_date}
              onChange={(patch) => f.set(patch)}
            />
            <NumberRange label="Customer age" min={f.age_min} max={f.age_max}
              onMin={(value) => f.set({ age_min: value })} onMax={(value) => f.set({ age_max: value })}
              minBound={18} maxBound={100} />
            <NumberRange label="Credit score" min={f.credit_score_min} max={f.credit_score_max}
              onMin={(value) => f.set({ credit_score_min: value })} onMax={(value) => f.set({ credit_score_max: value })}
              minBound={300} maxBound={850} />
            <NumberRange label="Historical overdue days" min={f.overdue_days_min} max={f.overdue_days_max}
              onMin={(value) => f.set({ overdue_days_min: value })} onMax={(value) => f.set({ overdue_days_max: value })}
              minBound={0} maxBound={3650} />
            <NumberRange label="Original loan amount ($)" min={f.loan_amount_min} max={f.loan_amount_max}
              onMin={(value) => f.set({ loan_amount_min: value })} onMax={(value) => f.set({ loan_amount_max: value })}
              minBound={0} maxBound={100000000} step={100} />
          </div>
        )}
      </div>

      {error && <p role="alert" className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">{error}</p>}

      {/* KPI tiles */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Tile label="Active balance" value={kpis ? fmtMoney(kpis.active_balance) : '—'} sub={`${kpis?.live_loans?.toLocaleString() ?? '…'} live loans`} />
        <Tile label="NPL ratio" value={kpis ? `${kpis.npl_ratio_pct}%` : '—'} sub="overdue + defaulted" tone={kpis && kpis.npl_ratio_pct > 10 ? 'bad' : 'good'} />
        <Tile label="Approval rate" value={kpis ? `${kpis.approval_rate_pct}%` : '—'} sub={`${kpis?.customers_in_scope?.toLocaleString() ?? '…'} customers in scope`} />
        <Tile label="Loans at risk" value={kpis ? fmtMoney(kpis.loans_at_risk_balance) : '—'} sub="Med/High risk, live" tone="warn" />
      </div>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Tile label="Avg portfolio rate" value={kpis ? `${kpis.avg_portfolio_rate}%` : '—'} sub="across live loans" />
        <Tile label="Historical default rate" value={kpis ? `${kpis.default_rate_pct}%` : '—'} sub="all non-cancelled loans" />
        <Tile label="Avg overdue days" value={kpis ? kpis.avg_overdue_days : '—'} sub="customer history" />
        <Tile label="Customers in scope" value={kpis ? kpis.customers_in_scope.toLocaleString() : '—'} sub={loading ? 'loading…' : 'filtered population'} />
      </div>

      <Panel title="Days-past-due asset classification">
        <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={assetSummary?.buckets || []} layout="vertical" margin={{ left: 18, right: 24 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis type="number" tick={{ fill: '#64748b', fontSize: 10 }} allowDecimals={false} />
              <YAxis type="category" dataKey="label" width={90} tick={{ fill: '#cbd5e1', fontSize: 11 }} />
              <Tooltip
                formatter={(v, name) => [
                  name === 'loan_count' ? Number(v).toLocaleString() : fmtMoney(v),
                  name === 'loan_count' ? 'Loans' : 'Outstanding balance',
                ]}
              />
              <Bar dataKey="loan_count" name="loan_count" radius={[0, 4, 4, 0]}>
                {(assetSummary?.buckets || []).map((bucket) => (
                  <Cell key={bucket.code} fill={
                    bucket.code === 'npa' ? '#f43f5e'
                      : bucket.code === 'sma_2' ? '#f97316'
                        : bucket.code === 'sma_1' ? '#f59e0b'
                          : bucket.code === 'sma_0' ? '#38bdf8'
                            : '#10b981'
                  } />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          <div className="space-y-3">
            <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-3">
              <p className="text-xs uppercase tracking-wide text-rose-300">NPA outstanding</p>
              <p className="mt-1 text-xl font-bold">{assetSummary ? fmtMoney(assetSummary.npa_balance) : '—'}</p>
              <p className="text-xs text-slate-400">{assetSummary?.npa_count?.toLocaleString() ?? '—'} accounts over 90 DPD</p>
            </div>
            <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 p-3">
              <p className="text-xs uppercase tracking-wide text-amber-300">Overdue installments</p>
              <p className="mt-1 text-xl font-bold">{assetSummary ? fmtMoney(assetSummary.overdue_balance) : '—'}</p>
              <p className="text-xs text-slate-400">Arrears across tracked live loans</p>
            </div>
            <p className="text-xs leading-5 text-slate-500">
              DPD follows the oldest unpaid installment. 0 = Standard; 1–30 = SMA-0; 31–60 = SMA-1; 61–90 = SMA-2; over 90 = NPA.
            </p>
          </div>
        </div>
      </Panel>

      {/* Charts */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Risk mix (live loans)">
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie data={series?.risk_mix || []} dataKey="balance" nameKey="risk_class" innerRadius={55} outerRadius={85} paddingAngle={2}>
                {(series?.risk_mix || []).map((s) => (
                  <Cell key={s.risk_class} fill={RISK_COLORS[s.risk_class]} />
                ))}
              </Pie>
              <Tooltip formatter={(v, n) => [`${n}: ${fmtMoney(v)}`, '']} />
            </PieChart>
          </ResponsiveContainer>
          <div className="flex justify-center gap-4 pb-2 text-xs">
            {Object.entries(RISK_COLORS).map(([k, c]) => (
              <span key={k} className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full" style={{ background: c }} /> {k}
              </span>
            ))}
          </div>
        </Panel>

        <Panel title="NPL balance by country">
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={series?.npl_by_country || []} layout="vertical" margin={{ left: 40 }}>
              <XAxis type="number" tick={{ fill: '#64748b', fontSize: 10 }} tickFormatter={(v) => fmtShort(v)} />
              <YAxis type="category" dataKey="country" width={70} tick={{ fill: '#cbd5e1', fontSize: 10 }} />
              <Tooltip formatter={(v, n) => [fmtMoney(v), n]} />
              <Bar dataKey="npl_balance" fill="#f43f5e" radius={[0, 4, 4, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>

        <Panel title="Disbursement trend (24 mo)">
          <ResponsiveContainer width="100%" height={280}>
            <AreaChart data={series?.disbursement_trend || []}>
              <defs>
                <linearGradient id="g1" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#6366f1" stopOpacity={0.6} />
                  <stop offset="100%" stopColor="#6366f1" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="month" tick={{ fill: '#64748b', fontSize: 9 }} interval="preserveStartEnd" />
              <YAxis tick={{ fill: '#64748b', fontSize: 9 }} tickFormatter={(v) => fmtShort(v)} width={55} />
              <Tooltip formatter={(v, n) => [n === 'disbursed' ? fmtMoney(v) : v, n]} />
              <Area type="monotone" dataKey="disbursed" stroke="#6366f1" fill="url(#g1)" strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </Panel>
      </div>
      {loading && <p className="text-center text-xs text-slate-500">refreshing…</p>}
    </div>
  )
}

function FilterLabel({ children }) {
  return <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">{children}</span>
}
function Tile({ label, value, sub, tone }) {
  const color = tone === 'bad' ? 'text-rose-400' : tone === 'warn' ? 'text-amber-300' : tone === 'good' ? 'text-emerald-400' : 'text-slate-100'
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <p className="text-xs uppercase tracking-wider text-slate-400">{label}</p>
      <p className={`mt-1 text-xl font-bold ${color}`}>{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </div>
  )
}
function Panel({ title, children }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <p className="mb-2 text-sm font-semibold text-slate-300">{title}</p>
      {children}
    </div>
  )
}
function fmtMoney(n) {
  return '$' + Number(n || 0).toLocaleString()
}
function fmtShort(v) {
  const n = Number(v)
  if (n >= 1e6) return '$' + (n / 1e6).toFixed(1) + 'M'
  if (n >= 1e3) return '$' + (n / 1e3).toFixed(0) + 'K'
  return '$' + n
}
function NumberRange({ label, min, max, onMin, onMax, minBound = 0, maxBound, step = 1 }) {
  const inputCls = selectCls + ' w-full min-w-0'
  const parse = (value) => value === '' ? null : Number(value)
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1 text-xs text-slate-400">{label}</legend>
      <div className="grid grid-cols-2 gap-2">
        <input aria-label={`${label} minimum`} type="number" className={inputCls} placeholder="Min"
          min={minBound} max={maxBound} step={step} value={min ?? ''} onChange={(e) => onMin(parse(e.target.value))} />
        <input aria-label={`${label} maximum`} type="number" className={inputCls} placeholder="Max"
          min={minBound} max={maxBound} step={step} value={max ?? ''} onChange={(e) => onMax(parse(e.target.value))} />
      </div>
    </fieldset>
  )
}
function DateRange({ label, from, to, onChange }) {
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1 text-xs text-slate-400">{label}</legend>
      <div className="grid grid-cols-2 gap-2">
        <input aria-label={`${label} from`} type="date" className={selectCls + ' w-full min-w-0'}
          value={from || ''} onChange={(e) => onChange({ from_date: e.target.value })} />
        <input aria-label={`${label} to`} type="date" className={selectCls + ' w-full min-w-0'}
          value={to || ''} onChange={(e) => onChange({ to_date: e.target.value })} />
      </div>
    </fieldset>
  )
}

import { useState } from 'react'
import LoanEvaluation from './pages/LoanEvaluation.jsx'
import Dashboard from './pages/Dashboard.jsx'
import LoanTracking from './pages/LoanTracking.jsx'
import CustomerProfile from './pages/CustomerProfile.jsx'

const TABS = [
  { id: 'eval', label: 'Loan Evaluation' },
  { id: 'dash', label: 'Portfolio Dashboard' },
  { id: 'tracking', label: 'Loan Tracking' },
  { id: 'customer', label: 'Customer Profile' },
]

export default function App() {
  const [tab, setTab] = useState('eval')
  return (
    <div className="min-h-screen">
      <header className="sca-header sticky top-0 z-20 border-b">
        <div className="sca-header-inner mx-auto flex max-w-[90rem] flex-wrap items-center justify-between gap-3 px-4 py-3 lg:flex-nowrap">
          <div className="flex shrink-0 items-center gap-2.5">
            <div className="sca-brand-mark flex h-9 w-9 items-center justify-center rounded-lg text-xs font-bold tracking-wide">
              SCA
            </div>
            <div>
              <h1 className="sca-page-title text-sm font-semibold leading-tight text-slate-50">Super Credit Analyst</h1>
              <p className="mt-0.5 text-[11px] text-slate-400">Credit intelligence workspace</p>
            </div>
          </div>
          <nav className="sca-nav flex items-center gap-1 overflow-x-auto" role="tablist" aria-label="Primary navigation">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                role="tab"
                aria-selected={tab === t.id}
                aria-current={tab === t.id ? 'page' : undefined}
                className={
                  'sca-nav-button rounded-md px-3 py-2 text-xs font-medium transition lg:text-sm ' +
                  (tab === t.id
                    ? 'bg-indigo-600 text-white'
                    : 'text-slate-300')
                }
              >
                {t.label}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <main className="sca-main mx-auto max-w-[90rem] px-4 py-6 lg:px-6">
        {tab === 'eval' ? (
          <LoanEvaluation />
        ) : tab === 'dash' ? (
          <Dashboard />
        ) : tab === 'tracking' ? (
          <LoanTracking />
        ) : (
          <CustomerProfile />
        )}
      </main>
    </div>
  )
}

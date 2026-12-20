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
      <header className="sticky top-0 z-20 border-b border-slate-800 bg-slate-900/80 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm font-bold">
              SCA
            </div>
            <div>
              <h1 className="text-sm font-semibold leading-tight">Super Credit Analyst</h1>
              <p className="text-xs text-slate-400">Loan risk · pricing · portfolio AI</p>
            </div>
          </div>
          <nav className="flex gap-1">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={
                  'rounded-lg px-3 py-1.5 text-sm transition ' +
                  (tab === t.id
                    ? 'bg-indigo-600 text-white'
                    : 'text-slate-300 hover:bg-slate-800')
                }
              >
                {t.label}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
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

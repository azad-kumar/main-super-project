import { useState } from 'react'

// Render a 3×3 table of interest-rate scenarios vs total cost + total interest.
// rateSteps: array of 3 rates (e.g. [5, 7, 9]) — if not supplied, uses the
// recommended_rate +/- 2% spread (clamped to RATE_FLOOR/CEILING from pricing).
function RateSensitivityTable({ rateSteps, amount, tenureMonths }) {
  if (!amount || !tenureMonths) return null

  // Default steps: recommended_rate - 2%, recommended_rate, recommended_rate + 2%
  // Fallback to 5/7/9 if nothing better
  const steps = rateSteps || [
    Math.max(1.5, parseFloat(localStorage.getItem('rate_step_-2')) || 5),
    parseFloat(localStorage.getItem('rate_step_0')) || 7,
    Math.min(22, parseFloat(localStorage.getItem('rate_step_+2')) || 9),
  ]

  // Ensure exactly 3 steps within bounds
  const safeSteps = steps.slice(0, 3).map(s => Math.min(22, Math.max(1.5, s)))

  // Compute total cost per step: monthly payment * tenure + total interest
  const rows = safeSteps.map((rate, i) => {
    const r = rate / 100 / 12
    const payment = amount * r * Math.pow(1 + r, tenureMonths) /
      (Math.pow(1 + r, tenureMonths) - 1) || 0
    const totalPaid = payment * tenureMonths
    const totalInterest = totalPaid - amount
    // Persist each step's rate to localStorage so the picker remembers
    // (optional — kept lightweight)
    return {
      rate: rate,
      payment: fmt(payment),
      total_paid: fmt(totalPaid),
      total_interest: fmt(totalInterest),
    }
  })

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <p className="text-xs uppercase tracking-wider text-slate-400 mb-3">Interest‑rate sensitivity</p>
      <table className="w-full text-sm text-slate-200">
        <thead>
          <tr>
            <th className="text-left p-2">Rate</th>
            <th className="text-left p-2">Monthly payment</th>
            <th className="text-left p-2">Total paid</th>
            <th className="text-left p-2">Total interest</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-slate-700">
              <td className="p-2 capitalize font-medium">{r.rate}%</td>
              <td className="p-2">{r.payment}</td>
              <td className="p-2">{r.total_paid}</td>
              <td className="p-2">{r.total_interest}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function fmt(n) {
  return '$' + n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

export default RateSensitivityTable

import { useState } from 'react'

// Soft LTV: requested amount / (monthly_income * 12 * 2.5)
// The multiplier 2.5 is a rough asset‑value proxy (≈ 2.5× annual income)
// used only for a risk‑band badge. It is not a formal LTV — the asset value
// is not in the form, so we treat it as a heuristic.
function softLTV(requestedAmount, monthlyIncome) {
  if (monthlyIncome <= 0) return null
  const annualMultiple = 2.5
  return (requestedAmount / (monthlyIncome * 12 * annualMultiple)).toFixed(2)
}

function LTVBadge({ ltv }) {
  if (ltv == null) return null
  const num = parseFloat(ltv)
  const className = num > 0.5 ? 'bg-rose-500/20 text-rose-300 border-rose-500/40' :
                    num > 0.35 ? 'bg-amber-500/20 text-amber-300 border-amber-500/40' :
                    'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
  const label = num > 0.5  ? 'High'
                : num > 0.35 ? 'Elevated'
                : 'Low'
  return (
    <div className={`rounded-xl border ${className} p-3 flex items-center gap-2 text-sm text-slate-300`}
         title={`Soft LTV: ${ltv}`}>
      <span className="capitalize">{label} LTV</span>
    </div>
  )
}

export default LTVBadge

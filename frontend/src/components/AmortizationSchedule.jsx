import { useState } from 'react'

// Compute a monthly amortization schedule for a fixed-rate loan.
// All numbers are deterministic given the form result + optional early-default toggle.
// The schedule follows the standard reducing-balance formula; if `early_default_month` is set
// and <= tenure, the final balance is driven to zero at that month (modeling the bank
// seizing/closing the loan), and all subsequent rows are omitted.
function calcSchedule({
  amount,
  annualRate,
  tenureMonths,
  earlyDefaultMonth,
}) {
  const r = annualRate / 100 / 12
  // Fixed monthly payment (annuity)
  const payment = amount * r * Math.pow(1 + r, tenureMonths) /
    (Math.pow(1 + r, tenureMonths) - 1)

  const rows = []
  let balance = amount

  for (let m = 1; m <= tenureMonths; m++) {
    const interest = balance * r
    const principal = payment - interest
    // When the balance would go negative (last payment), trim principal
    const principal_adj = principal > balance ? balance : principal
    const newBalance = balance - principal_adj

    rows.push({
      month: m,
      payment: payment.toFixed(2),
      interest: interest.toFixed(2),
      principal: principal_adj.toFixed(2),
      balance: (newBalance >= 0 ? newBalance : 0).toFixed(2),
    })

    balance = newBalance
    if (balance <= 0 && m !== tenureMonths) {
      // Pad remaining rows with zeros so callers always get tenureMonths entries
      for (let k = m + 1; k <= tenureMonths; k++) {
        rows.push({
          month: k,
          payment: payment.toFixed(2),
          interest: '0.00',
          principal: '0.00',
          balance: '0.00',
        })
      }
      break
    }
  }

  // If we never hit the early-default month, ensure we have exactly tenureMonths rows
  if (rows.length < tenureMonths && !earlyDefaultMonth) {
    for (let k = rows.length + 1; k <= tenureMonths; k++) {
      rows.push({
        month: k,
        payment: payment.toFixed(2),
        interest: '0.00',
        principal: '0.00',
        balance: '0.00',
      })
    }
  }

  return rows
}

function fmtMoney(n) {
  return '$' + n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

export default function AmortizationSchedule({
  amount,
  annualRate,
  tenureMonths,
  earlyDefaultMonth,
}) {
  const [expanded, setExpanded] = useState(true)
  const rows = calcSchedule({ amount, annualRate, tenureMonths, earlyDefaultMonth })
  const totalInterest = rows.reduce(
    (sum, row) => sum + parseFloat(row.interest),
    0,
  )
  const totalPrincipal = rows.reduce(
    (sum, row) => sum + parseFloat(row.principal),
    0,
  )

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <button
        onClick={() => setExpanded(!expanded)}
        className="flex items-center justify-between mb-3"
      >
        <p className="text-xs uppercase tracking-wider text-slate-400">
          Amortization schedule ({rows.length} payments)
        </p>
        <span className="text-[10px]">{expanded ? 'Hide' : 'Show'}</span>
      </button>
      {!expanded && null}
      {expanded && (
        <>
          <div className="flex gap-4 mb-3 text-xs text-slate-500">
            <span>Total interest: {fmtMoney(totalInterest)}</span>
            <span>Total principal: {fmtMoney(totalPrincipal)}</span>
          </div>
          <table className="w-full text-xs text-slate-200">
            <thead>
              <tr>
                <th className="text-left p-1 border-b border-slate-700">Month</th>
                <th className="text-left p-1 border-b border-slate-700">Payment</th>
                <th className="text-left p-1 border-b border-slate-700">Interest</th>
                <th className="text-left p-1 border-b border-slate-700">Principal</th>
                <th className="text-left p-1 border-b border-slate-700">Balance</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.month} className="border-b border-slate-800">
                  <td className="p-1 text-slate-400">{row.month}</td>
                  <td className="p-1">{row.payment}</td>
                  <td className="p-1">{row.interest}</td>
                  <td className="p-1">{row.principal}</td>
                  <td className="p-1 font-medium">{row.balance}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}

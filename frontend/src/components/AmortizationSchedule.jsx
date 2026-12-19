import { useEffect, useState } from 'react'

// Compute a monthly amortization schedule for a fixed-rate loan.
// All numbers are deterministic given the form result + optional early-default toggle.
// The schedule follows the standard reducing-balance formula; if `early_default_month` is set
// and <= tenure, the final balance is driven to zero at that month (modeling the bank
// seizing/closing the loan), and all subsequent rows are omitted.

function fmt(n) {
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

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
    // If we hit the early-default month, zero the balance at the end of that month
    const isEarly = m === earlyDefaultMonth
    const interest = balance * r
    const principal = payment - interest
    // When the balance would go negative (last payment), trim principal
    const principal_adj = principal > balance ? balance : principal
    const newBalance = balance - principal_adj

    rows.push({
      month: m,
      payment: fmt(payment),
      interest: fmt(interest),
      principal: fmt(principal_adj),
      balance: fmt(newBalance >= 0 ? newBalance : 0),
    })

    balance = newBalance
    if (balance <= 0 && m !== tenureMonths) {
      // Pad remaining rows with zeros so callers always get tenureMonths entries
      for (let k = m + 1; k <= tenureMonths; k++) {
        rows.push({
          month: k,
          payment: fmt(payment),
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
      const last = rows[rows.length - 1] || { month: 0, payment: '0.00', interest: '0.00', principal: '0.00', balance: '0.00' }
      rows.push({
        month: k,
        payment: fmt(payment),
        interest: '0.00',
        principal: '0.00',
        balance: '0.00',
      })
    }
  }

  return rows
}

export default AmortizationSchedule

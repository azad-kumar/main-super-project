const BASE = import.meta.env.VITE_BACKEND_URL || ''

export class ApiError extends Error {
  constructor(status, detail, statusText) {
    super(statusText)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

async function req(path, opts = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    let detail = text
    try {
      detail = text ? JSON.parse(text) : text
    } catch {
      // Keep the plain-text response when it is not JSON.
    }
    throw new ApiError(res.status, detail, res.statusText)
  }
  return res.json()
}

export const api = {
  evaluateLoan: (body) =>
    req('/api/loan/evaluate', { method: 'POST', body: JSON.stringify(body) }),

  kpis: (filters) => {
    const qs = new URLSearchParams(
      Object.entries(filters || {})
        .filter(([, v]) => v !== undefined && v !== null && v !== '')
        .map(([k, v]) => [k, String(v)])
    ).toString()
    return req(`/api/dashboard/kpis${qs ? `?${qs}` : ''}`)
  },

  series: (filters) => {
    const qs = new URLSearchParams(
      Object.entries(filters || {})
        .filter(([, v]) => v !== undefined && v !== null && v !== '')
        .map(([k, v]) => [k, String(v)])
    ).toString()
    return req(`/api/dashboard/series${qs ? `?${qs}` : ''}`)
  },

  filterMeta: () => req('/api/dashboard/filters/meta'),

  customerProfile: (customerId) => req(`/api/customers/${customerId}`),

  trackingSummary: (filters = {}) => {
    const qs = new URLSearchParams(
      Object.entries(filters).filter(([, v]) => v).map(([k, v]) => [k, String(v)])
    ).toString()
    return req(`/api/loans/tracking/summary${qs ? `?${qs}` : ''}`)
  },

  trackedLoans: (filters = {}) => {
    const qs = new URLSearchParams(
      Object.entries(filters).filter(([, v]) => v !== undefined && v !== null && v !== '')
        .map(([k, v]) => [k, String(v)])
    ).toString()
    return req(`/api/loans/tracking${qs ? `?${qs}` : ''}`)
  },

  trackingDetail: (loanId) => req(`/api/loans/tracking/${loanId}`),

  recordLoanPayment: (loanId, payment) =>
    req(`/api/loans/tracking/${loanId}/payments`, {
      method: 'POST',
      body: JSON.stringify(payment),
    }),

  chat: (question, context) =>
    req('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ question, context }),
    }),
}

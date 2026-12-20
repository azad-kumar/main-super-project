const BASE = import.meta.env.VITE_BACKEND_URL || ''
const GET_CACHE_TTL_MS = 15_000
const GET_CACHE_MAX_ENTRIES = 100
const getCache = new Map()
const inFlightGets = new Map()
let cacheEpoch = 0

export class ApiError extends Error {
  constructor(status, detail, statusText) {
    super(statusText)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

async function req(path, opts = {}) {
  const method = (opts.method || 'GET').toUpperCase()
  if (method === 'GET') {
    const cached = getCache.get(path)
    if (cached && cached.expiresAt > Date.now()) return cached.data
    const pending = inFlightGets.get(path)
    if (pending) return pending
  }

  const request = (async () => {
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
  })()

  if (method !== 'GET') {
    try {
      const result = await request
      cacheEpoch += 1
      getCache.clear()
      inFlightGets.clear()
      return result
    } catch (error) {
      throw error
    }
  }

  const requestEpoch = cacheEpoch
  inFlightGets.set(path, request)
  try {
    const data = await request
    if (requestEpoch === cacheEpoch) {
      if (getCache.size >= GET_CACHE_MAX_ENTRIES) {
        getCache.delete(getCache.keys().next().value)
      }
      getCache.set(path, { data, expiresAt: Date.now() + GET_CACHE_TTL_MS })
    }
    return data
  } finally {
    if (inFlightGets.get(path) === request) inFlightGets.delete(path)
  }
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
      Object.entries(filters)
        .filter(([, v]) => v !== undefined && v !== null && v !== '')
        .map(([k, v]) => [k, String(v)])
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

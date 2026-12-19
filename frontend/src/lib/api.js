const BASE = import.meta.env.VITE_BACKEND_URL || ''

async function req(path, opts = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new Error(`HTTP ${res.status}: ${text || res.statusText}`)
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

  chat: (question, context) =>
    req('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ question, context }),
    }),
}

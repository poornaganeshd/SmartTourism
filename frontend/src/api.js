const BASE = '/api'
const TOKEN_KEY = 'sts_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function request(path, { method = 'GET', body, auth = true } = {}) {
  const headers = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (auth && token) headers.Authorization = `Bearer ${token}`

  const response = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  })

  if (response.status === 204) return null

  const text = await response.text()
  const data = text ? JSON.parse(text) : null

  if (!response.ok) {
    const detail = data?.detail
    const message = Array.isArray(detail)
      ? detail.map((d) => d.msg).join(', ')
      : detail || `Request failed (${response.status})`
    throw new ApiError(message, response.status)
  }
  return data
}

const qs = (params) => {
  const search = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ''),
  ).toString()
  return search ? `?${search}` : ''
}

export const api = {
  // ---------------------------------------------------------------- auth
  login: (email, password) =>
    request('/auth/login', { method: 'POST', body: { email, password }, auth: false }),
  register: (payload) =>
    request('/auth/register', { method: 'POST', body: payload, auth: false }),
  me: () => request('/auth/me'),
  updateProfile: (payload) => request('/auth/me/profile', { method: 'PATCH', body: payload }),

  // ------------------------------------------------------------ tracking
  sendPing: (payload) => request('/tracking/ping', { method: 'POST', body: payload }),
  myHistory: (params = {}) => request(`/tracking/history${qs(params)}`),
  touristHistory: (id, params = {}) => request(`/tracking/history/${id}${qs(params)}`),
  latest: () => request('/tracking/latest'),

  // --------------------------------------------------------------- zones
  zones: (params = {}) => request(`/zones${qs(params)}`),
  createZone: (payload) => request('/zones', { method: 'POST', body: payload }),
  updateZone: (id, payload) => request(`/zones/${id}`, { method: 'PATCH', body: payload }),
  deleteZone: (id) => request(`/zones/${id}`, { method: 'DELETE' }),

  // ----------------------------------------------------------------- sos
  raiseSOS: (payload) => request('/sos', { method: 'POST', body: payload }),
  listSOS: (params = {}) => request(`/sos${qs(params)}`),
  activeSOS: () => request('/sos/active'),
  updateSOS: (id, payload) => request(`/sos/${id}`, { method: 'PATCH', body: payload }),
  cancelSOS: (id) => request(`/sos/${id}/cancel`, { method: 'POST' }),

  // -------------------------------------------------------------- alerts
  alerts: (params = {}) => request(`/alerts${qs(params)}`),
  acknowledgeAlert: (id) => request(`/alerts/${id}/acknowledge`, { method: 'POST' }),
  acknowledgeAll: () => request('/alerts/acknowledge-all', { method: 'POST' }),

  // ------------------------------------------------------------ services
  services: () => request('/services'),
  nearbyServices: (params) => request(`/services/nearby${qs(params)}`),

  // --------------------------------------------------------------- trips
  trips: () => request('/trips'),
  createTrip: (payload) => request('/trips', { method: 'POST', body: payload }),
  activeTrip: () => request('/trips/active'),

  // ----------------------------------------------------------- dashboard
  monitoredTourists: () => request('/dashboard/tourists'),
  stats: () => request('/dashboard/stats'),
  touristDetail: (id) => request(`/dashboard/tourists/${id}`),
  modelFeatures: () => request('/dashboard/model/features'),
  retrainModel: () => request('/dashboard/model/retrain', { method: 'POST' }),
  simulateRisk: (payload) => request('/dashboard/model/simulate', { method: 'POST', body: payload }),
  heatmap: (params = {}) => request(`/dashboard/heatmap${qs(params)}`),

  health: () => request('/health', { auth: false }),
}

/**
 * Secure ChargerSetu Mobile API adapter targeting /api/v1/mobile/*
 */
const DEFAULT_API_BASE = process.env.EXPO_PUBLIC_API_BASE_URL || 'http://10.0.2.2:8000/api/v1/mobile';

let bearerToken = '';

export function setMobileToken(token: string) {
  bearerToken = token;
}

export async function mobileFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (bearerToken) headers.Authorization = `Bearer ${bearerToken}`;
  const res = await fetch(`${DEFAULT_API_BASE}${path.startsWith('/') ? path : `/${path}`}`, {
    ...init,
    headers: { ...headers, ...(init?.headers as Record<string, string>) },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    throw new Error(err.detail || `Request failed (${res.status})`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const mobileApi = {
  register: (body: { full_name: string; mobile: string; password: string; email?: string; vehicle_make?: string; vehicle_model?: string }) =>
    mobileFetch<{ access_token: string; customer: Record<string, unknown> }>('/auth/register', { method: 'POST', body: JSON.stringify(body) }),
  login: (body: { mobile: string; password: string }) =>
    mobileFetch<{ access_token: string; customer: Record<string, unknown> }>('/auth/login', { method: 'POST', body: JSON.stringify(body) }),
  logout: () => mobileFetch<void>('/auth/logout', { method: 'POST' }),
  profile: () => mobileFetch<Record<string, unknown>>('/profile'),
  updateProfile: (body: Record<string, string>) => mobileFetch<Record<string, unknown>>('/profile', { method: 'PUT', body: JSON.stringify(body) }),
  nearbyStations: (lat?: number, lng?: number) =>
    mobileFetch<Array<Record<string, unknown>>>(`/stations/nearby${lat != null && lng != null ? `?lat=${lat}&lng=${lng}` : ''}`),
  scanCharger: (chargerId: string) => mobileFetch<Record<string, unknown>>(`/chargers/${encodeURIComponent(chargerId)}`),
  wallet: () => mobileFetch<Record<string, unknown>>('/wallet'),
  startSession: (body: { charger_id: string; connector_no: number; billing_mode: 'amount' | 'time'; value: number; payment_method: string }) =>
    mobileFetch<Record<string, unknown>>('/sessions/start', { method: 'POST', body: JSON.stringify(body) }),
  stopSession: (sessionId: string) =>
    mobileFetch<Record<string, unknown>>(`/sessions/${encodeURIComponent(sessionId)}/stop`, { method: 'POST' }),
  sessions: () => mobileFetch<{ sessions: Array<Record<string, unknown>>; invoices: Array<Record<string, unknown>> }>('/sessions'),
};

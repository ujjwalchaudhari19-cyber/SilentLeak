const API_BASE = import.meta.env.VITE_API_BASE_URL || '';
export const IS_MOCK_MODE = false;

let authToken = null;

export function setAuthToken(token) {
  authToken = token || null;
}

export function getAuthToken() {
  return authToken;
}

export class ApiError extends Error {
  constructor(code, message, details = {}, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.code = code || 'API_ERROR';
    this.details = details || {};
    this.status = status;
  }
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (authToken) {
    headers.set('Authorization', `Bearer ${authToken}`);
  }
  if (!(options.body instanceof FormData) && !headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch (err) {
    throw new ApiError(
      'NETWORK_ERROR',
      'Unable to reach the SilentLeak API server.',
      { cause: err?.message || 'Network failure' },
      0
    );
  }

  let payload = null;
  try {
    payload = await res.json();
  } catch {
    payload = null;
  }

  if (!res.ok) {
    const errObj = payload?.error;
    throw new ApiError(
      errObj?.code || `HTTP_${res.status}`,
      errObj?.message || `Request failed with status ${res.status}`,
      errObj?.details || {},
      res.status
    );
  }

  return payload;
}

export async function registerUser(email, password) {
  const data = await request('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  setAuthToken(data.access_token);
  return data;
}

export async function loginUser(email, password) {
  const data = await request('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  setAuthToken(data.access_token);
  return data;
}

export async function enterGuestSession() {
  const data = await request('/api/auth/guest', {
    method: 'POST',
    body: JSON.stringify({}),
  });
  setAuthToken(data.access_token);
  return data;
}

export async function getPrivacyStatus() {
  return request('/api/privacy/status', { method: 'GET' });
}

export async function scanCsvFile(file, promoDates = []) {
  const formData = new FormData();
  formData.append('file', file);
  if (promoDates.length > 0) {
    formData.append('promo_dates', JSON.stringify(promoDates));
  }

  return request('/api/scan', {
    method: 'POST',
    body: formData,
  });
}

export async function loadDemoDataset(promoDates = []) {
  let res;
  try {
    res = await fetch('/demo_data.csv');
  } catch {
    throw new ApiError('DEMO_CSV_ERROR', 'Failed to fetch /demo_data.csv.', {}, 0);
  }
  if (!res.ok) {
    throw new ApiError(
      'DEMO_CSV_MISSING',
      'Demo CSV not found at frontend/public/demo_data.csv.',
      { status: res.status },
      res.status
    );
  }
  const blob = await res.blob();
  const file = new File([blob], 'demo_data.csv', { type: 'text/csv' });
  return scanCsvFile(file, promoDates);
}

export async function getAlerts() {
  return request('/api/alerts', { method: 'GET' });
}

export async function getReplay(alertId) {
  return request(`/api/replay/${encodeURIComponent(alertId)}`, { method: 'GET' });
}

export async function submitFeedback(alertId, verdict) {
  return request('/api/feedback', {
    method: 'POST',
    body: JSON.stringify({ alert_id: alertId, verdict }),
  });
}

export async function draftTicket(alertId) {
  return request('/api/tickets/draft', {
    method: 'POST',
    body: JSON.stringify({ alert_id: alertId }),
  });
}

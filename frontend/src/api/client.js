import { MOCK_ALERTS, MOCK_REPLAY, MOCK_TICKET } from './fixtures.js';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '';
export const IS_MOCK_MODE = import.meta.env.VITE_USE_MOCK !== 'false';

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

// In-memory mock state for VITE_USE_MOCK=true
let mockAlerts = structuredClone(MOCK_ALERTS);
let mockExcludedDates = [];

export async function registerUser(email, password) {
  if (IS_MOCK_MODE) {
    const token = 'mock-user-jwt';
    setAuthToken(token);
    return { access_token: token, token_type: 'bearer', mode: 'user', email };
  }
  const data = await request('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  setAuthToken(data.access_token);
  return data;
}

export async function loginUser(email, password) {
  if (IS_MOCK_MODE) {
    const token = 'mock-user-jwt';
    setAuthToken(token);
    return { access_token: token, token_type: 'bearer', mode: 'user', email };
  }
  const data = await request('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  setAuthToken(data.access_token);
  return data;
}

export async function enterGuestSession() {
  if (IS_MOCK_MODE) {
    const token = 'mock-guest-jwt';
    setAuthToken(token);
    return { access_token: token, token_type: 'bearer', mode: 'guest' };
  }
  const data = await request('/api/auth/guest', {
    method: 'POST',
    body: JSON.stringify({}),
  });
  setAuthToken(data.access_token);
  return data;
}

export async function getPrivacyStatus() {
  if (IS_MOCK_MODE) {
    return null;
  }
  return request('/api/privacy/status', { method: 'GET' });
}

export async function scanCsvFile(file, promoDates = []) {
  if (IS_MOCK_MODE) {
    if (file) {
      throw new ApiError(
        'SCAN_NOT_CONNECTED',
        "File scanning isn't connected yet. You can view the sample report instead.",
        { fileName: file.name },
        0
      );
    }
    mockAlerts = structuredClone(MOCK_ALERTS);
    return {
      scan_id: 'scn_20261211_001',
      validation: {
        valid: true,
        row_count: 320,
        pii_detected: false,
        stripped_columns: [],
      },
      alerts: structuredClone(mockAlerts),
      zero_raw_data_retained: false,
    };
  }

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
  if (IS_MOCK_MODE) {
    return scanCsvFile(null, promoDates);
  }

  let res;
  try {
    res = await fetch('/demo_data.csv');
  } catch {
    throw new ApiError('DEMO_CSV_ERROR', 'Failed to fetch /demo_data.csv.', {}, 0);
  }
  if (!res.ok) {
    throw new ApiError(
      'DEMO_CSV_MISSING',
      'Demo CSV not found at frontend/public/demo_data.csv. Upload a CSV file or add demo_data.csv.',
      { status: res.status },
      res.status
    );
  }
  const blob = await res.blob();
  const file = new File([blob], 'demo_data.csv', { type: 'text/csv' });
  return scanCsvFile(file, promoDates);
}

export async function getAlerts() {
  if (IS_MOCK_MODE) {
    return {
      alerts: structuredClone(mockAlerts),
      excluded_dates: [...mockExcludedDates],
      zero_raw_data_retained: false,
    };
  }
  return request('/api/alerts', { method: 'GET' });
}

export async function getReplay(alertId) {
  if (IS_MOCK_MODE) {
    if (alertId !== MOCK_REPLAY.alert_id) {
      return {
        ...structuredClone(MOCK_REPLAY),
        alert_id: alertId,
      };
    }
    return structuredClone(MOCK_REPLAY);
  }
  return request(`/api/replay/${encodeURIComponent(alertId)}`, { method: 'GET' });
}

export async function submitFeedback(alertId, verdict) {
  if (IS_MOCK_MODE) {
    const nextStatus = verdict === 'real_leak' ? 'confirmed_leak' : 'false_alarm';
    mockAlerts = mockAlerts.map((a) =>
      a.alert_id === alertId ? { ...a, status: nextStatus } : a
    );
    const target = mockAlerts.find((a) => a.alert_id === alertId);
    if (verdict === 'real_leak' && target?.leak_dates) {
      mockExcludedDates = Array.from(new Set([...mockExcludedDates, ...target.leak_dates]));
    }
    return {
      alert_id: alertId,
      verdict,
      ranking_mode: 'rupee_loss',
      excluded_dates: [...mockExcludedDates],
      alerts: structuredClone(mockAlerts),
    };
  }
  return request('/api/feedback', {
    method: 'POST',
    body: JSON.stringify({ alert_id: alertId, verdict }),
  });
}

export async function draftTicket(alertId) {
  if (IS_MOCK_MODE) {
    return structuredClone({ ...MOCK_TICKET, alert_id: alertId });
  }
  return request('/api/tickets/draft', {
    method: 'POST',
    body: JSON.stringify({ alert_id: alertId }),
  });
}

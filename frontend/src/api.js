const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/+$/, '');
const ADMIN_KEY_STORAGE = 'pala_alert_admin_key';

export function getAdminKey() {
  try {
    return window.sessionStorage.getItem(ADMIN_KEY_STORAGE) || '';
  } catch {
    return '';
  }
}

export function setAdminKey(key) {
  try {
    const trimmed = (key || '').trim();
    if (trimmed) {
      window.sessionStorage.setItem(ADMIN_KEY_STORAGE, trimmed);
    } else {
      window.sessionStorage.removeItem(ADMIN_KEY_STORAGE);
    }
  } catch {
    // Ignore storage failures in restricted contexts
  }
}

async function request(path, options = {}) {
  const adminKey = getAdminKey();
  const headers = {
    'Content-Type': 'application/json',
    ...(adminKey ? { 'X-Admin-Key': adminKey } : {}),
    ...(options.headers || {}),
  };
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });
  if (!res.ok) {
    const text = await res.text();
    let detail = text || res.statusText;
    try {
      const parsed = JSON.parse(text);
      if (parsed && parsed.error) detail = parsed.error;
    } catch {
      // Keep raw response text
    }
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export function getApiBase() {
  return API_BASE;
}

export function fetchDashboard(dateStr = '') {
  const q = dateStr ? `?date=${encodeURIComponent(dateStr)}` : '';
  return request(`/api/dashboard${q}`);
}

export function fetchSimulatorInbox() {
  return request('/api/simulator/inbox');
}

export async function fetchValidation() {
  try {
    return await request('/api/validation');
  } catch {
    const fallback = await fetch('/validation_jan2023.json');
    if (!fallback.ok) throw new Error('Unable to load January 2023 validation dataset');
    return fallback.json();
  }
}

export function runFrostScoring({ mode = 'replay', targetDate, waitSeconds = 15, force = true, farmerIds }) {
  return request('/api/run-scoring', {
    method: 'POST',
    body: JSON.stringify({
      mode,
      targetDate: targetDate || (mode === 'replay' ? '2023-01-16' : undefined),
      waitSeconds,
      force,
      farmerIds,
    }),
  });
}

export function runMorningCheckin(targetDate) {
  return request('/api/run-checkin', {
    method: 'POST',
    body: JSON.stringify({ targetDate }),
  });
}

export function resetDemoState() {
  return request('/api/reset', {
    method: 'POST',
    body: JSON.stringify({}),
  });
}

export function sendDtmfPress({ alertId, digit, callType = 'frost', farmerId, village, date, responderName, stage }) {
  return request('/api/calls/dtmf', {
    method: 'POST',
    body: JSON.stringify({
      alertId,
      digit,
      callType,
      farmerId,
      village,
      date,
      responderName,
      stage,
    }),
  });
}

export function updateFarmer(farmerId, updates) {
  return request(`/api/farmers/${encodeURIComponent(farmerId)}`, {
    method: 'PUT',
    body: JSON.stringify(updates),
  });
}

export function createFarmer(farmer) {
  return request('/api/farmers', {
    method: 'POST',
    body: JSON.stringify(farmer),
  });
}

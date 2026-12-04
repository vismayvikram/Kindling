/**
 * Kindling API client.
 * Handles base URL, same-origin credentials, JSON parsing, and distinct error types.
 */

export class ApiError extends Error {
  constructor(message, status, data) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

export class BudgetExhaustedError extends ApiError {
  constructor(status, data) {
    super(`API budget exhausted (HTTP ${status}). Showing cached data.`, status, data);
    this.name = 'BudgetExhaustedError';
  }
}

export class NotFoundError extends ApiError {
  constructor(message, status, data) {
    super(message || 'Requested resource not found', status, data);
    this.name = 'NotFoundError';
  }
}

export class ServerError extends ApiError {
  constructor(message, status, data) {
    super(message || 'Server error occurred', status, data);
    this.name = 'ServerError';
  }
}

export class NetworkError extends Error {
  constructor(originalError) {
    super(originalError?.message || 'Network connection failed');
    this.name = 'NetworkError';
  }
}

const API_BASE = import.meta.env.VITE_API_BASE || '';

export async function apiFetch(path, options = {}) {
  const url = `${API_BASE}${path}`;
  const fetchOptions = {
    credentials: 'include',
    headers: {
      'Accept': 'application/json',
      ...(options.headers || {})
    },
    ...options
  };

  let res;
  try {
    res = await fetch(url, fetchOptions);
  } catch (err) {
    throw new NetworkError(err);
  }

  // 429 or 403 Rate Limit / Budget Exhausted
  if (res.status === 429 || res.status === 403) {
    let errData = null;
    try { errData = await res.json(); } catch (_) {}
    throw new BudgetExhaustedError(res.status, errData);
  }

  // 404 Not Found
  if (res.status === 404) {
    let errData = null;
    try { errData = await res.json(); } catch (_) {}
    const msg = errData?.detail || `Resource not found (HTTP 404)`;
    throw new NotFoundError(msg, res.status, errData);
  }

  // Other 4xx Client Errors
  if (res.status >= 400 && res.status < 500) {
    let errData = null;
    try { errData = await res.json(); } catch (_) {}
    const msg = errData?.detail || `Client error (HTTP ${res.status})`;
    throw new ApiError(msg, res.status, errData);
  }

  // 5xx Server Errors
  if (res.status >= 500) {
    let errData = null;
    try { errData = await res.json(); } catch (_) {}
    const msg = errData?.detail || `Server error (HTTP ${res.status})`;
    throw new ServerError(msg, res.status, errData);
  }

  // Successful response
  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    return await res.json();
  }
  return await res.text();
}

// API methods
export async function searchPapers({ q = '', field = null, limit = 25 } = {}) {
  const params = new URLSearchParams();
  if (q && q.trim()) params.set('q', q.trim());
  if (field && field !== 'all') params.set('field', field);
  params.set('limit', String(limit));
  return await apiFetch(`/api/search?${params.toString()}`);
}

export async function getPaper(doi) {
  return await apiFetch(`/api/paper/${encodeURIComponent(doi)}`);
}

export async function getPaperStatus(doi) {
  return await apiFetch(`/api/paper/${encodeURIComponent(doi)}/status`);
}

export async function getRepo(owner, name) {
  return await apiFetch(`/api/repo/${encodeURIComponent(owner)}/${encodeURIComponent(name)}`);
}

export async function generateOrGetBrief(owner, name, force = false) {
  return await apiFetch(`/api/brief/${encodeURIComponent(owner)}/${encodeURIComponent(name)}${force ? '?force=true' : ''}`, {
    method: 'POST'
  });
}

export async function getOrphans({ field, language, difficulty, min_conf = 0.65, license_status, limit = 50 } = {}) {
  const params = new URLSearchParams();
  if (field && field !== 'all') params.set('field', field);
  if (language && language !== 'all') params.set('language', language);
  if (difficulty && difficulty !== 'all') params.set('difficulty', difficulty);
  if (min_conf != null) params.set('min_conf', String(min_conf));
  if (license_status && license_status !== 'all') params.set('license_status', license_status);
  params.set('limit', String(limit));
  return await apiFetch(`/api/orphans?${params.toString()}`);
}

export async function voteDepend(doi) {
  return await apiFetch('/api/depend', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ doi })
  });
}

export async function getInstitutionAudit(openalexId) {
  return await apiFetch(`/api/institution/${encodeURIComponent(openalexId)}/audit`);
}

export async function getMethodologyWorkedExample() {
  return await apiFetch('/api/methodology/example');
}


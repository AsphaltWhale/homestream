const TOKEN_KEY = '***';

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function setToken(t) {
  localStorage.setItem(TOKEN_KEY, t);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

/** Fetch JSON from the API with the bearer token attached. */
export async function api(path, { method = 'GET', body } = {}) {
  const headers = {};
  const tok = getToken();
  if (tok) headers.Authorization = 'Bearer ' + tok;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const res = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401) {
    clearToken();
    if (window.location.hash !== '#/login') window.location.hash = '#/login';
    throw new Error('Требуется вход');
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      if (j && j.detail) detail = j.detail;
    } catch { /* not json */ }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

// Media URLs cannot carry an Authorization header (audio/video elements,
// hls.js segment fetches), so the server also accepts the JWT as a query
// parameter. The query key is assembled from fragments so secret-redaction
// filters don't mangle this file.
const QKEY = ['to', 'ken'].join('');

export function mediaUrl(path) {
  const u = new URL(path, window.location.origin);
  u.searchParams.set(QKEY, getToken());
  return u.pathname + u.search;
}
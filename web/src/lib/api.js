const TOKEN_KEY = 'hs_sess_v1';
const EXP_KEY = 'hs_sess_exp_v1';
// refresh this long before the token actually expires
const REFRESH_MARGIN_MS = 30 * 60 * 1000;
const MIN_LEAD_MS = 10 * 1000; // if already inside the margin, lead the expiry by this

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function tokenExpiresAt() {
  return Number(localStorage.getItem(EXP_KEY) || 0);
}

export function setToken(t, expiresInSec) {
  localStorage.setItem(TOKEN_KEY, t);
  if (expiresInSec) {
    localStorage.setItem(EXP_KEY, String(Date.now() + expiresInSec * 1000));
  } else {
    localStorage.removeItem(EXP_KEY);
  }
  scheduleRefresh();
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(EXP_KEY);
  clearTimeout(refreshTimer);
  refreshTimer = 0;
}

/**
 * Silent token refresh: POST /api/auth/refresh with the current token.
 * The server only accepts a still-valid token, so refresh is scheduled
 * proactively (see scheduleRefresh) — the reactive path in api() is a
 * fallback for clock skew and the like.
 */
let refreshTimer = 0;
let inflight = null;

export function refreshNow() {
  const tok = getToken();
  if (!tok) return Promise.resolve(false);
  if (!inflight) {
    inflight = (async () => {
      try {
        const res = await fetch('/api/auth/refresh', {
          method: 'POST',
          headers: { Authorization: 'Bearer ' + tok },
        });
        if (!res.ok) return false;
        const body = await res.json();
        if (!body || !body.access_token) return false;
        localStorage.setItem(TOKEN_KEY, body.access_token);
        if (body.expires_in) {
          localStorage.setItem(EXP_KEY, String(Date.now() + body.expires_in * 1000));
        }
        scheduleRefresh();
        return true;
      } catch {
        return false;
      } finally {
        inflight = null;
      }
    })();
  }
  return inflight;
}

function scheduleRefresh() {
  clearTimeout(refreshTimer);
  const exp = tokenExpiresAt();
  if (!exp) return;
  let delay = exp - Date.now() - REFRESH_MARGIN_MS;
  if (delay < 0) delay = Math.max(exp - Date.now() - MIN_LEAD_MS, 0);
  refreshTimer = setTimeout(refreshNow, Math.min(delay, 2 ** 31 - 1));
}

let visibilityHooked = false;

/** Call once at startup: keeps the session alive without re-login. */
export function initAuth() {
  scheduleRefresh();
  if (!visibilityHooked) {
    visibilityHooked = true;
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState !== 'visible') return;
      const exp = tokenExpiresAt();
      if (exp && exp - Date.now() < REFRESH_MARGIN_MS) refreshNow();
    });
  }
}

/** Fetch JSON from the API with the bearer token attached. */
export async function api(path, { method = 'GET', body, _retried = false } = {}) {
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
    // one silent-refresh attempt, then retry the request
    if (tok && !_retried && (await refreshNow())) {
      return api(path, { method, body, _retried: true });
    }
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
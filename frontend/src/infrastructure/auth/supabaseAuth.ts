/**
 * Lightweight, zero-dependency Supabase Auth (GoTrue REST) + Session API Key manager.
 *
 * Security notes:
 * - Only uses `VITE_SUPABASE_PUBLISHABLE_KEY` (never `service_role`).
 * - Backend still verifies every JWT server-side against Supabase Auth and `OWNER_EMAILS`.
 * - Manual `API_AUTH_TOKEN` login is kept in `sessionStorage` (tab-scoped) and never in `VITE_*`.
 */

const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL as string | undefined)?.replace(/\/+$/, '') || '';
const SUPABASE_KEY = (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string | undefined)?.trim() || '';

const SUPABASE_STORAGE_KEY = 'patchops_supabase_session';
const API_KEY_SESSION_KEY = 'patchops_session_api_key';

export interface StoredSupabaseSession {
  access_token: string;
  refresh_token: string;
  expires_at: number; // unix seconds
  email?: string;
}

export function isSupabaseClientConfigured(): boolean {
  return Boolean(SUPABASE_URL && SUPABASE_KEY);
}

function readStoredSession(): StoredSupabaseSession | null {
  try {
    const raw = localStorage.getItem(SUPABASE_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredSupabaseSession;
    if (!parsed?.access_token) return null;
    return parsed;
  } catch {
    return null;
  }
}

function writeStoredSession(session: StoredSupabaseSession | null): void {
  try {
    if (!session) {
      localStorage.removeItem(SUPABASE_STORAGE_KEY);
    } else {
      localStorage.setItem(SUPABASE_STORAGE_KEY, JSON.stringify(session));
    }
  } catch {
    // Ignore storage write errors
  }
}

export function consumeMagicLinkHash(): StoredSupabaseSession | null {
  if (typeof window === 'undefined' || !window.location.hash.includes('access_token=')) {
    return null;
  }
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ''));
  const accessToken = params.get('access_token');
  const refreshToken = params.get('refresh_token') || '';
  const expiresIn = Number(params.get('expires_in') || '3600');
  if (!accessToken) return null;

  const session: StoredSupabaseSession = {
    access_token: accessToken,
    refresh_token: refreshToken,
    expires_at: Math.floor(Date.now() / 1000) + (Number.isFinite(expiresIn) ? expiresIn : 3600),
  };
  writeStoredSession(session);
  window.history.replaceState(null, '', window.location.pathname + window.location.search);
  return session;
}

export function setSessionApiKey(token: string | null): void {
  try {
    if (!token) {
      sessionStorage.removeItem(API_KEY_SESSION_KEY);
    } else {
      sessionStorage.setItem(API_KEY_SESSION_KEY, token.trim());
    }
  } catch {
    // Ignore sessionStorage errors
  }
}

export function getSessionApiKey(): string | null {
  try {
    return sessionStorage.getItem(API_KEY_SESSION_KEY);
  } catch {
    return null;
  }
}

export function getSyncAccessToken(): string | null {
  const session = readStoredSession();
  if (session?.access_token) return session.access_token;
  return getSessionApiKey();
}

let refreshPromise: Promise<string | null> | null = null;

async function refreshSupabaseSession(refreshToken: string): Promise<string | null> {
  if (!isSupabaseClientConfigured() || !refreshToken) {
    writeStoredSession(null);
    return null;
  }
  const resp = await fetch(`${SUPABASE_URL}/auth/v1/token?grant_type=refresh_token`, {
    method: 'POST',
    headers: {
      apikey: SUPABASE_KEY,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
  if (!resp.ok) {
    writeStoredSession(null);
    return null;
  }
  const data = await resp.json();
  const next: StoredSupabaseSession = {
    access_token: data.access_token,
    refresh_token: data.refresh_token || refreshToken,
    expires_at: Math.floor(Date.now() / 1000) + Number(data.expires_in || 3600),
    email: data.user?.email,
  };
  writeStoredSession(next);
  return next.access_token;
}

export async function getValidAccessToken(): Promise<string | null> {
  const session = readStoredSession();
  if (session) {
    const now = Math.floor(Date.now() / 1000);
    if (session.expires_at - now > 60) {
      return session.access_token;
    }
    if (session.refresh_token) {
      if (!refreshPromise) {
        refreshPromise = refreshSupabaseSession(session.refresh_token).finally(() => {
          refreshPromise = null;
        });
      }
      return refreshPromise;
    }
  }
  return getSessionApiKey();
}

export async function signInWithSupabasePassword(email: string, password: string): Promise<StoredSupabaseSession> {
  if (!isSupabaseClientConfigured()) {
    throw new Error('SUPABASE_ENV_MISSING');
  }
  const resp = await fetch(`${SUPABASE_URL}/auth/v1/token?grant_type=password`, {
    method: 'POST',
    headers: {
      apikey: SUPABASE_KEY,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ email: email.trim(), password }),
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok || !data.access_token) {
    const msg = data.msg || data.error_description || data.error || 'Login failed';
    throw new Error(String(msg));
  }
  const session: StoredSupabaseSession = {
    access_token: data.access_token,
    refresh_token: data.refresh_token || '',
    expires_at: Math.floor(Date.now() / 1000) + Number(data.expires_in || 3600),
    email: data.user?.email || email.trim(),
  };
  setSessionApiKey(null);
  writeStoredSession(session);
  return session;
}

export async function sendSupabaseMagicLink(email: string): Promise<void> {
  if (!isSupabaseClientConfigured()) {
    throw new Error('SUPABASE_ENV_MISSING');
  }
  const redirectTo = typeof window !== 'undefined' ? window.location.origin : undefined;
  const resp = await fetch(`${SUPABASE_URL}/auth/v1/otp`, {
    method: 'POST',
    headers: {
      apikey: SUPABASE_KEY,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      email: email.trim(),
      create_user: false,
      ...(redirectTo ? { options: { emailRedirectTo: redirectTo } } : {}),
    }),
  });
  if (!resp.ok) {
    const data = await resp.json().catch(() => ({}));
    const msg = data.msg || data.error_description || data.error || 'Failed to send magic link';
    throw new Error(String(msg));
  }
}

export async function clearAllAuthSessions(): Promise<void> {
  const session = readStoredSession();
  writeStoredSession(null);
  setSessionApiKey(null);
  if (session?.access_token && isSupabaseClientConfigured()) {
    try {
      await fetch(`${SUPABASE_URL}/auth/v1/logout`, {
        method: 'POST',
        headers: {
          apikey: SUPABASE_KEY,
          Authorization: `Bearer ${session.access_token}`,
        },
      });
    } catch {
      // Best-effort remote logout
    }
  }
}

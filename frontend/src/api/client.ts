import createClient from 'openapi-fetch';
import { create } from 'zustand';
import type { components, paths } from './schema';

export type Schemas = components['schemas'];

/** RFC 9457 problem+json from the API, mapped to a typed error. */
export class ApiError extends Error {
  status: number;
  code: string;
  fieldErrors: { field: string; message: string }[];
  constructor(status: number, code: string, detail: string, fieldErrors: { field: string; message: string }[] = []) {
    super(detail);
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
  }
}

export async function toApiError(response: Response): Promise<ApiError> {
  let body: { code?: string; detail?: string; errors?: { field: string; message: string }[] } = {};
  try {
    body = await response.clone().json();
  } catch {
    /* not JSON */
  }
  return new ApiError(response.status, body.code ?? `http_${response.status}`, body.detail ?? response.statusText, body.errors ?? []);
}

// ---------- Access token: memory only (never localStorage/sessionStorage) ----------

let accessToken: string | null = null;
type AuthListener = (token: string | null) => void;
const listeners = new Set<AuthListener>();

export const getAccessToken = () => accessToken;
export function setAccessToken(token: string | null) {
  accessToken = token;
  for (const l of listeners) l(token);
}
export function onAccessTokenChange(l: AuthListener) {
  listeners.add(l);
  return () => listeners.delete(l);
}

// ---------- Cold-start banner state (Render/Neon free tier wake-up) ----------

export const useNetwork = create<{ waking: boolean; set: (waking: boolean) => void }>()((set) => ({
  waking: false,
  set: (waking) => set({ waking }),
}));
let slowPending = 0;
const SLOW_MS = 3000;

// ---------- Refresh: single flight ----------

export type AuthPayload = Schemas['AuthResponse'];
let refreshing: Promise<AuthPayload | null> | null = null;

export function refreshSession(baseFetch: typeof fetch = fetch): Promise<AuthPayload | null> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const res = await baseFetch('/api/v1/auth/refresh', { method: 'POST', credentials: 'same-origin' });
        if (!res.ok) {
          setAccessToken(null);
          return null;
        }
        const body = (await res.json()) as AuthPayload;
        setAccessToken(body.accessToken);
        return body;
      } catch {
        return null;
      } finally {
        refreshing = null;
      }
    })();
  }
  return refreshing;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * fetch wrapper: attaches the bearer token, refreshes once on 401 (single flight) and retries,
 * retries idempotent GETs on network errors with backoff (cold starts), flags slow requests.
 */
export function createAuthFetch(baseFetch: typeof fetch = (...a) => fetch(...a)) {
  return async function authFetch(input: Request): Promise<Response> {
    const isAuthCall = new URL(input.url, 'http://x').pathname.startsWith('/api/v1/auth/');
    const send = async (req: Request) => {
      const headers = new Headers(req.headers);
      if (accessToken && !headers.has('Authorization')) headers.set('Authorization', `Bearer ${accessToken}`);
      const attempts = req.method === 'GET' ? 4 : 1;
      for (let i = 0; ; i++) {
        try {
          return await baseFetch(new Request(req.clone(), { headers, credentials: 'same-origin' }));
        } catch (err) {
          if (i + 1 >= attempts) throw err;
          await sleep(500 * 2 ** i);
        }
      }
    };
    let slow = false;
    const timer = setTimeout(() => {
      slow = true;
      slowPending++;
      useNetwork.getState().set(true);
    }, SLOW_MS);
    try {
      const retryCopy = input.clone();
      let res = await send(input);
      if (res.status === 401 && !isAuthCall && accessToken !== null) {
        const refreshed = await refreshSession(baseFetch);
        if (refreshed) res = await send(retryCopy);
      }
      return res;
    } finally {
      clearTimeout(timer);
      if (slow && --slowPending === 0) useNetwork.getState().set(false);
    }
  };
}

export const api = createClient<paths>({ baseUrl: '', fetch: createAuthFetch() });

/** Unwrap an openapi-fetch result: data or a thrown ApiError. */
export async function unwrap<T>(p: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const { data, error, response } = await p;
  if (error !== undefined || !response.ok) throw await toApiError(response);
  return data as T;
}

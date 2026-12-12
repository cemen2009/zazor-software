import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, onAccessTokenChange, refreshSession, setAccessToken, toApiError, type AuthPayload, type Schemas } from './client';

export type Me = Schemas['MeResponse'];
type Status = 'loading' | 'anonymous' | 'authenticated';

interface AuthState {
  status: Status;
  me: Me | null;
  /** Set when an authenticated session ended on its own (refresh failed). */
  expired: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, displayName?: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

async function authPost(path: string, body?: unknown): Promise<AuthPayload> {
  const res = await fetch(path, {
    method: 'POST',
    credentials: 'same-origin',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw await toApiError(res);
  return (await res.json()) as AuthPayload;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState<Status>('loading');
  const [me, setMe] = useState<Me | null>(null);
  const [expired, setExpired] = useState(false);

  const accept = useCallback((payload: AuthPayload) => {
    setAccessToken(payload.accessToken);
    setMe(payload.user);
    setExpired(false);
    setStatus('authenticated');
  }, []);

  // Restore the session from the httpOnly refresh cookie on load.
  useEffect(() => {
    let alive = true;
    void refreshSession().then((payload) => {
      if (!alive) return;
      if (payload) accept(payload);
      else setStatus('anonymous');
    });
    return () => {
      alive = false;
    };
  }, [accept]);

  // A failed refresh while signed in clears the token: show the login screen.
  useEffect(() => {
    const off = onAccessTokenChange((token) => {
        if (token === null) {
          setStatus((prev) => {
            if (prev === 'authenticated') setExpired(true);
            return 'anonymous';
          });
          setMe(null);
          qc.clear();
        }
      });
    return () => {
      off();
    };
  }, [qc]);

  const value = useMemo<AuthState>(
    () => ({
      status,
      me,
      expired,
      login: async (email, password) => accept(await authPost('/api/v1/auth/login', { email, password })),
      register: async (email, password, displayName) =>
        accept(await authPost('/api/v1/auth/register', { email, password, displayName: displayName || undefined })),
      logout: async () => {
        try {
          await fetch('/api/v1/auth/logout', { method: 'POST', credentials: 'same-origin' });
        } finally {
          setExpired(false);
          setAccessToken(null);
          setStatus('anonymous');
          qc.clear();
        }
      },
    }),
    [status, me, expired, accept, qc],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth outside AuthProvider');
  return ctx;
}

export function useCan(permission: string): boolean {
  const { me } = useAuth();
  return !!me?.permissions.includes(permission);
}

export function useIsAdmin(): boolean {
  const { me } = useAuth();
  return !!me?.permissions.some((p) => p.startsWith('admin:'));
}

export const authErrorText = (err: unknown): string => {
  if (err instanceof ApiError) {
    if (err.status === 401) return 'Невірний email або пароль';
    if (err.code === 'invalid_password') return 'Пароль: від 10 до 128 символів і не збігається з email';
    if (err.status === 409) return 'Такий email уже зареєстровано';
    if (err.status === 403) return 'Реєстрацію тимчасово вимкнено';
    if (err.status === 422) {
      const f = err.fieldErrors[0];
      if (f?.field === 'password') return 'Пароль: від 10 до 128 символів і не збігається з email';
      if (f?.field === 'email') return 'Некоректний email';
      return 'Перевірте поля форми';
    }
    return err.message || 'Помилка сервера';
  }
  return 'Немає зʼєднання з сервером';
};

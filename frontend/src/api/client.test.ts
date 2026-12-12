import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, createAuthFetch, getAccessToken, setAccessToken, toApiError } from './client';
import { money, toCard, toNum } from './convert';

const pathOf = (input: RequestInfo | URL) =>
  typeof input === 'string' ? input : new URL(input instanceof Request ? input.url : input.href).pathname;

const json = (status: number, body: unknown, type = 'application/json') =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': type } });

describe('auth fetch', () => {
  beforeEach(() => setAccessToken('expired-token'));

  it('refreshes once for concurrent 401s and retries each request', async () => {
    let refreshCalls = 0;
    const base = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      const req = input instanceof Request ? input : new Request('http://localhost' + path, init);
      if (path === '/api/v1/auth/refresh') {
        refreshCalls++;
        await new Promise((r) => setTimeout(r, 5));
        return json(200, { accessToken: 'fresh-token', tokenType: 'bearer', expiresIn: 900, user: {} });
      }
      return req.headers.get('Authorization') === 'Bearer fresh-token' ? json(200, { ok: path }) : json(401, { code: 'unauthorized' });
    });
    const authFetch = createAuthFetch(base as unknown as typeof fetch);
    const results = await Promise.all(
      ['/api/v1/cards', '/api/v1/deals', '/api/v1/settings'].map((p) => authFetch(new Request(`http://localhost${p}`))),
    );
    expect(results.map((r) => r.status)).toEqual([200, 200, 200]);
    expect(refreshCalls).toBe(1);
    expect(getAccessToken()).toBe('fresh-token');
  });

  it('gives up (and clears the token) when refresh fails', async () => {
    const base = vi.fn(async (input: RequestInfo | URL) => {
      return pathOf(input) === '/api/v1/auth/refresh' ? json(401, {}) : json(401, { code: 'unauthorized' });
    });
    const res = await createAuthFetch(base as unknown as typeof fetch)(new Request('http://localhost/api/v1/cards'));
    expect(res.status).toBe(401);
    expect(getAccessToken()).toBeNull();
  });

  it('never stores tokens in web storage', () => {
    setAccessToken('secret-token');
    const storages = [globalThis.localStorage, globalThis.sessionStorage].filter(Boolean);
    for (const s of storages) for (let i = 0; i < s.length; i++) expect(s.getItem(s.key(i)!)).not.toContain('secret-token');
  });
});

describe('error and number boundaries', () => {
  it('maps problem+json to ApiError with field errors', async () => {
    const err = await toApiError(
      json(
        422,
        { type: 'about:blank', title: 'x', status: 422, detail: 'Request validation failed', code: 'validation_error', errors: [{ field: 'uahAmount', message: 'bad' }] },
        'application/problem+json',
      ),
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(422);
    expect(err.code).toBe('validation_error');
    expect(err.fieldErrors).toEqual([{ field: 'uahAmount', message: 'bad' }]);
  });

  it('falls back for non-JSON errors', async () => {
    const err = await toApiError(new Response('oops', { status: 502, statusText: 'Bad Gateway' }));
    expect(err.code).toBe('http_502');
  });

  it('converts decimal strings only at the boundary', () => {
    expect(toNum('0.0000000000')).toBe(0);
    expect(toNum('30000.50')).toBe(30000.5);
    expect(money(1234.5)).toBe('1234.50');
    const card = toCard({
      id: 'c', bank: 'Монобанк', nickname: null, last4: '1234', isFop: false, status: 'active', blockReason: null,
      frozenAmount: '10.00', frozenReason: null, maxSingle: null, defaultFeePct: '0.0800', defaultFeeFixed: '0.00',
      notes: null, version: 1, createdAt: '2025-01-01T00:00:00Z',
      limitGroup: { id: 'g', kind: 'bank', bank: 'Монобанк', dailyLimit: '1000.00', monthlyLimit: '0.00', dailyOps: 1, monthlyOps: 0, warnPct: 70, version: 1 },
      balance: '99.90', tone: 'pos',
      usage: { day: { turnover: '10.00', ops: 1 }, month: { turnover: '10.00', ops: 1 }, tones: { dayTurnover: 'pos', monthTurnover: 'none', dayOps: 'neg', monthOps: 'none' } },
    });
    expect(card.balance).toBe(99.9);
    expect(card.frozen).toBe(10);
    expect(card.dailyLimit).toBe(1000);
    expect(card.tones.dayOps).toBe('neg');
  });
});

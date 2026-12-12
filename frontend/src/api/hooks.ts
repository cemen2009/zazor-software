import { QueryClient, useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, unwrap, type Schemas } from './client';
import {
  fromSettings,
  toBalances,
  toCard,
  toDeal,
  toDerived,
  toExpense,
  toSettings,
  toStats,
  type CardVM,
  type SettingsVM,
} from './convert';

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: false,
        retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2,
      },
    },
  });
}

/** Anything that can change money/limits/stats. Settings and `me` are kept. */
export function invalidateDomain(qc: QueryClient) {
  for (const key of ['cards', 'balances', 'stats', 'series', 'deals', 'deal', 'plans', 'warmup', 'expenses', 'admin']) {
    void qc.invalidateQueries({ queryKey: [key] });
  }
}

const etag = (version: number) => `"${version}"`;

// ---------- Settings ----------

export function useSettings() {
  return useQuery({
    queryKey: ['settings'],
    queryFn: async () => toSettings(await unwrap(api.GET('/api/v1/settings'))),
  });
}

export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (next: SettingsVM) => toSettings(await unwrap(api.PUT('/api/v1/settings', { body: fromSettings(next) }))),
    onMutate: async (next) => {
      await qc.cancelQueries({ queryKey: ['settings'] });
      const prev = qc.getQueryData<SettingsVM>(['settings']);
      qc.setQueryData(['settings'], next);
      return { prev };
    },
    onError: (_e, _v, ctx) => ctx?.prev && qc.setQueryData(['settings'], ctx.prev),
    onSuccess: (data) => {
      qc.setQueryData(['settings'], data);
      invalidateDomain(qc); // turnover mode / rate change usage, fact and capital
    },
  });
}

// ---------- Cards ----------

export function useCards(includeArchived = true) {
  return useQuery({
    queryKey: ['cards', includeArchived],
    queryFn: async () =>
      (await unwrap(api.GET('/api/v1/cards', { params: { query: { includeArchived } } }))).map(toCard),
  });
}

export type CardCreateBody = Schemas['CardCreate'];
export type CardPatchBody = Schemas['CardPatch'];
export type LimitPatchBody = Schemas['LimitGroupPatch'];

export function useCardMutations() {
  const qc = useQueryClient();
  const done = () => invalidateDomain(qc);
  return {
    create: useMutation({
      mutationFn: async (body: CardCreateBody) => toCard(await unwrap(api.POST('/api/v1/cards', { body }))),
      onSuccess: done,
    }),
    patch: useMutation({
      mutationFn: async ({ card, body }: { card: CardVM; body: CardPatchBody }) =>
        toCard(
          await unwrap(
            api.PATCH('/api/v1/cards/{card_id}', {
              params: { path: { card_id: card.id }, header: { 'If-Match': etag(card.version) } },
              body,
            }),
          ),
        ),
      onSuccess: done,
    }),
    patchGroup: useMutation({
      mutationFn: async ({ card, body }: { card: CardVM; body: LimitPatchBody }) =>
        unwrap(
          api.PATCH('/api/v1/limit-groups/{group_id}', {
            params: { path: { group_id: card.limitGroupId }, header: { 'If-Match': etag(card.groupVersion) } },
            body,
          }),
        ),
      onSuccess: done,
    }),
    setBalance: useMutation({
      mutationFn: async ({ card, amount }: { card: CardVM; amount: string }) =>
        toCard(
          await unwrap(
            api.PUT('/api/v1/cards/{card_id}/balance', {
              params: { path: { card_id: card.id }, header: { 'If-Match': etag(card.version) } },
              body: { amount },
            }),
          ),
        ),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: async (card: CardVM) =>
        unwrap(
          api.DELETE('/api/v1/cards/{card_id}', {
            params: { path: { card_id: card.id }, header: { 'If-Match': etag(card.version) } },
          }),
        ),
      onSuccess: done,
    }),
  };
}

// ---------- Balances & stats ----------

export function useBalances() {
  return useQuery({
    queryKey: ['balances'],
    queryFn: async () => toBalances(await unwrap(api.GET('/api/v1/balances'))),
  });
}

export function useSetExchangeBalance() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ platform, usdt }: { platform: string; usdt: string }) =>
      toBalances(await unwrap(api.PUT('/api/v1/balances/exchanges/{platform}', { params: { path: { platform } }, body: { usdt } }))),
    onSuccess: (data) => qc.setQueryData(['balances'], data),
  });
}

export type Period = 'today' | 'yesterday' | '7d' | '30d' | 'month' | 'all';
export const PERIODS: { value: Period; label: string }[] = [
  { value: 'today', label: 'Сьогодні' },
  { value: 'yesterday', label: 'Вчора' },
  { value: '7d', label: '7 днів' },
  { value: '30d', label: '30 днів' },
  { value: 'month', label: 'Місяць' },
  { value: 'all', label: 'Весь час' },
];

export function useStats(period: Period, compare = false) {
  return useQuery({
    queryKey: ['stats', period, compare],
    queryFn: async () => {
      const body = await unwrap(api.GET('/api/v1/stats', { params: { query: { period, compare } } }));
      return { current: toStats(body.current), previous: body.previous ? toStats(body.previous) : null };
    },
  });
}

export function useStatsSeries(from: string, to: string) {
  return useQuery({
    queryKey: ['series', from, to],
    queryFn: async () =>
      (await unwrap(api.GET('/api/v1/stats/series', { params: { query: { from, to } } }))).items.map(toStats),
  });
}

// ---------- Deals ----------

export interface DealFilters {
  period?: Period;
  direction?: 'sell' | 'buy';
  platform?: string;
  settlement?: 'cards' | 'transit';
  cardId?: string;
  q?: string;
}

export function useDeals(filters: DealFilters, limit = 25) {
  return useInfiniteQuery({
    queryKey: ['deals', filters, limit],
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) => {
      const body = await unwrap(
        api.GET('/api/v1/deals', { params: { query: { ...filters, limit, cursor: pageParam } } }),
      );
      return { items: body.items.map(toDeal), nextCursor: body.nextCursor, summary: body.summary };
    },
    getNextPageParam: (last) => last.nextCursor ?? undefined,
  });
}

/** Every deal of a filtered set (for CSV export), page by page. */
export async function fetchAllDeals(filters: DealFilters) {
  const all = [];
  let cursor: string | undefined;
  do {
    const body = await unwrap(api.GET('/api/v1/deals', { params: { query: { ...filters, limit: 200, cursor } } }));
    all.push(...body.items.map(toDeal));
    cursor = body.nextCursor ?? undefined;
  } while (cursor);
  return all;
}

export function useDeal(id: string | undefined) {
  return useQuery({
    queryKey: ['deal', id],
    enabled: !!id,
    queryFn: async () => toDeal(await unwrap(api.GET('/api/v1/deals/{deal_id}', { params: { path: { deal_id: id! } } }))),
  });
}

export type DealBody = Schemas['DealCreate'];

export async function previewDeal(body: DealBody, excludeDealId?: string, signal?: AbortSignal) {
  return toDerived(
    await unwrap(
      api.POST('/api/v1/deals/preview', { body, params: { query: excludeDealId ? { excludeDealId } : {} }, signal }),
    ),
  );
}

export function useDealMutations() {
  const qc = useQueryClient();
  const done = () => invalidateDomain(qc);
  return {
    create: useMutation({
      mutationFn: async ({ body, idempotencyKey }: { body: DealBody; idempotencyKey: string }) =>
        toDeal(await unwrap(api.POST('/api/v1/deals', { body, params: { header: { 'Idempotency-Key': idempotencyKey } } }))),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: async ({ id, version, body }: { id: string; version: number; body: Schemas['DealPatch'] }) =>
        toDeal(
          await unwrap(
            api.PATCH('/api/v1/deals/{deal_id}', { params: { path: { deal_id: id }, header: { 'If-Match': etag(version) } }, body }),
          ),
        ),
      onSuccess: done,
    }),
    voidDeal: useMutation({
      mutationFn: async ({ id, version }: { id: string; version: number }) =>
        toDeal(await unwrap(api.POST('/api/v1/deals/{deal_id}/void', { params: { path: { deal_id: id }, header: { 'If-Match': etag(version) } } }))),
      onSuccess: done,
    }),
    restore: useMutation({
      mutationFn: async ({ id, version }: { id: string; version: number }) =>
        toDeal(await unwrap(api.POST('/api/v1/deals/{deal_id}/restore', { params: { path: { deal_id: id }, header: { 'If-Match': etag(version) } } }))),
      onSuccess: done,
    }),
  };
}

// ---------- Expenses ----------

export function useExpenses() {
  return useQuery({
    queryKey: ['expenses'],
    queryFn: async () => (await unwrap(api.GET('/api/v1/expenses'))).map(toExpense),
  });
}

export function useExpenseMutations() {
  const qc = useQueryClient();
  const done = () => invalidateDomain(qc);
  return {
    create: useMutation({
      mutationFn: async (body: Schemas['ExpenseCreate']) => toExpense(await unwrap(api.POST('/api/v1/expenses', { body }))),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: async (id: string) => unwrap(api.DELETE('/api/v1/expenses/{expense_id}', { params: { path: { expense_id: id } } })),
      onSuccess: done,
    }),
  };
}

// ---------- Data import / export ----------

export async function exportData() {
  return unwrap(api.GET('/api/v1/export'));
}

export async function importLegacy(file: string, opts: { dryRun: boolean; replace: boolean }) {
  return unwrap(
    api.POST('/api/v1/import/legacy', {
      params: { query: { dryRun: opts.dryRun, replace: opts.replace } },
      body: {} as Record<string, never>,
      bodySerializer: () => file,
      headers: { 'Content-Type': 'application/json' },
    }),
  );
}

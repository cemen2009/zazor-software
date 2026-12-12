/** Planner & warmup data: server cells + optimistic edits through CellEngine (TASKS T4.7). */
import { useQuery, type QueryClient } from '@tanstack/react-query';
import { api, unwrap } from './client';
import { CellEngine } from './cells';
import { money, planKey, toExpense, toNum, type CardVM, type ExpenseVM, type PlanCellVM } from './convert';
import { invalidateDomain } from './hooks';

let qc: QueryClient | null = null;
let notify: (text: string) => void = () => {};

/** Called once from the app root: engines live outside React (they outlive page mounts). */
export function bindGrid(client: QueryClient, toast: (text: string) => void) {
  qc = client;
  notify = toast;
}

const pad = (n: number) => String(n).padStart(2, '0');
export const monthStart = (key: string) => `${key.slice(0, 7)}-01`;
export function nextMonthStart(key: string) {
  const [y, m] = key.slice(0, 7).split('-').map(Number);
  return m === 12 ? `${y + 1}-01-01` : `${y}-${pad(m + 1)}-01`;
}

// ---------- Planner ----------

export interface PlannerData {
  cells: Record<string, PlanCellVM>;
  fact: Record<string, number>;
  groupUsage: Record<string, { turnover: number; ops: number }>;
}

const planQueryKey = (from: string) => ['plans', from] as const;

async function loadPlans(from: string): Promise<PlannerData> {
  const body = await unwrap(api.GET('/api/v1/plans', { params: { query: { from, to: nextMonthStart(from) } } }));
  const cells: Record<string, PlanCellVM> = {};
  for (const c of body.cells) {
    cells[planKey(c.date, c.cardId)] = { amount: toNum(c.amount), ...(c.comment ? { comment: c.comment } : {}), ...(c.done ? { done: true } : {}) };
  }
  const fact: Record<string, number> = {};
  for (const f of body.fact) fact[planKey(f.date, f.cardId)] = toNum(f.amount);
  const groupUsage: PlannerData['groupUsage'] = {};
  for (const g of body.groupUsage) groupUsage[g.limitGroupId] = { turnover: toNum(g.turnover), ops: g.ops };
  return { cells, fact, groupUsage };
}

export const planEngine = new CellEngine<PlanCellVM>({
  read: (key) => qc?.getQueryData<PlannerData>(planQueryKey(monthStart(key)))?.cells[key] ?? null,
  write: (key, value) => {
    qc?.setQueryData<PlannerData>(planQueryKey(monthStart(key)), (old) => {
      if (!old) return old;
      const cells = { ...old.cells };
      if (value) cells[key] = value;
      else delete cells[key];
      return { ...old, cells };
    });
  },
  flush: async (changes) => {
    const body = [...changes].map(([key, cell]) => {
      const [date, cardId] = key.split('|');
      return {
        date,
        cardId,
        cell: cell ? { amount: money(cell.amount), comment: cell.comment || null, done: !!cell.done } : null,
      };
    });
    await unwrap(api.PUT('/api/v1/plans/cells', { body }));
  },
  onError: () => notify('Не вдалося зберегти план — зміни скасовано'),
});

const cleanCell = (c: PlanCellVM | null): PlanCellVM | null => {
  if (!c) return null;
  if (!c.amount && !c.comment) return null;
  const out: PlanCellVM = { amount: c.amount };
  if (c.comment) out.comment = c.comment;
  if (c.done) out.done = true;
  return out;
};

export function usePlanner(month: string) {
  const from = monthStart(month);
  const query = useQuery({ queryKey: planQueryKey(from), queryFn: () => loadPlans(from) });
  const data = query.data ?? { cells: {}, fact: {}, groupUsage: {} };
  return {
    ...query,
    plans: data.cells,
    fact: data.fact,
    groupUsage: data.groupUsage,
    setPlan: (date: string, cardId: string, patch: Partial<PlanCellVM> | null) => {
      const key = planKey(date, cardId);
      const current = planEngine.current(key);
      const next = patch === null ? null : cleanCell({ ...(current ?? { amount: 0 }), ...patch } as PlanCellVM);
      planEngine.apply({ [key]: next });
    },
    setPlans: (cells: Record<string, PlanCellVM | null>) => {
      const cleaned: Record<string, PlanCellVM | null> = {};
      for (const [k, v] of Object.entries(cells)) cleaned[k] = cleanCell(v);
      planEngine.apply(cleaned);
    },
  };
}

// ---------- Warmup ----------

export interface WarmVal {
  amount: number;
  category: ExpenseVM['category'];
  note: string;
  cardId: string;
}

export interface WarmupData {
  expenses: ExpenseVM[];
  notes: Record<string, string>;
}

const WARMUP_KEY = ['warmup'] as const;

async function loadWarmup(): Promise<WarmupData> {
  const body = await unwrap(api.GET('/api/v1/warmup'));
  const notes: Record<string, string> = {};
  for (const n of body.notes) notes[n.date] = n.note;
  return { expenses: body.expenses.map(toExpense), notes };
}

const warmCache = () => qc?.getQueryData<WarmupData>(WARMUP_KEY);
const afterWarmFlush = (engine: { busy: boolean }) => {
  if (!qc) return;
  invalidateDomain(qc); // balances, stats and card data depend on expenses
  if (engine.busy) void qc.cancelQueries({ queryKey: WARMUP_KEY });
};

export const warmEngine: CellEngine<WarmVal> = new CellEngine<WarmVal>({
  read: (key) => {
    const [date, bank] = key.split('|');
    const rows = (warmCache()?.expenses ?? []).filter((e) => e.date === date && e.bank === bank);
    if (!rows.length) return null;
    return {
      amount: Math.round(rows.reduce((s, e) => s + e.amount, 0) * 100) / 100,
      category: rows[0].category,
      note: rows.map((e) => e.note).filter(Boolean).join('; '),
      cardId: rows[0].cardId,
    };
  },
  write: (key, value) => {
    const [date, bank] = key.split('|');
    qc?.setQueryData<WarmupData>(WARMUP_KEY, (old) => {
      if (!old) return old;
      const keep = old.expenses.filter((e) => !(e.date === date && e.bank === bank));
      if (value)
        keep.push({ id: `local:${key}`, date, bank, cardId: value.cardId, category: value.category, amount: value.amount, note: value.note, postedAt: new Date().toISOString() });
      return { ...old, expenses: keep };
    });
  },
  flush: async (changes) => {
    const body = [...changes].map(([key, v]) => {
      const [date, bank] = key.split('|');
      return v
        ? { date, bank, amount: money(v.amount), category: v.category, note: v.note || null, cardId: v.cardId || null }
        : { date, bank, amount: null };
    });
    await unwrap(api.PUT('/api/v1/warmup/cells', { body }));
  },
  onFlushed: () => afterWarmFlush(warmEngine),
  onError: () => notify('Не вдалося зберегти прогрів — зміни скасовано'),
});

export const noteEngine: CellEngine<string> = new CellEngine<string>({
  read: (date) => warmCache()?.notes[date] ?? null,
  write: (date, value) =>
    qc?.setQueryData<WarmupData>(WARMUP_KEY, (old) => {
      if (!old) return old;
      const notes = { ...old.notes };
      if (value) notes[date] = value;
      else delete notes[date];
      return { ...old, notes };
    }),
  flush: async (changes) => {
    for (const [date, note] of changes) {
      await unwrap(api.PUT('/api/v1/warmup/notes/{day}', { params: { path: { day: date } }, body: { note: note ?? '' } }));
    }
  },
  onError: () => notify('Не вдалося зберегти призначення — зміни скасовано'),
});

export function useWarmup(cards: CardVM[]) {
  const query = useQuery({ queryKey: WARMUP_KEY, queryFn: loadWarmup });
  const data = query.data ?? { expenses: [], notes: {} };
  return {
    ...query,
    expenses: data.expenses,
    warmNotes: data.notes,
    setWarmBank: (
      date: string,
      bank: string,
      patch: { amount: number | null; category?: WarmVal['category']; note?: string; cardId?: string },
    ) => {
      const key = `${date}|${bank}`;
      if (patch.amount === null || patch.amount < 0) {
        warmEngine.apply({ [key]: null });
        return;
      }
      const current = warmEngine.current(key);
      const bankCards = cards.filter((c) => c.bank === bank && !c.isFop);
      const fallback = (bankCards.find((c) => c.status === 'active') ?? bankCards[0])?.id ?? '';
      warmEngine.apply({
        [key]: {
          amount: patch.amount,
          category: patch.category ?? current?.category ?? 'other',
          note: patch.note ?? current?.note ?? '',
          cardId: patch.cardId !== undefined ? patch.cardId : current?.cardId ?? fallback,
        },
      });
    },
    setWarmNote: (date: string, note: string) => noteEngine.apply({ [date]: note.trim() ? note : null }),
  };
}

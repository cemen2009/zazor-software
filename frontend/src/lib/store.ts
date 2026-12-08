import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { Card, DataState, Deal, Expense, ExpenseCategory, PlanCell, Settings } from './types';
import { uid } from './format';
import { canonicalBank } from './banks';

/** Угоди без часу внесення (з попередніх версій): вважаємо внесеними зараз, щоб вони змінили баланси карток. */
const migrateDeals = (deals: Deal[] | undefined) => {
  const now = new Date().toISOString();
  return (deals ?? []).map((d) => (d.createdAt ? d : { ...d, createdAt: now }));
};

/** Банк, до якого належить витрата на прогрів. */
export const expenseBank = (e: Expense, cards: Card[]) =>
  canonicalBank(e.bank ?? cards.find((c) => c.id === e.cardId)?.bank ?? '');

const LIMIT_KEYS = ['dailyLimit', 'monthlyLimit', 'dailyOps', 'monthlyOps', 'warnPct'] as const;

/** Нормалізує назви банків і робить ліміти спільними для звичайних карток банку (ФОП не чіпаємо). */
const migrateCards = (cards: Card[] | undefined) => {
  const list = (cards ?? []).map((c) => ({ ...c, bank: canonicalBank(c.bank) }));
  const lead = new Map<string, Card>();
  for (const c of list) if (!c.isFop && c.status !== 'archived' && !lead.has(c.bank)) lead.set(c.bank, c);
  for (const c of list) if (!c.isFop && !lead.has(c.bank)) lead.set(c.bank, c);
  return list.map((c) => {
    if (c.isFop) return c;
    const l = lead.get(c.bank)!;
    const patch: Partial<Card> = {};
    for (const k of LIMIT_KEYS) patch[k] = l[k];
    return { ...c, ...patch };
  });
};

export const DEFAULT_SETTINGS: Settings = {
  usdtRate: 41.65,
  startCapital: 0,
  turnoverMode: 'out',
  makerPct: 0.08,
  takerUsdt: 0.07,
  platforms: ['Binance', 'Bybit', 'OKX'],
  exchangeBalances: {},
  theme: 'light',
};

export const planKey = (date: string, cardId: string) => `${date}|${cardId}`;

interface Actions {
  addCard: (c: Omit<Card, 'id' | 'createdAt'>) => string;
  updateCard: (id: string, patch: Partial<Card>) => void;
  deleteCard: (id: string) => void;
  saveDeal: (d: Omit<Deal, 'id'> & { id?: string }) => string;
  deleteDeal: (id: string) => void;
  addExpense: (e: Omit<Expense, 'id'>) => void;
  deleteExpense: (id: string) => void;
  setPlan: (date: string, cardId: string, patch: Partial<PlanCell> | null) => void;
  setPlans: (cells: Record<string, PlanCell | null>) => void;
  /** Задати суму прогріву картки за день (замінює витрати цього дня по картці). */
  setWarm: (date: string, cardId: string, patch: { amount: number | null; category?: ExpenseCategory; note?: string }) => void;
  /** Прогрів банку за день: замінює всі витрати цього банку в цей день одним записом. */
  setWarmBank: (date: string, bank: string, patch: { amount: number | null; category?: ExpenseCategory; note?: string; cardId?: string }) => void;
  setWarmNote: (date: string, note: string) => void;
  undo: () => void;
  redo: () => void;
  updateSettings: (patch: Partial<Settings>) => void;
  setExchangeBalance: (platform: string, usdt: number) => void;
  replaceAll: (data: DataState) => void;
}

const empty = (): DataState => ({
  cards: [],
  deals: [],
  expenses: [],
  plans: {},
  warmNotes: {},
  settings: { ...DEFAULT_SETTINGS },
});

function cleanCell(c: PlanCell | null | undefined): PlanCell | null {
  if (!c) return null;
  if (!c.amount && !c.comment) return null;
  return c;
}

// ---------- Історія змін (крок назад / вперед) для плану й прогріву ----------

type Snap = Pick<DataState, 'plans' | 'expenses' | 'warmNotes'>;
interface History {
  past: Snap[];
  future: Snap[];
}
const HISTORY_LIMIT = 100;

export const useData = create<DataState & Actions & { history: History }>()(
  persist(
    (set, get) => {
      /** Запам'ятати поточний стан перед зміною. */
      const remember = () => {
        const { plans, expenses, warmNotes, history } = get();
        set({ history: { past: [...history.past, { plans, expenses, warmNotes }].slice(-HISTORY_LIMIT), future: [] } });
      };
      return {
      ...empty(),
      history: { past: [], future: [] },

      addCard: (c) => {
        const id = uid();
        set((s) => {
          // Ліміти нової картки стають лімітами всього банку
          const limitPatch: Partial<Card> = {};
          for (const k of LIMIT_KEYS) limitPatch[k] = c[k];
          const bank = canonicalBank(c.bank);
          // ФОП має свої ліміти — нічого не синхронізуємо
          const cards = c.isFop ? s.cards : s.cards.map((x) => (!x.isFop && canonicalBank(x.bank) === bank ? { ...x, ...limitPatch } : x));
          return { cards: [...cards, { ...c, id, createdAt: new Date().toISOString() }] };
        });
        return id;
      },
      updateCard: (id, patch) =>
        set((s) => {
          const target = s.cards.find((c) => c.id === id);
          const bank = canonicalBank(patch.bank ?? target?.bank ?? '');
          const isFop = patch.isFop ?? target?.isFop ?? false;
          const limitPatch: Partial<Card> = {};
          if (!isFop) for (const k of LIMIT_KEYS) if (patch[k] !== undefined) limitPatch[k] = patch[k] as number;
          return {
            cards: s.cards.map((c) =>
              c.id === id ? { ...c, ...patch } : !c.isFop && canonicalBank(c.bank) === bank ? { ...c, ...limitPatch } : c,
            ),
          };
        }),
      deleteCard: (id) =>
        set((s) => {
          const plans = { ...s.plans };
          for (const k of Object.keys(plans)) if (k.endsWith(`|${id}`)) delete plans[k];
          return { cards: s.cards.filter((c) => c.id !== id), plans };
        }),

      saveDeal: (d) => {
        const id = d.id ?? uid();
        set((s) => {
          const prev = s.deals.find((x) => x.id === id);
          // Час внесення зберігаємо з першого запису, при редагуванні не змінюємо
          const deal = { ...d, id, createdAt: prev?.createdAt ?? d.createdAt ?? new Date().toISOString() } as Deal;
          const exists = !!prev;
          const deals = exists ? s.deals.map((x) => (x.id === id ? deal : x)) : [...s.deals, deal];
          deals.sort((a, b) => b.ts.localeCompare(a.ts));
          return { deals };
        });
        return id;
      },
      deleteDeal: (id) => set((s) => ({ deals: s.deals.filter((d) => d.id !== id) })),

      addExpense: (e) => {
        remember();
        set((s) => ({ expenses: [...s.expenses, { ...e, id: uid() }] }));
      },
      deleteExpense: (id) => {
        remember();
        set((s) => ({ expenses: s.expenses.filter((e) => e.id !== id) }));
      },
      setWarm: (date, cardId, { amount, category, note }) => {
        const same = get().expenses.filter((e) => e.date === date && e.cardId === cardId);
        const prevNote = same.map((e) => e.note).filter(Boolean).join('; ');
        const prevCat = same[0]?.category ?? 'other';
        remember();
        const rest = get().expenses.filter((e) => !(e.date === date && e.cardId === cardId));
        const next: Expense[] =
          amount !== null && amount >= 0
            ? [{ id: same[0]?.id ?? uid(), date, cardId, amount, category: category ?? prevCat, note: note ?? prevNote }]
            : [];
        set({ expenses: [...rest, ...next] });
      },
      setWarmBank: (date, bank, { amount, category, note, cardId }) => {
        const { cards, expenses } = get();
        const ofBank = (e: Expense) => e.date === date && expenseBank(e, cards) === bank;
        const same = expenses.filter(ofBank);
        const prevNote = same.map((e) => e.note).filter(Boolean).join('; ');
        const prevCat = same[0]?.category ?? 'other';
        const bankCards = cards.filter((c) => canonicalBank(c.bank) === bank && !c.isFop);
        const defaultCard = (bankCards.find((c) => c.status === 'active') ?? bankCards[0])?.id ?? '';
        const card = cardId !== undefined ? cardId : same[0]?.cardId ?? defaultCard;
        remember();
        const rest = get().expenses.filter((e) => !ofBank(e));
        const next: Expense[] =
          amount !== null && amount >= 0
            ? [{ id: same[0]?.id ?? uid(), date, cardId: card, bank, amount, category: category ?? prevCat, note: note ?? prevNote }]
            : [];
        set({ expenses: [...rest, ...next] });
      },
      setWarmNote: (date, note) => {
        if ((get().warmNotes[date] ?? '') === note) return;
        remember();
        const warmNotes = { ...get().warmNotes };
        if (note.trim()) warmNotes[date] = note;
        else delete warmNotes[date];
        set({ warmNotes });
      },
      undo: () => {
        const { history, plans, expenses, warmNotes } = get();
        const prev = history.past[history.past.length - 1];
        if (!prev) return;
        set({ ...prev, history: { past: history.past.slice(0, -1), future: [{ plans, expenses, warmNotes }, ...history.future] } });
      },
      redo: () => {
        const { history, plans, expenses, warmNotes } = get();
        const next = history.future[0];
        if (!next) return;
        set({ ...next, history: { past: [...history.past, { plans, expenses, warmNotes }], future: history.future.slice(1) } });
      },

      setPlan: (date, cardId, patch) => {
        const k = planKey(date, cardId);
        const plans = { ...get().plans };
        const next = patch === null ? null : cleanCell({ ...(plans[k] ?? { amount: 0 }), ...patch } as PlanCell);
        if (JSON.stringify(next) === JSON.stringify(plans[k] ?? null)) return;
        remember();
        if (next) plans[k] = next;
        else delete plans[k];
        set({ plans });
      },
      setPlans: (cells) => {
        if (!Object.keys(cells).length) return;
        remember();
        const plans = { ...get().plans };
        for (const [k, v] of Object.entries(cells)) {
          const c = cleanCell(v);
          if (c) plans[k] = c;
          else delete plans[k];
        }
        set({ plans });
      },

      updateSettings: (patch) => set((s) => ({ settings: { ...s.settings, ...patch } })),
      setExchangeBalance: (platform, usdt) =>
        set((s) => ({
          settings: {
            ...s.settings,
            exchangeBalances: {
              ...s.settings.exchangeBalances,
              [platform]: { base: usdt, setAt: new Date().toISOString() },
            },
          },
        })),

      replaceAll: (data) =>
        set({
          cards: migrateCards(data.cards),
          deals: migrateDeals(data.deals).sort((a, b) => b.ts.localeCompare(a.ts)),
          expenses: data.expenses ?? [],
          plans: data.plans ?? {},
          warmNotes: data.warmNotes ?? {},
          settings: { ...DEFAULT_SETTINGS, ...(data.settings ?? {}) },
          history: { past: [], future: [] },
        }),
      };
    },
    {
      name: 'zazor-data-v1',
      version: 2,
      // v2: ліміти й факт рахуються по списанню з картки (купівля USDT), як у робочій таблиці.
      migrate: (state, version) => {
        const s = (state ?? {}) as Partial<DataState>;
        if (version < 2 && s.settings && s.settings.turnoverMode === 'both') s.settings = { ...s.settings, turnoverMode: 'out' };
        return s as DataState & Actions & { history: History };
      },
      partialize: (s) => ({
        cards: s.cards,
        deals: s.deals,
        expenses: s.expenses,
        plans: s.plans,
        warmNotes: s.warmNotes,
        settings: s.settings,
      }),
      merge: (persisted, current) => {
        const p = (persisted ?? {}) as Partial<DataState>;
        return { ...current, ...p, deals: migrateDeals(p.deals), warmNotes: p.warmNotes ?? {}, cards: migrateCards(p.cards), settings: { ...DEFAULT_SETTINGS, ...(p.settings ?? {}) } };
      },
    },
  ),
);

export const exportData = (): DataState => {
  const { cards, deals, expenses, plans, warmNotes, settings } = useData.getState();
  return { cards, deals, expenses, plans, warmNotes, settings };
};

// ---------- Стан інтерфейсу (не зберігається) ----------

interface Toast {
  id: number;
  text: string;
  undo?: () => void;
}

interface UiState {
  dealForm: { open: boolean; editId?: string };
  openDeal: (editId?: string) => void;
  closeDeal: () => void;
  toasts: Toast[];
  toast: (text: string, undo?: () => void) => void;
  dismiss: (id: number) => void;
}

let toastSeq = 1;
export const useUi = create<UiState>()((set, get) => ({
  dealForm: { open: false },
  openDeal: (editId) => set({ dealForm: { open: true, editId } }),
  closeDeal: () => set({ dealForm: { open: false } }),
  toasts: [],
  toast: (text, undo) => {
    const id = toastSeq++;
    set({ toasts: [...get().toasts, { id, text, undo }] });
    setTimeout(() => get().dismiss(id), 6000);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}));

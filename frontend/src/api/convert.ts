/**
 * The ONE boundary where API decimal strings become numbers for display (DESIGN §11).
 * Components work with these view models and never call Number() on API data themselves.
 */
import type { Schemas } from './client';

export type Tone = 'none' | 'pos' | 'warn' | 'neg';

export const toNum = (value: string | number | null | undefined): number =>
  value === null || value === undefined || value === '' ? 0 : Number(value);
export const toNumOrNull = (value: string | null | undefined): number | null =>
  value === null || value === undefined ? null : Number(value);
/** Numbers going back to the API: money as plain decimal strings. */
export const money = (n: number, digits = 2) => (Number.isFinite(n) ? n.toFixed(digits) : '0');
export const dec = (n: number) => (Number.isFinite(n) ? String(n) : '0');

export interface UsageWindow {
  turnover: number;
  ops: number;
}

export interface CardVM {
  id: string;
  version: number;
  bank: string;
  nickname: string;
  last4: string;
  isFop: boolean;
  status: 'active' | 'paused' | 'blocked' | 'archived';
  blockReason: string;
  frozen: number;
  frozenReason: string;
  maxSingle: number | null;
  defaultFeePct: number;
  defaultFeeFixed: number;
  notes: string;
  createdAt: string;
  limitGroupId: string;
  groupKind: 'bank' | 'fop';
  groupVersion: number;
  dailyLimit: number;
  monthlyLimit: number;
  dailyOps: number;
  monthlyOps: number;
  warnPct: number;
  balance: number;
  usage: { day: UsageWindow; month: UsageWindow };
  tones: { dayTurnover: Tone; monthTurnover: Tone; dayOps: Tone; monthOps: Tone };
  tone: Tone;
}

export function toCard(c: Schemas['CardResponse']): CardVM {
  const g = c.limitGroup;
  const usage = c.usage;
  return {
    id: c.id,
    version: c.version,
    bank: c.bank,
    nickname: c.nickname ?? '',
    last4: c.last4,
    isFop: c.isFop,
    status: c.status,
    blockReason: c.blockReason ?? '',
    frozen: toNum(c.frozenAmount),
    frozenReason: c.frozenReason ?? '',
    maxSingle: toNumOrNull(c.maxSingle),
    defaultFeePct: toNum(c.defaultFeePct),
    defaultFeeFixed: toNum(c.defaultFeeFixed),
    notes: c.notes ?? '',
    createdAt: c.createdAt,
    limitGroupId: g.id,
    groupKind: g.kind,
    groupVersion: g.version,
    dailyLimit: toNum(g.dailyLimit),
    monthlyLimit: toNum(g.monthlyLimit),
    dailyOps: g.dailyOps,
    monthlyOps: g.monthlyOps,
    warnPct: g.warnPct,
    balance: toNum(c.balance),
    usage: {
      day: { turnover: toNum(usage?.day.turnover), ops: usage?.day.ops ?? 0 },
      month: { turnover: toNum(usage?.month.turnover), ops: usage?.month.ops ?? 0 },
    },
    tones: usage?.tones ?? { dayTurnover: 'none', monthTurnover: 'none', dayOps: 'none', monthOps: 'none' },
    tone: c.tone ?? 'none',
  };
}

export interface AllocationVM {
  cardId: string;
  amount: number;
  fee: number;
}

export interface LimitWarningVM {
  code: Schemas['LimitWarningResponse']['code'];
  limitGroupId: string;
  used: number;
  limit: number;
  pct: number;
  tone: 'warn' | 'neg';
}

export interface DerivedVM {
  qty: number;
  exFee: number;
  bankFees: number;
  usdtNet: number;
  uahNet: number;
  realPrice: number;
  warnings: LimitWarningVM[];
  usageAfter: { limitGroupId: string; day: UsageWindow; month: UsageWindow }[];
}

export interface DealVM extends DerivedVM {
  id: string;
  version: number;
  ts: string;
  platform: string;
  direction: 'sell' | 'buy';
  uah: number;
  price: number;
  exFeeMode: 'none' | 'maker' | 'taker' | 'custom';
  exFeeCustom: number;
  exFeeCustomUnit: 'pct' | 'usdt';
  settlement: 'cards' | 'transit';
  allocations: AllocationVM[];
  counterparty: string;
  memo: string;
  status: 'active' | 'void';
  postedAt: string;
}

type Derived = Schemas['DealPreviewResponse'] | Schemas['DealResponse'];

export function toDerived(d: Derived): DerivedVM {
  return {
    qty: toNum(d.qtyUsdt),
    exFee: toNum(d.exFeeUsdt),
    bankFees: toNum(d.bankFees),
    usdtNet: toNum(d.usdtNet),
    uahNet: toNum(d.uahNet),
    realPrice: toNum(d.realPrice),
    warnings: (d.warnings ?? []).map((w) => ({
      code: w.code,
      limitGroupId: w.limitGroupId,
      used: toNum(w.used),
      limit: toNum(w.limit),
      pct: toNum(w.pct),
      tone: w.tone,
    })),
    usageAfter: (d.usageAfter ?? []).map((u) => ({
      limitGroupId: u.limitGroupId,
      day: { turnover: toNum(u.day.turnover), ops: u.day.ops },
      month: { turnover: toNum(u.month.turnover), ops: u.month.ops },
    })),
  };
}

export function toDeal(d: Schemas['DealResponse']): DealVM {
  return {
    ...toDerived(d),
    id: d.id,
    version: d.version,
    ts: d.ts,
    platform: d.platform,
    direction: d.direction,
    uah: toNum(d.uahAmount),
    price: toNum(d.price),
    exFeeMode: d.exFeeMode,
    exFeeCustom: toNum(d.exFeeCustom),
    exFeeCustomUnit: d.exFeeCustomUnit,
    settlement: d.settlement,
    allocations: d.allocations.map((a) => ({ cardId: a.cardId, amount: toNum(a.amount), fee: toNum(a.fee) })),
    counterparty: d.counterparty ?? '',
    memo: d.memo ?? '',
    status: d.status,
    postedAt: d.postedAt,
  };
}

export interface SettingsVM {
  usdtRate: number;
  startCapital: number;
  turnoverMode: 'in' | 'out' | 'both';
  makerPct: number;
  takerUsdt: number;
  platforms: string[];
  theme: 'light' | 'dark';
}

export const toSettings = (s: Schemas['SettingsResponse']): SettingsVM => ({
  usdtRate: toNum(s.usdtRate),
  startCapital: toNum(s.startCapital),
  turnoverMode: s.turnoverMode,
  makerPct: toNum(s.makerPct),
  takerUsdt: toNum(s.takerUsdt),
  platforms: s.platforms,
  theme: s.theme,
});

export const fromSettings = (s: SettingsVM): Schemas['SettingsUpdate'] => ({
  usdtRate: dec(s.usdtRate),
  startCapital: money(s.startCapital),
  turnoverMode: s.turnoverMode,
  makerPct: dec(s.makerPct),
  takerUsdt: dec(s.takerUsdt),
  platforms: s.platforms,
  theme: s.theme,
});

export type StatsVM = {
  [K in keyof Omit<Schemas['StatsBlock'], 'dateFrom' | 'dateTo' | 'net' | 'netUah'>]: number;
} & { net: number | null; netUah: number | null; dateFrom: string | null; dateTo: string | null };

export function toStats(s: Schemas['StatsBlock']): StatsVM {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(s)) {
    out[k] = k === 'dateFrom' || k === 'dateTo' ? v : k === 'net' || k === 'netUah' ? toNumOrNull(v as string | null) : toNum(v as string | number);
  }
  return out as StatsVM;
}

export interface ExpenseVM {
  id: string;
  date: string;
  bank: string;
  cardId: string;
  category: 'retail' | 'utility' | 'topup' | 'other';
  amount: number;
  note: string;
  postedAt: string;
}

export const toExpense = (e: Schemas['ExpenseResponse']): ExpenseVM => ({
  id: e.id,
  date: e.date,
  bank: e.bank,
  cardId: e.cardId ?? '',
  category: e.category,
  amount: toNum(e.amount),
  note: e.note ?? '',
  postedAt: e.postedAt,
});

export interface BalancesVM {
  cards: { cardId: string; balance: number; frozen: number }[];
  exchanges: { platform: string; usdt: number }[];
  onCards: number;
  frozen: number;
  exchangeUsdt: number;
  onExchanges: number;
  total: number;
  usdtRate: number;
  startCapital: number;
}

export const toBalances = (b: Schemas['BalancesResponse']): BalancesVM => ({
  cards: b.cards.map((c) => ({ cardId: c.cardId, balance: toNum(c.balance), frozen: toNum(c.frozen) })),
  exchanges: b.exchanges.map((e) => ({ platform: e.platform, usdt: toNum(e.usdt) })),
  onCards: toNum(b.onCards),
  frozen: toNum(b.frozen),
  exchangeUsdt: toNum(b.exchangeUsdt),
  onExchanges: toNum(b.onExchanges),
  total: toNum(b.total),
  usdtRate: toNum(b.usdtRate),
  startCapital: toNum(b.startCapital),
});

export interface PlanCellVM {
  amount: number;
  comment?: string;
  done?: boolean;
}

export const planKey = (date: string, cardId: string) => `${date}|${cardId}`;

/** Placeholder while stats load: every figure 0, no net. */
export const EMPTY_STATS: StatsVM = {
  dateFrom: null, dateTo: null, count: 0, sellCount: 0, buyCount: 0, sellQty: 0, buyQty: 0, sellUah: 0, buyUah: 0,
  avgSell: 0, avgBuy: 0, spread: 0, spreadPct: 0, matched: 0, unclosed: 0, conversionRate: 0, gross: 0, exchFees: 0,
  bankFeesUsdt: 0, warmUah: 0, warmUsdt: 0, net: null, netUah: null, turnoverUah: 0, turnoverUsdt: 0, totalFeesUah: 0,
};

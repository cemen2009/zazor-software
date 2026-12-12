/** FROZEN COPY of the pre-backend client logic. Used only as the parity oracle (scripts/export-golden.ts). */
import type { Card, Deal, Direction, ExFeeMode, Expense, Settings, TurnoverMode } from './types';
import { addDays, dayKey, startOfDay, startOfMonth } from '../../src/lib/format';
import { canonicalBank } from '../../src/lib/banks';

// ---------- Одна угода ----------

/** Кількість USDT в ордері (сума / ціна), без комісії біржі. */
export const dealQty = (d: Pick<Deal, 'uah' | 'price'>) => (d.price > 0 ? d.uah / d.price : 0);

export function calcExFee(
  qty: number,
  mode: ExFeeMode,
  custom: number,
  unit: 'pct' | 'usdt',
  s: Pick<Settings, 'makerPct' | 'takerUsdt'>,
): number {
  switch (mode) {
    case 'maker':
      return (qty * s.makerPct) / 100;
    case 'taker':
      return qty > 0 ? s.takerUsdt : 0;
    case 'custom':
      return unit === 'pct' ? (qty * custom) / 100 : custom;
    default:
      return 0;
  }
}

export const bankFees = (d: Pick<Deal, 'allocations' | 'settlement'>) =>
  d.settlement === 'cards' ? d.allocations.reduce((s, a) => s + a.fee, 0) : 0;

/** USDT, що фактично пішли з біржі (продаж) або прийшли на біржу (купівля), з урахуванням комісії біржі. */
export const dealUsdtNet = (d: Deal) =>
  d.direction === 'sell' ? dealQty(d) + d.exFee : dealQty(d) - d.exFee;

/** Гривня, що фактично прийшла (продаж, мінус комісії банку) або пішла (купівля, плюс комісії банку). */
export const dealUahNet = (d: Deal) =>
  d.direction === 'sell' ? d.uah - bankFees(d) : d.uah + bankFees(d);

/** Реальна ціна з урахуванням усіх комісій. */
export const realPrice = (d: Deal) => {
  const u = dealUsdtNet(d);
  return u > 0 ? dealUahNet(d) / u : 0;
};

// ---------- Картки: ліміти й баланс ----------

export const countsForTurnover = (dir: Direction, mode: TurnoverMode) =>
  mode === 'both' || (mode === 'in' && dir === 'sell') || (mode === 'out' && dir === 'buy');

export interface Usage {
  turnover: number;
  ops: number;
}

/** Використання ліміту по одній картці або по групі карток (усі рахунки банку). */
export function cardUsage(
  deals: Deal[],
  cardId: string | string[],
  from: Date,
  to: Date,
  mode: TurnoverMode,
  excludeDealId?: string,
): Usage {
  let turnover = 0;
  let ops = 0;
  const f = from.getTime();
  const t = to.getTime();
  const ids = new Set(Array.isArray(cardId) ? cardId : [cardId]);
  for (const d of deals) {
    if (d.id === excludeDealId || d.settlement !== 'cards') continue;
    const ts = new Date(d.ts).getTime();
    if (ts < f || ts >= t) continue;
    // Операції рахуються завжди: і надходження (продаж), і списання (купівля).
    // Оборот (сума) — лише той напрям, що вибрано в налаштуваннях.
    const countsMoney = countsForTurnover(d.direction, mode);
    for (const a of d.allocations) {
      if (ids.has(a.cardId)) {
        if (countsMoney) turnover += a.amount;
        ops += 1;
      }
    }
  }
  return { turnover, ops };
}

export function dayRange(d: Date): [Date, Date] {
  const s = startOfDay(d);
  return [s, addDays(s, 1)];
}
export function monthRange(d: Date): [Date, Date] {
  const s = startOfMonth(d);
  return [s, new Date(s.getFullYear(), s.getMonth() + 1, 1)];
}

export interface CardLimits {
  day: Usage;
  month: Usage;
}

export function cardLimits(deals: Deal[], cardId: string | string[], at: Date, mode: TurnoverMode, excludeId?: string): CardLimits {
  const [ds, de] = dayRange(at);
  const [ms, me] = monthRange(at);
  return {
    day: cardUsage(deals, cardId, ds, de, mode, excludeId),
    month: cardUsage(deals, cardId, ms, me, mode, excludeId),
  };
}

// ---------- Ліміти: на банк для карток, окремо для кожного рахунку ФОП ----------
// Клієнт банку — людина, а не рахунок, тому ліміти й операції спільні для всіх КАРТОК одного банку.
// Значення лімітів зберігаються в кожній картці банку однакові (синхронізуються).
// Рахунок ФОП — окрема історія: свої ліміти, і рахуються вони на ВХІД (надходження), а не на списання.

export const LIMIT_FIELDS = ['dailyLimit', 'monthlyLimit', 'dailyOps', 'monthlyOps', 'warnPct'] as const;

/** Усі звичайні (не ФОП) картки банку, включно з архівними: гроші через них теж ішли. */
export const bankCardsOf = (cards: Card[], bank: string) =>
  cards.filter((c) => !c.isFop && canonicalBank(c.bank) === canonicalBank(bank));

/** Ключ групи лімітів: банк для звичайних карток, сам рахунок для ФОП. */
export const limitKey = (c: Card) => (c.isFop ? `fop:${c.id}` : `bank:${canonicalBank(c.bank)}`);

/** Картки, з якими ця картка ділить ліміти. ФОП — лише сам. */
export const limitGroupOf = (cards: Card[], card: Card) => (card.isFop ? [card] : bankCardsOf(cards, card.bank));

/** Напрям, який рахується в оборот: для ФОП завжди надходження. */
export const limitModeOf = (card: Card, mode: TurnoverMode): TurnoverMode => (card.isFop ? 'in' : mode);

/** Картка, з якої беруться значення лімітів групи. */
export function limitLead(cards: Card[], card: Card): Card {
  const g = limitGroupOf(cards, card);
  return g.find((c) => c.status !== 'archived') ?? g[0] ?? card;
}

/** ID усіх карток групи лімітів цієї картки. */
export const bankIdsOf = (cards: Card[], card: Card) => limitGroupOf(cards, card).map((c) => c.id);

/** Використання лімітів групи (банк або ФОП) за день і місяць. */
export const groupLimits = (deals: Deal[], cards: Card[], card: Card, at: Date, mode: TurnoverMode, excludeId?: string) =>
  cardLimits(deals, bankIdsOf(cards, card), at, limitModeOf(card, mode), excludeId);

/** Унікальні групи лімітів серед карток, що пройшли фільтр. */
export function limitGroups(cards: Card[], filter: (c: Card) => boolean = (c) => c.status !== 'archived') {
  const m = new Map<string, { key: string; lead: Card; members: Card[]; label: string }>();
  for (const c of cards) {
    if (!filter(c)) continue;
    const key = limitKey(c);
    if (m.has(key)) continue;
    const members = limitGroupOf(cards, c);
    const live = members.filter((x) => x.status !== 'archived');
    m.set(key, { key, lead: limitLead(cards, c), members, label: c.isFop ? `ФОП ${c.bank} ••${c.last4}` : live.length > 1 ? `${c.bank} (спільно ${live.length} рах.)` : `${c.bank} ••${c.last4}` });
  }
  return Array.from(m.values());
}

/** Ліміти банку (з першої неархівної картки банку). */
export function bankLimitCard(cards: Card[], bank: string): Card | undefined {
  const list = bankCardsOf(cards, bank);
  return list.find((c) => c.status !== 'archived') ?? list[0];
}



export type Tone = 'pos' | 'warn' | 'neg' | 'none';

export function limitTone(used: number, limit: number, warnPct: number): Tone {
  if (!limit) return 'none';
  const p = (used / limit) * 100;
  if (p > 100) return 'neg';
  if (p >= warnPct) return 'warn';
  return 'pos';
}

export const worstTone = (...t: Tone[]): Tone =>
  t.includes('neg') ? 'neg' : t.includes('warn') ? 'warn' : t.includes('pos') ? 'pos' : 'none';

/** Рух гривні по картці від угоди: + надходження, − списання. */
export function cardFlow(d: Deal, cardId: string): number {
  if (d.settlement !== 'cards') return 0;
  let s = 0;
  for (const a of d.allocations) {
    if (a.cardId !== cardId) continue;
    s += d.direction === 'sell' ? a.amount - a.fee : -(a.amount + a.fee);
  }
  return s;
}

/** Момент внесення угоди в програму (для старих записів — дата угоди). */
export const dealEntered = (d: Deal) => d.createdAt ?? d.ts;

export function cardBalance(card: Card, deals: Deal[], expenses: Expense[]): number {
  const since = new Date(card.balanceSetAt).getTime();
  const sinceDay = dayKey(new Date(card.balanceSetAt));
  let b = card.balanceBase;
  // Рахуємо угоди, ВНЕСЕНІ після звірки балансу (дата угоди може бути й раніше)
  for (const d of deals) if (new Date(dealEntered(d)).getTime() > since) b += cardFlow(d, card.id);
  for (const e of expenses) if (e.cardId === card.id && e.date >= sinceDay) b -= e.amount;
  return b;
}

export function exchangeBalance(platform: string, settings: Settings, deals: Deal[]): number {
  const eb = settings.exchangeBalances[platform];
  const since = eb ? new Date(eb.setAt).getTime() : 0;
  let b = eb ? eb.base : 0;
  for (const d of deals) {
    if (d.platform !== platform || new Date(dealEntered(d)).getTime() <= since) continue;
    b += d.direction === 'sell' ? -dealUsdtNet(d) : dealUsdtNet(d);
  }
  return b;
}

export function capital(cards: Card[], deals: Deal[], expenses: Expense[], settings: Settings) {
  const live = cards.filter((c) => c.status !== 'archived');
  const perCard = live.map((c) => ({ card: c, balance: cardBalance(c, deals, expenses) }));
  const platforms = Array.from(new Set([...settings.platforms, ...Object.keys(settings.exchangeBalances)]));
  const perExchange = platforms
    .map((p) => ({ platform: p, usdt: exchangeBalance(p, settings, deals) }))
    .filter((x) => Math.abs(x.usdt) > 0.000001);
  const onCards = perCard.reduce((s, x) => s + x.balance, 0);
  const frozen = live.reduce((s, c) => s + c.frozen, 0);
  const exUsdt = perExchange.reduce((s, x) => s + x.usdt, 0);
  const onExchanges = exUsdt * settings.usdtRate;
  const total = onCards + frozen + onExchanges;
  return { perCard, perExchange, onCards, frozen, exUsdt, onExchanges, total };
}

// ---------- Статистика за період ----------

export interface Stats {
  count: number;
  sellCount: number;
  buyCount: number;
  sellQty: number;
  buyQty: number;
  sellUah: number;
  buyUah: number;
  avgSell: number;
  avgBuy: number;
  spread: number;
  spreadPct: number;
  matched: number;
  gross: number;
  exchFees: number;
  bankFeesUsdt: number;
  warmUsdt: number;
  warmUah: number;
  /** null, якщо закритого обсягу й витрат немає. */
  net: number | null;
  netUah: number | null;
  turnoverUah: number;
  turnoverUsdt: number;
  totalFeesUah: number;
}

export function computeStats(deals: Deal[], expenses: Expense[], rate: number): Stats {
  let sellQty = 0, buyQty = 0, sellUah = 0, buyUah = 0;
  let sellEx = 0, buyEx = 0, sellBank = 0, buyBank = 0;
  let sellCount = 0, buyCount = 0;
  for (const d of deals) {
    const q = dealQty(d);
    if (d.direction === 'sell') {
      sellQty += q; sellUah += d.uah; sellEx += d.exFee; sellBank += bankFees(d); sellCount++;
    } else {
      buyQty += q; buyUah += d.uah; buyEx += d.exFee; buyBank += bankFees(d); buyCount++;
    }
  }
  const avgSell = sellQty ? sellUah / sellQty : 0;
  const avgBuy = buyQty ? buyUah / buyQty : 0;
  const spread = avgSell && avgBuy ? avgSell - avgBuy : 0;
  const spreadPct = avgBuy && avgSell ? (spread / avgBuy) * 100 : 0;
  const matched = Math.min(sellQty, buyQty);
  const conv = avgBuy || avgSell || rate || 1;

  let gross = 0, exchFees = 0, bankFeesUsdt = 0;
  if (matched > 0) {
    gross = (matched * spread) / avgBuy;
    exchFees = (sellEx * matched) / sellQty + (buyEx * matched) / buyQty;
    bankFeesUsdt = ((sellBank * matched) / sellQty + (buyBank * matched) / buyQty) / conv;
  }
  const warmUah = expenses.reduce((s, e) => s + e.amount, 0);
  const warmUsdt = warmUah / conv;
  const has = matched > 0 || warmUah > 0;
  const net = has ? gross - exchFees - bankFeesUsdt - warmUsdt : null;

  return {
    count: deals.length, sellCount, buyCount, sellQty, buyQty, sellUah, buyUah,
    avgSell, avgBuy, spread, spreadPct, matched, gross, exchFees, bankFeesUsdt, warmUsdt, warmUah,
    net, netUah: net === null ? null : net * conv,
    turnoverUah: sellUah + buyUah,
    turnoverUsdt: sellQty + buyQty,
    totalFeesUah: sellBank + buyBank + (sellEx + buyEx) * conv,
  };
}

export const inRange = (iso: string, from: Date, to: Date) => {
  const t = new Date(iso).getTime();
  return t >= from.getTime() && t < to.getTime();
};
export const keyInRange = (k: string, from: Date, to: Date) => k >= dayKey(from) && k < dayKey(to);

export type Period = 'today' | 'yesterday' | '7d' | '30d' | 'month' | 'all';
export const PERIODS: { value: Period; label: string }[] = [
  { value: 'today', label: 'Сьогодні' },
  { value: 'yesterday', label: 'Вчора' },
  { value: '7d', label: '7 днів' },
  { value: '30d', label: '30 днів' },
  { value: 'month', label: 'Місяць' },
  { value: 'all', label: 'Весь час' },
];

export function periodRange(p: Period, now = new Date()): [Date, Date] {
  const today = startOfDay(now);
  const tomorrow = addDays(today, 1);
  switch (p) {
    case 'today': return [today, tomorrow];
    case 'yesterday': return [addDays(today, -1), today];
    case '7d': return [addDays(today, -6), tomorrow];
    case '30d': return [addDays(today, -29), tomorrow];
    case 'month': return [startOfMonth(now), tomorrow];
    case 'all': return [new Date(2000, 0, 1), addDays(tomorrow, 3650)];
  }
}

export function prevRange(p: Period, now = new Date()): [Date, Date] | null {
  if (p === 'all') return null;
  const [f, t] = periodRange(p, now);
  if (p === 'month') {
    const s = new Date(f.getFullYear(), f.getMonth() - 1, 1);
    const sameDay = addDays(s, Math.round((t.getTime() - f.getTime()) / 86400000));
    return [s, sameDay];
  }
  const len = t.getTime() - f.getTime();
  return [new Date(f.getTime() - len), f];
}

export function statsFor(deals: Deal[], expenses: Expense[], rate: number, from: Date, to: Date) {
  return computeStats(
    deals.filter((d) => inRange(d.ts, from, to)),
    expenses.filter((e) => keyInRange(e.date, from, to)),
    rate,
  );
}

/** Факт обороту по картці за день (для планувальника). */
export function factByCardDay(deals: Deal[], mode: TurnoverMode, fopIds: Set<string> = new Set()): Map<string, number> {
  const m = new Map<string, number>();
  for (const d of deals) {
    if (d.settlement !== 'cards') continue;
    const k = dayKey(new Date(d.ts));
    for (const a of d.allocations) {
      // Рахунок ФОП: факт = надходження; картка: за налаштуванням (за замовч. списання)
      const md: TurnoverMode = fopIds.has(a.cardId) ? 'in' : mode;
      if (!countsForTurnover(d.direction, md)) continue;
      const key = `${k}|${a.cardId}`;
      m.set(key, (m.get(key) ?? 0) + a.amount);
    }
  }
  return m;
}

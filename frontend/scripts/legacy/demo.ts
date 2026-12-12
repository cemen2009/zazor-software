/** FROZEN COPY of the old demo builder: source of backend/app/seed/demo.json. */
import type { Card, DataState, Deal, Expense, PlanCell } from './types';
import { addDays, dayKey, startOfDay, startOfMonth, uid } from '../../src/lib/format';
import type { Settings } from './types';

/** Old app defaults (pre-backend store.ts). */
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

/** Тестові дані, щоб подивитися, як усе виглядає. */
export function buildDemo(): DataState {
  const now = new Date();
  const monthStart = startOfMonth(now);
  const base = (over: Partial<Card>): Card => ({
    id: uid(),
    bank: 'Монобанк',
    nickname: '',
    last4: '0000',
    isFop: false,
    status: 'active',
    blockReason: '',
    balanceBase: 0,
    balanceSetAt: addDays(now, -20).toISOString(),
    frozen: 0,
    frozenReason: '',
    dailyLimit: 30000,
    monthlyLimit: 80000,
    dailyOps: 10,
    monthlyOps: 20,
    maxSingle: null,
    defaultFeePct: 0,
    warnPct: 70,
    notes: '',
    createdAt: addDays(now, -30).toISOString(),
    ...over,
  });

  const cards: Card[] = [
    base({ bank: 'Монобанк', nickname: 'Black', number: '4441111122224412', last4: '4412', balanceBase: 8400, monthlyLimit: 150000, monthlyOps: 40 }),
    base({ bank: 'ПриватБанк', nickname: 'Gold', last4: '8831', balanceBase: 5100, defaultFeePct: 0.5, monthlyLimit: 150000, monthlyOps: 40 }),
    base({ bank: 'Монобанк', nickname: '', number: 'UA403220010000026002330005520', last4: '5520', isFop: true, balanceBase: 12000, monthlyLimit: 150000, monthlyOps: 40 }),
    base({ bank: 'Сенс Банк', nickname: 'Chameleon', last4: '0911', balanceBase: 12250, frozen: 3500, frozenReason: 'Відкритий ордер', monthlyLimit: 150000, monthlyOps: 40 }),
    base({ bank: 'А-Банк', nickname: 'Green', last4: '3049', balanceBase: 3000, dailyLimit: 25000, monthlyLimit: 150000, monthlyOps: 40 }),
    base({ bank: 'Райффайзен Банк', nickname: 'Fishka', last4: '5290', status: 'paused', balanceBase: 1450 }),
  ];
  const active = cards.filter((c) => c.status === 'active');

  const deals: Deal[] = [];
  const platforms = ['Binance', 'Bybit', 'OKX'];
  const rnd = (a: number, b: number) => a + Math.random() * (b - a);
  const round = (n: number, d = 2) => Math.round(n * 10 ** d) / 10 ** d;

  for (let back = 13; back >= 0; back--) {
    const day = startOfDay(addDays(now, -back));
    const pairs = back === 0 ? 3 : Math.floor(rnd(2, 5));
    for (let i = 0; i < pairs; i++) {
      const card = active[(back + i) % active.length];
      const platform = platforms[(back + i) % platforms.length];
      const hour = 9 + i * 3;
      const sellTs = new Date(day.getFullYear(), day.getMonth(), day.getDate(), hour, Math.floor(rnd(0, 50)));
      const buyTs = new Date(sellTs.getTime() + rnd(20, 90) * 60000);
      if (back === 0 && buyTs > now) continue;
      const amount = Math.round(rnd(8, 28)) * 1000;
      const buyPrice = round(rnd(41.0, 41.3));
      const lossDay = back === 6 && i === 0;
      const sellPrice = round(buyPrice + (lossDay ? -0.15 : rnd(0.45, 0.85)));
      const fee = card.defaultFeePct ? round((amount * card.defaultFeePct) / 100) : 0;
      deals.push({
        id: uid(), ts: sellTs.toISOString(), platform, direction: 'sell', uah: amount, price: sellPrice,
        exFeeMode: 'taker', exFeeCustom: 0, exFeeCustomUnit: 'usdt', exFee: 0.07,
        settlement: 'cards', allocations: [{ cardId: card.id, amount, fee }], counterparty: '', memo: '',
      });
      if (sellTs > now) continue;
      deals.push({
        id: uid(), ts: buyTs.toISOString(), platform, direction: 'buy', uah: amount, price: buyPrice,
        exFeeMode: 'none', exFeeCustom: 0, exFeeCustomUnit: 'usdt', exFee: 0,
        settlement: 'cards', allocations: [{ cardId: card.id, amount, fee: 0 }], counterparty: '', memo: '',
      });
    }
  }
  for (const d of deals) d.createdAt = d.ts;
  deals.sort((a, b) => b.ts.localeCompare(a.ts));

  const expenses: Expense[] = [
    { id: uid(), date: dayKey(addDays(now, -2)), cardId: cards[1].id, category: 'retail', amount: 120, note: 'Покупка в АТБ' },
    { id: uid(), date: dayKey(addDays(now, -5)), cardId: cards[0].id, category: 'utility', amount: 85, note: 'Комуналка' },
  ];

  const plans: Record<string, PlanCell> = {};
  const daysInMonth = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
  for (let d = 1; d <= daysInMonth; d++) {
    const date = new Date(monthStart.getFullYear(), monthStart.getMonth(), d);
    const wd = date.getDay();
    if (wd === 0) continue;
    active.forEach((c, idx) => {
      if (wd !== 6 && (d + idx) % 3 === 0) plans[planKey(dayKey(date), c.id)] = { amount: [15000, 20000, 25000][(d + idx) % 3 === 0 ? (d % 3) : 0] };
    });
  }
  const yKey = planKey(dayKey(addDays(now, -1)), cards[0].id);
  if (now.getDate() > 1) plans[yKey] = { amount: 25000, comment: 'Ліміт картки, спробую завтра' };

  const warmNotes: Record<string, string> = {
    [dayKey(addDays(now, -2))]: 'Покупка в АТБ з Привату',
    [dayKey(addDays(now, -5))]: 'З моно оплатив комуналку',
  };

  return {
    cards,
    deals,
    expenses,
    plans,
    warmNotes,
    settings: {
      ...DEFAULT_SETTINGS,
      startCapital: 70000,
      exchangeBalances: {
        Binance: { base: 220, setAt: addDays(now, -20).toISOString() },
        Bybit: { base: 140, setAt: addDays(now, -20).toISOString() },
        OKX: { base: 75, setAt: addDays(now, -20).toISOString() },
      },
    },
  };
}

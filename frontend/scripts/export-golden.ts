/**
 * Parity harness (TASKS T2.10, DESIGN §14).
 *
 * Feeds datasets through the OLD client-side business logic (frozen copy in scripts/legacy/calc.ts):
 *   - backend/tests/parity/golden.json  — dataset inputs + expected outputs (the oracle)
 *   - backend/app/seed/demo.json        — buildDemo() snapshot for SEED_DEMO_DATA (no card numbers)
 *
 * Run from frontend/ with a fixed timezone (calc.ts uses the machine's local time):
 *   TZ=Europe/Kyiv npx tsx scripts/export-golden.ts            (PowerShell: $env:TZ='Europe/Kyiv'; npx tsx ...)
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  capital,
  cardBalance,
  exchangeBalance,
  factByCardDay,
  groupLimits,
  realPrice,
  statsFor,
} from './legacy/calc';
import { buildDemo, DEFAULT_SETTINGS } from './legacy/demo';
import { addDays, dayKey, keyToDate } from '../src/lib/format';
import type { Card, DataState, Deal, Expense } from './legacy/types';

const here = dirname(fileURLToPath(import.meta.url));
const backend = resolve(here, '../../backend');

/** Some ICU builds report another zone name for TZ=Europe/Kyiv; what matters are the offsets. */
function kyivOffset(d: Date): number {
  const name = new Intl.DateTimeFormat('en-US', { timeZone: 'Europe/Kyiv', timeZoneName: 'longOffset' })
    .formatToParts(d)
    .find((x) => x.type === 'timeZoneName')!.value;
  const m = name.match(/([+-])(\d\d):(\d\d)/);
  return m ? -(m[1] === '+' ? 1 : -1) * (Number(m[2]) * 60 + Number(m[3])) : 0;
}
for (let t = Date.UTC(2024, 0, 1); t < Date.UTC(2027, 0, 1); t += 3600_000) {
  if (new Date(t).getTimezoneOffset() !== kyivOffset(new Date(t))) {
    console.error('Run with TZ=Europe/Kyiv so local-day logic matches the backend user timezone.');
    process.exit(1);
  }
}

/** Full card numbers/IBANs are never stored by the backend; drop them from every fixture. */
function stripNumbers(data: DataState): DataState {
  return { ...data, cards: data.cards.map(({ number: _number, ...rest }) => rest as Card) };
}

function windows(data: DataState): [string, string][] {
  const days = new Set<string>();
  for (const d of data.deals) days.add(dayKey(new Date(d.ts)));
  for (const e of data.expenses) days.add(e.date);
  const sorted = [...days].sort();
  const out: [string, string][] = [['2000-01-01', '2100-01-01']];
  for (const day of sorted) out.push([day, dayKey(addDays(keyToDate(day), 1))]);
  if (sorted.length) out.push([sorted[0], dayKey(addDays(keyToDate(sorted[0]), 7))]);
  return out;
}

function expected(data: DataState, at: Date) {
  const { deals, expenses, cards, settings } = data;
  const stats = windows(data).map(([from, to]) => ({
    from,
    to,
    ...statsFor(deals, expenses, settings.usdtRate, keyToDate(from), keyToDate(to)),
  }));
  const cardBalances = Object.fromEntries(cards.map((c) => [c.id, cardBalance(c, deals, expenses)]));
  const platforms = Array.from(new Set([...settings.platforms, ...Object.keys(settings.exchangeBalances)]));
  const exchangeBalances = Object.fromEntries(platforms.map((p) => [p, exchangeBalance(p, settings, deals)]));
  const cap = capital(cards, deals, expenses, settings);
  const limits = Object.fromEntries(
    cards.map((c) => [c.id, groupLimits(deals, cards, c, at, settings.turnoverMode)]),
  );
  const fopIds = new Set(cards.filter((c) => c.isFop).map((c) => c.id));
  const fact = Object.fromEntries(factByCardDay(deals, settings.turnoverMode, fopIds));
  const prices = Object.fromEntries(deals.map((d) => [d.id, realPrice(d)]));
  return {
    stats,
    cardBalances,
    exchangeBalances,
    capital: { onCards: cap.onCards, frozen: cap.frozen, exUsdt: cap.exUsdt, onExchanges: cap.onExchanges, total: cap.total },
    limits,
    fact,
    realPrice: prices,
  };
}

// ---------- Edge-case dataset (hand-made, deterministic) ----------

function card(over: Partial<Card> & Pick<Card, 'id' | 'bank'>): Card {
  return {
    nickname: '',
    last4: over.id.slice(-4).padStart(4, '0'),
    isFop: false,
    status: 'active',
    blockReason: '',
    balanceBase: 0,
    balanceSetAt: '2025-03-01T06:00:00.000Z',
    frozen: 0,
    frozenReason: '',
    dailyLimit: 50000,
    monthlyLimit: 400000,
    dailyOps: 10,
    monthlyOps: 100,
    maxSingle: null,
    defaultFeePct: 0,
    warnPct: 70,
    notes: '',
    createdAt: '2025-02-01T06:00:00.000Z',
    ...over,
  };
}

function deal(over: Partial<Deal> & Pick<Deal, 'id' | 'ts' | 'direction' | 'uah' | 'price'>): Deal {
  return {
    platform: 'Binance',
    exFeeMode: 'none',
    exFeeCustom: 0,
    exFeeCustomUnit: 'pct',
    exFee: 0,
    settlement: 'cards',
    allocations: [],
    counterparty: '',
    memo: '',
    createdAt: over.ts,
    ...over,
  };
}

function edgeDataset(mode: 'in' | 'out' | 'both'): DataState {
  const cards = [
    card({ id: 'mono-1', bank: 'Монобанк', balanceBase: 10000, frozen: 500 }),
    card({ id: 'mono-2', bank: 'monobank', status: 'archived', balanceBase: 300 }),
    card({ id: 'priv-1', bank: 'ПриватБанк', status: 'blocked', balanceBase: 2000 }),
    card({ id: 'fop-1', bank: 'Монобанк', isFop: true, balanceBase: 7000, dailyLimit: 20000 }),
  ];
  const a = (cardId: string, amount: number, fee = 0) => ({ cardId, amount, fee });
  const deals: Deal[] = [
    // Entered BEFORE the card checkpoint (2025-03-01 06:00Z): excluded from balances, still in stats.
    deal({ id: 'd-old', ts: '2025-02-28T10:00:00.000Z', direction: 'sell', uah: 4100, price: 41, allocations: [a('mono-1', 4100, 20)] }),
    // Trade date before checkpoint but entered after it: counts for balance.
    deal({ id: 'd-late', ts: '2025-02-28T12:00:00.000Z', createdAt: '2025-03-02T09:00:00.000Z', direction: 'buy', uah: 2050, price: 41, allocations: [a('mono-1', 2050)] }),
    deal({ id: 'd-split', ts: '2025-03-03T08:15:00.000Z', direction: 'sell', uah: 12345.67, price: 41.37, exFeeMode: 'maker', exFee: 0.023871, allocations: [a('mono-1', 10000, 50), a('mono-2', 2345.67, 11.73)] }),
    deal({ id: 'd-fop-in', ts: '2025-03-03T09:00:00.000Z', direction: 'sell', uah: 6000, price: 41.5, exFeeMode: 'taker', exFee: 0.07, allocations: [a('fop-1', 6000)] }),
    deal({ id: 'd-fop-out', ts: '2025-03-03T10:00:00.000Z', direction: 'buy', uah: 3000, price: 40.9, allocations: [a('fop-1', 3000, 1.5)] }),
    deal({ id: 'd-transit', ts: '2025-03-03T11:00:00.000Z', platform: 'Bybit', direction: 'buy', uah: 8200, price: 41, settlement: 'transit', exFeeMode: 'custom', exFeeCustom: 0.1, exFeeCustomUnit: 'pct', exFee: 0.02 }),
    deal({ id: 'd-usdt-fee', ts: '2025-03-04T21:30:00.000Z', platform: 'OKX', direction: 'buy', uah: 4095, price: 40.95, exFeeMode: 'custom', exFeeCustom: 0.5, exFeeCustomUnit: 'usdt', exFee: 0.5, allocations: [a('priv-1', 4095, 2)] }),
    // Exchange checkpoint for OKX is at 2025-03-05 00:00Z: this deal was entered before → ignored there.
    deal({ id: 'd-okx-old', ts: '2025-03-04T20:00:00.000Z', platform: 'OKX', direction: 'sell', uah: 2050, price: 41, allocations: [a('priv-1', 2050)] }),
    deal({ id: 'd-okx-new', ts: '2025-03-05T08:00:00.000Z', platform: 'OKX', direction: 'sell', uah: 1025, price: 41, allocations: [a('priv-1', 1025)] }),
  ];
  const expenses: Expense[] = [
    { id: 'e-before', date: '2025-02-27', cardId: 'mono-1', category: 'retail', amount: 99, note: '' },
    { id: 'e-same-day', date: '2025-03-01', cardId: 'mono-1', category: 'utility', amount: 45.5, note: 'комуналка' },
    { id: 'e-bank-only', date: '2025-03-03', cardId: '', bank: 'ПриватБанк', category: 'topup', amount: 30, note: '' },
  ];
  return {
    cards,
    deals: deals.sort((x, y) => y.ts.localeCompare(x.ts)),
    expenses,
    plans: { '2025-03-03|mono-1': { amount: 15000 }, '2025-03-04|fop-1': { amount: 0, comment: 'вихідний' } },
    warmNotes: { '2025-03-01': 'Комуналка з моно' },
    settings: {
      ...DEFAULT_SETTINGS,
      turnoverMode: mode,
      usdtRate: 41.2,
      platforms: ['Binance', 'Bybit', 'OKX'],
      exchangeBalances: {
        Binance: { base: 500, setAt: '2025-03-01T06:00:00.000Z' },
        OKX: { base: 120.5, setAt: '2025-03-05T00:00:00.000Z' },
      },
    },
  };
}

const now = new Date();
const demo = stripNumbers(buildDemo());
const datasets = [
  { name: 'demo', at: now.toISOString(), input: demo },
  { name: 'edge-out', at: '2025-03-03T12:00:00.000Z', input: edgeDataset('out') },
  { name: 'edge-in', at: '2025-03-04T22:00:00.000Z', input: edgeDataset('in') },
  { name: 'edge-both', at: '2025-03-05T09:00:00.000Z', input: edgeDataset('both') },
].map((ds) => ({ ...ds, timezone: 'Europe/Kyiv', expected: expected(ds.input, new Date(ds.at)) }));

const golden = resolve(backend, 'tests/parity/golden.json');
mkdirSync(dirname(golden), { recursive: true });
writeFileSync(golden, JSON.stringify({ generatedAt: now.toISOString(), datasets }, null, 1) + '\n');

const seed = resolve(backend, 'app/seed/demo.json');
mkdirSync(dirname(seed), { recursive: true });
writeFileSync(seed, JSON.stringify(demo, null, 1) + '\n');

console.log(`wrote ${golden}\nwrote ${seed}`);

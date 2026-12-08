const cache = new Map<number, Intl.NumberFormat>();
function nf(d: number) {
  let f = cache.get(d);
  if (!f) {
    f = new Intl.NumberFormat('uk-UA', { minimumFractionDigits: d, maximumFractionDigits: d });
    cache.set(d, f);
  }
  return f;
}

export const num = (n: number, d = 2) => nf(d).format(Number.isFinite(n) ? n : 0);
export const uah = (n: number, d = 0) => `${num(n, d)} ₴`;
export const usdt = (n: number, d = 2) => `${num(n, d)} USDT`;
export const signed = (n: number, d = 2) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${num(Math.abs(n), d)}`;
export const pct = (n: number, d = 1) => `${num(n, d)} %`;
export const short = (n: number) =>
  Math.abs(n) >= 1000 ? `${num(n / 1000, Math.abs(n) >= 100000 ? 0 : 1)}k` : num(n, 0);

/** Розбирає введене число: пробіли, коми, крапки. Порожнє чи некоректне дає 0. */
export function parseNum(s: string | number | undefined | null): number {
  if (typeof s === 'number') return Number.isFinite(s) ? s : 0;
  if (!s) return 0;
  const n = Number(String(s).replace(/[\s  ]/g, '').replace(',', '.'));
  return Number.isFinite(n) ? n : 0;
}

/** Число для поля вводу (без розділювачів тисяч). */
export const inputNum = (n: number, d = 2) => (n ? String(Math.round(n * 10 ** d) / 10 ** d) : '');

const pad = (n: number) => String(n).padStart(2, '0');
export const dayKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const todayKey = () => dayKey(new Date());
export const keyToDate = (k: string) => {
  const [y, m, d] = k.split('-').map(Number);
  return new Date(y, m - 1, d);
};
export const addDays = (d: Date, n: number) => {
  const r = new Date(d);
  r.setDate(r.getDate() + n);
  return r;
};
export const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
export const startOfMonth = (d: Date) => new Date(d.getFullYear(), d.getMonth(), 1);

export const toLocalInput = (d: Date) =>
  `${dayKey(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;

export const WEEKDAYS = ['Нд', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб'];
export const MONTHS = [
  'Січень', 'Лютий', 'Березень', 'Квітень', 'Травень', 'Червень',
  'Липень', 'Серпень', 'Вересень', 'Жовтень', 'Листопад', 'Грудень',
];

export const time = (iso: string) => {
  const d = new Date(iso);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
};
export const dateShort = (d: Date) => `${pad(d.getDate())}.${pad(d.getMonth() + 1)}`;

export function dayLabel(iso: string) {
  const k = dayKey(new Date(iso));
  const t = todayKey();
  if (k === t) return 'Сьогодні';
  if (k === dayKey(addDays(new Date(), -1))) return 'Вчора';
  return dateShort(new Date(iso));
}

export const uid = () =>
  typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : Math.random().toString(36).slice(2) + Date.now().toString(36);

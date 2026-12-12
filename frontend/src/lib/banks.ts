/** Anything that looks like a card for labels (API view model or legacy type). */
export interface CardLike {
  bank: string;
  nickname: string;
  last4: string;
  isFop: boolean;
}

/**
 * Банки для вибору. Колір = основний колір застосунку / бренду банку (приблизно).
 * Щоб змінити колір, достатньо поправити його тут.
 */
export const BANKS: { name: string; color: string }[] = [
  { name: 'Монобанк', color: '#1f1f1f' },
  { name: 'ПриватБанк', color: '#5fa83c' },
  { name: 'ПУМБ', color: '#e30613' },
  { name: 'А-Банк', color: '#84bd00' },
  { name: 'Акордбанк', color: '#0083c1' },
  { name: 'Райффайзен Банк', color: '#fee600' },
  { name: 'Банк Власний Рахунок', color: '#ff6a13' },
  { name: 'МТБ Банк', color: '#0067b1' },
  { name: 'Банк Кредит Дніпро', color: '#d7262f' },
  { name: 'Альянс Банк', color: '#1e3a8a' },
  { name: 'Глобус Банк', color: '#00539f' },
  { name: 'Ідея Банк (O.Bank)', color: '#e5007d' },
  { name: 'Кредобанк', color: '#0057a8' },
  { name: 'Укргазбанк', color: '#00a651' },
  { name: 'Банк Восток', color: '#003e7e' },
  { name: 'Таскомбанк', color: '#f6a800' },
  { name: 'Укрексімбанк', color: '#005baa' },
  { name: 'Радабанк', color: '#e85d25' },
  { name: 'Клірінговий Дім', color: '#1f4e9c' },
  { name: 'Правекс Банк', color: '#00843d' },
  { name: 'Банк Львів', color: '#ad1f2d' },
  { name: 'Credit Agricole', color: '#00a19a' },
  { name: 'ОТП Банк', color: '#52ae30' },
  { name: 'Юнекс Банк', color: '#0072bc' },
  { name: 'Південний', color: '#0a6ebd' },
  { name: 'Альтбанк (Неос Банк)', color: '#7b3fe4' },
  { name: 'Банк Грант', color: '#c9971c' },
  { name: 'Сенс Банк', color: '#ff5c35' },
  { name: 'Ощадбанк', color: '#00703c' },
  { name: 'Укрсиббанк', color: '#00915a' },
  { name: 'Піреус Банк', color: '#002f6c' },
  { name: 'ПроКредит Банк', color: '#d6001c' },
  { name: 'РВС Банк', color: '#2b3990' },
  { name: 'Комінбанк', color: '#0054a6' },
  { name: 'Індустріалбанк', color: '#1d428a' },
  { name: 'Скай Банк', color: '#00aeef' },
  { name: 'Кристалбанк', color: '#6a2c91' },
  { name: 'Агропросперіс Банк', color: '#78be20' },
  { name: 'Міжнародний інвестиційний банк', color: '#00467f' },
  { name: 'Універсал Банк', color: '#e31e24' },
  { name: 'БТА Банк', color: '#00a6d6' },
  { name: 'BIS24', color: '#0d47a1' },
  { name: 'CAPIbank', color: '#2d2d8f' },
  { name: 'ICU', color: '#00205b' },
  { name: 'Oxibank', color: '#00c389' },
  { name: 'Банк 3/4', color: '#ffcf00' },
  { name: 'МоторБанк', color: '#e2001a' },
  { name: 'NovaPay', color: '#7e3ff2' },
];

/** Старі назви з першої версії → нові, щоб збережені картки не «загубили» банк і колір. */
const ALIASES: Record<string, string> = {
  monobank: 'Монобанк',
  privatbank: 'ПриватБанк',
  sense: 'Сенс Банк',
  'a-bank': 'А-Банк',
  pumb: 'ПУМБ',
  raiffeisen: 'Райффайзен Банк',
  oschadbank: 'Ощадбанк',
  otp: 'ОТП Банк',
  kredobank: 'Кредобанк',
  ukrsibbank: 'Укрсиббанк',
  'o.bank': 'Ідея Банк (O.Bank)',
  obank: 'Ідея Банк (O.Bank)',
  novapay: 'NovaPay',
};

/** Додаткові слова для пошуку банку (латиницею, скорочення). */
const KEYWORDS: Record<string, string> = {
  'Монобанк': 'monobank mono моно',
  'ПриватБанк': 'privatbank privat приват privat24',
  'ПУМБ': 'pumb пумб',
  'А-Банк': 'a-bank abank abank24 абанк',
  'Райффайзен Банк': 'raiffeisen raif аваль aval',
  'Банк Власний Рахунок': 'vlasnyi',
  'Банк Кредит Дніпро': 'credit dnipro kd bank.kd кредит дніпро днепр',
  'Ідея Банк (O.Bank)': 'idea obank o.bank ідея',
  'Кредобанк': 'kredobank kredo',
  'Укргазбанк': 'ukrgasbank ukrgaz',
  'Таскомбанк': 'taskombank taskom',
  'Укрексімбанк': 'ukreximbank exim',
  'Правекс Банк': 'pravex',
  'Банк Львів': 'lviv',
  'ОТП Банк': 'otp',
  'Південний': 'pivdenny pivdennyi південний',
  'Альтбанк (Неос Банк)': 'altbank neos',
  'Сенс Банк': 'sense альфа alfa',
  'Ощадбанк': 'oschadbank oschad ощад',
  'Укрсиббанк': 'ukrsibbank ukrsib укрсиб',
  'ПроКредит Банк': 'procredit прокредит',
  'Піреус Банк': 'piraeus',
  'Універсал Банк': 'universal',
  'NovaPay': 'novapay нова пей новапей',
};

/** Текст, по якому шукається банк: назва + ключові слова. */
export const bankSearchText = (name: string) => `${name} ${KEYWORDS[name] ?? ''}`.toLowerCase();

export const canonicalBank = (bank: string) => ALIASES[bank.trim().toLowerCase()] ?? bank;

const FALLBACK = ['#0891b2', '#db2777', '#9333ea', '#ea580c', '#0d9488', '#4f46e5'];

export function bankColor(bank: string): string {
  const name = canonicalBank(bank).trim().toLowerCase();
  const preset = BANKS.find((b) => b.name.toLowerCase() === name);
  if (preset) return preset.color;
  let h = 0;
  for (const ch of bank) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return FALLBACK[h % FALLBACK.length];
}

// ---------- Номер картки / IBAN ----------

/** Прибирає пробіли й дефіси, літери у верхній регістр. */
export const normalizeAccount = (s: string) => s.replace(/[\s-]/g, '').toUpperCase();

export type AccountKind = 'card' | 'iban';

/** Визначає тип номера: картка (13–19 цифр) чи IBAN (напр. UA + 27 цифр). null, якщо формат невірний. */
export function accountKind(raw: string): AccountKind | null {
  const s = normalizeAccount(raw);
  if (/^\d{13,19}$/.test(s)) return 'card';
  if (/^UA\d{27}$/.test(s)) return 'iban';
  if (/^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$/.test(s) && !s.startsWith('UA')) return 'iban';
  return null;
}

/** Групи по 4 символи для зручного читання. */
export const formatAccount = (raw: string) => normalizeAccount(raw).replace(/(.{4})(?=.)/g, '$1 ');

export const last4Of = (raw: string) => normalizeAccount(raw).slice(-4);

export const cardLabel = (c: CardLike) =>
  `${c.isFop ? 'ФОП ' : ''}${c.bank}${c.nickname ? ' ' + c.nickname : ''} ••${c.last4}`;
export const cardShort = (c: CardLike) => `${c.isFop ? 'ФОП ' : ''}${c.bank} ••${c.last4}`;

/** Комісія банку: відсоток від суми + фіксована частина (якщо сума > 0). */
export const feeFor = (amount: number, pct: number, fixed = 0) =>
  amount > 0 ? Math.round((amount * pct) / 100 * 100 + fixed * 100) / 100 : 0;

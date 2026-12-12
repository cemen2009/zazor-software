export type Direction = 'sell' | 'buy';
export type CardStatus = 'active' | 'paused' | 'blocked' | 'archived';
export type ExFeeMode = 'none' | 'maker' | 'taker' | 'custom';
export type Settlement = 'cards' | 'transit';
/** Що рахується в оборот картки: надходження (продаж USDT), списання (купівля USDT) чи обидва. */
export type TurnoverMode = 'in' | 'out' | 'both';

export interface Card {
  id: string;
  bank: string;
  nickname: string;
  /** Повний номер картки або IBAN (без пробілів). У старих записах може бути відсутній. */
  number?: string;
  /** Останні 4 символи номера, для коротких підписів. */
  last4: string;
  /** Рахунок ФОП. */
  isFop: boolean;
  status: CardStatus;
  blockReason: string;
  /** Баланс, введений вручну на момент balanceSetAt. Поточний баланс = база + рух по угодах після цього моменту. */
  balanceBase: number;
  balanceSetAt: string;
  frozen: number;
  frozenReason: string;
  dailyLimit: number;
  monthlyLimit: number;
  dailyOps: number;
  monthlyOps: number;
  maxSingle: number | null;
  defaultFeePct: number;
  /** Фіксована частина комісії банку, ₴ (напр. 0,5% + 5 ₴). */
  defaultFeeFixed?: number;
  warnPct: number;
  notes: string;
  createdAt: string;
}

export interface Allocation {
  cardId: string;
  amount: number;
  fee: number;
}

export interface Deal {
  id: string;
  ts: string;
  platform: string;
  direction: Direction;
  /** Сума ордера в гривні (Fiat Amount). */
  uah: number;
  price: number;
  exFeeMode: ExFeeMode;
  exFeeCustom: number;
  exFeeCustomUnit: 'pct' | 'usdt';
  /** Комісія біржі в USDT, розрахована на момент збереження. */
  exFee: number;
  settlement: Settlement;
  allocations: Allocation[];
  counterparty: string;
  memo: string;
  /**
   * Коли угоду ВНЕСЕНО в програму (не дата самої угоди).
   * Баланс картки/біржі змінюють угоди, внесені після того, як баланс було звірено вручну.
   */
  createdAt?: string;
}

export type ExpenseCategory = 'retail' | 'utility' | 'topup' | 'other';

export interface Expense {
  id: string;
  date: string; // YYYY-MM-DD
  /** Картка, з якої списано. Може бути порожньою, якщо прогрів записано на банк загалом. */
  cardId: string;
  /** Банк прогріву. Прогрів іде на банк, а не на окремий рахунок. Якщо не вказано, береться банк картки. */
  bank?: string;
  category: ExpenseCategory;
  amount: number;
  note: string;
}

export interface PlanCell {
  amount: number;
  comment?: string;
  done?: boolean;
}

export interface ExchangeBalance {
  base: number;
  setAt: string;
}

export interface Settings {
  usdtRate: number;
  startCapital: number;
  turnoverMode: TurnoverMode;
  makerPct: number;
  takerUsdt: number;
  platforms: string[];
  exchangeBalances: Record<string, ExchangeBalance>;
  theme: 'light' | 'dark';
}

export interface DataState {
  cards: Card[];
  deals: Deal[];
  expenses: Expense[];
  plans: Record<string, PlanCell>;
  /** Призначення прогріву за день (як колонка «Призначення» в Excel). */
  warmNotes: Record<string, string>;
  settings: Settings;
}

import { useStored } from '../lib/useStored';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Download, MessageSquare } from 'lucide-react';
import { useCards, useSettings } from '../api/hooks';
import { useWarmup } from '../api/grid';
import type { CardVM, ExpenseVM } from '../api/convert';

type Card = CardVM;
type ExpenseCategory = ExpenseVM['category'];
import { bankColor, canonicalBank, cardLabel } from '../lib/banks';
import { MONTHS, WEEKDAYS, dateShort, dayKey, keyToDate, num, parseNum, todayKey, uah, inputNum } from '../lib/format';
import { BankDot, Btn, Field, Kpi, NumInput, Select, TextInput, cx } from '../components/ui';
import { UndoRedo } from '../components/UndoRedo';
import type { Page } from '../components/Layout';

const CATEGORIES: { value: ExpenseCategory; label: string }[] = [
  { value: 'retail', label: 'Покупка' },
  { value: 'utility', label: 'Комунальні / зв’язок' },
  { value: 'topup', label: 'Поповнення' },
  { value: 'other', label: 'Інше' },
];

interface BankCol {
  bank: string;
  /** Звичайні (не ФОП) рахунки цього банку. */
  cards: Card[];
  active: boolean;
}

/**
 * Прогрів: таблиця як в Excel. Рядки = дні, колонки = БАНКИ (прогрів іде на банк, а не на рахунок),
 * рахунки ФОП не прогріваються й не показуються. Праворуч «Призначення» дня, внизу кількість і сума.
 */
export function Warmup({ go }: { go: (p: Page) => void }) {
  const cards = useCards().data ?? [];
  const settings = useSettings().data ?? { usdtRate: 0 };
  const { expenses, warmNotes, setWarmBank, setWarmNote } = useWarmup(cards);
  const [month, setMonth] = useState(() => {
    const n = new Date();
    return new Date(n.getFullYear(), n.getMonth(), 1);
  });
  const [showInactive, setShowInactive] = useStored('warmup.inactive', false);
  const [pop, setPop] = useState<{ date: string; bank: string; x: number; y: number } | null>(null);

  const today = todayKey();
  const nDays = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const dates = Array.from({ length: nDays }, (_, i) => dayKey(new Date(month.getFullYear(), month.getMonth(), i + 1)));
  const monthPrefix = dayKey(month).slice(0, 7);

  // Банк кожної витрати
  const withBank = useMemo(() => expenses.map((e) => ({ e, bank: e.bank })), [expenses]);

  // Колонки: банки зі звичайними (не ФОП) рахунками
  const allCols = useMemo(() => {
    const m = new Map<string, BankCol>();
    for (const c of cards) {
      if (c.isFop) continue;
      const bank = canonicalBank(c.bank);
      const col = m.get(bank) ?? { bank, cards: [], active: false };
      col.cards.push(c);
      if (c.status === 'active') col.active = true;
      m.set(bank, col);
    }
    // Банк, який уже прогрівався, але його картку видалили: теж показуємо, щоб сума не зникла
    for (const { bank } of withBank) if (bank && !m.has(bank)) m.set(bank, { bank, cards: [], active: false });
    return Array.from(m.values());
  }, [cards, withBank]);

  // Банки з прогрівом у цьому місяці показуємо завжди, навіть якщо всі рахунки вже неактивні.
  const warmedThisMonth = new Set(withBank.filter((x) => x.e.date.startsWith(monthPrefix)).map((x) => x.bank));
  const cols = allCols.filter(
    (b) => b.active || warmedThisMonth.has(b.bank) || (showInactive && b.cards.some((c) => c.status !== 'archived')),
  );

  // Сума витрат по (дата, банк)
  const cell = useMemo(() => {
    const m = new Map<string, { amount: number; note: string; category: ExpenseCategory; cardId: string }>();
    for (const { e, bank } of withBank) {
      const k = `${e.date}|${bank}`;
      const cur = m.get(k);
      m.set(
        k,
        cur
          ? { ...cur, amount: cur.amount + e.amount, note: [cur.note, e.note].filter(Boolean).join('; ') }
          : { amount: e.amount, note: e.note, category: e.category, cardId: e.cardId },
      );
    }
    return m;
  }, [withBank]);

  // Останній прогрів кожного банку (до сьогодні включно)
  const lastWarm = useMemo(() => {
    const m = new Map<string, string>();
    for (const { e, bank } of withBank) if (e.date <= today && (!m.get(bank) || e.date > m.get(bank)!)) m.set(bank, e.date);
    return m;
  }, [withBank, today]);

  const colStats = cols.map((b) => {
    let count = 0, sum = 0, zero = 0;
    for (const d of dates) {
      const v = cell.get(`${d}|${b.bank}`);
      if (v) { count++; sum += v.amount; if (!v.amount) zero++; }
    }
    const last = lastWarm.get(b.bank);
    const daysAgo = last ? Math.round((keyToDate(today).getTime() - keyToDate(last).getTime()) / 86400000) : null;
    return { b, count, sum, zero, daysAgo };
  });
  const totalSum = colStats.reduce((s, x) => s + x.sum, 0);
  const totalCount = colStats.reduce((s, x) => s + x.count, 0);
  const activeStats = colStats.filter((x) => x.b.active);
  const notWarmed = activeStats.filter((x) => x.count === 0).length;
  // Прогріви «з особистих» (0 ₴) рахуються в кількість, але не в суму.
  const zeroCount = colStats.reduce((s, x) => s + x.zero, 0);
  const longest = (() => {
    const never = activeStats.find((x) => x.daysAgo === null);
    if (never) return { name: never.b.bank, sub: 'ще жодного разу' };
    const w = activeStats.filter((x) => x.daysAgo !== null).sort((a, b) => b.daysAgo! - a.daysAgo!)[0];
    return w ? { name: w.b.bank, sub: `${w.daysAgo} дн. тому` } : { name: '—', sub: undefined };
  })();

  const gridRef = useRef<HTMLTableElement>(null);
  const focusCell = (r: number, c: number) => {
    const el = gridRef.current?.querySelector<HTMLInputElement>(`input[data-r="${r}"][data-c="${c}"]`);
    if (el) { el.focus(); el.select(); }
  };

  const exportCsv = () => {
    const head = ['Дата', ...cols.map((b) => b.bank), 'Призначення'];
    const lines = dates.map((d) => [d, ...cols.map((b) => cell.get(`${d}|${b.bank}`)?.amount ?? ''), `"${(warmNotes[d] ?? '').replace(/"/g, '""')}"`].join(';'));
    const blob = new Blob(['﻿' + [head.join(';'), ...lines].join('\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `zazor-warmup-${monthPrefix}.csv`;
    a.click();
  };

  return (
    <div className="space-y-3" onClick={() => pop && setPop(null)}>
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-[20px] font-semibold tracking-tight">Прогрів банків</h1>
        <span className="text-[12px] text-muted">Прогрів іде на банк, а не на рахунок. Рахунки ФОП не прогріваються.</span>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <UndoRedo />
          <div className="flex items-center rounded border border-line bg-surface">
            <button className="cursor-pointer px-2 py-1.5 hover:bg-subtle" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}><ChevronLeft size={14} /></button>
            <span className="w-32 text-center text-[13px] font-medium">{MONTHS[month.getMonth()]} {month.getFullYear()}</span>
            <button className="cursor-pointer px-2 py-1.5 hover:bg-subtle" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}><ChevronRight size={14} /></button>
          </div>
          <Btn onClick={() => { const n = new Date(); setMonth(new Date(n.getFullYear(), n.getMonth(), 1)); }}>Сьогодні</Btn>
          <Btn onClick={exportCsv}><Download size={14} /> CSV</Btn>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Kpi label="Витрачено на прогрів" value={uah(totalSum, 2)} sub={settings.usdtRate ? `≈ ${num(totalSum / settings.usdtRate)} USDT · віднімається від заробітку` : undefined} />
        <Kpi label="Прогрівів за місяць" value={totalCount} sub={zeroCount ? `з них ${zeroCount} з особистих (0 ₴)` : 'заповнених клітинок'} />
        <Kpi label="Банків без прогріву" value={notWarmed} tone={notWarmed ? 'warn' : 'pos'} sub={`з ${activeStats.length} активних банків`} />
        <Kpi label="Найдовше без прогріву" value={longest.name} sub={longest.sub} />
      </div>

      {!cols.length ? (
        <div className="rounded-lg border border-dashed border-line-strong bg-surface p-8 text-center">
          <div className="font-medium">Немає банків для прогріву</div>
          <div className="mt-1 text-[12px] text-muted">Колонки беруться з активних карток (крім рахунків ФОП) на сторінці «Картки».</div>
          <Btn variant="primary" className="mt-3" onClick={() => go('cards')}>До карток</Btn>
        </div>
      ) : (
        <div className="rounded-lg border border-line bg-surface">
          <div className="flex flex-wrap items-center gap-3 border-b border-line px-3 py-2 text-[11px] text-muted">
            <label className="flex cursor-pointer items-center gap-1">
              <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Показати неактивні банки
            </label>
            <span>Впишіть суму в клітинку (Enter / стрілки для переходу). <b>0</b> = прогрів з особистих коштів: рахується як прогрів, але не як витрата. Порожня клітинка = прогріву не було. Значок 💬: категорія, картка й нотатка.</span>
          </div>
          <div className="max-h-[calc(100vh-280px)] overflow-auto">
            <table ref={gridRef} className="w-full border-separate border-spacing-0 text-[12px]">
              <thead>
                <tr>
                  <th className="sticky left-0 top-0 z-30 w-[86px] border-b border-r border-line bg-bg px-2 py-1.5 text-left text-[11px] font-medium uppercase text-muted">Дата</th>
                  {colStats.map(({ b, daysAgo }) => (
                    <th
                      key={b.bank}
                      className="sticky top-0 z-20 min-w-[104px] border-b border-r border-line bg-bg px-2 py-1.5 text-left font-medium"
                      style={{ boxShadow: `inset 0 3px 0 ${bankColor(b.bank)}` }}
                      title={b.cards.map(cardLabel).join('\n') || 'Картку видалено'}
                    >
                      <div className="flex items-center gap-1">
                        <BankDot color={bankColor(b.bank)} className="h-2 w-2" />
                        <span className="truncate text-[12px]">{b.bank}</span>
                        {b.cards.length > 1 && <span className="rounded bg-subtle px-1 text-[9px] text-muted">{b.cards.length} рах.</span>}
                        {!b.active && <span className="rounded bg-subtle px-1 text-[9px] text-muted">неактивний</span>}
                      </div>
                      <div className={cx('text-[10px] font-normal', daysAgo === null || daysAgo > 7 ? 'text-warn' : 'text-faint')}>
                        {daysAgo === null ? 'ще не прогрівався' : daysAgo === 0 ? 'прогрів сьогодні' : `останній ${daysAgo} дн. тому`}
                      </div>
                    </th>
                  ))}
                  <th className="sticky top-0 z-20 min-w-[280px] border-b border-line bg-bg px-2 py-1.5 text-left text-[11px] font-medium uppercase text-muted">Призначення</th>
                </tr>
              </thead>
              <tbody>
                {dates.map((d, r) => {
                  const dt = keyToDate(d);
                  const wd = dt.getDay();
                  const weekend = wd === 0 || wd === 6;
                  const isToday = d === today;
                  return (
                    <tr key={d} className={isToday ? 'bg-info-soft/40' : ''}>
                      <td className={cx('sticky left-0 z-10 border-b border-r border-line px-2 py-1', isToday ? 'solid-info' : weekend ? 'solid-neg' : 'bg-surface')}>
                        <div className="flex items-center gap-1.5 whitespace-nowrap">
                          <span className={cx('w-5 text-[10px] font-semibold uppercase', weekend ? 'text-neg' : 'text-muted')}>{WEEKDAYS[wd]}</span>
                          <span className="font-medium num">{dateShort(dt)}</span>
                        </div>
                        {isToday && <span className="rounded bg-info px-1 text-[9px] font-semibold text-white">СЬОГОДНІ</span>}
                      </td>
                      {cols.map((b, ci) => {
                        const v = cell.get(`${d}|${b.bank}`);
                        return (
                          <WarmCell
                            key={b.bank}
                            r={r}
                            c={ci}
                            amount={v ? v.amount : null}
                            hasNote={!!v?.note}
                            note={v?.note}
                            onCommit={(a) => setWarmBank(d, b.bank, { amount: a })}
                            onNav={(dr, dc) => focusCell(r + dr, ci + dc)}
                            onMenu={(x, y) => setPop({ date: d, bank: b.bank, x, y })}
                          />
                        );
                      })}
                      <NoteCell value={warmNotes[d] ?? ''} onCommit={(t) => setWarmNote(d, t)} />
                    </tr>
                  );
                })}
              </tbody>
              <tfoot className="[&_td]:sticky [&_td]:z-10">
                <tr className="h-7">
                  <td className="left-0 !z-20 whitespace-nowrap border-r border-t border-line px-2 text-[10px] font-semibold uppercase text-muted solid-bg" style={{ bottom: 28 }}>Кількість</td>
                  {colStats.map((x) => (
                    <td key={x.b.bank} className={cx('border-r border-t border-line px-2 text-center font-semibold num solid-bg', !x.count && 'text-warn')} style={{ bottom: 28 }}>{x.count}</td>
                  ))}
                  <td className="border-t border-line px-2 text-[11px] text-muted solid-bg" style={{ bottom: 28 }}>Разом прогрівів: <b className="text-ink">{totalCount}</b></td>
                </tr>
                <tr className="h-7 font-semibold">
                  <td className="left-0 !z-20 whitespace-nowrap border-r border-t border-line px-2 text-[10px] font-semibold uppercase text-muted solid-pos" style={{ bottom: 0 }}>Сума</td>
                  {colStats.map((x) => (
                    <td key={x.b.bank} className="whitespace-nowrap border-r border-t border-line px-2 text-right num solid-pos" style={{ bottom: 0 }}>{x.sum ? uah(x.sum, 2) : '—'}</td>
                  ))}
                  <td className="whitespace-nowrap border-t border-line px-2 text-[11px] solid-pos" style={{ bottom: 0 }}>Разом: {uah(totalSum, 2)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
      )}

      {pop && (() => {
        const col = allCols.find((b) => b.bank === pop.bank);
        const v = cell.get(`${pop.date}|${pop.bank}`);
        return (
          <WarmPopover
            key={pop.date + pop.bank}
            {...pop}
            bankCards={col?.cards ?? []}
            amount={v ? v.amount : null}
            note={v?.note ?? ''}
            category={v?.category ?? 'retail'}
            cardId={v?.cardId ?? (col?.cards.find((c) => c.status === 'active') ?? col?.cards[0])?.id ?? ''}
            onClose={() => setPop(null)}
            onSave={(p) => { setWarmBank(pop.date, pop.bank, p); setPop(null); }}
          />
        );
      })()}
    </div>
  );
}

function WarmCell({
  r, c, amount, hasNote, note, onCommit, onNav, onMenu,
}: {
  r: number; c: number; amount: number | null; hasNote: boolean; note?: string;
  onCommit: (v: number | null) => void; onNav: (dr: number, dc: number) => void; onMenu: (x: number, y: number) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [val, setVal] = useState('');
  const shown = amount === null ? '' : num(amount);
  useEffect(() => {
    if (!editing) setVal(shown);
  }, [shown, editing]);

  return (
    <td
      title={amount === 0 ? 'Прогрів з особистих коштів (0 ₴)' : undefined}
      className={cx('relative border-b border-r border-line p-0', amount !== null && (amount > 0 ? 'bg-pos-soft text-pos' : 'bg-info-soft text-info'))}
      onContextMenu={(e) => { e.preventDefault(); e.stopPropagation(); onMenu(e.clientX, e.clientY); }}
    >
      <div className="flex items-center">
        <input
          data-r={r}
          data-c={c}
          value={editing ? val : shown}
          onFocus={(e) => {
            setEditing(true);
            setVal(amount === null ? '' : String(amount));
            const t = e.target;
            requestAnimationFrame(() => t.select());
          }}
          onChange={(e) => setVal(e.target.value.replace(/[^\d\s.,]/g, ''))}
          onBlur={() => {
            setEditing(false);
            // Порожньо = прогріву не було; 0 = прогрів з особистих коштів.
            const v = val.trim() === '' ? null : Math.round(parseNum(val) * 100) / 100;
            if (v !== amount) onCommit(v);
          }}
          onKeyDown={(e) => {
            const t = e.currentTarget;
            if (e.key === 'Enter' || e.key === 'ArrowDown') { e.preventDefault(); t.blur(); onNav(1, 0); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); t.blur(); onNav(-1, 0); }
            else if (e.key === 'ArrowRight' && t.selectionStart === t.value.length) { e.preventDefault(); t.blur(); onNav(0, 1); }
            else if (e.key === 'ArrowLeft' && t.selectionStart === 0 && t.selectionEnd === 0) { e.preventDefault(); t.blur(); onNav(0, -1); }
            else if (e.key === 'Escape') { setVal(amount === null ? '' : String(amount)); t.blur(); }
          }}
          className="h-7 w-full min-w-0 bg-transparent px-2 text-right text-[12px] font-medium outline-none num focus:bg-surface focus:ring-2 focus:ring-info focus:ring-inset"
        />
        <button
          tabIndex={-1}
          title={note || 'Категорія й нотатка'}
          onClick={(e) => { e.stopPropagation(); onMenu(e.clientX, e.clientY); }}
          className={cx('mr-1 shrink-0 cursor-pointer rounded p-0.5', hasNote ? 'text-pos' : 'text-transparent hover:text-faint')}
        >
          <MessageSquare size={11} />
        </button>
      </div>
    </td>
  );
}

function NoteCell({ value, onCommit }: { value: string; onCommit: (t: string) => void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return (
    <td className="border-b border-line p-0">
      <input
        value={v}
        onChange={(e) => setV(e.target.value)}
        onBlur={() => v !== value && onCommit(v.trim())}
        onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
        placeholder=""
        title={v}
        className="h-7 w-full min-w-0 bg-transparent px-2 text-[12px] outline-none focus:bg-surface focus:ring-2 focus:ring-info focus:ring-inset"
      />
    </td>
  );
}

function WarmPopover({
  date, bank, x, y, bankCards, amount, note, category, cardId, onClose, onSave,
}: {
  date: string; bank: string; x: number; y: number; bankCards: Card[]; amount: number | null; note: string; category: ExpenseCategory; cardId: string;
  onClose: () => void; onSave: (p: { amount: number | null; category: ExpenseCategory; note: string; cardId?: string }) => void;
}) {
  const [a, setA] = useState(amount === null ? '' : amount === 0 ? '0' : inputNum(amount));
  const [cat, setCat] = useState<ExpenseCategory>(category);
  const [n, setN] = useState(note);
  const [card, setCard] = useState(cardId);
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [onClose]);
  const left = Math.min(x, window.innerWidth - 290);
  const top = Math.min(y, window.innerHeight - 360);
  const save = () =>
    onSave({ amount: a.trim() === '' ? null : Math.round(parseNum(a) * 100) / 100, category: cat, note: n.trim(), cardId: card });
  return (
    <div className="fixed z-50 w-[280px] rounded-md border border-line-strong bg-surface p-3 shadow-xl" style={{ left, top }} onClick={(e) => e.stopPropagation()}>
      <div className="mb-2 flex items-center gap-1.5 text-[12px] font-semibold">
        <BankDot color={bankColor(bank)} className="h-2 w-2" /> {bank} · {dateShort(keyToDate(date))}
      </div>
      <div className="space-y-2" onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), save())}>
        <Field label="Сума (₴)" hint="0 = з особистих коштів (прогрів є, витрати немає). Порожньо = без прогріву."><NumInput autoFocus value={a} onChange={setA} suffix="₴" /></Field>
        <Field label="Категорія">
          <Select value={cat} onChange={(e) => setCat(e.target.value as ExpenseCategory)}>
            {CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </Select>
        </Field>
        {bankCards.length > 1 && (
          <Field label="З якого рахунку списано" hint="Для балансу картки. На прогрів банку не впливає.">
            <Select value={card} onChange={(e) => setCard(e.target.value)}>
              <option value="">Не вказувати</option>
              {bankCards.map((c) => <option key={c.id} value={c.id}>{cardLabel(c)}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Нотатка"><TextInput value={n} onChange={(e) => setN(e.target.value)} placeholder="Напр. Київстар, АТБ" /></Field>
        <div className="grid grid-cols-2 gap-1.5">
          <Btn size="sm" variant="primary" onClick={save}>Зберегти</Btn>
          <Btn size="sm" variant="danger" onClick={() => onSave({ amount: null, category: cat, note: '' })}>Очистити</Btn>
        </div>
        <button className="w-full cursor-pointer text-[11px] text-muted hover:text-ink" onClick={onClose}>Закрити (Esc)</button>
      </div>
    </div>
  );
}


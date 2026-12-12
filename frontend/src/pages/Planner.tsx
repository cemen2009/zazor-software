import { useStored } from '../lib/useStored';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Download, MessageSquare, Plus, ArrowRight, Check } from 'lucide-react';
import { useUi } from '../lib/store';
import { planKey, type CardVM, type PlanCellVM } from '../api/convert';
import { useCards, useSettings } from '../api/hooks';
import { usePlanner } from '../api/grid';

type Card = CardVM;
type PlanCell = PlanCellVM;
const limitKey = (c: Card) => c.limitGroupId;
import { bankColor, cardShort } from '../lib/banks';
import { MONTHS, WEEKDAYS, dateShort, dayKey, keyToDate, num, parseNum, short, todayKey, uah, inputNum } from '../lib/format';
import { Badge, BankDot, Bar, Btn, Field, Kpi, Modal, NumInput, Segmented, TextArea, TextInput, cx } from '../components/ui';
import type { Page } from '../components/Layout';
import { UndoRedo } from '../components/UndoRedo';

type CellState = 'empty' | 'planned' | 'done' | 'partial' | 'missed';

function cellState(date: string, today: string, plan: PlanCell | undefined, fact: number): CellState {
  if (!plan?.amount) return 'empty';
  if (plan.done || fact >= plan.amount - 0.01) return 'done';
  if (date < today) return fact > 0 ? 'partial' : 'missed';
  if (date === today && fact > 0) return 'partial';
  return 'planned';
}

export function Planner({ go }: { go: (p: Page) => void }) {
  const cards = useCards().data ?? [];
  const settings = useSettings().data ?? { usdtRate: 0, turnoverMode: 'out' as const };
  const toast = useUi((s) => s.toast);
  const [month, setMonth] = useState(() => {
    const n = new Date();
    return new Date(n.getFullYear(), n.getMonth(), 1);
  });
  const planner = usePlanner(dayKey(month));
  const { plans, setPlan, setPlans } = planner;
  const [showInactive, setShowInactive] = useStored('planner.inactive', false);
  const [pop, setPop] = useState<{ date: string; cardId: string; x: number; y: number } | null>(null);
  const [fill, setFill] = useState(false);

  const today = todayKey();
  // Факт рахує сервер: для карток — за налаштуванням (списання), для рахунків ФОП — надходження
  const fact = (date: string, cardId: string) => planner.fact[planKey(date, cardId)] ?? 0;
  const groupMembers = (c: Card) => cards.filter((x) => x.limitGroupId === c.limitGroupId);

  const bankOrder = new Map<string, number>();
  cards.forEach((c) => !bankOrder.has(c.bank) && bankOrder.set(c.bank, bankOrder.size));
  const cols = cards
    .filter((c) => (showInactive ? c.status !== 'archived' : c.status === 'active'))
    .map((c, i) => ({ c, i }))
    .sort((a, b) => bankOrder.get(a.c.bank)! - bankOrder.get(b.c.bank)! || Number(a.c.isFop) - Number(b.c.isFop) || a.i - b.i)
    .map((x) => x.c);
  const nDays = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const dates = Array.from({ length: nDays }, (_, i) => dayKey(new Date(month.getFullYear(), month.getMonth(), i + 1)));

  const colStats = cols.map((c) => {
    let planned = 0, factSum = 0, planLeft = 0;
    for (const d of dates) {
      const p = plans[planKey(d, c.id)]?.amount ?? 0;
      const f = fact(d, c.id);
      planned += p;
      factSum += f;
      if (d >= today) planLeft += Math.max(0, p - f);
    }
    return { c, planned, factSum, planLeft };
  });

  // Ліміти й операції: картки одного банку — спільно (колонки поруч), рахунок ФОП — окремо, на вхід
  const bankGroups: { bank: string; span: number; lead: Card; bankFact: number; ops: number; remaining: number }[] = [];
  for (const c of cols) {
    const last = bankGroups[bankGroups.length - 1];
    if (last && last.bank === limitKey(c)) { last.span++; continue; }
    const lead = groupMembers(c).find((x) => x.status !== 'archived') ?? c;
    // Використання групи за показаний місяць — з сервера (GET /plans → groupUsage)
    const usage = planner.groupUsage[c.limitGroupId] ?? { turnover: 0, ops: 0 };
    // Залишок = доступний місячний ліміт банку − те, що вже списано з усіх його рахунків
    bankGroups.push({ bank: limitKey(c), span: 1, lead, bankFact: usage.turnover, ops: usage.ops, remaining: lead.monthlyLimit - usage.turnover });
  }
  const groupOf = (c: Card) => bankGroups.find((g) => g.bank === limitKey(c))!;
  const totalPlanned = colStats.reduce((s, x) => s + x.planned, 0);
  const totalFact = colStats.reduce((s, x) => s + x.factSum, 0);
  const totalLimit = bankGroups.reduce((s, g) => s + g.lead.monthlyLimit, 0);
  const totalBankFact = bankGroups.reduce((s, g) => s + g.bankFact, 0);
  const totalPlanLeft = colStats.reduce((s, x) => s + x.planLeft, 0);
  const factWord = settings.turnoverMode === 'in' ? 'зараховано' : settings.turnoverMode === 'both' ? 'прокручено' : 'списано';

  // Невиконане (до сьогодні)
  const missed: { date: string; card: Card; rest: number; comment?: string }[] = [];
  for (const d of dates) {
    if (d >= today) continue;
    for (const c of cols) {
      const p = plans[planKey(d, c.id)];
      const f = fact(d, c.id);
      const st = cellState(d, today, p, f);
      if (st === 'missed' || st === 'partial') missed.push({ date: d, card: c, rest: p!.amount - f, comment: p!.comment });
    }
  }
  // Невиконане з попередніх місяців теж показуємо в правій панелі тільки для поточного місяця.
  const overdueSum = missed.reduce((s, m) => s + m.rest, 0);
  const commentCount = missed.filter((m) => m.comment).length;

  const moveToToday = (items: { date: string; card: Card }[]) => {
    const before: Record<string, PlanCell | null> = {};
    const after: Record<string, PlanCell | null> = {};
    let moved = 0;
    for (const { date, card } of items) {
      const k = planKey(date, card.id);
      const tk = planKey(today, card.id);
      const p = after[k] !== undefined ? after[k] : plans[k];
      if (!p) continue;
      const f = fact(date, card.id);
      const rest = Math.max(0, p.amount - f);
      if (!(k in before)) before[k] = plans[k] ?? null;
      if (!(tk in before)) before[tk] = plans[tk] ?? null;
      const tCur = after[tk] !== undefined ? after[tk] : plans[tk];
      after[k] = f > 0 ? { amount: f, done: true } : null;
      after[tk] = { ...(tCur ?? { amount: 0 }), amount: (tCur?.amount ?? 0) + rest };
      moved += rest;
    }
    setPlans(after);
    const label = items.length === 1 ? `з ${dateShort(keyToDate(items[0].date))} ` : '';
    toast(`${uah(moved)} перенесено ${label}на сьогодні`, () => setPlans(before));
    setPop(null);
  };

  const exportCsv = () => {
    const head = ['Дата', ...cols.map(cardShort)];
    const lines = dates.map((d) => [d, ...cols.map((c) => plans[planKey(d, c.id)]?.amount ?? '')].join(';'));
    const blob = new Blob(['﻿' + [head.join(';'), ...lines].join('\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `zazor-plan-${dayKey(month).slice(0, 7)}.csv`;
    a.click();
  };

  const copyPrev = () => {
    const prev = new Date(month.getFullYear(), month.getMonth() - 1, 1);
    const prevDays = new Date(prev.getFullYear(), prev.getMonth() + 1, 0).getDate();
    const cells: Record<string, PlanCell | null> = {};
    let n = 0;
    for (let i = 1; i <= Math.min(prevDays, nDays); i++) {
      const pk = dayKey(new Date(prev.getFullYear(), prev.getMonth(), i));
      const ck = dates[i - 1];
      for (const c of cols) {
        const p = plans[planKey(pk, c.id)];
        if (p?.amount && !plans[planKey(ck, c.id)]) {
          cells[planKey(ck, c.id)] = { amount: p.amount };
          n++;
        }
      }
    }
    setPlans(cells);
    toast(n ? `Скопійовано ${n} клітинок з попереднього місяця` : 'Немає що копіювати');
  };

  // Навігація стрілками
  const gridRef = useRef<HTMLTableElement>(null);
  const focusCell = (r: number, c: number) => {
    const el = gridRef.current?.querySelector<HTMLInputElement>(`input[data-r="${r}"][data-c="${c}"]`);
    if (el) {
      el.focus();
      el.select();
    }
  };

  const todayIdx = dates.indexOf(today);
  const todays = todayIdx >= 0
    ? cols.map((c) => ({ c, p: plans[planKey(today, c.id)], f: fact(today, c.id) })).filter((x) => x.p?.amount)
    : [];

  return (
    <div className="space-y-3" onClick={() => pop && setPop(null)}>
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-[20px] font-semibold tracking-tight">Планувальник</h1>
        <span className="text-[12px] text-muted">Скільки прокрутити на кожній картці в кожен день</span>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <UndoRedo />
          <div className="flex items-center rounded border border-line bg-surface">
            <button className="cursor-pointer px-2 py-1.5 hover:bg-subtle" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}><ChevronLeft size={14} /></button>
            <span className="w-32 text-center text-[13px] font-medium">{MONTHS[month.getMonth()]} {month.getFullYear()}</span>
            <button className="cursor-pointer px-2 py-1.5 hover:bg-subtle" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}><ChevronRight size={14} /></button>
          </div>
          <Btn onClick={() => { const n = new Date(); setMonth(new Date(n.getFullYear(), n.getMonth(), 1)); }}>Сьогодні</Btn>
          <Btn onClick={copyPrev} title="Скопіювати суми з попереднього місяця в порожні клітинки">Копіювати минулий місяць</Btn>
          <Btn onClick={exportCsv}><Download size={14} /> CSV</Btn>
          <Btn variant="primary" onClick={() => setFill(true)} disabled={!cols.length}><Plus size={14} /> Заповнити діапазон</Btn>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Kpi label="Заплановано на місяць" value={uah(totalPlanned)} sub={settings.usdtRate ? `≈ ${num(totalPlanned / settings.usdtRate, 0)} USDT` : undefined} />
        <div className="rounded-lg border border-line bg-surface px-3 py-2.5">
          <div className="label">Факт ({factWord})</div>
          <div className="mt-1 text-[18px] font-semibold leading-6 num">{uah(totalFact)}</div>
          <Bar used={totalFact} limit={totalPlanned || 1} tone="pos" className="mt-1" />
          <div className="mt-0.5 text-[11px] text-pos">{totalPlanned ? `${num((totalFact / totalPlanned) * 100, 1)}% плану` : '—'}</div>
        </div>
        <Kpi label="Не виконано / прострочено" value={uah(overdueSum)} tone={overdueSum ? 'warn' : undefined} sub={`${missed.length} клітинок · ${commentCount} з коментарем`} />
        <Kpi
          label="Залишок лімітів"
          value={uah(totalLimit - totalBankFact)}
          tone={totalLimit - totalBankFact < 0 ? 'neg' : 'pos'}
          sub={`ліміти банків − ${factWord} · після решти плану ${uah(totalLimit - totalBankFact - totalPlanLeft)}`}
        />
      </div>

      {!cols.length ? (
        <div className="rounded-lg border border-dashed border-line-strong bg-surface p-8 text-center">
          <div className="font-medium">Немає активних карток</div>
          <div className="mt-1 text-[12px] text-muted">Колонки планувальника беруться зі сторінки «Картки».</div>
          <Btn variant="primary" className="mt-3" onClick={() => go('cards')}>До карток</Btn>
        </div>
      ) : (
        <div className="grid gap-3 xl:grid-cols-[1fr_280px]">
          <div className="min-w-0 rounded-lg border border-line bg-surface">
            <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2 text-[11px]">
              <label className="flex cursor-pointer items-center gap-1 text-muted">
                <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Показати неактивні картки
              </label>
              <span className="ml-2 flex flex-wrap gap-1.5">
                <Badge>Заплановано</Badge>
                <Badge tone="pos">Виконано ✓</Badge>
                <Badge className="!bg-[#fefce8] !border-[#fde68a] !text-[#a16207]">Частково</Badge>
                <Badge tone="warn">Пропущено</Badge>
                <Badge tone="neg">Понад ліміт</Badge>
              </span>
              {missed.length > 0 && (
                <button className="ml-auto cursor-pointer font-medium text-warn hover:underline" onClick={() => moveToToday(missed)}>
                  » Перенести все невиконане на сьогодні ({missed.length})
                </button>
              )}
            </div>
            <div className="max-h-[calc(100vh-290px)] overflow-auto">
              <table ref={gridRef} className="w-full border-separate border-spacing-0 text-[12px]">
                <thead>
                  <tr>
                    <th className="sticky left-0 top-0 z-30 w-[86px] border-b border-r border-line bg-bg px-2 py-1.5 text-left text-[11px] font-medium uppercase text-muted">Дата</th>
                    {colStats.map(({ c }) => { const g = groupOf(c); const ops = g.ops; return (
                      <th key={c.id} className="sticky top-0 z-20 min-w-[118px] border-b border-r border-line bg-bg px-2 py-1.5 text-left font-medium" style={{ boxShadow: `inset 0 3px 0 ${bankColor(c.bank)}` }}>
                        <div className="flex items-center gap-1">
                          <BankDot color={bankColor(c.bank)} className="h-2 w-2" />
                          <span className="truncate text-[12px]">{c.bank} ••{c.last4}</span>
                          {c.isFop && <span className="rounded bg-info-soft px-1 text-[9px] text-info">ФОП</span>}
                        </div>
                        <div className="text-[10px] font-normal text-faint num">день {short(c.dailyLimit)} · міс {short(c.monthlyLimit)}</div>
                        <div className={cx('text-[10px] font-medium num', c.monthlyOps && ops > c.monthlyOps ? 'text-neg' : c.monthlyOps && ops >= c.monthlyOps * (c.warnPct / 100) ? 'text-warn' : 'text-muted')}>
                          операції {ops}/{c.monthlyOps || '∞'}{c.isFop ? ' · ФОП, на вхід' : groupMembers(c).length > 1 ? ' · банк' : ''}
                        </div>
                      </th>
                    ); })}
                    <th className="sticky top-0 z-20 min-w-[96px] border-b border-line bg-bg px-1 text-[10px] font-medium uppercase text-muted">День · разом</th>
                  </tr>
                </thead>
                <tbody>
                  {dates.map((d, r) => {
                    const dt = keyToDate(d);
                    const wd = dt.getDay();
                    const weekend = wd === 0 || wd === 6;
                    const isToday = d === today;
                    const rowStates = cols.map((c) => cellState(d, today, plans[planKey(d, c.id)], fact(d, c.id)));
                    const plannedAny = rowStates.some((s) => s !== 'empty');
                    const allDone = plannedAny && rowStates.every((s) => s === 'empty' || s === 'done');
                    const problems = rowStates.some((s) => s === 'missed' || s === 'partial') && d < today;
                    const rowBg = isToday ? 'bg-info-soft/40' : d < today ? (allDone ? 'bg-pos-soft/30' : problems ? 'bg-warn-soft/30' : '') : '';
                    return (
                      <tr key={d} className={rowBg}>
                        <td className={cx('sticky left-0 z-10 border-b border-r border-line px-2 py-1', isToday ? 'solid-info' : weekend ? 'solid-neg' : 'bg-surface')}>
                          <div className="flex items-center gap-1.5 whitespace-nowrap">
                            <span className={cx('w-5 text-[10px] font-semibold uppercase', weekend ? 'text-neg' : 'text-muted')}>{WEEKDAYS[wd]}</span>
                            <span className="font-medium num">{dateShort(dt)}</span>
                          </div>
                          {isToday && <span className="rounded bg-info px-1 text-[9px] font-semibold text-white">СЬОГОДНІ</span>}
                        </td>
                        {cols.map((c, ci) => {
                          const k = planKey(d, c.id);
                          const p = plans[k];
                          const f = fact(d, c.id);
                          return (
                            <PlanCellView
                              key={c.id}
                              r={r}
                              c={ci}
                              state={rowStates[ci]}
                              plan={p}
                              fact={f}
                              showFact={d <= today}
                              overLimit={!!p?.amount && !!c.dailyLimit && cols.filter((x) => limitKey(x) === limitKey(c)).reduce((s, x) => s + (plans[planKey(d, x.id)]?.amount ?? 0), 0) > c.dailyLimit}
                              future={d >= today}
                              onCommit={(v) => setPlan(d, c.id, { amount: v })}
                              onNav={(dr, dc) => focusCell(r + dr, ci + dc)}
                              onMenu={(x, y) => setPop({ date: d, cardId: c.id, x, y })}
                            />
                          );
                        })}
                        <td className="border-b border-line text-center">
                          {plannedAny && (
                            <span
                              className={cx('inline-flex h-4 w-4 items-center justify-center rounded border', allDone ? 'border-pos bg-pos text-white' : 'border-line-strong')}
                              title={allDone ? 'День закрито' : 'Не всі клітинки виконано'}
                            >
                              {allDone && <Check size={11} />}
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                <tfoot className="[&_td]:sticky [&_td]:z-10">
                  <FootRow label="Ліміт / міс" bottom={84} spans={bankGroups.map((g) => g.span)} values={bankGroups.map((g) => (g.lead.monthlyLimit ? uah(g.lead.monthlyLimit) : '∞'))} total={uah(totalLimit)} />
                  <FootRow label="Заплановано" bottom={56} values={colStats.map((x) => uah(x.planned))} total={uah(totalPlanned)} />
                  <FootRow label={factWord === 'списано' ? 'Списано (факт)' : `Факт (${factWord})`} bottom={28} values={colStats.map((x) => uah(x.factSum))} total={uah(totalFact)} />
                  <FootRow
                    label="Залишок"
                    bottom={0}
                    strong
                    spans={bankGroups.map((g) => g.span)}
                    values={bankGroups.map((x) =>
                      !x.lead.monthlyLimit ? (
                        '—'
                      ) : (
                        <span className={x.remaining > 0 ? 'text-pos' : x.remaining < 0 ? 'text-neg' : 'text-muted'}>
                          {x.remaining > 0 ? '+' : ''}
                          {x.remaining < 0 ? `−${num(-x.remaining, 0)} ₴ понад` : uah(x.remaining)}
                        </span>
                      ),
                    )}
                    total={<span className={totalLimit - totalBankFact >= 0 ? 'text-pos' : 'text-neg'}>{uah(totalLimit - totalBankFact)}</span>}
                  />
                </tfoot>
              </table>
            </div>
          </div>

          {/* Права панель */}
          <aside className="space-y-3">
            <div className="rounded-lg border border-line bg-surface">
              <div className="flex items-center justify-between border-b border-line px-3 py-2">
                <span className="label">Завдання на сьогодні</span>
                <Badge tone="info">{dateShort(new Date())}</Badge>
              </div>
              <div className="space-y-2 p-3">
                {!todays.length && <div className="text-[12px] text-faint">На сьогодні нічого не заплановано</div>}
                {todays.map(({ c, p, f }) => {
                  const pctDone = Math.min(100, (f / p!.amount) * 100);
                  return (
                    <div key={c.id} className="rounded border border-line p-2">
                      <div className="flex items-center gap-1.5 text-[12px] font-medium">
                        <BankDot color={bankColor(c.bank)} className="h-2 w-2" /> {cardShort(c)}
                        <span className="ml-auto">
                          {pctDone >= 100 || p!.done ? <Badge tone="pos">Готово</Badge> : f > 0 ? <Badge tone="warn">В процесі</Badge> : <Badge>Очікує</Badge>}
                        </span>
                      </div>
                      <div className="mt-1 flex justify-between text-[11px] text-muted num">
                        <span>{num(f, 0)} / {num(p!.amount, 0)} ₴</span>
                        <span>{Math.round(pctDone)}%</span>
                      </div>
                      <Bar used={f} limit={p!.amount} tone="pos" className="mt-0.5" />
                    </div>
                  );
                })}
              </div>
            </div>
            {missed.length > 0 && (
              <div className="rounded-lg border border-warn-line bg-surface">
                <div className="flex items-center justify-between border-b border-line px-3 py-2">
                  <span className="label !text-warn">Пропущено в попередні дні</span>
                  <Badge tone="warn">{missed.length}</Badge>
                </div>
                <div className="max-h-80 space-y-2 overflow-auto p-3">
                  {missed.map((m) => (
                    <div key={m.date + m.card.id} className="rounded border border-warn-line bg-warn-soft/40 p-2">
                      <div className="flex items-center justify-between text-[12px]">
                        <span className="font-medium">{dateShort(keyToDate(m.date))} · {cardShort(m.card)}</span>
                        <span className="font-semibold text-warn num">{uah(m.rest)}</span>
                      </div>
                      {m.comment && <div className="mt-0.5 text-[11px] italic text-muted">«{m.comment}»</div>}
                      <Btn size="sm" className="mt-1.5 w-full" onClick={() => moveToToday([m])}>
                        Перенести на сьогодні <ArrowRight size={12} />
                      </Btn>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </aside>
        </div>
      )}

      {pop && (
        <CellPopover
          {...pop}
          card={cards.find((c) => c.id === pop.cardId)!}
          plan={plans[planKey(pop.date, pop.cardId)]}
          fact={fact(pop.date, pop.cardId)}
          isToday={pop.date === today}
          onClose={() => setPop(null)}
          onSave={(patch) => { setPlan(pop.date, pop.cardId, patch); setPop(null); }}
          onClear={() => { setPlan(pop.date, pop.cardId, null); setPop(null); }}
          onMove={() => moveToToday([{ date: pop.date, card: cards.find((c) => c.id === pop.cardId)! }])}
        />
      )}
      {fill && <FillModal cards={cols} month={month} onClose={() => setFill(false)} />}
    </div>
  );
}

function FootRow({ label, values, total, strong, bottom, spans }: { label: string; values: React.ReactNode[]; total: React.ReactNode; strong?: boolean; bottom: number; spans?: number[] }) {
  return (
    <tr className={cx('h-7', strong && 'font-semibold')}>
      <td className={cx('left-0 !z-20 whitespace-nowrap border-r border-t border-line px-2 text-[10px] font-semibold uppercase text-muted', strong ? 'solid-pos' : 'solid-bg')} style={{ bottom }}>
        {label}
      </td>
      {values.map((v, i) => (
        <td key={i} colSpan={spans?.[i] ?? 1} className={cx('whitespace-nowrap border-r border-t border-line px-2 num', (spans?.[i] ?? 1) > 1 ? 'text-center' : 'text-right', strong ? 'solid-pos' : 'solid-bg')} style={{ bottom }}>
          {v}
        </td>
      ))}
      <td className="whitespace-nowrap border-t border-line bg-bg px-2 text-right text-[11px] font-medium num" style={{ bottom }} title="Разом">{total}</td>
    </tr>
  );
}

const STATE_CLS: Record<CellState, string> = {
  empty: '',
  planned: 'bg-subtle',
  done: 'bg-pos-soft text-pos',
  partial: 'bg-[#fefce8] text-[#a16207] dark:bg-[rgba(234,179,8,0.12)] dark:text-[#facc15]',
  missed: 'bg-warn-soft text-warn',
};

function PlanCellView({
  r, c, state, plan, fact, showFact, overLimit, future, onCommit, onNav, onMenu,
}: {
  r: number; c: number; state: CellState; plan?: PlanCell; fact: number; showFact: boolean; overLimit: boolean; future: boolean;
  onCommit: (v: number) => void; onNav: (dr: number, dc: number) => void; onMenu: (x: number, y: number) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [val, setVal] = useState('');
  const amount = plan?.amount ?? 0;
  useEffect(() => {
    if (!editing) setVal(amount ? num(amount, 0) : '');
  }, [amount, editing]);

  return (
    <td
      className={cx('relative border-b border-r border-line p-0', STATE_CLS[state], overLimit && 'outline outline-1 -outline-offset-1 outline-neg')}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onMenu(e.clientX, e.clientY);
      }}
    >
      <div className="flex items-center">
        <input
          data-r={r}
          data-c={c}
          value={editing ? val : amount ? num(amount, 0) : ''}
          placeholder={future ? '' : ''}
          onFocus={(e) => {
            setEditing(true);
            setVal(amount ? String(amount) : '');
            requestAnimationFrame(() => e.target.select());
          }}
          onChange={(e) => setVal(e.target.value.replace(/[^\d\s.,]/g, ''))}
          onBlur={() => {
            setEditing(false);
            const v = Math.round(parseNum(val));
            if (v !== amount) onCommit(v);
          }}
          onKeyDown={(e) => {
            const t = e.currentTarget;
            if (e.key === 'Enter' || e.key === 'ArrowDown') { e.preventDefault(); t.blur(); onNav(1, 0); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); t.blur(); onNav(-1, 0); }
            else if (e.key === 'ArrowRight' && t.selectionStart === t.value.length) { e.preventDefault(); t.blur(); onNav(0, 1); }
            else if (e.key === 'ArrowLeft' && t.selectionStart === 0 && t.selectionEnd === 0) { e.preventDefault(); t.blur(); onNav(0, -1); }
            else if (e.key === 'Escape') { setVal(amount ? String(amount) : ''); t.blur(); }
          }}
          className="h-7 w-full min-w-0 bg-transparent px-2 text-right text-[12px] font-medium outline-none num focus:bg-surface focus:ring-2 focus:ring-info focus:ring-inset"
        />
        {state === 'done' && <Check size={11} className="mr-1 shrink-0" />}
        <button
          tabIndex={-1}
          title={plan?.comment ? plan.comment : 'Коментар і дії'}
          onClick={(e) => { e.stopPropagation(); onMenu(e.clientX, e.clientY); }}
          className={cx('mr-1 shrink-0 cursor-pointer rounded p-0.5', plan?.comment ? 'text-warn' : 'text-transparent hover:text-faint')}
        >
          <MessageSquare size={11} />
        </button>
      </div>
      {/* Нижній рядок клітинки: факт за день (як у робочій таблиці) */}
      <div
        title={showFact ? 'Факт за день з угод' : undefined}
        className={cx(
          'flex h-[18px] items-center justify-end border-t border-dashed border-line px-2 text-[11px] num',
          !showFact ? 'text-transparent' : fact > 0 ? (amount && fact >= amount ? 'text-pos' : 'text-ink') : 'text-faint',
        )}
      >
        {showFact && (fact > 0 ? num(fact, 0) : amount > 0 ? '0' : '')}
      </div>
    </td>
  );
}

function CellPopover({
  date, x, y, card, plan, fact, isToday, onClose, onSave, onClear, onMove,
}: {
  date: string; cardId: string; x: number; y: number; card: Card; plan?: PlanCell; fact: number; isToday: boolean;
  onClose: () => void; onSave: (p: Partial<PlanCell>) => void; onClear: () => void; onMove: () => void;
}) {
  const [amount, setAmount] = useState(plan?.amount ? inputNum(plan.amount, 0) : '');
  const [comment, setComment] = useState(plan?.comment ?? '');
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [onClose]);
  const left = Math.min(x, window.innerWidth - 290);
  const top = Math.min(y, window.innerHeight - 300);
  return (
    <div className="fixed z-50 w-[280px] rounded-md border border-line-strong bg-surface p-3 shadow-xl" style={{ left, top }} onClick={(e) => e.stopPropagation()}>
      <div className="mb-2 flex items-center gap-1.5 text-[12px] font-semibold">
        <BankDot color={bankColor(card.bank)} className="h-2 w-2" /> {cardShort(card)} · {dateShort(keyToDate(date))}
      </div>
      <div className="space-y-2">
        <Field label="Сума плану (₴)" right={<span className="text-[11px] text-muted num">факт {num(fact, 0)} ₴</span>}>
          <NumInput autoFocus value={amount} onChange={setAmount} suffix="₴" />
        </Field>
        <Field label="Коментар">
          <TextArea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Напр. ліміт картки, спробую завтра" />
        </Field>
        <div className="grid grid-cols-2 gap-1.5">
          <Btn size="sm" variant="primary" onClick={() => onSave({ amount: Math.round(parseNum(amount)), comment: comment.trim() || undefined })}>Зберегти</Btn>
          <Btn size="sm" onClick={() => onSave({ amount: Math.round(parseNum(amount)), comment: comment.trim() || undefined, done: !plan?.done })}>
            {plan?.done ? 'Зняти «виконано»' : 'Виконано'}
          </Btn>
          <Btn size="sm" disabled={isToday || !plan?.amount} onClick={onMove}>На сьогодні →</Btn>
          <Btn size="sm" variant="danger" onClick={onClear}>Очистити</Btn>
        </div>
        <button className="w-full cursor-pointer text-[11px] text-muted hover:text-ink" onClick={onClose}>Закрити (Esc)</button>
      </div>
    </div>
  );
}

function FillModal({ cards, month, onClose }: { cards: Card[]; month: Date; onClose: () => void }) {
  const { plans, setPlans } = usePlanner(dayKey(month));
  const toast = useUi((s) => s.toast);
  const nDays = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const [sel, setSel] = useState<string[]>(cards.map((c) => c.id));
  const startDefault = dayKey(month) < todayKey() && todayKey().slice(0, 7) === dayKey(month).slice(0, 7) ? todayKey() : dayKey(month);
  const [from, setFrom] = useState(startDefault);
  const [to, setTo] = useState(dayKey(new Date(month.getFullYear(), month.getMonth(), nDays)));
  const [amount, setAmount] = useState('30000');
  const [wds, setWds] = useState<number[]>([1, 2, 3, 4, 5]);
  const [every, setEvery] = useState(1);
  const [overwrite, setOverwrite] = useState(false);
  const [mode, setMode] = useState<'fill' | 'clear'>('fill');

  const preview = useMemo(() => {
    const cells: Record<string, PlanCell | null> = {};
    const a = Math.round(parseNum(amount));
    if (from > to) return { cells, n: 0, total: 0, over: [] as string[] };
    if (mode === 'clear') {
      let n = 0, total = 0;
      for (const id of sel)
        for (let d = keyToDate(from); dayKey(d) <= to; d.setDate(d.getDate() + 1)) {
          const k = planKey(dayKey(d), id);
          if (plans[k]) {
            cells[k] = null;
            n++;
            total += plans[k].amount;
          }
        }
      return { cells, n, total, over: [] as string[] };
    }
    if (!a) return { cells, n: 0, total: 0, over: [] as string[] };
    let n = 0;
    const perCard = new Map<string, number>();
    for (const id of sel) {
      let idx = 0;
      for (let d = keyToDate(from); dayKey(d) <= to; d.setDate(d.getDate() + 1)) {
        if (!wds.includes(d.getDay())) continue;
        const take = idx % every === 0;
        idx++;
        if (!take) continue;
        const k = planKey(dayKey(d), id);
        if (plans[k]?.amount && !overwrite) continue;
        cells[k] = { ...(plans[k] ?? {}), amount: a };
        n++;
      }
    }
    // Перевірка місячного ліміту
    for (const c of cards) {
      let s = 0;
      for (let i = 1; i <= nDays; i++) {
        const k = planKey(dayKey(new Date(month.getFullYear(), month.getMonth(), i)), c.id);
        s += (cells[k] ?? plans[k])?.amount ?? 0;
      }
      perCard.set(c.id, s);
    }
    // Ліміт спільний на банк: сумуємо план усіх рахунків банку
    const perBank = new Map<string, { sum: number; limit: number; name: string }>();
    for (const c of cards) {
      const k = limitKey(c);
      const b = perBank.get(k) ?? { sum: 0, limit: c.monthlyLimit, name: c.isFop ? cardShort(c) : c.bank };
      b.sum += perCard.get(c.id) ?? 0;
      perBank.set(k, b);
    }
    const over = Array.from(perBank.values()).filter((b) => b.limit && b.sum > b.limit).map((b) => b.name);
    return { cells, n, total: n * a, over };
  }, [sel, from, to, amount, wds, every, overwrite, plans, cards, month, nDays, mode]);

  return (
    <Modal
      open
      onClose={onClose}
      title={mode === 'fill' ? 'Заповнити діапазон' : 'Очистити діапазон'}
      width={480}
      footer={
        <>
          <Btn onClick={onClose}>Скасувати</Btn>
          <Btn
            variant={mode === 'fill' ? 'primary' : 'danger'}
            disabled={!preview.n}
            onClick={() => {
              setPlans(preview.cells);
              toast(mode === 'fill' ? `Заповнено ${preview.n} клітинок · Ctrl+Z, щоб повернути` : `Очищено ${preview.n} клітинок · Ctrl+Z, щоб повернути`);
              onClose();
            }}
          >
            {mode === 'fill' ? 'Заповнити' : 'Очистити'}
          </Btn>
        </>
      }
    >
      <div className="space-y-3">
        <Segmented
          className="w-full"
          value={mode}
          onChange={setMode}
          options={[
            { value: 'fill', label: 'Заповнити сумою' },
            { value: 'clear', label: 'Очистити клітинки' },
          ]}
        />
        <Field label="Картки">
          <div className="flex flex-wrap gap-1.5">
            {cards.map((c) => {
              const on = sel.includes(c.id);
              return (
                <button
                  key={c.id}
                  onClick={() => setSel(on ? sel.filter((x) => x !== c.id) : [...sel, c.id])}
                  className={cx('flex cursor-pointer items-center gap-1 rounded border px-2 py-1 text-[12px]', on ? 'border-primary bg-primary text-on-primary' : 'border-line text-muted')}
                >
                  <BankDot color={bankColor(c.bank)} className="h-2 w-2" /> {cardShort(c)}
                </button>
              );
            })}
          </div>
        </Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="З"><TextInput type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label="По"><TextInput type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Field>
        </div>
        {mode === 'fill' && (<>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Сума на день (₴)"><NumInput value={amount} onChange={setAmount} suffix="₴" /></Field>
          <Field label="Частота">
            <Segmented size="sm" className="h-[34px] items-center" value={String(every)} onChange={(v) => setEvery(Number(v))} options={[{ value: '1', label: 'Щодня' }, { value: '2', label: 'Через день' }, { value: '3', label: 'Через 2' }]} />
          </Field>
        </div>
        <Field label="Дні тижня">
          <div className="flex gap-1">
            {[1, 2, 3, 4, 5, 6, 0].map((w) => {
              const on = wds.includes(w);
              return (
                <button
                  key={w}
                  onClick={() => setWds(on ? wds.filter((x) => x !== w) : [...wds, w])}
                  className={cx('h-7 w-9 cursor-pointer rounded border text-[12px]', on ? 'border-primary bg-primary text-on-primary' : 'border-line text-muted', (w === 0 || w === 6) && !on && 'text-neg')}
                >
                  {WEEKDAYS[w]}
                </button>
              );
            })}
          </div>
        </Field>
        <label className="flex cursor-pointer items-center gap-2 text-[12px]">
          <input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} /> Перезаписати заповнені клітинки
        </label>
        </>)}
        <div className={cx('rounded border px-2 py-1.5 text-[12px]', preview.over.length ? 'border-warn-line bg-warn-soft text-warn' : 'border-line bg-subtle text-muted')}>
          {mode === 'fill' ? 'Буде заповнено' : 'Буде очищено'} {preview.n} клітинок на {uah(preview.total)}
          {preview.over.length > 0 && `. Понад місячний ліміт: ${preview.over.join(', ')}`}
        </div>
        <div className="text-[11px] text-faint">Помилились? Кнопка ↶ вгорі або Ctrl+Z повертає крок назад.</div>
      </div>
    </Modal>
  );
}

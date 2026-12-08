import { useStored } from '../lib/useStored';
import { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import { Archive, ChevronRight, MoreHorizontal, Pause, Pencil, Play, Plus, Search, Trash2 } from 'lucide-react';
import { useData, useUi } from '../lib/store';
import type { Card, CardStatus, ExpenseCategory } from '../lib/types';
import { bankLimitCard, cardBalance, groupLimits, limitKey, limitTone } from '../lib/calc';
import { accountKind, bankColor, cardLabel, feeFor, formatAccount, last4Of, normalizeAccount } from '../lib/banks';
import { BankPicker } from '../components/BankPicker';
import { inputNum, num, parseNum, todayKey, uah } from '../lib/format';
import { Badge, BankDot, Bar, Btn, Empty, Field, IconBtn, Kpi, Modal, NumInput, Segmented, Select, SlideOver, TextArea, TextInput, cx, toneTextCls, useHotkeySave } from '../components/ui';

const STATUS_LABEL: Record<CardStatus, string> = { active: 'Активна', paused: 'Пауза', blocked: 'Заблокована', archived: 'Архів' };
const STATUS_TONE = { active: 'pos', paused: 'none', blocked: 'neg', archived: 'none' } as const;

const COLLAPSE_KEY = 'zazor-collapsed-banks';

export function Cards() {
  const { cards, deals, expenses, settings, updateCard } = useData();
  const toast = useUi((s) => s.toast);
  const [filter, setFilter] = useStored<'all' | CardStatus>('cards.filter', 'all');
  const [q, setQ] = useState('');
  const [sort, setSort] = useStored<'name' | 'balance' | 'left'>('cards.sort', 'name');
  const [form, setForm] = useState<{ open: boolean; id?: string }>({ open: false });
  const [menu, setMenu] = useState<string | null>(null);
  const [expenseFor, setExpenseFor] = useState<Card | null>(null);
  const [frozenFor, setFrozenFor] = useState<Card | null>(null);
  const [deleteFor, setDeleteFor] = useState<Card | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(localStorage.getItem(COLLAPSE_KEY) ?? '[]') as string[]);
    } catch {
      return new Set();
    }
  });
  const toggleBank = (key: string, value?: boolean) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      const close = value ?? !next.has(key);
      if (close) next.add(key);
      else next.delete(key);
      localStorage.setItem(COLLAPSE_KEY, JSON.stringify([...next]));
      return next;
    });

  const now = new Date();
  const rows = useMemo(
    () =>
      cards.map((c) => {
        // Картки банку — спільні ліміти; рахунок ФОП — свої, рахуються на вхід
        const lim = groupLimits(deals, cards, c, now, settings.turnoverMode);
        const balance = cardBalance(c, deals, expenses);
        return { c, lim, balance, monthLeft: c.monthlyLimit - lim.month.turnover, dayLeft: c.dailyLimit - lim.day.turnover };
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [cards, deals, expenses, settings.turnoverMode],
  );

  const live = rows.filter((r) => r.c.status !== 'archived');
  const counts = {
    all: live.length,
    active: rows.filter((r) => r.c.status === 'active').length,
    paused: rows.filter((r) => r.c.status === 'paused').length,
    blocked: rows.filter((r) => r.c.status === 'blocked').length,
    archived: rows.filter((r) => r.c.status === 'archived').length,
  };
  const totalOnCards = live.reduce((s, r) => s + r.balance, 0);
  const frozen = live.reduce((s, r) => s + r.c.frozen, 0);
  // Вільний ліміт рахуємо один раз на банк (ліміти спільні)
  const capacity = (() => {
    const seen = new Set<string>();
    let sum = 0;
    for (const r of rows) {
      if (r.c.status !== 'active' || seen.has(limitKey(r.c))) continue;
      seen.add(limitKey(r.c));
      sum += Math.max(0, Math.min(r.dayLeft, r.monthLeft));
    }
    return sum;
  })();

  const qq = q.trim().toLowerCase();
  const shown = rows
    .filter((r) => (filter === 'all' ? r.c.status !== 'archived' : r.c.status === filter))
    .filter(
      (r) =>
        !qq ||
        `${r.c.bank} ${r.c.nickname} ${r.c.last4}`.toLowerCase().includes(qq) ||
        (r.c.number ?? '').toLowerCase().includes(normalizeAccount(qq).toLowerCase()),
    )
    .sort((a, b) =>
      sort === 'balance' ? b.balance - a.balance : sort === 'left' ? b.monthLeft - a.monthLeft : cardLabel(a.c).localeCompare(cardLabel(b.c)),
    );

  // Групи по банку (у порядку першої появи після сортування)
  // ФОП не входить у групу банку: у нього свої ліміти
  const groups: { key: string; bank: string; items: typeof shown }[] = [];
  for (const r of shown) {
    const key = limitKey(r.c);
    const g = groups.find((x) => x.key === key);
    if (g) g.items.push(r);
    else groups.push({ key, bank: r.c.bank, items: [r] });
  }

  return (
    <div className="space-y-3" onClick={() => menu && setMenu(null)}>
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-[20px] font-semibold tracking-tight">Картки</h1>
        <Badge>{counts.all} карток</Badge>
        <span className="text-[12px] text-muted">Ліміти карток задаються на банк (спільні для всіх карток банку). Рахунок ФОП має свої ліміти, на вхід.</span>
        <Btn variant="primary" className="ml-auto" onClick={() => setForm({ open: true })}>
          <Plus size={14} /> Додати картку
        </Btn>
      </div>

      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Kpi label="Картки" value={counts.all} sub={`${counts.active} активних · ${counts.paused} на паузі · ${counts.blocked} заблок.`} />
        <Kpi label="Всього на картках" value={uah(totalOnCards)} />
        <Kpi label="Заморожено" value={uah(frozen)} tone={frozen ? 'warn' : undefined} />
        <Kpi label="Вільний P2P-ліміт сьогодні" value={uah(capacity)} tone="pos" sub="сума залишків денних лімітів активних банків" />
      </div>

      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-surface p-2">
        <Segmented
          size="sm"
          value={filter}
          onChange={setFilter}
          options={[
            { value: 'all', label: `Усі (${counts.all})` },
            { value: 'active', label: `Активні (${counts.active})` },
            { value: 'paused', label: `Пауза (${counts.paused})` },
            { value: 'blocked', label: `Заблоковані (${counts.blocked})` },
            { value: 'archived', label: `Архів (${counts.archived})` },
          ]}
        />
        <div className="relative w-64 max-w-full">
          <Search size={14} className="absolute left-2 top-1/2 -translate-y-1/2 text-faint" />
          <TextInput className="!h-8 pl-7" placeholder="Банк, номер або IBAN…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {groups.some((g) => g.items.length > 1) && (
          <div className="ml-auto flex items-center gap-1">
            <Btn size="sm" variant="ghost" onClick={() => groups.forEach((g) => g.items.length > 1 && toggleBank(g.key, true))}>
              Згорнути банки
            </Btn>
            <Btn size="sm" variant="ghost" onClick={() => groups.forEach((g) => g.items.length > 1 && toggleBank(g.key, false))}>
              Розгорнути
            </Btn>
          </div>
        )}
        <Select className={cx('!h-8 !w-auto', !groups.some((g) => g.items.length > 1) && 'ml-auto')} value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}>
          <option value="name">Сортування: назва</option>
          <option value="balance">Сортування: баланс</option>
          <option value="left">Сортування: залишок ліміту</option>
        </Select>
      </div>

      <div className="rounded-lg border border-line bg-surface">
        {!shown.length ? (
          <Empty title={cards.length ? 'Нічого не знайдено' : 'Карток ще немає'}>
            {!cards.length && (
              <Btn variant="primary" onClick={() => setForm({ open: true })}>
                <Plus size={14} /> Додати картку
              </Btn>
            )}
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1050px] text-[13px]">
              <thead className="bg-bg">
                <tr className="text-left [&>th]:h-7 [&>th]:border-b [&>th]:border-line [&>th]:px-2 [&>th]:text-[11px] [&>th]:font-medium [&>th]:uppercase [&>th]:tracking-wide [&>th]:text-muted">
                  <th className="pl-3">Картка</th>
                  <th>Статус</th>
                  <th className="text-right">Баланс</th>
                  <th className="w-[160px]">Оборот / день</th>
                  <th className="w-[160px]">Оборот / місяць</th>
                  <th className="w-[100px]">Оп. / день</th>
                  <th className="w-[100px]">Оп. / місяць</th>
                  <th className="w-[120px]" />
                </tr>
              </thead>
              <tbody>
                {groups.map((g) => {
                  const renderCard = ({ c, lim, balance }: (typeof rows)[number], child: boolean) => {
                    const dim = c.status !== 'active';
                    return (
                        <tr key={c.id} className={cx('border-b border-line last:border-0 [&>td]:px-2 [&>td]:py-2', c.status === 'blocked' && 'bg-neg-soft/30')}>
                          <td className={cx(child ? 'pl-8' : 'pl-3', dim && 'opacity-60')}>
                            <div className="flex items-center gap-2">
                              <BankDot color={bankColor(c.bank)} />
                              <span className="font-semibold">{c.bank}</span>
                              {c.nickname && <span className="text-muted">{c.nickname}</span>}
                              <span className="whitespace-nowrap rounded border border-line bg-subtle px-1 text-[11px] text-muted num" title={c.number ? formatAccount(c.number) : undefined}>{c.number && accountKind(c.number) === 'iban' ? 'IBAN ' : ''}••{c.last4}</span>
                              {c.isFop && <Badge tone="info">Рахунок ФОП</Badge>}
                            </div>
                            {c.notes && <div className="mt-0.5 max-w-[260px] truncate text-[11px] text-faint" title={c.notes}>{c.notes}</div>}
                          </td>
                          <td>
                            <Badge tone={STATUS_TONE[c.status]}>{STATUS_LABEL[c.status]}</Badge>
                            {c.status === 'blocked' && c.blockReason && <div className="mt-0.5 text-[11px] text-neg">{c.blockReason}</div>}
                          </td>
                          <td className={cx('text-right', dim && 'opacity-60')}>
                            <div className="font-semibold num">{uah(balance)}</div>
                            {c.frozen > 0 && <div className="text-[11px] text-warn num" title={c.frozenReason}>заморожено {uah(c.frozen)}</div>}
                          </td>
                          {child ? (
                            <td colSpan={4} className="text-[11px] text-faint">↑ ліміти спільні з іншими рахунками банку</td>
                          ) : (
                            <>
                              <LimitCell used={lim.day.turnover} limit={c.dailyLimit} warn={c.warnPct} money dim={dim} />
                              <LimitCell used={lim.month.turnover} limit={c.monthlyLimit} warn={c.warnPct} money dim={dim} />
                              <LimitCell used={lim.day.ops} limit={c.dailyOps} warn={c.warnPct} dim={dim} />
                              <LimitCell used={lim.month.ops} limit={c.monthlyOps} warn={c.warnPct} dim={dim} />
                            </>
                          )}
                          <td className="relative whitespace-nowrap text-right">
                            <IconBtn title="Редагувати" onClick={() => setForm({ open: true, id: c.id })}><Pencil size={13} /></IconBtn>
                            {c.status === 'active' ? (
                              <IconBtn title="Пауза" onClick={() => updateCard(c.id, { status: 'paused' })}><Pause size={13} /></IconBtn>
                            ) : (
                              <IconBtn title="Активувати" onClick={() => updateCard(c.id, { status: 'active' })}><Play size={13} /></IconBtn>
                            )}
                            <IconBtn title="Видалити" className="hover:!text-neg" onClick={() => setDeleteFor(c)}><Trash2 size={13} /></IconBtn>
                            <IconBtn title="Ще" onClick={(e) => { e.stopPropagation(); setMenu(menu === c.id ? null : c.id); }}><MoreHorizontal size={14} /></IconBtn>
                            {menu === c.id && (
                              <div className="absolute right-2 top-9 z-20 w-48 rounded border border-line-strong bg-surface py-1 text-left shadow-lg">
                                {!c.isFop && <MenuItem onClick={() => setExpenseFor(c)}>Додати прогрів (витрату)</MenuItem>}
                                <MenuItem onClick={() => setFrozenFor(c)}>Вказати заморожену суму</MenuItem>
                                {c.status === 'archived' ? (
                                  <MenuItem onClick={() => updateCard(c.id, { status: 'active' })}>Повернути з архіву</MenuItem>
                                ) : (
                                  <MenuItem onClick={() => { updateCard(c.id, { status: 'archived' }); toast(`${cardLabel(c)} в архіві`); }}>
                                    <Archive size={12} /> В архів
                                  </MenuItem>
                                )}
                              </div>
                            )}
                          </td>
                        </tr>
                    );
                  };
                  if (g.items.length === 1) return renderCard(g.items[0], false);
                  // Банк із кількома рахунками: рядок банку зі спільними лімітами + рахунки під ним
                  const lead = g.items.find((x) => x.c.status !== 'archived') ?? g.items[0];
                  const { c, lim } = lead;
                  const allDim = g.items.every((x) => x.c.status !== 'active');
                  // Під час пошуку групу показуємо розгорнутою, щоб було видно знайдену картку
                  const isClosed = collapsed.has(g.key) && !qq;
                  return (
                    <Fragment key={'bank-' + g.bank}>
                      <tr className="border-b border-line bg-subtle/60 [&>td]:px-2 [&>td]:py-2">
                        <td className={cx('pl-1.5', allDim && 'opacity-60')}>
                          <button
                            type="button"
                            onClick={() => toggleBank(g.key)}
                            title={isClosed ? 'Розгорнути рахунки' : 'Згорнути рахунки'}
                            className="flex w-full cursor-pointer items-center gap-2 text-left"
                          >
                            <ChevronRight size={14} className={cx('shrink-0 text-muted transition-transform', !isClosed && 'rotate-90')} />
                            <BankDot color={bankColor(g.bank)} />
                            <span className="font-semibold">{g.bank}</span>
                            <Badge>{g.items.length} рах. · спільні ліміти</Badge>
                          </button>
                          {isClosed && (
                            <div className="ml-[22px] mt-0.5 truncate text-[11px] text-muted num">
                              {g.items.map((x) => '••' + x.c.last4 + (x.c.status !== 'active' ? ` (${STATUS_LABEL[x.c.status].toLowerCase()})` : '')).join(' · ')}
                            </div>
                          )}
                        </td>
                        <td />
                        <td className={cx('text-right', allDim && 'opacity-60')}>
                          <div className="font-semibold num">{uah(g.items.reduce((s, x) => s + x.balance, 0))}</div>
                          <div className="text-[11px] text-muted">разом</div>
                        </td>
                        <LimitCell used={lim.day.turnover} limit={c.dailyLimit} warn={c.warnPct} money dim={allDim} />
                        <LimitCell used={lim.month.turnover} limit={c.monthlyLimit} warn={c.warnPct} money dim={allDim} />
                        <LimitCell used={lim.day.ops} limit={c.dailyOps} warn={c.warnPct} dim={allDim} />
                        <LimitCell used={lim.month.ops} limit={c.monthlyOps} warn={c.warnPct} dim={allDim} />
                        <td className="text-right">
                          <IconBtn title="Змінити ліміти банку" onClick={() => setForm({ open: true, id: c.id })}><Pencil size={13} /></IconBtn>
                        </td>
                      </tr>
                      {!isClosed && g.items.map((x) => renderCard(x, true))}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-4 border-t border-line px-3 py-2 text-[11px] text-muted">
          <span>Денні лічильники обнуляються о 00:00 · місячні 1-го числа</span>
          <span className="ml-auto flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-pos" /> Норма</span>
          <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-warn" /> Впритул (від порогу)</span>
          <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-neg" /> Понад ліміт</span>
        </div>
      </div>


      {form.open && <CardForm id={form.id} onClose={() => setForm({ open: false })} />}
      {expenseFor && <ExpenseModal card={expenseFor} onClose={() => setExpenseFor(null)} />}
      {frozenFor && <FrozenModal card={frozenFor} onClose={() => setFrozenFor(null)} />}
      {deleteFor && <DeleteModal card={deleteFor} onClose={() => setDeleteFor(null)} />}
    </div>
  );
}

function MenuItem({ children, onClick }: { children: React.ReactNode; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex w-full cursor-pointer items-center gap-1.5 px-3 py-1.5 text-left text-[12px] hover:bg-subtle">
      {children}
    </button>
  );
}

function LimitCell({ used, limit, warn, money, dim }: { used: number; limit: number; warn: number; money?: boolean; dim?: boolean }) {
  const tone = limitTone(used, limit, warn);
  if (!limit) return <td className="text-[12px] text-faint">без ліміту</td>;
  const left = limit - used;
  return (
    <td className={cx(dim && 'opacity-60')}>
      <div className="flex justify-between gap-2 text-[12px] num">
        <span>
          <b>{money ? num(used, 0) : used}</b>
          <span className="text-muted"> / {money ? num(limit, 0) : limit}</span>
        </span>
      </div>
      <Bar used={used} limit={limit} tone={tone} className="mt-1" />
      {money && (
        <div className={cx('mt-0.5 text-[11px] num', toneTextCls(tone))}>
          {left >= 0 ? `${uah(left)} лишилось` : `понад на ${uah(-left)}`}
          {tone === 'warn' && ' · впритул'}
        </div>
      )}
    </td>
  );
}

// ---------- Форма картки ----------

function CardForm({ id, onClose }: { id?: string; onClose: () => void }) {
  const { cards, deals, expenses, addCard, updateCard } = useData();
  const toast = useUi((s) => s.toast);
  const card = id ? cards.find((c) => c.id === id) : undefined;
  const curBalance = card ? cardBalance(card, deals, expenses) : 0;
  const [bank, setBank] = useState(card?.bank ?? 'Монобанк');
  const [nickname, setNickname] = useState(card?.nickname ?? '');
  const [number, setNumber] = useState(card?.number ? formatAccount(card.number) : '');
  const [isFop, setIsFop] = useState(card?.isFop ?? false);
  const [balance, setBalance] = useState(card ? inputNum(curBalance) : '');
  const [status, setStatus] = useState<CardStatus>(card?.status === 'archived' ? 'active' : card?.status ?? 'active');
  const [blockReason, setBlockReason] = useState(card?.blockReason ?? '');
  const [dailyLimit, setDailyLimit] = useState(card ? inputNum(card.dailyLimit) : '30000');
  const [monthlyLimit, setMonthlyLimit] = useState(card ? inputNum(card.monthlyLimit) : '80000');
  const [dailyOps, setDailyOps] = useState(card ? inputNum(card.dailyOps) : '10');
  const [monthlyOps, setMonthlyOps] = useState(card ? inputNum(card.monthlyOps) : '20');
  const [maxSingle, setMaxSingle] = useState(card?.maxSingle ? inputNum(card.maxSingle) : '');
  const [feePct, setFeePct] = useState(card?.defaultFeePct ? inputNum(card.defaultFeePct) : '');
  const [feeFixed, setFeeFixed] = useState(card?.defaultFeeFixed ? inputNum(card.defaultFeeFixed) : '');
  const [warnPct, setWarnPct] = useState(card?.warnPct ?? 70);
  const [notes, setNotes] = useState(card?.notes ?? '');
  const [tried, setTried] = useState(false);

  // Інші рахунки цього банку: ліміти в них спільні
  // Сусіди по ліміту — лише звичайні картки того ж банку; ФОП має власні ліміти
  const siblings = isFop ? [] : cards.filter((c) => c.id !== id && !c.isFop && c.bank === bank.trim() && c.status !== 'archived');
  const lead = isFop ? undefined : bankLimitCard(cards.filter((c) => c.id !== id), bank.trim());
  useEffect(() => {
    if (card) return;
    if (!lead) {
      // Банку ще немає серед карток (або це ФОП): стандартні ліміти
      setDailyLimit('30000');
      setMonthlyLimit('80000');
      setDailyOps('10');
      setMonthlyOps('20');
      setWarnPct(70);
      return;
    }
    setDailyLimit(inputNum(lead.dailyLimit));
    setMonthlyLimit(inputNum(lead.monthlyLimit));
    setDailyOps(inputNum(lead.dailyOps));
    setMonthlyOps(inputNum(lead.monthlyOps));
    setWarnPct(lead.warnPct);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lead?.id]);

  const bankName = bank.trim();
  const numberN = normalizeAccount(number);
  const kind = accountKind(numberN);
  // У старих картках номера могло не бути: тоді поле можна лишити порожнім.
  const numberOptional = !!card && !card.number && !numberN;
  const numberValid = numberOptional || kind !== null;
  const last4 = numberN ? last4Of(numberN) : card?.last4 ?? '';
  const dup = !!numberN && cards.some((c) => c.id !== id && c.number === numberN);
  const errors: string[] = [];
  if (!bankName) errors.push('Вкажіть банк');
  if (!numberN && !numberOptional) errors.push('Вкажіть номер картки або IBAN');
  else if (!numberValid) errors.push('Номер картки: 13–19 цифр. IBAN: UA + 27 цифр');
  if (dup) errors.push('Така картка / рахунок вже є');
  if (parseNum(dailyLimit) < 0 || parseNum(monthlyLimit) < 0) errors.push('Ліміти не можуть бути від’ємними');

  const save = useCallback(() => {
    setTried(true);
    if (errors.length) return;
    const newBal = parseNum(balance);
    const data = {
      bank: bankName,
      nickname: nickname.trim(),
      ...(numberN ? { number: numberN } : {}),
      last4,
      isFop,
      status,
      blockReason: status === 'blocked' ? blockReason.trim() : '',
      dailyLimit: parseNum(dailyLimit),
      monthlyLimit: parseNum(monthlyLimit),
      dailyOps: Math.round(parseNum(dailyOps)),
      monthlyOps: Math.round(parseNum(monthlyOps)),
      maxSingle: parseNum(maxSingle) || null,
      defaultFeePct: parseNum(feePct),
      defaultFeeFixed: parseNum(feeFixed),
      warnPct,
      notes: notes.trim(),
    };
    if (card) {
      const balPatch = Math.abs(newBal - curBalance) > 0.004 ? { balanceBase: newBal, balanceSetAt: new Date().toISOString() } : {};
      updateCard(card.id, { ...data, ...balPatch });
      toast('Картку збережено');
    } else {
      addCard({ ...data, balanceBase: newBal, balanceSetAt: new Date().toISOString(), frozen: 0, frozenReason: '' });
      toast('Картку додано');
    }
    onClose();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [errors.length, balance, bankName, nickname, numberN, last4, isFop, status, blockReason, dailyLimit, monthlyLimit, dailyOps, monthlyOps, maxSingle, feePct, feeFixed, warnPct, notes, card, curBalance]);
  useHotkeySave(true, save);

  return (
    <SlideOver
      open
      onClose={onClose}
      width={420}
      header={
        <>
          <span className="text-[15px] font-semibold">{card ? 'Редагувати картку' : 'Нова картка'}</span>
          {card && <Badge tone="info">{card.bank} ••{card.last4}</Badge>}
        </>
      }
      footer={
        <div className="space-y-2 p-3">
          {tried && errors.length > 0 && <div className="rounded border border-neg-line bg-neg-soft px-2 py-1.5 text-[12px] text-neg">{errors[0]}</div>}
          <div className="flex gap-2">
            <Btn onClick={onClose} className="flex-1">Скасувати</Btn>
            <Btn variant="primary" className="flex-1" onClick={save}>Зберегти картку</Btn>
          </div>
        </div>
      }
    >
      <div className="space-y-4 p-4">
        <section className="space-y-2">
          <div className="label">Картка</div>
          <div className="grid grid-cols-2 gap-2">
            <div className="flex flex-col gap-1">
              <span className="text-[12px] font-medium text-muted">Банк</span>
              <BankPicker value={bank} onChange={setBank} invalid={tried && !bankName} />
            </div>
            <Field label="Назва (необов'язково)">
              <TextInput value={nickname} onChange={(e) => setNickname(e.target.value)} placeholder="Black, Gold…" />
            </Field>
          </div>
          <Field
            label="Номер карти / IBAN"
            right={
              numberN ? (
                <span className={cx('text-[11px]', kind ? 'text-pos' : 'text-warn')}>
                  {kind === 'card' ? 'Картка' : kind === 'iban' ? 'IBAN' : 'Невірний формат'}
                </span>
              ) : undefined
            }
            hint={numberOptional ? `Зараз збережено лише ••${card!.last4}. Можна дописати повний номер.` : undefined}
          >
            <TextInput
              value={number}
              autoComplete="off"
              spellCheck={false}
              maxLength={40}
              onChange={(e) => setNumber(e.target.value.replace(/[^\dA-Za-z\s-]/g, ''))}
              onBlur={() => numberN && setNumber(formatAccount(numberN))}
              className="num tracking-wide"
              invalid={tried && !numberValid}
            />
          </Field>
          <div className="grid grid-cols-2 items-end gap-2">
            <Field label="Поточний баланс (₴)" hint={card ? 'Змініть, щоб звірити з банком. Угоди, внесені після цього, змінюватимуть баланс автоматично.' : 'Далі баланс змінюватиметься з кожною угодою'}>
              <NumInput value={balance} onChange={setBalance} suffix="₴" placeholder="0" />
            </Field>
            <label className="flex h-[34px] cursor-pointer items-center gap-2 self-start mt-[22px] text-[13px]">
              <input type="checkbox" checked={isFop} onChange={(e) => setIsFop(e.target.checked)} /> Рахунок ФОП
            </label>
          </div>
          <Field label="Статус">
            <Segmented
              className="w-full"
              value={status}
              onChange={setStatus}
              options={[
                { value: 'active', label: 'Активна', activeClass: 'bg-primary text-on-primary border border-primary' },
                { value: 'paused', label: 'Пауза' },
                { value: 'blocked', label: 'Заблокована', activeClass: 'bg-neg text-white border border-neg' },
              ]}
            />
          </Field>
          {status === 'blocked' && (
            <Field label="Причина блокування">
              <TextInput value={blockReason} onChange={(e) => setBlockReason(e.target.value)} placeholder="Заблоковано банком" />
            </Field>
          )}
        </section>

        <section className="rounded-md border border-info-line bg-info-soft/30 p-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-[13px] font-semibold">{isFop ? 'Ліміти рахунку ФОП (на вхід)' : 'P2P-ліміти банку'}</span>
            {siblings.length > 0 && <Badge tone="info">спільні для {siblings.length + 1} рах.</Badge>}
          </div>
          {siblings.length > 0 && (
            <div className="mb-2 rounded border border-info-line bg-surface px-2 py-1.5 text-[11px] text-muted">
              У {bank.trim()} є ще {siblings.map((c) => '••' + c.last4).join(', ')}. Ліміти й операції рахуються разом на банк,
              тож зміна тут оновить їх для всіх рахунків банку.
            </div>
          )}
          <div className="grid grid-cols-2 gap-x-3 gap-y-2">
            <div className="label">За день</div>
            <div className="label">За місяць</div>
            <Field label="Оборот (₴)"><NumInput value={dailyLimit} onChange={setDailyLimit} suffix="₴" /></Field>
            <Field label="Оборот (₴)"><NumInput value={monthlyLimit} onChange={setMonthlyLimit} suffix="₴" /></Field>
            <Field label="Операцій"><NumInput value={dailyOps} onChange={setDailyOps} /></Field>
            <Field label="Операцій"><NumInput value={monthlyOps} onChange={setMonthlyOps} /></Field>
          </div>
          <div className="mt-2 text-[11px] text-muted">
            {isFop ? 'Ліміти цього рахунку ФОП: рахуються надходження на нього (не списання). Інші рахунки не впливають.' : 'Це ліміти, які ВИ встановлюєте для P2P у цьому банку (спільні для всіх його карток, без ФОП).'} 0 означає без ліміту. На сторінці «Угоди» з них рахується «лишилось» і попередження.
          </div>
        </section>

        <section className="rounded-md border border-line p-3">
          <div className="mb-2 text-[13px] font-semibold">Комісія банку за переказ</div>
          <div className="grid grid-cols-[1fr_auto_1fr] items-end gap-2">
            <Field label="Відсоток від суми"><NumInput value={feePct} onChange={setFeePct} suffix="%" placeholder="0" /></Field>
            <span className="pb-2 text-[15px] font-semibold text-muted">+</span>
            <Field label="Фіксовано"><NumInput value={feeFixed} onChange={setFeeFixed} suffix="₴" placeholder="0" /></Field>
          </div>
          <div className="mt-1.5 text-[11px] text-muted">
            {parseNum(feePct) || parseNum(feeFixed)
              ? `Напр. з 10 000 ₴ комісія буде ${uah(feeFor(10000, parseNum(feePct), parseNum(feeFixed)), 2)}. `
              : 'Напр. 0,5% + 5 ₴. '}
            Підставляється автоматично в «Додати угоду», там її можна змінити вручну.
          </div>
        </section>

        <details className="rounded-md border border-line p-3" open={!!(maxSingle || notes)}>
          <summary className="cursor-pointer text-[13px] font-semibold">Додатково</summary>
          <div className="mt-3 space-y-2">
            <Field label="Макс. разова операція (₴)"><NumInput value={maxSingle} onChange={setMaxSingle} suffix="₴" placeholder="без обмеження" /></Field>
            <Field label={<>Поріг попередження: <b className="text-warn">{warnPct}%</b></>}>
              <input type="range" min={40} max={100} step={5} value={warnPct} onChange={(e) => setWarnPct(Number(e.target.value))} className="accent-[#d97706]" />
            </Field>
            <Field label="Нотатки">
              <TextArea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Напр. не більше 80k на місяць" />
            </Field>
          </div>
        </details>
      </div>
    </SlideOver>
  );
}

// ---------- Модалки ----------

const CATEGORIES: { value: ExpenseCategory; label: string }[] = [
  { value: 'retail', label: 'Покупка' },
  { value: 'utility', label: 'Комунальні' },
  { value: 'topup', label: 'Поповнення' },
  { value: 'other', label: 'Інше' },
];

function ExpenseModal({ card, onClose }: { card: Card; onClose: () => void }) {
  const addExpense = useData((s) => s.addExpense);
  const toast = useUi((s) => s.toast);
  const [date, setDate] = useState(todayKey());
  const [category, setCategory] = useState<ExpenseCategory>('retail');
  const [amount, setAmount] = useState('');
  const [note, setNote] = useState('');
  const save = () => {
    if (parseNum(amount) <= 0) return;
    addExpense({ date, cardId: card.id, category, amount: parseNum(amount), note: note.trim() });
    toast('Витрату додано');
    onClose();
  };
  return (
    <Modal
      open
      onClose={onClose}
      title={`Витрата на прогрів · ${cardLabel(card)}`}
      footer={<><Btn onClick={onClose}>Скасувати</Btn><Btn variant="primary" disabled={parseNum(amount) <= 0} onClick={save}>Зберегти</Btn></>}
    >
      <div className="space-y-2">
        <div className="grid grid-cols-2 gap-2">
          <Field label="Дата"><TextInput type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
          <Field label="Категорія">
            <Select value={category} onChange={(e) => setCategory(e.target.value as ExpenseCategory)}>
              {CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </Select>
          </Field>
        </div>
        <Field label="Сума (₴)"><NumInput autoFocus value={amount} onChange={setAmount} suffix="₴" /></Field>
        <Field label="Нотатка"><TextInput value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <div className="text-[11px] text-muted">Витрати списуються з балансу картки й віднімаються від заробітку на дашборді.</div>
      </div>
    </Modal>
  );
}

function FrozenModal({ card, onClose }: { card: Card; onClose: () => void }) {
  const updateCard = useData((s) => s.updateCard);
  const [amount, setAmount] = useState(card.frozen ? inputNum(card.frozen) : '');
  const [reason, setReason] = useState(card.frozenReason || 'Відкритий ордер');
  return (
    <Modal
      open
      onClose={onClose}
      title={`Заморожені кошти · ${cardLabel(card)}`}
      footer={
        <>
          <Btn onClick={onClose}>Скасувати</Btn>
          <Btn variant="primary" onClick={() => { updateCard(card.id, { frozen: parseNum(amount), frozenReason: reason }); onClose(); }}>Зберегти</Btn>
        </>
      }
    >
      <div className="space-y-2">
        <Field label="Сума (₴)" hint="0, щоб розморозити"><NumInput autoFocus value={amount} onChange={setAmount} suffix="₴" /></Field>
        <Field label="Причина">
          <Select value={reason} onChange={(e) => setReason(e.target.value)}>
            {['Відкритий ордер', 'Ескроу', 'Заблоковано банком', 'Інше'].map((r) => <option key={r}>{r}</option>)}
          </Select>
        </Field>
      </div>
    </Modal>
  );
}

function DeleteModal({ card, onClose }: { card: Card; onClose: () => void }) {
  const { deals, deleteCard, updateCard } = useData();
  const used = deals.filter((d) => d.allocations.some((a) => a.cardId === card.id)).length;
  return (
    <Modal
      open
      onClose={onClose}
      title={`Видалити ${cardLabel(card)}?`}
      footer={
        <>
          <Btn onClick={onClose}>Скасувати</Btn>
          {used > 0 && <Btn variant="primary" onClick={() => { updateCard(card.id, { status: 'archived' }); onClose(); }}>В архів (краще)</Btn>}
          <Btn variant="danger" onClick={() => { deleteCard(card.id); onClose(); }}>{used ? 'Все одно видалити' : 'Видалити'}</Btn>
        </>
      }
    >
      <div className="text-[13px]">
        {used
          ? `Картка використовується в ${used} ордерах. Ордери не зникнуть, але в них буде «Видалена картка». План по ній буде видалено.`
          : 'Картка ще не використовувалась в угодах.'}
      </div>
    </Modal>
  );
}

function ExpensesList() {
  const { expenses, cards, deleteExpense } = useData();
  if (!expenses.length) return null;
  const list = expenses.slice().sort((a, b) => b.date.localeCompare(a.date)).slice(0, 10);
  return (
    <div className="rounded-lg border border-line bg-surface">
      <div className="border-b border-line px-3 py-2 label">Останні витрати на прогрів</div>
      <div className="divide-y divide-line">
        {list.map((e) => {
          const c = cards.find((x) => x.id === e.cardId);
          return (
            <div key={e.id} className="group flex items-center gap-3 px-3 py-1.5 text-[12px]">
              <span className="w-20 text-muted num">{e.date.split('-').reverse().join('.')}</span>
              <span className="w-48 truncate">{c ? cardLabel(c) : 'Видалена картка'}</span>
              <span className="w-24 text-muted">{CATEGORIES.find((x) => x.value === e.category)?.label}</span>
              <span className="flex-1 truncate text-muted">{e.note}</span>
              <span className="font-medium num">−{uah(e.amount, 2)}</span>
              <IconBtn title="Видалити" className="opacity-0 group-hover:opacity-100 hover:!text-neg" onClick={() => deleteExpense(e.id)}><Trash2 size={12} /></IconBtn>
            </div>
          );
        })}
      </div>
    </div>
  );
}


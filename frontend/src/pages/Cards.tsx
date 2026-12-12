import { useStored } from '../lib/useStored';
import { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import { Archive, ChevronRight, MoreHorizontal, Pause, Pencil, Play, Plus, Search, Trash2 } from 'lucide-react';
import { useUi } from '../lib/store';
import { bankColor, canonicalBank, cardLabel, feeFor } from '../lib/banks';
import { ApiError } from '../api/client';
import { dec, money, type CardVM, type Tone } from '../api/convert';
import { useCardMutations, useCards, useExpenseMutations, useSettings } from '../api/hooks';

type Card = CardVM;
type CardStatus = CardVM['status'];
type ExpenseCategory = 'retail' | 'utility' | 'topup' | 'other';
import { BankPicker } from '../components/BankPicker';
import { inputNum, num, parseNum, todayKey, uah } from '../lib/format';
import { Badge, BankDot, Bar, Btn, Empty, Field, IconBtn, Kpi, Modal, NumInput, Segmented, Select, SlideOver, TextArea, TextInput, cx, toneTextCls, useHotkeySave } from '../components/ui';

const STATUS_LABEL: Record<CardStatus, string> = { active: 'Активна', paused: 'Пауза', blocked: 'Заблокована', archived: 'Архів' };
const STATUS_TONE = { active: 'pos', paused: 'none', blocked: 'neg', archived: 'none' } as const;

const COLLAPSE_KEY = 'zazor-collapsed-banks';

export function Cards() {
  const cards = useCards().data ?? [];
  const { patch } = useCardMutations();
  const updateCard = (c: Card, body: { status: CardStatus }) => patch.mutate({ card: c, body });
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

  // Usage, tones and balances are computed by the server (shared per limit group).
  const rows = useMemo(
    () =>
      cards.map((c) => {
        const lim = c.usage;
        return { c, lim, balance: c.balance, monthLeft: c.monthlyLimit - lim.month.turnover, dayLeft: c.dailyLimit - lim.day.turnover };
      }),
    [cards],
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
      if (r.c.status !== 'active' || seen.has(r.c.limitGroupId)) continue;
      seen.add(r.c.limitGroupId);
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
        `${r.c.bank} ${r.c.nickname} ${r.c.last4}`.toLowerCase().includes(qq),
    )
    .sort((a, b) =>
      sort === 'balance' ? b.balance - a.balance : sort === 'left' ? b.monthLeft - a.monthLeft : cardLabel(a.c).localeCompare(cardLabel(b.c)),
    );

  // Групи по банку (у порядку першої появи після сортування)
  // ФОП не входить у групу банку: у нього свої ліміти
  const groups: { key: string; bank: string; items: typeof shown }[] = [];
  for (const r of shown) {
    const key = r.c.limitGroupId;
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
          <TextInput className="!h-8 pl-7" placeholder="Банк, назва або останні 4…" value={q} onChange={(e) => setQ(e.target.value)} />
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
                              <span className="whitespace-nowrap rounded border border-line bg-subtle px-1 text-[11px] text-muted num">••{c.last4}</span>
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
                              <LimitCell used={lim.day.turnover} limit={c.dailyLimit} tone={c.tones.dayTurnover} money dim={dim} />
                              <LimitCell used={lim.month.turnover} limit={c.monthlyLimit} tone={c.tones.monthTurnover} money dim={dim} />
                              <LimitCell used={lim.day.ops} limit={c.dailyOps} tone={c.tones.dayOps} dim={dim} />
                              <LimitCell used={lim.month.ops} limit={c.monthlyOps} tone={c.tones.monthOps} dim={dim} />
                            </>
                          )}
                          <td className="relative whitespace-nowrap text-right">
                            <IconBtn title="Редагувати" onClick={() => setForm({ open: true, id: c.id })}><Pencil size={13} /></IconBtn>
                            {c.status === 'active' ? (
                              <IconBtn title="Пауза" onClick={() => updateCard(c, { status: 'paused' })}><Pause size={13} /></IconBtn>
                            ) : (
                              <IconBtn title="Активувати" onClick={() => updateCard(c, { status: 'active' })}><Play size={13} /></IconBtn>
                            )}
                            <IconBtn title="Видалити" className="hover:!text-neg" onClick={() => setDeleteFor(c)}><Trash2 size={13} /></IconBtn>
                            <IconBtn title="Ще" onClick={(e) => { e.stopPropagation(); setMenu(menu === c.id ? null : c.id); }}><MoreHorizontal size={14} /></IconBtn>
                            {menu === c.id && (
                              <div className="absolute right-2 top-9 z-20 w-48 rounded border border-line-strong bg-surface py-1 text-left shadow-lg">
                                {!c.isFop && <MenuItem onClick={() => setExpenseFor(c)}>Додати прогрів (витрату)</MenuItem>}
                                <MenuItem onClick={() => setFrozenFor(c)}>Вказати заморожену суму</MenuItem>
                                {c.status === 'archived' ? (
                                  <MenuItem onClick={() => updateCard(c, { status: 'active' })}>Повернути з архіву</MenuItem>
                                ) : (
                                  <MenuItem onClick={() => { updateCard(c, { status: 'archived' }); toast(`${cardLabel(c)} в архіві`); }}>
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
                        <LimitCell used={lim.day.turnover} limit={c.dailyLimit} tone={c.tones.dayTurnover} money dim={allDim} />
                        <LimitCell used={lim.month.turnover} limit={c.monthlyLimit} tone={c.tones.monthTurnover} money dim={allDim} />
                        <LimitCell used={lim.day.ops} limit={c.dailyOps} tone={c.tones.dayOps} dim={allDim} />
                        <LimitCell used={lim.month.ops} limit={c.monthlyOps} tone={c.tones.monthOps} dim={allDim} />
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

function LimitCell({ used, limit, tone, money, dim }: { used: number; limit: number; tone: Tone; money?: boolean; dim?: boolean }) {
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
  const cards = useCards().data ?? [];
  const settingsReady = !!useSettings().data;
  const { create, patch, patchGroup, setBalance } = useCardMutations();
  const toast = useUi((s) => s.toast);
  const card = id ? cards.find((c) => c.id === id) : undefined;
  const curBalance = card?.balance ?? 0;
  const [bank, setBank] = useState(card?.bank ?? 'Монобанк');
  const [nickname, setNickname] = useState(card?.nickname ?? '');
  const [last4, setLast4] = useState(card?.last4 ?? '');
  const [isFop, setIsFop] = useState(card?.isFop ?? false);
  const [balance, setBalanceStr] = useState(card ? inputNum(curBalance) : '');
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
  const [saving, setSaving] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);

  // Ліміти живуть у групі банку (сервер): нова картка того ж банку приєднується до неї.
  const bankName = bank.trim();
  const canonical = canonicalBank(bankName);
  const siblings = isFop ? [] : cards.filter((c) => c.id !== id && !c.isFop && c.bank === canonical && c.status !== 'archived');
  const lead = isFop ? undefined : cards.find((c) => c.id !== id && !c.isFop && c.bank === canonical);
  useEffect(() => {
    if (card) return;
    if (!lead) {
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

  // Повний номер / IBAN більше не зберігається: лише останні 4 символи.
  const last4N = last4.replace(/[^\dA-Za-z]/g, '').toUpperCase();
  const errors: string[] = [];
  if (!bankName) errors.push('Вкажіть банк');
  if (last4N.length !== 4) errors.push('Вкажіть останні 4 символи номера картки / IBAN');
  if (parseNum(dailyLimit) < 0 || parseNum(monthlyLimit) < 0) errors.push('Ліміти не можуть бути від’ємними');
  if (serverError) errors.unshift(serverError);

  const save = useCallback(async () => {
    setTried(true);
    setServerError(null);
    if (errors.filter((e) => e !== serverError).length || saving || !settingsReady) return;
    setSaving(true);
    const limits = {
      dailyLimit: money(parseNum(dailyLimit)),
      monthlyLimit: money(parseNum(monthlyLimit)),
      dailyOps: Math.round(parseNum(dailyOps)),
      monthlyOps: Math.round(parseNum(monthlyOps)),
      warnPct,
    };
    const fields = {
      nickname: nickname.trim() || null,
      status,
      blockReason: status === 'blocked' ? blockReason.trim() || null : null,
      maxSingle: parseNum(maxSingle) ? money(parseNum(maxSingle)) : null,
      defaultFeePct: dec(parseNum(feePct)),
      defaultFeeFixed: money(parseNum(feeFixed)),
      notes: notes.trim() || null,
    };
    try {
      if (card) {
        let updated = await patch.mutateAsync({ card, body: fields });
        const limitsChanged =
          parseNum(dailyLimit) !== card.dailyLimit ||
          parseNum(monthlyLimit) !== card.monthlyLimit ||
          Math.round(parseNum(dailyOps)) !== card.dailyOps ||
          Math.round(parseNum(monthlyOps)) !== card.monthlyOps ||
          warnPct !== card.warnPct;
        if (limitsChanged) await patchGroup.mutateAsync({ card: updated, body: limits });
        if (Math.abs(parseNum(balance) - curBalance) > 0.004) {
          updated = await setBalance.mutateAsync({ card: updated, amount: money(parseNum(balance)) });
        }
        toast('Картку збережено');
      } else {
        await create.mutateAsync({
          bank: bankName,
          last4: last4N,
          isFop,
          initialBalance: money(parseNum(balance)),
          frozenAmount: '0',
          ...limits,
          ...fields,
        });
        toast('Картку додано');
      }
      onClose();
    } catch (err) {
      setServerError(
        err instanceof ApiError && err.status === 412
          ? 'Картку змінено в іншому вікні — відкрийте її знову'
          : err instanceof ApiError
            ? 'Не вдалося зберегти: перевірте поля'
            : 'Немає зʼєднання з сервером',
      );
    } finally {
      setSaving(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [errors.length, balance, bankName, nickname, last4N, isFop, status, blockReason, dailyLimit, monthlyLimit, dailyOps, monthlyOps, maxSingle, feePct, feeFixed, warnPct, notes, card, curBalance, saving, settingsReady]);
  useHotkeySave(true, () => void save());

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
            <Btn variant="primary" className="flex-1" disabled={saving} onClick={() => void save()}>Зберегти картку</Btn>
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
              {card ? <TextInput value={bank} disabled /> : <BankPicker value={bank} onChange={setBank} invalid={tried && !bankName} />}
            </div>
            <Field label="Назва (необов'язково)">
              <TextInput value={nickname} onChange={(e) => setNickname(e.target.value)} placeholder="Black, Gold…" />
            </Field>
          </div>
          <Field label="Останні 4 символи картки / IBAN" hint="Повний номер не зберігається — лише останні 4 символи.">
            <TextInput
              value={last4N}
              autoComplete="off"
              spellCheck={false}
              disabled={!!card}
              placeholder="4412"
              onChange={(e) => setLast4(e.target.value.replace(/[^\dA-Za-z]/g, '').toUpperCase().slice(-4))}
              className="num tracking-[0.3em]"
              invalid={tried && last4N.length !== 4}
            />
          </Field>
          <div className="grid grid-cols-2 items-end gap-2">
            <Field label="Поточний баланс (₴)" hint={card ? 'Змініть, щоб звірити з банком. Угоди, внесені після цього, змінюватимуть баланс автоматично.' : 'Далі баланс змінюватиметься з кожною угодою'}>
              <NumInput value={balance} onChange={setBalanceStr} suffix="₴" placeholder="0" />
            </Field>
            <label className="flex h-[34px] cursor-pointer items-center gap-2 self-start mt-[22px] text-[13px]">
              <input type="checkbox" checked={isFop} disabled={!!card} onChange={(e) => setIsFop(e.target.checked)} /> Рахунок ФОП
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
  const { create: addExpense } = useExpenseMutations();
  const toast = useUi((s) => s.toast);
  const [date, setDate] = useState(todayKey());
  const [category, setCategory] = useState<ExpenseCategory>('retail');
  const [amount, setAmount] = useState('');
  const [note, setNote] = useState('');
  const save = () => {
    if (parseNum(amount) <= 0) return;
    addExpense.mutate(
      { date, cardId: card.id, category, amount: money(parseNum(amount)), note: note.trim() || null },
      { onSuccess: () => { toast('Витрату додано'); onClose(); }, onError: () => toast('Не вдалося додати витрату') },
    );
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
  const { patch } = useCardMutations();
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
          <Btn variant="primary" onClick={() => patch.mutate({ card, body: { frozenAmount: money(parseNum(amount)), frozenReason: reason } }, { onSuccess: onClose })}>Зберегти</Btn>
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
  const { remove, patch } = useCardMutations();
  const toast = useUi((s) => s.toast);
  const [hasDeals, setHasDeals] = useState(false);
  const archive = () => patch.mutate({ card, body: { status: 'archived' } }, { onSuccess: () => { toast(`${cardLabel(card)} в архіві`); onClose(); } });
  const del = () =>
    remove.mutate(card, {
      onSuccess: () => { toast('Картку видалено'); onClose(); },
      onError: (err) => {
        if (err instanceof ApiError && err.code === 'card_has_deals') setHasDeals(true);
        else toast('Не вдалося видалити картку');
      },
    });
  return (
    <Modal
      open
      onClose={onClose}
      title={`Видалити ${cardLabel(card)}?`}
      footer={
        <>
          <Btn onClick={onClose}>Скасувати</Btn>
          {hasDeals ? (
            <Btn variant="primary" onClick={archive}>В архів</Btn>
          ) : (
            <Btn variant="danger" onClick={del}>Видалити</Btn>
          )}
        </>
      }
    >
      <div className="text-[13px]">
        {hasDeals
          ? 'Картка вже використовується в угодах, тому її не можна видалити — історія угод має залишитися. Перенесіть її в архів: вона зникне зі списків, а ліміти й баланси збережуться.'
          : 'Якщо картка ще не використовувалась в угодах, її буде видалено разом із планом по ній. Інакше запропонуємо архів.'}
      </div>
    </Modal>
  );
}

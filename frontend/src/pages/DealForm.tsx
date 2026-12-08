import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowDownLeft, ArrowUpRight, Check, Plus, ShieldCheck, X, AlertTriangle, Percent } from 'lucide-react';
import { useData, useUi } from '../lib/store';
import type { Card, Deal, Direction, ExFeeMode, Settlement } from '../lib/types';
import { calcExFee, groupLimits, limitGroupOf, limitKey, limitLead, limitModeOf, limitTone, worstTone, type Tone } from '../lib/calc';
import { cardLabel, bankColor, feeFor } from '../lib/banks';
import { inputNum, num, parseNum, toLocalInput, uah } from '../lib/format';
import { BankDot, Badge, Bar, Btn, Field, NumInput, Segmented, Select, SlideOver, TextArea, TextInput, cx, toneTextCls, useHotkeySave } from '../components/ui';

interface AllocRow {
  key: number;
  cardId: string;
  amount: string;
  fee: string;
  amountTouched: boolean;
  feeTouched: boolean;
}

let rowSeq = 1;
const newRow = (cardId: string): AllocRow => ({ key: rowSeq++, cardId, amount: '', fee: '', amountTouched: false, feeTouched: false });

const r2 = (n: number) => Math.round(n * 100) / 100;

export function DealForm() {
  const { open, editId } = useUi((s) => s.dealForm);
  const close = useUi((s) => s.closeDeal);
  if (!open) return null;
  return <DealFormInner key={editId ?? 'new'} editId={editId} onClose={close} />;
}

function DealFormInner({ editId, onClose }: { editId?: string; onClose: () => void }) {
  const { cards, deals, settings, saveDeal } = useData();
  const toast = useUi((s) => s.toast);
  const editing = editId ? deals.find((d) => d.id === editId) : undefined;
  const usable = cards.filter((c) => c.status !== 'archived');
  const firstCard = usable.find((c) => c.status === 'active') ?? usable[0];

  const [direction, setDirection] = useState<Direction>(editing?.direction ?? 'sell');
  const [ts, setTs] = useState(toLocalInput(editing ? new Date(editing.ts) : new Date()));
  const [platform, setPlatform] = useState(editing?.platform ?? settings.platforms[0] ?? 'Binance');
  const [uahStr, setUahStr] = useState(editing ? inputNum(editing.uah) : '');
  const [priceStr, setPriceStr] = useState(editing ? inputNum(editing.price, 4) : '');
  const [feeMode, setFeeMode] = useState<ExFeeMode>(editing?.exFeeMode ?? 'taker');
  const [customStr, setCustomStr] = useState(editing ? inputNum(editing.exFeeCustom, 4) : '');
  const [customUnit, setCustomUnit] = useState<'pct' | 'usdt'>(editing?.exFeeCustomUnit ?? 'usdt');
  const [settlement, setSettlement] = useState<Settlement>(editing?.settlement ?? 'cards');
  const [rows, setRows] = useState<AllocRow[]>(() =>
    editing && editing.allocations.length
      ? editing.allocations.map((a) => ({ key: rowSeq++, cardId: a.cardId, amount: inputNum(a.amount), fee: inputNum(a.fee), amountTouched: true, feeTouched: true }))
      : [newRow(firstCard?.id ?? '')],
  );
  const [counterparty, setCounterparty] = useState(editing?.counterparty ?? '');
  const [memo, setMemo] = useState(editing?.memo ?? '');
  const [pctFor, setPctFor] = useState<number | null>(null);
  const [pctStr, setPctStr] = useState('');
  const [fixStr, setFixStr] = useState('');
  const [tried, setTried] = useState(false);

  const isSell = direction === 'sell';
  const fiat = parseNum(uahStr);
  const price = parseNum(priceStr);
  const qty = price > 0 ? fiat / price : 0;
  const exFee = calcExFee(qty, feeMode, parseNum(customStr), customUnit, settings);
  const usdtNet = isSell ? qty + exFee : qty - exFee;
  const cardById = (id: string) => cards.find((c) => c.id === id);

  // Автозаповнення суми та комісії, поки користувач їх не змінював.
  const effRows = useMemo(() => {
    return rows.map((r, i) => {
      let amount = parseNum(r.amount);
      if (!r.amountTouched) {
        if (rows.length === 1) amount = fiat;
      }
      let fee = parseNum(r.fee);
      if (!r.feeTouched) {
        const c = cardById(r.cardId);
        fee = c ? feeFor(amount, c.defaultFeePct, c.defaultFeeFixed ?? 0) : 0;
      }
      return { ...r, amountN: amount, feeN: fee, index: i };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, fiat, cards]);

  const allocated = effRows.reduce((s, r) => s + r.amountN, 0);
  const totalBankFee = settlement === 'cards' ? effRows.reduce((s, r) => s + r.feeN, 0) : 0;
  const diff = r2(fiat - allocated);
  const uahNet = isSell ? fiat - totalBankFee : fiat + totalBankFee;
  const real = usdtNet > 0 ? uahNet / usdtNet : 0;

  const at = new Date(ts);
  const countsHere = settings.turnoverMode === 'both' || (settings.turnoverMode === 'in' ? isSell : !isSell);

  // Перевірка лімітів по групі: картки одного банку — спільно, рахунок ФОП — окремо (і рахується на вхід).
  const checks = useMemo(() => {
    if (settlement !== 'cards') return [];
    const byGroup = new Map<string, { add: number; addO: number; used: Card[] }>();
    for (const r of effRows) {
      const c = cardById(r.cardId);
      if (!c) continue;
      const key = limitKey(c);
      const g = byGroup.get(key) ?? { add: 0, addO: 0, used: [] };
      g.add += r.amountN;
      g.addO += 1;
      if (!g.used.includes(c)) g.used.push(c);
      byGroup.set(key, g);
    }
    return Array.from(byGroup.entries()).map(([key, g]) => {
      const first = g.used[0];
      const card = limitLead(cards, first);
      const live = limitGroupOf(cards, first).filter((c) => c.status !== 'archived');
      const label = first.isFop ? cardLabel(first) : live.length > 1 ? `${first.bank} (спільно ${live.length} рах.)` : cardLabel(first);
      const gMode = limitModeOf(first, settings.turnoverMode);
      const lim = groupLimits(deals, cards, first, isNaN(at.getTime()) ? new Date() : at, settings.turnoverMode, editId);
      const add = g.add;
      // Чи йде цей ордер в оборот групи (картка: за налаштуванням; ФОП: лише надходження)
      const countsGroup = gMode === 'both' || (gMode === 'in' ? isSell : !isSell);
      const addT = countsGroup ? add : 0;
      const addO = g.addO;
      const items = [
        { label: 'Оборот за день', used: lim.day.turnover + addT, limit: card.dailyLimit, unit: '₴' },
        { label: 'Оборот за місяць', used: lim.month.turnover + addT, limit: card.monthlyLimit, unit: '₴' },
        { label: 'Операцій за день', used: lim.day.ops + addO, limit: card.dailyOps, unit: 'оп.' },
        { label: 'Операцій за місяць', used: lim.month.ops + addO, limit: card.monthlyOps, unit: 'оп.' },
      ].map((x) => ({ ...x, tone: limitTone(x.used, x.limit, card.warnPct) }));
      let tone: Tone = worstTone(...items.map((x) => x.tone));
      // Макс. разова сума — для кожного рахунку свій
      const singleCard = g.used.find((c) => c.maxSingle && effRows.some((r) => r.cardId === c.id && r.amountN > c.maxSingle!));
      const single = !!singleCard;
      if (single) tone = 'neg';
      const blocked = g.used.find((c) => c.status === 'blocked');
      const paused = g.used.find((c) => c.status === 'paused');
      if (blocked) tone = 'neg';
      if (paused && tone !== 'neg') tone = 'warn';
      return { bank: key, card, label, isFop: first.isFop, countsGroup, singleCard, blocked, paused, add, addO, items, tone, single };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [effRows, settlement, deals, ts, settings.turnoverMode, editId, countsHere, cards]);

  const errors: string[] = [];
  if (fiat <= 0) errors.push('Вкажіть суму в гривні');
  if (price <= 0) errors.push('Вкажіть ціну');
  if (isNaN(at.getTime())) errors.push('Некоректна дата');
  if (!isSell && usdtNet <= 0 && fiat > 0 && price > 0) errors.push('Комісія біржі більша за суму');
  if (settlement === 'cards') {
    if (!usable.length) errors.push('Спершу додайте картку на сторінці «Картки»');
    if (effRows.some((r) => !r.cardId)) errors.push('Оберіть картку');
    if (Math.abs(diff) > 0.009) errors.push('Розподіл по картках має дорівнювати сумі ордера');
  }
  const canSave = errors.length === 0;

  const doSave = useCallback(
    (again: boolean) => {
      setTried(true);
      if (!canSave) return;
      const deal: Omit<Deal, 'id'> & { id?: string } = {
        id: editId,
        ts: new Date(ts).toISOString(),
        platform,
        direction,
        uah: fiat,
        price,
        exFeeMode: feeMode,
        exFeeCustom: parseNum(customStr),
        exFeeCustomUnit: customUnit,
        exFee,
        settlement,
        allocations: settlement === 'cards' ? effRows.map((r) => ({ cardId: r.cardId, amount: r.amountN, fee: r.feeN })) : [],
        counterparty: counterparty.trim(),
        memo: memo.trim(),
      };
      saveDeal(deal);
      toast(editId ? 'Угоду оновлено' : `Збережено: ${isSell ? 'продаж' : 'купівля'} ${num(qty)} USDT`);
      if (again && !editId) {
        setUahStr('');
        setPriceStr('');
        setCounterparty('');
        setMemo('');
        setTs(toLocalInput(new Date()));
        setRows((rs) => rs.slice(0, 1).map((r) => ({ ...newRow(r.cardId) })));
        setTried(false);
      } else onClose();
    },
    [canSave, editId, ts, platform, direction, fiat, price, feeMode, customStr, customUnit, exFee, settlement, effRows, counterparty, memo, saveDeal, toast, isSell, qty, onClose],
  );
  const saveMain = useCallback(() => doSave(false), [doSave]);
  useHotkeySave(true, saveMain);

  const updRow = (key: number, patch: Partial<AllocRow>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  const splitAdd = () => {
    setRows((rs) => {
      // Зафіксувати поточні автозначення, щоб вони не «стрибали».
      const fixed = rs.map((r, i) => ({
        ...r,
        amount: r.amountTouched ? r.amount : inputNum(effRows[i]?.amountN ?? 0),
        amountTouched: true,
      }));
      const used = new Set(fixed.map((r) => r.cardId));
      const next = usable.find((c) => c.status === 'active' && !used.has(c.id)) ?? usable.find((c) => !used.has(c.id));
      return [...fixed, newRow(next?.id ?? '')];
    });
  };

  const fillRemainder = (key: number) => {
    const row = effRows.find((r) => r.key === key)!;
    const rest = r2(fiat - (allocated - row.amountN));
    updRow(key, { amount: inputNum(Math.max(0, rest)), amountTouched: true });
  };

  // Скинути попап % при зміні рядків
  useEffect(() => {
    if (pctFor !== null && !rows.some((r) => r.key === pctFor)) setPctFor(null);
  }, [rows, pctFor]);

  const accent = isSell ? 'neg' : 'pos';

  const header = (
    <>
      <span className={cx('h-2 w-2 rounded-full', isSell ? 'bg-neg' : 'bg-pos')} />
      <span className="text-[15px] font-semibold">{editId ? 'Редагувати угоду' : 'Додати угоду'}</span>
      <Badge tone="info">{isSell ? 'ПРОДАЖ' : 'КУПІВЛЯ'}</Badge>
    </>
  );

  const footer = (
    <div className="space-y-2 p-3">
      <div className={cx('rounded-md border p-2.5', isSell ? 'border-neg-line bg-neg-soft/40' : 'border-pos-line bg-pos-soft/40')}>
        <div className="flex items-center justify-between gap-2">
          <Badge tone={accent}>{isSell ? 'ПІДСУМОК ПРОДАЖУ' : 'ПІДСУМОК КУПІВЛІ'}</Badge>
          <span className="text-[13px] font-semibold num">
            {isSell ? `${num(usdtNet)} USDT → ${uah(uahNet, 2)}` : `${uah(uahNet, 2)} → ${num(usdtNet)} USDT`}
          </span>
        </div>
        <div className="mt-1.5 text-[12px] text-muted num">
          Комісії: біржа {num(exFee)} USDT · банк {uah(totalBankFee, 2)}
        </div>
        <div className="mt-0.5 flex justify-between text-[13px] font-semibold num">
          <span>Реальна ціна (з комісіями):</span>
          <span>{real ? `${num(real, 2)} ₴ / USDT` : '—'}</span>
        </div>
      </div>
      {tried && !canSave && (
        <div className="rounded border border-neg-line bg-neg-soft px-2 py-1.5 text-[12px] text-neg">{errors[0]}</div>
      )}
      <div className="flex gap-2">
        <Btn onClick={onClose} className="flex-1">Скасувати</Btn>
        {!editId && (
          <Btn variant="soft" className="flex-1" onClick={() => doSave(true)}>
            Зберегти й ще
          </Btn>
        )}
        <Btn variant="primary" className="flex-1" onClick={saveMain}>
          <Check size={14} /> Зберегти
        </Btn>
      </div>
    </div>
  );

  return (
    <SlideOver open onClose={onClose} header={header} footer={footer} width={460}>
      <div className="space-y-3 p-4">
        {/* Напрям */}
        <div>
          <div className="mb-1 text-[12px] font-medium text-muted">Напрям ордера</div>
          <div className="grid grid-cols-2 gap-2">
            {([
              ['sell', 'Продаж USDT', 'Крипта ↗ · гривня ↙', ArrowUpRight],
              ['buy', 'Купівля USDT', 'Гривня ↗ · крипта ↙', ArrowDownLeft],
            ] as const).map(([v, label, hint, Icon]) => {
              const on = direction === v;
              const tone = v === 'sell' ? 'neg' : 'pos';
              return (
                <button
                  key={v}
                  onClick={() => setDirection(v)}
                  className={cx(
                    'flex cursor-pointer flex-col items-center rounded-md border py-2.5',
                    on ? (tone === 'neg' ? 'border-neg bg-neg-soft text-neg' : 'border-pos bg-pos-soft text-pos') : 'border-line bg-subtle text-muted hover:text-ink',
                  )}
                >
                  <span className="flex items-center gap-1 text-[15px] font-semibold">
                    <Icon size={16} /> {label}
                  </span>
                  <span className="text-[11px] opacity-80">{hint}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <Field label="Дата й час">
            <TextInput type="datetime-local" value={ts} onChange={(e) => setTs(e.target.value)} />
          </Field>
          <Field label="Платформа">
            <Select value={platform} onChange={(e) => setPlatform(e.target.value)}>
              {Array.from(new Set([...settings.platforms, platform])).map((p) => (
                <option key={p} value={p}>{p} P2P</option>
              ))}
            </Select>
          </Field>
        </div>

        {/* Ордер */}
        <div className={cx('rounded-md border p-3', isSell ? 'border-neg-line bg-neg-soft/30' : 'border-pos-line bg-pos-soft/30')}>
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[13px] font-semibold">Ордер</span>
            <Badge tone={accent}>{isSell ? 'SELL USDT' : 'BUY USDT'}</Badge>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Сума (₴)">
              <NumInput autoFocus value={uahStr} onChange={setUahStr} suffix="₴" placeholder="30000" invalid={tried && fiat <= 0} />
            </Field>
            <Field label="Ціна (₴ за USDT)">
              <NumInput value={priceStr} onChange={setPriceStr} suffix="₴" placeholder="41.50" invalid={tried && price <= 0} />
            </Field>
          </div>
          <Field label={isSell ? 'Кількість до відпуску' : 'Кількість до отримання'} className="mt-2">
            <div className="flex h-[34px] items-center justify-between rounded border border-line bg-subtle px-2 num">
              <span className="font-semibold">{num(qty)}</span>
              <span className="text-[12px] text-muted">USDT</span>
            </div>
          </Field>
          <div className="mt-1 text-[11px] text-faint num">
            {num(fiat)} ₴ ÷ {num(price, 2)} ₴/USDT
          </div>
        </div>

        {/* Комісія біржі */}
        <div className="rounded-md border border-line p-3">
          <div className="mb-2 text-[13px] font-semibold">Комісія біржі</div>
          <Segmented
            className="w-full"
            value={feeMode}
            onChange={setFeeMode}
            options={[
              { value: 'none', label: 'Немає (0)' },
              { value: 'maker', label: `Мейкер ${num(settings.makerPct, 2)}%` },
              { value: 'taker', label: `Тейкер ${num(settings.takerUsdt, 2)} USDT` },
              { value: 'custom', label: 'Своя' },
            ]}
          />
          {feeMode === 'custom' && (
            <div className="mt-2 flex gap-2">
              <NumInput value={customStr} onChange={setCustomStr} placeholder="0" className="flex-1" />
              <Segmented size="sm" className="h-[34px] items-center" value={customUnit} onChange={setCustomUnit} options={[{ value: 'pct', label: '%' }, { value: 'usdt', label: 'USDT' }]} />
            </div>
          )}
          <div className="mt-2 flex justify-between text-[12px] num">
            <span className="text-neg">Комісія: {num(exFee, 4).replace(/0{1,2}$/, '')} USDT</span>
            <span className="text-muted">
              {isSell ? 'Всього спишеться' : 'Отримаєте'}: <b className="text-ink">{num(usdtNet)} USDT</b>
            </span>
          </div>
        </div>

        {/* Розподіл по картках */}
        <div className="rounded-md border border-line p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-[13px] font-semibold">Розподіл по картках</span>
            <Segmented
              size="sm"
              value={settlement}
              onChange={setSettlement}
              options={[
                { value: 'cards', label: 'Мої картки' },
                { value: 'transit', label: 'Транзит' },
              ]}
            />
          </div>

          {settlement === 'transit' ? (
            <div className="rounded border border-dashed border-line bg-subtle px-3 py-3 text-[12px] text-muted">
              Платить третя сторона, картки не задіяні. Ліміти й баланси карток не змінюються.
            </div>
          ) : !usable.length ? (
            <div className="rounded border border-dashed border-line bg-subtle px-3 py-3 text-[12px] text-muted">
              Немає карток. Додайте їх на сторінці «Картки» або оберіть «Транзит».
            </div>
          ) : (
            <div className="space-y-2">
              {effRows.map((r) => {
                const card = cardById(r.cardId);
                const chk = card ? checks.find((c) => c.bank === limitKey(card)) : undefined;
                // Показуємо найтісніший із грошових лімітів: денний або місячний.
                const money = (chk?.items.slice(0, 2) ?? []).filter((x) => x.limit > 0);
                const month = money.length ? money.reduce((a, b) => (b.limit - b.used < a.limit - a.used ? b : a)) : undefined;
                const left = month ? month.limit - month.used : 0;
                const leftTone = month?.tone ?? 'none';
                const leftWhat = month === chk?.items[0] ? 'на день' : 'на місяць';
                return (
                  <div key={r.key} className="rounded border border-line bg-surface p-2">
                    <div className="flex items-center gap-2">
                      {card && <BankDot color={bankColor(card.bank)} />}
                      <select
                        value={r.cardId}
                        onChange={(e) => updRow(r.key, { cardId: e.target.value, feeTouched: false })}
                        className="min-w-0 flex-1 cursor-pointer bg-transparent text-[13px] font-medium outline-none"
                      >
                        {usable.map((c) => (
                          <option key={c.id} value={c.id}>
                            {cardLabel(c)}{c.status !== 'active' ? ` (${c.status === 'paused' ? 'пауза' : 'заблок.'})` : ''}
                          </option>
                        ))}
                      </select>
                      {month && month.limit > 0 && (
                        <span className={cx('text-[12px] font-medium num whitespace-nowrap', toneTextCls(leftTone))}>
                          {left < 0 ? `Понад ліміт ${leftWhat} на ${uah(-left)}` : `${uah(left)} лишилось ${leftWhat}${leftTone === 'warn' ? ' (впритул)' : ''}`}
                        </span>
                      )}
                      {rows.length > 1 && (
                        <button className="cursor-pointer text-muted hover:text-neg" title="Прибрати" onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}>
                          <X size={14} />
                        </button>
                      )}
                    </div>
                    <div className="mt-2 grid grid-cols-[1fr_1fr_auto] items-end gap-2">
                      <Field
                        label="Сума (₴)"
                        right={
                          rows.length > 1 && r.index === rows.length - 1 ? (
                            <button className="cursor-pointer text-[11px] text-info hover:underline" onClick={() => fillRemainder(r.key)}>
                              Залишок
                            </button>
                          ) : undefined
                        }
                      >
                        <NumInput
                          value={r.amountTouched ? r.amount : inputNum(r.amountN)}
                          onChange={(v) => updRow(r.key, { amount: v, amountTouched: true })}
                          suffix="₴"
                          placeholder="0"
                        />
                      </Field>
                      <Field label="Комісія банку (₴)">
                        <NumInput
                          value={r.feeTouched ? r.fee : r.feeN ? inputNum(r.feeN) : ''}
                          onChange={(v) => updRow(r.key, { fee: v, feeTouched: true })}
                          suffix="₴"
                          placeholder="0.00"
                        />
                      </Field>
                      <div className="relative">
                        <button
                          title="Порахувати комісію: відсоток + фіксовано"
                          onClick={() => {
                            const c = cardById(r.cardId);
                            setPctFor(pctFor === r.key ? null : r.key);
                            setPctStr(c?.defaultFeePct ? inputNum(c.defaultFeePct, 3) : '');
                            setFixStr(c?.defaultFeeFixed ? inputNum(c.defaultFeeFixed) : '');
                          }}
                          className="flex h-[34px] cursor-pointer items-center gap-0.5 rounded border border-line bg-subtle px-2 text-[11px] text-info hover:bg-line"
                        >
                          <Percent size={11} />→₴
                        </button>
                        {pctFor === r.key && (
                          <div className="absolute right-0 top-9 z-10 w-60 rounded border border-line-strong bg-surface p-2 shadow-lg">
                            <div className="mb-1 text-[11px] text-muted">Комісія з {uah(r.amountN)}: відсоток + фіксовано</div>
                            <div
                              className="grid grid-cols-[1fr_auto_1fr] items-center gap-1"
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') {
                                  e.preventDefault();
                                  updRow(r.key, { fee: inputNum(feeFor(r.amountN, parseNum(pctStr), parseNum(fixStr))), feeTouched: true });
                                  setPctFor(null);
                                }
                              }}
                            >
                              <NumInput autoFocus value={pctStr} onChange={setPctStr} suffix="%" placeholder="0.5" />
                              <span className="text-muted">+</span>
                              <NumInput value={fixStr} onChange={setFixStr} suffix="₴" placeholder="5" />
                            </div>
                            <div className="mt-1.5 flex items-center justify-between gap-2">
                              <span className="text-[12px] font-medium num">= {uah(feeFor(r.amountN, parseNum(pctStr), parseNum(fixStr)), 2)}</span>
                              <Btn
                                size="sm"
                                variant="primary"
                                onClick={() => {
                                  updRow(r.key, { fee: inputNum(feeFor(r.amountN, parseNum(pctStr), parseNum(fixStr))), feeTouched: true });
                                  setPctFor(null);
                                }}
                              >
                                Підставити
                              </Btn>
                            </div>
                          </div>
                        )}
                      </div>
                    </div>
                    <div className="mt-1 text-[11px] text-muted num">
                      {r.feeN ? '' : 'Без комісії · '}
                      {isSell ? 'Надійде на картку' : 'Спишеться з картки'}: {uah(isSell ? r.amountN - r.feeN : r.amountN + r.feeN, 2)}
                    </div>
                  </div>
                );
              })}

              <button onClick={splitAdd} className="flex cursor-pointer items-center gap-1 text-[12px] font-medium text-info hover:underline">
                <Plus size={13} /> Розділити на кілька карток
              </button>

              <div
                className={cx(
                  'rounded border px-2 py-1.5 text-[12px] num',
                  Math.abs(diff) < 0.01 ? 'border-pos-line bg-pos-soft text-pos' : diff > 0 ? 'border-warn-line bg-warn-soft text-warn' : 'border-neg-line bg-neg-soft text-neg',
                )}
              >
                <div className="flex justify-between">
                  <span>Розподілено: {num(allocated)} / {num(fiat)} ₴</span>
                  <span className="font-medium">
                    {Math.abs(diff) < 0.01 ? '✓ 100%' : diff > 0 ? `Лишилось ${uah(diff, 2)}` : `Понад на ${uah(-diff, 2)}`}
                  </span>
                </div>
                <Bar used={allocated} limit={fiat || 1} tone={Math.abs(diff) < 0.01 ? 'pos' : diff > 0 ? 'warn' : 'neg'} className="mt-1 bg-surface" />
              </div>
              <div className="flex justify-between text-[12px] text-muted num">
                <span>Усього комісій банку:</span>
                <b className="text-ink">{uah(totalBankFee, 2)}</b>
              </div>
            </div>
          )}
        </div>

        {/* Ліміти */}
        <div className="rounded-md border border-line p-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[13px] font-semibold">
              <ShieldCheck size={15} /> Перевірка лімітів
            </span>
            {settlement === 'cards' && <span className="text-[11px] text-muted">Перевірено карток: {checks.length}</span>}
          </div>
          {settlement === 'transit' ? (
            <div className="text-[12px] text-muted">Транзитний ордер: ліміти карток не зачіпаються.</div>
          ) : (
            <div className="divide-y divide-line">
              {checks.map((c) => (
                <div key={c.bank} className="py-2 first:pt-0 last:pb-0">
                  <div className="mb-1 flex items-center gap-2">
                    <BankDot color={bankColor(c.bank)} />
                    <span className="flex-1 text-[12px] font-medium">{c.label}</span>
                    <ToneIcon tone={c.tone} />
                  </div>
                  <div className="grid grid-cols-2 gap-x-3 gap-y-1.5">
                    {c.items.map((it) => (
                      <div key={it.label}>
                        <div className="flex justify-between text-[11px]">
                          <span className="text-muted">{it.label}</span>
                          <span className={cx('num', toneTextCls(it.tone))}>
                            {it.limit ? `${it.unit === '₴' ? num(it.used / 1000, 1) + 'k' : it.used} / ${it.unit === '₴' ? num(it.limit / 1000, 1) + 'k' : it.limit}` : 'без ліміту'}
                          </span>
                        </div>
                        <Bar used={it.used} limit={it.limit} tone={it.tone} className="mt-0.5" />
                      </div>
                    ))}
                  </div>
                  <div className="mt-1 text-[11px] text-faint num">
                    Цей ордер додає: {c.countsGroup ? uah(c.add, 2) : '0 ₴ обороту'} · +{c.addO} оп.
                    {c.isFop ? ' · ліміт ФОП рахується на вхід (надходження)' : ''}
                    {c.singleCard ? ` · більше за макс. разову суму ${cardLabel(c.singleCard)} (${uah(c.singleCard.maxSingle!)})` : ''}
                  </div>
                </div>
              ))}
              <LimitBanner checks={checks} />
            </div>
          )}
        </div>

        <Field label="Контрагент / ID ордера">
          <TextInput value={counterparty} onChange={(e) => setCounterparty(e.target.value)} placeholder="Order #2049182390 · Alex_Crypto" />
        </Field>
        <Field label="Нотатка">
          <TextArea rows={2} value={memo} onChange={(e) => setMemo(e.target.value)} placeholder="Необов'язково" />
        </Field>
      </div>
    </SlideOver>
  );
}

function ToneIcon({ tone }: { tone: Tone }) {
  if (tone === 'neg') return <span className="flex h-4 w-4 items-center justify-center rounded-full bg-neg text-white"><X size={11} /></span>;
  if (tone === 'warn') return <AlertTriangle size={14} className="text-warn" />;
  return <span className="flex h-4 w-4 items-center justify-center rounded-full bg-pos text-white"><Check size={11} /></span>;
}

function LimitBanner({ checks }: { checks: { bank: string; label: string; blocked?: Card; paused?: Card; tone: Tone; items: { label: string; used: number; limit: number; tone: Tone }[] }[] }) {
  if (!checks.length) return null;
  const bad = checks.filter((c) => c.tone === 'neg');
  const warn = checks.filter((c) => c.tone === 'warn');
  if (bad.length)
    return (
      <div className="mt-2 rounded border border-neg-line bg-neg-soft px-2 py-1.5 text-[12px] text-neg">
        Понад ліміт: {bad.map((b) => b.label).join(', ')}. Угоду все одно можна зберегти.
        {bad.some((b) => b.blocked) ? ' (є заблокована картка)' : ''}
      </div>
    );
  if (warn.length)
    return (
      <div className="mt-2 space-y-0.5 rounded border border-warn-line bg-warn-soft px-2 py-1.5 text-[12px] text-warn">
        {warn.map((w) => {
          const top = w.items.reduce((a, b) => (b.limit && b.used / b.limit > (a.limit ? a.used / a.limit : 0) ? b : a), w.items[0]);
          return (
            <div key={w.bank}>
              {w.paused
                ? `${cardLabel(w.paused)} на паузі`
                : `${w.label}: ${top.label.toLowerCase()} після збереження ${Math.round((top.used / top.limit) * 100)}% від ліміту`}
            </div>
          );
        })}
      </div>
    );
  return <div className="mt-2 rounded border border-pos-line bg-pos-soft px-2 py-1.5 text-[12px] text-pos">Усі картки в межах лімітів</div>;
}

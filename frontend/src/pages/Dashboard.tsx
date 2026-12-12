import { useStored } from '../lib/useStored';
import { useMemo, useState } from 'react';
import { AlertTriangle, ArrowRight, Info, Plus } from 'lucide-react';
import { useUi } from '../lib/store';
import { bankColor, cardShort } from '../lib/banks';
import { addDays, dateShort, dayKey, num, signed, startOfDay, uah, WEEKDAYS } from '../lib/format';
import { Btn, Kpi, Segmented, cx } from '../components/ui';
import { PERIODS, useBalances, useCards, useSettings, useStats, useStatsSeries, type Period } from '../api/hooks';
import { EMPTY_STATS } from '../api/convert';
import type { Page } from '../components/Layout';

export function Dashboard({ go }: { go: (p: Page) => void }) {
  const openDeal = useUi((s) => s.openDeal);
  const settings = useSettings().data;
  const cards = useCards().data ?? [];
  const balances = useBalances().data;
  const allCount = useStats('all').data?.current.count ?? 0;
  const [period, setPeriod] = useStored<Period>('dashboard.period', 'today');
  const [showDays, setShowDays] = useStored('dashboard.days', 7);

  const rate = settings?.usdtRate ?? 0;
  const startCapital = settings?.startCapital ?? 0;
  const periodStats = useStats(period, true).data;
  const s = periodStats?.current ?? EMPTY_STATS;
  const prev = periodStats?.previous ?? null;
  const change = prev && prev.net && s.net !== null ? ((s.net - prev.net) / Math.abs(prev.net)) * 100 : null;

  // Server per-day series (local days): index 0 = today.
  const today0 = startOfDay(new Date());
  const series = useStatsSeries(dayKey(addDays(today0, -29)), dayKey(addDays(today0, 1))).data;
  const days = useMemo(() => {
    const byDay = new Map((series ?? []).map((st) => [st.dateFrom, st]));
    return Array.from({ length: 30 }, (_, i) => {
      const d = addDays(today0, -i);
      return { d, i, st: byDay.get(dayKey(d)) ?? EMPTY_STATS };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [series]);

  const live = cards.filter((c) => c.status !== 'archived');
  const balanceOf = new Map((balances?.cards ?? []).map((b) => [b.cardId, b.balance]));
  const cap = {
    total: balances?.total ?? 0,
    onCards: balances?.onCards ?? 0,
    frozen: balances?.frozen ?? 0,
    onExchanges: balances?.onExchanges ?? 0,
    exUsdt: balances?.exchangeUsdt ?? 0,
    perExchange: balances?.exchanges ?? [],
    perCard: live.map((card) => ({ card, balance: balanceOf.get(card.id) ?? card.balance })),
  };
  const chart = days.slice(0, 14).reverse();
  const maxAbs = Math.max(1, ...chart.map((x) => Math.abs(x.st.net ?? 0)));
  const week = days.slice(0, 7);
  const weekNet = week.reduce((a, x) => a + (x.st.net ?? 0), 0);
  const weekUah = week.reduce((a, x) => a + (x.st.netUah ?? 0), 0);

  // Заблоковані картки + групи лімітів (банк або ФОП), де ліміти впритул або перевищені
  const blockedCards = cards.filter((c) => c.status === 'blocked').map(cardShort);
  // Server-computed group tone: one entry per limit group of active cards.
  const seenGroups = new Set<string>();
  const limitBanks: string[] = [];
  for (const c of cards) {
    if (c.status !== 'active' || seenGroups.has(c.limitGroupId)) continue;
    seenGroups.add(c.limitGroupId);
    if (c.tone === 'warn' || c.tone === 'neg') limitBanks.push(c.isFop ? cardShort(c) : c.bank);
  }
  const attention = [...blockedCards, ...limitBanks];

  const empty = !allCount && !cards.length && !!settings;
  const growth = startCapital ? cap.total - startCapital : 0;

  return (
    <div className="mx-auto max-w-[1400px] space-y-3">
      {attention.length > 0 && (
        <div className="flex items-center gap-2 rounded-lg border border-warn-line bg-warn-soft px-3 py-2 text-[12px] text-warn">
          <AlertTriangle size={14} />
          <span>
            Потребують уваги: {attention.join(', ')}
          </span>
          <button className="ml-auto flex cursor-pointer items-center gap-1 font-medium hover:underline" onClick={() => go('cards')}>
            До карток <ArrowRight size={12} />
          </button>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-[20px] font-semibold tracking-tight">Дашборд</h1>
        <Segmented className="ml-auto" size="sm" value={period} onChange={setPeriod} options={PERIODS.map((p) => ({ value: p.value, label: p.label }))} />
      </div>

      {empty && (
        <div className="rounded-lg border border-dashed border-line-strong bg-surface p-6 text-center">
          <div className="text-[15px] font-semibold">Ласкаво просимо до ZAZOR</div>
          <div className="mx-auto mt-1 max-w-lg text-[13px] text-muted">
            Почніть із карток: додайте їх і вкажіть P2P-ліміти. Потім записуйте кожен ордер окремо, і дашборд порахує заробіток, спред і капітал.
          </div>
          <div className="mt-3 flex justify-center gap-2">
            <Btn variant="primary" onClick={() => go('cards')}>
              <Plus size={14} /> Додати картки
            </Btn>
          </div>
        </div>
      )}

      {/* Чистий заробіток */}
      <section className="rounded-lg border border-pos-line bg-pos-soft/40 p-4">
        <div className="flex items-start justify-between gap-2">
          <div className="label flex items-center gap-1 !text-pos">
            Чистий заробіток
            <span title="Закритий обсяг × спред мінус комісії біржі, банку та витрати на прогрів карток">
              <Info size={12} />
            </span>
          </div>
          {change !== null && (
            <span className={cx('rounded px-2 py-0.5 text-[12px] font-medium', change >= 0 ? 'bg-pos-soft text-pos' : 'bg-neg-soft text-neg')}>
              {signed(change, 0)}% до попереднього періоду
            </span>
          )}
        </div>
        <div className="mt-2 flex flex-wrap items-baseline gap-x-8 gap-y-1">
          <BigNum label="USDT" value={s.net} d={2} unit="USDT" />
          <BigNum label="UAH" value={s.netUah} d={0} unit="₴" />
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[12px] num">
          <Chip label="Валовий спред" value={s.gross} />
          <ArrowRight size={12} className="text-faint" />
          <Chip label="Комісії біржі" value={-s.exchFees} />
          <ArrowRight size={12} className="text-faint" />
          <Chip label="Комісії банку" value={-s.bankFeesUsdt} />
          <ArrowRight size={12} className="text-faint" />
          <Chip label="Прогрів карток" value={-s.warmUsdt} />
          <ArrowRight size={12} className="text-faint" />
          <span className="rounded bg-pos px-2 py-1 font-semibold text-white">= {s.net === null ? '—' : `${signed(s.net)} USDT`}</span>
        </div>
      </section>

      {/* Капітал */}
      <section className="grid gap-4 rounded-lg border border-line bg-surface p-4 lg:grid-cols-[280px_1fr]">
        <div>
          <div className="label">Робочий капітал</div>
          <div className="mt-1 text-[24px] font-semibold leading-8 num">{uah(cap.total)}</div>
          <div className="text-[12px] text-muted num">≈ {num(rate ? cap.total / rate : 0)} USDT за курсом {num(rate)}</div>
          {startCapital > 0 && (
            <div className="mt-1 text-[12px] num">
              <span className="text-muted">Старт {uah(startCapital)} · </span>
              <span className={growth >= 0 ? 'text-pos' : 'text-neg'}>
                Приріст {signed(growth, 0)} ₴ ({signed((growth / startCapital) * 100, 1)}%)
              </span>
            </div>
          )}
        </div>
        <div>
          <div className="flex h-3 w-full overflow-hidden rounded-sm bg-subtle">
            {cap.total > 0 &&
              [
                [cap.onExchanges, 'bg-info'],
                [cap.onCards, 'bg-pos'],
                [cap.frozen, 'bg-warn'],
              ].map(([v, c], i) => <div key={i} className={c as string} style={{ width: `${Math.max(0, (v as number) / cap.total) * 100}%` }} />)}
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            <CapPart dot="bg-info" label="На біржах" value={cap.onExchanges} total={cap.total} usdt={cap.exUsdt}
              items={cap.perExchange.map((x) => `${x.platform} ${num(x.usdt)} USDT`)} />
            <CapPart dot="bg-pos" label="На картках" value={cap.onCards} total={cap.total}
              items={cap.perCard.map((x) => `${cardShort(x.card)} ${num(x.balance, 0)} ₴`)} colors={cap.perCard.map((x) => bankColor(x.card.bank))} />
            <CapPart dot="bg-warn" label="Заморожено" value={cap.frozen} total={cap.total}
              items={cap.perCard.filter((x) => x.card.frozen > 0).map((x) => `${cardShort(x.card)} ${num(x.card.frozen, 0)} ₴ · ${x.card.frozenReason}`)} />
          </div>
          <div className="mt-2 text-[11px] text-faint">
            Разом = біржі + картки + заморожено. Баланси бірж і стартовий капітал задаються в «Налаштуваннях».
          </div>
        </div>
      </section>

      {/* Активність */}
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-5">
        <Kpi label="Прокрут" value={uah(s.turnoverUah)} sub={`${num(s.turnoverUsdt)} USDT`} />
        <Kpi label="Обмінів" value={s.count} sub={`${s.sellCount} продажів / ${s.buyCount} купівель`} />
        <Kpi label="Сер. сума обміну" value={s.count ? uah(s.turnoverUah / s.count) : '—'} sub={s.count ? `${num(s.turnoverUsdt / s.count)} USDT` : undefined} />
        <Kpi
          label="Сер. спред (зазор)"
          value={s.avgSell && s.avgBuy ? <>{num(s.spread)} ₴ <span className="text-[12px] font-normal text-muted">{num(s.spreadPct, 2)} %</span></> : '—'}
          sub={s.avgSell && s.avgBuy ? `${num(s.avgSell)} → ${num(s.avgBuy)}` : 'потрібні і продажі, і купівлі'}
        />
        <Kpi label="Заробіток на обмін" value={s.net !== null && s.count ? `${signed(s.net / s.count)} USDT` : '—'} tone={s.net !== null && s.count ? (s.net >= 0 ? 'pos' : 'neg') : undefined} sub="чистий заробіток / к-сть обмінів" />
      </div>

      {/* По днях */}
      <section className="rounded-lg border border-line bg-surface">
        <div className="flex items-center justify-between border-b border-line px-3 py-2">
          <div className="label">Заробіток по днях · останні 14 днів</div>
          <div className="flex items-center gap-3 text-[11px] text-muted">
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-pos" /> Сьогодні</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-pos/40" /> Прибутковий</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-neg/70" /> Збитковий</span>
          </div>
        </div>
        <div className="grid gap-4 p-3 lg:grid-cols-[3fr_2fr]">
          <div>
            <div className="flex h-48 items-stretch gap-1.5">
              {chart.map(({ d, i, st }) => {
                const v = st.net ?? 0;
                const h = (Math.abs(v) / maxAbs) * 50;
                return (
                  <div key={i} className="group relative flex flex-1 flex-col" title={`${dateShort(d)}: ${st.net === null ? 'немає закритого обсягу' : `${signed(v)} USDT`}`}>
                    <div className="flex flex-1 flex-col justify-end">
                      {v > 0 && <div className={cx('rounded-t-sm', i === 0 ? 'bg-pos' : 'bg-pos/40 group-hover:bg-pos/60')} style={{ height: `${h * 2}%` }} />}
                    </div>
                    <div className="h-px bg-line-strong" />
                    <div className="flex flex-1 flex-col justify-start">
                      {v < 0 && <div className="rounded-b-sm bg-neg/70" style={{ height: `${h * 2}%` }} />}
                    </div>
                  </div>
                );
              })}
            </div>
            <div className="mt-1 flex gap-1.5">
              {chart.map(({ d, i }) => (
                <div key={i} className={cx('flex-1 text-center text-[10px] num', i === 0 ? 'font-semibold text-ink' : 'text-faint')}>
                  {i === 0 ? 'Сьог.' : d.getDate()}
                </div>
              ))}
            </div>
          </div>
          <div>
            <div className="divide-y divide-line">
              {days.slice(0, showDays).map(({ d, i, st }) => (
                <div key={i} className="flex items-center gap-2 py-1.5 text-[12px]">
                  <span className="w-28 text-muted">
                    {i === 0 ? 'Сьогодні' : i === 1 ? 'Вчора' : i === 2 ? 'Позавчора' : `${WEEKDAYS[d.getDay()]}, ${dateShort(d)}`}
                  </span>
                  <span className={cx('w-28 text-right font-semibold num', st.net === null ? 'text-faint' : st.net >= 0 ? 'text-pos' : 'text-neg')}>
                    {st.net === null ? '—' : `${signed(st.net)} USDT`}
                  </span>
                  <span className="w-24 text-right num text-muted">{st.netUah === null ? '' : `${signed(st.netUah, 0)} ₴`}</span>
                  <span className="ml-auto text-[11px] text-faint">{st.count} обм.</span>
                </div>
              ))}
            </div>
            <button className="mt-1 cursor-pointer text-[12px] text-info hover:underline" onClick={() => setShowDays(showDays === 7 ? 30 : 7)}>
              {showDays === 7 ? 'Показати 30 днів' : 'Згорнути'}
            </button>
          </div>
        </div>
        <div className="border-t border-line px-3 py-2 text-[12px] num">
          За 7 днів: <b className={weekNet >= 0 ? 'text-pos' : 'text-neg'}>{signed(weekNet)} USDT</b> · {signed(weekUah, 0)} ₴ · в середньому{' '}
          {signed(weekNet / 7)} USDT на день
        </div>
      </section>

      {!allCount && cards.length > 0 && (
        <div className="text-center">
          <Btn variant="primary" onClick={() => openDeal()}><Plus size={14} /> Додати першу угоду</Btn>
        </div>
      )}
    </div>
  );
}

function BigNum({ label, value, d, unit }: { label: string; value: number | null; d: number; unit: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="text-[12px] font-medium text-muted">{label}:</span>
      <span className={cx('text-[32px] font-semibold leading-10 tracking-tight num', value === null ? 'text-faint' : value >= 0 ? 'text-pos' : 'text-neg')}>
        {value === null ? '—' : `${signed(value, d)} ${unit}`}
      </span>
    </div>
  );
}

function Chip({ label, value }: { label: string; value: number }) {
  const zero = Math.abs(value) < 0.005;
  return (
    <span className="rounded border border-line bg-surface px-2 py-1">
      {label}{' '}
      <b className={zero ? 'text-faint' : value > 0 ? 'text-pos' : 'text-neg'}>{zero ? '—' : signed(value)}</b>
    </span>
  );
}

function CapPart({ dot, label, value, total, usdt, items, colors }: { dot: string; label: string; value: number; total: number; usdt?: number; items: string[]; colors?: string[] }) {
  return (
    <div>
      <div className="flex items-center gap-1.5 text-[12px] font-medium">
        <span className={cx('h-2 w-2 rounded-full', dot)} /> {label}
        <span className="ml-auto text-[11px] text-muted num">{total > 0 ? `${Math.round((value / total) * 100)}%` : ''}</span>
      </div>
      <div className="mt-0.5 text-[15px] font-semibold num">{uah(value)}</div>
      {usdt !== undefined && <div className="text-[11px] text-muted num">{num(usdt)} USDT</div>}
      <div className="mt-1 space-y-0.5">
        {items.slice(0, 6).map((t, i) => (
          <div key={i} className="flex items-center gap-1 truncate text-[11px] text-muted num">
            {colors && <span className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: colors[i] }} />}
            {t}
          </div>
        ))}
        {!items.length && <div className="text-[11px] text-faint">—</div>}
      </div>
    </div>
  );
}

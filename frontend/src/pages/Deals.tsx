import { useStored } from '../lib/useStored';
import { useEffect, useMemo, useState } from 'react';
import { ArrowDownLeft, ArrowUpRight, Download, Info, Pencil, Plus, Search, Trash2 } from 'lucide-react';
import { useUi } from '../lib/store';
import { bankColor, cardShort } from '../lib/banks';
import { dayLabel, num, signed, time, uah } from '../lib/format';
import { Badge, BankDot, Btn, Empty, IconBtn, Kpi, Modal, Segmented, Select, TextInput, cx } from '../components/ui';
import { EMPTY_STATS, toNum, type DealVM } from '../api/convert';
import { PERIODS, fetchAllDeals, useCards, useDealMutations, useDeals, useSettings, useStats, type DealFilters, type Period } from '../api/hooks';

const PAGE = 25;

export function Deals() {
  const settings = useSettings().data;
  const cards = useCards().data ?? [];
  const { voidDeal, restore } = useDealMutations();
  const { openDeal, toast } = useUi();
  const [period, setPeriod] = useStored<Period>('deals.period', 'today');
  const [dir, setDir] = useStored<'all' | 'sell' | 'buy'>('deals.dir', 'all');
  const [platform, setPlatform] = useStored('deals.platform', 'all');
  const [cardF, setCardF] = useStored('deals.card', 'all');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(0);
  const [toDelete, setToDelete] = useState<DealVM | null>(null);
  const [qDebounced, setQDebounced] = useState('');
  useEffect(() => {
    const t = setTimeout(() => setQDebounced(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  const stats = useStats(period).data?.current ?? EMPTY_STATS;
  const allCount = useStats('all').data?.current.count ?? 0;
  const cardById = (id: string) => cards.find((c) => c.id === id);

  // Filtering, totals and paging happen on the server (cursor pages of 25).
  const filters = useMemo<DealFilters>(
    () => ({
      period,
      ...(dir !== 'all' ? { direction: dir } : {}),
      ...(platform !== 'all' ? { platform } : {}),
      ...(cardF === 'transit' ? { settlement: 'transit' as const } : cardF !== 'all' ? { cardId: cardF } : {}),
      ...(qDebounced ? { q: qDebounced } : {}),
    }),
    [period, dir, platform, cardF, qDebounced],
  );
  const dealsQuery = useDeals(filters, PAGE);
  const loaded = dealsQuery.data?.pages ?? [];
  const summary = loaded[0]?.summary;
  const total = summary?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  const cur = Math.min(page, Math.max(0, loaded.length - 1));
  const rows = loaded[cur]?.items ?? [];
  useEffect(() => setPage(0), [filters]);
  const goPage = async (n: number) => {
    if (n >= loaded.length && dealsQuery.hasNextPage) await dealsQuery.fetchNextPage();
    setPage(n);
  };
  const tot = {
    usdt: toNum(summary?.usdt),
    uah: toNum(summary?.uah),
    sell: summary?.sellCount ?? 0,
    fee: toNum(summary?.bankFees),
  };
  const platforms = settings?.platforms ?? [];

  const exportCsv = async () => {
    const filtered = await fetchAllDeals(filters);
    const head = ['Дата', 'Платформа', 'Напрям', 'USDT', 'Ціна', 'Сума ₴', 'Комісія біржі USDT', 'Комісія банку ₴', 'Картки', 'Реальна ціна', 'Контрагент', 'Нотатка'];
    const esc = (v: string | number) => `"${String(v).replace(/"/g, '""')}"`;
    const lines = filtered.map((d) =>
      [
        new Date(d.ts).toLocaleString('uk-UA'),
        d.platform,
        d.direction === 'sell' ? 'Продаж' : 'Купівля',
        d.qty.toFixed(2),
        d.price,
        d.uah,
        d.exFee,
        d.bankFees,
        d.settlement === 'transit' ? 'Транзит' : d.allocations.map((a) => { const c = cardById(a.cardId); return `${c ? cardShort(c) : 'Видалена'}: ${a.amount}`; }).join('; '),
        d.realPrice.toFixed(4),
        d.counterparty,
        d.memo,
      ].map(esc).join(';'),
    );
    const blob = new Blob(['﻿' + [head.map(esc).join(';'), ...lines].join('\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `zazor-deals-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const periodLabel = PERIODS.find((p) => p.value === period)!.label.toLowerCase();

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-[20px] font-semibold tracking-tight">Журнал угод</h1>
        <Badge>{allCount} ордерів</Badge>
        <span className="text-[12px] text-muted">· один рядок = один ордер</span>
        <div className="ml-auto flex items-center gap-2">
          <Segmented size="sm" value={period} onChange={(v) => { setPeriod(v); setPage(0); }} options={PERIODS.map((p) => ({ value: p.value, label: p.label }))} />
          <Btn onClick={() => void exportCsv()} disabled={!total}>
            <Download size={14} /> CSV
          </Btn>
          <Btn variant="primary" onClick={() => openDeal()}>
            <Plus size={14} /> Додати угоду
          </Btn>
        </div>
      </div>

      {/* KPI */}
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-[repeat(5,minmax(0,1fr))_minmax(0,1.7fr)]">
        <Kpi label="Продано USDT" value={num(stats.sellQty)} tone={stats.sellQty ? 'neg' : undefined} sub={`${stats.sellCount} ордерів`} />
        <Kpi label="Куплено USDT" value={num(stats.buyQty)} tone={stats.buyQty ? 'pos' : undefined} sub={`${stats.buyCount} ордерів`} />
        <Kpi label="Сер. ціна продажу" value={stats.avgSell ? `${num(stats.avgSell)} ₴` : '—'} sub="₴ / USDT" />
        <Kpi label="Сер. ціна купівлі" value={stats.avgBuy ? `${num(stats.avgBuy)} ₴` : '—'} sub="₴ / USDT" />
        <Kpi
          label="Сер. спред"
          hint="продаж − купівля"
          value={stats.avgSell && stats.avgBuy ? <>{num(stats.spread)} ₴ <span className="text-[12px] font-normal text-muted">{num(stats.spreadPct, 2)} %</span></> : '—'}
          tone={stats.avgSell && stats.avgBuy ? (stats.spread >= 0 ? undefined : 'neg') : undefined}
        />
        <div className="col-span-2 rounded-lg border border-pos-line border-l-[3px] border-l-pos bg-pos-soft/50 px-3 py-2.5 md:col-span-3 xl:col-span-1">
          <div className="label flex items-center gap-1">
            Чистий заробіток · {periodLabel}
            <span title="Рахується тільки по закритому обсягу (менше з проданого й купленого USDT), мінус комісії біржі, банку та витрати на прогрів. Незакритий обсяг у прибуток не йде.">
              <Info size={12} />
            </span>
          </div>
          <div className="mt-1 grid grid-cols-2 gap-2">
            <Earn label="USDT" value={stats.net} d={2} unit="USDT" />
            <Earn label="UAH" value={stats.netUah} d={0} unit="₴" />
          </div>
          <div className="mt-0.5 text-[11px] text-muted num">Закритий обсяг: {num(stats.matched)} USDT</div>
        </div>
      </div>

      {/* Фільтри */}
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-surface p-2">
        <Segmented
          size="sm"
          value={dir}
          onChange={(v) => { setDir(v); setPage(0); }}
          options={[
            { value: 'all', label: 'Усі' },
            { value: 'sell', label: <span className="text-neg">Лише продаж</span> },
            { value: 'buy', label: <span className="text-pos">Лише купівля</span> },
          ]}
        />
        <Select className="!h-8 !w-auto" value={platform} onChange={(e) => { setPlatform(e.target.value); setPage(0); }}>
          <option value="all">Усі платформи</option>
          {platforms.map((p) => <option key={p} value={p}>{p}</option>)}
        </Select>
        <Select className="!h-8 !w-auto" value={cardF} onChange={(e) => { setCardF(e.target.value); setPage(0); }}>
          <option value="all">Усі картки</option>
          <option value="transit">Лише транзит</option>
          {cards.map((c) => <option key={c.id} value={c.id}>{cardShort(c)}</option>)}
        </Select>
        <div className="relative ml-auto w-72 max-w-full">
          <Search size={14} className="absolute left-2 top-1/2 -translate-y-1/2 text-faint" />
          <TextInput className="!h-8 pl-7" placeholder="Пошук: ID ордера, контрагент, нотатка…" value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} />
        </div>
      </div>

      {/* Таблиця */}
      <div className="overflow-hidden rounded-lg border border-line bg-surface">
        <div className="flex items-center justify-between border-b border-line px-3 py-2">
          <span className="label flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-info" /> Потік ордерів</span>
          <span className="text-[11px] text-muted">{total ? `Ордери ${cur * PAGE + 1}–${cur * PAGE + rows.length} з ${total}` : dealsQuery.isLoading ? 'Завантаження…' : 'Немає ордерів'}</span>
        </div>
        {!total ? (
          <Empty title={dealsQuery.isLoading ? 'Завантаження…' : allCount ? 'За цими фільтрами нічого немає' : 'Ще немає жодної угоди'}>
            <Btn variant="primary" onClick={() => openDeal()}><Plus size={14} /> Додати угоду</Btn>
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1100px] text-[13px]">
              <thead className="bg-bg">
                <tr className="text-left [&>th]:h-7 [&>th]:border-b [&>th]:border-line [&>th]:px-2 [&>th]:text-[11px] [&>th]:font-medium [&>th]:uppercase [&>th]:tracking-wide [&>th]:text-muted">
                  <th className="pl-3">Дата</th>
                  <th>Платформа</th>
                  <th>Напрям</th>
                  <th className="text-right">USDT</th>
                  <th className="text-right">Ціна ₴</th>
                  <th className="text-right">Сума ₴</th>
                  <th>Картка</th>
                  <th className="text-right">Ком. банку</th>
                  <th className="text-right">Ком. біржі</th>
                  <th className="text-right">Реальна ціна</th>
                  <th>Нотатка</th>
                  <th className="w-16" />
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => {
                  const sell = d.direction === 'sell';
                  return (
                    <tr key={d.id} className={cx('group border-b border-line align-top [&>td]:px-2 [&>td]:py-2', sell ? 'hover:bg-neg-soft/30' : 'hover:bg-pos-soft/30')}>
                      <td className="pl-3 whitespace-nowrap">
                        <div className="font-medium num">{time(d.ts)}</div>
                        <div className="text-[11px] text-muted">{dayLabel(d.ts)}</div>
                      </td>
                      <td><Badge tone="info">{d.platform}</Badge></td>
                      <td>
                        <Badge tone={sell ? 'neg' : 'pos'}>
                          {sell ? <ArrowUpRight size={12} /> : <ArrowDownLeft size={12} />} {sell ? 'ПРОДАЖ' : 'КУПІВЛЯ'}
                        </Badge>
                      </td>
                      <td className={cx('text-right font-medium num', sell ? 'text-neg' : 'text-pos')}>{num(d.qty)}</td>
                      <td className="text-right num">{num(d.price)}</td>
                      <td className="text-right font-medium num">{num(d.uah)}</td>
                      <td>
                        {d.settlement === 'transit' ? (
                          <Badge>Транзит</Badge>
                        ) : (
                          <div className="space-y-0.5">
                            {d.allocations.map((a, i) => {
                              const c = cardById(a.cardId);
                              return (
                                <div key={i} className="flex items-center gap-1.5 whitespace-nowrap text-[12px]">
                                  <BankDot color={c ? bankColor(c.bank) : '#94a3b8'} className="h-2 w-2" />
                                  <span>{c ? cardShort(c) : 'Видалена картка'}</span>
                                  {d.allocations.length > 1 && <span className="text-muted num">{num(a.amount, 0)}</span>}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </td>
                      <td className="text-right num text-muted">{d.bankFees ? num(d.bankFees) : '—'}</td>
                      <td className="text-right num text-muted">{d.exFee ? num(d.exFee) : '—'}</td>
                      <td className="text-right font-medium num">{num(d.realPrice)}</td>
                      <td className="max-w-[200px]">
                        <div className="truncate text-[12px]" title={d.counterparty}>{d.counterparty}</div>
                        <div className="truncate text-[11px] text-muted" title={d.memo}>{d.memo}</div>
                      </td>
                      <td className="whitespace-nowrap text-right">
                        <span className="opacity-0 group-hover:opacity-100">
                          <IconBtn title="Редагувати" onClick={() => openDeal(d.id)}><Pencil size={13} /></IconBtn>
                          <IconBtn title="Анулювати" onClick={() => setToDelete(d)} className="hover:!text-neg"><Trash2 size={13} /></IconBtn>
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot>
                <tr className="bg-info-soft/50 text-[12px] font-medium [&>td]:px-2 [&>td]:py-2">
                  <td className="pl-3 label" colSpan={2}>Разом ({total})</td>
                  <td className="text-muted">{tot.sell} прод. / {total - tot.sell} куп.</td>
                  <td className="text-right num">{num(tot.usdt)}</td>
                  <td />
                  <td className="text-right num">{uah(tot.uah)}</td>
                  <td />
                  <td className="text-right num">{num(tot.fee)}</td>
                  <td colSpan={4} />
                </tr>
              </tfoot>
            </table>
          </div>
        )}
        {pages > 1 && (
          <div className="flex items-center justify-end gap-1 border-t border-line px-3 py-2">
            <Btn size="sm" disabled={cur === 0} onClick={() => setPage(cur - 1)}>Назад</Btn>
            <span className="px-2 text-[12px] text-muted num">{cur + 1} / {pages}</span>
            <Btn size="sm" disabled={cur >= pages - 1 || dealsQuery.isFetchingNextPage} onClick={() => void goPage(cur + 1)}>Далі</Btn>
          </div>
        )}
      </div>

      <Modal
        open={!!toDelete}
        onClose={() => setToDelete(null)}
        title="Анулювати угоду?"
        footer={
          <>
            <Btn onClick={() => setToDelete(null)}>Скасувати</Btn>
            <Btn
              variant="danger"
              onClick={() => {
                const d = toDelete!;
                setToDelete(null);
                voidDeal.mutate(
                  { id: d.id, version: d.version },
                  {
                    onSuccess: (voided) =>
                      toast('Угоду анульовано', () => restore.mutate({ id: voided.id, version: voided.version })),
                    onError: () => toast('Не вдалося анулювати угоду'),
                  },
                );
              }}
            >
              Анулювати
            </Btn>
          </>
        }
      >
        {toDelete && (
          <div className="text-[13px]">
            {toDelete.direction === 'sell' ? 'Продаж' : 'Купівля'} {num(toDelete.usdtNet)} USDT на {uah(toDelete.uah)} від {new Date(toDelete.ts).toLocaleString('uk-UA')}. Угода зникне з журналу, ліміти й статистику буде перераховано. Дію можна скасувати.
          </div>
        )}
      </Modal>
    </div>
  );
}

function Earn({ label, value, d, unit }: { label: string; value: number | null; d: number; unit: string }) {
  return (
    <div>
      <div className="text-[10px] font-medium uppercase text-muted">{label}</div>
      <div className={cx('text-[18px] font-semibold leading-6 num', value === null ? 'text-faint' : value >= 0 ? 'text-pos' : 'text-neg')}>
        {value === null ? '—' : `${signed(value, d)} ${unit}`}
      </div>
    </div>
  );
}

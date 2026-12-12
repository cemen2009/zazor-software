import { useEffect, useRef, useState } from 'react';
import { Download, Upload, Plus, X } from 'lucide-react';
import { useUi } from '../lib/store';
import { inputNum, num, parseNum } from '../lib/format';
import { Btn, Field, Modal, NumInput, Panel, Segmented, TextInput } from '../components/ui';
import { ApiError, type Schemas } from '../api/client';
import { dec, type SettingsVM } from '../api/convert';
import { exportData, importLegacy, invalidateDomain, useBalances, useSetExchangeBalance, useSettings, useStats, useUpdateSettings } from '../api/hooks';
import { useQueryClient } from '@tanstack/react-query';

type TurnoverMode = SettingsVM['turnoverMode'];
type Report = Schemas['ImportReport'];

/** Key of the pre-backend localStorage store. Read only to offer a one-time migration. */
const LEGACY_STORAGE_KEY = 'zazor-data-v1';

function legacyBrowserData(): string | null {
  try {
    const raw = localStorage.getItem(LEGACY_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { state?: { cards?: unknown[]; deals?: unknown[] } };
    if (!parsed.state || (!parsed.state.cards?.length && !parsed.state.deals?.length)) return null;
    return raw;
  } catch {
    return null;
  }
}

const SKIP_ENTITY: Record<string, string> = { card: 'картка', deal: 'угода', expense: 'витрата', plan: 'план', warmNote: 'нотатка', balanceCheckpoint: 'баланс' };

export function SettingsPage() {
  const settingsQuery = useSettings();
  const settings = settingsQuery.data;
  if (!settings) return <div className="text-[13px] text-muted">Завантаження…</div>;
  return <SettingsForm settings={settings} />;
}

function SettingsForm({ settings }: { settings: SettingsVM }) {
  const qc = useQueryClient();
  const update = useUpdateSettings();
  const updateSettings = (patch: Partial<SettingsVM>) => update.mutate({ ...settings, ...patch });
  const setExchange = useSetExchangeBalance();
  const balances = useBalances().data;
  const counts = useStats('all').data?.current.count ?? 0;
  const toast = useUi((s) => s.toast);
  const fileRef = useRef<HTMLInputElement>(null);
  const [pending, setPending] = useState<{ text: string; report: Report } | null>(null);
  const [busy, setBusy] = useState(false);
  const [legacy, setLegacy] = useState(legacyBrowserData);
  const [newPlatform, setNewPlatform] = useState('');
  const [rate, setRate] = useState(inputNum(settings.usdtRate));
  const [start, setStart] = useState(inputNum(settings.startCapital, 0));
  const [maker, setMaker] = useState(inputNum(settings.makerPct, 4));
  const [taker, setTaker] = useState(inputNum(settings.takerUsdt, 4));
  const [exDraft, setExDraft] = useState<Record<string, string>>({});

  // Підтягнути значення, якщо дані замінили (імпорт).
  useEffect(() => setRate(inputNum(settings.usdtRate)), [settings.usdtRate]);
  useEffect(() => setStart(inputNum(settings.startCapital, 0)), [settings.startCapital]);
  useEffect(() => setMaker(inputNum(settings.makerPct, 4)), [settings.makerPct]);
  useEffect(() => setTaker(inputNum(settings.takerUsdt, 4)), [settings.takerUsdt]);

  const exchangeBy = new Map((balances?.exchanges ?? []).map((e) => [e.platform, e.usdt]));
  const platforms = Array.from(new Set([...settings.platforms, ...exchangeBy.keys()]));

  const doExport = async () => {
    try {
      const data = await exportData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `zazor-backup-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch {
      toast('Не вдалося зробити експорт');
    }
  };

  /** Dry run first: the server validates everything and reports what would be imported. */
  const prepare = async (text: string) => {
    setBusy(true);
    try {
      const report = await importLegacy(text, { dryRun: true, replace: true });
      setPending({ text, report });
    } catch (err) {
      toast(err instanceof ApiError && err.status === 413 ? 'Файл завеликий (максимум 5 МБ)' : 'Це не схоже на резервну копію ZAZOR');
    } finally {
      setBusy(false);
    }
  };

  const onFile = async (f: File | undefined) => {
    if (fileRef.current) fileRef.current.value = '';
    if (f) await prepare(await f.text());
  };

  const confirmImport = async () => {
    if (!pending) return;
    setBusy(true);
    try {
      await importLegacy(pending.text, { dryRun: false, replace: pending.report.replaced });
      invalidateDomain(qc);
      void qc.invalidateQueries({ queryKey: ['settings'] });
      toast('Дані імпортовано');
      setPending(null);
    } catch {
      toast('Імпорт не вдався, дані не змінено');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-3">
      <h1 className="text-[20px] font-semibold tracking-tight">Налаштування</h1>

      {legacy && (
        <div className="rounded-lg border border-info-line bg-info-soft/40 p-3 text-[13px]">
          <div className="font-medium">У цьому браузері знайдено дані старої версії ZAZOR</div>
          <div className="mt-1 text-[12px] text-muted">Їх можна перенести у ваш акаунт. Повні номери карток не переносяться — лише останні 4 символи.</div>
          <div className="mt-2 flex gap-2">
            <Btn variant="primary" disabled={busy} onClick={() => void prepare(legacy)}>Перенести в акаунт</Btn>
            <Btn
              onClick={() => {
                localStorage.removeItem(LEGACY_STORAGE_KEY);
                setLegacy(null);
              }}
            >
              Прибрати з браузера
            </Btn>
          </div>
        </div>
      )}

      <Panel title="Курс і капітал">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Курс USDT (₴)" hint="Для перерахунку USDT на біржах у гривню в капіталі">
            <NumInput value={rate} onChange={setRate} onBlur={() => updateSettings({ usdtRate: parseNum(rate) || settings.usdtRate })} suffix="₴" />
          </Field>
          <Field label="Стартовий капітал (₴)" hint="З ним порівнюється приріст на дашборді">
            <NumInput value={start} onChange={setStart} onBlur={() => updateSettings({ startCapital: parseNum(start) })} suffix="₴" />
          </Field>
        </div>
      </Panel>

      <Panel title="Біржі та баланси USDT">
        <div className="space-y-2">
          {platforms.map((p) => {
            const cur = exchangeBy.get(p) ?? 0;
            const draft = exDraft[p];
            return (
              <div key={p} className="flex flex-wrap items-center gap-2">
                <span className="w-24 font-medium">{p}</span>
                <span className="w-40 text-[12px] text-muted num">зараз {num(cur)} USDT</span>
                <NumInput
                  className="w-40"
                  value={draft ?? ''}
                  placeholder="новий баланс"
                  onChange={(v) => setExDraft({ ...exDraft, [p]: v })}
                  suffix="USDT"
                />
                <Btn
                  size="md"
                  disabled={draft === undefined || draft === ''}
                  onClick={() => {
                    setExchange.mutate(
                      { platform: p, usdt: dec(parseNum(draft)) },
                      { onSuccess: () => toast(`Баланс ${p} оновлено`), onError: () => toast('Не вдалося оновити баланс') },
                    );
                    setExDraft({ ...exDraft, [p]: '' });
                  }}
                >
                  Звірити
                </Btn>
                {settings.platforms.includes(p) && settings.platforms.length > 1 && (
                  <button
                    className="ml-auto cursor-pointer text-muted hover:text-neg"
                    title="Прибрати зі списку платформ"
                    onClick={() => updateSettings({ platforms: settings.platforms.filter((x) => x !== p) })}
                  >
                    <X size={14} />
                  </button>
                )}
              </div>
            );
          })}
          <div className="flex gap-2 pt-1">
            <TextInput className="w-48" placeholder="Нова платформа" value={newPlatform} onChange={(e) => setNewPlatform(e.target.value)} />
            <Btn
              disabled={!newPlatform.trim() || settings.platforms.includes(newPlatform.trim())}
              onClick={() => {
                updateSettings({ platforms: [...settings.platforms, newPlatform.trim()] });
                setNewPlatform('');
              }}
            >
              <Plus size={14} /> Додати
            </Btn>
          </div>
          <div className="text-[11px] text-faint">
            Вкажіть реальний баланс на біржі, і далі він змінюватиметься автоматично з кожною угодою: продаж зменшує, купівля збільшує.
          </div>
        </div>
      </Panel>

      <Panel title="Комісії біржі за замовчуванням">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Мейкер (%)">
            <NumInput value={maker} onChange={setMaker} onBlur={() => updateSettings({ makerPct: parseNum(maker) })} suffix="%" />
          </Field>
          <Field label="Тейкер (USDT за ордер)">
            <NumInput value={taker} onChange={setTaker} onBlur={() => updateSettings({ takerUsdt: parseNum(taker) })} suffix="USDT" />
          </Field>
        </div>
        <div className="mt-2 text-[11px] text-faint">Збережені угоди не змінюються: комісія фіксується в момент запису.</div>
      </Panel>

      <Panel title="Ліміти карток">
        <Field label="Що рахувати в оборот (суму) картки">
          <Segmented<TurnoverMode>
            value={settings.turnoverMode}
            onChange={(v) => updateSettings({ turnoverMode: v })}
            options={[
              { value: 'out', label: 'Списання з картки (купівля)' },
              { value: 'in', label: 'Надходження (продаж)' },
              { value: 'both', label: 'Обидва' },
            ]}
          />
        </Field>
        <div className="mt-2 text-[11px] text-faint">
          Від цього залежать «лишилось», попередження в угодах і факт у планувальнику. Кількість операцій рахується завжди разом: надходження + списання. Для рахунків ФОП оборот завжди рахується на вхід (надходження), і ліміти в кожного ФОП свої.
        </div>
      </Panel>

      <Panel title="Дані">
        <div className="text-[12px] text-muted">
          Дані зберігаються на сервері у вашому акаунті ({counts} угод). Експорт — повна копія у файлі JSON; імпорт приймає і цей файл, і резервну копію старої версії.
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Btn variant="primary" onClick={() => void doExport()}><Download size={14} /> Експорт (JSON)</Btn>
          <Btn disabled={busy} onClick={() => fileRef.current?.click()}><Upload size={14} /> Імпорт з файлу</Btn>
          <input ref={fileRef} type="file" accept="application/json,.json" className="hidden" onChange={(e) => void onFile(e.target.files?.[0])} />
        </div>
      </Panel>

      <Modal
        open={!!pending}
        onClose={() => setPending(null)}
        title="Імпортувати дані?"
        footer={
          <>
            <Btn onClick={() => setPending(null)}>Скасувати</Btn>
            <Btn variant={pending?.report.replaced ? 'danger' : 'primary'} disabled={busy} onClick={() => void confirmImport()}>
              {pending?.report.replaced ? 'Замінити мої дані' : 'Імпортувати'}
            </Btn>
          </>
        }
      >
        {pending && (
          <div className="space-y-2 text-[13px]">
            <div className="num">
              Буде імпортовано: {pending.report.cards} карток, {pending.report.deals} угод, {pending.report.expenses} витрат, {pending.report.plans} клітинок плану.
            </div>
            {pending.report.skipped.length > 0 && (
              <div className="rounded border border-warn-line bg-warn-soft px-2 py-1.5 text-[12px] text-warn">
                Пропущено {pending.report.skipped.length}:
                <ul className="mt-1 max-h-32 list-disc overflow-auto pl-4">
                  {pending.report.skipped.slice(0, 50).map((s, i) => (
                    <li key={i}>
                      {SKIP_ENTITY[s.entity] ?? s.entity} {s.id}: {s.reason}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {pending.report.replaced && (
              <div className="text-[12px] text-neg">Поточні картки, угоди, витрати й план буде замінено. Спершу зробіть експорт, якщо дані потрібні.</div>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}


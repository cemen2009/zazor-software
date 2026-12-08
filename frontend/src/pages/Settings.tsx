import { useEffect, useRef, useState } from 'react';
import { Download, Upload, Trash2, Plus, X } from 'lucide-react';
import { exportData, useData, useUi } from '../lib/store';
import { exchangeBalance } from '../lib/calc';
import { buildDemo } from '../lib/demo';
import { inputNum, num, parseNum } from '../lib/format';
import type { DataState, TurnoverMode } from '../lib/types';
import { Btn, Field, Modal, NumInput, Panel, Segmented, TextInput } from '../components/ui';

export function SettingsPage() {
  const { settings, deals, cards, updateSettings, setExchangeBalance, replaceAll } = useData();
  const toast = useUi((s) => s.toast);
  const fileRef = useRef<HTMLInputElement>(null);
  const [confirm, setConfirm] = useState<null | 'reset' | 'demo' | { import: DataState }>(null);
  const [newPlatform, setNewPlatform] = useState('');
  const [rate, setRate] = useState(inputNum(settings.usdtRate));
  const [start, setStart] = useState(inputNum(settings.startCapital, 0));
  const [maker, setMaker] = useState(inputNum(settings.makerPct, 4));
  const [taker, setTaker] = useState(inputNum(settings.takerUsdt, 4));
  const [exDraft, setExDraft] = useState<Record<string, string>>({});

  // Підтягнути значення, якщо дані замінили (демо, імпорт, очищення).
  useEffect(() => setRate(inputNum(settings.usdtRate)), [settings.usdtRate]);
  useEffect(() => setStart(inputNum(settings.startCapital, 0)), [settings.startCapital]);
  useEffect(() => setMaker(inputNum(settings.makerPct, 4)), [settings.makerPct]);
  useEffect(() => setTaker(inputNum(settings.takerUsdt, 4)), [settings.takerUsdt]);

  const platforms = Array.from(new Set([...settings.platforms, ...Object.keys(settings.exchangeBalances)]));

  const doExport = () => {
    const blob = new Blob([JSON.stringify(exportData(), null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `zazor-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const onFile = async (f: File | undefined) => {
    if (!f) return;
    try {
      const data = JSON.parse(await f.text()) as DataState;
      if (!Array.isArray(data.cards) || !Array.isArray(data.deals)) throw new Error('bad');
      setConfirm({ import: data });
    } catch {
      toast('Це не схоже на резервну копію ZAZOR');
    }
    if (fileRef.current) fileRef.current.value = '';
  };

  return (
    <div className="mx-auto max-w-3xl space-y-3">
      <h1 className="text-[20px] font-semibold tracking-tight">Налаштування</h1>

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
            const cur = exchangeBalance(p, settings, deals);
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
                    setExchangeBalance(p, parseNum(draft));
                    setExDraft({ ...exDraft, [p]: '' });
                    toast(`Баланс ${p} оновлено`);
                  }}
                >
                  Звірити
                </Btn>
                {settings.platforms.includes(p) && (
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
          Усе зберігається тільки в цьому браузері на цьому комп'ютері ({cards.length} карток, {deals.length} угод). Робіть резервну копію регулярно: якщо очистити дані браузера, записи зникнуть.
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Btn variant="primary" onClick={doExport}><Download size={14} /> Експорт (JSON)</Btn>
          <Btn onClick={() => fileRef.current?.click()}><Upload size={14} /> Імпорт з файлу</Btn>
          <input ref={fileRef} type="file" accept="application/json,.json" className="hidden" onChange={(e) => onFile(e.target.files?.[0])} />
          <Btn onClick={() => setConfirm('demo')}>Завантажити демо-дані</Btn>
          <Btn variant="danger" className="ml-auto" onClick={() => setConfirm('reset')}><Trash2 size={14} /> Очистити все</Btn>
        </div>
      </Panel>

      <Modal
        open={!!confirm}
        onClose={() => setConfirm(null)}
        title={confirm === 'reset' ? 'Видалити всі дані?' : confirm === 'demo' ? 'Замінити дані демо-набором?' : 'Відновити з резервної копії?'}
        footer={
          <>
            <Btn onClick={() => setConfirm(null)}>Скасувати</Btn>
            <Btn
              variant={confirm === 'reset' ? 'danger' : 'primary'}
              onClick={() => {
                if (confirm === 'reset') replaceAll({ cards: [], deals: [], expenses: [], plans: {}, warmNotes: {}, settings: { ...settings, exchangeBalances: {}, startCapital: 0 } });
                else if (confirm === 'demo') replaceAll(buildDemo());
                else if (confirm && typeof confirm === 'object') replaceAll(confirm.import);
                setConfirm(null);
                toast('Готово');
              }}
            >
              {confirm === 'reset' ? 'Видалити все' : 'Замінити'}
            </Btn>
          </>
        }
      >
        <div className="text-[13px]">
          Поточні картки, угоди, витрати й план буде замінено. Це не можна скасувати, тому спершу зробіть експорт, якщо дані потрібні.
        </div>
      </Modal>
    </div>
  );
}

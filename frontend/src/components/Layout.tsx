import type { ReactNode } from 'react';
import { CalendarDays, CreditCard, Flame, LayoutDashboard, LineChart, ListOrdered, LogOut, Moon, Plus, Settings, ShieldCheck, Sun } from 'lucide-react';
import { useUi } from '../lib/store';
import { num, uah } from '../lib/format';
import { useAuth, useIsAdmin } from '../api/auth';
import { useBalances, useCards, useSettings, useStats, useUpdateSettings } from '../api/hooks';
import { cx } from './ui';

export type Page = 'dashboard' | 'deals' | 'cards' | 'planner' | 'warmup' | 'settings' | 'admin';

const NAV: { id: Page | 'analytics'; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'dashboard', label: 'Дашборд', icon: LayoutDashboard },
  { id: 'deals', label: 'Угоди', icon: ListOrdered },
  { id: 'cards', label: 'Картки', icon: CreditCard },
  { id: 'planner', label: 'Планувальник', icon: CalendarDays },
  { id: 'warmup', label: 'Прогрів', icon: Flame },
  { id: 'analytics', label: 'Аналітика', icon: LineChart },
  { id: 'settings', label: 'Налаштування', icon: Settings },
];
const ADMIN_NAV = { id: 'admin' as const, label: 'Адмін', icon: ShieldCheck };

export const PAGE_TITLES: Record<Page, string> = {
  dashboard: 'Дашборд',
  deals: 'Журнал угод',
  cards: 'Банківські картки',
  planner: 'Планувальник',
  warmup: 'Прогрів банків',
  settings: 'Налаштування',
  admin: 'Адміністрування',
};

export function Layout({ page, go, children }: { page: Page; go: (p: Page) => void; children: ReactNode }) {
  const openDeal = useUi((s) => s.openDeal);
  const { me, logout } = useAuth();
  const isAdmin = useIsAdmin();
  const settings = useSettings().data;
  const updateSettings = useUpdateSettings();
  const capTotal = useBalances().data?.total ?? 0;
  const dealCount = useStats('all').data?.current.count ?? 0;
  const todayCount = useStats('today').data?.current.count ?? 0;
  const liveCards = (useCards().data ?? []).filter((c) => c.status !== 'archived').length;
  const usdtRate = settings?.usdtRate ?? 0;
  const nav = isAdmin ? [...NAV, ADMIN_NAV] : NAV;

  return (
    <div className="flex h-full">
      <aside className="flex w-[208px] shrink-0 flex-col border-r border-line bg-surface">
        <div className="flex items-center gap-2 border-b border-line px-3 py-3">
          <div className="flex h-8 w-8 items-center justify-center rounded bg-primary text-[12px] font-bold text-on-primary">Z</div>
          <div className="min-w-0 flex-1">
            <div className="text-[13px] font-bold leading-4 tracking-wide">ZAZOR</div>
            <div className="text-[9px] font-medium uppercase tracking-wider text-muted">Арбітражний термінал</div>
          </div>
          <span className="rounded border border-line px-1 text-[10px] text-muted">UAH/USDT</span>
        </div>

        <nav className="flex flex-col gap-0.5 p-2">
          <div className="label px-2 pb-1 pt-1">Термінал</div>
          {nav.map((n) => {
            const Icon = n.icon;
            const disabled = n.id === 'analytics';
            const active = n.id === page;
            const badge =
              n.id === 'deals' ? String(dealCount) : n.id === 'cards' ? `${liveCards}` : n.id === 'analytics' ? 'скоро' : null;
            return (
              <button
                key={n.id}
                disabled={disabled}
                onClick={() => !disabled && go(n.id as Page)}
                className={cx(
                  'flex h-8 items-center gap-2 rounded px-2 text-[13px] font-medium',
                  active ? 'bg-primary text-on-primary' : 'text-ink hover:bg-subtle',
                  disabled ? 'cursor-default opacity-50' : 'cursor-pointer',
                )}
              >
                <Icon size={15} />
                <span className="flex-1 text-left">{n.label}</span>
                {badge && (
                  <span className={cx('rounded px-1.5 text-[10px]', active ? 'bg-white/20' : 'bg-subtle text-muted border border-line')}>{badge}</span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="mt-auto space-y-2 p-3">
          <button onClick={() => go('dashboard')} className="w-full cursor-pointer rounded-lg border border-line bg-bg p-2.5 text-left">
            <div className="label">Робочий капітал</div>
            <div className="mt-0.5 text-[15px] font-semibold num">{uah(capTotal)}</div>
            <div className="text-[11px] text-muted num">≈ {num(usdtRate ? capTotal / usdtRate : 0)} USDT</div>
          </button>
          <div className="flex rounded border border-line bg-subtle p-0.5">
            {(['light', 'dark'] as const).map((t) => (
              <button
                key={t}
                onClick={() => settings && updateSettings.mutate({ ...settings, theme: t })}
                className={cx(
                  'flex h-6 flex-1 cursor-pointer items-center justify-center gap-1 rounded-[3px] text-[12px]',
                  settings?.theme === t ? 'bg-surface border border-line text-ink' : 'text-muted',
                )}
              >
                {t === 'light' ? <Sun size={12} /> : <Moon size={12} />}
                {t === 'light' ? 'Світла' : 'Темна'}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-1.5 text-[11px] text-muted">
            <span className="h-1.5 w-1.5 rounded-full bg-pos" /> Одна угода = один ордер
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line bg-surface px-4">
          <div className="text-[13px] text-muted">
            ZAZOR <span className="mx-1">/</span>
            <span className="font-medium text-ink">{PAGE_TITLES[page]}</span>
          </div>
          <span className="rounded border border-line bg-subtle px-2 py-0.5 text-[12px] num">
            USDT: <b>{num(usdtRate)} ₴</b>
          </span>
          <div className="ml-auto flex items-center gap-3">
            <span className="hidden max-w-[220px] truncate text-[12px] text-muted md:inline" title={me?.email}>
              {me?.displayName || me?.email}
            </span>
            <button
              onClick={() => void logout()}
              title="Вийти"
              className="inline-flex h-8 cursor-pointer items-center gap-1 rounded border border-line px-2 text-[12px] text-muted hover:text-ink"
            >
              <LogOut size={13} /> Вийти
            </button>
            <span className="text-[12px] text-muted">Сьогодні: {todayCount} ордерів</span>
            <button
              onClick={() => openDeal()}
              className="inline-flex h-8 cursor-pointer items-center gap-1 rounded bg-primary px-3 text-[13px] font-medium text-on-primary hover:bg-primary-hover"
            >
              <Plus size={14} /> Додати угоду
            </button>
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-auto p-4">{children}</main>
      </div>
    </div>
  );
}

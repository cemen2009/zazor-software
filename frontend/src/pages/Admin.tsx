import { useState } from 'react';
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { api, unwrap } from '../api/client';
import { useAuth } from '../api/auth';
import { num } from '../lib/format';
import { useUi } from '../lib/store';
import { Badge, Bar, Btn, Empty, Kpi, Panel, Select, cx } from '../components/ui';

const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString('uk-UA') : '—');
const mb = (bytes: number) => `${num(bytes / 1024 / 1024, 1)} МБ`;

const ACTIONS = [
  '',
  'auth.login',
  'auth.register',
  'auth.refresh_reuse_detected',
  'deal.',
  'card.',
  'import.legacy',
  'admin.',
  'superadmin.password_rotated',
];

/** Адмін-панель: лише агреговані дані, без доступу до угод інших користувачів. */
export function Admin() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const [actor, setActor] = useState('');
  const [action, setAction] = useState('');

  const metrics = useQuery({ queryKey: ['admin', 'metrics'], queryFn: () => unwrap(api.GET('/api/v1/admin/metrics')) });
  const users = useQuery({ queryKey: ['admin', 'users'], queryFn: () => unwrap(api.GET('/api/v1/admin/users')) });
  const audit = useInfiniteQuery({
    queryKey: ['admin', 'audit', actor, action],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/v1/admin/audit', {
          params: { query: { limit: 50, cursor: pageParam, ...(actor ? { actor } : {}), ...(action ? { action } : {}) } },
        }),
      ),
    getNextPageParam: (last) => last.nextCursor ?? undefined,
  });
  const setActive = useMutation({
    mutationFn: ({ id, isActive }: { id: string; isActive: boolean }) =>
      unwrap(api.PATCH('/api/v1/admin/users/{user_id}', { params: { path: { user_id: id } }, body: { isActive } })),
    onSuccess: (u) => {
      toast(u.isActive ? 'Користувача активовано' : 'Користувача деактивовано, сесії завершено');
      void qc.invalidateQueries({ queryKey: ['admin'] });
    },
    onError: () => toast('Не вдалося змінити статус'),
  });

  const m = metrics.data;
  const dbPct = m ? (m.dbSizeBytes / m.dbLimitBytes) * 100 : 0;
  const auditRows = audit.data?.pages.flatMap((p) => p.items) ?? [];
  const maxSignups = Math.max(1, ...(m?.signupsPerDay ?? []).map((d) => d.count));
  const maxDeals = Math.max(1, ...(m?.dealsPerDay ?? []).map((d) => d.count));

  return (
    <div className="mx-auto max-w-[1400px] space-y-3">
      <div className="flex items-center gap-2">
        <h1 className="text-[20px] font-semibold tracking-tight">Адміністрування</h1>
        <Btn size="sm" variant="ghost" className="ml-auto" onClick={() => void qc.invalidateQueries({ queryKey: ['admin'] })}>
          <RefreshCw size={12} /> Оновити
        </Btn>
      </div>

      {metrics.isError ? (
        <ErrorBox />
      ) : (
        <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          <Kpi label="Користувачі" value={m ? m.users : '…'} sub={m ? `${m.activeUsers} активних` : undefined} />
          <Kpi label="Угоди" value={m ? m.deals : '…'} sub={m ? `${m.cards} карток · ${m.expenses} витрат` : undefined} />
          <div className="rounded-lg border border-line bg-surface px-3 py-2.5">
            <div className="label">Розмір бази</div>
            <div className="mt-1 text-[18px] font-semibold leading-6 num">{m ? mb(m.dbSizeBytes) : '…'}</div>
            <Bar used={m?.dbSizeBytes ?? 0} limit={m?.dbLimitBytes ?? 1} tone={dbPct > 80 ? 'neg' : dbPct > 60 ? 'warn' : 'pos'} className="mt-1" />
            <div className="mt-0.5 text-[11px] text-muted num">{m ? `${num(dbPct, 1)}% від ${mb(m.dbLimitBytes)} (Neon free)` : ''}</div>
          </div>
          <div className="rounded-lg border border-line bg-surface px-3 py-2.5">
            <div className="label">Реєстрації / угоди за 30 днів</div>
            <MiniBars values={(m?.signupsPerDay ?? []).map((d) => d.count)} max={maxSignups} cls="bg-info" />
            <MiniBars values={(m?.dealsPerDay ?? []).map((d) => d.count)} max={maxDeals} cls="bg-pos" />
          </div>
        </div>
      )}

      <Panel title="Користувачі" bodyClass="p-0">
        {users.isLoading ? (
          <Empty title="Завантаження…" />
        ) : users.isError ? (
          <ErrorBox />
        ) : !users.data?.items.length ? (
          <Empty title="Користувачів ще немає" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[800px] text-[13px]">
              <thead className="bg-bg">
                <tr className="text-left [&>th]:h-7 [&>th]:border-b [&>th]:border-line [&>th]:px-2 [&>th]:text-[11px] [&>th]:font-medium [&>th]:uppercase [&>th]:text-muted">
                  <th className="pl-3">Email</th>
                  <th>Ролі</th>
                  <th className="text-right">Картки</th>
                  <th className="text-right">Угоди</th>
                  <th>Зареєстровано</th>
                  <th>Останній вхід</th>
                  <th>Статус</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {users.data.items.map((u) => {
                  const protectedUser = u.id === me?.id || u.roles.includes('superadmin');
                  return (
                    <tr key={u.id} className={cx('border-b border-line [&>td]:px-2 [&>td]:py-1.5', !u.isActive && 'opacity-60')}>
                      <td className="pl-3">
                        <div className="font-medium">{u.email}</div>
                        {u.displayName && <div className="text-[11px] text-muted">{u.displayName}</div>}
                      </td>
                      <td>{u.roles.map((r) => <Badge key={r} tone={r === 'superadmin' ? 'info' : 'none'} className="mr-1">{r}</Badge>)}</td>
                      <td className="text-right num">{u.cards}</td>
                      <td className="text-right num">{u.deals}</td>
                      <td className="text-[12px] text-muted">{when(u.createdAt)}</td>
                      <td className="text-[12px] text-muted">{when(u.lastLoginAt)}</td>
                      <td><Badge tone={u.isActive ? 'pos' : 'neg'}>{u.isActive ? 'Активний' : 'Вимкнено'}</Badge></td>
                      <td className="text-right">
                        {!protectedUser && (
                          <Btn
                            size="sm"
                            variant={u.isActive ? 'danger' : 'secondary'}
                            disabled={setActive.isPending}
                            onClick={() => setActive.mutate({ id: u.id, isActive: !u.isActive })}
                          >
                            {u.isActive ? 'Деактивувати' : 'Активувати'}
                          </Btn>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel
        title="Журнал аудиту"
        bodyClass="p-0"
        right={
          <div className="flex items-center gap-2">
            <Select className="!h-7 !w-auto" value={action} onChange={(e) => setAction(e.target.value)} aria-label="Подія">
              {ACTIONS.map((a) => <option key={a} value={a}>{a || 'Усі події'}</option>)}
            </Select>
            <Select className="!h-7 !w-auto" value={actor} onChange={(e) => setActor(e.target.value)} aria-label="Користувач">
              <option value="">Усі користувачі</option>
              {(users.data?.items ?? []).map((u) => <option key={u.id} value={u.id}>{u.email}</option>)}
            </Select>
          </div>
        }
      >
        {audit.isLoading ? (
          <Empty title="Завантаження…" />
        ) : audit.isError ? (
          <ErrorBox />
        ) : !auditRows.length ? (
          <Empty title="Подій немає" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[800px] text-[12px]">
              <thead className="bg-bg">
                <tr className="text-left [&>th]:h-7 [&>th]:border-b [&>th]:border-line [&>th]:px-2 [&>th]:text-[11px] [&>th]:font-medium [&>th]:uppercase [&>th]:text-muted">
                  <th className="pl-3">Час</th>
                  <th>Подія</th>
                  <th>Хто</th>
                  <th>Обʼєкт</th>
                  <th>IP</th>
                  <th>Деталі</th>
                </tr>
              </thead>
              <tbody>
                {auditRows.map((a) => (
                  <tr key={a.id} className="border-b border-line [&>td]:px-2 [&>td]:py-1">
                    <td className="pl-3 whitespace-nowrap text-muted">{when(a.ts)}</td>
                    <td><Badge tone={a.action.includes('failure') || a.action.includes('reuse') ? 'neg' : 'none'}>{a.action}</Badge></td>
                    <td>{a.actorEmail ?? '—'}</td>
                    <td className="text-muted">{a.targetType ? `${a.targetType} ${a.targetId?.slice(0, 8) ?? ''}` : '—'}</td>
                    <td className="text-muted num">{a.ip ?? '—'}</td>
                    <td className="max-w-[320px] truncate text-muted" title={JSON.stringify(a.meta)}>{Object.keys(a.meta).length ? JSON.stringify(a.meta) : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {audit.hasNextPage && (
              <div className="border-t border-line p-2 text-center">
                <Btn size="sm" disabled={audit.isFetchingNextPage} onClick={() => void audit.fetchNextPage()}>Показати ще</Btn>
              </div>
            )}
          </div>
        )}
      </Panel>
    </div>
  );
}

function MiniBars({ values, max, cls }: { values: number[]; max: number; cls: string }) {
  return (
    <div className="mt-1 flex h-6 items-end gap-px" aria-hidden>
      {values.map((v, i) => (
        <div key={i} className={cx('flex-1 rounded-t-[1px]', v ? cls : 'bg-subtle')} style={{ height: `${Math.max(8, (v / max) * 100)}%` }} title={String(v)} />
      ))}
    </div>
  );
}

function ErrorBox() {
  return <div className="rounded border border-neg-line bg-neg-soft px-3 py-2 text-[12px] text-neg">Не вдалося завантажити дані. Спробуйте «Оновити».</div>;
}

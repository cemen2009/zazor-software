import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Layout, type Page } from './components/Layout';
import { Toasts } from './components/ui';
import { ColdStartBanner } from './components/ColdStartBanner';
import { DealForm } from './pages/DealForm';
import { Dashboard } from './pages/Dashboard';
import { Deals } from './pages/Deals';
import { Cards } from './pages/Cards';
import { Planner } from './pages/Planner';
import { SettingsPage } from './pages/Settings';
import { Warmup } from './pages/Warmup';
import { Admin } from './pages/Admin';
import { AuthPage } from './pages/Auth';
import { useAuth, useIsAdmin } from './api/auth';
import { useSettings } from './api/hooks';
import { bindGrid } from './api/grid';
import { useUi } from './lib/store';

const PAGES: Page[] = ['dashboard', 'deals', 'cards', 'planner', 'warmup', 'settings', 'admin'];
const readHash = (): Page => {
  const h = window.location.hash.replace('#/', '') as Page;
  return PAGES.includes(h) ? h : 'dashboard';
};

export default function App() {
  const { status } = useAuth();
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  useEffect(() => bindGrid(qc, toast), [qc, toast]);

  return (
    <>
      <ColdStartBanner />
      {status === 'loading' ? (
        <div className="flex h-full items-center justify-center text-[13px] text-muted">Завантаження…</div>
      ) : status === 'anonymous' ? (
        <AuthPage />
      ) : (
        <Shell />
      )}
      <Toasts />
    </>
  );
}

function Shell() {
  const [page, setPage] = useState<Page>(readHash);
  const isAdmin = useIsAdmin();
  const theme = useSettings().data?.theme;

  useEffect(() => {
    const h = () => setPage(readHash());
    window.addEventListener('hashchange', h);
    return () => window.removeEventListener('hashchange', h);
  }, []);

  useEffect(() => {
    if (theme) document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  const go = (p: Page) => {
    window.location.hash = `#/${p}`;
  };
  // Non-admins never render the admin route (the server also answers 403).
  const current: Page = page === 'admin' && !isAdmin ? 'dashboard' : page;

  return (
    <>
      <Layout page={current} go={go}>
        {current === 'dashboard' && <Dashboard go={go} />}
        {current === 'deals' && <Deals />}
        {current === 'cards' && <Cards />}
        {current === 'planner' && <Planner go={go} />}
        {current === 'warmup' && <Warmup go={go} />}
        {current === 'settings' && <SettingsPage />}
        {current === 'admin' && <Admin />}
      </Layout>
      <DealForm />
    </>
  );
}

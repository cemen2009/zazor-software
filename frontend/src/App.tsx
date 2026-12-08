import { useEffect, useState } from 'react';
import { Layout, type Page } from './components/Layout';
import { Toasts } from './components/ui';
import { DealForm } from './pages/DealForm';
import { Dashboard } from './pages/Dashboard';
import { Deals } from './pages/Deals';
import { Cards } from './pages/Cards';
import { Planner } from './pages/Planner';
import { SettingsPage } from './pages/Settings';
import { Warmup } from './pages/Warmup';
import { useData } from './lib/store';

const PAGES: Page[] = ['dashboard', 'deals', 'cards', 'planner', 'warmup', 'settings'];
const readHash = (): Page => {
  const h = window.location.hash.replace('#/', '') as Page;
  return PAGES.includes(h) ? h : 'dashboard';
};

export default function App() {
  const [page, setPage] = useState<Page>(readHash);
  const theme = useData((s) => s.settings.theme);

  useEffect(() => {
    const h = () => setPage(readHash());
    window.addEventListener('hashchange', h);
    return () => window.removeEventListener('hashchange', h);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  const go = (p: Page) => {
    window.location.hash = `#/${p}`;
  };

  return (
    <>
      <Layout page={page} go={go}>
        {page === 'dashboard' && <Dashboard go={go} />}
        {page === 'deals' && <Deals />}
        {page === 'cards' && <Cards />}
        {page === 'planner' && <Planner go={go} />}
        {page === 'warmup' && <Warmup go={go} />}
        {page === 'settings' && <SettingsPage />}
      </Layout>
      <DealForm />
      <Toasts />
    </>
  );
}

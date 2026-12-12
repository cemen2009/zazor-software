import { useState, type FormEvent } from 'react';
import { authErrorText, useAuth } from '../api/auth';
import { Btn, Field, Segmented, TextInput } from '../components/ui';

/** Вхід і реєстрація. Токени не зберігаються в браузері: сесія тримається в httpOnly cookie. */
export function AuthPage() {
  const { login, register, expired } = useAuth();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (mode === 'register' && password.length < 10) {
      setError('Пароль: щонайменше 10 символів');
      return;
    }
    setBusy(true);
    try {
      if (mode === 'login') await login(email.trim(), password);
      else await register(email.trim(), password, displayName.trim());
    } catch (err) {
      setError(authErrorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-full items-center justify-center bg-bg p-4">
      <form onSubmit={submit} className="w-full max-w-[360px] space-y-3 rounded-lg border border-line bg-surface p-5" aria-labelledby="auth-title">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded bg-primary text-[12px] font-bold text-on-primary">Z</div>
          <div>
            <div id="auth-title" className="text-[15px] font-bold tracking-wide">ZAZOR</div>
            <div className="text-[11px] text-muted">Арбітражний термінал UAH/USDT</div>
          </div>
        </div>
        {expired && <div className="rounded border border-warn-line bg-warn-soft px-2 py-1.5 text-[12px] text-warn">Сесія завершилась. Увійдіть знову.</div>}
        <Segmented
          className="w-full"
          value={mode}
          onChange={(m) => {
            setMode(m);
            setError(null);
          }}
          options={[
            { value: 'login', label: 'Вхід' },
            { value: 'register', label: 'Реєстрація' },
          ]}
        />
        <Field label="Email">
          <TextInput type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        {mode === 'register' && (
          <Field label="Імʼя (необовʼязково)">
            <TextInput autoComplete="nickname" value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
          </Field>
        )}
        <Field label="Пароль" hint={mode === 'register' ? 'Від 10 символів' : undefined}>
          <TextInput
            type="password"
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        {error && (
          <div role="alert" className="rounded border border-neg-line bg-neg-soft px-2 py-1.5 text-[12px] text-neg">
            {error}
          </div>
        )}
        <Btn type="submit" variant="primary" size="lg" className="w-full" disabled={busy}>
          {busy ? 'Зачекайте…' : mode === 'login' ? 'Увійти' : 'Створити акаунт'}
        </Btn>
      </form>
    </div>
  );
}

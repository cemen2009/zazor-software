import { useEffect, useRef, type ReactNode, type InputHTMLAttributes, type ButtonHTMLAttributes } from 'react';
import { X } from 'lucide-react';
import type { Tone } from '../api/convert';
import { useUi } from '../lib/store';

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ');

// ---------- Кнопки ----------

type BtnVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'soft';
export function Btn({
  variant = 'secondary',
  size = 'md',
  className,
  ...p
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; size?: 'sm' | 'md' | 'lg' }) {
  return (
    <button
      type="button"
      {...p}
      className={cx(
        'inline-flex items-center justify-center gap-1.5 rounded font-medium whitespace-nowrap transition-colors disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer',
        size === 'sm' && 'h-6 px-2 text-[12px]',
        size === 'md' && 'h-8 px-3 text-[13px]',
        size === 'lg' && 'h-9 px-4 text-[13px]',
        variant === 'primary' && 'bg-primary text-on-primary hover:bg-primary-hover',
        variant === 'secondary' && 'bg-surface border border-line text-ink hover:bg-subtle',
        variant === 'ghost' && 'text-muted hover:text-ink hover:bg-subtle',
        variant === 'danger' && 'bg-neg-soft border border-neg-line text-neg hover:brightness-95',
        variant === 'soft' && 'bg-subtle border border-line text-ink hover:bg-line',
        className,
      )}
    />
  );
}

export function IconBtn({ title, className, ...p }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      {...p}
      className={cx(
        'inline-flex h-7 w-7 items-center justify-center rounded text-muted hover:bg-subtle hover:text-ink cursor-pointer disabled:opacity-40',
        className,
      )}
    />
  );
}

// ---------- Поля ----------

export function Field({ label, hint, children, className, right }: { label?: ReactNode; hint?: ReactNode; children: ReactNode; className?: string; right?: ReactNode }) {
  return (
    <label className={cx('flex flex-col gap-1 min-w-0', className)}>
      {(label || right) && (
        <span className="flex items-center justify-between gap-2 text-[12px] font-medium text-muted">
          <span>{label}</span>
          {right}
        </span>
      )}
      {children}
      {hint && <span className="text-[11px] text-faint">{hint}</span>}
    </label>
  );
}

const inputCls =
  'h-[34px] w-full min-w-0 rounded border bg-surface px-2 text-[13px] text-ink outline-none placeholder:text-faint focus:ring-2 focus:ring-info/60 focus:border-info disabled:bg-subtle disabled:text-muted';

export function TextInput({ invalid, className, ...p }: InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean }) {
  return <input {...p} className={cx(inputCls, invalid ? 'border-neg' : 'border-line', className)} />;
}

export function NumInput({
  value,
  onChange,
  suffix,
  invalid,
  className,
  ...p
}: Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'value'> & {
  value: string;
  onChange: (v: string) => void;
  suffix?: string;
  invalid?: boolean;
}) {
  const justFocused = useRef(false);
  return (
    <div className={cx('flex h-[34px] items-stretch rounded border bg-surface focus-within:ring-2 focus-within:ring-info/60 focus-within:border-info', invalid ? 'border-neg' : 'border-line', className)}>
      <input
        {...p}
        inputMode="decimal"
        onFocus={(e) => {
          e.currentTarget.select();
          justFocused.current = true;
          p.onFocus?.(e);
        }}
        onMouseUp={(e) => {
          // Інакше Chrome знімає виділення при відпусканні кнопки миші.
          if (justFocused.current) e.preventDefault();
          justFocused.current = false;
        }}
        value={value}
        onChange={(e) => onChange(e.target.value.replace(/[^\d.,\s-]/g, ''))}
        className="w-full min-w-0 bg-transparent px-2 text-[13px] text-ink outline-none placeholder:text-faint num disabled:text-muted"
      />
      {suffix && <span className="flex items-center border-l border-line bg-subtle px-2 text-[12px] text-muted rounded-r">{suffix}</span>}
    </div>
  );
}

export function Select({ className, children, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select {...p} className={cx(inputCls, 'border-line pr-6 cursor-pointer', className)}>
      {children}
    </select>
  );
}

export function TextArea({ className, ...p }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...p}
      className={cx('w-full rounded border border-line bg-surface px-2 py-1.5 text-[13px] text-ink outline-none placeholder:text-faint focus:ring-2 focus:ring-info/60 focus:border-info', className)}
    />
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  className,
  size = 'md',
}: {
  options: { value: T; label: ReactNode; activeClass?: string }[];
  value: T;
  onChange: (v: T) => void;
  className?: string;
  size?: 'sm' | 'md';
}) {
  return (
    <div className={cx('inline-flex rounded border border-line bg-subtle p-0.5', className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          onClick={() => onChange(o.value)}
          className={cx(
            'flex-1 rounded-[3px] px-2.5 font-medium whitespace-nowrap cursor-pointer transition-colors',
            size === 'sm' ? 'h-6 text-[12px]' : 'h-7 text-[12px]',
            value === o.value ? o.activeClass ?? 'bg-surface text-ink shadow-sm border border-line' : 'text-muted hover:text-ink border border-transparent',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ---------- Відображення ----------

const toneText: Record<Tone, string> = { pos: 'text-pos', warn: 'text-warn', neg: 'text-neg', none: 'text-muted' };
const toneFill: Record<Tone, string> = { pos: 'bg-pos', warn: 'bg-warn', neg: 'bg-neg', none: 'bg-line-strong' };
export const toneTextCls = (t: Tone) => toneText[t];

export function Badge({ tone = 'none', children, className }: { tone?: Tone | 'info' | 'dark'; children: ReactNode; className?: string }) {
  return (
    <span
      className={cx(
        'inline-flex h-5 items-center gap-1 rounded border px-1.5 text-[11px] font-medium whitespace-nowrap',
        tone === 'pos' && 'bg-pos-soft border-pos-line text-pos',
        tone === 'neg' && 'bg-neg-soft border-neg-line text-neg',
        tone === 'warn' && 'bg-warn-soft border-warn-line text-warn',
        tone === 'info' && 'bg-info-soft border-info-line text-info',
        tone === 'dark' && 'bg-primary border-primary text-on-primary',
        tone === 'none' && 'bg-subtle border-line text-muted',
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Bar({ used, limit, tone, className }: { used: number; limit: number; tone: Tone; className?: string }) {
  const p = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
  return (
    <div className={cx('h-1.5 w-full overflow-hidden rounded-sm bg-subtle', className)}>
      <div className={cx('h-full rounded-sm', toneFill[tone])} style={{ width: `${p}%` }} />
    </div>
  );
}

export function Panel({ children, className, title, right, bodyClass }: { children: ReactNode; className?: string; title?: ReactNode; right?: ReactNode; bodyClass?: string }) {
  return (
    <section className={cx('rounded-lg border border-line bg-surface', className)}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
          <div className="label">{title}</div>
          {right}
        </header>
      )}
      <div className={bodyClass ?? 'p-3'}>{children}</div>
    </section>
  );
}

export function Kpi({ label, value, sub, tone, hint, className }: { label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: Tone; hint?: ReactNode; className?: string }) {
  return (
    <div className={cx('rounded-lg border border-line bg-surface px-3 py-2.5 min-w-0', className)}>
      <div className="label truncate">{label}</div>
      {hint && <div className="text-[10px] text-faint">{hint}</div>}
      <div className={cx('mt-1 text-[18px] font-semibold leading-6 num truncate', tone ? toneText[tone] : 'text-ink')}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-muted truncate">{sub}</div>}
    </div>
  );
}

export function BankDot({ color, className }: { color: string; className?: string }) {
  return <span className={cx('inline-block h-2.5 w-2.5 shrink-0 rounded-full', className)} style={{ background: color, boxShadow: '0 0 0 1px var(--c-line-strong)' }} />;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-12 text-center">
      <div className="text-[14px] font-medium">{title}</div>
      {children}
    </div>
  );
}

// ---------- Оверлеї ----------

function useEsc(open: boolean, onClose: () => void) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [open, onClose]);
}

export function SlideOver({
  open,
  onClose,
  header,
  children,
  footer,
  width = 440,
}: {
  open: boolean;
  onClose: () => void;
  header: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  width?: number;
}) {
  useEsc(open, onClose);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <div className="absolute inset-0 bg-[rgba(15,23,42,0.25)]" onClick={onClose} />
      <aside className="relative flex h-full flex-col border-l border-line-strong bg-surface shadow-2xl" style={{ width: `min(${width}px, 100vw)` }}>
        <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">{header}</div>
          <div className="flex items-center gap-2">
            <span className="rounded border border-line px-1.5 text-[11px] text-muted">Ctrl+Enter</span>
            <IconBtn title="Закрити" onClick={onClose}>
              <X size={16} />
            </IconBtn>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto">{children}</div>
        {footer && <div className="border-t border-line bg-surface">{footer}</div>}
      </aside>
    </div>
  );
}

export function Modal({ open, onClose, title, children, footer, width = 420 }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode; width?: number }) {
  useEsc(open, onClose);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-[rgba(15,23,42,0.4)]" onClick={onClose} />
      <div className="relative w-full rounded-lg border border-line-strong bg-surface shadow-2xl" style={{ maxWidth: width }}>
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <div className="text-[14px] font-semibold">{title}</div>
          <IconBtn title="Закрити" onClick={onClose}>
            <X size={16} />
          </IconBtn>
        </div>
        <div className="max-h-[70vh] overflow-y-auto p-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-line px-4 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function Toasts() {
  const toasts = useUi((s) => s.toasts);
  const dismiss = useUi((s) => s.dismiss);
  return (
    <div className="pointer-events-none fixed bottom-4 left-1/2 z-[60] flex -translate-x-1/2 flex-col items-center gap-2">
      {toasts.map((t) => (
        <div key={t.id} className="pointer-events-auto flex items-center gap-3 rounded-md bg-[#0f172a] px-3 py-2 text-[13px] text-white shadow-xl">
          <span>{t.text}</span>
          {t.undo && (
            <button
              className="font-semibold text-[#4ade80] hover:underline cursor-pointer"
              onClick={() => {
                t.undo!();
                dismiss(t.id);
              }}
            >
              Скасувати
            </button>
          )}
          <button className="text-white/60 hover:text-white cursor-pointer" onClick={() => dismiss(t.id)}>
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

export function useHotkeySave(open: boolean, save: () => void) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        save();
      }
    };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [open, save]);
}

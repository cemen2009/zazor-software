import { useMemo, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { BANKS, bankColor, bankSearchText } from '../lib/banks';
import { BankDot, cx } from './ui';

/**
 * Поле вибору банку з пошуком: починаєте писати, і список фільтрується.
 * Можна вписати й банк, якого немає в списку.
 */
export function BankPicker({ value, onChange, invalid }: { value: string; onChange: (v: string) => void; invalid?: boolean }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState<string | null>(null);
  const [hi, setHi] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);

  const q = (query ?? '').trim().toLowerCase();
  const items = useMemo(() => (q ? BANKS.filter((b) => bankSearchText(b.name).includes(q)) : BANKS), [q]);
  const exact = BANKS.some((b) => b.name.toLowerCase() === q);
  const showCustom = q.length > 0 && !exact;
  const total = items.length + (showCustom ? 1 : 0);

  const pick = (name: string) => {
    onChange(name);
    setQuery(null);
    setOpen(false);
  };

  const scrollTo = (i: number) => {
    const el = listRef.current?.children[i] as HTMLElement | undefined;
    el?.scrollIntoView({ block: 'nearest' });
  };

  return (
    <div className="relative">
      <div className={cx('flex h-[34px] items-center gap-2 rounded border bg-surface px-2 focus-within:ring-2 focus-within:ring-info/60 focus-within:border-info', invalid ? 'border-neg' : 'border-line')}>
        <BankDot color={bankColor(query ?? value)} />
        <input
          value={query ?? value}
          placeholder="Почніть писати назву…"
          autoComplete="off"
          spellCheck={false}
          onFocus={(e) => {
            setOpen(true);
            setHi(0);
            e.currentTarget.select();
          }}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
            setHi(0);
          }}
          onBlur={() => {
            // Вписаний вручну банк теж приймаємо.
            if (query !== null && query.trim()) {
              const m = BANKS.find((b) => b.name.toLowerCase() === query.trim().toLowerCase());
              onChange(m ? m.name : query.trim());
            }
            setQuery(null);
            setOpen(false);
          }}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setOpen(true);
              const n = Math.min(total - 1, hi + 1);
              setHi(n);
              scrollTo(n);
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              const n = Math.max(0, hi - 1);
              setHi(n);
              scrollTo(n);
            } else if (e.key === 'Enter' && open) {
              e.preventDefault();
              if (hi < items.length) pick(items[hi].name);
              else if (showCustom) pick(query!.trim());
            } else if (e.key === 'Escape' && open) {
              e.stopPropagation();
              setQuery(null);
              setOpen(false);
            }
          }}
          className="h-full min-w-0 flex-1 bg-transparent text-[13px] text-ink outline-none placeholder:text-faint"
        />
        <ChevronDown size={14} className="shrink-0 text-muted" />
      </div>
      {open && (
        <div ref={listRef} className="absolute left-0 right-0 top-[38px] z-30 max-h-64 overflow-y-auto rounded border border-line-strong bg-surface py-1 shadow-lg">
          {items.map((b, i) => (
            <button
              key={b.name}
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setHi(i)}
              onClick={() => pick(b.name)}
              className={cx('flex w-full cursor-pointer items-center gap-2 px-2 py-1.5 text-left text-[13px]', i === hi ? 'bg-info-soft' : '', b.name === value && 'font-semibold')}
            >
              <BankDot color={b.color} />
              {b.name}
            </button>
          ))}
          {showCustom && (
            <button
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setHi(items.length)}
              onClick={() => pick(query!.trim())}
              className={cx('flex w-full cursor-pointer items-center gap-2 px-2 py-1.5 text-left text-[13px] text-muted', hi === items.length && 'bg-info-soft')}
            >
              <BankDot color={bankColor(query!)} />
              Інший банк: «<span className="text-ink">{query!.trim()}</span>»
            </button>
          )}
          {!total && <div className="px-2 py-1.5 text-[12px] text-faint">Нічого не знайдено</div>}
        </div>
      )}
    </div>
  );
}

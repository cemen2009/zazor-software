import { useCallback, useState } from 'react';

/**
 * Як useState, але значення зберігається в браузері (localStorage):
 * не скидається при переході між сторінками й після перезапуску.
 */
export function useStored<T>(key: string, initial: T): [T, (v: T) => void] {
  const full = `zazor-ui:${key}`;
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(full);
      return raw === null ? initial : (JSON.parse(raw) as T);
    } catch {
      return initial;
    }
  });
  const set = useCallback(
    (v: T) => {
      setValue(v);
      try {
        localStorage.setItem(full, JSON.stringify(v));
      } catch {
        /* немає місця — просто не зберігаємо */
      }
    },
    [full],
  );
  return [value, set];
}

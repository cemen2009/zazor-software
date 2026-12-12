/**
 * Optimistic cell editing for the planner and warmup grids (DESIGN §11, TASKS T4.7).
 *
 * - Edits are written to the Query cache immediately and queued; the queue is flushed to a bulk
 *   endpoint after a short debounce. Flushes are serialized, so rapid edits never interleave.
 * - A failed flush rolls back only the cells it carried (unless they were edited again since)
 *   and reports the error.
 * - Undo/redo is client-side: every user action records {before, after}; undo re-applies
 *   `before` as a new edit through the same queue, so it works across flushes.
 */
import { create } from 'zustand';

export type CellChanges<V> = Map<string, V | null>;

export interface CellEngineOptions<V> {
  read: (key: string) => V | null;
  write: (key: string, value: V | null) => void;
  flush: (changes: CellChanges<V>) => Promise<void>;
  onFlushed?: (changes: CellChanges<V>) => void;
  onError?: (error: unknown) => void;
  delay?: number;
  equals?: (a: V | null, b: V | null) => boolean;
}

const jsonEquals = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export class CellEngine<V> {
  private pending: CellChanges<V> = new Map();
  /** Last server-confirmed value of every key with unconfirmed edits. */
  private base = new Map<string, V | null>();
  private timer: ReturnType<typeof setTimeout> | null = null;
  private chain: Promise<void> = Promise.resolve();
  private inflight = 0;
  private readonly opts: CellEngineOptions<V>;

  constructor(opts: CellEngineOptions<V>) {
    this.opts = opts;
  }

  /** Current (optimistic) value of a cell. */
  current(key: string): V | null {
    return this.opts.read(key);
  }

  get busy() {
    return this.pending.size > 0 || this.inflight > 0;
  }

  /** Apply edits; returns false if nothing changed. `record=false` for undo/redo replays. */
  apply(changes: Record<string, V | null>, record = true): boolean {
    const eq = this.opts.equals ?? jsonEquals;
    const before: Record<string, V | null> = {};
    const after: Record<string, V | null> = {};
    for (const [key, value] of Object.entries(changes)) {
      const current = this.opts.read(key);
      if (eq(current, value)) continue;
      if (!this.base.has(key)) this.base.set(key, current);
      before[key] = current;
      after[key] = value;
      this.pending.set(key, value);
      this.opts.write(key, value);
    }
    if (!Object.keys(after).length) return false;
    if (record) useCellHistory.getState().push({ engine: this as CellEngine<unknown>, before, after });
    this.schedule();
    return true;
  }

  private schedule() {
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.flushNow();
    }, this.opts.delay ?? 400);
  }

  /** Flush queued edits now (also used before navigation and in tests). */
  flushNow(): Promise<void> {
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    this.chain = this.chain.then(() => this.run());
    return this.chain;
  }

  private async run() {
    if (!this.pending.size) return;
    const batch = this.pending;
    this.pending = new Map();
    this.inflight++;
    try {
      await this.opts.flush(batch);
      for (const [key, value] of batch) {
        if (this.pending.has(key)) this.base.set(key, value);
        else this.base.delete(key);
      }
      this.opts.onFlushed?.(batch);
    } catch (error) {
      for (const key of batch.keys()) {
        if (this.pending.has(key)) continue;
        this.opts.write(key, this.base.get(key) ?? null);
        this.base.delete(key);
      }
      this.opts.onError?.(error);
    } finally {
      this.inflight--;
    }
  }
}

interface HistoryEntry {
  engine: CellEngine<unknown>;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
}

const HISTORY_LIMIT = 100;

export const useCellHistory = create<{
  past: HistoryEntry[];
  future: HistoryEntry[];
  push: (entry: HistoryEntry) => void;
  undo: () => boolean;
  redo: () => boolean;
  reset: () => void;
}>()((set, get) => ({
  past: [],
  future: [],
  push: (entry) => set({ past: [...get().past, entry].slice(-HISTORY_LIMIT), future: [] }),
  undo: () => {
    const { past, future } = get();
    const entry = past[past.length - 1];
    if (!entry) return false;
    entry.engine.apply(entry.before, false);
    set({ past: past.slice(0, -1), future: [entry, ...future] });
    return true;
  },
  redo: () => {
    const { past, future } = get();
    const entry = future[0];
    if (!entry) return false;
    entry.engine.apply(entry.after, false);
    set({ past: [...past, entry], future: future.slice(1) });
    return true;
  },
  reset: () => set({ past: [], future: [] }),
}));

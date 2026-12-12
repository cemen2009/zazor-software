import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CellEngine, useCellHistory, type CellChanges } from './cells';

function setup(flushImpl?: (c: CellChanges<number>) => Promise<void>) {
  const server = new Map<string, number>();
  const cache = new Map<string, number>();
  const calls: CellChanges<number>[] = [];
  const errors: unknown[] = [];
  const engine = new CellEngine<number>({
    read: (k) => cache.get(k) ?? null,
    write: (k, v) => (v === null ? cache.delete(k) : cache.set(k, v)),
    flush:
      flushImpl ??
      (async (changes) => {
        calls.push(new Map(changes));
        for (const [k, v] of changes) v === null ? server.delete(k) : server.set(k, v);
      }),
    onError: (e) => errors.push(e),
    delay: 300,
  });
  return { engine, server, cache, calls, errors };
}

describe('CellEngine', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useCellHistory.getState().reset();
  });
  afterEach(() => vi.useRealTimers());

  it('debounces rapid edits into one flush carrying the latest values', async () => {
    const { engine, server, calls } = setup();
    for (let i = 1; i <= 20; i++) engine.apply({ a: i, [`k${i % 3}`]: i });
    expect(calls).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(300);
    expect(calls).toHaveLength(1);
    expect(server.get('a')).toBe(20);
    expect([server.get('k0'), server.get('k1'), server.get('k2')]).toEqual([18, 19, 20]);
  });

  it('never loses edits made while a flush is in flight', async () => {
    let release: () => void = () => {};
    const server = new Map<string, number>();
    const { engine, cache } = setup(async (changes) => {
      await new Promise<void>((r) => (release = r));
      for (const [k, v] of changes) server.set(k, v as number);
    });
    engine.apply({ a: 1 });
    await vi.advanceTimersByTimeAsync(300);
    engine.apply({ a: 2, b: 3 });
    release();
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(300);
    release();
    await engine.flushNow();
    expect(server.get('a')).toBe(2);
    expect(server.get('b')).toBe(3);
    expect(cache.get('a')).toBe(2);
  });

  it('rolls back the cells of a failed flush and reports the error', async () => {
    const { engine, cache, errors } = setup(async () => {
      throw new Error('boom');
    });
    cache.set('a', 5);
    engine.apply({ a: 7, b: 1 });
    expect(cache.get('a')).toBe(7);
    await vi.advanceTimersByTimeAsync(300);
    expect(cache.get('a')).toBe(5);
    expect(cache.has('b')).toBe(false);
    expect(errors).toHaveLength(1);
  });

  it('undo/redo work across flushes', async () => {
    const { engine, server, cache } = setup();
    engine.apply({ a: 1 });
    await vi.advanceTimersByTimeAsync(300);
    engine.apply({ a: 2 });
    await vi.advanceTimersByTimeAsync(300);
    expect(server.get('a')).toBe(2);

    useCellHistory.getState().undo();
    await vi.advanceTimersByTimeAsync(300);
    expect(cache.get('a')).toBe(1);
    expect(server.get('a')).toBe(1);

    useCellHistory.getState().undo();
    await vi.advanceTimersByTimeAsync(300);
    expect(server.has('a')).toBe(false);

    useCellHistory.getState().redo();
    useCellHistory.getState().redo();
    await vi.advanceTimersByTimeAsync(300);
    expect(server.get('a')).toBe(2);
    expect(useCellHistory.getState().future).toHaveLength(0);
  });

  it('ignores no-op edits', () => {
    const { engine } = setup();
    expect(engine.apply({ a: null })).toBe(false);
    expect(useCellHistory.getState().past).toHaveLength(0);
  });
});

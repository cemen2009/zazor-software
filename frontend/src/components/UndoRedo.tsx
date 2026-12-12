import { useEffect } from 'react';
import { Redo2, Undo2 } from 'lucide-react';
import { useUi } from '../lib/store';
import { useCellHistory } from '../api/cells';
import { IconBtn } from './ui';

/**
 * Кнопки «Крок назад / Крок вперед» для плану й прогріву.
 * Гарячі клавіші: Ctrl+Z, Ctrl+Y (або Ctrl+Shift+Z), коли курсор не в полі вводу.
 */
export function UndoRedo() {
  const past = useCellHistory((s) => s.past.length);
  const future = useCellHistory((s) => s.future.length);
  const undo = useCellHistory((s) => s.undo);
  const redo = useCellHistory((s) => s.redo);
  const toast = useUi((s) => s.toast);

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
      const k = e.key.toLowerCase();
      // e.code, щоб працювало й в українській розкладці
      const isZ = k === 'z' || e.code === 'KeyZ';
      const isY = k === 'y' || e.code === 'KeyY';
      if (isZ && !e.shiftKey) {
        e.preventDefault();
        undo();
      } else if (isY || (isZ && e.shiftKey)) {
        e.preventDefault();
        redo();
      }
    };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [undo, redo]);

  return (
    <div className="flex items-center rounded border border-line bg-surface">
      <IconBtn
        title={`Крок назад (Ctrl+Z)${past ? ` · ${past}` : ''}`}
        disabled={!past}
        onClick={() => {
          undo();
          toast('Крок назад');
        }}
        className="h-8 w-8 rounded-none"
      >
        <Undo2 size={15} />
      </IconBtn>
      <div className="h-5 w-px bg-line" />
      <IconBtn
        title={`Крок вперед (Ctrl+Y)${future ? ` · ${future}` : ''}`}
        disabled={!future}
        onClick={() => {
          redo();
          toast('Крок вперед');
        }}
        className="h-8 w-8 rounded-none"
      >
        <Redo2 size={15} />
      </IconBtn>
    </div>
  );
}

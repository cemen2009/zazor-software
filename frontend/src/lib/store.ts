import { create } from 'zustand';

// Domain data lives on the server (TanStack Query, src/api). Zustand keeps UI state only.

interface Toast {
  id: number;
  text: string;
  undo?: () => void;
}

interface UiState {
  dealForm: { open: boolean; editId?: string };
  openDeal: (editId?: string) => void;
  closeDeal: () => void;
  toasts: Toast[];
  toast: (text: string, undo?: () => void) => void;
  dismiss: (id: number) => void;
}

let toastSeq = 1;
export const useUi = create<UiState>()((set, get) => ({
  dealForm: { open: false },
  openDeal: (editId) => set({ dealForm: { open: true, editId } }),
  closeDeal: () => set({ dealForm: { open: false } }),
  toasts: [],
  toast: (text, undo) => {
    const id = toastSeq++;
    set({ toasts: [...get().toasts, { id, text, undo }] });
    setTimeout(() => get().dismiss(id), 6000);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}));

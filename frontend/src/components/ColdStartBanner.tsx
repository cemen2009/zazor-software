import { useNetwork } from '../api/client';

/** Free-tier server sleeps when idle: show a non-blocking hint when requests take > 3 s. */
export function ColdStartBanner() {
  const waking = useNetwork((s) => s.waking);
  if (!waking) return null;
  return (
    <div role="status" className="fixed left-1/2 top-2 z-[60] -translate-x-1/2 rounded-md border border-warn-line bg-warn-soft px-3 py-1.5 text-[12px] text-warn shadow">
      Сервер прокидається, зачекайте до ~30 с…
    </div>
  );
}

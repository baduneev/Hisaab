import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { useIsFetching, useIsMutating } from '@tanstack/react-query';

// Route chunks that are downloading right now. Queries and mutations are counted by React Query.
let pendingChunks = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach(fn => fn());
function subscribe(fn: () => void) { listeners.add(fn); return () => { listeners.delete(fn); }; }

/** Wrap a page import so the top bar shows while its code downloads. */
export function track<T>(load: Promise<T>): Promise<T> {
  pendingChunks += 1; emit();
  return load.finally(() => { pendingChunks -= 1; emit(); });
}

/**
 * A thin bar across the top of the window while pages or data load.
 * It waits 120ms before appearing, so cached pages that open instantly never flash it.
 */
export function TopProgress() {
  const chunks = useSyncExternalStore(subscribe, () => pendingChunks);
  const busy = useIsFetching() + useIsMutating() + chunks > 0;
  const [progress, setProgress] = useState(0);
  const [visible, setVisible] = useState(false);
  const timers = useRef<number[]>([]);

  useEffect(() => {
    const clear = () => { timers.current.forEach(id => { window.clearTimeout(id); window.clearInterval(id); }); timers.current = []; };
    clear();
    if (busy) {
      timers.current.push(window.setTimeout(() => {
        setVisible(true); setProgress(0.12);
        // Trickle toward 90%: quick at first, slower as it nears the end.
        timers.current.push(window.setInterval(() => setProgress(p => p + (0.9 - p) * 0.12), 180));
      }, 120));
    } else if (visible) {
      setProgress(1);
      timers.current.push(window.setTimeout(() => { setVisible(false); setProgress(0); }, 260));
    }
    return clear;
  }, [busy]); // eslint-disable-line react-hooks/exhaustive-deps

  return <div className={`top-progress ${visible ? 'is-visible' : ''}`} role="progressbar" aria-label="Loading" aria-hidden={!visible} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress * 100)}>
    <div className="top-progress-bar" style={{ transform: `scaleX(${progress})` }}/>
  </div>;
}

/** Full-page placeholder shaped like a typical Hisaab page: heading, figures, then a table. */
export function PageSkeleton() {
  return <div className="page-skeleton" role="status" aria-label="Loading page">
    <div className="sk-heading"><span className="sk sk-title"/><span className="sk sk-sub"/></div>
    <div className="sk-metrics">{[0, 1, 2, 3].map(i => <div key={i} className="sk-metric"><span className="sk sk-label"/><span className="sk sk-figure"/></div>)}</div>
    <div className="sk-table">{[0, 1, 2, 3, 4, 5].map(i => <div key={i} className="sk-row"><span className="sk"/><span className="sk"/><span className="sk"/><span className="sk sk-amount"/></div>)}</div>
    <span className="sr-only">Loading page</span>
  </div>;
}

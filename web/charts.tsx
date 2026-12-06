import { useEffect, useId, useRef, useState } from 'react';
import { npr } from './api';

/* Motion follows Design_Inspirations/insp_10: cards rise in sequence, numbers count up,
   lines draw left to right, gauges and donuts sweep. Everything settles at once when the
   person has asked for reduced motion. */
const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

export function useCountUp(target: number, duration = 1100, delay = 0) {
  const [value, setValue] = useState(() => (reduced() ? target : 0));
  const from = useRef(0);
  useEffect(() => {
    if (reduced()) { setValue(target); return; }
    let frame = 0; const start = performance.now() + delay; const origin = from.current;
    const tick = (now: number) => {
      const p = Math.min(Math.max((now - start) / duration, 0), 1);
      const eased = 1 - Math.pow(1 - p, 3);
      setValue(origin + (target - origin) * eased);
      if (p < 1) frame = requestAnimationFrame(tick); else from.current = target;
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration, delay]);
  return value;
}

/* A rupee figure that counts up, with paisa set smaller. */
export function CountMoney({ value, className = '', delay = 0 }: { value: string | number; className?: string; delay?: number }) {
  const n = useCountUp(Number(value), 1100, delay);
  const text = npr(Math.round(n * 100) / 100); const dot = text.lastIndexOf('.');
  return <span className={`money ${className}`} aria-label={npr(value)}><span aria-hidden="true">{dot > 0 ? <>{text.slice(0, dot)}<small>{text.slice(dot)}</small></> : text}</span></span>;
}

export function CountNumber({ value, suffix = '', delay = 0 }: { value: number; suffix?: string; delay?: number }) {
  const n = useCountUp(value, 1100, delay);
  return <>{Math.round(n)}{suffix}</>;
}

const short = (v: number) => Math.abs(v) >= 100000 ? `${(v / 100000).toFixed(v % 100000 ? 1 : 0)}L` : Math.abs(v) >= 1000 ? `${Math.round(v / 100) / 10}k` : String(Math.round(v));

function useNarrow() {
  const q = '(max-width: 640px)';
  const [narrow, setNarrow] = useState(() => typeof window !== 'undefined' && window.matchMedia?.(q).matches);
  useEffect(() => { const m = window.matchMedia(q); const on = () => setNarrow(m.matches); m.addEventListener('change', on); return () => m.removeEventListener('change', on); }, []);
  return narrow;
}

/* Area line chart that draws itself, with a marker and label on the latest point. */
export function AreaTrend({ points, label, height = 180, endLabel, format }: { points: { date: string; value: number }[]; label: string; height?: number; endLabel: string; format?: (iso: string) => string }) {
  const id = useId().replace(/:/g, '');
  const narrow = useNarrow();
  if (points.length < 2) return null;
  // On phones the chart is drawn on a narrower canvas so its labels stay readable.
  const w = narrow ? 340 : 640, h = narrow ? Math.round(height * 0.95) : height, left = 44, right = w - 16, top = 34, base = h - 26;
  const values = points.map(p => p.value);
  let lo = Math.min(...values), hi = Math.max(...values);
  if (hi === lo) { hi += Math.max(Math.abs(hi) * 0.1, 1); lo -= Math.max(Math.abs(lo) * 0.1, 1); }
  const pad = (hi - lo) * 0.12; lo -= pad; hi += pad;
  const x = (i: number) => left + (i / (points.length - 1)) * (right - left);
  const y = (v: number) => base - ((v - lo) / (hi - lo)) * (base - top);
  // Smooth curve through the points (Catmull-Rom converted to cubic Béziers).
  const xy = points.map((p, i) => [x(i), y(p.value)]);
  const line = xy.map(([px, py], i) => {
    if (!i) return `M${px.toFixed(1)},${py.toFixed(1)}`;
    const [x0, y0] = xy[Math.max(i - 2, 0)], [x1, y1] = xy[i - 1], [x3, y3] = xy[Math.min(i + 1, xy.length - 1)];
    const c1 = [x1 + (px - x0) / 6, y1 + (py - y0) / 6], c2 = [px - (x3 - x1) / 6, py - (y3 - y1) / 6];
    return `C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${px.toFixed(1)},${py.toFixed(1)}`;
  }).join(' ');
  const area = `${line} L${x(points.length - 1)},${base} L${x(0)},${base} Z`;
  const last = points[points.length - 1]; const lx = x(points.length - 1), ly = y(last.value);
  const every = Math.max(1, Math.ceil(points.length / (narrow ? 3 : 6)));
  const fmt = format ?? ((iso: string) => new Date(iso + 'T12:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }));
  const tagW = Math.max(endLabel.length * 7.2 + 20, 90);
  return <svg className="area-trend" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label}>
    <defs><linearGradient id={`fill-${id}`} x1="0" x2="0" y1="0" y2="1"><stop offset="0%" className="area-stop-top"/><stop offset="100%" className="area-stop-bottom"/></linearGradient></defs>
    {[0, 0.5, 1].map(f => { const v = lo + (hi - lo) * f; return <g key={f}><line x1={left} x2={right} y1={y(v)} y2={y(v)} className="chart-grid"/><text x={left - 8} y={y(v) + 4} textAnchor="end" className="chart-label">{short(v)}</text></g>; })}
    <path d={area} fill={`url(#fill-${id})`} className="area-fill"/>
    <path d={line} pathLength={1} className="area-line"/>
    <line x1={lx} x2={lx} y1={ly} y2={base} className="area-drop"/>
    <g className="area-marker"><circle cx={lx} cy={ly} r="7" className="marker-halo"/><circle cx={lx} cy={ly} r="4" className="marker-dot"/></g>
    <g className="area-tag"><rect x={Math.min(lx - tagW / 2, right - tagW)} y={Math.max(ly - 34, 2)} width={tagW} height="24" rx="8"/><text x={Math.min(lx, right - tagW / 2)} y={Math.max(ly - 34, 2) + 16} textAnchor="middle">{endLabel}</text></g>
    {points.map((p, i) => i % every === 0 && x(i) < lx - 64 ? <text key={p.date} x={x(i)} y={h - 6} textAnchor="middle" className="chart-label">{fmt(p.date)}</text> : null)}
    <text x={lx} y={h - 6} textAnchor="end" className="chart-label strong">{fmt(last.date)}</text>
  </svg>;
}

/* Radial gauge with tick marks, as in the reference's goal dial. */
export function Gauge({ value, label, tone = 'good', children }: { value: number; label: string; tone?: 'good' | 'risk'; children?: React.ReactNode }) {
  const p = Math.min(Math.max(value, 0), 1);
  const r = 64, cx = 80, cy = 80, sweep = 270;
  const arc = (from: number, to: number) => {
    const a = (deg: number) => ((deg - 225) * Math.PI) / 180;
    const [x1, y1, x2, y2] = [cx + r * Math.cos(a(from)), cy + r * Math.sin(a(from)), cx + r * Math.cos(a(to)), cy + r * Math.sin(a(to))];
    return `M${x1},${y1} A${r},${r} 0 ${to - from > 180 ? 1 : 0} 1 ${x2},${y2}`;
  };
  const ticks = Array.from({ length: 28 }, (_, i) => { const deg = (i / 27) * sweep - 225; const rad = (deg * Math.PI) / 180; return <line key={i} x1={cx + 74 * Math.cos(rad)} y1={cy + 74 * Math.sin(rad)} x2={cx + 78 * Math.cos(rad)} y2={cy + 78 * Math.sin(rad)} className={i / 27 <= p ? 'tick on' : 'tick'}/>; });
  return <div className={`gauge ${tone}`}><svg viewBox="0 0 160 160" role="img" aria-label={label}>
    {ticks}
    <path d={arc(0, sweep)} className="gauge-track"/>
    <path d={arc(0, sweep)} pathLength={100} className="gauge-value" style={{ ['--gauge-to' as string]: `${100 - p * 100}` }}/>
  </svg><div className="gauge-center">{children}</div></div>;
}

/* Donut that sweeps its segments in one after another. */
export function Donut({ parts, label, children }: { parts: { value: number; className: string }[]; label: string; children?: React.ReactNode }) {
  const total = parts.reduce((s, p) => s + Math.max(p.value, 0), 0) || 1;
  let offset = 0;
  return <div className="donut"><svg viewBox="0 0 120 120" role="img" aria-label={label}>
    <circle cx="60" cy="60" r="46" className="donut-track"/>
    {parts.map((part, i) => { const share = (Math.max(part.value, 0) / total) * 100; const el = <circle key={i} cx="60" cy="60" r="46" pathLength={100} className={`donut-seg ${part.className}`} style={{ strokeDasharray: `${Math.max(share - 1.2, 0)} 100`, ['--seg-offset' as string]: `${-offset}`, animationDelay: `${300 + i * 220}ms` }}/>; offset += share; return el; })}
  </svg><div className="donut-center">{children}</div></div>;
}

/* A small sparkline for summary tiles. */
export function Sparkline({ values, label }: { values: number[]; label: string }) {
  if (values.length < 2) return null;
  // A flat series (nothing changed, or nothing at all) draws as a line along the bottom.
  const w = 120, h = 36, lo = Math.min(...values, 0), hi = Math.max(...values);
  const x = (i: number) => (i / (values.length - 1)) * (w - 4) + 2;
  const y = (v: number) => h - 4 - ((v - lo) / (hi - lo || 1)) * (h - 8);
  const d = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  return <svg className="sparkline" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label}><path d={`${d} L${x(values.length - 1)},${h} L2,${h} Z`} className="spark-fill"/><path d={d} pathLength={1} className="spark-line"/><circle cx={x(values.length - 1)} cy={y(values[values.length - 1])} r="3" className="spark-dot"/></svg>;
}

/* Ranked horizontal bars: biggest first, each bar grows in after the one above it. */
export type RankRow = { key: string; label: string; value: number; sub?: string; href?: string; tone?: 'warn' | 'keep' };
export function RankBars({ rows, label, format = npr, render }: { rows: RankRow[]; label: string; format?: (v: number) => string; render?: (row: RankRow) => React.ReactNode }) {
  const max = Math.max(...rows.map(r => Math.abs(r.value)), 1);
  return <ol className="rank-bars" aria-label={label}>{rows.map((r, i) => <li key={r.key}>
    <span className="rank-label">{render ? render(r) : r.label}{r.sub && <small>{r.sub}</small>}</span>
    <strong>{format(r.value)}</strong>
    <span className="track"><span className={`fill grow-x ${r.tone || ''}`} style={{ width: `${(Math.abs(r.value) / max) * 100}%`, animationDelay: `${250 + i * 90}ms` }}/></span>
  </li>)}</ol>;
}

/* One bar split into parts, with a legend underneath. */
export function StackBar({ parts, label, format = npr }: { parts: { key: string; label: string; value: number; cls: string }[]; label: string; format?: (v: number) => string }) {
  const shown = parts.filter(p => p.value > 0); const total = shown.reduce((s, p) => s + p.value, 0);
  if (!total) return null;
  return <div className="aging"><div className="aging-bar" role="img" aria-label={`${label}: ${shown.map(p => `${p.label} ${format(p.value)}`).join(', ')}`}>{shown.map((p, i) => <span key={p.key} className={`grow-x ${p.cls}`} style={{ width: `${(p.value / total) * 100}%`, animationDelay: `${300 + i * 120}ms` }}/>)}</div>
    <ul className="aging-legend">{parts.map(p => <li key={p.key}><i className={`dot ${p.cls}`}/>{p.label}<strong>{format(p.value)}</strong></li>)}</ul></div>;
}

/* Waterfall: a starting total, the steps that add to or take from it, and where it ends. */
export type Step = { key: string; label: string; value: number; kind: 'total' | 'up' | 'down' };
/* zoom: start the scale just below the lowest level, for small changes on a large balance. The chart says where the scale starts. */
export function Waterfall({ steps, label, zoom = false, scaleNote = 'Scale starts at' }: { steps: Step[]; label: string; zoom?: boolean; scaleNote?: string }) {
  const narrow = useNarrow();
  if (!steps.length) return null;
  let level = 0;
  const bars = steps.map(s => { const from = s.kind === 'total' ? 0 : level; const to = s.kind === 'total' ? s.value : s.kind === 'up' ? level + s.value : level - s.value; level = to; return { ...s, from, to }; });
  const w = narrow ? 340 : 640, h = narrow ? 230 : 250, top = 26, base = h - 46, left = 8, right = w - 8;
  const levels = bars.flatMap(b => b.kind === 'total' ? [b.to] : [b.from, b.to]);
  const hi = Math.max(...levels, 1); let lo = Math.min(...levels, 0);
  if (zoom && Math.min(...levels) > 0 && hi > Math.min(...levels)) { const min = Math.min(...levels); lo = Math.max(0, min - (hi - min) * 1.2); }
  if (zoom) bars.forEach(b => { if (b.kind === 'total') b.from = lo; });
  const y = (v: number) => base - ((v - lo) / (hi - lo)) * (base - top);
  const slot = (right - left) / bars.length, bw = Math.min(slot * 0.56, 70);
  const lines = (text: string) => { const words = text.split(' '); if (words.length < 2 || text.length < 12) return [text]; const mid = Math.ceil(words.length / 2); return [words.slice(0, mid).join(' '), words.slice(mid).join(' ')]; };
  return <svg className="waterfall" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`${label}: ${steps.map(s => `${s.label} ${npr(s.value)}`).join(', ')}`}>
    <line x1={left} x2={right} y1={y(Math.max(lo, 0))} y2={y(Math.max(lo, 0))} className="chart-grid"/>
    {lo > 0 && <text x={left} y={12} className="chart-label">{scaleNote} {short(lo)}</text>}
    {bars.map((b, i) => { const cx = left + slot * i + slot / 2; const y1 = y(Math.max(b.from, b.to)), y2 = y(Math.min(b.from, b.to)); const tone = b.kind === 'total' ? (b.to < 0 ? 'neg' : 'total') : b.kind; return <g key={b.key}>
      {i > 0 && <line x1={cx - slot + bw / 2} x2={cx - bw / 2} y1={y(bars[i - 1].to)} y2={y(bars[i - 1].to)} className="wf-link"/>}
      <rect x={cx - bw / 2} y={y1} width={bw} height={Math.max(y2 - y1, 2)} rx="6" className={`wf-bar ${tone} ${b.kind === 'down' ? 'grow-down' : 'grow'}`} style={{ animationDelay: `${200 + i * 160}ms` }}/>
      <text x={cx} y={y1 - 7} textAnchor="middle" className="wf-value" style={{ animationDelay: `${500 + i * 160}ms` }}>{b.kind === 'down' ? '−' : b.kind === 'up' ? '+' : ''}{short(Math.abs(b.value))}</text>
      {lines(b.label).map((l, j) => <text key={j} x={cx} y={base + 18 + j * 14} textAnchor="middle" className={`chart-label ${b.kind === 'total' ? 'strong' : ''}`}>{l}</text>)}
    </g>; })}
  </svg>;
}

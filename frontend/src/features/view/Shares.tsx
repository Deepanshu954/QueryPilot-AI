import { useState } from 'react';
import { formatNumber } from '../../domain/numbers';
import type { ChartData } from '../../domain/result';

const SERIES = (i: number) => `var(--series-${(i % 6) + 1})`;

/** One whole in parts. The bar shows the shape, and the list names every part. */
export function Shares({ data: { labels, lines, unit }, onPick, picked }: { data: ChartData; onPick?: (label: string) => void; picked: string | null }) {
  const [over, setOver] = useState<string | null>(null);
  const parts = labels.map((label, i) => ({ label, value: lines[0].values[i] ?? 0 })).sort((a, b) => b.value - a.value);
  const whole = parts.reduce((sum, p) => sum + p.value, 0) || 1;
  const percent = (value: number) => `${((value / whole) * 100).toFixed(value / whole < 0.1 ? 1 : 0)}%`;
  return (
    <figure className="chart">
      <div className="whole" aria-hidden="true">
        {parts.map((p, i) => <span key={p.label} style={{ flexGrow: p.value, background: SERIES(i) }} data-quiet={over !== null && over !== p.label} onPointerEnter={() => setOver(p.label)} onPointerLeave={() => setOver(null)} />)}
      </div>
      <ol className="shares">
        {parts.map((p, i) => (
          <li key={p.label}>
            <button type="button" className="share" aria-pressed={picked === p.label} disabled={!onPick} data-over={over === p.label} onClick={() => onPick?.(p.label)} onPointerEnter={() => setOver(p.label)} onPointerLeave={() => setOver(null)}>
              <span className="key" style={{ background: SERIES(i) }} />
              <span className="share-name">{p.label}</span>
              <strong>{percent(p.value)}</strong>
              <span className="share-value">{formatNumber(p.value, { unit })}</span>
            </button>
          </li>
        ))}
      </ol>
    </figure>
  );
}

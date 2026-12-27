import { useState } from 'react';
import { formatNumber } from '../../domain/numbers';
import type { ChartData } from '../../domain/result';
import { seriesColor } from './colors';
import { Legend } from './Legend';

const FIRST = 12;

interface Props {
  data: ChartData;
  onPick?: (label: string) => void;
  picked: string | null;
}

/** One row per name, the largest first. Every row can be chosen to look closer. */
export function Bars({ data: { labels, lines, unit, addsUp }, onPick, picked }: Props) {
  const [all, setAll] = useState(false);
  const [over, setOver] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const loud = over ?? chosen;
  const total = (i: number) => lines.reduce((sum, l) => sum + (l.values[i] ?? 0), 0);
  const order = labels.map((_, i) => i).sort((a, b) => total(b) - total(a));
  const shown = all ? order : order.slice(0, FIRST);

  const values = lines.flatMap((l) => l.values.filter((v) => v !== null));
  const [low, high] = [Math.min(0, ...values), Math.max(0, ...values)];
  const span = high - low || 1;
  const short = Math.max(-low, high) >= 10_000;
  const whole = addsUp && low === 0 && lines.length === 1 ? lines[0].values.reduce((sum: number, v) => sum + (v ?? 0), 0) : 0;

  return (
    <figure className="chart">
      {lines.length > 1 && <Legend names={lines.map((l) => l.name)} chosen={chosen} onOver={setOver} onChoose={setChosen} />}
      <ol className="bars" data-grouped={lines.length > 1}>
        {shown.map((i) => (
          <li key={labels[i]}>
            <button type="button" className="bar-row" aria-pressed={picked === labels[i]} disabled={!onPick} onClick={() => onPick?.(labels[i])}>
              <span className="bar-name">{labels[i]}</span>
              <span className="bar-tracks">
                {lines.map((l, s) => {
                  const v = l.values[i];
                  if (v === null) return null;
                  return (
                    <span key={l.name} className="bar-track" data-quiet={loud !== null && loud !== l.name}>
                      <span className="bar" data-below={v < 0} style={{ marginLeft: `${((Math.min(v, 0) - low) / span) * 82}%`, width: `max(2px, ${(Math.abs(v) / span) * 82}%)`, background: seriesColor(s) }} />
                      <span className="bar-value">
                        {lines.length > 1 && <span className="unseen">{l.name}: </span>}
                        <strong title={formatNumber(v, { unit })}>{formatNumber(v, { short, unit })}</strong>
                        {whole > 0 && labels.length > 1 && <span className="bar-share">{((v / whole) * 100).toFixed(v / whole < 0.1 ? 1 : 0)}% of all</span>}
                      </span>
                    </span>
                  );
                })}
              </span>
            </button>
          </li>
        ))}
      </ol>
      {labels.length > FIRST && <button type="button" className="link more" onClick={() => setAll(!all)}>{all ? `Only the largest ${FIRST}` : `Show all ${labels.length}`}</button>}
    </figure>
  );
}

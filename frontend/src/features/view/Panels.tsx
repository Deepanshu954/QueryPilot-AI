import { useState } from 'react';
import { formatNumber, timeInWords } from '../../domain/numbers';
import type { ChartData } from '../../domain/result';
import { seriesColor } from './colors';
import type { Mark } from './time/layers';
import { TimeChart } from './time/TimeChart';

interface Props {
  title: string;
  data: ChartData;
  marks: Mark[];
  onPick?: (label: string) => void;
}

/** One small chart per line, all with the same scale. Pointing at a month in one of them shows it in all. */
export function Panels({ title, data, marks, onPick }: Props) {
  const [at, setAt] = useState<number | null>(null);
  const { labels, lines, unit, wholeMonths } = data;
  const all = lines.flatMap((l) => l.values.filter((v) => v !== null));
  const range: [number, number] = [Math.min(...all), Math.max(...all)];
  const size = (i: number) => lines[i].values.reduce((sum: number, v) => sum + (v ?? 0), 0);
  const order = lines.map((_, i) => i).sort((a, b) => size(b) - size(a));
  return (
    <div className="chart">
      <p className="hint panels-time" role="status">{at === null ? 'All of them have the same scale. Point at one to compare a moment.' : timeInWords(labels[at], wholeMonths)}</p>
      <div className="panels">
        {order.map((i) => {
          const value = at === null ? null : lines[i].values[at];
          return (
            <section key={lines[i].name} aria-label={lines[i].name}>
              <p className="panel-name"><span className="key" style={{ background: seriesColor(i) }} /> <span>{lines[i].name}</span> {at !== null && <strong>{value === null ? 'none' : formatNumber(value, { short: true, unit })}</strong>}</p>
              <TimeChart title={`${title}, ${lines[i].name}`} labels={labels} lines={[lines[i]]} unit={unit} wholeMonths={wholeMonths} marks={marks.filter((m) => m.kind === 'unfinished')} onPick={onPick} part={{ color: i, range, at, onAt: setAt }} />
            </section>
          );
        })}
      </div>
    </div>
  );
}

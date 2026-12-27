import { type KeyboardEvent, type MouseEvent, useState } from 'react';
import { timeInWords } from '../../../domain/numbers';
import type { Line } from '../../../domain/result';
import { useWidth } from '../../../ui/useWidth';
import { seriesColor } from '../colors';
import { Legend } from '../Legend';
import { Frame } from './frame';
import { Axes, Columns, Future, type FutureBand, Lines, type Mark, Marks } from './layers';
import { Tip } from './Tip';

export interface TimeChartProps {
  title: string;
  labels: string[];
  lines: Line[];
  unit: string | null;
  wholeMonths: boolean;
  /** Values for the last labels, which have not happened yet. They belong to the only line. */
  future?: FutureBand[];
  columns?: boolean;
  marks?: Mark[];
  /** Labels to point out right now. */
  focus?: string[];
  onPick?: (label: string) => void;
  /** One of many small charts: they share the colours, the scale, and the point that is looked at. */
  part?: { color: number; range: [number, number]; at: number | null; onAt: (at: number | null) => void };
}

const NOTES: Record<string, string> = { unusual: 'unusual', unfinished: 'not over yet' };

/** Lines or columns over time. The mouse, a finger and the arrow keys all read the values. */
export function TimeChart({ title, labels, lines, unit, wholeMonths, future = [], columns = false, marks = [], focus = [], onPick, part }: TimeChartProps) {
  const [box, width] = useWidth<HTMLDivElement>(part ? 300 : 680);
  const [ownAt, setOwnAt] = useState<number | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const at = part ? part.at : ownAt;
  const setAt = part ? part.onAt : setOwnAt;
  const loud = over ?? chosen;

  const known = labels.length - future.length; // how many labels have really happened
  const past = future.length > 0 ? lines.map((l) => ({ ...l, values: l.values.slice(0, known) })) : lines;
  const values = [...past.flatMap((l) => l.values.filter((v) => v !== null)), ...future.flatMap((f) => [f.low, f.high])];
  const roomForNames = !part && !columns && lines.length > 1 && lines.length <= 4 && width > 560;
  const endRoom = roomForNames ? Math.min(150, Math.max(...lines.map((l) => l.name.length)) * 8 + 22) : 0;
  const frame = new Frame(labels, values, unit, { width, height: part ? 165 : width < 520 ? 240 : 310, columns, small: part !== undefined, endRoom, range: part?.range });
  const names = roomForNames ? frame.endNames(past) : null;
  const unfinished = marks.some((m) => m.kind === 'unfinished' && m.label === labels[known - 1]);

  const onKey = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (step) {
      event.preventDefault();
      const start = at ?? (step > 0 ? -1 : labels.length);
      setAt(Math.max(0, Math.min(labels.length - 1, start + step)));
    }
    if (event.key === 'Enter' && at !== null && at < known) onPick?.(labels[at]);
    if (event.key === 'Escape') setAt(null);
  };
  const pointAt = (event: MouseEvent) => frame.indexAt(event.clientX - event.currentTarget.getBoundingClientRect().left);
  const onClick = (event: MouseEvent) => {
    const i = pointAt(event); // a finger does not move over the chart before it taps, so the click says where it is
    setAt(i);
    if (i < known) onPick?.(labels[i]);
  };
  const data = { frame, lines: past, first: part?.color ?? 0, unfinished, loud };

  return (
    <figure className="chart">
      {!part && lines.length > 1 && <Legend names={lines.map((l) => l.name)} chosen={chosen} onOver={setOver} onChoose={setChosen} />}
      <div className="chart-area" ref={box} tabIndex={0} role="group" onKeyDown={onKey} onBlur={() => setAt(null)} aria-label={`${title}. ${labels.length} points from ${timeInWords(labels[0], wholeMonths)} to ${timeInWords(labels.at(-1)!, wholeMonths)}. Use the arrow keys to read the values.`}>
        <svg
          width={width}
          height={frame.height}
          viewBox={`0 0 ${width} ${frame.height}`}
          aria-hidden="true"
          data-pick={onPick !== undefined}
          onPointerMove={(event) => setAt(pointAt(event))}
          onPointerLeave={() => setAt(null)}
          onClick={onClick}
        >
          <Axes frame={frame} wholeMonths={wholeMonths} />
          {at !== null && !columns && <line className="crosshair" x1={frame.x(at)} x2={frame.x(at)} y1={frame.top - 6} y2={frame.floor} />}
          {columns ? <Columns {...data} at={at} /> : <Lines {...data} />}
          {future.length > 0 && <Future frame={frame} past={past[0].values} future={future} />}
          <Marks frame={frame} labels={labels} marks={marks} focus={focus} line={lines.length === 1 ? past[0] : null} />
          {names?.map((end) => (
            <g key={end.name} className="line-group" data-quiet={loud !== null && loud !== end.name}>
              <line x1={end.x + 9} x2={end.x + 9} y1={end.y - 5} y2={end.y + 5} stroke={seriesColor(end.index)} strokeWidth="3" strokeLinecap="round" />
              <text className="line-name" x={end.x + 15} y={end.y + 4.5}>{end.name}</text>
            </g>
          ))}
          {at !== null && !columns && past.map((line, i) => {
            const value = line.values[at];
            return value !== null && value !== undefined && <circle key={line.name} className="dot" cx={frame.x(at)} cy={frame.y(value)} r="5" fill={seriesColor((part?.color ?? 0) + i)} stroke="var(--paper)" />;
          })}
          {at !== null && at >= known && <circle className="dot" cx={frame.x(at)} cy={frame.y(future[at - known].value)} r="5" fill="var(--route)" stroke="var(--paper)" />}
        </svg>
        {!part && at !== null && at < labels.length && <Tip frame={frame} label={labels[at]} at={at} lines={past} future={future[at - known] ?? null} unit={unit} wholeMonths={wholeMonths} note={NOTES[marks.find((m) => m.label === labels[at])?.kind ?? ''] ?? null} />}
      </div>
    </figure>
  );
}

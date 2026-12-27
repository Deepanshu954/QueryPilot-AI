import { Fragment } from 'react';
import type { Line } from '../../../domain/result';
import { seriesColor } from '../colors';
import type { Frame } from './frame';

/** A value that has not happened yet, with the range it will probably lie in. */
export interface FutureBand {
  value: number;
  low: number;
  high: number;
}
/** Something worth seeing at one point in time. */
export interface Mark {
  label: string;
  kind: string;
}

export function Axes({ frame, wholeMonths }: { frame: Frame; wholeMonths: boolean }) {
  return (
    <g>
      {frame.ticks.map(({ value, name }) => (
        <Fragment key={value}>
          <line className={value === 0 ? 'axis' : 'grid'} x1={frame.left} x2={frame.width - frame.right} y1={frame.y(value)} y2={frame.y(value)} />
          <text className="tick" x={frame.left - 9} y={frame.y(value) + 4.5} textAnchor="end">{name}</text>
        </Fragment>
      ))}
      {frame.timeNames(wholeMonths).map(({ label, x, name, year }) => (
        <text key={label} className="tick" x={x} y={frame.floor + 20} textAnchor="middle">
          {name}
          {year && <tspan x={x} dy="17" className="tick-year">{year}</tspan>}
        </text>
      ))}
    </g>
  );
}

/** Square where it stands, round where it ends: the end is the value. */
function columnShape(x: number, width: number, from: number, to: number): string {
  const r = Math.min(4, width / 2, Math.abs(from - to));
  const back = to < from ? r : -r;
  return `M${x} ${from}V${to + back}Q${x} ${to} ${x + r} ${to}H${x + width - r}Q${x + width} ${to} ${x + width} ${to + back}V${from}Z`;
}

interface DataProps {
  frame: Frame;
  lines: Line[];
  /** Which colour the first line has. */
  first: number;
  /** The newest value is not complete. */
  unfinished: boolean;
  /** The one line that is pointed out. */
  loud: string | null;
}

export function Columns({ frame, lines, first, unfinished, loud, at }: DataProps & { at: number | null }) {
  const group = Math.min(frame.band * 0.78, 30 * lines.length);
  const width = Math.max(1.5, group / lines.length - (lines.length > 1 ? 2 : 0));
  return (
    <g>
      {lines.map((line, s) => line.values.map((value, i) => value !== null && (
        <path key={`${line.name} ${i}`} className="column" fill={seriesColor(first + s)} d={columnShape(frame.x(i) - group / 2 + s * (group / lines.length), width, frame.y(0), frame.y(value))} data-quiet={(at !== null && at !== i) || (loud !== null && loud !== line.name)} data-unfinished={unfinished && i === line.values.length - 1} />
      )))}
    </g>
  );
}

export function Lines({ frame, lines, first, unfinished, loud }: DataProps) {
  return (
    <g>
      {lines.map((line, s) => {
        const color = seriesColor(first + s);
        const { values } = line;
        const sure = unfinished ? values.slice(0, -1) : values;
        const last = values.findLastIndex((v) => v !== null);
        const open = unfinished && last === values.length - 1;
        return (
          <g key={line.name} className="line-group" data-quiet={loud !== null && loud !== line.name}>
            {lines.length === 1 && frame.fromZero && sure.length > 1 && !sure.includes(null) && <path className="wash" fill={color} d={`${frame.path(sure)}L${frame.x(sure.length - 1)} ${frame.y(0)}L${frame.x(0)} ${frame.y(0)}Z`} />}
            <path className="line" stroke={color} d={frame.path(sure)} />
            {open && values.length > 1 && <path className="line line-open" stroke={color} d={frame.path(values.slice(-2), values.length - 2)} />}
            {last >= 0 && <circle className="dot" cx={frame.x(last)} cy={frame.y(values[last]!)} r="4.5" fill={open ? 'var(--paper)' : color} stroke={open ? color : 'var(--paper)'} />}
          </g>
        );
      })}
    </g>
  );
}

/** What will probably come next, in the colour of the route: this way is still ahead. */
export function Future({ frame, past, future }: { frame: Frame; past: (number | null)[]; future: FutureBand[] }) {
  const last = past.findLastIndex((v) => v !== null);
  if (last < 0) return null;
  const place = (i: number, value: number) => `${frame.x(past.length + i)} ${frame.y(value)}`;
  const start = `${frame.x(last)} ${frame.y(past[last]!)}`;
  const upper = future.map((f, i) => place(i, f.high));
  const lower = future.map((f, i) => place(i, f.low)).reverse();
  return (
    <g>
      <path className="future-range" d={`M${[start, ...upper, ...lower].join('L')}Z`} />
      <path className="line line-future" d={`M${[start, ...future.map((f, i) => place(i, f.value))].join('L')}`} />
      <circle className="dot" cx={frame.x(past.length + future.length - 1)} cy={frame.y(future.at(-1)!.value)} r="4.5" fill="var(--paper)" stroke="var(--route)" />
    </g>
  );
}

export function Marks({ frame, labels, marks, focus, line }: { frame: Frame; labels: string[]; marks: Mark[]; focus: string[]; line: Line | null }) {
  const place = (label: string) => labels.indexOf(label);
  const known = marks.filter((m) => place(m.label) >= 0);
  return (
    <g>
      {known.filter((m) => m.kind === 'shift').map((m) => (
        <Fragment key={m.label}>
          <line className="reference" x1={frame.x(place(m.label))} x2={frame.x(place(m.label))} y1={frame.top - 6} y2={frame.floor} />
          <text className="reference-name" x={frame.x(place(m.label)) + 6} y={frame.top + 5}>new level</text>
        </Fragment>
      ))}
      {focus.filter((label) => place(label) >= 0).map((label) => <line key={label} className="focus-line" x1={frame.x(place(label))} x2={frame.x(place(label))} y1={frame.top - 6} y2={frame.floor} />)}
      {line && known.filter((m) => m.kind === 'unusual').map((m) => {
        const value = line.values[place(m.label)];
        return value !== null && value !== undefined && <circle key={m.label} className="unusual" cx={frame.x(place(m.label))} cy={frame.y(value)} r="8" data-focus={focus.includes(m.label)} />;
      })}
    </g>
  );
}

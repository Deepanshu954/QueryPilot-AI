import { type KeyboardEvent, type PointerEvent, useState } from 'react';
import { formatNumber, niceTicks, shortTime, timeInWords } from '../../domain/numbers';
import type { Line } from '../../domain/result';
import { useWidth } from '../../ui/useWidth';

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
interface Props {
  title: string;
  labels: string[];
  lines: Line[];
  unit: string | null;
  wholeMonths: boolean;
  /** Values of the last labels that have not happened yet. They belong to the only line. */
  future?: FutureBand[];
  columns?: boolean;
  marks?: Mark[];
  /** Labels to point out right now. */
  focus?: string[];
  onPick?: (label: string) => void;
}

const TOP = 18;
const BOTTOM = 42;
const SERIES = (i: number) => `var(--series-${(i % 6) + 1})`;

export function TimeChart({ title, labels, lines, unit, wholeMonths, future = [], columns = false, marks = [], focus = [], onPick }: Props) {
  const [box, width] = useWidth<HTMLDivElement>(680);
  const [at, setAt] = useState<number | null>(null);
  const height = width < 520 ? 240 : 310;

  const all = [...lines.flatMap((l) => l.values.filter((v) => v !== null)), ...future.flatMap((f) => [f.low, f.high])];
  const [least, most] = [Math.min(...all), Math.max(...all)];
  const fromZero = columns || (least >= 0 && least < most * 0.7);
  const ticks = niceTicks(fromZero ? Math.min(0, least) : least, Math.max(most, fromZero ? 0 : most));
  const [low, high] = [ticks[0], ticks.at(-1)!];
  const short = Math.max(Math.abs(low), Math.abs(high)) >= 10_000;
  const names = ticks.map((t) => formatNumber(t, { short, unit }));
  const left = Math.max(...names.map((n) => n.length)) * 8 + 12;
  const endsNamed = !columns && lines.length > 1 && lines.length <= 4 && width > 560;
  const right = endsNamed ? Math.min(150, Math.max(...lines.map((l) => l.name.length)) * 8 + 22) : 18;

  const inner = width - left - right;
  const band = inner / labels.length;
  const x = (i: number) => (columns ? left + band * (i + 0.5) : left + (labels.length === 1 ? inner / 2 : (i / (labels.length - 1)) * inner));
  const y = (v: number) => TOP + (1 - (v - low) / (high - low || 1)) * (height - TOP - BOTTOM);
  const firstFuture = labels.length - future.length;

  const path = (values: (number | null)[], from = 0) =>
    values.map((v, i) => (v === null ? '' : `${i === 0 || values[i - 1] === null ? 'M' : 'L'}${x(from + i).toFixed(1)} ${y(v).toFixed(1)}`)).join('');
  const unfinished = marks.find((m) => m.kind === 'unfinished' && m.label === labels[firstFuture - 1]) !== undefined;

  // ----- Pointing at it -----
  const show = (event: PointerEvent) => {
    const area = event.currentTarget.getBoundingClientRect();
    const place = event.clientX - area.left - left;
    setAt(Math.max(0, Math.min(labels.length - 1, columns ? Math.floor(place / band) : Math.round((place / inner) * (labels.length - 1)))));
  };
  const step = (event: KeyboardEvent) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (move) {
      event.preventDefault();
      setAt((now) => Math.max(0, Math.min(labels.length - 1, (now ?? (move > 0 ? -1 : labels.length)) + move)));
    }
    if (event.key === 'Enter' && at !== null) onPick?.(labels[at]);
    if (event.key === 'Escape') setAt(null);
  };
  const valuesAt = at === null ? [] : lines.map((l, i) => ({ name: l.name, value: l.values[at] ?? null, color: SERIES(i) })).filter((v) => v.value !== null).sort((a, b) => b.value! - a.value!);
  const futureAt = at !== null && at >= firstFuture ? future[at - firstFuture] : null;
  const markAt = at === null ? undefined : marks.find((m) => m.label === labels[at]);

  // ----- Names below: the year only where it changes -----
  const every = Math.max(1, Math.ceil(labels.length / Math.max(2, Math.floor(inner / 62))));
  const shown = labels.map((label, i) => ({ label, i })).filter(({ i }) => i % every === 0 && x(i) < width - 14);
  const parts = shown.map(({ label }) => {
    const words = shortTime(label, wholeMonths).split(' ');
    return words.length > 1 && /^\d{4}$/.test(words.at(-1)!) ? { first: words.slice(0, -1).join(' '), year: words.at(-1)! } : { first: words.join(' '), year: '' };
  });

  const ends = lines.map((l, i) => ({ i, name: l.name, last: l.values.findLastIndex((v) => v !== null) })).filter((e) => e.last >= 0).map((e) => ({ ...e, y: y(lines[e.i].values[e.last]!) })).sort((a, b) => a.y - b.y);
  const apart = ends.every((e, i) => i === 0 || e.y - ends[i - 1].y > 17);
  const legend = lines.length > 1 && !(endsNamed && apart);

  return (
    <figure className="chart">
      {legend && <ul className="legend">{lines.map((l, i) => <li key={l.name}><span className="key" style={{ background: SERIES(i) }} />{l.name}</li>)}</ul>}
      <div className="chart-area" ref={box} tabIndex={0} role="group" aria-label={`${title}. ${labels.length} points from ${timeInWords(labels[0], wholeMonths)} to ${timeInWords(labels.at(-1)!, wholeMonths)}. Use the arrow keys to read the values.`} onKeyDown={step} onBlur={() => setAt(null)}>
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true" onPointerMove={show} onPointerLeave={() => setAt(null)} onClick={() => at !== null && at < firstFuture && onPick?.(labels[at])} data-pick={onPick !== undefined}>
          {ticks.map((t, i) => (
            <g key={t}>
              <line className={t === 0 ? 'axis' : 'grid'} x1={left} x2={width - right} y1={y(t)} y2={y(t)} />
              <text className="tick" x={left - 9} y={y(t) + 4.5} textAnchor="end">{names[i]}</text>
            </g>
          ))}
          {shown.map(({ label, i }, k) => (
            <text key={label} className="tick" x={x(i)} y={height - BOTTOM + 20} textAnchor="middle">
              {parts[k].first}
              {parts[k].year && parts[k].year !== parts[k - 1]?.year && <tspan x={x(i)} dy="17" className="tick-year">{parts[k].year}</tspan>}
            </text>
          ))}

          {marks.filter((m) => m.kind === 'shift' && labels.includes(m.label)).map((m) => (
            <g key={m.label}>
              <line className="reference" x1={x(labels.indexOf(m.label)) - (columns ? band / 2 : 0)} x2={x(labels.indexOf(m.label)) - (columns ? band / 2 : 0)} y1={TOP - 6} y2={height - BOTTOM} />
              <text className="reference-name" x={x(labels.indexOf(m.label)) + 6} y={TOP + 5}>new level</text>
            </g>
          ))}
          {at !== null && !columns && <line className="crosshair" x1={x(at)} x2={x(at)} y1={TOP - 6} y2={height - BOTTOM} />}

          {columns
            ? lines.map((line, s) => line.values.map((v, i) => {
                if (v === null) return null;
                const slot = Math.min(band * 0.78, 30 * lines.length);
                const w = Math.max(1.5, slot / lines.length - (lines.length > 1 ? 2 : 0));
                const x0 = x(i) - slot / 2 + s * (slot / lines.length);
                const [a, b] = [y(Math.max(v, 0)), y(Math.min(v, 0))];
                const r = Math.min(4, w / 2, b - a);
                const shape = v >= 0 ? `M${x0} ${b}V${a + r}Q${x0} ${a} ${x0 + r} ${a}H${x0 + w - r}Q${x0 + w} ${a} ${x0 + w} ${a + r}V${b}Z` : `M${x0} ${a}V${b - r}Q${x0} ${b} ${x0 + r} ${b}H${x0 + w - r}Q${x0 + w} ${b} ${x0 + w} ${b - r}V${a}Z`;
                return <path key={`${line.name}-${labels[i]}`} className="column" d={shape} fill={SERIES(s)} data-quiet={at !== null && at !== i} data-unfinished={unfinished && i === labels.length - 1} />;
              }))
            : lines.map((line, s) => {
                const values = line.values.slice(0, firstFuture);
                const solid = unfinished ? values.slice(0, -1) : values;
                const lastAt = values.findLastIndex((v) => v !== null);
                return (
                  <g key={line.name}>
                    {lines.length === 1 && fromZero && values.length > 1 && <path className="wash" d={`${path(solid)}L${x(solid.length - 1)} ${y(0)}L${x(0)} ${y(0)}Z`} fill={SERIES(s)} />}
                    <path className="line" d={path(solid)} stroke={SERIES(s)} />
                    {unfinished && values.length > 1 && <path className="line line-open" d={path(values.slice(-2), values.length - 2)} stroke={SERIES(s)} />}
                    {lastAt >= 0 && <circle className="dot" cx={x(lastAt)} cy={y(values[lastAt]!)} r="4.5" fill={unfinished ? 'var(--paper)' : SERIES(s)} stroke={unfinished ? SERIES(s) : 'var(--paper)'} />}
                  </g>
                );
              })}

          {future.length > 0 && (() => {
            const last = lines[0].values.slice(0, firstFuture).findLastIndex((v) => v !== null);
            const start = lines[0].values[last]!;
            const upper = [`${x(last)} ${y(start)}`, ...future.map((f, i) => `${x(firstFuture + i)} ${y(f.high)}`)];
            const lower = future.map((f, i) => `${x(firstFuture + i)} ${y(f.low)}`).reverse();
            return (
              <g>
                <path className="future-range" d={`M${[...upper, ...lower].join('L')}Z`} />
                <path className="line line-future" d={`M${[`${x(last)} ${y(start)}`, ...future.map((f, i) => `${x(firstFuture + i)} ${y(f.value)}`)].join('L')}`} />
                <circle className="dot" cx={x(labels.length - 1)} cy={y(future.at(-1)!.value)} r="4.5" fill="var(--paper)" stroke="var(--route)" />
              </g>
            );
          })()}

          {endsNamed && apart && ends.map((e) => (
            <g key={e.name}>
              <line x1={x(e.last) + 9} x2={x(e.last) + 9} y1={e.y - 5} y2={e.y + 5} stroke={SERIES(e.i)} strokeWidth="3" strokeLinecap="round" />
              <text className="line-name" x={x(e.last) + 15} y={e.y + 4.5}>{e.name}</text>
            </g>
          ))}

          {marks.filter((m) => m.kind === 'unusual' && labels.includes(m.label)).map((m) => {
            const i = labels.indexOf(m.label);
            const v = lines[0].values[i];
            return v === null || lines.length > 1 ? null : <circle key={m.label} className="unusual" cx={x(i)} cy={y(v)} r="8" data-focus={focus.includes(m.label)} />;
          })}
          {focus.filter((label) => labels.includes(label)).map((label) => <line key={label} className="focus-line" x1={x(labels.indexOf(label))} x2={x(labels.indexOf(label))} y1={TOP - 6} y2={height - BOTTOM} />)}
          {at !== null && !columns && lines.map((l, i) => l.values[at] !== null && l.values[at] !== undefined && <circle key={l.name} className="dot" cx={x(at)} cy={y(l.values[at]!)} r="5" fill={SERIES(i)} stroke="var(--paper)" />)}
          {futureAt && <circle className="dot" cx={x(at!)} cy={y(futureAt.value)} r="5" fill="var(--route)" stroke="var(--paper)" />}
        </svg>

        {at !== null && (valuesAt.length > 0 || futureAt) && (
          <div className="tip" role="status" style={x(at) > width / 2 ? { right: width - x(at) + 14 } : { left: x(at) + 14 }}>
            <p>{timeInWords(labels[at], wholeMonths)}</p>
            {futureAt ? (
              <>
                <p><strong>about {formatNumber(Math.round(futureAt.value), { unit })}</strong></p>
                <p>likely {formatNumber(Math.round(futureAt.low), { unit })} to {formatNumber(Math.round(futureAt.high), { unit })}</p>
              </>
            ) : valuesAt.map((v) => (
              <p key={v.name}>{lines.length > 1 && <span className="key key-line" style={{ background: v.color }} />}<strong>{formatNumber(v.value!, { unit })}</strong> {v.name}</p>
            ))}
            {markAt?.kind === 'unusual' && <p className="tip-note">unusual</p>}
            {markAt?.kind === 'unfinished' && <p className="tip-note">not over yet</p>}
          </div>
        )}
      </div>
    </figure>
  );
}

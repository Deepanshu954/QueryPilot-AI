import { type PointerEvent, useMemo, useState } from 'react';
import { formatNumber, timeInWords } from '../../domain/numbers';
import { useWidth } from '../../ui/useWidth';
import { layout, type Stop, STOPS, whole, type XY } from '../answer/flight';
import { MONTHS, REGIONS, ridges } from './ridges';

const ROUND_TRIP = 13; // seconds, with a short rest at the end
const IN_THE_AIR = 0.82; // the part of it that is flight; the same number stands in start.css
const EXAMPLE = 'Show revenue by region';

const total = (values: number[]) => values.reduce((sum, v) => sum + v, 0);
const LEADER = REGIONS.reduce((a, b) => (total(b[1]) > total(a[1]) ? b : a))[0];

interface Props {
  /** The hills are the numbers of the demo shop. Only then can they be asked. */
  real: boolean;
  onAsk: (question: string) => void;
}

/** What happens to a question, drawn above the shop's real revenue: one ridge per region, one step per month. */
export function Landscape({ real, onAsk }: Props) {
  const [box, width] = useWidth<HTMLDivElement>(1100);
  const small = width < 700;
  const height = small ? 270 : 420;
  const [spot, setSpot] = useState<{ ridge: number; month: number } | null>(null);

  const lines = useMemo(() => ridges(width, height), [width, height]);
  const flight = useMemo(() => layout(small ? { left: 30, top: 34, right: width - 30, bottom: height - 74 } : { left: 70, top: 56, right: width - 70, bottom: height - 118 }), [small, width, height]);

  const find = (event: PointerEvent) => {
    const area = event.currentTarget.getBoundingClientRect();
    const month = Math.round(((event.clientX - area.left) / area.width) * (MONTHS.length - 1));
    const ridge = lines.findLastIndex((points) => points[Math.max(0, Math.min(month, points.length - 1))][1] <= event.clientY - area.top);
    setSpot(real && ridge >= 0 && MONTHS[month] ? { ridge, month } : null);
  };
  const chosen = spot && { name: REGIONS[spot.ridge][0], value: REGIONS[spot.ridge][1][spot.month], at: lines[spot.ridge][spot.month] };

  return (
    <div className="landscape" ref={box} style={{ height }} onPointerMove={find} onPointerLeave={() => setSpot(null)} onClick={() => chosen && onAsk(`Show revenue by month for ${chosen.name}`)} data-pointing={chosen !== null}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`What happens to a question: ${STOPS.map((s) => `${s.name}, ${s.about}`).join('; ')}.`}>
        {lines.map((points, i) => (
          <path key={REGIONS[i][0]} className={`hill hill-${i + 1}`} data-chosen={spot?.ridge === i} d={`${whole(points)}L${width} ${height}L0 ${height}Z`} />
        ))}
        {chosen && <circle className="hill-spot" cx={chosen.at[0]} cy={chosen.at[1]} r="5" />}
        <g className="flight">
          {flight.legs.map(({ to, path }) => <path key={`${to}-${path}`} className={to === 'understand' ? 'leg leg-beside' : 'leg'} d={path} pathLength={1} />)}
          {STOPS.map((stop, i) => <StopSign key={stop.id} stop={stop} at={flight.points[i]} along={flight.along[stop.id] ?? flight.along.write_sql!} small={small} />)}
          <path className="plane plane-around" style={{ offsetPath: `path("${flight.main}")`, animationDuration: `${ROUND_TRIP}s` }} d="M14 0L-9 -9L-4 0L-9 9Z" />
        </g>
      </svg>

      <button type="button" className="says says-start" style={{ left: flight.points[0][0] - 24, top: flight.points[0][1] + 20 }} onClick={() => real && onAsk(EXAMPLE)} onPointerMove={(event) => event.stopPropagation()} onPointerEnter={() => setSpot(null)}>
        {real ? `“${EXAMPLE}”` : 'Your question'}
      </button>
      <p className="says says-end" style={{ right: width - flight.points.at(-1)![0] - 24, top: flight.points.at(-1)![1] + 20 }}>{real ? `“${LEADER} leads.”` : 'The answer'}</p>

      {chosen && (
        <div className="hill-note" style={{ left: Math.min(Math.max(chosen.at[0], 90), width - 90), top: chosen.at[1] }}>
          <strong>{formatNumber(chosen.value, { short: true, unit: '$' })}</strong>
          {chosen.name}, {timeInWords(MONTHS[spot.month])}
        </div>
      )}
      {real && !small && <p className="landscape-caption">The hills are the demo shop’s real revenue, month by month, in four regions. Click one to ask about it.</p>}
    </div>
  );
}

const PLACES: Record<Stop['label'], ['start' | 'middle' | 'end', number, number]> = { above: ['middle', 0, -34], 'above-left': ['end', -9, -26], 'above-right': ['start', 9, -26], below: ['middle', 0, 28] };
const ON_PHONES = ['write_sql', 'run_query'];

/** A stop with its name. It lights up whenever the plane comes by. */
function StopSign({ stop, at: [x, y], along, small }: { stop: Stop; at: XY; along: number; small: boolean }) {
  const [anchor, dx, dy] = PLACES[stop.label];
  const isEnd = stop.id === 'words' || stop.id === 'summarise'; // these two speak for themselves
  const named = !isEnd && (!small || ON_PHONES.includes(stop.id));
  return (
    <g className="stop">
      <circle className="stop-light" cx={x} cy={y} r={small ? 5 : 7} style={{ animationDuration: `${ROUND_TRIP}s`, animationDelay: `${along * IN_THE_AIR * ROUND_TRIP}s` }} />
      {named && <text className="stop-name" x={x + dx} y={y + dy + (small ? 17 : 0)} textAnchor={anchor}>{stop.name}</text>}
      {named && !small && <text className="stop-about" x={x + dx} y={y + dy + 17} textAnchor={anchor}>{stop.about}</text>}
    </g>
  );
}

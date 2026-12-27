import { type PointerEvent, useMemo, useState } from 'react';
import { formatNumber, timeInWords } from '../../domain/numbers';
import { useWidth } from '../../ui/useWidth';
import { layout, STOPS, whole, type XY } from '../answer/flight';
import hills from './hills.json';

const REGIONS = Object.entries(hills.regions);
const TOPS = [0.45, 0.6, 0.74, 0.86]; // where each ridge stands, from the back to the front
const SIZES = [0.33, 0.27, 0.25, 0.15];

interface Props {
  /** The hills are the numbers of the demo shop. Only then can they be asked. */
  real: boolean;
  onAsk: (question: string) => void;
}

/** What happens to a question, drawn above the shop's real revenue: one ridge per region, one step per month. */
export function Landscape({ real, onAsk }: Props) {
  const [box, width] = useWidth<HTMLDivElement>(1100);
  const height = width < 700 ? 260 : 400;
  const [spot, setSpot] = useState<{ ridge: number; month: number } | null>(null);

  const ridges = useMemo(
    () =>
      REGIONS.map(([, values], i) => {
        const most = Math.max(...values);
        return values.map((v, m) => {
          const calm = ((values[m - 1] ?? v) + 2 * v + (values[m + 1] ?? v)) / 4;
          return [(m / (values.length - 1)) * width, height * (TOPS[i] + SIZES[i] * (0.55 - calm / most))] as XY;
        });
      }),
    [width, height],
  );
  const flight = useMemo(() => layout(width, height * 0.86), [width, height]);

  const find = (event: PointerEvent) => {
    const area = event.currentTarget.getBoundingClientRect();
    const month = Math.round(((event.clientX - area.left) / area.width) * (hills.months.length - 1));
    const ridge = ridges.findLastIndex((points) => points[Math.max(0, Math.min(month, points.length - 1))][1] <= event.clientY - area.top);
    setSpot(real && ridge >= 0 && hills.months[month] ? { ridge, month } : null);
  };
  const chosen = spot && { name: REGIONS[spot.ridge][0], value: REGIONS[spot.ridge][1][spot.month], at: ridges[spot.ridge][spot.month] };

  return (
    <div className="landscape" ref={box} style={{ height }} onPointerMove={find} onPointerLeave={() => setSpot(null)} onClick={() => chosen && onAsk(`Show revenue by month for ${chosen.name}`)} data-pointing={chosen !== null}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`What happens to a question: ${STOPS.map((s) => `${s.name}, ${s.about}`).join('; ')}.`}>
        {ridges.map((points, i) => (
          <path key={REGIONS[i][0]} className={`hill hill-${i + 1}`} data-chosen={spot?.ridge === i} d={`${whole(points)}L${width} ${height}L0 ${height}Z`} />
        ))}
        {chosen && <circle className="hill-spot" cx={chosen.at[0]} cy={chosen.at[1]} r="5" />}
        <g className="flight">
          {flight.legs.map(({ to, path }) => <path key={`${to}-${path}`} className={to === 'understand' ? 'leg leg-beside' : 'leg'} d={path} pathLength={1} />)}
          {STOPS.map((stop, i) => <StopName key={stop.id} index={i} at={flight.points[i]} small={width < 700} />)}
        </g>
      </svg>
      {chosen && (
        <div className="hill-note" style={{ left: Math.min(Math.max(chosen.at[0], 90), width - 90), top: chosen.at[1] }}>
          <strong>{formatNumber(chosen.value, { short: true, unit: '$' })}</strong>
          {chosen.name}, {timeInWords(hills.months[spot.month])}
        </div>
      )}
      {real && <p className="landscape-caption">The hills are the demo shop’s real revenue, month by month, in four regions. Click one to ask about it.</p>}
    </div>
  );
}

const ANCHORS = { left: ['end', -15, -7], right: ['start', 15, -7], above: ['middle', 0, -34], below: ['middle', 0, 28], start: ['start', -4, -34], end: ['end', 4, -34] } as const;

function StopName({ index, at: [x, y], small }: { index: number; at: XY; small: boolean }) {
  const { name, about, label } = STOPS[index];
  const [anchor, dx, dy] = ANCHORS[label];
  const few = small && !['words', 'write_sql', 'run_query', 'summarise'].includes(STOPS[index].id);
  const up = small && (label === 'above' || label === 'start' || label === 'end') ? 18 : 0; // one line in place of two
  return (
    <g className="stop" style={{ animationDelay: `${0.25 + index * 0.13}s` }}>
      <circle cx={x} cy={y} r={small ? 5 : 7} />
      {!few && <text className="stop-name" x={x + dx} y={y + dy + up} textAnchor={anchor}>{name}</text>}
      {!small && <text className="stop-about" x={x + dx} y={y + dy + 17} textAnchor={anchor}>{about}</text>}
    </g>
  );
}


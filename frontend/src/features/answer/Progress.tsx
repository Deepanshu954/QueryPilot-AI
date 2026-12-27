import { useMemo } from 'react';
import type { Step } from '../../api/types';
import { useWidth } from '../../ui/useWidth';
import { layout, progressOf, STOPS } from './flight';

/** The question on its way. The line fills up as far as it has come, and two strands mean two things at once. */
export function Progress({ steps }: { steps: Step[] }) {
  const [box, width] = useWidth<HTMLDivElement>(760);
  const height = 92;
  const flight = useMemo(() => layout({ left: 20, top: 20, right: width - 20, bottom: height - 20 }), [width]);
  const states = progressOf(steps, false);
  const running = STOPS.filter((s) => states[s.id] === 'running');
  const ahead = Math.max(0, ...STOPS.filter((s) => states[s.id] !== 'waiting').map((s) => flight.along[s.id] ?? 0));
  const newest = steps.slice(-Math.max(running.length, 1)).map((s) => s.text);

  return (
    <div className="progress" ref={box}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
        {flight.legs.map(({ to, path }) => <path key={path} className="leg" data-state={states[to]} d={path} pathLength={1} />)}
        {STOPS.map((stop, i) => (
          <g key={stop.id} className="stop" data-state={states[stop.id]}>
            {states[stop.id] === 'running' && <circle className="stop-ring" cx={flight.points[i][0]} cy={flight.points[i][1]} r="6" />}
            <circle cx={flight.points[i][0]} cy={flight.points[i][1]} r="6" />
          </g>
        ))}
        <path className="plane" style={{ offsetPath: `path("${flight.main}")`, offsetDistance: `${ahead * 100}%` }} d="M11 0L-7 -7L-3 0L-7 7Z" />
      </svg>
      <p role="status">{newest.length > 0 ? newest.join(' and ').replace(/ and ([A-Z])/, (_, c: string) => ` and ${c.toLowerCase()}`) : 'Sending the question'}…</p>
    </div>
  );
}

/** The way in small, for a question that has ended. What it did not reach stays grey. */
export function SmallFlight({ steps }: { steps: Step[] }) {
  const flight = useMemo(() => layout({ left: 6, top: 5, right: 144, bottom: 27 }), []);
  const states = progressOf(steps, true);
  return (
    <svg className="small-flight" width="150" height="34" viewBox="0 0 150 34" aria-hidden="true">
      {flight.legs.map(({ to, path }) => <path key={path} className="leg" data-state={states[to]} d={path} />)}
      {STOPS.map((stop, i) => <circle key={stop.id} data-state={states[stop.id]} cx={flight.points[i][0]} cy={flight.points[i][1]} r="3" />)}
    </svg>
  );
}

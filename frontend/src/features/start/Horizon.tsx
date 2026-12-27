import { whole } from '../answer/flight';
import { ridges } from './ridges';

const [WIDTH, HEIGHT] = [1200, 130];
const PATHS = ridges(WIDTH, HEIGHT * 1.15).slice(0, 3).map((points) => `${whole(points)}L${WIDTH} ${HEIGHT}L0 ${HEIGHT}Z`);

/** The hills of the start page, far away, below a conversation. */
export function Horizon() {
  return (
    <svg className="horizon" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
      {PATHS.map((path, i) => <path key={path} className={`hill hill-${i + 1}`} d={path} />)}
    </svg>
  );
}

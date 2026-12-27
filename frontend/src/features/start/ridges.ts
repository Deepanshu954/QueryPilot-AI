import type { XY } from '../answer/flight';
import hills from './hills.json';

/** The demo shop's revenue by month in each region. A test on the server compares it with the database. */
export const REGIONS = Object.entries(hills.regions);
export const MONTHS = hills.months;

const TOPS = [0.5, 0.64, 0.77, 0.88]; // where each ridge stands, from the back to the front
const SIZES = [0.33, 0.27, 0.25, 0.15];

/** One line of points per region. Neighbouring months are blended a little, so that they look like hills. */
export function ridges(width: number, height: number): XY[][] {
  return REGIONS.map(([, values], i) => {
    const most = Math.max(...values);
    return values.map((v, m) => {
      const calm = ((values[m - 1] ?? v) + 2 * v + (values[m + 1] ?? v)) / 4;
      return [(m / (values.length - 1)) * width, height * (TOPS[i] + SIZES[i] * (0.55 - calm / most))];
    });
  });
}

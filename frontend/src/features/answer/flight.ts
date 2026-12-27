import type { Station, Step } from '../../api/types';

/**
 * The way of a question as a flight. It takes off from plain words, climbs over tables and SQL to the database,
 * and lands as plain words again: the higher, the further away from everyday language.
 */
export type StopId = Station | 'words';
export interface Stop {
  id: StopId;
  name: string;
  about: string;
  /** Where it stands, as a part of the width and of the height. */
  at: [number, number];
  /** On which side its name has room: the way goes up on the left of the picture and down on the right. */
  label: 'above' | 'above-left' | 'above-right' | 'below';
}

export const STOPS: Stop[] = [
  { id: 'words', name: 'Your words', about: 'plain English', at: [0, 1], label: 'below' },
  { id: 'find_tables', name: 'Tables', about: 'which ones could fit', at: [0.165, 0.48], label: 'above-left' },
  { id: 'write_sql', name: 'SQL', about: 'written by the AI', at: [0.33, 0.13], label: 'above-left' },
  { id: 'understand', name: 'Clear?', about: 'if not, it asks back', at: [0.36, 0.43], label: 'below' },
  { id: 'check_sql', name: 'Check', about: 'may this run?', at: [0.5, 0.04], label: 'above' },
  { id: 'run_query', name: 'Database', about: 'read, never changed', at: [0.67, 0], label: 'above' },
  { id: 'analyse', name: 'Numbers', about: 'what stands out', at: [0.84, 0.36], label: 'above-right' },
  { id: 'summarise', name: 'Answer', about: 'words and a chart', at: [1, 1], label: 'below' },
];
const MAIN: StopId[] = ['words', 'find_tables', 'write_sql', 'check_sql', 'run_query', 'analyse', 'summarise'];
const BESIDE: StopId[] = ['find_tables', 'understand', 'check_sql']; // happens at the same time

export type XY = [number, number];
const round = (n: number) => Math.round(n * 10) / 10;

/** The two control points between b and c, for a curve that also looks at its neighbours. */
function controls(points: XY[], i: number): [XY, XY] {
  const [a, b, c, d] = [points[Math.max(i - 1, 0)], points[i], points[i + 1], points[Math.min(i + 2, points.length - 1)]];
  const k = 0.17;
  return [[b[0] + (c[0] - a[0]) * k, b[1] + (c[1] - a[1]) * k], [c[0] - (d[0] - b[0]) * k, c[1] - (d[1] - b[1]) * k]];
}

/** A smooth curve through all points, one piece per pair. */
export function curve(points: XY[]): string[] {
  return points.slice(0, -1).map((from, i) => {
    const [one, two] = controls(points, i);
    return `M${from.map(round).join(' ')}C${one.map(round).join(' ')} ${two.map(round).join(' ')} ${points[i + 1].map(round).join(' ')}`;
  });
}

/** The whole curve in one piece. */
export const whole = (points: XY[]) => curve(points).map((piece, i) => (i === 0 ? piece : piece.slice(piece.indexOf('C')))).join('');

/** How far along the curve each point lies, from 0 to 1. */
export function fractions(points: XY[]): number[] {
  const lengths = [0];
  for (let i = 0; i < points.length - 1; i += 1) {
    const [one, two] = controls(points, i);
    let [before, length] = [points[i], 0];
    for (let step = 1; step <= 24; step += 1) {
      const t = step / 24;
      const here = [0, 1].map((k) => (1 - t) ** 3 * points[i][k] + 3 * (1 - t) ** 2 * t * one[k] + 3 * (1 - t) * t ** 2 * two[k] + t ** 3 * points[i + 1][k]) as XY;
      length += Math.hypot(here[0] - before[0], here[1] - before[1]);
      before = here;
    }
    lengths.push(lengths[i] + length);
  }
  return lengths.map((l) => l / (lengths.at(-1) || 1));
}

export interface Flight {
  points: XY[];
  /** Pieces of the way, each with the stop it leads to. */
  legs: { to: StopId; path: string }[];
  /** The main way in one piece, and how far along it every stop is. */
  main: string;
  along: Partial<Record<StopId, number>>;
}

/** Lays the flight into a box. The points stay inside of its edges. */
export function layout({ left = 0, top = 0, right, bottom }: { left?: number; top?: number; right: number; bottom: number }): Flight {
  const points = STOPS.map(({ at }) => [round(left + at[0] * (right - left)), round(top + at[1] * (bottom - top))] as XY);
  const where = (ids: StopId[]) => ids.map((id) => points[STOPS.findIndex((s) => s.id === id)]);
  const legs = [MAIN, BESIDE].flatMap((ids) => curve(where(ids)).map((path, i) => ({ to: ids[i + 1], path })));
  const along = fractions(where(MAIN));
  return { points, legs, main: whole(where(MAIN)), along: Object.fromEntries(MAIN.map((id, i) => [id, along[i]])) };
}

export type StopState = 'done' | 'running' | 'waiting';

/** Which stops are behind the question, and which ones it is at. */
export function progressOf(steps: Step[], finished: boolean): Record<StopId, StopState> {
  const progress = Object.fromEntries(STOPS.map((s) => [s.id, 'waiting'])) as Record<StopId, StopState>;
  progress.words = 'done';
  const order = STOPS.map((s) => s.id);
  for (const { station } of steps) {
    const beside = station === 'understand' || station === 'write_sql';
    for (const id of order) {
      // A new step means that the ones before are done, except the one that runs beside it.
      if (progress[id] === 'running' && !(beside && (id === 'understand' || id === 'write_sql') && id !== station)) progress[id] = 'done';
      // Going back to an earlier stop: what lay behind it has to be done again.
      if (progress[id] === 'done' && order.indexOf(id) > order.indexOf(station) && !(beside && id === 'understand')) progress[id] = 'waiting';
    }
    progress[station] = 'running';
  }
  if (finished) for (const id of order) if (progress[id] === 'running') progress[id] = 'done';
  return progress;
}

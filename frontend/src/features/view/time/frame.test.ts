import { describe, expect, it } from 'vitest';
import { Frame } from './frame';

const LABELS = ['2026-01', '2026-02', '2026-03', '2026-04', '2026-05'];
const frame = (values: number[], more = {}) => new Frame(LABELS, values, '$', { width: 600, height: 300, ...more });

describe('the frame of a chart over time', () => {
  it('starts at zero when the values are not far from it', () => {
    expect(frame([20, 100]).ticks[0].value).toBe(0);
    expect(frame([90, 100]).ticks[0].value).toBeGreaterThan(0); // a small change would look like none
    expect(frame([90, 100], { columns: true }).ticks[0].value).toBe(0); // a cut column would lie
    expect(frame([-50, 100]).ticks[0].value).toBeLessThan(0);
  });

  it('places high values higher and late times further right', () => {
    const f = frame([0, 100]);
    expect(f.y(100)).toBeLessThan(f.y(0));
    expect(f.x(4)).toBeGreaterThan(f.x(0));
    expect(f.x(0)).toBeGreaterThanOrEqual(f.left);
    expect(f.x(4)).toBeLessThanOrEqual(600 - f.right);
  });

  it('finds the point below a finger', () => {
    for (const more of [{}, { columns: true }]) {
      const f = frame([0, 100], more);
      for (const i of [0, 2, 4]) expect(f.indexAt(f.x(i) + 3)).toBe(i);
      expect(f.indexAt(-100)).toBe(0);
      expect(f.indexAt(9999)).toBe(4);
    }
  });

  it('names a year only where it begins', () => {
    const months = Array.from({ length: 24 }, (_, i) => `${2025 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, '0')}`);
    const names = new Frame(months, [0, 1], null, { width: 900, height: 300 }).timeNames(true);
    expect(names.filter((n) => n.year)).toHaveLength(2);
    expect(names[0]).toMatchObject({ name: 'Jan', year: '2025' });
    expect(names.length).toBeLessThan(20); // no room for all of them
  });

  it('names lines at their ends only when the names do not touch', () => {
    const line = (name: string, last: number) => ({ name, values: [1, 2, 3, 4, last] });
    const f = frame([0, 100]);
    expect(f.endNames([line('a', 10), line('b', 90)])!.map((e) => e.name)).toEqual(['b', 'a']); // from top to bottom
    expect(f.endNames([line('a', 50), line('b', 51)])).toBeNull();
  });

  it('has room for the year, also when it is small', () => {
    const small = new Frame(LABELS, [0, 1], null, { width: 300, height: 160, small: true });
    expect(small.height - small.floor).toBeGreaterThanOrEqual(40);
    expect(small.timeNames(true)[0].year).toBe('2026');
  });

  it('can share a scale with other charts', () => {
    expect(frame([1, 2], { range: [0, 1000] }).ticks.at(-1)!.value).toBe(1000);
  });
});

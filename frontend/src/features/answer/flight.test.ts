import { describe, expect, it } from 'vitest';
import type { Step } from '../../api/types';
import { curve, fractions, layout, progressOf, STOPS } from './flight';

const step = (station: Step['station'], at = 0): Step => ({ station, text: station, at });

describe('the flight profile', () => {
  it('climbs from your words to the database and comes down to the answer', () => {
    const { points } = layout({ left: 20, top: 30, right: 980, bottom: 370 });
    const height = (id: string) => 400 - points[STOPS.findIndex((s) => s.id === id)][1];
    expect(height('words')).toBeLessThan(height('find_tables'));
    expect(height('find_tables')).toBeLessThan(height('write_sql'));
    expect(height('run_query')).toBe(Math.max(...points.map(([, y]) => 400 - y)));
    expect(height('summarise')).toBe(height('words'));
    expect(points.every(([x, y]) => x >= 20 && x <= 980 && y >= 30 && y <= 370)).toBe(true);
  });

  it('is one smooth curve through all stops', () => {
    const pieces = curve([[0, 0], [10, 10], [20, 0]]);
    expect(pieces).toHaveLength(2);
    expect(pieces[0]).toMatch(/^M0 0C.* 10 10$/);
    expect(pieces[1]).toMatch(/^M10 10C.* 20 0$/);
  });

  it('knows how far along the way every stop is', () => {
    const along = fractions([[0, 0], [10, 0], [40, 0]]);
    expect(along[0]).toBe(0);
    expect(along[1]).toBeCloseTo(0.25, 1);
    expect(along[2]).toBe(1);
  });
});

describe('progress', () => {
  it('shows both steps that happen side by side', () => {
    const progress = progressOf([step('find_tables'), step('understand'), step('write_sql')], false);
    expect(progress).toMatchObject({ words: 'done', find_tables: 'done', understand: 'running', write_sql: 'running', check_sql: 'waiting' });
  });

  it('goes back when a query has to be written again', () => {
    const steps = ['find_tables', 'understand', 'write_sql', 'check_sql', 'run_query', 'write_sql'].map((s) => step(s as Step['station']));
    expect(progressOf(steps, false)).toMatchObject({ understand: 'done', write_sql: 'running', check_sql: 'waiting', run_query: 'waiting' });
  });

  it('ends where the question ended', () => {
    expect(progressOf([step('find_tables'), step('summarise')], true)).toMatchObject({ find_tables: 'done', run_query: 'waiting', summarise: 'done' });
  });
});

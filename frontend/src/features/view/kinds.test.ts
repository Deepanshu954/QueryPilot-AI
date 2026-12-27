import { describe, expect, it } from 'vitest';
import type { Answer } from '../../api/types';
import { startView } from '../../domain/view';
import { Result } from '../../domain/result';
import { column, months, REGIONS, table } from '../../test/samples';
import { best, type ChartKind, fitting, KINDS } from './kinds';

const context = (answer: Answer) => {
  const result = new Result(answer.result!);
  return { result, view: startView(result), answer };
};
const ids = (answer: Answer) => fitting(context(answer)).map((k) => k.id);
const words = (count: number, more = {}) => ({ result: table([column('name', 'text'), column('n', 'number', more)], Array.from({ length: count }, (_, i) => [`n${i}`, i])) });

describe('which charts fit', () => {
  it('compares groups with bars, and offers shares of a whole', () => {
    expect(ids(REGIONS)).toEqual(['bars', 'shares', 'table']);
    expect(best(context(REGIONS)).id).toBe('bars');
  });

  it('draws a line over time', () => {
    expect(ids({ result: months(12) })).toEqual(['line', 'bars', 'table']);
    expect(best(context({ result: months(12) })).id).toBe('line');
    expect(best(context({ result: months(2) })).id).toBe('bars'); // two points are no line
  });

  it('has no shares of averages, of losses, or of many parts', () => {
    expect(ids(words(4, { adds_up: false }))).not.toContain('shares');
    expect(ids({ result: table([column('a', 'text'), column('n')], [['x', -1], ['y', 2]]) })).not.toContain('shares');
    expect(ids(words(12))).not.toContain('shares');
  });

  it('shows one row as numbers, and records as a table', () => {
    expect(ids({ result: table([column('revenue', 'number', { total: 5 })], [[5]]) })).toEqual(['number', 'table']);
    expect(best(context({ result: table([column('id', 'id'), column('date', 'time'), column('revenue')], [[1, '2026-01-01', 5], [2, '2026-01-02', 6], [3, '2026-01-03', 7]]) })).id).toBe('table');
    expect(ids({ result: table([column('name', 'text')], [['a'], ['b']]) })).toEqual(['table']);
  });

  it('listens to the AI when its idea fits, and not when it does not', () => {
    expect(best(context({ ...REGIONS, chart: 'shares' })).id).toBe('shares');
    expect(best(context({ ...REGIONS, chart: 'table' })).id).toBe('table');
    expect(best(context({ ...REGIONS, chart: 'line' })).id).toBe('bars');
  });

  it('puts a forecast first when there is one', () => {
    const forecast = { past: [], future: [] } as unknown as NonNullable<Answer['forecast']>;
    expect(best(context({ result: months(12), forecast })).id).toBe('forecast');
  });

  it('can be taught a new kind', () => {
    const funnel: ChartKind = { id: 'funnel', label: 'Funnel', fit: () => 99, Draw: () => null };
    expect(best(context(REGIONS), [...KINDS, funnel]).id).toBe('funnel');
  });
});

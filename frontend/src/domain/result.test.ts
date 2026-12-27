import { describe, expect, it } from 'vitest';
import { REGIONS, column, months, table } from '../test/samples';
import { Result } from './result';
import { choices, startView } from './view';

const view = (t: Parameters<typeof table>[0], rows: Parameters<typeof table>[1]) => startView(new Result(table(t, rows)));

describe('the first look at a result', () => {
  it('puts the time across and the number up', () => {
    expect(startView(new Result(months(5)))).toEqual({ x: 'month', y: 'revenue', split: null });
  });

  it('splits by a second column with a few words', () => {
    const rows = [['2026-01', 'North', 1], ['2026-01', 'South', 2], ['2026-02', 'North', 3], ['2026-02', 'South', 4]];
    expect(view([column('month', 'time'), column('region', 'text'), column('revenue')], rows)).toEqual({ x: 'month', y: 'revenue', split: 'region' });
    expect(view([column('category', 'text'), column('region', 'text'), column('revenue')], [['a', 'North', 1], ['a', 'South', 1], ['b', 'North', 2]])).toEqual({ x: 'category', y: 'revenue', split: 'region' });
  });

  it('does not split when there is only one row per label', () => {
    expect(view([column('name', 'text'), column('city', 'text'), column('visitors')], [['a', 'x', 1], ['b', 'y', 2]]).split).toBeNull();
  });

  it('sees that a small whole number is a group and not a result', () => {
    const days = [1, 2, 3].flatMap((day) => ['2026-01', '2026-02', '2026-03'].map((month) => [month, day, day * 1000]));
    const columns = [column('month', 'time'), column('weekday', 'number', { adds_up: false }), column('revenue', 'number', { unit: '$' })];
    expect(view(columns, days)).toEqual({ x: 'month', y: 'revenue', split: 'weekday' });
    const offered = choices(new Result(table(columns, days)));
    expect([offered.y, offered.split]).toEqual([['revenue'], ['weekday']]);
    // One row per month: then the small number is what was asked for.
    expect(view([column('month', 'time'), column('stars', 'number', { adds_up: false }), column('reviews')], [['2026-01', 4, 10], ['2026-02', 5, 12]])).toMatchObject({ y: 'stars', split: null });
  });

  it('takes a name before an id, and works without any number', () => {
    expect(view([column('product_id', 'id'), column('name', 'text'), column('price')], [[1, 'a', 5], [2, 'b', 6]])).toMatchObject({ x: 'name', y: 'price' });
    expect(view([column('name', 'text')], [['a']])).toEqual({ x: 'name', y: null, split: null });
  });
});

describe('what a chart draws', () => {
  const result = new Result(REGIONS.result!);

  it('puts rows with the same label together', () => {
    const twice = new Result(table([column('region', 'text'), column('revenue')], [['North', 1], ['South', 5], ['North', 2]]));
    expect(twice.chart({ x: 'region', y: 'revenue', split: null }).labels).toEqual(['North', 'South']);
    expect(twice.chart({ x: 'region', y: 'revenue', split: null }).lines[0].values).toEqual([3, 5]);
  });

  it('never adds up averages', () => {
    const averages = new Result(table([column('region', 'text'), column('price', 'number', { adds_up: false })], [['North', 1], ['North', 3]]));
    expect(averages.chart({ x: 'region', y: 'price', split: null }).lines[0].values).toEqual([2]);
  });

  it('puts times and numbers in order, and leaves words as they are', () => {
    const times = new Result(table([column('month', 'time'), column('n')], [['2026-02', 2], ['2026-01', 1]]));
    expect(times.chart({ x: 'month', y: 'n', split: null }).labels).toEqual(['2026-01', '2026-02']);
    const numbers = new Result(table([column('age', 'number'), column('n')], [[10, 1], [9, 1]]));
    expect(numbers.chart({ x: 'age', y: 'n', split: null }).labels).toEqual(['9', '10']);
    expect(result.chart({ x: 'region', y: 'revenue', split: null }).labels).toEqual(['Europe', 'North America']);
  });

  it('keeps an empty place where a value is missing', () => {
    const gaps = new Result(table([column('month', 'time'), column('region', 'text'), column('n')], [['2026-01', 'a', 1], ['2026-02', 'b', 2]]));
    expect(gaps.chart({ x: 'month', y: 'n', split: 'region' }).lines).toEqual([{ name: 'a', values: [1, null] }, { name: 'b', values: [null, 2] }]);
  });

  it('puts the smallest of many lines together as “others”', () => {
    const rows = Array.from({ length: 16 }, (_, i) => [`2026-0${1 + (i % 2)}`, `r${Math.floor(i / 2)}`, i + 1]);
    const chart = new Result(table([column('month', 'time'), column('region', 'text'), column('n')], rows)).chart({ x: 'month', y: 'n', split: 'region' });
    expect(chart.lines.map((l) => l.name)).toEqual(['r7', 'r6', 'r5', 'r4', 'r3', '3 others']);
    expect(chart.lines[5].values).toEqual([1 + 3 + 5, 2 + 4 + 6]);
  });

  it('calls an empty label empty', () => {
    expect(new Result(table([column('region', 'text'), column('n')], [[null, 1]])).chart({ x: 'region', y: 'n', split: null }).labels).toEqual(['(empty)']);
  });
});

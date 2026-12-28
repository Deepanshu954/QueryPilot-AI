import { describe, expect, it } from 'vitest';
import { formatNumber, inWords, nameOfTotal, niceTicks, shortTime, timeInWords } from './numbers';

describe('numbers', () => {
  it('are written in full or short, with their unit', () => {
    expect(formatNumber(1234567.891)).toBe('1,234,567.89');
    expect(formatNumber(1234567, { short: true, unit: '$' })).toBe('$1.2M');
    expect(formatNumber(-1500, { unit: '$' })).toBe('-$1,500');
    expect(formatNumber(999, { short: true })).toBe('999');
    expect(formatNumber(0.12345)).toBe('0.123');
    expect(formatNumber(9950, { short: true })).toBe('9,950');
  });

  it('get round ticks that include zero when they should', () => {
    expect(niceTicks(0, 12_412_440)).toEqual([0, 5_000_000, 10_000_000, 15_000_000]);
    expect(niceTicks(96, 105)).toEqual([95, 100, 105]);
    expect(niceTicks(-20, 30)).toEqual([-20, 0, 20, 40]);
    expect(niceTicks(5, 5)).toEqual([4, 5, 6]);
  });
});

describe('times', () => {
  it('are short on an axis and complete in a sentence', () => {
    expect(shortTime('2026-03')).toBe('Mar 2026');
    expect(shortTime('2026-03-09')).toBe('9 Mar 2026');
    expect(shortTime('2026-03-01', true)).toBe('Mar 2026');
    expect(shortTime('2026')).toBe('2026');
    expect(shortTime('Q1')).toBe('Q1');
    expect(timeInWords('2026-03')).toBe('March 2026');
    expect(timeInWords('2026-03-09T10:30:00')).toBe('9 March 2026, 10:30');
  });
});

it('names of columns become words', () => {
  expect(inWords('total_revenue')).toBe('total revenue');
  expect(inWords('orderDate')).toBe('order date');
  expect(inWords('COUNT(*)')).toBe('COUNT(*)');
});

it('says once that a number is a total', () => {
  expect(nameOfTotal('revenue')).toBe('revenue in total');
  expect(nameOfTotal('total_revenue')).toBe('total revenue');
  expect(nameOfTotal('RevenueTotal')).toBe('revenue total');
  expect(nameOfTotal('sum_of_sales')).toBe('sum of sales');
});

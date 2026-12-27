import { describe, expect, it } from 'vitest';
import type { TableInfo } from '../api/types';
import { lookCloser } from './closer';

const tables: TableInfo[] = [
  { name: 'products', about: '', columns: [{ name: 'name', type: 'TEXT', about: '' }, { name: 'price', type: 'REAL', about: '' }] },
  { name: 'sales', about: '', columns: [{ name: 'id', type: 'INTEGER', about: '' }, { name: 'date', type: 'TEXT', about: '' }, { name: 'region', type: 'TEXT', about: '' }, { name: 'revenue', type: 'REAL', about: '' }, { name: 'category', type: 'VARCHAR(20)', about: '' }] },
];

describe('looking closer', () => {
  it('asks for the same number, for one name only', () => {
    expect(lookCloser({ x: 'region', y: 'revenue', split: null }, 'Europe', { inTime: false, wholeMonths: false }, tables)).toEqual(['Show revenue by month for region Europe', 'Show revenue by category for region Europe']);
  });

  it('asks what a point in time was made of', () => {
    expect(lookCloser({ x: 'month', y: 'total_revenue', split: null }, '2026-03', { inTime: true, wholeMonths: true }, tables)).toEqual(['Show total revenue by region in March 2026', 'Show total revenue by category in March 2026']);
  });

  it('has an idea even when nothing is known about the tables', () => {
    expect(lookCloser({ x: 'city', y: 'people', split: null }, 'Pune', { inTime: false, wholeMonths: false }, [])).toEqual(['Show all records for city Pune']);
  });
});

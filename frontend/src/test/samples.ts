import type { Answer, Cell, Column, Table } from '../api/types';

export const column = (name: string, kind: Column['kind'] = 'number', more: Partial<Column> = {}): Column => ({ name, kind, adds_up: kind === 'number', unit: null, total: null, ...more });
export const table = (columns: Column[], rows: Cell[][], more = false): Table => ({ columns, rows, more });

export const REGIONS: Answer = {
  question: 'Show revenue by region',
  answer: 'North America leads.',
  sql: 'SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region',
  meaning: 'The revenue of all sales per region.',
  plan: '- add up the revenue',
  chart: 'bars',
  database: 'Demo shop',
  result: table([column('region', 'text'), column('revenue', 'number', { unit: '$', total: 500 })], [['Europe', 200], ['North America', 300]]),
  findings: [],
  forecast: null,
  can: { forecast: false, drivers: true },
  next: [{ text: 'Show revenue by month', shows: 'line' }],
  problem: null,
};

const month = (i: number) => `${2024 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, '0')}`;
export const months = (count: number, value = (i: number) => 100 + i): Table => table([column('month', 'time'), column('revenue', 'number', { unit: '$' })], Array.from({ length: count }, (_, i) => [month(i), value(i)]));

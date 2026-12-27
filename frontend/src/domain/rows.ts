import type { Cell } from '../api/types';

export type Direction = 'up' | 'down';

const words = new Intl.Collator('en', { sensitivity: 'base', numeric: true });

/** A sorted copy. Empty cells go last, whichever way it is sorted. */
export function sortRows(rows: Cell[][], column: number, direction: Direction): Cell[][] {
  const sign = direction === 'up' ? 1 : -1;
  return [...rows].sort((a, b) => {
    const [x, y] = [a[column], b[column]];
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    return sign * (typeof x === 'number' && typeof y === 'number' ? x - y : words.compare(String(x), String(y)));
  });
}

/** The rows that contain a text anywhere. */
export function filterRows(rows: Cell[][], wanted: string): Cell[][] {
  const text = wanted.trim().toLowerCase();
  return text ? rows.filter((row) => row.some((cell) => cell !== null && String(cell).toLowerCase().includes(text))) : rows;
}

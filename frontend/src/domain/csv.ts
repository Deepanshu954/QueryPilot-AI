import type { Cell, Table } from '../api/types';

function csvCell(value: Cell): string {
  if (value === null) return '';
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  let text = typeof value === 'object' ? JSON.stringify(value) : value;
  // A spreadsheet would run a text that starts like a formula.
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export const toCsv = (table: Table) => [table.columns.map((c) => c.name), ...table.rows].map((row) => row.map(csvCell).join(',')).join('\r\n');

import { describe, expect, it } from 'vitest';
import { filterRows, sortRows } from './rows';
import { toCsv } from './csv';
import { column, table } from '../test/samples';

const rows = [['b', 10, '2026-01'], ['a', 9, null], ['C', null, '2025-12']];

describe('rows', () => {
  it('are sorted by number, word and time, and what is empty goes last', () => {
    expect(sortRows(rows, 1, 'up').map((r) => r[1])).toEqual([9, 10, null]);
    expect(sortRows(rows, 1, 'down').map((r) => r[1])).toEqual([10, 9, null]);
    expect(sortRows(rows, 0, 'up').map((r) => r[0])).toEqual(['a', 'b', 'C']);
    expect(sortRows(rows, 2, 'up').map((r) => r[2])).toEqual(['2025-12', '2026-01', null]);
    expect(rows[0][0]).toBe('b'); // the original stays as it is
  });

  it('are found by any word in them', () => {
    expect(filterRows(rows, '2026')).toEqual([rows[0]]);
    expect(filterRows(rows, ' c ')).toEqual([rows[2]]);
    expect(filterRows(rows, '')).toEqual(rows);
  });
});

describe('a CSV file', () => {
  it('has headings, and quotes what needs them', () => {
    expect(toCsv(table([column('a, b', 'text'), column('n')], [['x "y"', 1.5], [null, null], ['two\nlines', 2]]))).toBe('"a, b",n\r\n"x ""y""",1.5\r\n,\r\n"two\nlines",2');
  });

  it('never runs a formula', () => {
    expect(toCsv(table([column('a', 'text')], [['=HYPERLINK("x")'], ['+1'], ['-x'], ['@x']]))).toBe('a\r\n"\'=HYPERLINK(""x"")"\r\n\'+1\r\n\'-x\r\n\'@x');
  });
});

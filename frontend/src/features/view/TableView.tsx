import { ArrowDown, ArrowUp, ChevronsUpDown, Search } from 'lucide-react';
import { useMemo, useState } from 'react';
import type { Cell, Column } from '../../api/types';
import { count, formatNumber } from '../../domain/numbers';
import { type Direction, filterRows, sortRows } from '../../domain/rows';

const FIRST = 25;
const MORE = 100;
const LONG = 44; // letters; such a text may take several lines

function Value({ value, column }: { value: Cell; column: Column }) {
  if (value === null) return <span className="nothing">empty</span>;
  // An id or a year is a name made of digits, so only real numbers get separators.
  if (typeof value === 'number' && column.kind === 'number') return formatNumber(value, { unit: column.unit });
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

interface Props {
  columns: Column[];
  rows: Cell[][];
  /** What the column means, shown when somebody points at its name. */
  about?: (name: string) => string | undefined;
}

/** Rows that can be sorted by every column and searched. */
export function TableView({ columns, rows, about }: Props) {
  const [sorted, setSorted] = useState<{ column: number; direction: Direction } | null>(null);
  const [wanted, setWanted] = useState('');
  const [shown, setShown] = useState(FIRST);
  const found = useMemo(() => filterRows(rows, wanted), [rows, wanted]);
  const list = useMemo(() => (sorted ? sortRows(found, sorted.column, sorted.direction) : found), [found, sorted]);

  // First the way that is more useful, then the other one, then as it was.
  const sortBy = (column: number) => {
    const first: Direction = columns[column].kind === 'number' ? 'down' : 'up';
    setSorted((now) => (now?.column !== column ? { column, direction: first } : now.direction === first ? { column, direction: first === 'up' ? 'down' : 'up' } : null));
  };

  return (
    <div className="table-view">
      {rows.length > 10 && (
        <label className="search">
          <Search size={16} /> <span className="unseen">Search in the rows</span>
          <input type="search" value={wanted} placeholder="Search in the rows" onChange={(event) => { setWanted(event.target.value); setShown(FIRST); }} />
          {wanted && <span className="hint">{count(found.length, 'row')}</span>}
        </label>
      )}
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Rows">
        <table>
          <thead>
            <tr>
              {columns.map((c, i) => {
                const direction = sorted?.column === i ? sorted.direction : null;
                return (
                  <th key={c.name} data-kind={c.kind} aria-sort={direction === 'up' ? 'ascending' : direction === 'down' ? 'descending' : 'none'}>
                    <button type="button" title={about?.(c.name)} onClick={() => sortBy(i)}>{c.name} {direction === 'up' ? <ArrowUp size={14} /> : direction === 'down' ? <ArrowDown size={14} /> : <ChevronsUpDown size={14} className="unsorted" />}</button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {list.slice(0, shown).map((row, i) => <tr key={i}>{row.map((value, k) => <td key={columns[k].name} data-kind={columns[k].kind} data-long={typeof value === 'string' && value.length > LONG}><Value value={value} column={columns[k]} /></td>)}</tr>)}
          </tbody>
        </table>
        {list.length === 0 && <p className="hint nothing-found">No row contains “{wanted}”.</p>}
      </div>
      {list.length > shown && <button type="button" className="link more" onClick={() => setShown(shown + MORE)}>Show {Math.min(MORE, list.length - shown)} more of {list.length.toLocaleString('en-US')}</button>}
    </div>
  );
}

import { useState } from 'react';
import { Download } from 'lucide-react';
import { downloadCsv } from '../lib/csv';

const FIRST = 50;

function show(value, kind) {
  if (value === null || value === undefined) return <span className="null">NULL</span>;
  if (typeof value === 'object') return JSON.stringify(value);
  // An id or a year is a name made of digits, so only real numbers get separators.
  return kind === 'number' && typeof value === 'number' ? value.toLocaleString('en-US', { maximumFractionDigits: 6 }) : String(value);
}

export function Rows({ names, rows, columns = [] }) {
  const kinds = Object.fromEntries(columns.map((c) => [c.name, c.kind]));
  return (
    <table className="data-table">
      <thead>
        <tr>{names.map((name) => <th key={name}>{name}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((row, i) => (
          <tr key={i}>{names.map((name) => <td key={name} className={typeof row[name] === 'number' ? 'number' : undefined}>{show(row[name], kinds[name])}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

/** The rows of an answer. `cut` says that the database has more than the page got. */
export default function DataTable({ rows, columns, cut }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, FIRST);
  const count = rows.length.toLocaleString('en-US');

  return (
    <div className="glass-panel table-panel">
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Result">
        <Rows names={Object.keys(rows[0])} rows={shown} columns={columns} />
      </div>
      <div className="table-foot">
        <span>
          {shown.length < rows.length ? `Showing ${shown.length} of ${cut ? 'the first ' : ''}${count} rows` : `${cut ? 'The first ' : ''}${count} ${rows.length === 1 ? 'row' : 'rows'}`}
          {cut && '. The database has more: ask for totals or a shorter period to see all of it.'}
        </span>
        <span className="table-actions">
          {shown.length < rows.length && <button className="link-button" onClick={() => setAll(true)}>Show all {count}</button>}
          <button className="link-button" onClick={() => downloadCsv(rows)}><Download size={14} /> Download CSV</button>
        </span>
      </div>
    </div>
  );
}

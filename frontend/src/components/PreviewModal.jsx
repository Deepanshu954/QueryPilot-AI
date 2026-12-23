import { useEffect, useState } from 'react';
import { request } from '../lib/api';
import { Rows } from './DataTable';
import Modal from './Modal';

/** The first 100 rows of every table of a database. */
export default function PreviewModal({ source, onClose }) {
  const [table, setTable] = useState(source.tables[0]);
  const [result, setResult] = useState(null); // { table, data } or { table, error }

  useEffect(() => {
    let current = true; // the answer for a table that is no longer selected is ignored
    request(`/api/preview?${new URLSearchParams({ source: source.name, ...(table && { table }) })}`)
      .then((data) => current && setResult({ table, data }))
      .catch((error) => current && setResult({ table, error: error.message }));
    return () => { current = false; };
  }, [source.name, table]);

  const ready = result?.table === table ? result : null;
  return (
    <Modal title={`Data Preview: ${source.name}`} onClose={onClose} size="large">
      <div className="preview">
        <div className="preview-tables" aria-label="Tables">
          {source.tables.map((name) => <button key={name} className={name === table ? 'active' : ''} aria-pressed={name === table} onClick={() => setTable(name)}>{name}</button>)}
        </div>
        <div className="preview-rows" tabIndex={0} role="region" aria-label={`Rows of ${table ?? source.name}`}>
          {!ready && <p className="empty">Loading…</p>}
          {ready?.error && <p className="empty problem" role="alert">{ready.error}</p>}
          {ready?.data && (ready.data.rows.length > 0 ? <Rows names={ready.data.columns} rows={ready.data.rows} /> : <p className="empty">This table is empty.</p>)}
          {ready?.data?.cut && <p className="empty">These are the first 100 rows.</p>}
        </div>
      </div>
    </Modal>
  );
}

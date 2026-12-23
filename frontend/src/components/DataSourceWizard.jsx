import { useState } from 'react';
import { CheckCircle, Loader2 } from 'lucide-react';
import { request } from '../lib/api';
import Modal from './Modal';

const KINDS = {
  PostgreSQL: { address: 'postgresql://user:password@localhost:5432/name' },
  MySQL: { address: 'mysql://user:password@localhost:3306/name' },
  SQLite: { address: 'sqlite:///folder/file.db' },
  'SQL Server': { address: 'mssql+pyodbc://user:password@localhost/name?driver=ODBC+Driver+18+for+SQL+Server', needs: 'pyodbc' },
  Snowflake: { address: 'snowflake://user:password@account/name', needs: 'snowflake-sqlalchemy' },
  BigQuery: { address: 'bigquery://project-id', needs: 'sqlalchemy-bigquery' },
};

export default function DataSourceWizard({ onClose, onConnected }) {
  const [kind, setKind] = useState(null);
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [found, setFound] = useState(null);

  const connect = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      setFound(await request('/api/sources', { method: 'POST', body: { name, source_type: kind, connection_string: address } }));
      onConnected();
    } catch (problem) {
      setError(problem.message);
    }
    setBusy(false);
  };

  return (
    <Modal title="Connect a database" onClose={onClose}>
      {found ? (
        <div className="modal-body">
          <div className="success">
            <h4><CheckCircle size={20} /> {found.name} is connected</h4>
            <p>{found.tables.length} {found.tables.length === 1 ? 'table' : 'tables'} with {found.columns} columns: {found.tables.slice(0, 8).join(', ')}{found.tables.length > 8 && ' and more'}.</p>
            <p>The AI sees the names of tables and columns. It can only read.</p>
          </div>
          <button className="btn btn-primary wide" onClick={onClose}>Start asking</button>
        </div>
      ) : !kind ? (
        <div className="modal-body">
          <p>Which kind of database is it?</p>
          <div className="kinds">
            {Object.entries(KINDS).map(([label, { needs }]) => (
              <button key={label} onClick={() => setKind(label)}>{label}{needs && <small>needs {needs} on the server</small>}</button>
            ))}
          </div>
        </div>
      ) : (
        <form className="modal-body" onSubmit={connect}>
          <div>
            <label htmlFor="db-name">Name</label>
            <input id="db-name" className="text-input" placeholder="e.g. Shop" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <label htmlFor="db-address">Address</label>
            <input id="db-address" className="text-input" placeholder={KINDS[kind].address} autoComplete="off" spellCheck={false} value={address} onChange={(e) => setAddress(e.target.value)} />
            <small>The address stays in an encrypted cookie of this browser. An account that may only read is the best choice.</small>
          </div>
          {error && <div className="problem" role="alert">{error}</div>}
          <div className="modal-actions">
            <button type="button" className="btn btn-secondary" onClick={() => setKind(null)}>Back</button>
            <button className="btn btn-primary" disabled={busy || !name.trim() || !address.trim()}>{busy ? <><Loader2 className="spinner" size={18} /> Connecting…</> : 'Connect'}</button>
          </div>
        </form>
      )}
    </Modal>
  );
}

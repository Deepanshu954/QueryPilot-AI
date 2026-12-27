import { useEffect, useState } from 'react';
import type { Api } from '../../api/api';
import type { Database, Table } from '../../api/types';
import { count, inWords } from '../../domain/numbers';
import { Dialog } from '../../ui/Dialog';
import { TableView } from '../view/TableView';

interface Props {
  api: Api;
  database: Database;
  first?: string;
  onAsk: (question: string) => void;
  onClose: () => void;
}
type Look = Table & { count: number | null };

/** The tables of a database: what their columns mean, and the first rows. */
export function LookInside({ api, database, first, onAsk, onClose }: Props) {
  const [name, setName] = useState(first ?? database.tables[0].name);
  const [seen, setSeen] = useState<{ name: string; look?: Look; problem?: string } | null>(null);

  useEffect(() => {
    let here = true; // the answer for a table that is no longer selected is ignored
    api.look(database.name, name).then((look) => here && setSeen({ name, look }), (error: Error) => here && setSeen({ name, problem: error.message }));
    return () => { here = false; };
  }, [api, database.name, name]);

  const ready = seen?.name === name ? seen : null;
  const info = database.tables.find((t) => t.name === name);
  const about = (column: string) => info?.columns.find((c) => c.name === column)?.about;
  const ask = (question: string) => { onClose(); onAsk(question); };

  return (
    <Dialog title={database.name} onClose={onClose} wide>
      <div className="look">
        <ul className="look-tables" aria-label="Tables">
          {database.tables.map((t) => <li key={t.name}><button type="button" className="side-item" aria-current={t.name === name ? 'true' : undefined} onClick={() => setName(t.name)}><span className="side-name">{t.name}</span></button></li>)}
        </ul>
        <div className="look-rows">
          <h3>{name} {ready?.look?.count !== undefined && ready.look.count !== null && <span className="hint">{count(ready.look.count, 'row')}</span>}</h3>
          {info?.about && <p>{info.about}</p>}
          <div className="ideas">
            <button type="button" className="idea" onClick={() => ask(`Show the 10 newest ${inWords(name)}`)}>Show the 10 newest {inWords(name)}</button>
            <button type="button" className="idea" onClick={() => ask(`How many ${inWords(name)} are there?`)}>How many {inWords(name)} are there?</button>
          </div>
          {!ready && <p className="hint">Loading the rows…</p>}
          {ready?.problem && <p className="note note-bad" role="alert">{ready.problem}</p>}
          {ready?.look && <TableView key={name} columns={ready.look.columns} rows={ready.look.rows} about={about} />}
          {ready?.look?.more && <p className="hint">These are the first {ready.look.rows.length} rows.</p>}
          {info && info.columns.some((c) => c.about) && (
            <details className="columns-about">
              <summary>What the columns mean</summary>
              <dl>{info.columns.map((c) => <div key={c.name}><dt>{c.name}</dt><dd>{c.about || c.type.toLowerCase()}</dd></div>)}</dl>
            </details>
          )}
        </div>
      </div>
    </Dialog>
  );
}

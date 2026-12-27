import { Check, Database as DatabaseIcon, FileSpreadsheet, LoaderCircle } from 'lucide-react';
import { type DragEvent, type FormEvent, useState } from 'react';
import type { Added, Api } from '../../api/api';
import type { DatabaseKind } from '../../api/types';
import { count } from '../../domain/numbers';
import { Dialog } from '../../ui/Dialog';
import { Segments } from '../../ui/Segments';

const LABELS: Record<string, string> = { host: 'Server', port: 'Port', user: 'User', password: 'Password', database: 'Name of the database', file: 'Path of the file', address: 'Address' };
const HINTS: Record<string, string> = { host: 'for example localhost or db.example.com', file: 'for example /home/asha/shop.db' };

interface Props {
  api: Api;
  kinds: DatabaseKind[];
  canConnect: boolean;
  onClose: () => void;
  /** Something was added, so the lists have changed. */
  onAdded: () => void;
}

/** Asking your own data: a CSV file for everybody, and databases for people who may connect them. */
export function AddData({ api, kinds, canConnect, onClose, onAdded }: Props) {
  const [way, setWay] = useState<'file' | 'database'>('file');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [added, setAdded] = useState<Added | null>(null);

  const run = async (work: () => Promise<Added>) => {
    setBusy(true);
    setProblem('');
    try {
      setAdded(await work());
      onAdded();
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy(false);
  };

  if (added) {
    return (
      <Dialog title="Your data is ready" onClose={onClose}>
        <p className="note note-ok"><Check size={18} /> <span><strong>{added.name}</strong> has {count(added.tables.length, 'table')} with {count(added.columns, 'column')}{added.rows !== undefined && ` and ${count(added.rows, 'row')}`}.</span></p>
        <p>You can ask about it right away. The AI finds out by itself which of your databases a question is about.</p>
        <div className="dialog-foot"><button type="button" className="button button-route" onClick={onClose}>Start asking</button></div>
      </Dialog>
    );
  }
  return (
    <Dialog title="Use your own data" onClose={onClose}>
      {canConnect && <Segments label="Kind of data" value={way} onChange={(next) => { setWay(next); setProblem(''); }} options={[{ value: 'file', text: 'A CSV file', icon: <FileSpreadsheet size={16} /> }, { value: 'database', text: 'A database', icon: <DatabaseIcon size={16} /> }]} />}
      {way === 'file' ? <DropZone busy={busy} onFile={(file) => run(() => api.upload(file))} /> : <DatabaseForm kinds={kinds} busy={busy} onConnect={(database) => run(() => api.connect(database))} />}
      {problem && <p className="note note-bad" role="alert">{problem}</p>}
      {!canConnect && <p className="hint">To ask a database such as PostgreSQL or MySQL, run QueryPilot on your own computer, or on a server with a password.</p>}
    </Dialog>
  );
}

function DropZone({ busy, onFile }: { busy: boolean; onFile: (file: File) => void }) {
  const [over, setOver] = useState(false);
  const drop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    const file = event.dataTransfer.files[0];
    if (file) onFile(file);
  };
  return (
    <>
      <label className="drop" data-over={over} onDragOver={(event) => { event.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
        {busy ? <LoaderCircle size={30} className="spin" /> : <FileSpreadsheet size={30} />}
        <strong>{busy ? 'Reading your file…' : 'Drop a CSV file here, or choose one'}</strong>
        <span className="hint">Up to 4 MB, with one line of headings. From Excel or Google Sheets, save it as CSV.</span>
        <input type="file" accept=".csv,.tsv,.txt,text/csv" className="unseen" disabled={busy} onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ''; if (file) onFile(file); }} />
      </label>
      <p className="hint">Only you can reach the file. The server keeps it for a short time and can only read it. The AI sees the names of the columns, a few words from them, and up to 20 rows of each answer.</p>
    </>
  );
}

function DatabaseForm({ kinds, busy, onConnect }: { kinds: DatabaseKind[]; busy: boolean; onConnect: (database: { name: string; kind: string; address?: string; fields?: Record<string, string> }) => void }) {
  const [kindName, setKindName] = useState(kinds[0]?.kind ?? '');
  const [name, setName] = useState('');
  const [whole, setWhole] = useState(false); // one address in place of single fields
  const [values, setValues] = useState<Record<string, string>>({});
  const kind = kinds.find((k) => k.kind === kindName);
  if (!kind) return null;
  const fields = whole ? ['address'] : kind.fields;
  const optional = new Set(['port', 'user', 'password']);
  const complete = name.trim() !== '' && fields.every((f) => optional.has(f) || values[f]?.trim());

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const own = Object.fromEntries(fields.map((f) => [f, values[f] ?? '']));
    onConnect(own.address ? { name, kind: kind.kind, address: own.address } : { name, kind: kind.kind, fields: own });
  };

  return (
    <form className="form" onSubmit={submit}>
      <div className="kinds" role="group" aria-label="Kind of database">
        {kinds.map((k) => <button key={k.kind} type="button" className="button" aria-pressed={k.kind === kindName} onClick={() => setKindName(k.kind)}>{k.kind}</button>)}
      </div>
      {kind.needs && <p className="note note-mid">{kind.kind} has not been tried with a real server yet. It needs the package {kind.needs} on the server.</p>}
      <label className="field">What do you want to call it?<input value={name} maxLength={80} placeholder="for example Shop" onChange={(event) => setName(event.target.value)} /></label>
      <div className="fields">
        {fields.map((f) => (
          <label key={f} className="field" data-field={f}>
            {LABELS[f] ?? f}
            <input type={f === 'password' ? 'password' : 'text'} inputMode={f === 'port' ? 'numeric' : undefined} autoComplete="off" spellCheck={false} value={values[f] ?? ''} placeholder={f === 'port' ? String(kind.port ?? '') : f === 'address' ? kind.example : HINTS[f]} onChange={(event) => setValues({ ...values, [f]: event.target.value })} />
          </label>
        ))}
      </div>
      {kind.fields.length > 1 && <button type="button" className="link" onClick={() => setWhole(!whole)}>{whole ? 'Fill in single fields' : 'I have an address such as postgresql://…'}</button>}
      <p className="hint">QueryPilot only reads. The address stays in an encrypted cookie of this browser. An account that may only read is the best choice.</p>
      <div className="dialog-foot"><button className="button button-route" disabled={busy || !complete}>{busy ? <><LoaderCircle size={16} className="spin" /> Connecting…</> : 'Connect'}</button></div>
    </form>
  );
}

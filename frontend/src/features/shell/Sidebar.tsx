import { ChevronRight, Database as DatabaseIcon, FileSpreadsheet, LogOut, Monitor, Moon, Plus, Sun, Table2, Trash2, X } from 'lucide-react';
import { useState } from 'react';
import type { Database, Session } from '../../api/types';
import type { Conversation } from '../../domain/conversations';
import { count } from '../../domain/numbers';
import { Dialog } from '../../ui/Dialog';
import { Logo } from '../../ui/Logo';
import { Segments } from '../../ui/Segments';
import type { Theme } from './useTheme';

interface Props {
  session: Session;
  conversations: Conversation[];
  open: string | null;
  databases: Database[];
  theme: Theme;
  onNew: () => void;
  onOpen: (id: string) => void;
  onRemove: (id: string) => void;
  onLook: (database: Database, table?: string) => void;
  onAddData: () => void;
  onDisconnect: (database: Database) => void;
  onTheme: (theme: Theme) => void;
  onLogout: () => void;
  onClose: () => void;
}

function DatabaseItem({ database, session, onLook, onDisconnect }: { database: Database } & Pick<Props, 'session' | 'onLook' | 'onDisconnect'>) {
  const [open, setOpen] = useState(true);
  const [leaving, setLeaving] = useState(false);
  const removable = database.own || session.access === 'full';
  const few = database.tables.slice(0, open ? 12 : 0);
  return (
    <li>
      <div className="side-row">
        <button type="button" className="side-item" aria-expanded={open} onClick={() => setOpen(!open)}>
          <ChevronRight size={15} className="turns" /> {database.kind === 'CSV file' ? <FileSpreadsheet size={16} /> : <DatabaseIcon size={16} />}
          <span className="side-name">{database.name}</span>
        </button>
        {removable && <button type="button" className="icon-button side-remove" aria-label={`Remove ${database.name}`} onClick={() => setLeaving(true)}><Trash2 size={15} /></button>}
      </div>
      {database.problem && <p className="side-problem">{database.problem}</p>}
      {open && database.tables.length > 0 && (
        <ul className="side-tables">
          {few.map((t) => <li key={t.name}><button type="button" className="side-item" title={t.about || undefined} onClick={() => onLook(database, t.name)}><Table2 size={14} /> <span className="side-name">{t.name}</span></button></li>)}
          {database.tables.length > few.length && <li><button type="button" className="side-item" onClick={() => onLook(database)}>All {count(database.tables.length, 'table')}</button></li>}
        </ul>
      )}
      {leaving && (
        <Dialog title={`Remove ${database.name}?`} onClose={() => setLeaving(false)}>
          <p>It disappears from your list. {database.kind === 'CSV file' ? 'The file on your computer stays as it is.' : 'Nothing in the database changes.'}</p>
          <div className="dialog-foot">
            <button type="button" className="button" onClick={() => setLeaving(false)}>Keep it</button>
            <button type="button" className="button button-danger" onClick={() => { setLeaving(false); onDisconnect(database); }}>Remove</button>
          </div>
        </Dialog>
      )}
    </li>
  );
}

export function Sidebar(props: Props) {
  const { session, conversations, open, databases, theme } = props;
  return (
    <nav className="sidebar" aria-label="Main menu">
      <div className="brand"><Logo /> <span>QueryPilot</span> <button type="button" className="icon-button sidebar-close" aria-label="Close menu" onClick={props.onClose}><X size={20} /></button></div>
      <button type="button" className="button button-main" onClick={props.onNew}><Plus size={17} /> New question</button>

      <div className="sidebar-lists">
        {conversations.length > 0 && (
          <section>
            <h2>Your questions</h2>
            <ul>
              {conversations.map((c) => (
                <li key={c.id} className="side-row">
                  <button type="button" className="side-item" aria-current={c.id === open ? 'page' : undefined} title={c.title} onClick={() => props.onOpen(c.id)}><span className="side-name">{c.title}</span></button>
                  <button type="button" className="icon-button side-remove" aria-label={`Forget “${c.title}”`} onClick={() => props.onRemove(c.id)}><Trash2 size={15} /></button>
                </li>
              ))}
            </ul>
          </section>
        )}
        <section>
          <h2>Your data</h2>
          <ul>{databases.map((d) => <DatabaseItem key={d.name} database={d} session={session} onLook={props.onLook} onDisconnect={props.onDisconnect} />)}</ul>
          <button type="button" className="side-item side-add" onClick={props.onAddData}><Plus size={16} /> Add data</button>
        </section>
      </div>

      <div className="sidebar-foot">
        <Segments label="Theme" value={theme} onChange={props.onTheme} options={[{ value: 'light', text: 'Light', icon: <Sun size={15} /> }, { value: 'dark', text: 'Dark', icon: <Moon size={15} /> }, { value: 'system', text: 'Auto', icon: <Monitor size={15} /> }]} />
        {session.password_needed && <button type="button" className="side-item" onClick={props.onLogout}><LogOut size={16} /> Log out</button>}
      </div>
    </nav>
  );
}

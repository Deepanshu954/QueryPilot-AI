import { useState } from 'react';
import { ChevronDown, ChevronRight, Database, LogOut, Menu, MessageSquare, Plus, Settings, Trash2, Zap } from 'lucide-react';
import Modal from './Modal';

export default function Sidebar({ sources, session, onNewAnalysis, onConnect, onOpenSource, onDisconnect, onPreferences, onLogout, onClose }) {
  const [open, setOpen] = useState(true);
  const [leaving, setLeaving] = useState(null); // the database that may be disconnected

  return (
    <nav className="sidebar" aria-label="Main menu">
      <div className="brand">
        <span className="brand-icon"><Zap size={16} /></span>
        <h2>Analytics Copilot</h2>
        <button className="icon-button" onClick={onClose} aria-label="Close menu"><Menu size={20} /></button>
      </div>

      <button className="btn btn-primary wide" onClick={onNewAnalysis}><MessageSquare size={16} /> New Analysis</button>

      <div className="sidebar-main">
        <div className="sidebar-title">DATA GOVERNANCE</div>
        <button className="nav-item" aria-expanded={open} onClick={() => setOpen(!open)}>
          <Database size={16} /> <span className="grow">Connected Sources</span> {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        </button>
        {open && (
          <ul className="sources">
            {sources.map((source) => (
              <li key={source.name}>
                <button className="source" title={source.problem ?? `${source.kind}, ${source.tables.length} tables`} onClick={() => onOpenSource(source)}>
                  <span className={`dot ${source.problem ? 'bad' : ''}`} />
                  <span className="source-name">{source.name}</span>
                  {source.problem && <span className="source-problem">does not answer</span>}
                </button>
                {session.can_connect && <button className="icon-button danger" aria-label={`Disconnect ${source.name}`} onClick={() => setLeaving(source.name)}><Trash2 size={14} /></button>}
              </li>
            ))}
          </ul>
        )}
        {session.can_connect && <button className="add-source" onClick={onConnect}><Plus size={14} /> Add Connection</button>}
        {session.access === 'guest' && <p className="sidebar-note">You are using the demo shop. To ask your own databases, run QueryPilot AI on your computer.</p>}
      </div>

      <div className="sidebar-foot">
        <button className="nav-item" onClick={onPreferences}><Settings size={16} /> Preferences</button>
        {session.password_needed && <button className="nav-item" onClick={onLogout}><LogOut size={16} /> Log out</button>}
      </div>

      {leaving && (
        <Modal title="Disconnect this database?" onClose={() => setLeaving(null)}>
          <div className="modal-body">
            <p><strong>{leaving}</strong> will be removed from your list. Nothing in the database changes.</p>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setLeaving(null)}>Cancel</button>
              <button className="btn btn-danger" onClick={() => { onDisconnect(leaving); setLeaving(null); }}>Disconnect</button>
            </div>
          </div>
        </Modal>
      )}
    </nav>
  );
}

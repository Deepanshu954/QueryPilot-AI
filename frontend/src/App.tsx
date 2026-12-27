import { Menu, TriangleAlert } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Api } from './api/api';
import { BrowserFiles } from './api/files';
import type { Database } from './api/types';
import { ConversationStore } from './domain/conversations';
import { AnswerView } from './features/answer/AnswerView';
import { AddData } from './features/data/AddData';
import { LookInside } from './features/data/LookInside';
import { Login } from './features/shell/Login';
import { Sidebar } from './features/shell/Sidebar';
import { useQuestions } from './features/shell/useQuestions';
import { useTheme } from './features/shell/useTheme';
import { useWorkspace } from './features/shell/useWorkspace';
import { AskBar, type AskBarHandle } from './features/start/AskBar';
import { Horizon } from './features/start/Horizon';
import { StartPage } from './features/start/StartPage';
import { Boundary } from './ui/Boundary';
import { Logo } from './ui/Logo';

const isPhone = () => window.innerWidth < 900;

/** The parts of the page that talk to the world outside. A test hands in its own. */
interface Props {
  api?: Api;
  store?: ConversationStore;
}

/** Puts the parts of the page together. What they do is written down in themselves. */
export default function App(given: Props) {
  // The page and the API usually have the same address. VITE_API_BASE_URL is only for a server somewhere else.
  const api = useMemo(() => given.api ?? new Api({ fetch: (...request) => fetch(...request), files: new BrowserFiles(), base: (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '') }), [given.api]);
  const store = useMemo(() => given.store ?? new ConversationStore(localStorage), [given.store]);

  const { session, overview, failure, load, act } = useWorkspace(api);
  const questions = useQuestions(api, store, load);
  const { turns, busy, ask } = questions;
  const [theme, setTheme] = useTheme();
  const [menu, setMenu] = useState(false); // on a phone, the menu lies above the page
  const [adding, setAdding] = useState(false);
  const [looking, setLooking] = useState<{ database: Database; table?: string } | null>(null);
  const askBar = useRef<AskBarHandle>(null);
  const newest = useRef<HTMLElement>(null);

  // A new question goes to the top, so its answer is read from the beginning however long it is.
  const lastId = turns.at(-1)?.id;
  const known = useRef(lastId);
  useEffect(() => {
    if (lastId && lastId !== known.current) newest.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    known.current = lastId;
  }, [lastId]);

  // A slash goes to the question from anywhere on the page.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLElement && event.target.closest('input, textarea, select, dialog');
      if (event.key === '/' && !typing) {
        event.preventDefault();
        askBar.current?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  const begin = () => {
    questions.begin();
    setTimeout(() => askBar.current?.focus());
  };
  const logout = () => {
    questions.clear();
    return act(() => api.logout());
  };
  const disconnect = (database: Database) => act(async () => {
    await api.disconnect(database.name);
    if (database.file) await api.forget(database.file.mark);
  });

  if (session?.access === 'locked') return <Login api={api} onLogin={load} />;

  // On a phone, the menu closes after every choice.
  const fromMenu = <A extends unknown[]>(action: (...args: A) => void) => (...args: A) => {
    if (isPhone()) setMenu(false);
    action(...args);
  };
  const problem = failure ?? overview.notice;
  const tables = overview.databases.flatMap((d) => d.tables);
  const last = turns.findLast((t) => !t.own)?.question;

  return (
    <div className="app" data-menu={menu}>
      {session && (
        <Sidebar
          session={session}
          conversations={questions.all}
          open={questions.open}
          databases={overview.databases}
          theme={theme}
          onNew={fromMenu(begin)}
          onOpen={fromMenu(questions.show)}
          onRemove={questions.forget}
          onLook={fromMenu((database: Database, table?: string) => setLooking({ database, table }))}
          onAddData={fromMenu(() => setAdding(true))}
          onDisconnect={disconnect}
          onTheme={setTheme}
          onLogout={logout}
          onClose={() => setMenu(false)}
        />
      )}
      <button type="button" className="menu-shade" aria-label="Close menu" tabIndex={-1} onClick={() => setMenu(false)} />

      <main className="main">
        <header className="topbar">
          <button type="button" className="icon-button" aria-label="Open menu" onClick={() => setMenu(true)}><Menu size={22} /></button>
          <span className="brand"><Logo size={26} /> QueryPilot</span>
        </header>
        {problem && (
          <div className="note note-mid notice" role="alert">
            <TriangleAlert size={18} /> <span>{problem}</span>
            {failure && <button type="button" className="link" onClick={load}>Try again</button>}
          </div>
        )}

        {turns.length === 0 ? (
          <StartPage databases={overview.databases} ideas={overview.ideas} onAsk={ask} onAddData={() => setAdding(true)} askBar={askBar} />
        ) : (
          <>
            <div className="turns-area">
              <h1 className="unseen">Questions and answers</h1>
              {turns.map((turn, i) => (
                <article key={turn.id} className="turn" ref={i === turns.length - 1 ? newest : undefined}>
                  <h2 className="question">{turn.question}</h2>
                  <Boundary instead={<p className="note note-mid">This answer cannot be shown. Please ask again.</p>}>
                    <AnswerView turn={turn} tables={tables} ideas={overview.ideas} api={api} busy={busy} onAsk={ask} onRunSql={questions.runSql} onChange={(more) => questions.update(turn.id, more)} />
                  </Boundary>
                </article>
              ))}
            </div>
            <div className="ask-place">
              <Horizon />
              <AskBar ref={askBar} onAsk={ask} onStop={busy ? questions.stop : undefined} last={last} placeholder="Ask more: “and by month?”" />
            </div>
          </>
        )}
      </main>

      {adding && <AddData api={api} kinds={overview.kinds} canConnect={session?.can_connect ?? false} onClose={() => setAdding(false)} onAdded={load} />}
      {looking && looking.database.tables.length > 0 && <LookInside api={api} database={looking.database} first={looking.table} onAsk={ask} onClose={() => setLooking(null)} />}
    </div>
  );
}

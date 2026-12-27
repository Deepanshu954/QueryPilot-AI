import { Menu, TriangleAlert } from 'lucide-react';
import { useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { Api, ApiError } from './api/api';
import { BrowserFiles } from './api/files';
import type { Database } from './api/types';
import { change, ConversationStore, current, emptyConversations, type Turn } from './domain/conversations';
import { AnswerView } from './features/answer/AnswerView';
import { AddData } from './features/data/AddData';
import { LookInside } from './features/data/LookInside';
import { Login } from './features/shell/Login';
import { Sidebar } from './features/shell/Sidebar';
import { useTheme } from './features/shell/useTheme';
import { useWorkspace } from './features/shell/useWorkspace';
import { AskBar, type AskBarHandle } from './features/start/AskBar';
import { Horizon } from './features/start/Horizon';
import { StartPage } from './features/start/StartPage';
import { Logo } from './ui/Logo';

const isPhone = () => window.innerWidth < 900;
const newId = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;
const OWN_QUERY = 'Your own query';

/** The parts of the page that talk to the world outside. A test hands in its own. */
interface Props {
  api?: Api;
  store?: ConversationStore;
}

export default function App(given: Props) {
  // The page and the API usually have the same address. VITE_API_BASE_URL is only for a server somewhere else.
  const api = useMemo(() => given.api ?? new Api({ fetch: (...request) => fetch(...request), files: new BrowserFiles(), base: (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '') }), [given.api]);
  const store = useMemo(() => given.store ?? new ConversationStore(localStorage), [given.store]);

  const { session, overview, failure, load, act } = useWorkspace(api);
  const [conversations, dispatch] = useReducer(change, store, (s) => emptyConversations(s.load()));
  const [theme, setTheme] = useTheme();
  const [menu, setMenu] = useState(false); // on a phone, the menu lies above the page
  const [adding, setAdding] = useState(false);
  const [looking, setLooking] = useState<{ database: Database; table?: string } | null>(null);

  const running = useRef<AbortController | null>(null); // stops the question that runs
  const askBar = useRef<AskBarHandle>(null);
  const newest = useRef<HTMLElement>(null);
  const conversation = current(conversations);
  const turns = conversation?.turns ?? [];
  const busy = conversations.all.some((c) => c.turns.some((t) => t.state === 'running'));
  const tables = overview.databases.flatMap((d) => d.tables);

  useEffect(() => store.save(conversations.all), [store, conversations.all]);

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

  /** Puts a question on the page, does the work, and fills in what comes back. */
  const follow = async (turn: Pick<Turn, 'question'> & Partial<Turn>, work: (update: (more: Partial<Turn>) => void, signal: AbortSignal) => Promise<Partial<Turn>>) => {
    if (running.current) return;
    const stop = new AbortController();
    running.current = stop;
    const id = newId();
    dispatch({ type: 'ask', turn: { id, ...turn } });
    const update = (more: Partial<Turn>) => dispatch({ type: 'update', id, with: more });
    try {
      update({ ...(await work(update, stop.signal)), state: 'done' });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) await load();
      update(stop.signal.aborted ? { state: 'stopped' } : { state: 'failed', error: (error as Error).message });
    }
    running.current = null;
  };

  const ask = (question: string) => {
    const before = turns.findLast((t) => t.answer.question || t.own);
    const previous = before && { question: before.answer.question ?? before.question, sql: before.answer.sql ?? null };
    return follow({ question }, (update, signal) => api.ask(question, { previous, signal, onChange: update }));
  };
  const runSql = (sql: string, database: string | null) => follow({ question: OWN_QUERY, own: true }, async () => ({ answer: await api.runSql(sql, database) }));

  const begin = () => {
    dispatch({ type: 'new' });
    setTimeout(() => askBar.current?.focus());
  };
  const logout = () => {
    dispatch({ type: 'clear' });
    store.clear();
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
  const last = turns.findLast((t) => !t.own)?.question;

  return (
    <div className="app" data-menu={menu}>
      {session && (
        <Sidebar
          session={session}
          conversations={conversations.all}
          open={conversations.open}
          databases={overview.databases}
          theme={theme}
          onNew={fromMenu(begin)}
          onOpen={fromMenu((id: string) => dispatch({ type: 'open', id }))}
          onRemove={(id) => dispatch({ type: 'remove', id })}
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
                  <AnswerView turn={turn} tables={tables} ideas={overview.ideas} api={api} busy={busy} onAsk={ask} onRunSql={runSql} onChange={(more) => dispatch({ type: 'update', id: turn.id, with: more })} />
                </article>
              ))}
            </div>
            <div className="ask-place"><Horizon /><AskBar ref={askBar} onAsk={ask} onStop={busy ? () => running.current?.abort() : undefined} last={last} placeholder="Ask more: “and by month?”" /></div>
          </>
        )}
      </main>

      {adding && <AddData api={api} kinds={overview.kinds} canConnect={session?.can_connect ?? false} onClose={() => setAdding(false)} onAdded={load} />}
      {looking && looking.database.tables.length > 0 && <LookInside api={api} database={looking.database} first={looking.table} onAsk={ask} onClose={() => setLooking(null)} />}
    </div>
  );
}

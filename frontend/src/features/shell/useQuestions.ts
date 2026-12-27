import { useEffect, useReducer, useRef } from 'react';
import { type Api, ApiError } from '../../api/api';
import { change, type ConversationStore, current, emptyConversations, type Turn } from '../../domain/conversations';

const OWN_QUERY = 'Your own query';
const newId = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;

type Update = (more: Partial<Turn>) => void;

/** Asking, stopping and remembering questions. Every conversation can have one question that runs. */
export function useQuestions(api: Api, store: ConversationStore, onLocked: () => void) {
  const [conversations, dispatch] = useReducer(change, store, (s) => emptyConversations(s.load()));
  const running = useRef(new Map<string, AbortController>()); // by the id of the question

  const turns = current(conversations)?.turns ?? [];
  const busy = turns.some((t) => t.state === 'running');
  const update = (id: string, more: Partial<Turn>) => dispatch({ type: 'update', id, with: more });
  const abort = (list: Turn[]) => list.forEach((t) => running.current.get(t.id)?.abort());

  useEffect(() => store.save(conversations.all), [store, conversations.all]);

  /** Puts a question on the page, does the work, and fills in what comes back. */
  const follow = async (turn: Pick<Turn, 'question'> & Partial<Turn>, work: (fillIn: Update, signal: AbortSignal) => Promise<Partial<Turn>>) => {
    if (busy) return;
    const id = newId();
    const stop = new AbortController();
    running.current.set(id, stop);
    dispatch({ type: 'ask', turn: { id, ...turn } });
    try {
      update(id, { ...(await work((more) => update(id, more), stop.signal)), state: 'done' });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onLocked();
      update(id, stop.signal.aborted ? { state: 'stopped' } : { state: 'failed', error: (error as Error).message });
    }
    running.current.delete(id);
  };

  return {
    all: conversations.all,
    open: conversations.open,
    turns,
    busy,
    update,
    ask: (question: string) => {
      const before = turns.findLast((t) => t.answer.question || t.own);
      const previous = before && { question: before.answer.question ?? before.question, sql: before.answer.sql ?? null };
      return follow({ question }, (fillIn, signal) => api.ask(question, { previous, signal, onChange: fillIn }));
    },
    runSql: (sql: string, database: string | null) => follow({ question: OWN_QUERY, own: true }, async () => ({ answer: await api.runSql(sql, database) })),
    stop: () => abort(turns),
    begin: () => dispatch({ type: 'new' }),
    show: (id: string) => dispatch({ type: 'open', id }),
    forget: (id: string) => {
      abort(conversations.all.find((c) => c.id === id)?.turns ?? []);
      dispatch({ type: 'remove', id });
    },
    clear: () => {
      abort(conversations.all.flatMap((c) => c.turns));
      dispatch({ type: 'clear' });
      store.clear();
    },
  };
}

import type { Answer, Step } from '../api/types';

/** One question and what became of it. */
export interface Turn {
  id: string;
  question: string;
  state: 'running' | 'done' | 'stopped' | 'failed';
  answer: Answer;
  steps: Step[];
  seconds?: number;
  error?: string;
  /** The user wrote the query, and no AI was asked. */
  own?: boolean;
  /** The browser kept only the first rows. */
  shortened?: boolean;
}
export interface Conversation {
  id: string;
  title: string;
  turns: Turn[];
}
export interface Conversations {
  all: Conversation[];
  open: string | null;
}

export type Change =
  | { type: 'ask'; turn: Pick<Turn, 'id' | 'question'> & Partial<Turn> }
  | { type: 'update'; id: string; with: Partial<Turn> }
  | { type: 'new' }
  | { type: 'open'; id: string }
  | { type: 'remove'; id: string }
  | { type: 'clear' };

export const emptyConversations = (all: Conversation[] = []): Conversations => ({ all, open: null });
export const current = ({ all, open }: Conversations) => all.find((c) => c.id === open);

export function change(state: Conversations, action: Change): Conversations {
  switch (action.type) {
    case 'ask': {
      const turn: Turn = { state: 'running', answer: {}, steps: [], ...action.turn };
      const known = current(state);
      const conversation = known ? { ...known, turns: [...known.turns, turn] } : { id: turn.id, title: turn.question, turns: [turn] };
      return { all: [conversation, ...state.all.filter((c) => c !== known)], open: conversation.id };
    }
    case 'update':
      return { ...state, all: state.all.map((c) => (c.turns.some((t) => t.id === action.id) ? { ...c, turns: c.turns.map((t) => (t.id === action.id ? { ...t, ...action.with } : t)) } : c)) };
    case 'new':
      return { ...state, open: null };
    case 'open':
      return { ...state, open: action.id };
    case 'remove':
      return { all: state.all.filter((c) => c.id !== action.id), open: state.open === action.id ? null : state.open };
    case 'clear':
      return emptyConversations();
  }
}

/** Keeps conversations in this browser, and nowhere else. */
export class ConversationStore {
  private static readonly KEY = 'querypilot.conversations';
  private static readonly MOST = 30;
  private static readonly ROWS = 200;
  private readonly storage: Storage;

  constructor(storage: Storage) {
    this.storage = storage;
  }

  load(): Conversation[] {
    try {
      const saved: unknown = JSON.parse(this.storage.getItem(ConversationStore.KEY) ?? '[]');
      if (!Array.isArray(saved)) return [];
      // Nobody waits for these answers any more.
      return (saved as Conversation[]).map((c) => ({ ...c, turns: c.turns.map((t) => (t.state === 'running' ? { ...t, state: 'stopped' } : t)) }));
    } catch {
      return []; // nonsense, or a private window that refuses
    }
  }

  save(conversations: Conversation[]): void {
    const small = conversations.slice(0, ConversationStore.MOST).map((c) => ({ ...c, turns: c.turns.map((t) => this.shorten(t)) }));
    for (let keep = small.length; keep > 0; keep -= 1) {
      try {
        this.storage.setItem(ConversationStore.KEY, JSON.stringify(small.slice(0, keep)));
        return;
      } catch {
        // There is no more room, so the oldest one goes.
      }
    }
  }

  private shorten(turn: Turn): Turn {
    const { result } = turn.answer;
    if (!result || result.rows.length <= ConversationStore.ROWS) return turn;
    return { ...turn, shortened: true, answer: { ...turn.answer, result: { ...result, rows: result.rows.slice(0, ConversationStore.ROWS) } } };
  }

  clear(): void {
    try {
      this.storage.removeItem(ConversationStore.KEY);
    } catch {
      // It was never kept.
    }
  }
}

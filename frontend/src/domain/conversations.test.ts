import { beforeEach, describe, expect, it, vi } from 'vitest';
import { months, REGIONS } from '../test/samples';
import { ConversationStore, type Conversations, change, current, emptyConversations } from './conversations';

const ask = (state: Conversations, question: string, id = question) => change(state, { type: 'ask', turn: { id, question } });

describe('conversations', () => {
  it('begin with a question, and go on with the next one', () => {
    let state = ask(emptyConversations(), 'Show revenue by region');
    expect(state.all).toHaveLength(1);
    expect(current(state)?.title).toBe('Show revenue by region');
    state = ask(state, 'and by month?');
    expect(state.all).toHaveLength(1);
    expect(current(state)?.turns.map((t) => t.question)).toEqual(['Show revenue by region', 'and by month?']);
    state = ask(change(state, { type: 'new' }), 'Something else');
    expect(state.all.map((c) => c.title)).toEqual(['Something else', 'Show revenue by region']);
  });

  it('fill in an answer wherever its question stands', () => {
    let state = ask(emptyConversations(), 'one');
    state = change(state, { type: 'new' }); // the user has moved on in the meantime
    state = change(state, { type: 'update', id: 'one', with: { state: 'done', answer: REGIONS } });
    expect(state.all[0].turns[0]).toMatchObject({ state: 'done', answer: REGIONS });
    expect(current(state)).toBeUndefined();
  });

  it('can be opened again and removed', () => {
    let state = ask(change(ask(emptyConversations(), 'one'), { type: 'new' }), 'two');
    const [two, one] = state.all;
    state = change(state, { type: 'open', id: one.id });
    expect(current(state)?.title).toBe('one');
    state = change(state, { type: 'remove', id: one.id });
    expect(state.all).toEqual([two]);
    expect(current(state)).toBeUndefined();
  });

  it('move up when they go on', () => {
    let state = ask(change(ask(emptyConversations(), 'one'), { type: 'new' }), 'two');
    state = ask(change(state, { type: 'open', id: state.all[1].id }), 'more of one');
    expect(state.all.map((c) => c.title)).toEqual(['one', 'two']);
  });
});

describe('what is kept in the browser', () => {
  beforeEach(() => localStorage.clear());
  const done = (question: string, answer = REGIONS) => change(ask(emptyConversations(), question), { type: 'update', id: question, with: { state: 'done', answer } });

  it('comes back after a reload', () => {
    const store = new ConversationStore(localStorage);
    store.save(done('one').all);
    expect(new ConversationStore(localStorage).load()[0].turns[0].answer).toEqual(REGIONS);
  });

  it('has only the first rows of a large answer, and says so', () => {
    const store = new ConversationStore(localStorage);
    store.save(done('large', { ...REGIONS, result: months(500) }).all);
    const [turn] = store.load()[0].turns;
    expect(turn.answer.result?.rows).toHaveLength(200);
    expect(turn.shortened).toBe(true);
  });

  it('does not wait for an answer that will never come', () => {
    const store = new ConversationStore(localStorage);
    store.save(ask(emptyConversations(), 'one').all);
    expect(store.load()[0].turns[0].state).toBe('stopped');
  });

  it('survives nonsense and a browser that refuses', () => {
    localStorage.setItem('querypilot.conversations', '{"not": "a list"}');
    expect(new ConversationStore(localStorage).load()).toEqual([]);
    const refusing = { getItem: () => { throw new Error('no'); }, setItem: () => { throw new Error('no'); } } as unknown as Storage;
    expect(new ConversationStore(refusing).load()).toEqual([]);
    expect(() => new ConversationStore(refusing).save(done('one').all)).not.toThrow();
  });

  it('drops the oldest ones when there is no more room', () => {
    let room = 3;
    const storage = { getItem: () => null, removeItem: vi.fn(), setItem: vi.fn((_: string, text: string) => { if (JSON.parse(text).length > room) throw new DOMException('full', 'QuotaExceededError'); }) } as unknown as Storage;
    const all = ['a', 'b', 'c', 'd', 'e'].flatMap((q) => done(q).all);
    new ConversationStore(storage).save(all);
    expect(JSON.parse(vi.mocked(storage.setItem).mock.lastCall![1]).map((c: { title: string }) => c.title)).toEqual(['a', 'b', 'c']);
    room = 0;
    expect(() => new ConversationStore(storage).save(all)).not.toThrow();
  });
});

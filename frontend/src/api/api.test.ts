import { beforeEach, describe, expect, it, vi } from 'vitest';
import { REGIONS } from '../test/samples';
import { Api, ApiError } from './api';
import { MemoryFiles } from './files';
import type { Step } from './types';

const events = (...list: object[]) => list.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');
const STEP: Step & { type: string } = { type: 'step', station: 'write_sql', text: 'Writing the SQL', at: 0.1 };
const PARTS = [{ type: 'part', data: { sql: REGIONS.sql }, at: 1 }, { type: 'part', data: { result: REGIONS.result }, at: 1.1 }, { type: 'part', data: { answer: 'North America leads.' }, at: 2 }, { type: 'done', at: 2.1 }];

/** A body that arrives in pieces of a certain size. */
const stream = (text: string, size = 7) =>
  new Response(new ReadableStream({
    start(controller) {
      const bytes = new TextEncoder().encode(text);
      for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size));
      controller.close();
    },
  }));
const refuse = (status: number, body: object) => new Response(JSON.stringify(body), { status });

let fetch: ReturnType<typeof vi.fn>;
let files: MemoryFiles;
let api: Api;
beforeEach(() => {
  fetch = vi.fn();
  files = new MemoryFiles();
  api = new Api({ fetch: fetch as unknown as typeof globalThis.fetch, files, pauses: [1, 1] });
});
const sent = (call: number) => JSON.parse(fetch.mock.calls[call][1].body);

describe('asking', () => {
  it('puts the parts of an answer together, however they are cut', async () => {
    for (const size of [1, 7, 1000]) {
      fetch.mockResolvedValueOnce(stream(`${events(STEP)}: still working\n\n${events(...PARTS)}`, size));
      const seen: number[] = [];
      const end = await api.ask('Show revenue by region', { onChange: (progress) => seen.push(Object.keys(progress.answer).length) });
      expect(end).toEqual({ answer: { sql: REGIONS.sql, result: REGIONS.result, answer: 'North America leads.' }, steps: [{ station: 'write_sql', text: 'Writing the SQL', at: 0.1 }], seconds: 2.1 });
      expect(seen).toEqual([0, 1, 2, 3]); // the table is there before the words
    }
  });

  it('sends the question and the query before', async () => {
    fetch.mockResolvedValue(stream(events(...PARTS)));
    await api.ask('and by month?', { previous: { question: 'Show revenue by region', sql: 'SELECT 1' } });
    expect(sent(0)).toMatchObject({ question: 'and by month?', previous: { question: 'Show revenue by region', sql: 'SELECT 1' } });
  });

  it('asks again with the same number when the line breaks', async () => {
    fetch.mockResolvedValueOnce(stream(events(STEP, PARTS[0]))).mockRejectedValueOnce(new TypeError('network')).mockResolvedValueOnce(stream(events(STEP, ...PARTS)));
    const end = await api.ask('x');
    expect(end.steps).toHaveLength(1); // the server tells the story from the beginning, and it is not told twice
    expect(new Set([sent(0), sent(1), sent(2)].map((b) => b.request_id)).size).toBe(1);
  });

  it('gives up after a while and says so', async () => {
    fetch.mockImplementation(async () => stream(events(STEP)));
    await expect(api.ask('x')).rejects.toThrow(/connection to the server was lost/i);
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it('does not repeat a question that was refused', async () => {
    fetch.mockResolvedValue(refuse(429, { detail: 'That is enough for now.' }));
    await expect(api.ask('x')).rejects.toThrow('That is enough for now.');
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it('reports what went wrong on the server', async () => {
    fetch.mockResolvedValue(stream(events({ type: 'error', message: 'Something went wrong.' })));
    await expect(api.ask('x')).rejects.toThrow('Something went wrong.');
  });

  it('can be stopped', async () => {
    const stop = new AbortController();
    fetch.mockImplementation((_url, { signal }) => new Promise((_, no) => signal.addEventListener('abort', () => no(signal.reason))));
    const asked = api.ask('x', { signal: stop.signal });
    stop.abort();
    await expect(asked).rejects.toMatchObject({ name: 'AbortError' });
  });
});

describe('files', () => {
  const file = new File(['a,b\n1,2\n'], 'Cities.csv');

  it('are kept in the browser after they were sent', async () => {
    fetch.mockResolvedValue(new Response(JSON.stringify({ name: 'Cities', file: 'abc' })));
    await api.upload(file);
    expect(fetch.mock.calls[0][0]).toBe('/api/files?name=Cities.csv');
    expect(await files.get('abc')).toBe(file);
  });

  it('are sent again when a server does not have them, without a word', async () => {
    await files.put('abc', file);
    fetch
      .mockResolvedValueOnce(refuse(410, { detail: 'gone', missing_files: ['abc'] }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ name: 'Cities', file: 'abc' })))
      .mockResolvedValueOnce(stream(events(...PARTS)));
    expect((await api.ask('x')).answer.answer).toBe('North America leads.');
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/questions', '/api/files?name=Cities.csv', '/api/questions']);
  });

  it('that are too large are not sent at all', async () => {
    await expect(api.upload(new File([new Uint8Array(4 * 1024 * 1024 + 1)], 'large.csv'))).rejects.toThrow('This file is larger than 4 MB.');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('that nobody has any more are explained', async () => {
    fetch.mockResolvedValue(refuse(410, { detail: 'Please choose it again.', missing_files: ['abc'] }));
    await expect(api.runSql('SELECT 1', null)).rejects.toThrow('Please choose it again.');
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe('everything else', () => {
  it('turns a refusal into a sentence', async () => {
    const reason = async (response: Response) => {
      fetch.mockResolvedValueOnce(response);
      return api.session().then(() => 'fine', (e: ApiError) => `${e.status}: ${e.message}`);
    };
    expect(await reason(refuse(403, { detail: 'Not here.' }))).toBe('403: Not here.');
    expect(await reason(refuse(422, { detail: [{ msg: 'Value error, The question is empty.' }] }))).toBe('422: The question is empty.');
    expect(await reason(new Response('<html>', { status: 502 }))).toBe('502: The server has a problem (502). Please try again.');
    fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await expect(api.session()).rejects.toThrow(/cannot reach the server/i);
  });

  it('writes strange names into an address', async () => {
    fetch.mockImplementation(async () => new Response('{}'));
    await api.look('My shop & more', 'odd name');
    await api.disconnect('a/b');
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/databases/My%20shop%20%26%20more/tables/odd%20name', '/api/databases/a%2Fb']);
  });
});

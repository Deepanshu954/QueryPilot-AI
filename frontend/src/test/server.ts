import type { Answer, Database, DatabaseKind, Overview, Session } from '../api/types';
import { REGIONS } from './samples';

export const DEMO: Database = {
  name: 'Demo shop',
  kind: 'SQLite',
  own: false,
  problem: null,
  file: null,
  tables: [
    { name: 'products', about: 'What the shop sells.', columns: [{ name: 'name', type: 'TEXT', about: '' }, { name: 'category', type: 'TEXT', about: '' }, { name: 'price', type: 'REAL', about: '' }] },
    { name: 'sales', about: 'One row per sale.', columns: [{ name: 'date', type: 'TEXT', about: 'the day of the sale' }, { name: 'region', type: 'TEXT', about: '' }, { name: 'category', type: 'TEXT', about: '' }, { name: 'revenue', type: 'REAL', about: 'in US dollars' }] },
  ],
};
const KINDS: DatabaseKind[] = [
  { kind: 'PostgreSQL', fields: ['host', 'port', 'user', 'password', 'database'], port: 5432, example: 'postgresql://user:password@host:5432/database', needs: null },
  { kind: 'SQLite', fields: ['file'], port: null, example: 'sqlite:////home/asha/shop.db', needs: null },
];

export const refusal = (status: number, detail: string) => new Response(JSON.stringify({ detail }), { status });

interface Request {
  path: string;
  url: string;
  json: Record<string, unknown>;
  body: unknown;
  signal?: AbortSignal | null;
}
type Reply = object | ((request: Request) => object);

/** Stands in for the server: it answers at the same addresses, in the same form. */
export class FakeServer {
  readonly sent: Request[] = [];
  /** While it is set, answers wait for it after their first parts. */
  hold: Promise<void> | null = null;
  readonly replies: Record<string, Reply> = {
    'GET /api/session': { access: 'full', can_connect: true, password_needed: false } satisfies Session,
    'GET /api/databases': { databases: [DEMO], ideas: [{ text: 'Show revenue by region', shows: 'bars' }, { text: 'Show revenue by month', shows: 'line' }], kinds: KINDS, notice: null } satisfies Overview,
    'POST /api/questions': REGIONS,
  };

  readonly fetch = (async (url: string, { method = 'GET', body, signal }: RequestInit = {}) => {
    const request: Request = { path: `${method} ${decodeURIComponent(url.split('?')[0])}`, url, json: typeof body === 'string' ? JSON.parse(body) : {}, body, signal };
    this.sent.push(request);
    const known = this.replies[request.path];
    const reply = typeof known === 'function' ? (known as (r: Request) => object)(request) : known;
    if (reply === undefined) return refusal(404, 'Not found.');
    if (reply instanceof Response) return reply.clone();
    return request.path === 'POST /api/questions' ? this.stream(reply, signal) : new Response(JSON.stringify(reply));
  }) as typeof globalThis.fetch;

  /** The parts of an answer in the order in which a real one arrives: first the table, then the words. */
  private stream(answer: Answer, signal?: AbortSignal | null) {
    const { answer: words, question, ...early } = answer;
    const send = (controller: ReadableStreamDefaultController, ...events: object[]) => events.forEach((e) => controller.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(e)}\n\n`)));
    return new Response(new ReadableStream({
      start: async (controller) => {
        send(controller, { type: 'step', station: 'find_tables', text: 'Looking at the tables', at: 0 }, { type: 'step', station: 'understand', text: 'Reading the question', at: 0.1 }, { type: 'step', station: 'write_sql', text: 'Writing the SQL', at: 0.1 });
        send(controller, { type: 'part', data: { question, ...early }, at: 1 });
        if (this.hold) await Promise.race([this.hold, new Promise((resolve) => { signal?.addEventListener('abort', resolve); })]);
        if (signal?.aborted) return controller.error(new DOMException('', 'AbortError'));
        send(controller, { type: 'part', data: { answer: words }, at: 2 }, { type: 'done', at: 2.1 });
        controller.close();
      },
    }));
  }

  /** What was sent to one address. */
  requests(path: string) {
    return this.sent.filter((r) => r.path === path);
  }
  get questions() {
    return this.requests('POST /api/questions').map((r) => r.json);
  }
}

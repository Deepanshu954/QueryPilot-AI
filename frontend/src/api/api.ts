import type { FileKeeper } from './files';
import type { Answer, DriverReport, Forecast, Overview, Session, Step, Table } from './types';

export class ApiError extends Error {
  readonly status: number;
  readonly missingFiles: string[];

  constructor(message: string, status: number, missingFiles: string[] = []) {
    super(message);
    this.status = status;
    this.missingFiles = missingFiles;
  }
}

export interface Previous {
  question: string;
  sql: string | null;
}
export interface Progress {
  answer: Answer;
  steps: Step[];
  seconds?: number;
}
export interface NewDatabase {
  name: string;
  kind: string;
  address?: string;
  fields?: Record<string, string>;
}
export interface Added {
  name: string;
  kind: string;
  tables: string[];
  columns: number;
  rows?: number;
}

type ServerEvent = ({ type: 'step' } & Step) | { type: 'part'; data: Partial<Answer>; at: number } | { type: 'done'; at: number } | { type: 'error'; message: string };

const UNREACHABLE = 'The page cannot reach the server. Please check that it is running and that you are online.';
const LOST = 'The connection to the server was lost before the answer was complete. Please ask again.';
const LARGEST_FILE = 4 * 1024 * 1024; // the server has the same limit, but a proxy may cut the line before it can explain
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const isAbort = (error: unknown) => error instanceof DOMException && error.name === 'AbortError';
const newNumber = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;

interface Needs {
  fetch: typeof globalThis.fetch;
  files: FileKeeper;
  /** The address of the server, when it is not the address of this page. */
  base?: string;
  /** Milliseconds before asking again when the connection broke. */
  pauses?: number[];
}

/** Everything the page can ask from the server. */
export class Api {
  private readonly needs: Required<Needs>;

  constructor(needs: Needs) {
    this.needs = { base: '', pauses: [1000, 2000, 4000], ...needs };
  }

  // ----- Who am I, and what is there? -----

  session = () => this.request<Session>('/api/session');
  login = (password: string) => this.request<Session>('/api/login', { method: 'POST', json: { password } });
  logout = () => this.request<unknown>('/api/logout', { method: 'POST' });
  overview = () => this.request<Overview>('/api/databases');

  // ----- Databases and files -----

  connect = (database: NewDatabase) => this.request<Added>('/api/databases', { method: 'POST', json: database });
  disconnect = (name: string) => this.request<unknown>(`/api/databases/${encodeURIComponent(name)}`, { method: 'DELETE' });
  look = (database: string, table: string) => this.request<Table & { count: number | null }>(`/api/databases/${encodeURIComponent(database)}/tables/${encodeURIComponent(table)}`);

  async upload(file: File): Promise<Added> {
    if (file.size > LARGEST_FILE) throw new ApiError('This file is larger than 4 MB.', 413);
    const added = await this.request<Added & { file: string }>(`/api/files?name=${encodeURIComponent(file.name)}`, { method: 'POST', body: file });
    await this.needs.files.put(added.file, file);
    return added;
  }

  forget = (mark: string) => this.needs.files.drop(mark);

  // ----- Calculations, without any AI -----

  runSql = (sql: string, database: string | null) => this.request<Answer>('/api/sql', { method: 'POST', json: { sql, database } });
  forecast = (sql: string, database: string | null) => this.request<Forecast>('/api/forecast', { method: 'POST', json: { sql, database } });
  drivers = (sql: string, database: string | null) => this.request<DriverReport>('/api/drivers', { method: 'POST', json: { sql, database } });

  // ----- Questions -----

  /**
   * Asks a question. `onChange` gets everything that is known so far, each time something new arrives.
   * When the connection breaks, it asks again with the same number: the server then goes on with the same work.
   */
  async ask(question: string, { previous, onChange = () => {}, signal }: { previous?: Previous; onChange?: (progress: Progress) => void; signal?: AbortSignal } = {}): Promise<Progress> {
    const json = { question, previous, request_id: newNumber() };
    const { pauses } = this.needs;
    for (let attempt = 0; ; attempt += 1) {
      try {
        const response = await this.send('/api/questions', { method: 'POST', json, signal });
        const end = await this.follow(response, onChange);
        if (end) return end;
      } catch (error) {
        const broken = error instanceof ApiError ? [0, 502, 503, 504].includes(error.status) : !isAbort(error);
        if (!broken) throw error;
        if (attempt >= pauses.length) throw error instanceof ApiError ? error : new ApiError(UNREACHABLE, 0);
      }
      if (attempt >= pauses.length) throw new ApiError(LOST, 0);
      await wait(pauses[attempt]);
      signal?.throwIfAborted();
    }
  }

  /** Reads events line by line. Returns the complete answer, or null when the connection broke. */
  private async follow(response: Response, onChange: (progress: Progress) => void): Promise<Progress | null> {
    let progress: Progress = { answer: {}, steps: [] };
    const reader = response.body!.getReader();
    const decoder = new TextDecoder();
    let rest = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return null;
      const lines = (rest + decoder.decode(value, { stream: true })).split('\n');
      rest = lines.pop()!; // it may have been cut in the middle
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const event = JSON.parse(line.slice(6)) as ServerEvent;
        if (event.type === 'done') return { ...progress, seconds: event.at };
        if (event.type === 'error') throw new ApiError(event.message, 500);
        if (event.type === 'step') progress = { ...progress, steps: [...progress.steps, { station: event.station, text: event.text, at: event.at }] };
        else progress = { ...progress, answer: { ...progress.answer, ...event.data } };
        onChange(progress);
      }
    }
  }

  // ----- How it is sent -----

  private async request<T>(path: string, options?: Options): Promise<T> {
    return (await this.send(path, options)).json() as Promise<T>;
  }

  /** Sends a request. When the server has lost a file of this visitor, it gets the file again, and then the request. */
  private async send(path: string, options: Options = {}): Promise<Response> {
    try {
      return await this.sendOnce(path, options);
    } catch (error) {
      if (!(error instanceof ApiError) || error.missingFiles.length === 0) throw error;
      const files = await Promise.all(error.missingFiles.map((mark) => this.needs.files.get(mark)));
      if (files.some((file) => !file)) throw error;
      for (const file of files) await this.sendOnce(`/api/files?name=${encodeURIComponent(file!.name)}`, { method: 'POST', body: file });
      return this.sendOnce(path, options);
    }
  }

  private async sendOnce(path: string, { method = 'GET', json, body, signal }: Options): Promise<Response> {
    let response: Response;
    try {
      response = await this.needs.fetch(`${this.needs.base}${path}`, {
        method,
        signal,
        credentials: 'include', // the cookie says who is asking, also when the server has another address
        headers: json ? { 'Content-Type': 'application/json' } : undefined,
        body: json ? JSON.stringify(json) : body,
      });
    } catch (error) {
      if (isAbort(error)) throw error;
      throw new ApiError(UNREACHABLE, 0);
    }
    if (!response.ok) throw await this.refusal(response);
    return response;
  }

  /** The reason of a refused request, as a sentence. */
  private async refusal(response: Response): Promise<ApiError> {
    let message = `The server has a problem (${response.status}). Please try again.`;
    let missing: string[] = [];
    try {
      const { detail, missing_files: files } = (await response.json()) as { detail?: unknown; missing_files?: string[] };
      if (typeof detail === 'string') message = detail;
      if (Array.isArray(detail) && detail[0]?.msg) message = String(detail[0].msg).replace(/^Value error, /, '');
      missing = files ?? [];
    } catch {
      // Not JSON: a proxy or a host answered in place of the server.
    }
    return new ApiError(message, response.status, missing);
  }
}

interface Options {
  method?: 'GET' | 'POST' | 'DELETE';
  json?: unknown;
  body?: BodyInit | null;
  signal?: AbortSignal;
}

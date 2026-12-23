import { API_BASE_URL } from '../config';

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

const UNREACHABLE = 'The page cannot reach the server. Please check that it is running and that you are online.';
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function send(path, { method = 'GET', body, signal } = {}) {
  return fetch(`${API_BASE_URL}${path}`, {
    method,
    signal,
    // The cookie says who is asking. It also has to travel when the server has another address.
    credentials: 'include',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
}

/** The reason of a refused request, as a sentence. */
async function reason(response) {
  try {
    const { detail } = await response.json();
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg.replace(/^Value error, /, '');
  } catch {
    // Not JSON: a proxy or a host answered in place of the server.
  }
  return `The server has a problem (${response.status}). Please try again.`;
}

export async function request(path, options) {
  let response;
  try {
    response = await send(path, options);
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError(UNREACHABLE, 0);
  }
  if (!response.ok) throw new ApiError(await reason(response), response.status);
  return response.json();
}

/** Reads the reports of the server line by line. Returns the last event, or null if the connection broke. */
async function read(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let rest = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return null;
    const lines = (rest + decoder.decode(value, { stream: true })).split('\n');
    rest = lines.pop();
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      const event = JSON.parse(line.slice(6));
      if (event.type === 'complete' || event.type === 'error') return event;
      onEvent(event);
    }
  }
}

const newId = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;

/**
 * Asks a question and resolves to the answer. When the connection breaks, it asks again with the same number:
 * the server then goes on with the same work, and nothing is paid twice.
 */
export async function ask({ query, previous }, { onProgress = () => {}, signal, pauses = [1000, 2000, 4000] } = {}) {
  const body = { query, previous, request_id: newId() };
  for (let attempt = 0; ; attempt += 1) {
    let progress = { steps: [], sql: null }; // the server repeats all steps from the start
    try {
      const response = await send('/api/chat/stream', { method: 'POST', body, signal });
      if (!response.ok && ![502, 503, 504].includes(response.status)) throw new ApiError(await reason(response), response.status);
      if (response.ok) {
        const end = await read(response, (event) => {
          if (event.type === 'progress') progress = { ...progress, steps: [...progress.steps, event.step] };
          if (event.type === 'sql') progress = { ...progress, sql: event.generated_sql };
          onProgress(progress);
        });
        if (end?.type === 'complete') return end.data;
        if (end?.type === 'error') throw new ApiError(end.message, 500);
      } else if (attempt >= pauses.length) {
        throw new ApiError(await reason(response), response.status);
      }
    } catch (error) {
      if (error instanceof ApiError || error.name === 'AbortError') throw error;
      if (attempt >= pauses.length) throw new ApiError(UNREACHABLE, 0);
    }
    if (attempt >= pauses.length) throw new ApiError('The connection to the server was lost before the answer arrived. Please ask again.', 0);
    await wait(pauses[attempt]);
    signal?.throwIfAborted();
  }
}

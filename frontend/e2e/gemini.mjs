// A stand-in for Google's Gemini API, so the whole program can be tested without a key.
// The project's real client talks to it over HTTP. It recognises the four prompts of the project
// and answers a handful of questions the way the AI would.
import { createServer } from 'node:http';

const MONTHS = "SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month ORDER BY month";
const QUESTIONS = [
  { ask: /by month/i, sql: () => MONTHS, charts: [['line', 'Revenue by month', 'month', 'revenue'], ['metric', 'Latest month', 'month', 'revenue']], answer: 'Revenue moves with the seasons and peaks in spring.' },
  { ask: /forecast/i, sql: () => MONTHS, charts: [['line', 'Revenue by month', 'month', 'revenue']], answer: 'Next month should be close to an average month.' },
  { ask: /region as a bar chart|by region/i, sql: () => 'SELECT region, SUM(revenue) AS revenue, COUNT(*) AS sales FROM sales GROUP BY region ORDER BY revenue DESC', charts: [['bar', 'Revenue by region', 'region', 'revenue'], ['pie', 'Share of revenue', 'region', 'revenue'], ['metric', 'Total revenue', 'region', 'revenue']], answer: 'North America leads with 12.4 million dollars.' },
  { ask: /drove revenue spikes/i, sql: () => 'SELECT date, region, category, quantity, revenue FROM sales ORDER BY date', charts: [['bar', 'Revenue by category', 'category', 'revenue']], answer: 'Services stand out.' },
  { ask: /wrong at first/i, sql: (attempt) => (attempt === 1 ? "SELECT DATE_TRUNC('month', date) AS month FROM sales" : MONTHS), charts: [], answer: 'Here is the revenue by month.' },
  { ask: /delete/i, sql: () => 'DELETE FROM sales', charts: [], answer: '' },
  { ask: /every sale/i, sql: () => 'SELECT * FROM sales', charts: [['line', 'Revenue', 'date', 'revenue']], answer: 'Here are the records you asked for.' },
  { ask: /first 10 records of (\w+)/i, sql: (_, m) => `SELECT * FROM ${m[1]} LIMIT 10`, charts: [], answer: 'Here are the records you asked for.' },
  { ask: /people per city/i, sql: () => 'SELECT city, COUNT(*) AS people FROM staff GROUP BY city', database: 'Office', charts: [['bar', 'People per city', 'city', 'people']], answer: 'Most people work in Pune.' },
];

function reply(prompt) {
  if (prompt.includes('Sort the message')) {
    const message = prompt.match(/The user sent this message:\n"(.*)"/)?.[1] ?? '';
    const before = prompt.match(/The question before this one was: "(.*)"/)?.[1];
    if (/^sales$/i.test(message)) return { intent: 'ambiguous', clarification_questions: ['Show total sales by month', 'Show total sales by region'] };
    if (/poem/i.test(message)) return { intent: 'irrelevant', rejection_reason: 'I can only help with questions about the data.' };
    return { intent: 'data_query', clarified_query: before && /^and /i.test(message) ? 'Show revenue by month' : message };
  }
  if (prompt.includes('---SQL---')) {
    const question = prompt.match(/\nQuestion: (.*)/)?.[1] ?? '';
    const attempt = prompt.includes('YOUR LAST TRY DID NOT WORK') ? 2 : 1;
    const found = QUESTIONS.find((q) => q.ask.test(question));
    const sql = found?.sql(attempt, question.match(found.ask)) ?? 'SELECT COUNT(*) AS sales FROM sales';
    const database = prompt.includes('DATABASE: its name') ? `DATABASE: ${found?.database ?? 'Demo Sales Warehouse'}\n` : '';
    return `PLAN:\n- read the table\n- sort the result\n${database}---SQL---\n${sql}`;
  }
  const question = prompt.match(/The (?:user asked|question): "(.*)"/)?.[1] ?? prompt.match(/The user asked: "(.*)"/)?.[1] ?? '';
  const found = QUESTIONS.find((q) => q.ask.test(question));
  if (prompt.includes('Choose up to 4 charts')) {
    return { title: 'Dashboard', charts: (found?.charts ?? []).map(([type, title, x, y]) => ({ type, title, data_source_col_x: x, data_source_col_y: y })) };
  }
  return found?.answer ?? 'Here is the result.';
}

/** Starts the stand-in. `calls` counts the prompts; `pause` makes every answer slower. */
export function startGemini(port = 0, { pause = 0 } = {}) {
  const calls = [];
  const server = createServer((request, response) => {
    let body = '';
    request.on('data', (part) => { body += part; });
    request.on('end', () => {
      if (request.method === 'GET') return response.end(JSON.stringify({ calls: calls.length }));
      const prompt = JSON.parse(body).contents.map((c) => c.parts.map((p) => p.text).join('')).join('\n');
      calls.push(prompt);
      const text = reply(prompt);
      setTimeout(() => {
        response.setHeader('Content-Type', 'application/json');
        response.end(JSON.stringify({ candidates: [{ content: { role: 'model', parts: [{ text: typeof text === 'string' ? text : JSON.stringify(text) }] }, finishReason: 'STOP' }] }));
      }, pause);
    });
  });
  return new Promise((ready) => server.listen(port, '127.0.0.1', () => ready({ port: server.address().port, calls, close: () => server.close() })));
}

if (process.argv[1]?.endsWith('gemini.mjs')) {
  const { port } = await startGemini(Number(process.env.PORT || 8200), { pause: Number(process.env.PAUSE || 0) });
  console.log(`Gemini stand-in on port ${port}`);
}

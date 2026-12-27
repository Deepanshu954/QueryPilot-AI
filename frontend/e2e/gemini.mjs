// A stand-in for Google's Gemini API, so the whole program can be tested without a key.
// The project's real client talks to it over HTTP. It recognises the three prompts of the project
// and answers a handful of questions the way the AI would.
import { createServer } from 'node:http';

const MONTH = "strftime('%Y-%m', date) AS month";
const by = (group, chart, means, more = '') => ({ sql: `SELECT ${group}, SUM(revenue) AS revenue FROM sales ${more}GROUP BY ${group.split(' AS ').at(-1)} ORDER BY ${group.startsWith('strftime') ? 'month' : 'revenue DESC'}`, chart, means });

const QUESTIONS = [
  { ask: /wrong at first/i, first: { sql: "SELECT DATE_TRUNC('month', date) AS month FROM sales", means: 'Revenue per month.' }, ...by(MONTH, 'line', 'The revenue of all sales, added up per month.'), answer: 'Here is the revenue by month.' },
  { ask: /delete/i, sql: 'DELETE FROM sales', means: 'Removes all sales.', answer: '' },
  { ask: /forecast/i, ...by(MONTH, 'line', 'The revenue of all sales, added up per month.'), answer: 'Next month should be close to an average month: about 1.15 million dollars, most likely between 0.9 and 1.4 million.' },
  { ask: /by month for region (\w[\w -]*)/i, build: (m) => ({ ...by(MONTH, 'line', `The revenue of all sales in ${m[1]}, added up per month.`, `WHERE region = '${m[1]}' `) }), answer: 'The revenue moves with the seasons.' },
  { ask: /by month for ([A-Z][\w -]+)/, build: (m) => ({ ...by(MONTH, 'line', `The revenue of all sales in ${m[1]}, added up per month.`, `WHERE region = '${m[1]}' `) }), answer: 'The revenue moves with the seasons.' },
  { ask: /by month for each (\w+)/i, build: (m) => ({ sql: `SELECT ${MONTH}, ${m[1]}, SUM(revenue) AS revenue FROM sales GROUP BY month, ${m[1]} ORDER BY month`, chart: 'line', means: `The revenue of all sales, added up per month and ${m[1]}.` }), answer: 'All of them move with the seasons, and one of them clearly leads.' },
  { ask: /by month/i, ...by(MONTH, 'line', 'The revenue of all sales, added up per month, from January 2024 to June 2026.'), answer: 'Revenue moves between 0.7 and 2 million dollars a month. The best month was March 2026 with 2 million, and most months lie around 1.1 million.' },
  { ask: /category and region/i, sql: 'SELECT category, region, SUM(revenue) AS revenue FROM sales GROUP BY category, region ORDER BY revenue DESC', chart: 'bars', means: 'The revenue of all sales per category and region.', answer: 'Services lead in every region.' },
  { ask: /by region|regions/i, sql: 'SELECT region, SUM(revenue) AS revenue, COUNT(*) AS sales FROM sales GROUP BY region ORDER BY revenue DESC', chart: 'bars', means: 'The revenue and the number of all sales per region, from January 2024 to June 2026.', answer: 'North America leads with 12.4 million dollars, more than a third of all revenue. Latin America is the smallest region with 3.5 million.' },
  { ask: /by category/i, ...by('category', 'bars', 'The revenue of all sales per category.'), answer: 'Services stand out with 24 million dollars, almost three quarters of all revenue.' },
  { ask: /share/i, ...by('category', 'shares', 'The revenue of all sales per category.'), answer: 'Services bring almost three quarters of all revenue.' },
  { ask: /highest revenue/i, sql: 'SELECT id, date, region, category, quantity, revenue FROM sales ORDER BY revenue DESC LIMIT 10', chart: 'table', means: 'The ten sales with the highest revenue.', answer: 'Here are the records you asked for.' },
  { ask: /every sale|single sales/i, sql: 'SELECT * FROM sales', chart: 'table', means: 'All sales, one row each.', answer: 'Here are the records you asked for.' },
  { ask: /total revenue\b/i, sql: 'SELECT SUM(revenue) AS total_revenue, COUNT(*) AS sales FROM sales', means: 'The revenue and the number of all sales.', answer: 'The shop has made 32.6 million dollars with 1,244 sales.' },
  { ask: /10 newest (\w+)/i, build: (m) => ({ sql: `SELECT * FROM ${m[1]} LIMIT 10`, chart: 'table', means: `Ten rows of ${m[1]}.` }), answer: 'Here are the records you asked for.' },
  { ask: /people per city/i, sql: 'SELECT city, COUNT(*) AS people FROM staff GROUP BY city', database: 'Office', chart: 'bars', means: 'The number of people per city.', answer: 'Most people work in Pune.' },
  { ask: /visitors per city/i, sql: 'SELECT city, SUM(visitors) AS visitors FROM cities GROUP BY city ORDER BY visitors DESC', database: 'cities', chart: 'bars', means: 'All visitors, added up per city.', answer: 'Mumbai has the most visitors.' },
];

const match = (question) => {
  for (const q of QUESTIONS) {
    const found = q.ask.exec(question);
    if (found) return { ...q, ...q.build?.(found) };
  }
  return { sql: 'SELECT COUNT(*) AS sales FROM sales', means: 'The number of all sales.', answer: 'There were 1,244 sales.' };
};

function reply(prompt) {
  if (prompt.includes('Sort the message')) {
    const message = prompt.match(/The user sent this message:\n"(.*)"/)?.[1] ?? '';
    const before = prompt.match(/The question before this one was: "(.*)"/)?.[1];
    if (/^sales$/i.test(message)) return { kind: 'vague', suggestions: ['Show total sales by month', 'Show total sales by region'] };
    if (/poem/i.test(message)) return { kind: 'other', reason: 'I can only help with questions about the data.' };
    return { kind: 'data', question: before && /^and /i.test(message) ? 'Show revenue by month' : message };
  }
  if (prompt.includes('---SQL---')) {
    const found = match(prompt.match(/\nQuestion: (.*)/)?.[1] ?? '');
    const { sql, means, chart } = found.first && !prompt.includes('YOUR LAST TRY DID NOT WORK') ? found.first : found;
    const database = prompt.includes('DATABASE: the name') ? `DATABASE: ${found.database ?? 'Demo shop'}\n` : '';
    return `MEANS: ${means}\nPLAN:\n- read the sales\n- add up and sort\n${database}CHART: ${chart ?? 'table'}\n---SQL---\n${sql}`;
  }
  return match(prompt.match(/The question: "(.*)"/)?.[1] ?? '').answer;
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

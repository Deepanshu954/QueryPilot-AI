import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';

// jsdom has no canvas, so the charts are replaced by their numbers.
vi.mock('react-chartjs-2', () => {
  const fake = (type) => function FakeChart({ data }) {
    return <div data-testid={`chart-${type}`}>{JSON.stringify({ labels: data.labels, values: data.datasets.map((d) => d.data) })}</div>;
  };
  return { Line: fake('line'), Bar: fake('bar'), Pie: fake('pie') };
});

import App from '../App';

const DEMO = { name: 'Demo Sales Warehouse', kind: 'SQLite', tables: ['products', 'sales'], problem: null, own: false };
const column = (name, kind = 'number', more = {}) => ({ name, kind, adds_up: kind === 'number', unit: null, total: null, ...more });
const REGIONS = {
  answer: 'North America leads.', question: 'Show revenue by region', generated_sql: 'SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region', sql_ran: true, database: DEMO.name, execution_plan: '- add up the revenue',
  query_results: [{ region: 'North America', revenue: 300 }, { region: 'Europe', revenue: 200 }],
  columns: [column('region', 'text'), column('revenue', 'number', { unit: '$', total: 500 })], cut: false,
  dashboard: { title: 'Revenue', charts: [{ id: 'chart-1', type: 'bar', title: 'By region', data_source_col_x: 'region', data_source_col_y: 'revenue' }] },
  insights: [], forecast: null, has_forecast_potential: false, has_explainability_potential: false, clarification_questions: null, business_context: [], agent_timeline: [],
};

let routes;
let sent;
let hold; // while set, questions wait for this promise

function streamOf(events) {
  return new Response(new ReadableStream({
    start(controller) {
      for (const event of events) controller.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`));
      controller.close();
    },
  }));
}

beforeEach(() => {
  sent = [];
  hold = null;
  routes = {
    'GET /api/session': { access: 'full', can_connect: true, password_needed: false },
    'GET /api/sources': { sources: [DEMO], notice: null },
    'POST /api/chat/stream': REGIONS,
  };
  vi.stubGlobal('fetch', vi.fn(async (url, { method = 'GET', body, signal } = {}) => {
    const path = `${method} ${url.split('?')[0]}`;
    sent.push({ path, url, body: body && JSON.parse(body), signal });
    let reply = routes[path];
    if (typeof reply === 'function') reply = reply(body && JSON.parse(body));
    if (path === 'POST /api/chat/stream' && !(reply instanceof Response)) {
      if (hold) await Promise.race([hold, new Promise((_, no) => signal?.addEventListener('abort', () => no(new DOMException('', 'AbortError'))))]);
      return streamOf([{ type: 'progress', step: 'Writing the SQL' }, { type: 'complete', data: reply }]);
    }
    if (reply instanceof Response) return reply;
    if (reply === undefined) return new Response('{"detail":"Not found"}', { status: 404 });
    return new Response(JSON.stringify(reply), { status: 200 });
  }));
  Element.prototype.scrollIntoView = vi.fn();
  window.innerWidth = 1400;
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  delete document.documentElement.dataset.theme;
});

const refuse = (status, detail) => () => new Response(JSON.stringify({ detail }), { status });
const box = () => screen.findByPlaceholderText(/Ask a business question/i);
const questions = () => sent.filter((s) => s.path === 'POST /api/chat/stream').map((s) => s.body);

async function ask(question) {
  const input = await box();
  fireEvent.change(input, { target: { value: question } });
  fireEvent.keyDown(input, { key: 'Enter' });
  return input;
}

describe('asking', () => {
  it('shows the answer, the total, the table and the query', async () => {
    render(<App />);
    await ask('Show revenue by region');
    expect(await screen.findByText('North America leads.')).toBeInTheDocument();
    expect(screen.getByText('$500')).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Europe' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /SQL Transparency/i }));
    expect(screen.getByText(REGIONS.generated_sql)).toBeInTheDocument();
    expect(screen.getByText(/Checked and run read-only on Demo Sales Warehouse/i)).toBeInTheDocument();
  });

  it('ignores Enter while a question is running and keeps what was typed', async () => {
    let release;
    hold = new Promise((done) => { release = done; });
    render(<App />);
    await ask('First question');
    const input = await ask('Second question');
    expect(questions()).toHaveLength(1);
    expect(input).toHaveValue('Second question');
    await act(async () => release());
    await screen.findByText('North America leads.');
    fireEvent.keyDown(input, { key: 'Enter' });
    await waitFor(() => expect(questions()).toHaveLength(2));
  });

  it('can be stopped', async () => {
    hold = new Promise(() => {});
    render(<App />);
    await ask('A long question');
    fireEvent.click(await screen.findByRole('button', { name: 'Stop' }));
    expect(await screen.findByText('Stopped.')).toBeInTheDocument();
    expect(sent.at(-1).signal.aborted).toBe(true);
  });

  it('sends a suggestion as a complete question, together with the question before', async () => {
    routes['POST /api/chat/stream'] = (body) => (body.query === 'sales' ? { ...REGIONS, question: 'sales', answer: 'Did you mean one of these?', sql_ran: false, generated_sql: null, query_results: null, columns: [], dashboard: null, clarification_questions: ['Show total sales by month'] } : REGIONS);
    render(<App />);
    await ask('sales');
    fireEvent.click(await screen.findByRole('button', { name: 'Show total sales by month' }));
    await screen.findByText('North America leads.');
    expect(questions()[1]).toMatchObject({ query: 'Show total sales by month', previous: 'sales' });
  });

  it('sends the question before with a follow-up, as it was understood', async () => {
    render(<App />);
    await ask('revenue by region pls');
    await screen.findByText('North America leads.');
    await ask('and by month?');
    await waitFor(() => expect(questions()).toHaveLength(2));
    expect(questions()[0].previous).toBeUndefined();
    expect(questions()[1].previous).toBe('Show revenue by region');
  });

  it('shows why a question was refused, and offers to try again', async () => {
    routes['POST /api/chat/stream'] = refuse(429, 'That is enough for now.');
    render(<App />);
    await ask('Show revenue by region');
    expect(await screen.findByText('That is enough for now.')).toBeInTheDocument();
    routes['POST /api/chat/stream'] = REGIONS;
    fireEvent.click(screen.getByRole('button', { name: /Try again/i }));
    expect(await screen.findByText('North America leads.')).toBeInTheDocument();
    expect(questions().map((q) => q.query)).toEqual(['Show revenue by region', 'Show revenue by region']);
  });

  it('offers to try again when the AI was away', async () => {
    routes['POST /api/chat/stream'] = { ...REGIONS, answer: 'The AI is busy.', problem: 'ai', generated_sql: null, sql_ran: false, query_results: null, columns: [], dashboard: null };
    render(<App />);
    await ask('Show revenue by region');
    expect(await screen.findByText('The AI is busy.')).toBeInTheDocument();
    expect(screen.queryByText('Executive Summary')).not.toBeInTheDocument();
    routes['POST /api/chat/stream'] = REGIONS;
    fireEvent.click(screen.getByRole('button', { name: /Try again/i }));
    expect(await screen.findByText('North America leads.')).toBeInTheDocument();
  });

  it('never calls a refused query safe', async () => {
    routes['POST /api/chat/stream'] = { ...REGIONS, answer: 'I can only read data.', problem: 'security', generated_sql: 'DELETE FROM sales', sql_ran: false, database: null, query_results: null, columns: [], dashboard: null };
    render(<App />);
    await ask('delete all sales');
    await screen.findByText('I can only read data.');
    expect(screen.queryByText('Executive Summary')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /SQL Transparency/i }));
    expect(screen.getByText(/This query did not run/i)).toBeInTheDocument();
    expect(screen.queryByText(/read-only on/i)).not.toBeInTheDocument();
  });
});

describe('results', () => {
  it('writes large numbers with separators, but not ids and years', async () => {
    routes['POST /api/chat/stream'] = { ...REGIONS, query_results: [{ product_id: 12345, year: 2026, revenue: 1234567.5 }], columns: [column('product_id', 'id'), column('year', 'time'), column('revenue')] };
    render(<App />);
    await ask('x');
    expect(await screen.findByRole('cell', { name: '1,234,567.5' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '12345' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '2026' })).toBeInTheDocument();
  });

  it('starts reading at the question, not at the end of a long answer', async () => {
    render(<App />);
    await ask('Show revenue by region');
    await screen.findByText('North America leads.');
    expect(Element.prototype.scrollIntoView.mock.contexts.at(-1)).toHaveTextContent('Show revenue by region');
    expect(Element.prototype.scrollIntoView.mock.contexts.at(-1)).not.toHaveTextContent('North America leads.');
  });

  const many = Array.from({ length: 60 }, (_, i) => ({ id: i, name: `row ${i}` }));

  it('shows the first rows, then all, and says when the database has more', async () => {
    routes['POST /api/chat/stream'] = { ...REGIONS, query_results: many, cut: true, dashboard: null, columns: [column('id', 'id'), column('name', 'text')] };
    render(<App />);
    await ask('all rows');
    expect(await screen.findByText(/Showing 50 of the first 60 rows. The database has more/i)).toBeInTheDocument();
    expect(screen.queryByText('row 59')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Show all 60/i }));
    expect(screen.getByText('row 59')).toBeInTheDocument();
  });

  it('can be downloaded even without a chart', async () => {
    routes['POST /api/chat/stream'] = { ...REGIONS, dashboard: null };
    URL.createObjectURL = vi.fn(() => 'blob:x');
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    render(<App />);
    await ask('x');
    fireEvent.click(await screen.findByRole('button', { name: /Download CSV/i }));
    expect(click).toHaveBeenCalledTimes(1);
    click.mockRestore();
  });

  it('opens and closes the charts', async () => {
    render(<App />);
    await ask('x');
    fireEvent.click(await screen.findByRole('button', { name: /View charts/i }));
    expect(await screen.findByTestId('chart-bar')).toHaveTextContent('North America');
    fireEvent.click(screen.getByRole('button', { name: 'Close charts' }));
    expect(screen.queryByTestId('chart-bar')).not.toBeInTheDocument();
  });

  it('makes a forecast on request and shows what it is for', async () => {
    routes['POST /api/chat/stream'] = { ...REGIONS, has_forecast_potential: true };
    routes['POST /api/forecast'] = { expected_value: '1,234', expected_number: 1234, horizon: 'next month', confidence_interval: '1,000 to 1,500', model_used: 'Prophet (a lasting trend)', drivers: ['30 points in time'], forecast_data: { dates: ['2026-06-01', '2026-07-01'], actual: [1100, null], forecast: [1100, 1234] } };
    render(<App />);
    await ask('x');
    fireEvent.click(await screen.findByRole('button', { name: /Generate Forecast/i }));
    expect(await screen.findByText('1,234')).toBeInTheDocument();
    expect(screen.getByText(/Expected for the next month/i)).toBeInTheDocument();
    expect(sent.at(-1).body).toMatchObject({ sql_query: REGIONS.generated_sql, database: DEMO.name });
  });

  it('explains when drivers cannot be found', async () => {
    routes['POST /api/chat/stream'] = { ...REGIONS, has_explainability_potential: true };
    routes['POST /api/explain'] = refuse(400, 'This needs at least 30 rows, and there are 2.');
    render(<App />);
    await ask('x');
    fireEvent.click(await screen.findByRole('button', { name: /Analyze Drivers/i }));
    expect(await screen.findByText(/at least 30 rows/i)).toBeInTheDocument();
  });
});

describe('databases', () => {
  it('connects one and shows what was really found', async () => {
    routes['POST /api/sources'] = { name: 'Office', kind: 'SQLite', tables: ['rooms', 'staff'], columns: 5 };
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Add Connection/i }));
    const dialog = screen.getByRole('dialog', { name: /Connect a database/i });
    fireEvent.click(within(dialog).getByRole('button', { name: /^SQLite/i }));
    fireEvent.change(within(dialog).getByLabelText('Name'), { target: { value: 'Office' } });
    fireEvent.change(within(dialog).getByLabelText('Address'), { target: { value: 'sqlite:///office.db' } });
    routes['GET /api/sources'] = { sources: [DEMO, { ...DEMO, name: 'Office', own: true }], notice: null };
    fireEvent.click(within(dialog).getByRole('button', { name: /Connect$/i }));
    expect(await within(dialog).findByText(/2 tables with 5 columns/i)).toBeInTheDocument();
    expect(within(dialog).queryByText(/Embeddings|Knowledge Base/i)).not.toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /^Office/ })).toBeInTheDocument();
  });

  it('explains why one cannot be connected and keeps the form', async () => {
    routes['POST /api/sources'] = refuse(400, 'There is no SQLite file called “offic.db”.');
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Add Connection/i }));
    fireEvent.click(screen.getByRole('button', { name: /^SQLite/i }));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Office' } });
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'sqlite:///offic.db' } });
    fireEvent.click(screen.getByRole('button', { name: /Connect$/i }));
    expect(await screen.findByText(/no SQLite file/i)).toBeInTheDocument();
    expect(screen.getByLabelText('Address')).toHaveValue('sqlite:///offic.db');
  });

  it('shows which one does not answer, and a problem in the settings', async () => {
    routes['GET /api/sources'] = { sources: [DEMO, { ...DEMO, name: 'Office', tables: [], problem: 'The database does not answer: timeout', own: true }], notice: 'The database from the settings is not connected.' };
    render(<App />);
    expect(await screen.findByRole('button', { name: /Office.*does not answer/i })).toBeInTheDocument();
    expect(screen.getByText('The database from the settings is not connected.')).toBeInTheDocument();
  });

  it('asks before one is removed', async () => {
    routes['DELETE /api/sources/Demo%20Sales%20Warehouse'] = { status: 'ok' };
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect Demo Sales Warehouse' }));
    expect(sent.some((s) => s.path.startsWith('DELETE'))).toBe(false);
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Disconnect' }));
    await waitFor(() => expect(sent.some((s) => s.path.startsWith('DELETE'))).toBe(true));
  });

  it('shows the rows of a table', async () => {
    routes['GET /api/preview'] = { tables: ['products', 'sales'], table: 'products', columns: ['product_id', 'name'], rows: [{ product_id: 1, name: 'Cloud Storage 1TB' }], cut: false };
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /^Demo Sales Warehouse/ }));
    expect(await screen.findByText('Cloud Storage 1TB')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'sales' }));
    await waitFor(() => expect(sent.at(-1).url).toContain('table=sales'));
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByText('Cloud Storage 1TB')).not.toBeInTheDocument();
  });

  it('suggests questions about the databases that are there', async () => {
    routes['GET /api/sources'] = { sources: [{ ...DEMO, name: 'Office', tables: ['staff'], own: true }], notice: null };
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Show the first 10 records of staff/i }));
    await waitFor(() => expect(questions()[0].query).toMatch(/staff/));
  });
});

describe('access', () => {
  it('asks for the password first', async () => {
    routes['GET /api/session'] = { access: 'locked', can_connect: false, password_needed: true };
    routes['POST /api/login'] = refuse(401, 'This is not the right password.');
    render(<App />);
    const password = await screen.findByLabelText('Password');
    expect(screen.queryByPlaceholderText(/Ask a business question/i)).not.toBeInTheDocument();
    fireEvent.change(password, { target: { value: 'wrong' } });
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }));
    expect(await screen.findByText('This is not the right password.')).toBeInTheDocument();
    routes['POST /api/login'] = () => (routes['GET /api/session'] = { access: 'full', can_connect: true, password_needed: true });
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }));
    expect(await box()).toBeInTheDocument();
    routes['POST /api/logout'] = () => {
      routes['GET /api/session'] = { access: 'locked', can_connect: false, password_needed: true };
      return { status: 'ok' };
    };
    fireEvent.click(screen.getByRole('button', { name: 'Log out' }));
    expect(await screen.findByLabelText('Password')).toBeInTheDocument();
  });

  it('tells guests that they are in the demo shop', async () => {
    routes['GET /api/session'] = { access: 'guest', can_connect: false, password_needed: false };
    render(<App />);
    expect(await screen.findByText(/You are using the demo shop/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Add Connection/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Disconnect/i })).not.toBeInTheDocument();
  });

  it('says when the server is not running, and can look again', async () => {
    const working = globalThis.fetch;
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    render(<App />);
    expect(await screen.findByText(/cannot reach the server/i)).toBeInTheDocument();
    vi.stubGlobal('fetch', working);
    fireEvent.click(screen.getByRole('button', { name: /Try again/i }));
    expect(await screen.findByRole('button', { name: /^Demo Sales Warehouse/ })).toBeInTheDocument();
  });
});

describe('preferences', () => {
  it('change the theme now and are remembered', async () => {
    const { unmount } = render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Preferences' }));
    fireEvent.change(screen.getByLabelText('Theme'), { target: { value: 'light' } });
    expect(document.documentElement.dataset.theme).toBe('light');
    unmount();
    delete document.documentElement.dataset.theme;
    render(<App />);
    await box();
    expect(document.documentElement.dataset.theme).toBe('light');
  });

  it('can hide the steps', async () => {
    hold = new Promise(() => {});
    localStorage.setItem('querypilot.settings', JSON.stringify({ theme: 'dark', steps: false }));
    render(<App />);
    await ask('x');
    expect(await screen.findByText('Working on it…')).toBeInTheDocument();
  });
});

describe('phones', () => {
  it('start with the menu closed, and close it after a choice', async () => {
    window.innerWidth = 390;
    render(<App />);
    await box();
    expect(screen.queryByRole('button', { name: /New Analysis/i })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Open menu' }));
    fireEvent.click(screen.getByRole('button', { name: /New Analysis/i }));
    expect(screen.queryByRole('button', { name: /New Analysis/i })).not.toBeInTheDocument();
  });
});

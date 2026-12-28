import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { Api } from './api/api';
import { MemoryFiles } from './api/files';
import type { Answer } from './api/types';
import App from './App';
import { ConversationStore } from './domain/conversations';
import { column, months, REGIONS, table } from './test/samples';
import { DEMO, FakeServer, refusal } from './test/server';

let server: FakeServer;
let files: MemoryFiles;

beforeEach(() => {
  server = new FakeServer();
  files = new MemoryFiles();
});

/** Opens the page and waits until it knows who is asking. */
async function open() {
  const page = render(<App api={new Api({ fetch: server.fetch, files, pauses: [0, 0] })} store={new ConversationStore(localStorage)} />);
  await screen.findByRole('navigation');
  return page;
}
const field = () => screen.getByLabelText('Your question') as HTMLTextAreaElement;
function type(question: string, key = {}) {
  fireEvent.change(field(), { target: { value: question } });
  fireEvent.keyDown(field(), { key: 'Enter', ...key });
}
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
const answerWith = (answer: Answer) => { server.replies['POST /api/questions'] = answer; };
async function askFor(answer: Answer, question = 'Show me') {
  answerWith(answer);
  const page = await open();
  type(question);
  await screen.findByRole('button', { name: /See how/ });
  return page;
}

describe('asking', () => {
  it('shows the words, the meaning, the total, the chart and the query', async () => {
    await open();
    type('Show revenue by region');
    expect(await screen.findByText('North America leads.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Show revenue by region' })).toBeInTheDocument();
    expect(screen.getByText('The revenue of all sales per region.')).toBeInTheDocument();
    expect(within(screen.getByText('revenue in total').parentElement!).getByText('$500')).toBeInTheDocument();
    // The largest comes first, whatever the order of the query was.
    expect(screen.getAllByRole('button', { name: /% of all/ }).map((b) => b.textContent)).toEqual(['North America$30060% of all', 'Europe$20040% of all']);
    click('Show the SQL');
    expect(screen.getByLabelText(/SQL of this answer/)).toHaveValue('SELECT region, SUM(revenue) AS revenue\nFROM sales\nGROUP BY region');
    expect(screen.getByText(/Checked, and run read-only on Demo shop/)).toBeInTheDocument();
  });

  it('shows the way of the question, and the table before the words are written', async () => {
    let release = () => {};
    server.hold = new Promise((done) => { release = done; });
    await open();
    type('Show revenue by region');
    expect(await screen.findByText('Reading the question and writing the SQL…')).toBeInTheDocument();
    expect(await screen.findByText('Europe')).toBeInTheDocument();
    expect(screen.queryByText('North America leads.')).not.toBeInTheDocument();
    await act(async () => release());
    expect(await screen.findByText('North America leads.')).toBeInTheDocument();
    click(/See how/);
    expect(screen.getByText('Writing the SQL')).toBeInTheDocument();
  });

  describe('when the next question is sent before the answer is complete', () => {
    let release = () => {};
    /** The table is there and the words are still on their way. Then somebody asks on. */
    async function askTooEarly() {
      server.hold = new Promise((done) => { release = done; });
      await open();
      type('Show revenue by region');
      await screen.findByRole('button', { name: 'Stop' });
      type('and by month?');
      expect(server.questions).toHaveLength(1);
      expect(field()).toHaveValue('and by month?');
    }
    const note = () => screen.queryByText('Asked when this answer is complete.');

    it('waits, says so, and is asked by itself', async () => {
      await askTooEarly();
      expect(note()).toBeInTheDocument();
      await act(async () => release());
      await waitFor(() => expect(server.questions).toHaveLength(2));
      expect(server.questions[1]).toMatchObject({ question: 'and by month?', previous: { question: 'Show revenue by region', sql: REGIONS.sql } }); // it continues the complete answer
      expect(field()).toHaveValue('');
      expect(note()).not.toBeInTheDocument();
    });

    it('is not asked when it was changed after that', async () => {
      await askTooEarly();
      fireEvent.change(field(), { target: { value: 'and by mon' } });
      expect(note()).not.toBeInTheDocument();
      await act(async () => release());
      await screen.findByText('North America leads.');
      expect(screen.getByRole('button', { name: 'Ask' })).toBeEnabled();
      expect(server.questions).toHaveLength(1);
      expect(field()).toHaveValue('and by mon');
    });

    it('comes next when the running one is stopped', async () => {
      await askTooEarly();
      click('Stop');
      await waitFor(() => expect(server.questions.map((q) => q.question)).toEqual(['Show revenue by region', 'and by month?']));
    });
  });

  it('can be stopped', async () => {
    server.hold = new Promise(() => {});
    await open();
    type('A long question');
    fireEvent.click(await screen.findByRole('button', { name: 'Stop' }));
    expect(await screen.findByText('Stopped.')).toBeInTheDocument();
    expect(server.requests('POST /api/questions')[0].signal!.aborted).toBe(true);
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled();
  });

  it('lets questions in two conversations run side by side', async () => {
    let release = () => {};
    server.hold = new Promise((done) => { release = done; });
    await open();
    type('First question');
    await screen.findByRole('button', { name: 'Stop' });
    click('New question');
    expect(screen.queryByRole('button', { name: 'Stop' })).not.toBeInTheDocument(); // nothing runs in this one
    type('Second question');
    await waitFor(() => expect(server.questions.map((q) => q.question)).toEqual(['First question', 'Second question']));
    fireEvent.click(await screen.findByRole('button', { name: 'Stop' }));
    expect(await screen.findByText('Stopped.')).toBeInTheDocument();
    await act(async () => release());
    fireEvent.click(within(screen.getByRole('navigation')).getByRole('button', { name: 'First question' }));
    expect(await screen.findByText('North America leads.')).toBeInTheDocument(); // it was not stopped with the other
  });

  it('stops working on a question that is deleted', async () => {
    server.hold = new Promise(() => {});
    await open();
    type('First question');
    await screen.findByRole('button', { name: 'Stop' });
    click('Forget “First question”');
    expect(server.requests('POST /api/questions')[0].signal!.aborted).toBe(true);
    expect(screen.getByRole('heading', { name: 'What do you want to know?' })).toBeInTheDocument();
  });

  it('starts from an idea, and goes on with the next one', async () => {
    await open();
    click('Show revenue by month');
    await screen.findByText('North America leads.');
    expect(server.questions[0]).toMatchObject({ question: 'Show revenue by month' });
    fireEvent.click(within(screen.getByRole('group', { name: 'Ask next' })).getByRole('button', { name: 'Show revenue by month' }));
    await waitFor(() => expect(server.questions).toHaveLength(2));
  });

  it('asks back when a question is not clear, and takes the choice as a complete question', async () => {
    server.replies['POST /api/questions'] = ({ json }) => (json.question === 'sales' ? { question: 'sales', answer: 'Did you mean one of these?', suggestions: ['Show total sales by month'] } : REGIONS);
    await open();
    type('sales');
    fireEvent.click(await screen.findByRole('button', { name: 'Show total sales by month' }));
    await screen.findByText('North America leads.');
    expect(server.questions[1]).toMatchObject({ question: 'Show total sales by month', previous: { question: 'sales' } });
  });

  it('sends the question before with a follow-up, as it was understood, together with its query', async () => {
    await open();
    type('revenue by region pls');
    await screen.findByText('North America leads.');
    type('and by month?');
    await waitFor(() => expect(server.questions).toHaveLength(2));
    expect(server.questions[0].previous).toBeUndefined();
    expect(server.questions[1].previous).toEqual({ question: 'Show revenue by region', sql: REGIONS.sql });
  });

  it('shows why a question was refused, and offers to try again', async () => {
    server.replies['POST /api/questions'] = refusal(429, 'That is enough for now.');
    await open();
    type('Show revenue by region');
    expect(await screen.findByText('That is enough for now.')).toBeInTheDocument();
    answerWith(REGIONS);
    click('Try again');
    expect(await screen.findByText('North America leads.')).toBeInTheDocument();
  });

  it('offers to try again when the AI was away', async () => {
    await askFor({ answer: 'The AI is busy.', problem: 'ai' });
    expect(screen.getByText('The AI is busy.')).toBeInTheDocument();
    answerWith(REGIONS);
    click('Try again');
    expect(await screen.findByText('North America leads.')).toBeInTheDocument();
  });

  it('never calls a refused query safe', async () => {
    await askFor({ answer: 'I can only read data.', problem: 'security', sql: 'DELETE FROM sales' });
    expect(screen.queryByText('Calculated')).not.toBeInTheDocument();
    click('Show the SQL');
    expect(screen.getByText('This query did not run')).toBeInTheDocument();
    expect(screen.queryByText(/read-only on/)).not.toBeInTheDocument();
  });

  it('is no dead end when a question cannot be answered', async () => {
    await askFor({ answer: 'I can only help with questions about the data.' });
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument(); // it would end the same way
    fireEvent.click(within(screen.getByRole('group', { name: 'Ask next' })).getByRole('button', { name: 'Show revenue by month' }));
    await waitFor(() => expect(server.questions.at(-1)).toMatchObject({ question: 'Show revenue by month' }));
  });

  it('is easy from the keyboard', async () => {
    await open();
    fireEvent.keyDown(document.body, { key: '/' });
    expect(field()).toHaveFocus();
    type('a line', { shiftKey: true }); // a new line, and not the end
    expect(server.questions).toHaveLength(0);
    type('Show revenue by region');
    await screen.findByText('North America leads.');
    fireEvent.keyDown(field(), { key: 'ArrowUp' });
    expect(field()).toHaveValue('Show revenue by region');
  });

  it('goes to the start of a new question, not to the end of a long answer', async () => {
    await open();
    const scroll = vi.mocked(Element.prototype.scrollIntoView);
    type('Show revenue by region');
    await screen.findByText('North America leads.');
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ block: 'start' }));
    expect((scroll.mock.contexts[0] as HTMLElement).textContent).toMatch(/^Show revenue by region/);
  });
});

describe('results', () => {
  const chart = () => screen.getByRole('group', { name: /Use the arrow keys/ });

  it('can be shown in other ways', async () => {
    await askFor(REGIONS);
    fireEvent.click(screen.getByLabelText('Shares'));
    expect(screen.getByRole('button', { name: /North America ?60%/ })).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('Table'));
    expect(screen.getByRole('cell', { name: 'Europe' })).toBeInTheDocument();
  });

  it('can show another column', async () => {
    const result = table([column('region', 'text'), column('revenue'), column('sales')], [['Europe', 200, 7], ['North America', 300, 9]]);
    await askFor({ ...REGIONS, result });
    fireEvent.change(screen.getByLabelText('Number'), { target: { value: 'sales' } });
    expect(screen.getByRole('button', { name: /North America.*9/ })).toBeInTheDocument();
  });

  it('leads from a bar to the next question', async () => {
    await askFor(REGIONS);
    click(/^Europe/);
    fireEvent.click(screen.getByRole('button', { name: 'Show revenue by month for region Europe' }));
    await waitFor(() => expect(server.questions.at(-1)).toMatchObject({ question: 'Show revenue by month for region Europe' }));
  });

  it('leads from a tap on a point to the next question', async () => {
    await askFor({ ...REGIONS, result: months(12) });
    fireEvent.click(chart().querySelector('svg')!, { clientX: 660 }); // a finger sends no movement before
    expect(screen.getByRole('button', { name: 'Show revenue by region in December 2024' })).toBeInTheDocument();
    expect(screen.getByText('$111')).toBeInTheDocument();
  });

  it('can be read with the arrow keys', async () => {
    await askFor({ ...REGIONS, result: months(12) });
    for (const key of ['ArrowRight', 'ArrowRight']) fireEvent.keyDown(chart(), { key });
    expect(within(chart()).getByRole('status')).toHaveTextContent('February 2024$101');
    fireEvent.keyDown(chart(), { key: 'Escape' });
    expect(within(chart()).queryByRole('status')).not.toBeInTheDocument();
  });

  it('shows where a finding is', async () => {
    await askFor({ ...REGIONS, result: months(12), findings: [{ kind: 'unusual', title: 'March 2024 stands out', text: 'It is far above.', points: ['2024-03'] }] });
    expect(document.querySelectorAll('.unusual')).toHaveLength(1);
    fireEvent.focus(screen.getByRole('button', { name: /March 2024 stands out/ }));
    expect(document.querySelectorAll('.focus-line')).toHaveLength(1);
  });

  it('writes large numbers with separators, but not ids and years', async () => {
    const result = table([column('order_id', 'id'), column('year', 'time'), column('revenue', 'number', { unit: '$' })], [[12345, 2024, 1234567.891], [12346, 2025, null]]);
    await askFor({ ...REGIONS, result, chart: 'table' });
    expect(screen.getAllByRole('cell').map((c) => c.textContent)).toEqual(['12345', '2024', '$1,234,567.89', '12346', '2025', 'empty']);
  });

  it('sorts and searches rows', async () => {
    const result = table([column('id', 'id'), column('city', 'text'), column('people')], Array.from({ length: 30 }, (_, i) => [i, `City ${i}`, (i * 7) % 30]), true);
    await askFor({ ...REGIONS, result, chart: 'table' });
    expect(screen.getAllByRole('row')).toHaveLength(26);
    click(/Show 5 more of 30/);
    expect(screen.getAllByRole('row')).toHaveLength(31);
    expect(screen.getByText(/These are the first 30 rows/)).toBeInTheDocument();
    click(/^people/);
    expect(within(screen.getAllByRole('row')[1]).getByText('29')).toBeInTheDocument(); // numbers begin with the largest
    fireEvent.change(screen.getByLabelText('Search in the rows'), { target: { value: 'city 2' } });
    expect(screen.getAllByRole('row')).toHaveLength(12);
  });

  it('makes a forecast on request', async () => {
    const future = [{ label: '2025-01', value: 120, low: 100, high: 140 }];
    server.replies['POST /api/forecast'] = { metric: 'revenue', unit: '$', horizon: 'next month (January 2025)', expected: 120, low: 100, high: 140, method: 'Prophet', reason: 'a trend', past: months(12).rows.map(([label, value]) => ({ label, value })), future };
    await askFor({ ...REGIONS, result: months(12), can: { forecast: true, drivers: false } });
    click('Forecast');
    const expected = await screen.findByText('Expected for the next month (January 2025)');
    expect(within(expected.parentElement!).getByText('$120')).toBeInTheDocument();
    expect(screen.getByLabelText('Forecast')).toBeChecked(); // the picture shows it at once
    expect(server.requests('POST /api/forecast')[0].json).toEqual({ sql: REGIONS.sql, database: 'Demo shop' });
    expect(screen.queryByRole('button', { name: 'Forecast' })).not.toBeInTheDocument();
  });

  it('finds drivers, or explains why there are none', async () => {
    server.replies['POST /api/drivers'] = refusal(400, 'This needs at least 30 rows.');
    await askFor(REGIONS);
    click('Find drivers');
    expect(await screen.findByText('This needs at least 30 rows.')).toBeInTheDocument();
    server.replies['POST /api/drivers'] = { metric: 'revenue', unit: '$', average: 26232, rows: 1244, quality: 0.92, drivers: [{ column: 'category', share: 0.65, effects: [{ label: 'Services', amount: 47600 }, { label: 'Software', amount: -13300 }] }] };
    click('Find drivers');
    expect(await screen.findByText('+$47.6K')).toBeInTheDocument();
    expect(screen.getByText('−$13.3K')).toBeInTheDocument();
    expect(screen.queryByText('This needs at least 30 rows.')).not.toBeInTheDocument();
  });

  it('runs a query of my own, without the AI', async () => {
    server.replies['POST /api/sql'] = { ...REGIONS, answer: undefined, question: undefined, sql: 'SELECT region, 1 AS n FROM sales', result: table([column('region', 'text'), column('n')], [['Europe', 7], ['Asia', 5]]) };
    await askFor(REGIONS);
    click('Show the SQL');
    expect(screen.getByRole('button', { name: 'Run my version' })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/SQL of this answer/), { target: { value: 'SELECT region, 1 AS n FROM sales' } });
    click('Run my version');
    expect(await screen.findByRole('heading', { name: 'Your own query' })).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /Asia/ })).toBeInTheDocument();
    expect(server.requests('POST /api/sql')[0].json).toEqual({ sql: 'SELECT region, 1 AS n FROM sales', database: 'Demo shop' });
    expect(server.questions).toHaveLength(1);
  });

  it('can be downloaded', async () => {
    const parts: BlobPart[][] = [];
    vi.stubGlobal('Blob', class { constructor(p: BlobPart[]) { parts.push(p); } });
    URL.createObjectURL = vi.fn(() => 'blob:x');
    URL.revokeObjectURL = vi.fn();
    const save = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    await askFor(REGIONS);
    click('Download');
    expect(save).toHaveBeenCalledTimes(1);
    expect(parts[0].join('')).toContain('North America,300');
    vi.unstubAllGlobals();
  });
});

describe('own data', () => {
  it('takes a CSV file, and forgets it again', async () => {
    server.replies['POST /api/files'] = { name: 'Cities', kind: 'CSV file', tables: ['cities'], columns: 3, rows: 12, file: 'mark-1' };
    await open();
    click('Use my own data');
    const file = new File(['city,visitors\nPune,5'], 'cities.csv');
    fireEvent.change(screen.getByLabelText(/Drop a CSV file/), { target: { files: [file] } });
    expect(await screen.findByText(/has 1 table with 3 columns and 12 rows/)).toBeInTheDocument();
    expect(server.requests('POST /api/files')[0]).toMatchObject({ url: '/api/files?name=cities.csv', body: file });
    expect(await files.get('mark-1')).toBe(file);

    server.replies['GET /api/databases'] = { databases: [DEMO, { name: 'Cities', kind: 'CSV file', own: true, problem: null, file: { mark: 'mark-1', missing: false }, tables: [] }], ideas: [], kinds: [], notice: null };
    server.replies['DELETE /api/databases/Cities'] = {};
    click('Start asking');
    click('New question');
    fireEvent.click(await screen.findByRole('button', { name: 'Add data' }));
    fireEvent.change(screen.getByLabelText(/Drop a CSV file/), { target: { files: [file] } }); // the lists are read again
    fireEvent.click(await screen.findByRole('button', { name: 'Remove Cities' }));
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }));
    await waitFor(async () => expect(await files.get('mark-1')).toBeUndefined());
  });

  it('connects a database with single fields', async () => {
    server.replies['POST /api/databases'] = ({ json }) => (json.name === 'Broken' ? refusal(400, 'There is no server at this address.') : { name: 'Shop', kind: 'PostgreSQL', tables: ['orders', 'people'], columns: 9 });
    await open();
    click('Add data');
    fireEvent.click(screen.getByLabelText('A database'));
    const fill = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    fill(/call it/, 'Broken');
    expect(screen.getByRole('button', { name: 'Connect' })).toBeDisabled();
    fill('Server', 'db.example.com');
    fill('Name of the database', 'shop');
    click('Connect');
    expect(await screen.findByText('There is no server at this address.')).toBeInTheDocument();
    expect(screen.getByLabelText('Server')).toHaveValue('db.example.com'); // nothing has to be typed twice
    fill(/call it/, 'Shop');
    click('Connect');
    expect(await screen.findByText(/has 2 tables with 9 columns/)).toBeInTheDocument();
    expect(server.requests('POST /api/databases')[1].json).toEqual({ name: 'Shop', kind: 'PostgreSQL', fields: { host: 'db.example.com', port: '', user: '', password: '', database: 'shop' } });
  });

  it('connects a database with one address', async () => {
    server.replies['POST /api/databases'] = { name: 'Shop', kind: 'PostgreSQL', tables: ['orders'], columns: 9 };
    await open();
    click('Add data');
    fireEvent.click(screen.getByLabelText('A database'));
    click(/I have an address/);
    fireEvent.change(screen.getByLabelText(/call it/), { target: { value: 'Shop' } });
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'postgresql://a:b@c/d' } });
    click('Connect');
    await screen.findByText(/has 1 table with 9 columns/);
    expect(server.requests('POST /api/databases')[0].json).toEqual({ name: 'Shop', kind: 'PostgreSQL', address: 'postgresql://a:b@c/d' });
  });

  it('shows what is inside of a table', async () => {
    server.replies['GET /api/databases/Demo shop/tables/sales'] = { columns: [column('date', 'time'), column('revenue')], rows: [['2024-01-01', 5000]], more: true, count: 1244 };
    await open();
    click('sales');
    const dialog = await screen.findByRole('dialog', { name: 'Demo shop' });
    expect(await within(dialog).findByText('5,000')).toBeInTheDocument();
    expect(within(dialog).getByText('1,244 rows')).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Show the 10 newest sales' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await waitFor(() => expect(server.questions[0]).toMatchObject({ question: 'Show the 10 newest sales' }));
  });

  it('shows which database does not answer, and a problem in the settings', async () => {
    server.replies['GET /api/databases'] = { databases: [{ ...DEMO, tables: [], problem: 'The database does not answer.' }], ideas: [], kinds: [], notice: 'SECRET_KEY is missing.' };
    await open();
    expect(await screen.findByText('The database does not answer.')).toBeInTheDocument();
    expect(screen.getByText('SECRET_KEY is missing.')).toBeInTheDocument();
  });
});

describe('access', () => {
  const locked = { access: 'locked', can_connect: false, password_needed: true };

  it('asks for the password first', async () => {
    server.replies['GET /api/session'] = locked;
    server.replies['POST /api/login'] = refusal(401, 'This password is not right.');
    render(<App api={new Api({ fetch: server.fetch, files })} />);
    fireEvent.change(await screen.findByLabelText(/Password/), { target: { value: 'wrong' } });
    click('Log in');
    expect(await screen.findByText('This password is not right.')).toBeInTheDocument();
    server.replies['POST /api/login'] = {};
    server.replies['GET /api/session'] = { access: 'full', can_connect: true, password_needed: true };
    click('Log in');
    expect(await screen.findByRole('button', { name: 'Log out' })).toBeInTheDocument();
  });

  it('forgets the questions when somebody logs out', async () => {
    server.replies['GET /api/session'] = { access: 'full', can_connect: true, password_needed: true };
    server.replies['POST /api/logout'] = {};
    await askFor(REGIONS, 'A private question');
    server.replies['GET /api/session'] = locked;
    click('Log out');
    await screen.findByLabelText(/Password/);
    expect(JSON.stringify(localStorage)).not.toContain('A private question');
  });

  it('asks for the password again when the session has ended', async () => {
    server.replies['POST /api/questions'] = refusal(401, 'Please log in.');
    await open();
    server.replies['GET /api/session'] = locked;
    type('Show revenue by region');
    expect(await screen.findByLabelText(/Password/)).toBeInTheDocument();
  });

  it('offers guests a file, but no database', async () => {
    server.replies['GET /api/session'] = { access: 'guest', can_connect: false, password_needed: false };
    await open();
    expect(screen.queryByRole('button', { name: 'Remove Demo shop' })).not.toBeInTheDocument();
    click('Add data');
    expect(screen.getByLabelText(/Drop a CSV file/)).toBeInTheDocument();
    expect(screen.queryByLabelText('A database')).not.toBeInTheDocument();
  });

  it('says when the server cannot be reached, and looks again', async () => {
    const working = server.replies['GET /api/session'];
    server.replies['GET /api/session'] = () => { throw new TypeError('network'); };
    render(<App api={new Api({ fetch: server.fetch, files })} />);
    expect(await screen.findByText(/cannot reach the server/)).toBeInTheDocument();
    server.replies['GET /api/session'] = working;
    click('Try again');
    expect(await screen.findByRole('navigation')).toBeInTheDocument();
    expect(screen.queryByText(/cannot reach the server/)).not.toBeInTheDocument();
  });
});

describe('what the page remembers', () => {
  it('keeps questions and answers in this browser', async () => {
    const page = await askFor(REGIONS, 'Show revenue by region');
    page.unmount();
    await open();
    expect(screen.getByRole('heading', { name: 'What do you want to know?' })).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole('navigation')).getByRole('button', { name: 'Show revenue by region' }));
    expect(server.questions).toHaveLength(1);
    expect(screen.getByText('North America leads.')).toBeInTheDocument();
    click('Forget “Show revenue by region”');
    expect(screen.queryByText('North America leads.')).not.toBeInTheDocument();
  });

  it('fetches a long answer again, because only a part of it was kept', async () => {
    const long = table([column('id', 'id'), column('n')], Array.from({ length: 500 }, (_, i) => [i, i]));
    server.replies['POST /api/sql'] = { ...REGIONS, result: long };
    const page = await askFor({ ...REGIONS, result: long, chart: 'table' }, 'A long list');
    page.unmount();
    await open();
    click('A long list');
    expect(screen.getByText(/Only the first 200 rows/)).toBeInTheDocument();
    click('Fetch all of them');
    expect(await screen.findByText(/more of 500/)).toBeInTheDocument();
    expect(screen.queryByText(/Only the first 200 rows/)).not.toBeInTheDocument();
  });

  it('survives an answer that cannot be shown', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {}); // React reports what went wrong
    const broken = { id: 'b', question: 'Broken', state: 'done', steps: [], answer: { result: { columns: null, rows: [[1], [2]] } } };
    const good = { id: 'g', question: 'Good', state: 'done', steps: [], answer: REGIONS };
    localStorage.setItem('querypilot.conversations', JSON.stringify([{ id: 'c', title: 'Broken', turns: [broken, good] }]));
    await open();
    click('Broken');
    expect(screen.getByText(/This answer cannot be shown/)).toBeInTheDocument();
    expect(screen.getByText('North America leads.')).toBeInTheDocument(); // the others can
    type('Show revenue by region');
    await waitFor(() => expect(server.questions).toHaveLength(1));
    vi.restoreAllMocks();
  });

  it('remembers the colours', async () => {
    const page = await open();
    fireEvent.click(screen.getByLabelText('Dark'));
    expect(document.documentElement.dataset.theme).toBe('dark');
    page.unmount();
    await open();
    expect(screen.getByLabelText('Dark')).toBeChecked();
    fireEvent.click(screen.getByLabelText('Auto'));
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });
});

describe('on a phone', () => {
  it('closes the menu after a choice', async () => {
    window.innerWidth = 390;
    await open();
    const app = document.querySelector<HTMLElement>('.app')!;
    expect(app.dataset.menu).toBe('false');
    click('Open menu');
    expect(app.dataset.menu).toBe('true');
    click('New question');
    expect(app.dataset.menu).toBe('false');
  });
});

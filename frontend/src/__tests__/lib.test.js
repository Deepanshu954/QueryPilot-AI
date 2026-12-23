import { afterEach, describe, expect, it, vi } from 'vitest';
import { cards, chartData, formatNumber, metric } from '../lib/charts';
import { toCsv } from '../lib/csv';
import { ask, request } from '../lib/api';
import { loadSettings, saveSettings } from '../lib/settings';

const number = (name, more = {}) => ({ name, kind: 'number', adds_up: true, unit: null, total: null, ...more });
const time = (name) => ({ name, kind: 'time', adds_up: false, unit: null, total: null });
const text = (name) => ({ name, kind: 'text', adds_up: false, unit: null, total: null });
const chart = (type, title = 'Revenue') => ({ id: 'c', type, title, data_source_col_x: 'x', data_source_col_y: 'y' });
const days = (n) => Array.from({ length: n }, (_, i) => ({ x: new Date(Date.UTC(2024, 0, 1 + i)).toISOString().slice(0, 10), y: i + 1 }));

describe('charts', () => {
  it('keeps the newest points of a long line and says so', () => {
    const rows = days(500);
    const { labels, values, note } = chartData(rows, chart('line'), [time('x'), number('y')]);
    expect(labels.at(-1)).toBe(rows[499].x);
    expect(values.at(-1)).toBe(500);
    expect(labels).toHaveLength(366);
    expect(note).toBe('The newest 366 of 500 points');
  });

  it('puts times in order, whatever order the rows have', () => {
    const rows = days(5).reverse();
    for (const type of ['line', 'bar']) expect(chartData(rows, chart(type), [time('x'), number('y')]).values).toEqual([1, 2, 3, 4, 5]);
  });

  it('sorts numbers as numbers and keeps the order of words', () => {
    const hours = [10, 2, 1].map((x) => ({ x, y: x }));
    expect(chartData(hours, chart('line'), [number('x'), number('y')]).labels).toEqual(['1', '2', '10']);
    const months = ['January', 'February', 'March'].map((x, i) => ({ x, y: i }));
    expect(chartData(months, chart('line'), [text('x'), number('y')]).labels).toEqual(['January', 'February', 'March']);
  });

  it('shows the largest bars and says how many are left out', () => {
    const rows = Array.from({ length: 40 }, (_, i) => ({ x: `shop ${i}`, y: i }));
    const { values, note } = chartData(rows, chart('bar'), [text('x'), number('y')]);
    expect(values[0]).toBe(39);
    expect(values).toHaveLength(25);
    expect(note).toBe('The largest 25 of 40');
  });

  it('puts small slices together, so a pie is always the whole', () => {
    const rows = Array.from({ length: 12 }, (_, i) => ({ x: `r${i}`, y: 10 }));
    const { labels, values } = chartData(rows, chart('pie'), [text('x'), number('y')]);
    expect(labels.at(-1)).toBe('4 others');
    expect(values.reduce((a, b) => a + b)).toBe(120);
  });

  it('adds up rows with the same label, but averages averages', () => {
    const rows = [{ x: 'a', y: 10 }, { x: 'a', y: 20 }];
    expect(chartData(rows, chart('bar'), [text('x'), number('y')]).values).toEqual([30]);
    expect(chartData(rows, chart('bar'), [text('x'), number('y', { adds_up: false })]).values).toEqual([15]);
  });

  it('tells zero, nothing and a missing name apart', () => {
    const { labels, values } = chartData([{ x: 0, y: 0 }, { x: null, y: 5 }, { x: 2, y: null }], chart('line'), [text('x'), number('y')]);
    expect(labels).toEqual(['0', '(empty)', '2']);
    expect(values).toEqual([0, 5, null]);
  });

  it('finds a column for the names when the layout has none', () => {
    const { labels } = chartData([{ region: 'North', y: 1 }], { ...chart('bar'), data_source_col_x: 'nope' }, [text('region'), number('y')]);
    expect(labels).toEqual(['North']);
  });
});

describe('metric cards', () => {
  const rows = days(100);
  const columns = [time('x'), number('y')];

  it('uses all rows, not only the ones in a chart', () => {
    expect(metric(rows, chart('metric', 'Total revenue'), columns)).toEqual({ value: '5,050', subtitle: 'Total' });
    expect(metric(rows, chart('metric', 'Latest revenue'), columns)).toEqual({ value: '100', subtitle: rows[99].x });
    expect(metric([...rows].reverse(), chart('metric', 'Current revenue'), columns).value).toBe('100');
    expect(metric(rows, chart('metric', 'Highest day'), columns)).toEqual({ value: '100', subtitle: rows[99].x });
    expect(metric(rows, chart('metric', 'Lowest day'), columns)).toEqual({ value: '1', subtitle: rows[0].x });
    expect(metric(rows, chart('metric', 'Average revenue'), columns)).toEqual({ value: '50.5', subtitle: 'Average' });
  });

  it('never adds up what does not add up', () => {
    expect(metric(rows, chart('metric', 'Average price per order'), [time('x'), number('y', { adds_up: false })]).subtitle).toBe('Average');
    expect(metric(rows, chart('metric', 'Price'), [time('x'), number('y', { adds_up: false })])).toEqual({ value: '50.5', subtitle: 'Average' });
  });

  it('shows the unit, and says when there are more rows than it knows', () => {
    expect(metric([{ x: 'a', y: 1200 }], chart('metric'), [text('x'), number('y', { unit: '$' })]).value).toBe('$1,200');
    expect(metric(rows, chart('metric', 'Total'), columns, true).subtitle).toBe('Total of the rows shown');
    expect(metric([], chart('metric'), columns)).toEqual({ value: '–', subtitle: 'No data' });
  });
});

describe('number cards', () => {
  it('shows the totals the server found', () => {
    expect(cards([number('revenue', { unit: '$', total: 32632140 }), number('visitors', { total: 5000000 }), number('avg_price', { adds_up: false }), text('region')])).toEqual([
      { label: 'revenue', value: '$32.6M' },
      { label: 'visitors', value: '5M' },
    ]);
  });

  it('writes numbers of every size', () => {
    expect([0, 12, 999.5, 1500, -2500000, 3.14159, 1e9].map((n) => formatNumber(n, true))).toEqual(['0', '12', '999.5', '1.5K', '-2.5M', '3.14', '1B']);
    expect(formatNumber(-1200, false, '$')).toBe('-$1,200');
  });
});

describe('download', () => {
  it('quotes what needs quotes', () => {
    expect(toCsv([{ a: 'x,y', b: 'say "hi"', c: null, d: 1.5, e: 'two\nlines' }])).toBe('a,b,c,d,e\r\n"x,y","say ""hi""",,1.5,"two\nlines"');
  });

  it('does not let a cell become a formula in a spreadsheet', () => {
    expect(toCsv([{ a: '=HYPERLINK("http://evil")', b: '+1', c: -5, d: '@x' }])).toBe('a,b,c,d\r\n"\'=HYPERLINK(""http://evil"")",\'+1,-5,\'@x');
  });
});

describe('settings', () => {
  afterEach(() => localStorage.clear());

  it('are remembered and survive nonsense', () => {
    expect(loadSettings()).toEqual({ theme: 'dark', steps: true });
    saveSettings({ theme: 'light', steps: false });
    expect(loadSettings()).toEqual({ theme: 'light', steps: false });
    localStorage.setItem('querypilot.settings', '{broken');
    expect(loadSettings()).toEqual({ theme: 'dark', steps: true });
  });
});

const stream = (...events) => new Response(new ReadableStream({
  start(controller) {
    const encoder = new TextEncoder();
    for (const e of events) controller.enqueue(encoder.encode(typeof e === 'string' ? e : `data: ${JSON.stringify(e)}\n\n`));
    controller.close();
  },
}), { status: 200 });

describe('talking to the server', () => {
  afterEach(() => vi.unstubAllGlobals());
  const pauses = [0, 0, 0];

  it('gives the answer and all steps on the way', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => stream({ type: 'progress', step: 'Reading' }, ': still working\n\n', { type: 'sql', generated_sql: 'SELECT 1' }, { type: 'complete', data: { answer: 'ok' } })));
    const seen = [];
    await expect(ask({ query: 'x' }, { onProgress: (p) => seen.push(p) })).resolves.toEqual({ answer: 'ok' });
    expect(seen.at(-1)).toEqual({ steps: ['Reading'], sql: 'SELECT 1' });
  });

  it('picks up a broken connection with the same number and does not repeat steps', async () => {
    const fetch = vi.fn()
      .mockImplementationOnce(async () => stream({ type: 'progress', step: 'Reading' }, 'data: {"type":"comp'))
      .mockImplementationOnce(async () => { throw new TypeError('offline'); })
      .mockImplementationOnce(async () => stream({ type: 'progress', step: 'Reading' }, { type: 'progress', step: 'Writing' }, { type: 'complete', data: { answer: 'ok' } }));
    vi.stubGlobal('fetch', fetch);
    const seen = [];
    await expect(ask({ query: 'x' }, { onProgress: (p) => seen.push(p), pauses })).resolves.toEqual({ answer: 'ok' });
    expect(seen.at(-1).steps).toEqual(['Reading', 'Writing']);
    const ids = fetch.mock.calls.map(([, options]) => JSON.parse(options.body).request_id);
    expect(ids[0]).toBeTruthy();
    expect(new Set(ids).size).toBe(1);
  });

  it('gives up after a while with a sentence for people', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => stream({ type: 'progress', step: 'Reading' })));
    await expect(ask({ query: 'x' }, { pauses })).rejects.toThrow(/connection.*lost/i);
    expect(fetch).toHaveBeenCalledTimes(4);
  });

  it('does not repeat a question the server refused', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'Enough for now.' }), { status: 429 })));
    await expect(ask({ query: 'x' }, { pauses })).rejects.toMatchObject({ message: 'Enough for now.', status: 429 });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it('tells what went wrong on the server', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => stream({ type: 'error', message: 'Something went wrong.' })));
    await expect(ask({ query: 'x' }, { pauses })).rejects.toThrow('Something went wrong.');
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it('stops when the question is taken back', async () => {
    vi.stubGlobal('fetch', vi.fn(async (_, { signal }) => { signal.throwIfAborted(); throw new TypeError(); }));
    const stop = new AbortController();
    stop.abort();
    await expect(ask({ query: 'x' }, { signal: stop.signal, pauses })).rejects.toMatchObject({ name: 'AbortError' });
  });

  it('explains errors that are not JSON, and lists of errors', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>Bad gateway</html>', { status: 502 })));
    await expect(request('/api/sources')).rejects.toThrow(/server.*502/i);
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: [{ msg: 'Value error, The question is empty.' }] }), { status: 422 })));
    await expect(request('/api/chat')).rejects.toThrow('The question is empty.');
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    await expect(request('/api/chat')).rejects.toThrow(/cannot reach the server/i);
  });
});

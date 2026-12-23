// Turns the rows of a result into what a chart or a card shows. The server says for every column what it is
// (`columns`): a time, a number, an id or a text, and whether its values may be added up.

const MOST_POINTS = 366; // a year of days
const MOST_BARS = 25;
const MOST_SLICES = 9;

const columnInfo = (columns, name) => columns?.find((c) => c.name === name);

export function formatNumber(value, short = false, unit = null) {
  const options = short && Math.abs(value) >= 1000 ? { notation: 'compact', maximumFractionDigits: 1 } : { maximumFractionDigits: 2 };
  return `${value < 0 ? '-' : ''}${unit ?? ''}${Math.abs(value).toLocaleString('en-US', options)}`;
}

/** One entry per label, in the order that fits: by time, by number, or as the query returned it. */
function entries(rows, chart, columns) {
  if (!rows?.length) return [];
  const names = Object.keys(rows[0]);
  const y = chart.data_source_col_y;
  const wanted = chart.data_source_col_x;
  const x = names.includes(wanted) ? wanted : names.find((n) => n !== y && columnInfo(columns, n)?.kind !== 'number') ?? names.find((n) => n !== y) ?? y;

  const groups = new Map();
  for (const row of rows) {
    const label = row[x] === null || row[x] === undefined || row[x] === '' ? '(empty)' : String(row[x]);
    if (!groups.has(label)) groups.set(label, { label, raw: row[x], values: [] });
    if (typeof row[y] === 'number') groups.get(label).values.push(row[y]);
  }
  const addsUp = columnInfo(columns, y)?.adds_up ?? true;
  const list = [...groups.values()].map(({ label, raw, values }) => {
    const sum = values.reduce((a, b) => a + b, 0);
    return { label, raw, value: values.length === 0 ? null : addsUp ? sum : sum / values.length };
  });

  if (columnInfo(columns, x)?.kind === 'time') return list.sort((a, b) => (a.label < b.label ? -1 : 1));
  if (list.every((e) => typeof e.raw === 'number')) return list.sort((a, b) => a.raw - b.raw);
  return list;
}

/** Labels and values for a line, bar or pie chart, and a note when not everything fits. */
export function chartData(rows, chart, columns) {
  let list = entries(rows, chart, columns);
  const all = list.length;
  const overTime = columnInfo(columns, chart.data_source_col_x)?.kind === 'time';
  let note = null;

  if (chart.type === 'pie') {
    list = [...list].sort((a, b) => b.value - a.value);
    if (all > MOST_SLICES) {
      const rest = list.slice(MOST_SLICES - 1);
      list = [...list.slice(0, MOST_SLICES - 1), { label: `${rest.length} others`, value: rest.reduce((sum, e) => sum + e.value, 0) }];
    }
  } else if (chart.type === 'bar' && !overTime) {
    list = [...list].sort((a, b) => b.value - a.value).slice(0, MOST_BARS);
    if (all > MOST_BARS) note = `The largest ${MOST_BARS} of ${all}`;
  } else if (all > MOST_POINTS) {
    list = list.slice(-MOST_POINTS);
    note = `The newest ${MOST_POINTS} of ${all} points`;
  }
  return { labels: list.map((e) => e.label), values: list.map((e) => e.value), note };
}

/** The one number of a metric chart. Its title says which one: the total, the latest, the highest… */
export function metric(rows, chart, columns, cut = false) {
  const list = entries(rows, chart, columns).filter((e) => e.value !== null);
  if (list.length === 0) return { value: '–', subtitle: 'No data' };
  const { unit = null, adds_up: addsUp = true } = columnInfo(columns, chart.data_source_col_y) ?? {};
  const show = (value) => formatNumber(value, false, unit);
  const title = chart.title.toLowerCase();
  const has = (...words) => words.some((w) => new RegExp(`\\b${w}\\b`).test(title));

  const average = () => ({ value: show(list.reduce((sum, e) => sum + e.value, 0) / list.length), subtitle: cut ? 'Average of the rows shown' : 'Average' });
  if (has('average', 'avg', 'mean')) return average();
  if (has('latest', 'current', 'newest', 'last')) return { value: show(list.at(-1).value), subtitle: list.at(-1).label };
  if (has('top', 'highest', 'max', 'maximum', 'best', 'peak', 'largest')) {
    const best = list.reduce((a, b) => (b.value > a.value ? b : a));
    return { value: show(best.value), subtitle: best.label };
  }
  if (has('lowest', 'min', 'minimum', 'worst', 'smallest')) {
    const least = list.reduce((a, b) => (b.value < a.value ? b : a));
    return { value: show(least.value), subtitle: least.label };
  }
  if (!addsUp && list.length > 1) return average();
  return { value: show(list.reduce((sum, e) => sum + e.value, 0)), subtitle: cut ? 'Total of the rows shown' : 'Total' };
}

/** Up to three totals for the cards above a result. The server only sends totals that make sense. */
export function cards(columns) {
  return (columns ?? [])
    .filter((c) => c.total !== null && c.total !== undefined)
    .slice(0, 3)
    .map((c) => ({ label: c.name.replace(/_/g, ' '), value: formatNumber(c.total, true, c.unit) }));
}

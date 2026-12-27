import type { Cell, Column, Table } from '../api/types';

/** Which columns a chart shows: one across, one up, and one that splits it into several lines. */
export interface View {
  x: string;
  y: string | null;
  split: string | null;
}

export interface Line {
  name: string;
  /** One value per label. Null where there is none. */
  values: (number | null)[];
}
export interface ChartData {
  labels: string[];
  lines: Line[];
  inTime: boolean;
  wholeMonths: boolean;
  unit: string | null;
  addsUp: boolean;
}

const MOST_LINES = 6;
const EMPTY = '(empty)';
const text = (value: Cell) => (value === null || value === '' ? EMPTY : typeof value === 'object' ? JSON.stringify(value) : String(value));

/** The rows of an answer, and what can be read from them. It never changes. */
export class Result {
  readonly columns: Column[];
  readonly rows: Cell[][];
  readonly more: boolean;

  constructor(table: Table) {
    this.columns = table.columns;
    this.rows = table.rows;
    this.more = table.more;
  }

  column(name: string | null): Column | undefined {
    return this.columns.find((c) => c.name === name);
  }

  index(name: string): number {
    return this.columns.findIndex((c) => c.name === name);
  }

  ofKind(...kinds: Column['kind'][]): Column[] {
    return this.columns.filter((c) => kinds.includes(c.kind));
  }

  /** How many different values a column has. */
  variety(name: string): number {
    const at = this.index(name);
    return new Set(this.rows.map((row) => text(row[at]))).size;
  }

  /** Single records, such as a list of sales, and not totals. */
  get isRecords(): boolean {
    return this.rows.length > 1 && (this.ofKind('id').length > 0 || this.columns.length > 4);
  }

  /** Rows with the same label belong together: sums are added up, averages are averaged again. */
  chart({ x, y, split }: View): ChartData {
    const [atX, atY, atSplit] = [this.index(x), y === null ? -1 : this.index(y), split === null ? -1 : this.index(split)];
    const across = this.column(x);
    const up = this.column(y);
    const cells = new Map<string, Map<string, number[]>>(); // line, then label
    const labels = new Map<string, Cell>();
    for (const row of this.rows) {
      const label = text(row[atX]);
      if (!labels.has(label)) labels.set(label, row[atX]);
      const line = atSplit < 0 ? '' : text(row[atSplit]);
      if (!cells.has(line)) cells.set(line, new Map());
      const value = row[atY];
      if (typeof value !== 'number') continue;
      const own = cells.get(line)!;
      own.set(label, [...(own.get(label) ?? []), value]);
    }

    const addsUp = up?.adds_up ?? true;
    const order = this.inOrder([...labels.entries()], across);
    const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);
    let lines: Line[] = [...cells.entries()].map(([name, own]) => ({
      name,
      values: order.map((label) => {
        const values = own.get(label);
        return values ? (addsUp ? sum(values) : sum(values) / values.length) : null;
      }),
    }));
    if (lines.length > MOST_LINES) lines = this.withOthers(lines, addsUp);
    const inTime = across?.kind === 'time';
    return { labels: order, lines, inTime, wholeMonths: inTime && order.every((l) => /^\d{4}-\d{2}(-01)?$/.test(l)), unit: up?.unit ?? null, addsUp };
  }

  /** Times and numbers in their own order. Words stay as the query returned them. */
  private inOrder(labels: [string, Cell][], column: Column | undefined): string[] {
    if (column?.kind === 'time') return labels.map(([label]) => label).sort();
    if (labels.every(([, raw]) => typeof raw === 'number')) return labels.sort((a, b) => Number(a[1]) - Number(b[1])).map(([label]) => label);
    return labels.map(([label]) => label);
  }

  private withOthers(lines: Line[], addsUp: boolean): Line[] {
    const size = (line: Line) => line.values.reduce((total: number, v) => total + (v ?? 0), 0);
    const sorted = [...lines].sort((a, b) => size(b) - size(a));
    const rest = sorted.slice(MOST_LINES - 1);
    const together = rest[0].values.map((_, i) => {
      const known = rest.map((l) => l.values[i]).filter((v) => v !== null);
      const total = known.reduce((a, b) => a + b, 0);
      return known.length === 0 ? null : addsUp ? total : total / known.length;
    });
    return [...sorted.slice(0, MOST_LINES - 1), { name: `${rest.length} others`, values: together }];
  }
}

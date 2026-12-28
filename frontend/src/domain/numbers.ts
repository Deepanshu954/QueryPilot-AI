/** Numbers, times and names, written the way a person would write them. */

interface NumberStyle {
  /** 12.4M in place of 12,412,440. */
  short?: boolean;
  unit?: string | null;
}

export function formatNumber(value: number, { short = false, unit = null }: NumberStyle = {}): string {
  const size = Math.abs(value);
  const digits: Intl.NumberFormatOptions =
    short && size >= 10_000 ? { notation: 'compact', maximumFractionDigits: 1 } : size >= 1 || size === 0 ? { maximumFractionDigits: 2 } : { maximumSignificantDigits: 3 };
  return `${value < 0 ? '-' : ''}${unit ?? ''}${size.toLocaleString('en-US', digits)}`;
}

/** Round numbers for an axis that covers both ends. */
export function niceTicks(low: number, high: number, wanted = 4): number[] {
  if (low === high) return [low - 1, low, low + 1];
  const rough = (high - low) / wanted;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => (high - low) / s <= wanted) ?? 10 * power;
  const ticks: number[] = [];
  for (let tick = Math.floor(low / step) * step; tick < high + step * 0.999; tick += step) ticks.push(Number(tick.toPrecision(12)));
  return ticks;
}

const TIME = /^(\d{4})-(\d{2})(?:-(\d{2}))?(?:[T ](\d{2}:\d{2}))?/;

function moment(label: string): { year: string; month: Date; day: number | null; clock: string | null } | null {
  const found = TIME.exec(label);
  if (!found) return null;
  const month = Number(found[2]);
  if (month < 1 || month > 12) return null;
  return { year: found[1], month: new Date(Date.UTC(2000, month - 1, 1)), day: found[3] ? Number(found[3]) : null, clock: found[4] ?? null };
}

const monthName = (month: Date, style: 'short' | 'long') => month.toLocaleDateString('en-US', { month: style, timeZone: 'UTC' });

/** For an axis: “Mar 2026”. With `wholeMonths`, the first of a month stands for all of it. */
export function shortTime(label: string, wholeMonths = false): string {
  const time = moment(label);
  if (!time) return label;
  const name = `${monthName(time.month, 'short')} ${time.year}`;
  return time.day === null || wholeMonths ? name : `${time.day} ${name}`;
}

/** For a sentence: “9 March 2026”. */
export function timeInWords(label: string, wholeMonths = false): string {
  const time = moment(label);
  if (!time) return label;
  const name = `${monthName(time.month, 'long')} ${time.year}`;
  if (time.day === null || wholeMonths) return name;
  return `${time.day} ${name}${time.clock && time.clock !== '00:00' ? `, ${time.clock}` : ''}`;
}

/** The name of a column as words: “total_revenue” becomes “total revenue”. */
export function inWords(name: string): string {
  if (/[^\w ]/.test(name)) return name;
  return name.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/_+/g, ' ').trim().toLowerCase();
}

/** What stands above the total of a column. An AI likes to call it “total_revenue”, and once is enough. */
export const nameOfTotal = (column: string) => (/\b(total|sum)\b/.test(inWords(column)) ? inWords(column) : `${inWords(column)} in total`);

export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString('en-US')} ${n === 1 ? one : many}`;

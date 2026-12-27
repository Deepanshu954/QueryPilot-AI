import { formatNumber, niceTicks, shortTime } from '../../../domain/numbers';
import type { Line } from '../../../domain/result';

interface Options {
  width: number;
  height: number;
  columns?: boolean;
  /** Fewer lines and names, for a chart that is one of many. */
  small?: boolean;
  /** Room at the right end, for the names of lines. */
  endRoom?: number;
  /** The lowest and the highest value, when several charts share one scale. */
  range?: [number, number];
}

/** Turns values and labels into places on the screen. */
export class Frame {
  readonly top: number;
  readonly bottom: number;
  readonly left: number;
  readonly right: number;
  readonly width: number;
  readonly height: number;
  readonly fromZero: boolean;
  readonly ticks: { value: number; name: string }[];
  /** The room of one column. */
  readonly band: number;
  private readonly labels: string[];
  private readonly columns: boolean;

  constructor(labels: string[], values: number[], unit: string | null, { width, height, columns = false, small = false, endRoom = 0, range }: Options) {
    this.labels = labels;
    this.columns = columns;
    this.width = width;
    this.height = height;
    this.top = small ? 8 : 18;
    this.bottom = small ? 40 : 42;

    const [least, most] = range ?? [Math.min(...values), Math.max(...values)];
    this.fromZero = columns || (least >= 0 && least < most * 0.7);
    const marks = niceTicks(this.fromZero ? Math.min(0, least) : least, this.fromZero ? Math.max(0, most) : most, small ? 2 : 4);
    const short = Math.max(...marks.map(Math.abs)) >= 10_000;
    this.ticks = marks.map((value) => ({ value, name: formatNumber(value, { short, unit }) }));

    this.left = Math.max(...this.ticks.map((t) => t.name.length)) * 8 + 12;
    this.right = Math.max(endRoom, small ? 8 : 18);
    this.band = this.inner / labels.length;
  }

  private get inner() {
    return this.width - this.left - this.right;
  }
  /** Where the times stand. */
  get floor() {
    return this.height - this.bottom;
  }

  x(i: number): number {
    if (this.columns) return this.left + this.band * (i + 0.5);
    return this.left + (this.labels.length === 1 ? this.inner / 2 : (i / (this.labels.length - 1)) * this.inner);
  }

  y(value: number): number {
    const [low, high] = [this.ticks[0].value, this.ticks.at(-1)!.value];
    return this.top + (1 - (value - low) / (high - low || 1)) * (this.floor - this.top);
  }

  /** The point nearest to a place. */
  indexAt(x: number): number {
    const place = x - this.left;
    const i = this.columns ? Math.floor(place / this.band) : Math.round((place / this.inner) * (this.labels.length - 1));
    return Math.max(0, Math.min(this.labels.length - 1, i));
  }

  /** A line through all values. It has a gap where one is missing. */
  path(values: (number | null)[], from = 0): string {
    return values.map((v, i) => (v === null ? '' : `${i === 0 || values[i - 1] === null ? 'M' : 'L'}${this.x(from + i).toFixed(1)} ${this.y(v).toFixed(1)}`)).join('');
  }

  /** As many times as there is room for. The year stands only where it changes. */
  timeNames(wholeMonths: boolean): { label: string; x: number; name: string; year: string }[] {
    const room = Math.max(2, Math.floor(this.inner / 62));
    const every = Math.max(1, Math.ceil(this.labels.length / room));
    let before = '';
    return this.labels.flatMap((label, i) => {
      if (i % every !== 0 || this.x(i) > this.width - 14) return [];
      const [, name, year] = /^(.*\D) (\d{4})$/.exec(shortTime(label, wholeMonths)) ?? [null, shortTime(label, wholeMonths), ''];
      const isNew = year !== before;
      before = year;
      return [{ label, x: this.x(i), name, year: isNew ? year : '' }];
    });
  }

  /** Where the names of the lines stand at their ends. Null when they would lie on top of each other. */
  endNames(lines: Line[]): { name: string; index: number; x: number; y: number }[] | null {
    const ends = lines.flatMap(({ name, values }, index) => {
      const last = values.findLastIndex((v) => v !== null);
      return last < 0 ? [] : [{ name, index, x: this.x(last), y: this.y(values[last]!) }];
    });
    ends.sort((a, b) => a.y - b.y);
    return ends.every((end, i) => i === 0 || end.y - ends[i - 1].y > 17) ? ends : null;
  }
}

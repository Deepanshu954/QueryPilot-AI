import type { Column } from '../api/types';
import type { Result, View } from './result';

const MOST_GROUPS = 12;

/** The time across if there is one, otherwise a name. */
const across = (result: Result): Column => result.ofKind('time')[0] ?? result.ofKind('text')[0] ?? result.ofKind('id')[0] ?? result.columns[0];

/** Columns that tell rows with the same label apart: a few words, or small whole numbers such as weekdays. */
function groups(result: Result): Column[] {
  const x = across(result);
  const isSeveral = result.rows.length > result.variety(x.name);
  const isSmallNumber = (c: Column) => {
    const [at, atX] = [result.index(c.name), result.index(x.name)];
    const pairs = new Set(result.rows.map((row) => `${row[atX]} ${row[at]}`)).size;
    return isSeveral && !c.unit && !c.adds_up && pairs === result.rows.length && result.rows.every((row) => Number.isInteger(row[at]));
  };
  return result.columns.filter((c) => c !== x && result.variety(c.name) > 1 && result.variety(c.name) <= MOST_GROUPS && (c.kind === 'text' || (c.kind === 'number' && isSmallNumber(c))));
}

/** What to look at first. The first real number goes up. */
export function startView(result: Result): View {
  const x = across(result);
  const [group] = groups(result);
  const up = result.ofKind('number').find((c) => c !== x && (c.kind !== 'number' || !groups(result).includes(c))) ?? null;
  const isSeveral = result.rows.length > result.variety(x.name);
  return { x: x.name, y: up?.name ?? null, split: up && group && isSeveral && !result.isRecords ? group.name : null };
}

/** The columns that may stand in each place of a view. */
export function choices(result: Result) {
  const split = groups(result);
  const names = (columns: Column[]) => columns.map((c) => c.name);
  return {
    x: names(result.columns.filter((c) => c.kind !== 'number' || result.columns.every((o) => o.kind === 'number'))),
    y: names(result.ofKind('number').filter((c) => !split.includes(c))),
    split: names(result.columns.filter((c) => split.includes(c) || (c.kind === 'text' && result.variety(c.name) > 1 && result.variety(c.name) <= MOST_GROUPS))),
  };
}

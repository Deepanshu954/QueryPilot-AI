import type { Result, View } from './result';

const MOST_GROUPS = 12;

/** What to look at first: the time across if there is one, otherwise a name. The first real number goes up. */
export function startView(result: Result): View {
  const across = result.ofKind('time')[0] ?? result.ofKind('text')[0] ?? result.ofKind('id')[0] ?? result.columns[0];
  const up = result.ofKind('number').find((c) => c !== across) ?? null;
  const several = result.rows.length > result.variety(across.name);
  const groups = result.ofKind('text').find((c) => c !== across && result.variety(c.name) > 1 && result.variety(c.name) <= MOST_GROUPS);
  return { x: across.name, y: up?.name ?? null, split: up && several && groups && !result.isRecords ? groups.name : null };
}

/** The columns that may stand in each place of a view. */
export function choices(result: Result) {
  return {
    x: result.columns.filter((c) => c.kind !== 'number' || result.columns.every((o) => o.kind === 'number')).map((c) => c.name),
    y: result.ofKind('number').map((c) => c.name),
    split: result.ofKind('text').filter((c) => result.variety(c.name) > 1 && result.variety(c.name) <= MOST_GROUPS).map((c) => c.name),
  };
}

import type { TableInfo } from '../api/types';
import { inWords, timeInWords } from './numbers';
import type { View } from './result';

const isWord = (type: string) => /CHAR|TEXT|STRING|CLOB|ENUM/i.test(type);
const isTime = (name: string, type: string) => /DATE|TIME/i.test(type) || /(^|_)(date|day|month|time|created|at)(_|$)/i.test(name);
const isName = (name: string) => /(^|_)(id|name|title|e?mail|phone|address|url|description|comment|notes?|text)$/i.test(name);

/** Questions about one bar or one point: the same number, seen from another side. */
export function lookCloser(view: View, label: string, { inTime, wholeMonths }: { inTime: boolean; wholeMonths: boolean }, tables: TableInfo[]): string[] {
  const number = inWords(view.y ?? 'records');
  const related = (name: string | null) => (t: TableInfo) => t.columns.some((c) => c.name.toLowerCase() === name?.toLowerCase());
  const facts = tables.find((t) => related(view.y)(t) && t.columns.length > 2) ?? tables.find((t) => related(view.x)(t)) ?? (inTime ? [...tables].sort((a, b) => b.columns.length - a.columns.length)[0] : undefined);
  const groups = (facts?.columns ?? []).filter((c) => isWord(c.type) && !isTime(c.name, c.type) && !isName(c.name) && c.name !== view.x).map((c) => inWords(c.name));

  if (inTime) {
    const when = timeInWords(label, wholeMonths);
    return groups.length > 0 ? groups.slice(0, 2).map((g) => `Show ${number} by ${g} in ${when}`) : [`Show all records of ${when}`];
  }
  const only = `for ${inWords(view.x)} ${label}`;
  const overTime = facts?.columns.some((c) => isTime(c.name, c.type)) ? [`Show ${number} by month ${only}`] : [];
  const questions = [...overTime, ...groups.map((g) => `Show ${number} by ${g} ${only}`)].slice(0, 2);
  return questions.length > 0 ? questions : [`Show all records ${only}`];
}

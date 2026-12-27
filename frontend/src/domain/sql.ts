/** Just enough about SQL to colour it and to give every clause a line of its own. */

export interface Token {
  kind: 'keyword' | 'function' | 'text' | 'number' | 'comment' | 'plain';
  text: string;
}

const KEYWORDS = new Set(
  'select from where group by order having limit offset join left right inner outer full cross on using as and or not in is null like ilike between case when then else end distinct union all except intersect with recursive asc desc over partition interval exists top'.split(' '),
);
const PIECES = /(--[^\n]*|\/\*[\s\S]*?(?:\*\/|$))|('(?:''|[^'])*(?:'|$))|("(?:""|[^"])*(?:"|$)|`[^`]*(?:`|$))|(\b\d+(?:\.\d+)?\b)|([A-Za-z_]\w*)|(\s+|[^\s\w]|\w+)/g;

export function sqlTokens(sql: string): Token[] {
  const tokens: Token[] = [];
  for (const found of sql.matchAll(PIECES)) {
    const [text, comment, quoted, name, number, word] = found;
    if (comment) tokens.push({ kind: 'comment', text });
    else if (quoted) tokens.push({ kind: 'text', text });
    else if (number) tokens.push({ kind: 'number', text });
    else if (!name && word && KEYWORDS.has(word.toLowerCase())) tokens.push({ kind: 'keyword', text });
    else if (!name && word && sql[found.index + text.length] === '(') tokens.push({ kind: 'function', text });
    else tokens.push({ kind: 'plain', text });
  }
  return tokens;
}

const CLAUSES = /^(from|where|group|having|order|limit|union|except|intersect|join|left|right|inner|full|cross)$/i;
const AFTER_JOIN_WORDS = /^(left|right|inner|full|cross|outer)$/i;

/** Breaks a query that stands on one line. One that somebody has already arranged stays as it is. */
export function tidySql(sql: string): string {
  if (sql.includes('\n')) return sql;
  let depth = 0;
  let before = ''; // the word before this one
  let out = '';
  for (const { kind, text } of sqlTokens(sql)) {
    if (kind === 'plain') depth += (text === '(' ? 1 : 0) - (text === ')' ? 1 : 0);
    if (kind === 'keyword' && depth === 0) {
      if (CLAUSES.test(text) && !(AFTER_JOIN_WORDS.test(before) && /^join$/i.test(text))) out = `${out.trimEnd()}\n`;
      else if (/^(and|or)$/i.test(text) && !/^between$/i.test(before)) out = `${out.trimEnd()}\n  `;
      before = text;
    }
    out += text;
  }
  return out.trim();
}

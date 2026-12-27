import { describe, expect, it } from 'vitest';
import { sqlTokens, tidySql } from './sql';

const kinds = (sql: string) => sqlTokens(sql).filter((t) => t.kind !== 'plain').map((t) => [t.kind, t.text]);

describe('SQL', () => {
  it('is coloured by what its words are', () => {
    expect(kinds("SELECT SUM(x) FROM t -- all\nWHERE a = 'it''s' AND n > 1.5")).toEqual([
      ['keyword', 'SELECT'], ['function', 'SUM'], ['keyword', 'FROM'], ['comment', '-- all'], ['keyword', 'WHERE'], ['text', "'it''s'"], ['keyword', 'AND'], ['number', '1.5'],
    ]);
  });

  it('loses nothing on the way', () => {
    const sql = 'SELECT "a b", `c`, x.y\n\tFROM t /* note */ WHERE z <> \'open';
    expect(sqlTokens(sql).map((t) => t.text).join('')).toBe(sql);
  });

  it('gets a line for every clause', () => {
    expect(tidySql('SELECT region, SUM(revenue) AS revenue FROM sales WHERE a = 1 AND b = 2 GROUP BY region ORDER BY revenue DESC LIMIT 5')).toBe(
      'SELECT region, SUM(revenue) AS revenue\nFROM sales\nWHERE a = 1\n  AND b = 2\nGROUP BY region\nORDER BY revenue DESC\nLIMIT 5',
    );
  });

  it('is left alone when somebody has already arranged it, and inside brackets and texts', () => {
    expect(tidySql('SELECT a\nFROM t')).toBe('SELECT a\nFROM t');
    expect(tidySql("SELECT (SELECT 1 FROM b) FROM a WHERE x = 'FROM here'")).toBe("SELECT (SELECT 1 FROM b)\nFROM a\nWHERE x = 'FROM here'");
  });
});

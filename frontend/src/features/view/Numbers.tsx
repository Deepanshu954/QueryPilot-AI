import type { Answer } from '../../api/types';
import { formatNumber, inWords, timeInWords } from '../../domain/numbers';

/** A result with a single row: nothing to compare, so the numbers themselves are the picture. */
export function Numbers({ result }: { result: NonNullable<Answer['result']> }) {
  return (
    <dl className="numbers">
      {result.columns.map((c, i) => {
        const value = result.rows[0][i];
        const text = typeof value === 'number' && c.kind === 'number' ? formatNumber(value, { unit: c.unit }) : c.kind === 'time' ? timeInWords(String(value)) : String(value ?? 'nothing');
        return <div key={c.name} data-long={text.length > 14}><dt>{inWords(c.name)}</dt><dd>{text}</dd></div>;
      })}
    </dl>
  );
}

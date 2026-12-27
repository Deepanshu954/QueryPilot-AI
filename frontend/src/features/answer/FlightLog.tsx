import type { Answer, Step } from '../../api/types';
import { count } from '../../domain/numbers';

const BESIDE = new Set(['understand', 'write_sql']);

/** What came out of a step, where that can be said in a few words. */
function outcome({ station }: Step, answer: Answer): string {
  if (station === 'understand' && answer.question) return `“${answer.question}”`;
  if (station === 'check_sql' && answer.sql) return answer.result || answer.problem !== 'security' ? 'it only reads, and all tables are known' : 'refused';
  if (station === 'run_query' && answer.result) return `${answer.result.more ? 'more than ' : ''}${count(answer.result.rows.length, 'row')}`;
  if (station === 'analyse') return answer.findings?.length ? `${count(answer.findings.length, 'finding')}` : 'nothing unusual';
  return '';
}

/** How long every step took. Two bars above each other mean that both happened at the same time. */
export function FlightLog({ steps, seconds, answer }: { steps: Step[]; seconds: number; answer: Answer }) {
  const total = Math.max(seconds, 0.01);
  const end = (i: number) => steps.slice(i + 1).find((s) => !(BESIDE.has(s.station) && BESIDE.has(steps[i].station)))?.at ?? total;
  return (
    <ol className="log">
      {steps.map((step, i) => {
        const took = Math.max(0, end(i) - step.at);
        return (
          <li key={`${step.station}-${step.at}-${i}`}>
            <span className="log-text">{step.text} <span className="hint">{outcome(step, answer)}</span></span>
            <span className="log-track"><span data-ai={BESIDE.has(step.station) || step.station === 'summarise'} style={{ marginLeft: `${(step.at / total) * 100}%`, width: `max(3px, ${(took / total) * 100}%)` }} /></span>
            <span className="log-time">{took < 0.05 ? 'at once' : `${took.toFixed(1)} s`}</span>
          </li>
        );
      })}
      <li className="log-key hint"><span className="log-dot" data-ai="true" /> the AI <span className="log-dot" /> this program</li>
    </ol>
  );
}

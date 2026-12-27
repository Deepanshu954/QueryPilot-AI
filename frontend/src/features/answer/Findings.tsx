import { ArrowRightLeft, CalendarClock, ChevronsUp, Lightbulb, TrendingDown, TrendingUp } from 'lucide-react';
import type { ReactNode } from 'react';
import type { Finding } from '../../api/types';

const ICONS: Record<string, ReactNode> = {
  unusual: <ChevronsUp size={18} />,
  shift: <ArrowRightLeft size={18} />,
  unfinished: <CalendarClock size={18} />,
};
const icon = (f: Finding) => (f.kind === 'trend' ? (/falling/.test(f.title) ? <TrendingDown size={18} /> : <TrendingUp size={18} />) : (ICONS[f.kind] ?? <Lightbulb size={18} />));

/** What statistics have noticed. Pointing at one shows where it is in the chart. */
export function Findings({ findings, onFocus }: { findings: Finding[]; onFocus: (points: string[]) => void }) {
  if (findings.length === 0) return null;
  return (
    <section className="findings" aria-label="What stands out">
      <h3>What stands out</h3>
      <ul>
        {findings.map((f) => (
          <li key={f.title}>
            <button type="button" className="finding" data-kind={f.kind} onPointerEnter={() => onFocus(f.points)} onPointerLeave={() => onFocus([])} onFocus={() => onFocus(f.points)} onBlur={() => onFocus([])}>
              {icon(f)}
              <span><strong>{f.title}</strong> {f.text}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

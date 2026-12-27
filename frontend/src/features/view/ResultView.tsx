import { X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { Answer, TableInfo } from '../../api/types';
import { lookCloser } from '../../domain/closer';
import { inWords, timeInWords } from '../../domain/numbers';
import { Result, type View } from '../../domain/result';
import { choices, startView } from '../../domain/view';
import { Segments } from '../../ui/Segments';
import { best, fitting } from './kinds';

interface Props {
  answer: Answer;
  tables: TableInfo[];
  /** Labels a finding speaks of, while somebody points at it. */
  focus: string[];
  busy: boolean;
  onAsk: (question: string) => void;
}

/** A small list that looks like a word in a sentence. */
function Pick({ label, value, options, onChange }: { label: string; value: string; options: string[]; onChange: (value: string) => void }) {
  if (options.length < 2) return <strong>{inWords(value)}</strong>;
  return (
    <select className="pick" aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}>
      {options.map((o) => <option key={o} value={o}>{o === '' ? 'nothing' : inWords(o)}</option>)}
    </select>
  );
}

/** The result as a picture that can be changed: another chart, other columns, or a closer look at one part of it. */
export function ResultView({ answer, tables, focus, busy, onAsk }: Props) {
  const result = useMemo(() => new Result(answer.result!), [answer.result]);
  const [chosenView, setView] = useState<View | null>(null);
  const [chosenKind, setKind] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);

  const view = chosenView ?? startView(result);
  const context = { result, view, answer };
  const kinds = fitting(context);
  // A forecast that has just been made is what the user wants to see.
  const kind = kinds.find((k) => k.id === chosenKind) ?? best(context);
  const options = choices(result);
  const room = kind.drawn?.(context);
  const isChart = ['line', 'panels', 'bars', 'shares'].includes(kind.id);
  const change = (more: Partial<View>) => {
    setView({ ...view, ...more, ...(more.x !== undefined && more.x === view.split ? { split: null } : {}) });
    setPicked(null);
  };

  // On a small screen, the questions about a bar could lie below the edge.
  const closer = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (picked !== null) closer.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
  }, [picked]);

  const inTime = result.column(view.x)?.kind === 'time';
  const { wholeMonths } = useMemo(() => result.chart(view), [result, view.x, view.y, view.split]); // eslint-disable-line react-hooks/exhaustive-deps -- a view with the same columns is the same view
  const title = view.y ? `${inWords(view.y)} by ${inWords(view.x)}` : 'Result';

  return (
    <section className="view" aria-label="Result">
      {(kinds.length > 1 || isChart) && (
        <div className="view-bar">
          {kinds.length > 1 && <Segments label="Show as" value={kind.id} options={kinds.map((k) => ({ value: k.id, text: k.label }))} onChange={(id) => { setKind(id); setPicked(null); }} />}
          {isChart && view.y && (options.y.length > 1 || options.x.length > 1) && (
            <p className="view-sentence">
              Show <Pick label="Number" value={view.y} options={options.y} onChange={(y) => change({ y })} /> by <Pick label="Group" value={view.x} options={options.x} onChange={(x) => change({ x })} />
              {options.split.filter((s) => s !== view.x).length > 0 && kind.id !== 'shares' && <> split by <Pick label="Split" value={view.split ?? ''} options={['', ...options.split.filter((s) => s !== view.x)]} onChange={(split) => change({ split: split || null })} /></>}
            </p>
          )}
        </div>
      )}

      <kind.Draw {...context} title={title} focus={focus} picked={picked} onPick={isChart && answer.sql ? (label) => setPicked(picked === label ? null : label) : undefined} />

      {room && room.points < room.of && <p className="hint">The chart shows the newest {room.points} of {room.of.toLocaleString('en-US')} points in time. The table has all of them.</p>}

      {picked !== null && (
        <div className="closer" ref={closer} role="group" aria-label="Look closer">
          <strong>{inTime ? timeInWords(picked, wholeMonths) : picked}</strong>
          {lookCloser(view, picked, { inTime, wholeMonths }, tables).map((question) => <button key={question} type="button" className="idea" disabled={busy} onClick={() => onAsk(question)}>{question}</button>)}
          <button type="button" className="icon-button" aria-label="Never mind" onClick={() => setPicked(null)}><X size={17} /></button>
        </div>
      )}
      {result.more && kind.id !== 'forecast' && <p className="hint">These are the first {result.rows.length.toLocaleString('en-US')} rows. The database has more: ask for totals or a shorter period to see all of it.</p>}
    </section>
  );
}

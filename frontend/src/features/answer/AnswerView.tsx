import { ChevronDown, Code, Download, RotateCcw, Telescope, TrendingUp } from 'lucide-react';
import { useState } from 'react';
import type { Api } from '../../api/api';
import type { Idea, TableInfo } from '../../api/types';
import type { Turn } from '../../domain/conversations';
import { toCsv } from '../../domain/csv';
import { formatNumber, inWords } from '../../domain/numbers';
import { ResultView } from '../view/ResultView';
import { IdeaButton } from '../start/StartPage';
import { Drivers } from './Drivers';
import { Findings } from './Findings';
import { FlightLog } from './FlightLog';
import { Progress, SmallFlight } from './Progress';
import { SqlPanel } from './SqlPanel';

function save(name: string, text: string) {
  // The first character tells a spreadsheet that the file is in Unicode.
  const url = URL.createObjectURL(new Blob(['\ufeff', text], { type: 'text/csv;charset=utf-8' }));
  Object.assign(document.createElement('a'), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

interface Props {
  turn: Turn;
  tables: TableInfo[];
  /** Questions that always work, for an answer that leads nowhere. */
  ideas: Idea[];
  api: Api;
  /** A question is running, maybe another one. */
  busy: boolean;
  onAsk: (question: string) => void;
  onRunSql: (sql: string, database: string | null) => void;
  onChange: (more: Partial<Turn>) => void;
}

/** Everything about one question: the words, the picture, what stands out, and what can be done next. */
export function AnswerView({ turn, tables, ideas, api, busy, onAsk, onRunSql, onChange }: Props) {
  const { answer, state, steps } = turn;
  const [focus, setFocus] = useState<string[]>([]);
  const [open, setOpen] = useState<'log' | 'sql' | null>(turn.own ? 'sql' : null);
  const [working, setWorking] = useState<'forecast' | 'drivers' | null>(null);
  const [problem, setProblem] = useState('');
  const { result, can } = answer;
  const totals = result && result.rows.length > 1 ? result.columns.filter((c) => c.total !== null).slice(0, 3) : [];
  const canRetry = state === 'stopped' || state === 'failed' || ['ai', 'timeout', 'connection'].includes(answer.problem ?? '');

  const next = answer.next?.length ? answer.next : result || canRetry || turn.own ? [] : ideas.slice(0, 3);

  const calculate = async (what: 'forecast' | 'drivers') => {
    setWorking(what);
    setProblem('');
    try {
      const found = await (what === 'forecast' ? api.forecast(answer.sql!, answer.database ?? null) : api.drivers(answer.sql!, answer.database ?? null));
      onChange({ answer: { ...answer, [what]: found } });
    } catch (error) {
      setProblem((error as Error).message);
    }
    setWorking(null);
  };

  const again = async () => {
    try {
      const fresh = await api.runSql(answer.sql!, answer.database ?? null);
      onChange({ answer: { ...answer, result: fresh.result }, shortened: false });
    } catch (error) {
      setProblem((error as Error).message);
    }
  };

  if (answer.suggestions?.length) {
    return (
      <div className="answer">
        <p className="words">{answer.answer}</p>
        <div className="ideas">{answer.suggestions.map((s) => <button key={s} type="button" className="idea" disabled={busy} onClick={() => onAsk(s)}>{s}</button>)}</div>
      </div>
    );
  }

  return (
    <div className="answer">
      {state === 'running' ? <Progress steps={steps} /> : turn.seconds !== undefined && steps.length > 0 && (
        <button type="button" className="answered" aria-expanded={open === 'log'} onClick={() => setOpen(open === 'log' ? null : 'log')}>
          <SmallFlight steps={steps} /> <span>{answer.problem ? 'It took' : 'Answered in'} {turn.seconds.toFixed(1)} seconds. <span className="link">See how</span></span>
        </button>
      )}
      {open === 'log' && turn.seconds !== undefined && <FlightLog steps={steps} seconds={turn.seconds} answer={answer} />}

      {answer.answer && <p className="words" data-problem={Boolean(answer.problem)}>{answer.answer}</p>}
      {state === 'running' && result && !answer.answer && <p className="words words-coming" aria-hidden="true"><span /><span /></p>}
      {state === 'stopped' && <p className="words" data-problem="true">Stopped.</p>}
      {state === 'failed' && <p className="words" data-problem="true" role="alert">{turn.error}</p>}
      {answer.meaning && !answer.problem && <p className="meaning"><span className="meaning-mark">Calculated</span> {answer.meaning}</p>}
      {canRetry && <button type="button" className="button" disabled={busy} onClick={() => onAsk(turn.question)}><RotateCcw size={15} /> Try again</button>}

      {result && result.rows.length > 0 && (
        <div className="panel">
          <ResultView key={answer.forecast ? 'forecast' : 'plain'} answer={answer} tables={tables} focus={focus} busy={busy} onAsk={onAsk} />
          {(totals.length > 0 || answer.findings?.length || answer.forecast) && (
            <aside className="beside" data-only-totals={!answer.findings?.length && !answer.forecast}>
              {answer.forecast && (
                <dl className="total total-forecast">
                  <dt>Expected for the {answer.forecast.horizon}</dt>
                  <dd>{formatNumber(Math.round(answer.forecast.expected), { unit: answer.forecast.unit })}</dd>
                  <dd className="hint">Likely between {formatNumber(Math.round(answer.forecast.low), { unit: answer.forecast.unit })} and {formatNumber(Math.round(answer.forecast.high), { unit: answer.forecast.unit })}. {answer.forecast.method}, because of {answer.forecast.reason}.</dd>
                </dl>
              )}
              {totals.map((c) => (
                <dl key={c.name} className="total"><dt>{inWords(c.name)} in total</dt><dd title={formatNumber(c.total!, { unit: c.unit })}>{formatNumber(c.total!, { short: true, unit: c.unit })}</dd></dl>
              ))}
              <Findings findings={answer.findings ?? []} onFocus={setFocus} />
            </aside>
          )}
          {turn.shortened && <p className="note note-mid">Only the first {result.rows.length} rows were kept in this browser. <button type="button" className="link" onClick={again}>Fetch all of them</button></p>}
        </div>
      )}
      {answer.drivers && <Drivers report={answer.drivers} />}
      {problem && <p className="note note-mid" role="alert">{problem}</p>}

      {answer.sql && state !== 'running' && (
        <div className="actions">
          <button type="button" className="button" aria-expanded={open === 'sql'} onClick={() => setOpen(open === 'sql' ? null : 'sql')}><Code size={16} /> {open === 'sql' ? 'Hide the SQL' : 'Show the SQL'} <ChevronDown size={15} className="turns" /></button>
          {can?.forecast && !answer.forecast && <button type="button" className="button" disabled={working !== null} onClick={() => calculate('forecast')}><TrendingUp size={16} /> {working === 'forecast' ? 'Looking ahead…' : 'Forecast'}</button>}
          {can?.drivers && !answer.drivers && <button type="button" className="button" disabled={working !== null} onClick={() => calculate('drivers')}><Telescope size={16} /> {working === 'drivers' ? 'Looking for drivers…' : 'Find drivers'}</button>}
          {result && result.rows.length > 0 && <button type="button" className="button" onClick={() => save('querypilot.csv', toCsv(result))}><Download size={16} /> Download</button>}
        </div>
      )}
      {open === 'sql' && answer.sql && <SqlPanel key={answer.sql} answer={answer} busy={busy} onRun={(sql) => onRunSql(sql, answer.database ?? null)} />}

      {state !== 'running' && next.length > 0 && (
        <div className="next" role="group" aria-label="Ask next">
          <span className="hint">Ask next</span>
          {next.map((idea) => <IdeaButton key={idea.text} idea={idea} onAsk={onAsk} disabled={busy} />)}
        </div>
      )}
    </div>
  );
}

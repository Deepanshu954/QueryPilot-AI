import { Check, Copy, Play, ShieldCheck, ShieldX, Undo2 } from 'lucide-react';
import { useMemo, useState } from 'react';
import type { Answer } from '../../api/types';
import { sqlTokens, tidySql } from '../../domain/sql';

function Coloured({ sql }: { sql: string }) {
  return <>{sqlTokens(sql).map((t, i) => (t.kind === 'plain' ? t.text : <span key={i} className={`sql-${t.kind}`}>{t.text}</span>))}</>;
}

interface Props {
  answer: Answer;
  busy: boolean;
  onRun: (sql: string) => void;
}

/** The query behind an answer. It can be changed and run again, without any AI. */
export function SqlPanel({ answer, busy, onRun }: Props) {
  const written = useMemo(() => tidySql(answer.sql ?? ''), [answer.sql]);
  const [sql, setSql] = useState(written);
  const [copied, setCopied] = useState(false);
  const changed = sql.trim() !== written.trim();
  const ran = answer.result !== undefined;
  const plan = (answer.plan ?? '').split('\n').map((line) => line.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean);

  const copy = async () => {
    await navigator.clipboard.writeText(sql);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <section className="sql" aria-label="SQL">
      {plan.length > 0 && <div className="sql-plan"><h3>The plan of the AI</h3><ol>{plan.map((step) => <li key={step}>{step}</li>)}</ol></div>}
      <div className="sql-editor">
        <pre aria-hidden="true"><Coloured sql={sql} />{'\n'}</pre>
        <textarea aria-label="SQL of this answer. You can change it." value={sql} spellCheck={false} autoCapitalize="off" autoCorrect="off" onChange={(event) => setSql(event.target.value)} onKeyDown={(event) => (event.ctrlKey || event.metaKey) && event.key === 'Enter' && changed && !busy && onRun(sql)} />
      </div>
      <div className="sql-foot">
        <button type="button" className="button button-main" disabled={!changed || busy} onClick={() => onRun(sql)}><Play size={15} /> Run my version</button>
        {changed && <button type="button" className="button" onClick={() => setSql(written)}><Undo2 size={15} /> Undo changes</button>}
        <button type="button" className="button" onClick={copy}>{copied ? <><Check size={15} /> Copied</> : <><Copy size={15} /> Copy</>}</button>
        {ran
          ? <p className="verdict verdict-ok"><ShieldCheck size={17} /> Checked, and run read-only on {answer.database}</p>
          : <p className="verdict verdict-bad"><ShieldX size={17} /> This query did not run</p>}
      </div>
    </section>
  );
}

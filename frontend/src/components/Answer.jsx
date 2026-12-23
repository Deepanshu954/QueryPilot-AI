import { useState } from 'react';
import { AlertTriangle, BarChart3, Brain, CheckCircle, ChevronDown, ChevronRight, HelpCircle, Loader2, RotateCcw, TrendingUp } from 'lucide-react';
import { request } from '../lib/api';
import { cards } from '../lib/charts';
import DataTable from './DataTable';

function Cards({ columns }) {
  const list = cards(columns);
  if (list.length === 0) return null;
  return (
    <div className="kpi-grid">
      {list.map((card) => (
        <div key={card.label} className="kpi-card">
          <div className="kpi-label">{card.label}</div>
          <div className="kpi-value">{card.value}</div>
        </div>
      ))}
    </div>
  );
}

function SqlPanel({ data }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="glass-panel padded">
      <button className="panel-header as-button" aria-expanded={open} onClick={() => setOpen(!open)}>
        SQL Transparency {open ? <ChevronDown size={18} /> : <ChevronRight size={18} />}
      </button>
      {open && (
        <div className="panel-body">
          {data.execution_plan && <p className="plan">{data.execution_plan}</p>}
          <pre className="code-block">{data.generated_sql}</pre>
          {data.sql_ran
            ? <div className="verdict good"><CheckCircle size={14} /> Checked and run read-only on {data.database}</div>
            : <div className="verdict bad"><AlertTriangle size={14} /> This query did not run successfully</div>}
        </div>
      )}
    </div>
  );
}

function Contributions({ list }) {
  const largest = Math.max(...list.map((c) => Math.abs(c.impact_pct)), 1);
  return (
    <div className="contributions">
      <div className="panel-header">How much each column moves the value</div>
      {list.map((c) => {
        const sign = c.direction === 'positive' ? '+' : '−';
        return (
          <div key={c.feature} className="contribution-row">
            <span className={`contribution-sign ${c.direction}`}>{sign}</span>
            <span className="contribution-feature">{c.feature}</span>
            <span className="contribution-bar-bg"><span className={`contribution-bar ${c.direction}`} style={{ width: `${(Math.abs(c.impact_pct) / largest) * 100}%` }} /></span>
            <span className={`contribution-value ${c.direction}`}>{sign}{Math.abs(c.impact_pct)}%</span>
          </div>
        );
      })}
    </div>
  );
}

/** A button that starts a calculation on the server and shows why it did not work. */
function OnDemand({ kind, icon, label, busyLabel, path, data, onDone }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const run = async () => {
    setBusy(true);
    setError('');
    try {
      onDone(await request(path, { method: 'POST', body: { sql_query: data.generated_sql, query: data.question, database: data.database } }));
    } catch (problem) {
      setError(problem.message);
    }
    setBusy(false);
  };

  return (
    <div>
      <button className={`btn-on-demand ${kind}`} onClick={run} disabled={busy}>
        {busy ? <><Loader2 size={16} className="spinner" /> {busyLabel}</> : <>{icon} {label}</>}
      </button>
      {error && <div className="problem" role="alert">{error}</div>}
    </div>
  );
}

export default function Answer({ data, onAsk, onChange, onShowCharts, busy }) {
  if (data.clarification_questions?.length > 0) {
    return (
      <div className="clarification-section">
        <div className="panel-header"><HelpCircle size={18} /> {data.answer}</div>
        <div className="clarification-chips">
          {data.clarification_questions.map((question) => (
            <button key={question} className="clarification-chip" disabled={busy} onClick={() => onAsk(question)}>{question}</button>
          ))}
        </div>
      </div>
    );
  }

  const rows = data.query_results ?? [];
  const explained = data.insights.some((i) => i.contributions);
  const side = data.business_context?.length > 0 || data.generated_sql || data.insights.length > 0;

  return (
    <>
      <div className={`executive-summary ${data.problem ? 'without' : ''}`}>
        <div className="summary-title">{data.problem ? 'No answer this time' : 'Executive Summary'}</div>
        <div className="summary-text">{data.answer}</div>
        {['ai', 'connection', 'timeout'].includes(data.problem) && <button className="link-button" disabled={busy} onClick={() => onAsk(data.question)}><RotateCcw size={14} /> Try again</button>}
      </div>
      <Cards columns={data.columns} />

      <div className={`response-grid ${rows.length === 0 ? 'single' : ''}`}>
        {rows.length > 0 && (
          <div className="column">
            <DataTable rows={rows} columns={data.columns} cut={data.cut} />
            {(data.dashboard || data.forecast) && (
              <button className="btn btn-secondary wide" onClick={() => onShowCharts(data)}><BarChart3 size={18} /> View charts</button>
            )}
            {(data.has_forecast_potential || data.has_explainability_potential) && (
              <div className="on-demand-actions">
                {data.has_forecast_potential && !data.forecast && (
                  <OnDemand kind="forecast" icon={<TrendingUp size={16} />} label="Generate Forecast" busyLabel="Running Forecast…" path="/api/forecast" data={data}
                    onDone={(forecast) => { onChange({ forecast }); onShowCharts({ ...data, forecast }); }} />
                )}
                {data.has_explainability_potential && !explained && (
                  <OnDemand kind="explain" icon={<Brain size={16} />} label="Analyze Drivers (SHAP)" busyLabel="Running SHAP Analysis…" path="/api/explain" data={data}
                    onDone={(drivers) => onChange({ insights: [...data.insights, drivers] })} />
                )}
              </div>
            )}
          </div>
        )}

        {side && (
          <div className="column">
            {data.business_context?.length > 0 && (
              <div className="glass-panel padded">
                <div className="panel-header">Business Context</div>
                {data.business_context.map((item) => (
                  <div key={item.term} className="context-item"><strong>{item.term}</strong><span>{item.definition}</span></div>
                ))}
              </div>
            )}
            {data.generated_sql && <SqlPanel data={data} />}
            {data.insights.length > 0 && (
              <div className="glass-panel padded">
                <div className="panel-header">Key Findings</div>
                {data.insights.map((insight, i) => (
                  <div key={insight.title} className="insight-item">
                    <div className="insight-number">{i + 1}</div>
                    <div className="insight-text">
                      <strong>{insight.title}</strong>
                      <p>{insight.description}</p>
                      {insight.recommendation && <p className="advice">{insight.recommendation}</p>}
                      {insight.contributions && <Contributions list={insight.contributions} />}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </>
  );
}

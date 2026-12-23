import { useState } from 'react';
import { Download, Maximize2, Minimize2, X } from 'lucide-react';
import { downloadCsv } from '../lib/csv';
import DashboardRenderer from './DashboardRenderer';

/** The charts of one answer, beside the conversation or over the whole page. */
export default function ArtifactPanel({ data, theme, onClose }) {
  const [large, setLarge] = useState(false);
  return (
    <aside className={`charts-panel ${large ? 'large' : ''}`} aria-label="Charts">
      <div className="charts-head">
        <h2>{data.dashboard?.title ?? 'Forecast'}</h2>
        {data.query_results?.length > 0 && <button className="icon-button" onClick={() => downloadCsv(data.query_results)} aria-label="Export CSV" title="Export CSV"><Download size={16} /></button>}
        <button className="icon-button desktop-only" onClick={() => setLarge(!large)} aria-label={large ? 'Smaller' : 'Whole page'} title={large ? 'Smaller' : 'Whole page'}>{large ? <Minimize2 size={16} /> : <Maximize2 size={16} />}</button>
        <button className="icon-button" onClick={onClose} aria-label="Close charts" title="Close"><X size={20} /></button>
      </div>
      <div className="charts-body">
        <DashboardRenderer data={data} theme={theme} />
      </div>
    </aside>
  );
}

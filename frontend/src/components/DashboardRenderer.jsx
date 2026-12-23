import { ArcElement, BarElement, CategoryScale, Chart as ChartJS, Filler, Legend, LinearScale, LineElement, PointElement, Tooltip } from 'chart.js';
import { Bar, Line, Pie } from 'react-chartjs-2';
import { chartData, formatNumber, metric } from '../lib/charts';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, ArcElement, Tooltip, Legend, Filler);

const KINDS = { line: Line, bar: Bar, pie: Pie };
const SLICES = ['#3b82f6', '#8b5cf6', '#10b981', '#f59e0b', '#ef4444', '#0ea5e9', '#ec4899', '#84cc16', '#94a3b8'];
const COLORS = {
  dark: { text: '#94a3b8', grid: 'rgba(255, 255, 255, 0.06)', edge: '#161f31' },
  light: { text: '#475569', grid: 'rgba(15, 23, 42, 0.08)', edge: '#ffffff' },
};

function options(type, theme, { unit = null, legend = false, count = Infinity } = {}) {
  const { text, grid } = COLORS[theme];
  const write = (value, short) => formatNumber(value, short, unit);
  return {
    responsive: true,
    maintainAspectRatio: false,
    interaction: type === 'line' ? { mode: 'index', intersect: false } : undefined,
    plugins: {
      legend: { display: legend, position: type === 'pie' ? 'bottom' : 'top', labels: { color: text, boxWidth: 12 } },
      tooltip: { callbacks: { label: ({ dataset, label, raw }) => ` ${type === 'pie' ? label : dataset.label}: ${write(raw)}` } },
    },
    scales: type === 'pie' ? {} : {
      x: { grid: { color: grid }, ticks: { color: text, maxRotation: 45, autoSkip: count > 25, autoSkipPadding: 12 } },
      y: { grid: { color: grid }, ticks: { color: text, callback: (value) => write(value, true) }, beginAtZero: type === 'bar' },
    },
  };
}

function ChartCard({ chart, data, theme }) {
  const info = data.columns?.find((c) => c.name === chart.data_source_col_y);
  if (chart.type === 'metric') {
    const { value, subtitle } = metric(data.query_results, chart, data.columns, data.cut);
    return (
      <div className="glass-panel chart-card metric-card">
        <h4>{chart.title}</h4>
        <div className="metric-value">{value}</div>
        <div className="metric-subtitle">{subtitle}</div>
      </div>
    );
  }

  const { labels, values, note } = chartData(data.query_results, chart, data.columns);
  const Kind = KINDS[chart.type];
  const pie = chart.type === 'pie';
  const few = values.length <= 60;
  const dataset = {
    label: chart.data_source_col_y,
    data: values,
    backgroundColor: pie ? SLICES : chart.type === 'line' ? 'rgba(59, 130, 246, 0.15)' : 'rgba(59, 130, 246, 0.55)',
    borderColor: pie ? COLORS[theme].edge : '#3b82f6',
    borderWidth: 2,
    borderRadius: chart.type === 'bar' ? 4 : 0,
    fill: chart.type === 'line',
    pointRadius: few ? 3 : 0,
    spanGaps: true,
    tension: 0.2,
  };
  const notes = [note, data.cut && 'Only the rows shown in the table'].filter(Boolean).join('. ');
  return (
    <div className="glass-panel chart-card">
      <h4>{chart.title}</h4>
      <div className="chart-container"><Kind data={{ labels, datasets: [dataset] }} options={options(chart.type, theme, { unit: info?.unit, legend: pie, count: labels.length })} aria-label={chart.title} role="img" /></div>
      {notes && <p className="chart-note">{notes}</p>}
    </div>
  );
}

function ForecastCard({ forecast, theme }) {
  const { dates, actual, forecast: future } = forecast.forecast_data;
  const line = { tension: 0.2, borderWidth: 2, pointRadius: dates.length <= 60 ? 3 : 0 };
  return (
    <div className="glass-panel chart-card">
      <h4>Forecast</h4>
      <div className="chart-container">
        <Line
          data={{ labels: dates, datasets: [{ ...line, label: 'Actual', data: actual, borderColor: '#10b981' }, { ...line, label: 'Forecast', data: future, borderColor: '#f59e0b', borderDash: [5, 5] }] }}
          options={options('line', theme, { legend: true })}
          aria-label="Past values and forecast"
          role="img"
        />
      </div>
      <dl className="forecast-facts">
        <div><dt>Expected for the {forecast.horizon}</dt><dd>{forecast.expected_value}</dd></div>
        <div><dt>Likely range (80%)</dt><dd>{forecast.confidence_interval}</dd></div>
      </dl>
      <p className="chart-note">Method: {forecast.model_used}. {forecast.drivers[0]}.</p>
    </div>
  );
}

export default function DashboardRenderer({ data, theme }) {
  return (
    <div className="dashboard-grid">
      {data.forecast && <ForecastCard forecast={data.forecast} theme={theme} />}
      {data.dashboard?.charts.map((chart) => <ChartCard key={chart.id} chart={chart} data={data} theme={theme} />)}
    </div>
  );
}

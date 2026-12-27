import type { ComponentType } from 'react';
import type { Answer } from '../../api/types';
import { inWords } from '../../domain/numbers';
import type { Result, View } from '../../domain/result';
import { Bars } from './Bars';
import { Numbers } from './Numbers';
import { Panels } from './Panels';
import { Shares } from './Shares';
import { TableView } from './TableView';
import { TimeChart } from './time/TimeChart';

export interface ChartContext {
  result: Result;
  view: View;
  answer: Answer;
}
export interface DrawProps extends ChartContext {
  title: string;
  /** Labels a finding speaks of, while somebody points at it. */
  focus: string[];
  picked: string | null;
  onPick?: (label: string) => void;
}

/** One way to show a result. A new way is a new entry in KINDS, and nothing else changes. */
export interface ChartKind {
  id: string;
  label: string;
  /** How well it fits. 0 means not at all, and the highest number is shown first. */
  fit: (context: ChartContext) => number;
  /** Over time: how many points are drawn, and how many there are. When some are missing, the page says so. */
  drawn?: (context: ChartContext) => { points: number; of: number };
  Draw: ComponentType<DrawProps>;
}

const MOST_POINTS = 366;
const MOST_COLUMNS = 60;

/** The newest points, when there are more than a screen can show. */
function newest({ result, view }: ChartContext, most: number) {
  const data = result.chart(view);
  if (data.labels.length <= most) return data;
  return { ...data, labels: data.labels.slice(-most), lines: data.lines.map((l) => ({ ...l, values: l.values.slice(-most) })) };
}
const marksOf = ({ answer }: ChartContext) => (answer.findings ?? []).flatMap((f) => f.points.map((label) => ({ label, kind: f.kind })));
const isTime = ({ result, view }: ChartContext) => result.column(view.x)?.kind === 'time';
const upTo = (most: number) => (context: ChartContext) => {
  const of = isTime(context) ? context.result.variety(context.view.x) : 0;
  return { points: Math.min(of, most), of };
};
const several = ({ result, view }: ChartContext) => view.y !== null && result.rows.length > 1 && result.variety(view.x) > 1;

const forecast: ChartKind = {
  id: 'forecast',
  label: 'Forecast',
  fit: ({ answer }) => (answer.forecast ? 40 : 0), // somebody asked for it, so it comes before everything else
  drawn: ({ answer }) => ({ points: answer.forecast!.past.length, of: answer.forecast!.points }),
  Draw({ answer, title }) {
    const { past, future, unit, metric } = answer.forecast!;
    const labels = [...past, ...future].map((p) => p.label);
    const values = [...past.map((p) => p.value), ...future.map(() => null)];
    return <TimeChart title={`${title}, with a forecast`} labels={labels} lines={[{ name: inWords(metric), values }]} future={future} unit={unit} wholeMonths={labels.every((l) => l.endsWith('-01')) && labels.length > 2} />;
  },
};

const line: ChartKind = {
  id: 'line',
  label: 'Line',
  fit: (context) => (several(context) && isTime(context) && context.result.variety(context.view.x) >= 3 ? 10 : 0),
  drawn: upTo(MOST_POINTS),
  Draw(props) {
    const data = newest(props, MOST_POINTS);
    return <TimeChart title={props.title} {...data} marks={marksOf(props)} focus={props.focus} onPick={props.onPick} />;
  },
};

const panels: ChartKind = {
  id: 'panels',
  label: 'Side by side',
  fit: (context) => {
    const parts = context.view.split === null ? 0 : context.result.variety(context.view.split);
    if (line.fit(context) === 0 || parts < 3) return 0;
    return parts > 4 ? 25 : 9; // many lines on top of each other are hard to follow
  },
  drawn: upTo(MOST_POINTS),
  Draw: (props) => <Panels title={props.title} data={newest(props, MOST_POINTS)} marks={marksOf(props)} onPick={props.onPick} />,
};

const bars: ChartKind = {
  id: 'bars',
  label: 'Bars',
  fit: (context) => (several(context) ? 8 : 0),
  drawn: upTo(MOST_COLUMNS),
  Draw(props) {
    if (!isTime(props)) return <Bars data={props.result.chart(props.view)} onPick={props.onPick} picked={props.picked} />;
    const data = newest(props, MOST_COLUMNS);
    return <TimeChart title={props.title} {...data} columns marks={marksOf(props)} focus={props.focus} onPick={props.onPick} />;
  },
};

const shares: ChartKind = {
  id: 'shares',
  label: 'Shares',
  fit: (context) => {
    const { result, view } = context;
    const parts = result.variety(view.x);
    if (!several(context) || isTime(context) || view.split !== null || parts > 8 || !result.column(view.y)?.adds_up) return 0;
    const values = result.chart(view).lines[0].values;
    return values.every((v) => v !== null && v >= 0) && values.some((v) => v) ? 6 : 0;
  },
  Draw: (props) => <Shares data={props.result.chart(props.view)} onPick={props.onPick} picked={props.picked} />,
};

const number: ChartKind = {
  id: 'number',
  label: 'Number',
  fit: ({ result }) => (result.rows.length === 1 && result.ofKind('number').length > 0 && result.columns.length <= 6 ? 30 : 0), // a table with one row is no help
  Draw: ({ result }) => <Numbers result={result} />,
};

const table: ChartKind = {
  id: 'table',
  label: 'Table',
  fit: ({ result }) => (result.isRecords ? 11 : 1),
  Draw: ({ result }) => <TableView columns={result.columns} rows={result.rows} />,
};

/** In the order in which they are offered. */
export const KINDS: ChartKind[] = [forecast, line, panels, bars, shares, number, table];

const HINT = 12; // what the AI would draw, as long as it fits

export const fitting = (context: ChartContext, kinds = KINDS) => kinds.filter((k) => k.fit(context) > 0);

export function best(context: ChartContext, kinds = KINDS): ChartKind {
  const score = (k: ChartKind) => k.fit(context) + (k.id === context.answer.chart ? HINT : 0);
  return fitting(context, kinds).reduce((a, b) => (score(b) > score(a) ? b : a));
}

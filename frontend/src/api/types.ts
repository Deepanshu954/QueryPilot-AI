/** What the server sends. The names are the server's own, see backend/services/parts.py. */

export type Cell = string | number | boolean | null | Cell[] | { [key: string]: Cell };

export interface Column {
  name: string;
  kind: 'number' | 'time' | 'id' | 'text';
  /** A sum or a count does, an average does not. */
  adds_up: boolean;
  unit: string | null;
  total: number | null;
}

export interface Table {
  columns: Column[];
  rows: Cell[][];
  /** The database has more rows than these. */
  more: boolean;
}

/** One thing worth knowing. `points` are the labels it speaks of. */
export interface Finding {
  kind: string;
  title: string;
  text: string;
  points: string[];
}

export interface Point {
  label: string;
  value: number;
}
export interface FuturePoint extends Point {
  low: number;
  high: number;
}
export interface Forecast {
  metric: string;
  unit: string | null;
  horizon: string;
  expected: number;
  low: number;
  high: number;
  method: string;
  reason: string;
  points: number;
  past: Point[];
  future: FuturePoint[];
}

export interface Driver {
  column: string;
  share: number;
  effects: { label: string; amount: number }[];
}
export interface DriverReport {
  metric: string;
  unit: string | null;
  average: number;
  rows: number;
  quality: number;
  drivers: Driver[];
}

export interface Idea {
  text: string;
  shows: 'bars' | 'line' | 'table' | 'number' | 'forecast';
}

export type ChartHint = 'line' | 'bars' | 'shares' | 'table';
export type ProblemKind = 'ai' | 'security' | 'sql' | 'timeout' | 'connection';

/** The answer arrives in parts, so any of these may still be missing. */
export interface Answer {
  /** The question as it was understood. */
  question?: string;
  answer?: string | null;
  suggestions?: string[];
  sql?: string | null;
  meaning?: string | null;
  plan?: string | null;
  chart?: ChartHint | null;
  database?: string | null;
  result?: Table;
  findings?: Finding[];
  forecast?: Forecast | null;
  drivers?: DriverReport;
  can?: { forecast: boolean; drivers: boolean };
  next?: Idea[];
  problem?: ProblemKind | null;
}

export type Station = 'find_tables' | 'understand' | 'write_sql' | 'check_sql' | 'run_query' | 'analyse' | 'summarise';
export interface Step {
  station: Station;
  text: string;
  /** Seconds since the question was asked. */
  at: number;
}

export interface TableInfo {
  name: string;
  about: string;
  columns: { name: string; type: string; about: string }[];
}
export interface Database {
  name: string;
  kind: string;
  own: boolean;
  problem: string | null;
  /** Set when it is made of a file of the visitor's own. */
  file: { mark: string; missing: boolean } | null;
  tables: TableInfo[];
}
/** What the form for a new database has to ask. */
export interface DatabaseKind {
  kind: string;
  fields: string[];
  port: number | null;
  example: string;
  needs: string | null;
}
export interface Overview {
  databases: Database[];
  ideas: Idea[];
  kinds: DatabaseKind[];
  notice: string | null;
}

export interface Session {
  access: 'full' | 'guest' | 'locked';
  can_connect: boolean;
  password_needed: boolean;
}

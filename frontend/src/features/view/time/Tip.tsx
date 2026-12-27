import { formatNumber, timeInWords } from '../../../domain/numbers';
import type { Line } from '../../../domain/result';
import { seriesColor } from '../colors';
import type { Frame } from './frame';
import type { FutureBand } from './layers';

interface Props {
  frame: Frame;
  label: string;
  at: number;
  lines: Line[];
  future: FutureBand | null;
  unit: string | null;
  wholeMonths: boolean;
  note: string | null;
}

/** All values at one point in time, the largest first. */
export function Tip({ frame, label, at, lines, future, unit, wholeMonths, note }: Props) {
  const values = lines.map((line, i) => ({ name: line.name, value: line.values[at] ?? null, color: seriesColor(i) })).filter((v) => v.value !== null).sort((a, b) => b.value! - a.value!);
  if (values.length === 0 && !future) return null;
  const about = (value: number) => formatNumber(Math.round(value), { unit });
  const place = frame.x(at) > frame.width / 2 ? { right: frame.width - frame.x(at) + 14 } : { left: frame.x(at) + 14 };
  return (
    <div className="tip" role="status" style={place}>
      <p>{timeInWords(label, wholeMonths)}</p>
      {future && <p><strong>about {about(future.value)}</strong></p>}
      {future && <p>likely {about(future.low)} to {about(future.high)}</p>}
      {!future && values.map((v) => (
        <p key={v.name}>{lines.length > 1 && <span className="key key-line" style={{ background: v.color }} />}<strong>{formatNumber(v.value!, { unit })}</strong> {v.name}</p>
      ))}
      {note && <p className="tip-note">{note}</p>}
    </div>
  );
}

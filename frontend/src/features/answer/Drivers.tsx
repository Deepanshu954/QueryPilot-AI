import type { DriverReport } from '../../api/types';
import { formatNumber, inWords } from '../../domain/numbers';

/** Which columns go together with a number, and what each of their values adds or takes away. */
export function Drivers({ report }: { report: DriverReport }) {
  const { drivers, metric, unit, average, rows, quality } = report;
  const largest = Math.max(...drivers.flatMap((d) => d.effects.map((e) => Math.abs(e.amount))), 1);
  const signed = (amount: number) => `${amount < 0 ? '−' : '+'}${formatNumber(Math.round(Math.abs(amount)), { unit, short: true })}`;
  return (
    <section className="drivers" aria-label="Drivers">
      <h3>What goes together with {inWords(metric)}</h3>
      <p className="hint">Learned from {rows.toLocaleString('en-US')} single records. On average, {inWords(metric)} is {formatNumber(Math.round(average), { unit })}. The bars show how far each value moves it.</p>
      <ol>
        {drivers.filter((d) => d.share >= 0.005).map((d) => (
          <li key={d.column} className="driver">
            <p className="driver-name"><strong>{inWords(d.column)}</strong> <span className="hint">explains {(d.share * 100).toFixed(0)}% of what the model can see</span></p>
            <ul>
              {d.effects.map((e) => (
                <li key={e.label} className="effect">
                  <span className="effect-name">{e.label}</span>
                  <span className="effect-track" data-below={e.amount < 0}><span style={{ width: `${(Math.abs(e.amount) / largest) * 100}%` }} /></span>
                  <strong>{signed(e.amount)}</strong>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
      <p className="hint">Tested on records it had not seen, the model explains {(quality * 100).toFixed(0)}% of the differences. Going together does not prove a cause.</p>
    </section>
  );
}

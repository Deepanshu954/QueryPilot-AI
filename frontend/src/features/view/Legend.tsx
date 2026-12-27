import { seriesColor } from './colors';

interface Props {
  names: string[];
  /** The one that is pointed out for longer, after a click. */
  chosen: string | null;
  onOver: (name: string | null) => void;
  onChoose: (name: string | null) => void;
}

/** Names with their colours. Pointing at one brings it forward, and a click keeps it there. */
export function Legend({ names, chosen, onOver, onChoose }: Props) {
  return (
    <ul className="legend">
      {names.map((name, i) => (
        <li key={name}>
          <button type="button" aria-pressed={chosen === name} onPointerEnter={() => onOver(name)} onPointerLeave={() => onOver(null)} onFocus={() => onOver(name)} onBlur={() => onOver(null)} onClick={() => onChoose(chosen === name ? null : name)}>
            <span className="key" style={{ background: seriesColor(i) }} /> {name}
          </button>
        </li>
      ))}
    </ul>
  );
}

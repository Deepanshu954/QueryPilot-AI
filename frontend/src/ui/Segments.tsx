import { type ReactNode, useId } from 'react';

interface Props<T extends string> {
  label: string;
  value: T;
  options: { value: T; text: string; icon?: ReactNode }[];
  onChange: (value: T) => void;
}

/** One of a few things, all of them visible. */
export function Segments<T extends string>({ label, value, options, onChange }: Props<T>) {
  const name = useId();
  return (
    <div className="segments" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <label key={o.value}>
          <input type="radio" name={name} checked={o.value === value} onChange={() => onChange(o.value)} />
          {o.icon}
          {o.text}
        </label>
      ))}
    </div>
  );
}

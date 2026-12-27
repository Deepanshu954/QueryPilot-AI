import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Answer } from '../../api/types';
import { column, months, table } from '../../test/samples';
import { ResultView } from './ResultView';

const day = (i: number) => new Date(Date.UTC(2024, 0, 1 + i)).toISOString().slice(0, 10);
const days = (count: number): Answer => ({ result: table([column('day', 'time'), column('revenue')], Array.from({ length: count }, (_, i) => [day(i), 100 + i])) });
const show = (answer: Answer) => render(<ResultView answer={answer} tables={[]} focus={[]} busy={false} onAsk={() => {}} />);
const note = () => screen.queryByText(/The chart shows/)?.textContent;

describe('a chart with less room than there are points in time', () => {
  it('says how many it shows, and that they are the newest', () => {
    show(days(500));
    expect(note()).toBe('The chart shows the newest 366 of 500 points in time. The table has all of them.');
    fireEvent.click(screen.getByRole('radio', { name: 'Bars' }));
    expect(note()).toBe('The chart shows the newest 60 of 500 points in time. The table has all of them.');
    fireEvent.click(screen.getByRole('radio', { name: 'Table' }));
    expect(note()).toBeUndefined();
  });

  it('says the same about the past of a forecast', () => {
    const past = Array.from({ length: 90 }, (_, i) => ({ label: day(410 + i), value: 100 + i }));
    const forecast = { metric: 'revenue', unit: null, horizon: 'next 30 days', expected: 1, low: 0, high: 2, method: 'Prophet', reason: 'a lasting trend', points: 500, past, future: [{ label: day(500), value: 1, low: 0, high: 2 }] };
    show({ ...days(500), forecast });
    expect(note()).toBe('The chart shows the newest 90 of 500 points in time. The table has all of them.');
  });

  it('says nothing when all of them are there', () => {
    show({ result: months(30) });
    expect(note()).toBeUndefined();
  });

  it('has room for every name, because a click shows the rest of them', () => {
    show({ result: table([column('city', 'text'), column('visitors')], Array.from({ length: 80 }, (_, i) => [`city ${i}`, i])) });
    expect(note()).toBeUndefined();
    expect(screen.getByRole('button', { name: 'Show all 80' })).toBeInTheDocument();
  });
});

/** The colour of a line or a bar. The order never changes, so the same name keeps its colour. */
export const seriesColor = (i: number) => `var(--series-${(i % 6) + 1})`;

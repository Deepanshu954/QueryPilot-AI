function cell(value) {
  if (value === null || value === undefined) return '';
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  let text = typeof value === 'object' ? JSON.stringify(value) : String(value);
  // A spreadsheet would run a text that starts like a formula.
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function toCsv(rows) {
  const names = Object.keys(rows[0] ?? {});
  return [names.map(cell).join(','), ...rows.map((row) => names.map((n) => cell(row[n])).join(','))].join('\r\n');
}

export function downloadCsv(rows, name = 'querypilot-data.csv') {
  // The first character tells Excel that the file is in Unicode.
  const url = URL.createObjectURL(new Blob(['\ufeff', toCsv(rows)], { type: 'text/csv;charset=utf-8' }));
  const link = Object.assign(document.createElement('a'), { href: url, download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

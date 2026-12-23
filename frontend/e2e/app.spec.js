import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';

const isPhone = (page) => page.viewportSize().width < 900;
const input = (page) => page.getByLabel('Your question');

test.beforeEach(async ({ page }) => {
  // Fonts come from Google. The tests do not need them, and must also work without the internet.
  await page.route(/fonts\.(googleapis|gstatic)\.com/, (route) => route.abort());
  page.on('pageerror', (error) => { throw error; });
  await page.goto('/');
  await expect(input(page)).toBeVisible();
});

async function ask(page, question) {
  await input(page).fill(question);
  await input(page).press('Enter');
}

async function menu(page) {
  if (isPhone(page) && !(await page.getByRole('navigation').isVisible())) await page.getByRole('button', { name: 'Open menu' }).click();
}

const noSidewaysScroll = (page) => expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

/** A canvas with something drawn on it. */
const drawn = (canvas) => expect.poll(() => canvas.evaluate((c) => c.getContext('2d').getImageData(0, 0, c.width, c.height).data.some((v) => v !== 0))).toBe(true);

test('answers a question with cards, a table, the query and charts', async ({ page }) => {
  await page.getByRole('button', { name: /Regional Sales/ }).click();
  await expect(page.getByText('North America leads with 12.4 million dollars.')).toBeVisible();
  await expect(page.getByText('$32.6M')).toBeVisible();
  await expect(page.getByRole('cell', { name: '12,412,440' })).toBeVisible();
  await page.getByRole('button', { name: /SQL Transparency/ }).click();
  await expect(page.getByText('Checked and run read-only on Demo Sales Warehouse')).toBeVisible();

  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Download CSV' }).click()]);
  expect(readFileSync(await file.path(), 'utf8')).toContain('North America,12412440,484');

  await page.getByRole('button', { name: 'View charts' }).click();
  await drawn(page.getByRole('img', { name: 'Revenue by region' }));
  await drawn(page.getByRole('img', { name: 'Share of revenue' }));
  await expect(page.getByText('$32,632,140')).toBeVisible();
  await noSidewaysScroll(page);
});

test('forecasts one month and not thirty', async ({ page }) => {
  await page.getByRole('button', { name: /Revenue Forecast/ }).click();
  await page.getByRole('button', { name: 'View charts' }).click();
  await expect(page.getByText('Expected for the next month (June 2026)')).toBeVisible();
  const value = Number((await page.locator('.forecast-facts dd').first().innerText()).replace(/,/g, ''));
  expect(value).toBeGreaterThan(400_000);
  expect(value).toBeLessThan(2_500_000);
  await drawn(page.getByRole('img', { name: 'Past values and forecast' }));
});

test('finds the drivers of single sales', async ({ page }) => {
  await page.getByRole('button', { name: /Category & Outlier/ }).click();
  await page.getByRole('button', { name: /Analyze Drivers/ }).click();
  await expect(page.getByText('How much each column moves the value')).toBeVisible({ timeout: 25_000 });
  await expect(page.locator('.contribution-row').first()).toContainText('category_Services');
  await expect(page.getByText(/does not prove/)).toBeVisible();
});

test('turns a vague question into complete ones and follows up', async ({ page }) => {
  await ask(page, 'sales');
  await page.getByRole('button', { name: 'Show total sales by region' }).click();
  await expect(page.getByText('North America leads with 12.4 million dollars.')).toBeVisible();
  await ask(page, 'and by month?');
  await expect(page.getByText('Revenue moves with the seasons and peaks in spring.')).toBeVisible();
  await expect(page.getByRole('cell', { name: '2026-06' })).toBeAttached();
});

test('corrects a wrong query and refuses a harmful one', async ({ page }) => {
  await ask(page, 'revenue, wrong at first');
  await expect(page.getByText('Here is the revenue by month.')).toBeVisible();
  await ask(page, 'delete all sales');
  await expect(page.getByText(/I can only read data/)).toBeVisible();
  await page.getByRole('button', { name: /SQL Transparency/ }).last().click();
  await expect(page.getByText('This query did not run successfully')).toBeVisible();
  await ask(page, 'Show sales by region');
  await expect(page.getByText('$32.6M')).toBeVisible(); // everything is still there
});

test('shows 50 rows, then the first 1,000, and says that there are more', async ({ page }) => {
  await ask(page, 'every sale');
  await expect(page.getByText(/Showing 50 of the first 1,000 rows. The database has more/)).toBeVisible();
  await page.getByRole('button', { name: 'Show all 1,000' }).click();
  await expect(page.locator('.data-table tbody tr')).toHaveCount(1000);
});

test('goes on after the connection broke, without paying twice', async ({ page, request }) => {
  const calls = async () => (await (await request.get('http://127.0.0.1:8200/')).json()).calls;
  const ids = [];
  await page.route('**/api/chat/stream', async (route) => {
    ids.push(route.request().postDataJSON().request_id);
    if (ids.length > 1) return route.continue();
    // The server gets the question and starts, but its answer never arrives.
    page.request.post('/api/chat/stream', { data: route.request().postDataJSON() }).catch(() => {});
    await new Promise((done) => setTimeout(done, 100));
    return route.abort('connectionreset');
  });
  const question = 'Show sales by region, please';
  await ask(page, question);
  await expect(page.getByText('North America leads with 12.4 million dollars.')).toBeVisible();
  expect(ids).toHaveLength(2);
  expect(ids[0]).toBe(ids[1]);
  expect(await calls()).toBeGreaterThan(0);
});

test('connects a database for this visitor only, and asks the right one', async ({ page, browser }) => {
  const path = join(mkdtempSync(join(tmpdir(), 'querypilot-')), 'office.db');
  const python = process.env.PYTHON || 'python3';
  execFileSync(python, ['-c', "import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.executescript(\"CREATE TABLE staff(id INTEGER, city TEXT); INSERT INTO staff VALUES (1,'Pune'),(2,'Pune'),(3,'Delhi');\")", path]);

  await menu(page);
  await page.getByRole('button', { name: 'Add Connection' }).click();
  await page.getByRole('button', { name: 'SQLite', exact: true }).click();
  await page.getByLabel('Name').fill('Office');
  await page.getByLabel('Address').fill(`sqlite:///${path}x`);
  await page.getByRole('button', { name: 'Connect', exact: true }).click();
  await expect(page.getByText(/There is no SQLite file/)).toBeVisible();
  await page.getByLabel('Address').fill(`sqlite:///${path}`);
  await page.getByRole('button', { name: 'Connect', exact: true }).click();
  await expect(page.getByText('1 table with 2 columns: staff.')).toBeVisible();
  await page.getByRole('button', { name: 'Start asking' }).click();

  await ask(page, 'people per city');
  await expect(page.getByText('Most people work in Pune.')).toBeVisible();
  await page.getByRole('button', { name: /SQL Transparency/ }).click();
  await expect(page.getByText('Checked and run read-only on Office')).toBeVisible();

  await page.reload();
  await expect(page.getByText('2 databases connected')).toBeVisible();
  const other = await browser.newContext();
  expect((await (await other.request.get('http://localhost:8100/api/sources')).json()).sources.map((s) => s.name)).toEqual(['Demo Sales Warehouse']);
  await other.close();

  await menu(page);
  await page.getByRole('button', { name: /^Office/ }).click();
  await expect(page.getByRole('cell', { name: 'Delhi' })).toBeVisible();
  await page.keyboard.press('Escape');
  await menu(page);
  await page.getByRole('button', { name: 'Disconnect Office' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Disconnect', exact: true }).click();
  await expect(page.getByText('2 databases connected')).toBeHidden();
});

test('remembers the light theme and fits the window', async ({ page }) => {
  await menu(page);
  await page.getByRole('button', { name: 'Preferences' }).click();
  await page.getByLabel('Theme').selectOption('light');
  await page.getByRole('button', { name: 'Done' }).click();
  const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  expect(await background()).toBe('rgb(245, 247, 251)');
  await page.reload();
  await expect(input(page)).toBeVisible();
  expect(await background()).toBe('rgb(245, 247, 251)');
  await noSidewaysScroll(page);
});

test('stops a question when asked to', async ({ page }) => {
  await ask(page, 'Show sales by region');
  await page.getByRole('button', { name: 'Stop' }).click();
  await expect(page.getByText('Stopped.')).toBeVisible();
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText('North America leads with 12.4 million dollars.')).toBeVisible();
});

test('opens a server with a password only to people who know it', async ({ page }) => {
  await page.goto('http://localhost:8101/');
  await page.getByLabel('Password').fill('wrong');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByText('This is not the right password.')).toBeVisible();
  await page.getByLabel('Password').fill('open sesame');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(input(page)).toBeVisible();
  await page.reload();
  await expect(input(page)).toBeVisible();
  await menu(page);
  await page.getByRole('button', { name: 'Log out' }).click();
  await expect(page.getByLabel('Password')).toBeVisible();
});

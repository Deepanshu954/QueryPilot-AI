// The whole program in a real browser: the built page, the real server and a real database.
// Only the AI is a stand-in (gemini.mjs), so the answers are always the same.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, type Page, test } from '@playwright/test';

const isPhone = (page: Page) => page.viewportSize()!.width < 900;
const field = (page: Page) => page.getByLabel('Your question');
const folder = () => mkdtempSync(join(tmpdir(), 'querypilot-'));

test.beforeEach(async ({ page }) => {
  page.on('pageerror', (error) => { throw error; });
  await page.goto('/');
  await expect(page.getByRole('group', { name: 'Questions to start with' }).getByRole('button').first()).toBeVisible();
});

async function ask(page: Page, question: string) {
  await field(page).fill(question);
  await field(page).press('Enter');
}
async function menu(page: Page) {
  const open = await page.locator('.app').getAttribute('data-menu'); // while it closes, it is still visible for a moment
  if (isPhone(page) && open !== 'true') await page.getByRole('button', { name: 'Open menu' }).click();
}
const noSidewaysScroll = (page: Page) => expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

test('answers a question with words, a chart, the query and a file', async ({ page }) => {
  await page.getByRole('button', { name: 'Show revenue by region', exact: true }).click();
  await expect(page.getByText(/North America leads with 12.4 million dollars/)).toBeVisible();
  await expect(page.getByText('$32.6M')).toBeVisible();
  await expect(page.getByRole('button', { name: /North America.*\$12.4M/ })).toBeVisible();
  await noSidewaysScroll(page);

  await page.getByText('Table', { exact: true }).click();
  await expect(page.getByRole('cell', { name: '$12,412,440' })).toBeVisible();
  await page.getByRole('button', { name: 'Show the SQL' }).click();
  await expect(page.getByText('Checked, and run read-only on Demo shop')).toBeVisible();
  await noSidewaysScroll(page);

  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Download' }).click()]);
  expect(readFileSync(await file.path(), 'utf8')).toContain('North America,12412440,484');
});

test('leads from a bar to the next answer, and from there to a point in time', async ({ page }) => {
  await ask(page, 'Show revenue by region');
  await page.getByRole('button', { name: /^Europe/ }).click();
  await page.getByRole('button', { name: 'Show revenue by month for region Europe' }).click();
  await expect(page.getByRole('heading', { name: 'Show revenue by month for region Europe' })).toBeVisible();
  await expect(page.getByRole('button', { name: /See how/ })).toHaveCount(2); // until then, parts still arrive
  const chart = page.getByRole('group', { name: /Use the arrow keys/ }).locator('svg');
  await expect(chart).toBeVisible();
  const { width } = (await chart.boundingBox())!;
  if (isPhone(page)) await chart.tap({ position: { x: width - 30, y: 100 } });
  else await chart.click({ position: { x: width - 30, y: 100 } });
  await expect(page.getByRole('button', { name: /Show revenue by category in \w+ 2026/ })).toBeInViewport();
});

test('forecasts one month and not thirty', async ({ page }) => {
  await page.getByRole('button', { name: /Forecast next month/ }).click();
  await expect(page.getByText('Expected for the next month (June 2026)')).toBeVisible({ timeout: 25_000 }); // the first one loads Prophet
  const value = Number((await page.locator('.total-forecast dd').first().innerText()).replace(/[$,]/g, ''));
  expect(value).toBeGreaterThan(400_000);
  expect(value).toBeLessThan(2_500_000);
  await expect(page.locator('.future-range')).toBeVisible();
});

test('finds the drivers of single sales', async ({ page }) => {
  await ask(page, 'Show revenue by category');
  await page.getByRole('button', { name: 'Find drivers' }).click();
  await expect(page.getByText('What goes together with revenue')).toBeVisible({ timeout: 25_000 });
  await expect(page.locator('.driver').first()).toContainText(/category/i);
  await expect(page.getByText(/does not prove a cause/)).toBeVisible();
});

test('turns a vague question into complete ones, and understands a follow-up', async ({ page }) => {
  await ask(page, 'sales');
  await page.getByRole('button', { name: 'Show total sales by region' }).click();
  await expect(page.getByText(/North America leads/)).toBeVisible();
  await ask(page, 'and by month?');
  await expect(page.getByText(/The best month was March 2026/)).toBeVisible();
  await expect(page.getByRole('button', { name: /March 2026 stands out/ })).toBeVisible();
});

test('corrects a wrong query and refuses a harmful one', async ({ page }) => {
  await ask(page, 'revenue, wrong at first');
  await expect(page.getByText('Here is the revenue by month.')).toBeVisible();
  await ask(page, 'delete all sales');
  await expect(page.getByText(/I can only read data/)).toBeVisible();
  await page.getByRole('button', { name: 'Show the SQL' }).last().click();
  await expect(page.getByText('This query did not run')).toBeVisible();
  await ask(page, 'Show revenue by region');
  await expect(page.getByText('$32.6M').last()).toBeVisible(); // everything is still there
});

test('runs my own SQL, and refuses to change anything with it', async ({ page }) => {
  await ask(page, 'Show revenue by region');
  await page.getByRole('button', { name: 'Show the SQL' }).click();
  const editor = page.getByLabel(/^SQL of this answer/);
  await editor.fill('SELECT category, COUNT(*) AS sales FROM sales GROUP BY category');
  await page.getByRole('button', { name: 'Run my version' }).click();
  await expect(page.getByRole('heading', { name: 'Your own query' })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Services/ }).last()).toBeVisible();
  await page.getByLabel(/^SQL of this answer/).last().fill('DROP TABLE sales');
  await page.getByRole('button', { name: 'Run my version' }).last().click();
  await expect(page.getByText(/Only reading is allowed/)).toBeVisible();
});

test('shows long results piece by piece, and says that there are more', async ({ page }) => {
  await ask(page, 'every sale');
  await expect(page.getByText(/These are the first 1,000 rows. The database has more/)).toBeVisible();
  await expect(page.locator('tbody tr')).toHaveCount(25);
  await page.getByRole('button', { name: 'Show 100 more of 1,000' }).click();
  await expect(page.locator('tbody tr')).toHaveCount(125);
  await page.getByLabel('Search in the rows').fill('latin');
  await expect(page.locator('tbody tr').first()).toContainText('Latin America');
});

test('goes on after the connection broke, without asking the AI twice', async ({ page }) => {
  const ids: string[] = [];
  await page.route('**/api/questions', async (route) => {
    ids.push(route.request().postDataJSON().request_id);
    if (ids.length > 1) return route.continue();
    // The server gets the question and starts, but its answer never arrives.
    page.request.post('/api/questions', { data: route.request().postDataJSON() }).catch(() => {});
    await new Promise((done) => { setTimeout(done, 100); });
    return route.abort('connectionreset');
  });
  await ask(page, 'Show revenue by region, please');
  await expect(page.getByText(/North America leads/)).toBeVisible();
  expect(ids).toHaveLength(2);
  expect(ids[0]).toBe(ids[1]);
});

test('answers questions about my own CSV file, also after the server has lost it', async ({ page, browser }) => {
  const path = join(folder(), 'cities.csv');
  writeFileSync(path, 'city,month,visitors\nMumbai,2026-01,900\nPune,2026-01,300\nMumbai,2026-02,950\nPune,2026-02,350\n');
  await page.getByRole('button', { name: 'Use my own data' }).click();
  await page.getByLabel(/Drop a CSV file/).setInputFiles(path);
  await expect(page.getByText('cities has 1 table with 3 columns and 4 rows.')).toBeVisible();
  await page.getByRole('button', { name: 'Start asking' }).click();
  await ask(page, 'visitors per city');
  await expect(page.getByText('Mumbai has the most visitors.')).toBeVisible();
  await expect(page.getByRole('button', { name: /^Mumbai.*1,850/ })).toBeVisible();

  // Nobody else sees it.
  const other = await browser.newContext();
  expect((await (await other.request.get('http://localhost:8100/api/databases')).json()).databases.map((d: { name: string }) => d.name)).toEqual(['Demo shop']);
  await other.close();

  // A server that has forgotten the file asks for it, and the page sends it again.
  let refused = 0;
  const uploads: string[] = [];
  page.on('request', (r) => r.method() === 'POST' && r.url().includes('/api/files') && uploads.push(r.url()));
  await page.route('**/api/questions', async (route) => {
    if (refused) return route.continue();
    refused += 1;
    const { databases } = await (await page.request.get('/api/databases')).json();
    const { mark } = databases.find((d: { name: string }) => d.name === 'cities').file;
    return route.fulfill({ status: 410, json: { detail: 'The file is gone.', missing_files: [mark] } });
  });
  await ask(page, 'visitors per city again');
  await expect(page.getByText('Mumbai has the most visitors.')).toHaveCount(2);
  expect(uploads).toHaveLength(1);
});

test('connects a database for this visitor only, and asks the right one', async ({ page, browser }) => {
  const path = join(folder(), 'office.db');
  execFileSync(process.env.PYTHON || 'python3', ['-c', "import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.executescript(\"CREATE TABLE staff(id INTEGER, city TEXT); INSERT INTO staff VALUES (1,'Pune'),(2,'Pune'),(3,'Delhi');\")", path]);

  await page.getByRole('button', { name: 'Use my own data' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByText('A database', { exact: true }).click();
  await dialog.getByRole('button', { name: 'SQLite', exact: true }).click();
  await dialog.getByLabel(/call it/).fill('Office');
  await dialog.getByLabel('Path of the file').fill(`${path}x`);
  await dialog.getByRole('button', { name: 'Connect', exact: true }).click();
  await expect(dialog.getByText(/There is no SQLite file/)).toBeVisible();
  await dialog.getByLabel('Path of the file').fill(path);
  await dialog.getByRole('button', { name: 'Connect', exact: true }).click();
  await expect(dialog.getByText('Office has 1 table with 2 columns.')).toBeVisible();
  await dialog.getByRole('button', { name: 'Start asking' }).click();

  await ask(page, 'people per city');
  await expect(page.getByText('Most people work in Pune.')).toBeVisible();
  await page.getByRole('button', { name: 'Show the SQL' }).click();
  await expect(page.getByText('Checked, and run read-only on Office')).toBeVisible();

  await page.reload();
  await expect(page.getByText('You are asking Demo shop, Office.')).toBeVisible();
  const other = await browser.newContext();
  expect((await (await other.request.get('http://localhost:8100/api/databases')).json()).databases.map((d: { name: string }) => d.name)).toEqual(['Demo shop']);
  await other.close();

  await menu(page);
  await page.getByRole('button', { name: 'staff', exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('cell', { name: 'Delhi' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toBeHidden();
  await menu(page);
  await page.getByRole('button', { name: 'Remove Office' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click();
  await expect(page.getByRole('button', { name: 'staff', exact: true })).toHaveCount(0);
});

test('remembers questions and colours, and fits the window', async ({ page }) => {
  await ask(page, 'Show revenue by region');
  await expect(page.getByText(/North America leads/)).toBeVisible();
  await menu(page);
  await page.getByRole('navigation').getByText('Dark', { exact: true }).click();
  const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  await expect.poll(background).toBe('rgb(15, 21, 53)');
  await page.reload();
  await expect(page.getByRole('heading', { name: 'What do you want to know?' })).toBeVisible();
  await expect.poll(background).toBe('rgb(15, 21, 53)');
  await menu(page);
  await page.getByRole('navigation').getByRole('button', { name: 'Show revenue by region', exact: true }).click();
  await expect(page.getByText(/North America leads/)).toBeVisible();
  await noSidewaysScroll(page);
});

test('stops a question when asked to', async ({ page }) => {
  await page.route('**/api/questions', async (route) => {
    await new Promise((done) => { setTimeout(done, 1500); });
    await route.continue().catch(() => {});
  }, { times: 1 });
  await ask(page, 'Show revenue by region');
  await page.getByRole('button', { name: 'Stop' }).click();
  await expect(page.getByText('Stopped.')).toBeVisible();
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText(/North America leads/)).toBeVisible();
});

test('the hills are real numbers that can be asked', async ({ page }) => {
  test.skip(isPhone(page), 'a finger does not hover');
  const hills = page.locator('.landscape');
  const { width, height } = (await hills.boundingBox())!;
  await hills.hover({ position: { x: width / 2, y: height - 60 } });
  await expect(page.locator('.hill-note')).toContainText(/\$[\d.,]+K?.*20\d\d/);
  await hills.click({ position: { x: width / 2, y: height - 60 } });
  await expect(page.getByRole('heading', { name: /^Show revenue by month for / })).toBeVisible();
  await expect(page.getByText('The revenue moves with the seasons.')).toBeVisible();
});

test('opens a server with a password only to people who know it', async ({ page }) => {
  await page.goto('http://localhost:8101/');
  await page.getByLabel('Password').fill('wrong');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByText('This is not the right password.')).toBeVisible();
  await page.getByLabel('Password').fill('open sesame');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(field(page)).toBeVisible();
  await page.reload();
  await expect(field(page)).toBeVisible();
  await menu(page);
  await page.getByRole('button', { name: 'Log out' }).click();
  await expect(page.getByLabel('Password')).toBeVisible();
});

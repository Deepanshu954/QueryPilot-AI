import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

let tempDir = '';
let DEMO_DB_URI = '';

test.describe('QueryPilot-AI Live Full-Stack E2E Validation', () => {
  test.beforeAll(() => {
    tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'querypilot-e2e-'));
    const dbPath = path.join(tempDir, 'demo_sales.db');
    DEMO_DB_URI = `sqlite:///${dbPath}`;

    const seedScript = `
import sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
conn.execute("CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT, price REAL, category TEXT)")
conn.execute("CREATE TABLE sales (id INTEGER PRIMARY KEY, date TEXT, product_id INTEGER, region TEXT, quantity INTEGER, revenue REAL, category TEXT)")
conn.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", [
    (1, "Enterprise Analytics Suite", 5000.0, "Software"),
    (2, "Cloud Storage 1TB", 120.0, "Infrastructure"),
    (3, "Cybersecurity Audit", 15000.0, "Services"),
    (4, "AI Copilot License", 300.0, "Software"),
])
rows = []
for i in range(1, 31):
    region = "Asia-Pacific" if i % 2 == 0 else "North America"
    category = "Software" if i % 3 != 0 else "Services"
    qty = i + 2
    price = 300.0 if category == "Software" else 1500.0
    rows.append((i, f"2026-01-{i:02d}", 4 if category == "Software" else 3, region, qty, qty * price, category))
conn.executemany("INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
conn.commit()
conn.close()
`;
    execFileSync('python3', ['-c', seedScript, dbPath]);
  });

  test.afterAll(() => {
    if (tempDir) {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  test('connects SQLite DB, previews tables, runs live SSE greeting, resets, and disconnects', async ({ page }) => {
    const errors = [];
    page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));
    page.on('console', (msg) => {
      if (msg.type() === 'error') errors.push(`console.error: ${msg.text()}`);
    });

    await page.request.delete('http://127.0.0.1:8000/api/sources/E2E%20Demo%20DB');
    try {
      await page.goto('/');
      await expect(page).toHaveTitle('QueryPilot AI — Decision Intelligence');
      await expect(page.getByRole('heading', { name: 'Decision Intelligence Platform' })).toBeVisible();
      await expect(page.getByText('Category & Outlier Drivers')).toBeVisible();

      // 1. Connect SQLite database via 4-step wizard
      await page.getByRole('button', { name: /Add Connection/i }).click();
      await page.getByText('SQLite', { exact: true }).click();
      await page.getByRole('button', { name: 'Continue' }).click();

      await page.getByPlaceholder('e.g. Production Database').fill('E2E Demo DB');
      await page.getByPlaceholder(/sqlite:\/\/\//i).fill(DEMO_DB_URI);
      await page.getByRole('button', { name: /Test & Connect/i }).click();

      await expect(page.getByText('Connection Successful!')).toBeVisible({ timeout: 15000 });
      await expect(page.getByText('Tables discovered:')).toBeVisible();
      await expect(page.getByText('2', { exact: true })).toBeVisible();
      await expect(page.getByText('11', { exact: true })).toBeVisible();

      // Wait for step 4 simulation + auto-close
      await expect(page.getByRole('heading', { name: 'Connect Data Source' })).toBeHidden({ timeout: 20000 });
      await expect(page.getByText('E2E Demo DB')).toBeVisible({ timeout: 10000 });

      // 2. Preview connected tables
      await page.getByText('E2E Demo DB').click();
      await expect(page.getByText('Data Preview: E2E Demo DB')).toBeVisible();
      await expect(page.getByText('Enterprise Analytics Suite')).toBeVisible({ timeout: 10000 });
      await page.getByText('sales', { exact: true }).click();
      await expect(page.getByText('Asia-Pacific').first()).toBeVisible({ timeout: 10000 });
      await page.getByRole('button', { name: '×' }).click();

      // 3. Live SSE greeting fast-path (no LLM API key required)
      const input = page.getByPlaceholder(/Ask a business question/i);
      await input.fill('hello');
      await input.press('Enter');
      await expect(page.getByText(/Hello! I am your Analytics Copilot/i)).toBeVisible({ timeout: 15000 });

      // 4. Preferences modal & New Analysis reset
      await page.getByText('Preferences', { exact: true }).click();
      await expect(page.getByText('Theme Preference')).toBeVisible();
      await page.getByRole('button', { name: 'Cancel' }).click();

      await page.getByRole('button', { name: /New Analysis/i }).click();
      await expect(page.getByRole('heading', { name: 'Decision Intelligence Platform' })).toBeVisible();

      // 5. Disconnect E2E Demo DB specifically & confirm cleanup
      await page.locator('.nav-item', { hasText: 'E2E Demo DB' }).locator('svg').last().click();
      await expect(page.getByText('Disconnect Data Source?')).toBeVisible();
      await page.getByRole('button', { name: 'Disconnect' }).click();
      await expect(page.getByText('E2E Demo DB')).toBeHidden({ timeout: 10000 });

      expect(errors).toEqual([]);
    } finally {
      await page.request.delete('http://127.0.0.1:8000/api/sources/E2E%20Demo%20DB');
    }
  });

  test('renders Chart.js artifacts, real Prophet Forecast, and real XGBoost SHAP drivers in live browser', async ({ page }) => {
    const errors = [];
    page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));

    // Ensure SQLite source is connected directly via live backend
    await page.request.post('http://127.0.0.1:8000/api/sources', {
      data: { name: 'E2E ML DB', source_type: 'SQLite', connection_string: DEMO_DB_URI },
    });

    try {
      await page.goto('/');
      await expect(page.getByText('E2E ML DB')).toBeVisible({ timeout: 10000 });

      // Mock only the LLM SSE stream payload while /api/forecast and /api/explain hit real FastAPI + SQLite
      const sql = 'SELECT date, region, category, quantity, revenue FROM sales ORDER BY date';
      const sseBody = [
        `data: ${JSON.stringify({ type: 'progress', node: 'clarify', step: '✓ Intent Agent: Clear data query detected' })}\n\n`,
        `data: ${JSON.stringify({ type: 'sql', generated_sql: sql, is_valid: true })}\n\n`,
        `data: ${JSON.stringify({
          type: 'complete',
          data: {
            answer: 'Asia-Pacific and Software led revenue growth across February 2026.',
            generated_sql: sql,
            query_results: [
              { date: '2026-02-01', region: 'North America', category: 'Software', quantity: 5, revenue: 25000 },
              { date: '2026-02-20', region: 'Asia-Pacific', category: 'Software', quantity: 16, revenue: 4800 },
            ],
            insights: [
              { title: 'IQR Outliers Found', description: 'Spike detected in Asia-Pacific AI Copilot sales.' },
            ],
            dashboard: {
              title: 'Revenue Performance',
              charts: [
                { id: 'c1', type: 'bar', title: 'Revenue by Region', data_source_col_x: 'region', data_source_col_y: 'revenue' },
                { id: 'c2', type: 'metric', title: 'Total Revenue', data_source_col_x: 'region', data_source_col_y: 'revenue' },
              ],
            },
            has_forecast_potential: true,
            has_explainability_potential: true,
            business_context: [{ term: 'sales', definition: 'Completed sales transactions.' }],
          },
        })}\n\n`,
        `data: ${JSON.stringify({ type: 'done' })}\n\n`,
      ].join('');

      await page.route('**/api/chat/stream', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'text/event-stream',
          body: sseBody,
        });
      });

      const input = page.getByPlaceholder(/Ask a business question/i);
      await input.fill('Analyze sales revenue');
      await input.press('Enter');

      // Check KPI cards, summary, business context, SQL toggle, and insights
      await expect(page.getByText('Asia-Pacific and Software led revenue growth')).toBeVisible({ timeout: 10000 });
      await expect(page.getByText('Completed sales transactions.')).toBeVisible();
      await page.getByText('SQL Transparency').click();
      await expect(page.getByText('Safe Query • Read-Only Access')).toBeVisible();

      // Open Artifact Panel & check Chart.js canvas + CSV Export + Fullscreen
      await page.getByRole('button', { name: /View Advanced Charts/i }).click();
      await expect(page.getByText('Revenue Performance')).toBeVisible();
      await expect(page.getByTitle('Export CSV')).toBeVisible();
      await expect(page.locator('canvas').first()).toBeVisible();

      // Trigger REAL /api/forecast (Prophet) against live backend + SQLite
      await page.getByRole('button', { name: /Generate Forecast/i }).click();
      await expect(page.getByText(/Prophet \(Non-stationary data/i)).toBeVisible({ timeout: 25000 });
      await expect(page.getByText('Expected Value')).toBeVisible();

      // Trigger REAL /api/explain (XGBoost + SHAP) against live backend + SQLite
      await page.getByRole('button', { name: /Analyze Drivers \(SHAP\)/i }).click();
      await expect(page.getByText('Key Drivers Identified (SHAP)')).toBeVisible({ timeout: 20000 });
      await expect(page.getByText('Forecast Drivers (SHAP)')).toBeVisible();

      expect(errors).toEqual([]);
    } finally {
      await page.request.delete('http://127.0.0.1:8000/api/sources/E2E%20ML%20DB');
    }
  });
});

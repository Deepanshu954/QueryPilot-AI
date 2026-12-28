import { defineConfig, devices } from '@playwright/test';

// The browser talks to the real server, which talks to a stand-in for the AI (e2e/gemini.mjs).
// The server also delivers the built page, so run `npm run build` first.
const python = process.env.PYTHON || (process.env.CI ? 'python' : '.venv/bin/python');
const launchOptions = process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {};
const env = {
  GEMINI_API_KEY: 'only-for-tests', GOOGLE_GEMINI_BASE_URL: 'http://127.0.0.1:8200', NO_PROXY: '127.0.0.1,localhost',
  DATABASE_URL: '', DB_HOST: '', GROQ_API_KEY: '', APP_PASSWORD: '', SESSION_SECRET: 'only-for-tests',
};
const server = (port, more = {}) => ({
  command: `${python} -m uvicorn backend.main:app --port ${port}`, cwd: '..', url: `http://127.0.0.1:${port}/api/health`, env: { ...env, ...more }, timeout: 60_000,
});

export default defineConfig({
  testDir: './e2e',
  timeout: 45_000,
  expect: { timeout: 10_000 }, // a check looks again and again, so this only costs time when something is wrong
  fullyParallel: true,
  workers: 4,
  use: { baseURL: 'http://localhost:8100', launchOptions },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'phone', use: { ...devices['Pixel 7'] } },
  ],
  webServer: [
    { command: 'node e2e/gemini.mjs', port: 8200, env: { PORT: '8200', PAUSE: '60' } },
    server(8100),
    server(8101, { APP_PASSWORD: 'open sesame' }),
  ],
});

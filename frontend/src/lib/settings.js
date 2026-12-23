const KEY = 'querypilot.settings';
const DEFAULTS = { theme: 'dark', steps: true };

export function loadSettings() {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY)) ?? {};
    return {
      theme: ['dark', 'light', 'system'].includes(saved.theme) ? saved.theme : DEFAULTS.theme,
      steps: typeof saved.steps === 'boolean' ? saved.steps : DEFAULTS.steps,
    };
  } catch {
    return DEFAULTS;
  }
}

export function saveSettings(settings) {
  try {
    localStorage.setItem(KEY, JSON.stringify(settings));
  } catch {
    // Private windows may refuse. The settings then hold until the page is closed.
  }
}

/** "dark" or "light". "system" follows the computer. */
export function resolveTheme(theme) {
  if (theme !== 'system') return theme;
  return window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
}

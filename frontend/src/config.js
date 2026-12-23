// The page and the API usually have the same address. In development, Vite passes /api on to the server
// (see vite.config.js). Set VITE_API_BASE_URL only when the API lives somewhere else, and add the address
// of the page to ALLOWED_ORIGINS on the server.
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

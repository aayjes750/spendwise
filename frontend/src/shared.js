// Set VITE_API_URL to use a local backend, e.g. http://localhost:8000
export const API_URL = import.meta.env.VITE_API_URL ?? 'https://spendwise-api-b5im.onrender.com';

// How long to wait before explaining that the free server is starting up.
export const SLOW_REQUEST_MS = 4000;
export const WAKING_UP =
  'Waking up the server. The first visit after a quiet spell can take up to a minute.';

export const usd = (n, digits = 2) => {
  const amount = Math.abs(n ?? 0).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return n < 0 ? `-$${amount}` : `$${amount}`;
};

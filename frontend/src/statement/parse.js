// Turns bank CSV exports into purchases. Everything here runs in the browser:
// the file is never sent anywhere.
import Papa from 'papaparse';
import { categorize, merchantName, NOT_SPENDING } from './categorize';

export class StatementError extends Error {}

const DAY = 24 * 60 * 60 * 1000;

const DATE = /^(\d{1,4})[/.-](\d{1,2})[/.-](\d{1,4})\b/;

export function parseAmount(text) {
  const value = (text ?? '').trim();
  if (DATE.test(value)) return null;
  const digits = value.replace(/[^\d.]/g, '');
  if (!/\d/.test(digits) || /[a-z]/i.test(value.replace(/usd/i, ''))) return null;
  const amount = Number(digits);
  if (!Number.isFinite(amount)) return null;
  const negative = /^\(.*\)$/.test(value) || /[-−–]/.test(value);
  return negative ? -amount : amount;
}

/** Milliseconds (UTC midnight), or null. */
export function parseDate(text, dayFirst = false) {
  const match = DATE.exec((text ?? '').trim());
  if (!match) return null;
  let [year, month, day] = match.slice(1).map(Number);
  if (match[1].length !== 4) {
    [month, day, year] = [year, month, day];
    if (dayFirst) [month, day] = [day, month];
    if (year < 100) year += 2000;
  }
  const time = Date.UTC(year, month - 1, day);
  const date = new Date(time);
  return date.getUTCMonth() === month - 1 && date.getUTCDate() === day ? time : null;
}

const findColumn = (header, ...patterns) => {
  for (const pattern of patterns) {
    const index = header.findIndex((name) => pattern.test(name));
    if (index !== -1) return index;
  }
  return -1;
};

function readHeader(row) {
  const header = row.map((name) => name.trim().toLowerCase());
  const columns = {
    date: findColumn(header, /^trans(action)?\.? date/, /^date/, /date/),
    description: findColumn(header, /^description/, /^payee/, /^merchant/, /^name/, /description|details/),
    amount: findColumn(header, /^amount/),
    debit: findColumn(header, /^debit/, /^withdrawal/),
    credit: findColumn(header, /^credit/, /^deposit/),
    category: findColumn(header, /category/),
    type: findColumn(header, /^type/),
  };
  const usable = columns.date !== -1 && columns.description !== -1 && (columns.amount !== -1 || columns.debit !== -1);
  return usable ? columns : null;
}

/** Some banks (Wells Fargo) export no header, so go by what the cells hold. */
function guessColumns(row) {
  const date = row.findIndex((cell) => parseDate(cell) !== null || parseDate(cell, true) !== null);
  const amount = row.findIndex((cell, i) => i !== date && parseAmount(cell) !== null);
  const text = row.map((cell, i) => (i === date || i === amount ? 0 : cell.trim().length));
  const description = text.indexOf(Math.max(...text));
  if (date === -1 || amount === -1 || text[description] < 3) return null;
  return { date, amount, description, debit: -1, credit: -1, category: -1, type: -1 };
}

/** Whether purchases are the negative amounts. Banks differ. */
function purchasesAreNegative(rows) {
  const negatives = (list) => list.filter((r) => r.amount < 0).length;
  const sales = rows.filter((r) => /^(sale|purchase|debit)/i.test(r.type));
  if (sales.length) return negatives(sales) > sales.length / 2;
  // Payments to the card go the opposite way to purchases.
  const payments = rows.filter((r) => /thank you|autopay|auto pay|payment received/i.test(r.description));
  if (payments.length) return negatives(payments) < payments.length / 2;
  return negatives(rows) > rows.length / 2;
}

/** One file's transactions, with spending as positive amounts. */
export function parseStatement(text) {
  const { data } = Papa.parse(text.replace(/^\uFEFF/, ''), { skipEmptyLines: 'greedy' });

  // The header isn't always first: some banks put a summary above it.
  let columns = null;
  let start = 0;
  for (let i = 0; i < Math.min(data.length, 20) && !columns; i++) {
    columns = readHeader(data[i]);
    start = i + 1;
  }
  if (!columns && data.length) {
    columns = guessColumns(data[0]);
    start = 0;
  }
  if (!columns) {
    throw new StatementError('I couldn’t find date, description and amount columns in that file.');
  }

  const body = data.slice(start);
  const cell = (row, name) => (columns[name] === -1 ? '' : (row[columns[name]] ?? '').trim());
  const dayFirst = body.some((row) => Number(/^(\d{1,2})[/.-]/.exec(cell(row, 'date'))?.[1]) > 12);

  const rows = [];
  for (const row of body) {
    const date = parseDate(cell(row, 'date'), dayFirst);
    const description = cell(row, 'description').replace(/\s+/g, ' ');
    let amount = parseAmount(cell(row, 'amount'));
    if (columns.amount === -1) {
      const debit = Math.abs(parseAmount(cell(row, 'debit')) ?? 0);
      const credit = Math.abs(parseAmount(cell(row, 'credit')) ?? 0);
      amount = debit - credit;
    }
    if (date === null || !description || !amount) continue;
    rows.push({ date, description, amount, bankCategory: cell(row, 'category'), type: cell(row, 'type') });
  }
  if (!rows.length) throw new StatementError('I didn’t find any transactions in that file.');

  const flip = columns.amount !== -1 && purchasesAreNegative(rows);
  return rows.map(({ type, ...row }) => ({
    ...row,
    amount: flip ? -row.amount : row.amount,
    isPayment: /^(payment|fee|interest)/i.test(type),
  }));
}

/** Joins several files, counting a transaction that appears in more than one only once. */
export function mergeStatements(files) {
  const merged = new Map();
  for (const rows of files) {
    const inThisFile = new Map();
    for (const row of rows) {
      const key = `${row.date}|${row.description}|${row.amount}`;
      inThisFile.set(key, [...(inThisFile.get(key) ?? []), row]);
    }
    // Two identical coffees in one file are two purchases, so keep the larger group.
    for (const [key, group] of inThisFile) {
      if (group.length > (merged.get(key)?.length ?? 0)) merged.set(key, group);
    }
  }
  return [...merged.values()].flat();
}

/**
 * Transactions grouped by store: { from, to, days, stores }.
 * A refund lowers its store's total. Money in from anywhere else (a payment,
 * a salary) is ignored.
 */
export function summarize(rows) {
  const stores = new Map();
  const refunds = [];
  for (const row of rows) {
    const guess = row.isPayment
      ? { category: NOT_SPENDING, sure: true }
      : categorize(row.description, row.bankCategory);
    const name = merchantName(row.description);
    const id = `${name}|${guess.category}`;
    if (row.amount < 0) {
      refunds.push({ id, amount: -row.amount });
      continue;
    }
    const store = stores.get(id) ?? { id, name, ...guess, count: 0, total: 0 };
    store.count += 1;
    store.total += row.amount;
    stores.set(id, store);
  }
  for (const { id, amount } of refunds) {
    const store = stores.get(id);
    if (store) store.total = Math.max(0, store.total - amount);
  }
  if (!stores.size) throw new StatementError('I didn’t find any purchases in that file.');

  const dates = rows.map((r) => r.date);
  const from = dates.reduce((a, b) => Math.min(a, b));
  const to = dates.reduce((a, b) => Math.max(a, b));
  return {
    from,
    to,
    days: (to - from) / DAY + 1,
    // Guesses first, because those are the ones worth checking.
    stores: [...stores.values()].sort((a, b) => a.sure - b.sure || b.total - a.total),
  };
}

/** Yearly spending per category, rounded to $10. `choices` overrides categories by store id. */
export function yearlySpending({ stores, days }, categories, choices = {}) {
  // Purchases rarely fall on a statement's first and last day, so a short
  // file counts as one month.
  const perYear = 365 / Math.max(days, 30);
  const totals = Object.fromEntries(categories.map((id) => [id, 0]));
  for (const store of stores) {
    const category = choices[store.id] ?? store.category;
    if (category in totals) totals[category] += store.total;
  }
  for (const id of categories) totals[id] = Math.round((totals[id] * perYear) / 10) * 10;
  return totals;
}

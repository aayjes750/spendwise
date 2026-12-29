import { readFileSync } from 'node:fs';
import { describe, expect, it, test } from 'vitest';
import { CATEGORIES } from '../shared';
import { categorize, merchantName, NOT_SPENDING } from './categorize';
import { mergeStatements, parseAmount, parseDate, parseStatement, summarize, yearlySpending } from './parse';

const IDS = CATEGORIES.map((c) => c.id);
const amounts = (csv) => parseStatement(csv).map((r) => r.amount);
const row = (description, amount, date = '2026-09-01', extra = {}) => ({
  date: parseDate(date), description, amount, bankCategory: '', isPayment: false, ...extra,
});

describe('bank formats all give purchases as positive amounts', () => {
  test.each([
    ['Chase', 'Transaction Date,Post Date,Description,Category,Type,Amount,Memo\n09/02/2026,09/03/2026,CHIPOTLE 1284,Food & Drink,Sale,-12.50,\n09/05/2026,09/05/2026,Payment Thank You,,Payment,500.00,'],
    ['Amex', 'Date,Description,Amount\n09/02/2026,CHIPOTLE 1284,12.50\n09/05/2026,AUTOPAY PAYMENT - THANK YOU,-500.00'],
    ['Citi', 'Status,Date,Description,Debit,Credit\nCleared,09/02/2026,"CHIPOTLE 1284",12.50,\nCleared,09/05/2026,"ONLINE PAYMENT, THANK YOU",,500.00'],
    ['Capital One', 'Transaction Date,Posted Date,Card No.,Description,Category,Debit,Credit\n2026-09-02,2026-09-03,1234,CHIPOTLE 1284,Dining,12.50,\n2026-09-05,2026-09-05,1234,CAPITAL ONE MOBILE PYMT,Payment/Credit,,500.00'],
    ['Discover', 'Trans. Date,Post Date,Description,Amount,Category\n09/02/2026,09/03/2026,CHIPOTLE 1284,12.50,Restaurants\n09/05/2026,09/05/2026,INTERNET PAYMENT - THANK YOU,-500.00,Payments and Credits'],
    ['Apple Card', 'Transaction Date,Clearing Date,Description,Merchant,Category,Type,Amount (USD),Purchased By\n09/02/2026,09/03/2026,CHIPOTLE 1284,Chipotle,Restaurants,Purchase,12.50,A\n09/05/2026,09/05/2026,ACH DEPOSIT,Ach,Payment,Payment,-500.00,A'],
    ['Wells Fargo (no header)', '"09/02/2026","-12.50","*","","CHIPOTLE 1284 MINNEAPOLIS MN"\n"09/03/2026","-9.00","*","","STARBUCKS 99"\n"09/05/2026","500.00","*","","ONLINE PAYMENT THANK YOU"'],
    ['Bank of America checking (summary first)', 'Description,,Summary Amt.\nBeginning balance as of 09/01/2026,,"1,000.00"\n\nDate,Description,Amount,Running Bal.\n09/02/2026,"CHIPOTLE 1284","-12.50","987.50"\n09/03/2026,"STARBUCKS 99","-9.00","978.50"\n09/05/2026,"ACME PAYROLL","500.00","1,478.50"'],
  ])('%s', (_, csv) => {
    const rows = parseStatement(csv);
    expect(rows[0]).toMatchObject({ date: Date.UTC(2026, 8, 2), amount: 12.5 });
    expect(rows.at(-1).amount).toBe(-500);
    // The payment or salary never counts as spending.
    expect(yearlySpending(summarize(rows), IDS).catch_all).toBe(0);
  });
});

describe('reading cells', () => {
  test.each([
    ['$1,234.56', 1234.56], ['(12.00)', -12], ['-$5.10', -5.1], ['−3', -3], ['', null], ['abc', null], ['09/02/2026', null],
  ])('amount %s', (text, value) => expect(parseAmount(text)).toBe(value));

  it('rejects impossible dates', () => {
    expect(parseDate('02/30/2026')).toBeNull();
    expect(parseDate('9/2/26')).toBe(Date.UTC(2026, 8, 2));
  });

  it('spots day-first dates', () => {
    const rows = parseStatement('Date,Description,Amount\n02/09/2026,SHELL,5\n25/09/2026,SHELL,6');
    expect(rows[0].date).toBe(Date.UTC(2026, 8, 2));
  });

  it('works out the sign without any payments in the file', () => {
    expect(amounts('Date,Description,Amount\n09/01/2026,A SHOP,-5\n09/02/2026,B SHOP,-6\n09/03/2026,A SHOP,2')).toEqual([5, 6, -2]);
  });

  test.each([['nothing', ''], ['the wrong kind of file', 'name,age\nbob,4'], ['only a header', 'Date,Description,Amount\n']])(
    'explains %s', (_, csv) => expect(() => parseStatement(csv)).toThrow(/I (couldn|didn)’t find/)
  );
});

describe('categories', () => {
  test.each([
    ['TRADER JOE S #710', '', 'grocery'],
    ['TST* NORTH LOOP RAMEN', '', 'dining'],
    ['UBER *EATS', 'Travel', 'dining'],
    ['UBER *TRIP', 'Travel', 'gas'],
    ['UNITED 0162345678', 'Travel', 'flights'],
    ['HAMPTON INN CHICAGO', 'Travel', 'hotels'],
    ['IN-N-OUT 123', '', 'dining'],
    ['COSTCO WHSE #1087', 'Groceries', 'catch_all'],   // not a grocery store to card issuers
    ['COSTCO GAS #1087', '', 'gas'],
    ['AMAZON PRIME VIDEO', '', 'streaming'],
    ['ZELLE TO SAM', '', NOT_SPENDING],
    ['LOCAL PLACE', 'Food & Drink', 'dining'],         // falls back to the bank's label
  ])('%s', (description, bank, category) => {
    expect(categorize(description, bank)).toEqual({ category, sure: true });
  });

  it('admits when it is guessing', () => {
    expect(categorize('BLUE HERON SUPPLY')).toEqual({ category: 'catch_all', sure: false });
    expect(categorize('XYZ', 'Travel').sure).toBe(false);
  });

  it('groups visits to the same store', () => {
    expect(merchantName('CHIPOTLE 1284')).toBe(merchantName('Chipotle 0077 ST PAUL'));
    expect(merchantName('SQ *CORNER CAFE')).toBe('CORNER CAFE');
    expect(merchantName('7-ELEVEN 33')).toBe('7-ELEVEN');
  });
});

describe('totals', () => {
  it('takes refunds off the store they came from, and ignores other money in', () => {
    const { stores } = summarize([row('TARGET 1', 100), row('TARGET 2', -30), row('ACME PAYROLL', -2000), row('MYSTERY', -50)]);
    expect(stores).toHaveLength(1);
    expect(stores[0].total).toBe(70);
  });

  it('counts overlapping files once, but keeps real repeats', () => {
    const coffee = row('STARBUCKS', 5);
    expect(mergeStatements([[coffee, coffee], [coffee, row('STARBUCKS', 6)]])).toHaveLength(3);
  });

  it('scales to a year', () => {
    const month = [row('KROGER', 100, '2026-09-03'), row('KROGER', 100, '2026-09-28')];
    expect(yearlySpending(summarize(month), IDS).grocery).toBe(2430); // 200 * 365 / 30
    const year = [row('KROGER', 100, '2026-01-01'), row('KROGER', 100, '2026-12-31')];
    expect(yearlySpending(summarize(year), IDS).grocery).toBe(200);
  });

  it('uses corrections', () => {
    const summary = summarize([row('MYSTERY', 100, '2026-01-01'), row('KROGER', 100, '2026-12-31')]);
    const { id } = summary.stores[0];
    expect(yearlySpending(summary, IDS, { [id]: 'dining' })).toMatchObject({ dining: 100, catch_all: 0 });
    expect(yearlySpending(summary, IDS, { [id]: NOT_SPENDING })).toMatchObject({ dining: 0, catch_all: 0 });
  });
});

it('reads the sample statement on the site', () => {
  const summary = summarize(parseStatement(readFileSync('public/sample-statement.csv', 'utf8')));
  const totals = yearlySpending(summary, IDS);
  expect(Object.values(totals).every((total) => total > 0)).toBe(true);
  expect(summary.stores.filter((s) => !s.sure).map((s) => s.name)).toEqual(['BLUE HERON SUPPLY']);
});

import { useRef, useState } from 'react';
import { ChevronDown, ChevronUp, Upload } from 'lucide-react';
import { CATEGORIES, usd } from './shared';
import { NOT_SPENDING } from './statement/categorize';
import { mergeStatements, parseStatement, StatementError, summarize, yearlySpending } from './statement/parse';

const CATEGORY_IDS = CATEGORIES.map((c) => c.id);
const MAX_BYTES = 5 * 1024 * 1024;

const formatDate = (time) =>
  new Date(time).toLocaleDateString(undefined, {
    day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC',
  });

async function readFile(file) {
  if (!/\.(csv|txt)$/i.test(file.name)) {
    throw new StatementError(`${file.name} isn’t a CSV. Look for “Download as CSV” on your bank’s website.`);
  }
  if (file.size > MAX_BYTES) throw new StatementError(`${file.name} is too big. The limit is 5 MB.`);
  try {
    return parseStatement(await file.text());
  } catch (err) {
    if (err instanceof StatementError) throw new StatementError(`${file.name}: ${err.message}`);
    throw err;
  }
}

export default function StatementUpload({ onApply }) {
  const [open, setOpen] = useState(false);
  const [summary, setSummary] = useState(null);
  const [choices, setChoices] = useState({}); // store id -> category picked by the visitor
  const [message, setMessage] = useState(null);
  const inputRef = useRef(null);

  const load = async (getStatements) => {
    setMessage(null);
    setSummary(null);
    setChoices({});
    try {
      setSummary(summarize(mergeStatements(await getStatements())));
    } catch (err) {
      if (!(err instanceof StatementError)) console.error('Could not read the statement:', err);
      setMessage(err instanceof StatementError ? err.message : 'That file couldn’t be read. Please try another one.');
    }
  };

  const loadSample = () =>
    load(async () => {
      const response = await fetch('/sample-statement.csv');
      if (!response.ok) throw new Error(`Sample statement: ${response.status}`);
      return [parseStatement(await response.text())];
    });

  const loadFiles = (files) => {
    if (files.length) load(() => Promise.all(files.map(readFile)));
  };

  const apply = () => {
    onApply(yearlySpending(summary, CATEGORY_IDS, choices));
    setSummary(null);
    setMessage('Your amounts are filled in below. You can still adjust them.');
  };

  const guesses = summary?.stores.filter((s) => !s.sure && !choices[s.id]).length;
  const totals = summary && yearlySpending(summary, CATEGORY_IDS, choices);
  const linkStyle = 'underline underline-offset-2 hover:text-[#16231F] cursor-pointer';

  return (
    <div className="mb-6 text-sm text-[#4B5B54]">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1 hover:text-[#16231F] cursor-pointer"
      >
        Fill this in from a bank statement
        {open ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
      </button>

      {open && (
        <div className="mt-3 border border-[#C7D2C4] p-4">
          <p>
            Pick one or more CSV files from your bank. They’re read in your browser and never uploaded.
          </p>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 mt-3">
            <button
              type="button"
              onClick={() => inputRef.current.click()}
              className="flex items-center gap-2 py-2 px-4 bg-[#16231F] hover:bg-[#0D1512] text-[#EEF3EA] font-medium cursor-pointer"
            >
              <Upload className="w-3.5 h-3.5" />
              Choose CSV files
            </button>
            <button type="button" onClick={loadSample} className={linkStyle}>
              Try a sample statement
            </button>
            <input
              ref={inputRef}
              type="file"
              accept=".csv,.txt,text/csv"
              multiple
              aria-label="Bank statement CSV files"
              className="hidden"
              onChange={(e) => {
                loadFiles([...e.target.files]);
                e.target.value = ''; // so the same file can be picked again
              }}
            />
          </div>

          <p role="status" className={message ? 'mt-3 text-[#16231F]' : ''}>{message}</p>

          {summary && (
            <>
              <p className="mt-4 text-[#16231F]">
                {formatDate(summary.from)} to {formatDate(summary.to)}, scaled to a full year.
                {guesses > 0 &&
                  ` ${guesses} ${guesses === 1 ? 'store needs' : 'stores need'} a check, listed first.`}
              </p>

              <ul className="mt-3 max-h-[19.5rem] overflow-y-auto border-y border-[#C7D2C4] divide-y divide-[#C7D2C4]">
                {summary.stores.map((store) => (
                  <li key={store.id} className="py-2 pr-2">
                    <div className="flex justify-between gap-3 text-[#16231F]">
                      <span className="break-words min-w-0">
                        {store.name}
                        {store.count > 1 && <span className="text-[#4B5B54]"> × {store.count}</span>}
                      </span>
                      <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums">{usd(store.total)}</span>
                    </div>
                    <select
                      aria-label={`Category for ${store.name}`}
                      value={choices[store.id] ?? store.category}
                      onChange={(e) => setChoices({ ...choices, [store.id]: e.target.value })}
                      className={`mt-1 w-full py-1 px-2 bg-white border cursor-pointer ${
                        store.sure || choices[store.id] ? 'border-[#C7D2C4]' : 'border-[#8A6D3B]'
                      }`}
                    >
                      {CATEGORIES.map((c) => (
                        <option key={c.id} value={c.id}>{c.label}</option>
                      ))}
                      <option value={NOT_SPENDING}>Don’t count (payment, transfer, fee)</option>
                    </select>
                  </li>
                ))}
              </ul>

              <dl className="mt-4 space-y-1">
                {CATEGORIES.map((c) => (
                  <div key={c.id} className="flex justify-between">
                    <dt>{c.label}</dt>
                    <dd className="font-['IBM_Plex_Mono',_monospace] tabular-nums text-[#16231F]">
                      {usd(totals[c.id], 0)}/yr
                    </dd>
                  </div>
                ))}
              </dl>
              {summary.days < 300 && (
                <p className="mt-3 text-xs">
                  One-off purchases, like a flight, are scaled up too. A longer statement gives a better estimate.
                </p>
              )}
              <button
                type="button"
                onClick={apply}
                className="w-full mt-4 py-3 px-4 bg-[#16231F] hover:bg-[#0D1512] text-[#EEF3EA] font-medium cursor-pointer"
              >
                Use these amounts
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

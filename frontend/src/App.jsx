import { useRef, useState } from 'react';
import axios from 'axios';
import { ChevronDown, ChevronUp, ArrowRight } from 'lucide-react';

// Set VITE_API_URL to use a local backend, e.g. http://localhost:8000
const API_URL = import.meta.env.VITE_API_URL ?? 'https://spendwise-api-b5im.onrender.com';

// How long to wait before explaining that the free server is starting up.
const SLOW_REQUEST_MS = 4000;

const CATEGORIES = [
  { id: 'grocery', label: 'Groceries', defaultVal: 6000 },
  { id: 'dining', label: 'Dining & restaurants', defaultVal: 3600 },
  { id: 'flights', label: 'Flights', defaultVal: 1400 },
  { id: 'hotels', label: 'Hotels', defaultVal: 1000 },
  { id: 'gas', label: 'Gas & transit', defaultVal: 1800 },
  { id: 'streaming', label: 'Streaming & entertainment', defaultVal: 600 },
  { id: 'catch_all', label: 'General & other spending', defaultVal: 4800 },
];

const usd = (n, digits = 2) => {
  const amount = Math.abs(n ?? 0).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return n < 0 ? `-$${amount}` : `$${amount}`;
};

const ENDPOINTS = {
  single: 'optimize',
  wallet: 'optimize-wallets',
  'no-fee': 'optimize-no-fee',
  'no-fee-wallet': 'optimize-wallets-no-fee',
  student: 'optimize-student',
};

function MissedBonusNote({ card, showName = false }) {
  const missed = card.missed_bonus;
  if (!missed) return null;
  const requirement = `${usd(missed.spend_requirement, 0)} of spending in ${missed.months} months`;
  return (
    <p className="text-xs text-[#4B5B54] max-w-md">
      {showName ? `${card.card_name}: ` : ''}
      {usd(missed.value, 0)} bonus not counted. It needs {requirement}
      {missed.conflicts_with_other_card
        ? ', and your spending can’t meet that and the other card’s requirement in time.'
        : `; at this pace you’d spend about ${usd(Math.floor(missed.projected_spend), 0)}.`}
    </p>
  );
}

export default function App() {
  const [spending, setSpending] = useState(
    CATEGORIES.reduce((acc, cat) => ({ ...acc, [cat.id]: cat.defaultVal }), {})
  );
  const [mode, setMode] = useState('single'); // a key of ENDPOINTS
  const [includeBusiness, setIncludeBusiness] = useState(false);
  const [results, setResults] = useState([]);
  const [walletCombos, setWalletCombos] = useState([]);
  const [expandedCard, setExpandedCard] = useState(null);
  const [loading, setLoading] = useState(false);
  const [hasCalculated, setHasCalculated] = useState(false);
  const [isSlow, setIsSlow] = useState(false);
  const [notice, setNotice] = useState(null);
  const requestRef = useRef(null); // AbortController for the request in progress

  const isPairMode = mode === 'wallet' || mode === 'no-fee-wallet';

  // Results only describe the inputs they were calculated from, so drop them,
  // and any request still in progress, when an input changes.
  const clearResults = (message = null) => {
    requestRef.current?.abort();
    requestRef.current = null;
    setLoading(false);
    setIsSlow(false);
    setHasCalculated(false);
    setExpandedCard(null);
    setNotice(message);
  };

  const handleSettingChange = () => {
    const hadResults = hasCalculated || loading;
    clearResults(hadResults ? 'Your inputs changed. Calculate again to see updated results.' : notice);
  };

  const handleInputChange = (category, value) => {
    handleSettingChange();
    setSpending((prev) => ({
      ...prev,
      [category]: Math.max(0, Number(value) || 0),
    }));
  };

  const calculateOptimizedCards = async () => {
    clearResults();
    const request = new AbortController();
    requestRef.current = request;
    setLoading(true);
    const slowTimer = setTimeout(() => {
      if (requestRef.current === request) setIsSlow(true);
    }, SLOW_REQUEST_MS);

    const params = {};
    if (mode !== 'student') params.include_business = includeBusiness;
    if (isPairMode) params.top_n = 3;

    try {
      const { data } = await axios.post(`${API_URL}/api/${ENDPOINTS[mode]}`, spending, {
        params,
        signal: request.signal,
      });
      if (requestRef.current !== request) return;
      if (isPairMode) setWalletCombos(data);
      else setResults(data);
      setHasCalculated(true);
    } catch (err) {
      if (requestRef.current !== request) return; // replaced or cancelled
      console.error('Calculation failed:', err);
      setNotice('Something went wrong reaching the server. Please try again in a moment.');
    } finally {
      clearTimeout(slowTimer);
      if (requestRef.current === request) {
        requestRef.current = null;
        setLoading(false);
        setIsSlow(false);
      }
    }
  };

  const totalAnnualSpend = Object.values(spending).reduce((sum, val) => sum + val, 0);

  const modeCopy = {
    single: { tab: 'Rank single cards', heading: 'Ranked cards', button: 'Rank my cards' },
    wallet: { tab: 'Best card pairs', heading: 'Best card pairs', button: 'Find best pairs' },
    'no-fee': { tab: 'No annual fee', heading: 'No annual fee cards', button: 'Find $0-fee cards' },
    'no-fee-wallet': { tab: 'No-fee pairs', heading: 'Best no-fee pairs', button: 'Find no-fee pairs' },
    student: { tab: 'For college students', heading: 'Cards for students', button: 'Find student cards' },
  };

  return (
    <div className="min-h-screen bg-[#EEF3EA] text-[#16231F] font-['IBM_Plex_Sans',_sans-serif]">
      <div className="max-w-5xl mx-auto px-6 md:px-10 py-10 md:py-14">

        {/* Masthead */}
        <header className="mb-10">
          <div className="flex items-baseline justify-between flex-wrap gap-2 border-b-2 border-[#16231F] pb-4">
            <h1 className="font-['Fraunces',_serif] text-4xl md:text-5xl font-normal tracking-tight">
              SpendWise
            </h1>
            <p className="text-sm text-[#4B5B54] max-w-xs text-right">
              A ledger for finding the credit card worth the most to you, dollar for dollar.
            </p>
          </div>

          {/* Mode selector — underline tabs, not pill buttons */}
          <nav className="flex gap-6 mt-5 border-b border-[#C7D2C4]">
            {Object.entries(modeCopy).map(([key, copy]) => (
              <button
                key={key}
                onClick={() => { setMode(key); clearResults(); }}
                className={`pb-3 text-sm font-medium transition-colors cursor-pointer border-b-2 -mb-px ${
                  mode === key
                    ? 'border-[#16231F] text-[#16231F]'
                    : 'border-transparent text-[#7C8A82] hover:text-[#16231F]'
                }`}
              >
                {copy.tab}
              </button>
            ))}
          </nav>

          <label className="flex items-center gap-2 text-sm text-[#4B5B54] mt-4 cursor-pointer select-none w-fit">
            <input
              type="checkbox"
              checked={includeBusiness}
              onChange={(e) => { setIncludeBusiness(e.target.checked); handleSettingChange(); }}
              className="w-4 h-4 accent-[#16231F] cursor-pointer"
            />
            Include business cards
          </label>
        </header>

        <main className="grid grid-cols-1 lg:grid-cols-12 gap-10">

          {/* Spending worksheet */}
          <section className="lg:col-span-5">
            <h2 className="font-['Fraunces',_serif] text-xl mb-1">Your annual spending</h2>
            <p className="text-sm text-[#4B5B54] mb-5">Adjust each category to match your budget.</p>

            <div className="divide-y divide-[#C7D2C4]">
              {CATEGORIES.map((cat) => (
                <div key={cat.id} className="py-4 first:pt-0">
                  <div className="flex justify-between items-baseline mb-2">
                    <label htmlFor={cat.id} className="text-sm text-[#16231F]">{cat.label}</label>
                    <span className="font-['IBM_Plex_Mono',_monospace] text-sm tabular-nums">
                      {usd(spending[cat.id])}
                    </span>
                  </div>
                  <input
                    id={cat.id}
                    type="range"
                    min="0"
                    max="20000"
                    step="100"
                    value={spending[cat.id] || 0}
                    onChange={(e) => handleInputChange(cat.id, e.target.value)}
                    className="w-full h-[2px] bg-[#7C9985] rounded-none appearance-none cursor-pointer accent-[#16231F]
                      [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-3 [&::-webkit-slider-thumb]:h-3
                      [&::-webkit-slider-thumb]:bg-[#16231F] [&::-webkit-slider-thumb]:rounded-none [&::-webkit-slider-thumb]:cursor-pointer
                      [&::-moz-range-thumb]:appearance-none [&::-moz-range-thumb]:w-3 [&::-moz-range-thumb]:h-3
                      [&::-moz-range-thumb]:bg-[#16231F] [&::-moz-range-thumb]:rounded-none [&::-moz-range-thumb]:border-none [&::-moz-range-thumb]:cursor-pointer"
                  />
                </div>
              ))}
            </div>

            <div className="flex justify-between items-baseline border-t-2 border-[#16231F] mt-2 pt-3">
              <span className="text-sm font-medium">Total annual spend</span>
              <span className="font-['IBM_Plex_Mono',_monospace] text-base tabular-nums font-medium">
                {usd(totalAnnualSpend)}
              </span>
            </div>

            <button
              onClick={calculateOptimizedCards}
              disabled={loading}
              className="w-full mt-6 py-3 px-4 bg-[#16231F] hover:bg-[#0D1512] text-[#EEF3EA] text-sm font-medium
                transition-colors cursor-pointer flex items-center justify-center gap-2 disabled:opacity-60"
            >
              {loading ? 'Calculating…' : modeCopy[mode].button}
              {!loading && <ArrowRight className="w-3.5 h-3.5" />}
            </button>
          </section>

          {/* Results */}
          <section className="lg:col-span-7">
            <h2 className="font-['Fraunces',_serif] text-xl mb-1">{modeCopy[mode].heading}</h2>
            <p className="text-sm text-[#4B5B54] mb-1">
              {isPairMode
                ? 'Two-card combinations ranked by combined first-year value.'
                : mode === 'student'
                ? 'Cards built for no or limited credit history, ranked by first-year value.'
                : 'Ranked by projected net value in the first year.'}
            </p>
            {mode === 'student' && (
              <p className="text-xs text-[#7C8A82] mb-5 max-w-md">
                This list covers cards designed to approve people with no credit history at all.
                Plenty of students also get approved for other cards on this list depending on
                their individual credit file — this section isn't the only option, just the
                surest bet if you're starting from zero.
              </p>
            )}
            {mode !== 'student' && <div className="mb-5" />}

            {!hasCalculated ? (
              <div className="border border-dashed border-[#B7C4B2] py-16 text-center text-[#7C8A82]">
                <p className="text-sm px-6" role="status">
                  {isSlow
                    ? 'Waking up the server. The first visit after a quiet spell can take up to a minute.'
                    : loading
                    ? 'Calculating…'
                    : notice ?? 'Set your spending, then calculate to see results here.'}
                </p>
              </div>
            ) : isPairMode ? (
              <div>
                {walletCombos.map((wallet, comboIdx) => (
                  <div key={comboIdx} className="border-t border-[#C7D2C4] py-5 first:border-t-0 first:pt-0">
                    <div className="flex justify-between items-start gap-4 mb-3">
                      <div>
                        <span className="font-['Fraunces',_serif] text-2xl text-[#7C8A82] mr-2">
                          {comboIdx + 1}
                        </span>
                        <span className="text-base font-medium">
                          {wallet.cards.map((c) => c.card_name).join(' + ')}
                        </span>
                      </div>
                      <span className="font-['IBM_Plex_Mono',_monospace] text-lg tabular-nums font-medium whitespace-nowrap">
                        {usd(wallet.total_net_value)}
                      </span>
                    </div>

                    <div className="flex gap-6 text-xs text-[#4B5B54] mb-3 pl-9">
                      <span>Rewards <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums text-[#16231F]">{usd(wallet.total_annual_rewards)}</span></span>
                      <span>Bonus <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums text-[#8A6D3B]">{wallet.total_signup_bonus > 0 ? '+' : ''}{usd(wallet.total_signup_bonus)}</span></span>
                      <span>Fees <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums text-[#A23B2E]">{usd(-wallet.total_effective_fee)}</span></span>
                    </div>

                    <div className="pl-9 space-y-1">
                      {wallet.cards.map((card) => (
                        <div key={card.card_id} className="flex justify-between text-sm text-[#4B5B54]">
                          <span>{card.card_name}</span>
                          <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums">{usd(card.net_first_year_value)}</span>
                        </div>
                      ))}
                    </div>

                    <div className="pl-9 mt-2 space-y-1 empty:hidden">
                      {wallet.cards.map((card) => (
                        <MissedBonusNote key={card.card_id} card={card} showName />
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div>
                {results.map((card, idx) => {
                  const isExpanded = expandedCard === card.card_name;
                  return (
                    <div
                      key={card.card_name}
                      className={`border-t border-[#C7D2C4] py-5 first:border-t-0 first:pt-0 ${
                        idx === 0 ? 'border-l-2 border-l-[#8A6D3B] pl-4 -ml-4' : ''
                      }`}
                    >
                      <div className="flex justify-between items-start gap-4 mb-3">
                        <div className="flex items-baseline gap-3">
                          <span className="font-['Fraunces',_serif] text-2xl text-[#7C8A82]">{idx + 1}</span>
                          <span className="text-base font-medium">{card.card_name}</span>
                        </div>
                        <span className="font-['IBM_Plex_Mono',_monospace] text-lg tabular-nums font-medium whitespace-nowrap">
                          {usd(card.net_first_year_value)}
                        </span>
                      </div>

                      <div className="flex gap-6 text-xs text-[#4B5B54] pl-9 mb-2">
                        <span>Rewards <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums text-[#16231F]">{usd(card.annual_rewards)}</span></span>
                        <span>Bonus <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums text-[#8A6D3B]">
                          {card.signup_bonus_earned > 0 ? '+' : ''}{usd(card.signup_bonus_earned)}
                        </span></span>
                        <span>Fee <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums text-[#A23B2E]">{usd(-card.effective_annual_fee)}</span></span>
                      </div>

                      <div className="pl-9 mb-2 empty:hidden">
                        <MissedBonusNote card={card} />
                      </div>

                      <button
                        onClick={() => setExpandedCard(isExpanded ? null : card.card_name)}
                        className="flex items-center gap-1 text-xs text-[#7C8A82] hover:text-[#16231F] pl-9 cursor-pointer"
                      >
                        {isExpanded ? 'Hide category breakdown' : 'See category breakdown'}
                        {isExpanded ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                      </button>

                      {isExpanded && card.breakdown && (
                        <div className="pl-9 mt-3 grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-1.5 text-xs">
                          {Object.entries(card.breakdown).map(([category, amount]) => (
                            <div key={category} className="flex justify-between border-b border-dotted border-[#C7D2C4] pb-1">
                              <span className="text-[#4B5B54]">{category.replace('_', ' ')}</span>
                              <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums">{usd(amount)}</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </main>
      </div>
    </div>
  );
}

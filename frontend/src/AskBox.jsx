import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { ArrowRight, ChevronDown, ChevronUp } from 'lucide-react';
import { API_URL, SLOW_REQUEST_MS, WAKING_UP, usd } from './shared';

const EXAMPLES = ['$80 dinner', 'Booking a $600 flight', '$150 at Costco'];
const STORAGE_KEY = 'spendwise.ownedCards';

// Browser storage can be blocked, for example in private windows. The picker
// still works then; it just isn't remembered.
const loadOwned = () => {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
};

const saveOwned = (ids) => {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(ids));
  } catch {
    // Not remembered; nothing else to do.
  }
};

const categoryLabel = (category) =>
  category === 'catch_all' ? 'general spending' : category.replaceAll('_', ' ');

export default function AskBox() {
  const [question, setQuestion] = useState('');
  const [cards, setCards] = useState([]);
  const [owned, setOwned] = useState(loadOwned);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [answer, setAnswer] = useState(null);
  const [status, setStatus] = useState(null); // progress or error text
  const [loading, setLoading] = useState(false);
  const requestRef = useRef(null);

  // Also wakes the free server while the visitor is still typing.
  useEffect(() => {
    axios
      .get(`${API_URL}/api/cards`)
      .then(({ data }) => {
        setCards(data);
        // Forget saved cards that are no longer listed; the API rejects them.
        const known = new Set(data.map((c) => c.id));
        setOwned((ids) => ids.filter((id) => known.has(id)));
      })
      .catch((err) => console.error('Could not load the card list:', err));
  }, []);

  const clearAnswer = () => {
    requestRef.current?.abort();
    requestRef.current = null;
    setLoading(false);
    setAnswer(null);
    setStatus(null);
  };

  const changeOwned = (ids) => {
    clearAnswer();
    setOwned(ids);
    saveOwned(ids);
  };

  const ask = async (text) => {
    clearAnswer();
    const request = new AbortController();
    requestRef.current = request;
    setLoading(true);
    setStatus('Thinking…');
    const slowTimer = setTimeout(() => {
      if (requestRef.current === request) setStatus(WAKING_UP);
    }, SLOW_REQUEST_MS);

    try {
      const body = { question: text, card_ids: owned.length ? owned : null };
      const { data } = await axios.post(`${API_URL}/api/ask`, body, { signal: request.signal });
      if (requestRef.current !== request) return;
      setAnswer(data);
      setStatus(null);
    } catch (err) {
      if (requestRef.current !== request) return; // replaced or cancelled
      const detail = err.response?.data?.detail;
      setStatus(
        typeof detail === 'string'
          ? detail
          : 'Something went wrong reaching the server. Please try again in a moment.'
      );
    } finally {
      clearTimeout(slowTimer);
      if (requestRef.current === request) {
        requestRef.current = null;
        setLoading(false);
      }
    }
  };

  const text = question.trim();

  return (
    <section className="mb-10" aria-labelledby="ask-heading">
      <h2 id="ask-heading" className="font-['Fraunces',_serif] text-xl mb-1">
        Which card should I use?
      </h2>
      <p className="text-sm text-[#4B5B54] mb-4">Describe a purchase in your own words.</p>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (text.length >= 3 && !loading) ask(text);
        }}
        className="flex flex-col sm:flex-row gap-3"
      >
        <input
          type="text"
          aria-label="Your purchase"
          value={question}
          maxLength={300}
          placeholder="Booking a $600 flight, which card?"
          onChange={(e) => { setQuestion(e.target.value); clearAnswer(); }}
          className="flex-1 min-w-0 bg-white border border-[#B7C4B2] px-4 py-3 text-base placeholder:text-[#7C8A82]
            focus:outline-2 focus:outline-[#16231F]"
        />
        <button
          type="submit"
          disabled={loading || text.length < 3}
          className="py-3 px-6 bg-[#16231F] hover:bg-[#0D1512] text-[#EEF3EA] text-sm font-medium
            transition-colors cursor-pointer flex items-center justify-center gap-2 disabled:opacity-60 disabled:cursor-default"
        >
          Ask
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </form>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 mt-3 text-sm text-[#4B5B54]">
        <span>
          Try:{' '}
          {EXAMPLES.map((example, i) => (
            <span key={example}>
              {i > 0 && ', '}
              <button
                type="button"
                onClick={() => { setQuestion(example); ask(example); }}
                className="underline underline-offset-2 hover:text-[#16231F] cursor-pointer"
              >
                {example}
              </button>
            </span>
          ))}
        </span>
        {cards.length > 0 && (
          <button
            type="button"
            aria-expanded={pickerOpen}
            onClick={() => setPickerOpen(!pickerOpen)}
            className="flex items-center gap-1 hover:text-[#16231F] cursor-pointer"
          >
            {owned.length
              ? `Comparing your ${owned.length} card${owned.length > 1 ? 's' : ''}`
              : 'Only compare cards I own'}
            {pickerOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>
        )}
      </div>

      {pickerOpen && (
        <fieldset className="border border-[#C7D2C4] mt-3 px-4 pb-4">
          <legend className="px-1 text-sm text-[#4B5B54]">
            Cards you own, remembered in this browser only
          </legend>
          <div className="max-h-56 overflow-y-auto grid sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-2 pt-2">
            {cards.map((card) => (
              <label key={card.id} className="flex items-start gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={owned.includes(card.id)}
                  onChange={(e) =>
                    changeOwned(e.target.checked ? [...owned, card.id] : owned.filter((id) => id !== card.id))
                  }
                  className="w-4 h-4 mt-0.5 shrink-0 accent-[#16231F] cursor-pointer"
                />
                {card.name}
              </label>
            ))}
          </div>
          {owned.length > 0 && (
            <button
              type="button"
              onClick={() => changeOwned([])}
              className="mt-3 text-sm underline underline-offset-2 text-[#4B5B54] hover:text-[#16231F] cursor-pointer"
            >
              Clear all
            </button>
          )}
        </fieldset>
      )}

      <div role="status">
        {status && <p className="mt-5 text-sm text-[#4B5B54]">{status}</p>}
        {answer && (
          <div className="mt-5 border-l-2 border-[#8A6D3B] pl-4">
            <p className="text-sm text-[#4B5B54]">
              {usd(answer.amount)}, {categoryLabel(answer.category)}
              {answer.amount_note && `. ${answer.amount_note}`}
              {answer.store_note && `. ${answer.store_note}`}
            </p>
            <p className="mt-2 max-w-2xl">{answer.explanation}</p>
            <ol className="mt-4 max-w-md">
              {answer.results.map((card) => (
                <li key={card.card_id} className="flex justify-between gap-4 py-1.5 text-sm border-t border-[#C7D2C4]">
                  <span>{card.card_name}</span>
                  <span className="font-['IBM_Plex_Mono',_monospace] tabular-nums whitespace-nowrap">
                    {usd(card.reward)} ({Number((card.rate * 100).toFixed(2))}%)
                  </span>
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </section>
  );
}

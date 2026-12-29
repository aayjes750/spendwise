# SpendWise

**Live demo:** [spendwise-aayjes.vercel.app](https://spendwise-aayjes.vercel.app) · *Work in progress*

SpendWise recommends credit cards based on how you actually spend. Enter your yearly spending by category, and it ranks 54 cards from 10 issuers by projected first-year net value (rewards + sign-up bonus − annual fee).

## Features

- **Bank statement upload**: fills in your spending from a CSV, read entirely in the browser
- **Single-card ranking**: the best individual card for your spending
- **Best two-card pairs**: assigns each category to whichever card in the pair earns more
- **No-annual-fee cards** and **no-fee pairs**
- **Student mode**: cards available to people with no credit history
- **Ask about a purchase**: type “$80 dinner, which card?” and get a pick, optionally from only the cards you own
- Handles spending caps and variable bonus categories (e.g. "your highest spending category")

## Tech stack

- **Backend:** Python, FastAPI, Pydantic (deployed on Render)
- **AI:** Claude API with structured outputs
- **Database:** Postgres
- **Containers:** Docker, Docker Compose
- **Frontend:** React + Vite (deployed on Vercel)
- **Tests:** pytest (backend) and Vitest (frontend), run on every push via GitHub Actions

## How the AI helper works

1. Claude turns the question into a category and an amount, in a fixed schema.
2. Pydantic validates them. Anything invalid is rejected.
3. The same rules engine as the rest of the app ranks the cards. Claude does no math.
4. Claude explains the ranking using only the engine's output. If the explanation contains a number the engine didn't produce, it is replaced by a plain template.

`POST /api/ask` runs all four steps. `POST /api/purchase` is step 3 alone, for when the category and amount are already known.

It needs an `ANTHROPIC_API_KEY` environment variable on the server; the rest of the app works without one. Requests are limited per visitor and per day. These counters are in memory, so a restart resets them.

## How statement upload works

The CSV is parsed in the browser and never sent to the server. Only the yearly total per category is, when you ask for a ranking.

It handles both sign conventions, separate debit and credit columns, summaries above the header, and files with no header. Rules match store names to categories; the bank's own category is the fallback, and stores matched by neither are listed first for you to check. Refunds lower the total of the store they came from. Payments and transfers aren't counted. The total is scaled to a year from the dates in the file, so one-off purchases in a short statement are overstated.

## Run with Docker

Starts the API and its own Postgres, already loaded with the cards:

```bash
docker compose up --build        # API at http://localhost:8000
docker compose run --rm test     # all tests, including the Postgres ones
docker compose down              # stop (add -v to delete the local database)
```

To point the frontend at it, run `VITE_API_URL=http://localhost:8000 npm run dev` in `frontend/`.

## Run without Docker

```bash
# backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
uvicorn main:app --reload

# frontend
cd frontend
npm install
npm run dev

# tests
python3 -m pytest -v
cd frontend && npm test
```

## Card database

`cards_seed.json` is the source of truth for card terms. `seed_db.py` creates the tables in `schema.sql` and loads the file into Postgres:

```bash
export DATABASE_URL="postgresql://..."
python3 seed_db.py
```

To change or add a card, edit `cards_seed.json` and run `seed_db.py` again. Set `"is_active": false` when a card closes to new applicants. Each card has a `source_url` and a `last_verified` date; a missing date means a detail is unconfirmed.

Without `DATABASE_URL`, or if the database can't be reached, the API uses `cards_seed.json` directly. The API's root URL reports which source is in use.

**How cards are valued:** points count as 1 cent each. Flights and hotels are separate categories, valued at the rate for booking directly with the airline or hotel. Costco purchases compare only cards on networks Costco accepts in the US. Rotating categories, and credits limited to certain merchants or booking portals, are not counted.

## Status

Actively in development. Planned next: more cards, and saving spending profiles.

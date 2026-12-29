"""
Where the API gets its cards.

With DATABASE_URL set, cards come from Postgres. Without it (local
development, tests), or if the database can't be reached, they come from
cards_seed.json, so the site keeps working.
"""
import json
import logging
import os
import time
from pathlib import Path
from typing import List, Optional, Tuple

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from models import CreditCard

logger = logging.getLogger("uvicorn.error")

BASE_DIR = Path(__file__).resolve().parent
SEED_PATH = BASE_DIR / "cards_seed.json"
SCHEMA_PATH = BASE_DIR / "schema.sql"

CACHE_SECONDS = 3600  # cards rarely change, so don't query on every request
RETRY_SECONDS = 60    # how soon to try Postgres again after a failure

# cards table column -> CreditCard attribute
COLUMNS = {
    "id": "id",
    "name": "card_name",
    "issuer": "issuer",
    "network": "network",
    "annual_fee": "annual_fee",
    "annual_fee_waived_first_year": "annual_fee_waived_first_year",
    "credits": "credits",
    "credits_category": "credits_category",
    "signup_bonus_value": "signup_bonus_value",
    "signup_bonus_spend_requirement": "signup_bonus_spend_req",
    "signup_bonus_timeline_months": "signup_bonus_timeline_months",
    "point_valuation": "point_valuation",
    "first_year_multiplier": "first_year_multiplier",
    "ongoing_rates": "ongoing_rates",
    "spending_cap_category": "cap_cat",
    "spending_cap_limit": "cap_limit",
    "reward_rate_after_cap": "rate_after_cap",
    "bonus_eligible_categories": "bonus_eligible_categories",
    "is_business": "is_business",
    "is_student": "is_student",
    "is_active": "is_active",
    "note": "note",
    "source_url": "source_url",
    "last_verified": "last_verified",
}

_cache: Optional[Tuple[float, List[CreditCard], str]] = None  # (expires, cards, source)


def connect(url: str) -> psycopg.Connection:
    # Prepared statements are off because hosted Postgres often sits behind a
    # connection pooler that doesn't support them.
    return psycopg.connect(url, connect_timeout=10, prepare_threshold=None)


def read_seed_file() -> List[CreditCard]:
    """Every card in cards_seed.json, including ones closed to new applicants."""
    with open(SEED_PATH, encoding="utf-8") as f:
        return [CreditCard(**card) for card in json.load(f)]


def _to_db(value):
    return Jsonb(value) if isinstance(value, dict) else value


def seed(conn: psycopg.Connection) -> None:
    """Make the database match cards_seed.json. Safe to run repeatedly."""
    cards = read_seed_file()
    columns = list(COLUMNS)
    upsert = (
        f"INSERT INTO cards ({', '.join(columns)}) "
        f"VALUES ({', '.join(['%s'] * len(columns))}) "
        "ON CONFLICT (id) DO UPDATE SET "
        + ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c != "id")
    )
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        # Hide, rather than delete, cards that were removed from the file.
        cur.execute(
            "UPDATE cards SET is_active = false WHERE NOT (id = ANY(%s))",
            ([c.id for c in cards],),
        )
        cur.executemany(
            upsert, [[_to_db(getattr(c, COLUMNS[col])) for col in columns] for c in cards]
        )
        cur.execute(
            "DELETE FROM reward_rates WHERE card_id = ANY(%s)", ([c.id for c in cards],)
        )
        cur.executemany(
            "INSERT INTO reward_rates (card_id, category, rate) VALUES (%s, %s, %s)",
            [(c.id, category, rate) for c in cards for category, rate in c.rates.items()],
        )


def fetch_active_cards(conn: psycopg.Connection) -> List[CreditCard]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT {', '.join('c.' + col for col in COLUMNS)}, "
            "json_object_agg(r.category, r.rate) AS rates "
            "FROM cards c JOIN reward_rates r ON r.card_id = c.id "
            "WHERE c.is_active GROUP BY c.id ORDER BY c.name"
        )
        rows = cur.fetchall()
    return [
        CreditCard(rates=row["rates"], **{attr: row[col] for col, attr in COLUMNS.items()})
        for row in rows
    ]


def load_cards() -> Tuple[List[CreditCard], str]:
    """Cards open to new applicants, and where they came from ("postgres" or "json")."""
    global _cache
    now = time.monotonic()
    if _cache and now < _cache[0]:
        return _cache[1], _cache[2]

    lifetime = CACHE_SECONDS
    url = os.environ.get("DATABASE_URL")
    if url:
        try:
            with connect(url) as conn:
                cards = fetch_active_cards(conn)
            if not cards:
                raise RuntimeError("no cards found; run seed_db.py")
            _cache = (now + lifetime, cards, "postgres")
            return cards, "postgres"
        except Exception as e:
            logger.error("Postgres unavailable, using cards_seed.json: %s", e)
            lifetime = RETRY_SECONDS

    cards = sorted((c for c in read_seed_file() if c.is_active), key=lambda c: c.card_name)
    _cache = (now + lifetime, cards, "json")
    return cards, "json"

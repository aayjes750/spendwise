"""
Create the tables and load cards_seed.json into Postgres.

    export DATABASE_URL="postgresql://..."
    python3 seed_db.py

Run it again whenever cards_seed.json changes. The file is the source of
truth, so edits made directly in the database are overwritten.
"""
import os
import sys

from database import connect, fetch_active_cards, seed

if __name__ == "__main__":
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set.")
    with connect(url) as conn:
        seed(conn)
        print(f"Done: {len(fetch_active_cards(conn))} active cards in the database.")

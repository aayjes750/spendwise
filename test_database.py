"""
Tests for the card data and the Postgres layer.

The Postgres tests run only when TEST_DATABASE_URL is set (CI sets it). They
work in a temporary schema that is dropped afterwards.
"""
import os
import uuid

import pytest

import database
from engine import calculate_card_rewards, optimize_top_wallets
from models import CreditCard, SpendingProfile

TEST_URL = os.environ.get("TEST_DATABASE_URL")
needs_postgres = pytest.mark.skipif(not TEST_URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.setattr(database, "_cache", None)
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.fixture
def conn():
    schema = f"test_{uuid.uuid4().hex}"
    with database.connect(TEST_URL) as connection:
        connection.autocommit = True
        connection.execute(f"CREATE SCHEMA {schema}")
        connection.execute(f"SET search_path TO {schema}")
        try:
            yield connection
        finally:
            connection.execute(f"DROP SCHEMA {schema} CASCADE")


def active_seed_cards():
    return {c.id: c for c in database.read_seed_file() if c.is_active}


# ---------- card data ----------

def test_seed_cards_are_valid():
    cards = database.read_seed_file()
    assert len({c.id for c in cards}) == len(cards), "duplicate card"
    for c in cards:
        assert "catch_all" in c.rates, c.card_name
        assert all(0 <= rate <= 0.10 for rate in c.rates.values()), c.card_name
        assert c.source_url, c.card_name
        if c.signup_bonus_spend_req:
            assert c.signup_bonus_timeline_months > 0, c.card_name


def test_closed_cards_are_not_recommended():
    cards, source = database.load_cards()
    assert source == "json"
    names = {c.card_name for c in cards}
    assert not names & {"Citi Custom Cash", "Petal 2 Visa", "Deserve EDU Mastercard"}


# ---------- engine rules the new data relies on ----------

def test_portal_only_rate_is_not_applied_to_general_travel():
    card = CreditCard(name="A", reward_rates={"travel_portal_booking": 0.05, "catch_all": 0.01})
    assert calculate_card_rewards(card, SpendingProfile(flights=600, hotels=400)).annual_rewards == 10


def test_first_year_multiplier_applies_alone_and_in_a_wallet():
    double = CreditCard(name="A", reward_rates={"catch_all": 0.015}, first_year_multiplier=2)
    flat = CreditCard(name="B", reward_rates={"catch_all": 0.02})
    profile = SpendingProfile(catch_all=1000)
    assert calculate_card_rewards(double, profile).annual_rewards == 30
    best = optimize_top_wallets([double, flat], profile, top_n=1)[0]
    assert best.best_category_assignments["catch_all"] == double.id


def test_streaming_cap_does_not_limit_choice_category():
    card = CreditCard(
        name="A",
        reward_rates={"streaming": 0.05, "custom_choice_category": 0.02, "catch_all": 0.01},
        bonus_eligible_categories=["grocery"],
        spending_cap_category="streaming", spending_cap_limit=8000, reward_rate_after_cap=0.01,
    )
    assert calculate_card_rewards(card, SpendingProfile(grocery=10000)).annual_rewards == 200


# ---------- Postgres ----------

@needs_postgres
def test_postgres_returns_the_same_cards_as_the_seed_file(conn):
    database.seed(conn)
    stored = {c.id: c for c in database.fetch_active_cards(conn)}
    assert stored == active_seed_cards()


@needs_postgres
def test_seeding_again_restores_the_file_and_hides_removed_cards(conn):
    database.seed(conn)
    conn.execute("UPDATE cards SET annual_fee = 1 WHERE id = 'amex_gold'")
    conn.execute("INSERT INTO reward_rates VALUES ('amex_gold', 'old_category', 0.5)")
    conn.execute("INSERT INTO cards (id, name, issuer) VALUES ('old', 'Old', 'Old')")
    conn.execute("INSERT INTO reward_rates VALUES ('old', 'catch_all', 0.01)")
    database.seed(conn)
    stored = {c.id: c for c in database.fetch_active_cards(conn)}
    assert stored == active_seed_cards()


def test_falls_back_to_file_when_database_is_unreachable(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")
    cards, source = database.load_cards()
    assert source == "json"
    assert {c.id for c in cards} == set(active_seed_cards())

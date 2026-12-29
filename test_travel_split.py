"""Flights and hotels are separate spending categories, but many cards still
define one "travel" rate, cap, credit or choice that covers both."""
import pytest

from database import read_seed_file
from engine import calculate_card_rewards
from models import CreditCard, SpendingProfile


@pytest.fixture(scope="module")
def cards():
    return {c.card_name: c for c in read_seed_file()}


@pytest.mark.parametrize("name, flights, hotels", [
    ("Amex Platinum", 0.05, 0.01),
    ("Amex Gold", 0.03, 0.01),
    ("Wells Fargo Autograph Journey", 0.04, 0.05),
    ("Chase Sapphire Reserve", 0.04, 0.04),       # one "travel" rate for both
    ("Capital One Venture Rewards", 0.02, 0.02),  # flat rate
])
def test_flight_and_hotel_rates(cards, name, flights, hotels):
    result = calculate_card_rewards(cards[name], SpendingProfile(flights=1000, hotels=1000))
    assert result.breakdown["flights"] == pytest.approx(1000 * flights)
    assert result.breakdown["hotels"] == pytest.approx(1000 * hotels)


def test_travel_cap_is_shared_by_flights_and_hotels():
    card = CreditCard(
        name="A", reward_rates={"travel": 0.03, "catch_all": 0.01},
        spending_cap_category="travel", spending_cap_limit=1000, reward_rate_after_cap=0.01,
    )
    result = calculate_card_rewards(card, SpendingProfile(flights=800, hotels=800))
    assert result.annual_rewards == pytest.approx(1000 * 0.03 + 600 * 0.01)


def test_choosing_travel_covers_flights_and_hotels(cards):
    boa = cards["Bank of America Customized Cash Rewards"]
    # Dining is the largest single category, but flights + hotels is larger.
    result = calculate_card_rewards(boa, SpendingProfile(dining=1000, flights=700, hotels=700))
    assert result.breakdown["flights"] == pytest.approx(700 * 0.06)
    assert result.breakdown["hotels"] == pytest.approx(700 * 0.06)
    assert result.breakdown["dining"] == pytest.approx(1000 * 0.01)


def test_airline_credit_ignores_hotel_spending(cards):
    journey = cards["Wells Fargo Autograph Journey"]
    assert calculate_card_rewards(journey, SpendingProfile(hotels=500)).effective_annual_fee == 95
    assert calculate_card_rewards(journey, SpendingProfile(flights=500)).effective_annual_fee == 45


def test_older_combined_travel_amount_is_split():
    profile = SpendingProfile(**{"travel": 1000, "grocery": 50})
    assert (profile.flights, profile.hotels, profile.grocery) == (500, 500, 50)


def test_combined_travel_must_not_be_negative():
    with pytest.raises(ValueError):
        SpendingProfile(**{"travel": -1000})

"""
Regression tests for five bugs that produced wrong rankings:
  1. Sign-up bonuses ignored the deadline for meeting the spend requirement.
  2. Wallets counted the same spending toward several sign-up bonuses.
  3. Bank of America's choice category bonus was never applied.
  4. Sapphire Reserve's travel credit was only mentioned in its note.
  5. Wallets fixed Custom Cash's bonus category before assigning categories.
"""
import json
from pathlib import Path

import pytest

from engine import calculate_card_rewards, optimize_top_wallets
from models import CreditCard, SpendingProfile


@pytest.fixture(scope="module")
def cards():
    with open(Path(__file__).parent / "cards_seed.json") as f:
        return {c["name"]: CreditCard(**c) for c in json.load(f)}


@pytest.fixture
def default_profile():
    """The amounts the website starts with."""
    return SpendingProfile(
        grocery=6000, dining=3600, flights=1400, hotels=1000, gas=1800,
        streaming=600, catch_all=4800,
    )


def bonus_card(name, value, required, months):
    return CreditCard(
        name=name, signup_bonus_value=value,
        signup_bonus_spend_requirement=required,
        signup_bonus_timeline_months=months,
        reward_rates={"catch_all": 0.01},
    )


def wallet(pair, profile):
    return optimize_top_wallets(list(pair), profile, wallet_size=2, top_n=1)[0]


# 1. bonus deadline

@pytest.mark.parametrize("annual_spend, expected", [(19999, 0.0), (20000, 1000.0)])
def test_bonus_requires_meeting_spend_within_deadline(annual_spend, expected):
    card = bonus_card("A", 1000, 5000, 3)  # needs $5,000 in 3 months = $20,000/yr pace
    result = calculate_card_rewards(card, SpendingProfile(catch_all=annual_spend))
    assert result.signup_bonus_earned == expected


def test_bonus_without_spend_requirement_is_always_earned():
    card = bonus_card("A", 25, 0, 0)
    assert calculate_card_rewards(card, SpendingProfile()).signup_bonus_earned == 25


# 2. one dollar counts toward one bonus

def test_wallet_does_not_reuse_spend_across_bonuses():
    pair = [bonus_card("A", 500, 3000, 3), bonus_card("B", 700, 3000, 3)]
    # $4,000 in 3 months covers either requirement, not both: keep the larger.
    result = wallet(pair, SpendingProfile(catch_all=16000))
    assert result.total_signup_bonus == 700


def test_wallet_earns_both_bonuses_when_spend_covers_both():
    pair = [bonus_card("A", 500, 3000, 3), bonus_card("B", 700, 3000, 6)]
    # $3,000 by month 3, then another $3,000 by month 6.
    result = wallet(pair, SpendingProfile(catch_all=12000))
    assert result.total_signup_bonus == 1200


# explaining bonuses that weren't counted

def test_missed_bonus_reports_requirement_and_projected_spend(cards, default_profile):
    result = calculate_card_rewards(cards["Chase Sapphire Preferred"], default_profile)
    assert result.missed_bonus.spend_requirement == 5000
    assert result.missed_bonus.months == 3
    assert result.missed_bonus.projected_spend == 4800
    assert not result.missed_bonus.conflicts_with_other_card


def test_no_missed_bonus_when_earned_or_not_offered():
    profile = SpendingProfile(catch_all=12000)
    assert calculate_card_rewards(bonus_card("A", 200, 500, 3), profile).missed_bonus is None
    assert calculate_card_rewards(bonus_card("B", 0, 0, 0), profile).missed_bonus is None


def test_wallet_explains_bonus_lost_to_the_other_card():
    pair = [bonus_card("A", 500, 3000, 3), bonus_card("B", 700, 3000, 3)]
    a, b = wallet(pair, SpendingProfile(catch_all=16000)).cards
    assert a.missed_bonus.conflicts_with_other_card
    assert b.missed_bonus is None


# 3. Bank of America choice category

def test_bofa_choice_category_gets_bonus_rate(cards):
    boa = cards["Bank of America Customized Cash Rewards"]
    result = calculate_card_rewards(boa, SpendingProfile(dining=5000))
    assert result.annual_rewards == pytest.approx(5000 * 0.06)  # first-year rate


def test_bofa_cap_is_shared_and_grocery_is_not_a_choice(cards):
    boa = cards["Bank of America Customized Cash Rewards"]
    result = calculate_card_rewards(boa, SpendingProfile(grocery=8000, dining=5000))
    assert result.breakdown["grocery"] == pytest.approx(8000 * 0.02)
    # $2,000 of the $10,000 cap is left for dining
    assert result.breakdown["dining"] == pytest.approx(2000 * 0.06 + 3000 * 0.01)


# 4. Sapphire Reserve travel credit

@pytest.mark.parametrize("hotels, credit", [(0, 0), (100, 100), (2400, 300)])
def test_travel_credit_reduces_fee_up_to_travel_spend(cards, hotels, credit):
    csr = cards["Chase Sapphire Reserve"]
    result = calculate_card_rewards(csr, SpendingProfile(hotels=hotels))
    assert result.effective_annual_fee == csr.annual_fee - credit


# 5. variable bonus category inside a wallet

def test_custom_cash_bonus_moves_to_category_partner_does_not_cover(cards, default_profile):
    pair = [cards["Amex Blue Cash Preferred"], cards["Citi Custom Cash"]]
    result = wallet(pair, default_profile)
    assert result.total_annual_rewards == pytest.approx(702)
    assert result.best_category_assignments["grocery"] == pair[0].id
    assert result.best_category_assignments["dining"] == pair[1].id


def test_wallet_rewards_never_below_either_card_alone(cards, default_profile):
    personal = [c for c in cards.values() if not c.is_business]
    alone = {c.id: calculate_card_rewards(c, default_profile).annual_rewards for c in personal}
    for w in optimize_top_wallets(personal, default_profile, top_n=1000):
        assert w.total_annual_rewards >= max(alone[c.card_id] for c in w.cards) - 0.01


# end to end

def test_default_profile_top_card(cards, default_profile):
    """Sapphire Preferred used to win on a bonus this profile can't reach."""
    csp = calculate_card_rewards(cards["Chase Sapphire Preferred"], default_profile)
    gold = calculate_card_rewards(cards["Amex Gold"], default_profile)
    assert csp.signup_bonus_earned == 0
    assert gold.net_first_year_value > csp.net_first_year_value

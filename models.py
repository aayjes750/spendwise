from datetime import date
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class SpendingProfile(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    grocery: float = Field(default=0.0, ge=0)
    dining: float = Field(default=0.0, ge=0)
    flights: float = Field(default=0.0, ge=0)
    hotels: float = Field(default=0.0, ge=0)
    gas: float = Field(default=0.0, ge=0)
    streaming: float = Field(default=0.0, ge=0)
    catch_all: float = Field(default=0.0, ge=0, alias="catchAll")

    @model_validator(mode="before")
    @classmethod
    def split_combined_travel(cls, data):
        """Accept the older single `travel` amount, split evenly, so a page
        opened before this change still gets sensible results."""
        if isinstance(data, dict) and isinstance(data.get("travel"), (int, float)):
            data = dict(data)
            half = data.pop("travel") / 2
            data["flights"] = data.get("flights", 0) + half
            data["hotels"] = data.get("hotels", 0) + half
        return data


class CreditCard(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="allow")

    id: Optional[str] = None
    card_name: str = Field(default="", alias="name")
    issuer: Optional[str] = "Generic"
    # visa, mastercard, amex or discover. None if it varies or is unconfirmed
    # (Capital One is moving many of its cards to Discover).
    network: Optional[str] = None
    is_business: bool = Field(default=False, alias="is_business")
    is_student: bool = Field(default=False, alias="is_student")
    annual_fee: float = Field(default=0.0, alias="annual_fee")
    annual_fee_waived_first_year: bool = Field(
        default=False, alias="annual_fee_waived_first_year"
    )
    credits: float = 0.0
    # If set, `credits` only offsets spending in this category (e.g. a $300
    # travel credit is worth nothing to someone who doesn't travel).
    credits_category: Optional[str] = None
    signup_bonus_value: float = Field(default=0.0, alias="signup_bonus_value")
    signup_bonus_spend_req: float = Field(
        default=0.0, alias="signup_bonus_spend_requirement"
    )
    # Months allowed to meet the spend requirement.
    signup_bonus_timeline_months: float = 12
    point_valuation: float = Field(default=0.01, alias="pointValuation")
    rates: Dict[str, float] = Field(default_factory=dict, alias="reward_rates")

    # NOTE: these three were previously aliased to "capCat" / "capLimit" /
    # "rateAfterCap", which never matched any key actually present in
    # cards_seed.json ("spending_cap_category" / "spending_cap_limit" /
    # "reward_rate_after_cap"). Because the model allows extra fields,
    # Pydantic silently accepted the mismatch instead of erroring, so
    # cap_cat/cap_limit/rate_after_cap were None for every card, and no
    # spending cap was ever actually enforced. Fixed to match the real data.
    cap_cat: Optional[str] = Field(default=None, alias="spending_cap_category")
    cap_limit: Optional[float] = Field(default=None, alias="spending_cap_limit")
    rate_after_cap: Optional[float] = Field(default=None, alias="reward_rate_after_cap")

    # Categories a variable bonus ("top category" / "category of your choice")
    # may land on. None means any category except catch_all.
    bonus_eligible_categories: Optional[List[str]] = None

    # Multiplies everything earned in year one (Discover doubles it).
    first_year_multiplier: float = 1.0
    # Rates that replace the ones in `rates` after the first year.
    ongoing_rates: Optional[Dict[str, float]] = None

    # False once the card is closed to new applicants.
    is_active: bool = True
    source_url: Optional[str] = None
    last_verified: Optional[date] = None
    note: Optional[str] = None

    @model_validator(mode="after")
    def set_card_defaults(self):
        # Auto-generate a kebab/snake ID if missing
        if not self.id:
            self.id = self.card_name.lower().replace(" ", "_")

        # Infer issuer from the first word if omitted
        if not self.issuer or self.issuer == "Generic":
            self.issuer = self.card_name.split()[0] if self.card_name else "Unknown"

        # Flag business cards automatically based on naming patterns
        name_lower = self.card_name.lower()
        if "business" in name_lower or "ink" in name_lower:
            self.is_business = True

        # Flag student cards automatically if the name says so; cards without
        # "student" in the name can still be marked explicitly in the seed
        # data (e.g. beginner/credit-building cards aimed at the same audience).
        if "student" in name_lower:
            self.is_student = True

        return self


class PurchaseCategory(str, Enum):
    """What a single purchase can be. Values match the names used in card data."""

    GROCERY = "grocery"
    ONLINE_GROCERY = "online_grocery"
    WHOLESALE_CLUBS = "wholesale_clubs"
    DINING = "dining"
    FLIGHTS = "flights"
    HOTELS = "hotels"
    GAS = "gas"
    TRANSIT = "transit"
    STREAMING = "streaming"
    ENTERTAINMENT = "entertainment"
    DRUGSTORE = "drugstore"
    HOME_IMPROVEMENT = "home_improvement"
    OFFICE_SUPPLIES = "office_supplies"
    PHONE = "phone"
    AMAZON = "amazon"
    ONLINE_RETAIL = "online_retail"
    CATCH_ALL = "catch_all"  # anything else


class Store(str, Enum):
    """Stores that don't take every credit card (US rules)."""

    COSTCO = "costco"  # warehouses and their gas stations
    COSTCO_ONLINE = "costco_online"


class Purchase(BaseModel):
    category: PurchaseCategory
    store: Optional[Store] = None
    amount: float = Field(gt=0, le=1_000_000, allow_inf_nan=False)
    # Compare only these cards, e.g. the ones someone owns. None means all.
    card_ids: Optional[List[str]] = None


class PurchaseResult(BaseModel):
    card_id: str
    card_name: str
    issuer: str
    reward: float  # dollars back on this purchase
    rate: float    # reward / amount
    # What has to be true for the reward to be right, in plain English.
    conditions: List[str]
    note: Optional[str] = None  # the card's own note, e.g. a required membership


class MissedBonus(BaseModel):
    """Why a card's sign-up bonus wasn't counted."""

    value: float
    spend_requirement: float
    months: float
    projected_spend: float  # total spending expected within those months
    # True if the bonus is reachable alone, but not together with the other
    # bonuses counted in the same wallet.
    conflicts_with_other_card: bool = False


class CardEvaluationResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    card_id: str
    card_name: str
    issuer: str
    annual_fee: float
    effective_annual_fee: float
    signup_bonus_earned: float
    missed_bonus: Optional[MissedBonus] = None
    annual_rewards: float
    net_first_year_value: float
    breakdown: Dict[str, float]


class MultiCardWalletResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    cards: List[CardEvaluationResult]
    total_net_value: float
    total_annual_rewards: float
    total_effective_fee: float
    total_signup_bonus: float
    best_category_assignments: Dict[str, str]
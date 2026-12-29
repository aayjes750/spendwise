from itertools import combinations, product
from typing import Dict, FrozenSet, List, Optional, Set

from models import CreditCard, SpendingProfile, CardEvaluationResult, MissedBonus, MultiCardWalletResult, Purchase, PurchaseResult, Store

# Categories that belong to a broader one. A card can use either name: a
# "travel" rate, cap, credit or choice covers both flights and hotels, and a
# "flights" rate overrides "travel" for flights.
PARENT_CATEGORY = {
    "flights": "travel",
    "hotels": "travel",
    "online_grocery": "grocery",
    "amazon": "online_retail",
    "phone": "internet_cable_phone",
}

# Categories that share a single combined spending cap on some cards
# (e.g. one card that caps 5% across grocery + gas + dining together,
# rather than capping each category separately).
COMBINED_CAP_GROUPS = {
    "combined_bonus_categories": ["grocery", "gas", "dining"],
    "combined_business_bonus_categories": ["dining", "gas"],
    "gas_dining_combined_categories": ["gas", "dining"],
    "custom_choice_and_grocery_combined": ["grocery", "wholesale_clubs"],
    "ink_preferred_combined_categories": ["travel", "dining"],
}

# Reward-rate keys that don't name a fixed category. AUTO keys pay the bonus
# on whichever eligible category the card sees the most spend in; CHOICE keys
# let the cardholder pick, so we assume they pick the most valuable one.
AUTO_CATEGORY_KEYS = {"highest_spending_category"}
CHOICE_CATEGORY_KEYS = {"custom_choice_category", "custom_choice_five_percent_tier"}
DYNAMIC_CATEGORY_KEYS = AUTO_CATEGORY_KEYS | CHOICE_CATEGORY_KEYS

# Caps that a card's variable bonus category counts toward. Any other cap
# (e.g. one on streaming only) leaves the variable category uncapped.
DYNAMIC_CAP_KEYS = DYNAMIC_CATEGORY_KEYS | {"custom_choice_and_grocery_combined"}

# Credit card networks accepted by stores that don't take them all.
# https://www.costco.com/online-payment-methods.html
ACCEPTED_NETWORKS = {
    Store.COSTCO: {"visa"},
    Store.COSTCO_ONLINE: {"visa", "mastercard"},
}
STORE_RULES = {
    Store.COSTCO: "Costco warehouses only take Visa credit cards.",
    Store.COSTCO_ONLINE: "Costco.com only takes Visa and Mastercard credit cards.",
}
# Reward-rate key for cards that pay a special rate at a store.
STORE_RATE_KEYS = {Store.COSTCO: "costco", Store.COSTCO_ONLINE: "costco"}

RewardTable = Dict[FrozenSet[str], Dict[str, float]]


def _covers(name: str, cat: str) -> bool:
    """Whether a category name used by a card includes spending category `cat`."""
    return name == cat or PARENT_CATEGORY.get(cat) == name


def _base_rate(card: CreditCard, cat: str) -> float:
    for name in (cat, PARENT_CATEGORY.get(cat)):
        if name in card.rates:
            return card.rates[name]
    # Rates that need a booking through the issuer's own travel portal
    # ("travel_portal_booking") are deliberately not applied to general travel.
    return card.rates.get("catch_all", 0.01)


def _value_per_point(card: CreditCard) -> float:
    return card.point_valuation / 0.01 * card.first_year_multiplier


def _dynamic_key(card: CreditCard) -> Optional[str]:
    return next((k for k in card.rates if k in DYNAMIC_CATEGORY_KEYS), None)


def _dynamic_category_options(card: CreditCard, spend_map: Dict[str, float]) -> List[Optional[str]]:
    """Categories the card's variable bonus could land on, given the spend
    actually put on this card. [None] if it has no variable bonus."""
    key = _dynamic_key(card)
    if key is None:
        return [None]
    # Flights and hotels count as one "travel" category here, as they do on
    # the cards that offer this kind of bonus.
    spend_by_name: Dict[str, float] = {}
    for cat, spend in spend_map.items():
        name = PARENT_CATEGORY.get(cat, cat)
        spend_by_name[name] = spend_by_name.get(name, 0.0) + spend
    allowed = card.bonus_eligible_categories
    eligible = [
        name for name in spend_by_name
        if name != "catch_all" and (allowed is None or name in allowed)
    ]
    if not eligible:
        return [None]
    if key in AUTO_CATEGORY_KEYS:
        return [max(eligible, key=spend_by_name.get)]
    return eligible


def _counts_toward_cap(card: CreditCard, cat: str, is_dynamic_target: bool) -> bool:
    if not (card.cap_cat and card.cap_limit):
        return False
    capped_names = COMBINED_CAP_GROUPS.get(card.cap_cat, [card.cap_cat])
    return (is_dynamic_target and card.cap_cat in DYNAMIC_CAP_KEYS) or any(
        _covers(name, cat) for name in capped_names
    )


def _earn_for_category(
    card: CreditCard,
    cat: str,
    spend: float,
    cap_usage: Dict[str, float],
    dynamic_cat: Optional[str] = None,
) -> float:
    """
    Dollar rewards earned by `card` on `spend` in category `cat`, respecting
    single-category caps, combined-category caps, and dynamic "top/chosen
    category" bonuses.

    `cap_usage` is a running total of dollars already counted against this
    card's cap, keyed by card.id. Pass the SAME dict across every category
    you evaluate for a given card (or wallet containing that card) so a
    combined cap is correctly shared instead of being reset per category.
    """
    is_dynamic_target = dynamic_cat is not None and _covers(dynamic_cat, cat)
    if is_dynamic_target:
        rate = card.rates.get(_dynamic_key(card), _base_rate(card, cat))
    else:
        rate = _base_rate(card, cat)

    if not _counts_toward_cap(card, cat, is_dynamic_target):
        return spend * rate * _value_per_point(card)

    post_rate = card.rate_after_cap if card.rate_after_cap is not None else rate
    cap = card.cap_limit

    used = cap_usage.get(card.id, 0.0)
    elig = min(spend, max(0.0, cap - used))
    over = spend - elig
    cap_usage[card.id] = used + elig

    return (elig * rate + over * post_rate) * _value_per_point(card)


def _best_breakdown(card: CreditCard, spend_map: Dict[str, float]) -> Dict[str, float]:
    """Unrounded rewards per category when `spend_map` is all put on `card`."""
    best: Dict[str, float] = {}
    best_total = -1.0
    for dynamic_cat in _dynamic_category_options(card, spend_map):
        cap_usage: Dict[str, float] = {}
        breakdown = {
            cat: _earn_for_category(card, cat, spend, cap_usage, dynamic_cat)
            for cat, spend in spend_map.items()
        }
        total = sum(breakdown.values())
        if total > best_total:
            best, best_total = breakdown, total
    return best


def _attainable_bonuses(cards: List[CreditCard], annual_spend: float) -> Set[str]:
    """
    IDs of the cards whose sign-up bonuses can be earned together, choosing
    the most valuable achievable set.

    Assumes spending is even through the year and all cards are opened at the
    start of it. A dollar counts toward only one card's requirement, so for
    each deadline, the requirements due by then must fit in the spending
    available by then.

    KNOWN SIMPLIFICATION: doesn't deduct the rewards lost by putting spend on
    a card that isn't the best earner for it just to reach its bonus.
    """
    monthly = annual_spend / 12
    best: Set[str] = set()
    best_value = 0.0
    for size in range(1, len(cards) + 1):
        for subset in combinations(cards, size):
            required = 0.0
            feasible = True
            for card in sorted(subset, key=lambda c: c.signup_bonus_timeline_months):
                required += card.signup_bonus_spend_req
                if card.signup_bonus_spend_req > 0 and (
                    required > monthly * card.signup_bonus_timeline_months + 1e-6
                ):
                    feasible = False
                    break
            value = sum(c.signup_bonus_value for c in subset)
            if feasible and value > best_value:
                best, best_value = {c.id for c in subset}, value
    return best


def _missed_bonus(
    card: CreditCard, attainable: Set[str], annual_spend: float
) -> Optional[MissedBonus]:
    """Details for explaining an uncounted bonus, or None if there isn't one."""
    if card.signup_bonus_value <= 0 or card.id in attainable:
        return None
    return MissedBonus(
        value=card.signup_bonus_value,
        spend_requirement=card.signup_bonus_spend_req,
        months=card.signup_bonus_timeline_months,
        projected_spend=round(annual_spend / 12 * card.signup_bonus_timeline_months, 2),
        conflicts_with_other_card=card.id in _attainable_bonuses([card], annual_spend),
    )


def _effective_fee(card: CreditCard, spend_map: Dict[str, float]) -> float:
    base_fee = 0.0 if card.annual_fee_waived_first_year else card.annual_fee
    credit = card.credits
    if card.credits_category:
        eligible_spend = sum(
            spend for cat, spend in spend_map.items() if _covers(card.credits_category, cat)
        )
        credit = min(credit, eligible_spend)
    return max(0.0, base_fee - credit)


def calculate_card_rewards(card: CreditCard, spd: SpendingProfile) -> CardEvaluationResult:
    spend_map = spd.model_dump()
    earned = _best_breakdown(card, spend_map)
    tot_rewards = sum(earned.values())
    breakdown = {cat: round(value, 2) for cat, value in earned.items()}

    attainable = _attainable_bonuses([card], sum(spend_map.values()))
    sub_earned = card.signup_bonus_value if card.id in attainable else 0.0
    eff_fee = _effective_fee(card, spend_map)
    net_val = tot_rewards + sub_earned - eff_fee

    return CardEvaluationResult(
        card_id=card.id,
        card_name=card.card_name,
        issuer=card.issuer,
        annual_fee=card.annual_fee,
        effective_annual_fee=round(eff_fee, 2),
        signup_bonus_earned=round(sub_earned, 2),
        missed_bonus=_missed_bonus(card, attainable, sum(spend_map.values())),
        annual_rewards=round(tot_rewards, 2),
        net_first_year_value=round(net_val, 2),
        breakdown=breakdown,
    )


def rank_cards_for_profile(
    cards: List[CreditCard],
    spd: SpendingProfile,
    include_business: bool = False,
) -> List[CardEvaluationResult]:
    filtered_cards = [c for c in cards if include_business or not c.is_business]
    results = [calculate_card_rewards(c, spd) for c in filtered_cards]
    return sorted(results, key=lambda x: x.net_first_year_value, reverse=True)


def _after_first_year(card: CreditCard) -> CreditCard:
    """The card as it earns once its first-year boosts have ended."""
    return card.model_copy(update={
        "first_year_multiplier": 1.0,
        "rates": {**card.rates, **(card.ongoing_rates or {})},
    })


def _accepted(card: CreditCard, store: Optional[Store]) -> bool:
    """False only if the card is known not to work at the store."""
    return store is None or card.network is None or card.network in ACCEPTED_NETWORKS[store]


def _with_store_rate(card: CreditCard, purchase: Purchase) -> CreditCard:
    rate = card.rates.get(STORE_RATE_KEYS.get(purchase.store))
    cat = purchase.category.value
    if rate is None or rate <= _base_rate(card, cat):
        return card
    return card.model_copy(update={"rates": {**card.rates, cat: rate}})


def _purchase_conditions(card: CreditCard, cat: str, store: Optional[Store] = None) -> List[str]:
    conditions = []
    if store is not None and card.network is None:
        conditions.append(f"{STORE_RULES[store]} Check the logo on yours, because this card's network varies.")
    if cat in ("flights", "hotels") and _base_rate(card, cat) > card.rates.get("catch_all", 0.01):
        seller = "airline" if cat == "flights" else "hotel"
        conditions.append(f"This assumes you book directly with the {seller}.")
    label = cat.replace("_", " ")
    key = _dynamic_key(card)
    uses_dynamic = (
        key is not None
        and _dynamic_category_options(card, {cat: 1.0}) != [None]
        and card.rates[key] > _base_rate(card, cat)
    )
    if uses_dynamic and key in CHOICE_CATEGORY_KEYS:
        conditions.append(f"You need to have picked the category that covers {label} on this card.")
    elif uses_dynamic:
        conditions.append(f"This has to be your top spending category on this card ({label}).")
    if _counts_toward_cap(card, cat, uses_dynamic):
        conditions.append(
            f"The bonus rate covers about ${card.cap_limit:,.0f} of spending a year; "
            "this assumes you haven't used any of it."
        )
    return conditions


def rank_cards_for_purchase(
    cards: List[CreditCard],
    purchase: Purchase,
    include_business: bool = False,
    first_year: bool = False,
) -> List[PurchaseResult]:
    """
    Cards ranked by what they earn on one purchase of any kind.

    Uses the same rate, cap and choice rules as the yearly ranking, but leaves
    out sign-up bonuses and annual fees, because those don't depend on which
    card is used for a single purchase. First-year boosts count only when
    `first_year` is set.
    """
    if purchase.card_ids is not None:
        cards = [c for c in cards if c.id in purchase.card_ids]
    elif not include_business:
        cards = [c for c in cards if not c.is_business]

    cards = [c for c in cards if _accepted(c, purchase.store)]

    cat = purchase.category.value
    results = []
    for card in cards:
        if not first_year:
            card = _after_first_year(card)
        card = _with_store_rate(card, purchase)
        reward = sum(_best_breakdown(card, {cat: purchase.amount}).values())
        results.append(PurchaseResult(
            card_id=card.id,
            card_name=card.card_name,
            issuer=card.issuer,
            reward=round(reward, 2),
            rate=round(reward / purchase.amount, 4),
            conditions=_purchase_conditions(card, cat, purchase.store),
            note=card.note,
        ))
    # On a tie, prefer the card with fewer conditions attached.
    return sorted(results, key=lambda r: (-r.reward, len(r.conditions), r.card_name))


def _reward_table(card: CreditCard, spend_map: Dict[str, float]) -> RewardTable:
    """Rewards for every possible set of (non-zero) categories put on `card`."""
    active = [c for c, spend in spend_map.items() if spend > 0]
    return {
        frozenset(cats): _best_breakdown(card, {c: spend_map[c] for c in cats})
        for size in range(len(active) + 1)
        for cats in combinations(active, size)
    }


def _category_splits(spend_map: Dict[str, float], wallet_size: int) -> List[tuple]:
    """Every way to divide the non-zero categories among `wallet_size` cards."""
    active = [c for c, spend in spend_map.items() if spend > 0]
    return [
        tuple(
            frozenset(c for c, owner in zip(active, owners) if owner == i)
            for i in range(wallet_size)
        )
        for owners in product(range(wallet_size), repeat=len(active))
    ]


def _best_split(tables: List[RewardTable], splits: List[tuple]) -> tuple:
    totals = [{cats: sum(b.values()) for cats, b in t.items()} for t in tables]
    return max(splits, key=lambda split: sum(t[cats] for t, cats in zip(totals, split)))


def evaluate_single_wallet(
    combo: tuple,
    card_evals: Dict[str, CardEvaluationResult],
    spend_map: Dict[str, float],
    reward_tables: Optional[Dict[str, RewardTable]] = None,
    splits: Optional[List[tuple]] = None,
) -> MultiCardWalletResult:
    """
    Best value from using the cards in `combo` together. Tries every way of
    assigning whole categories to cards, so caps and variable bonus categories
    are accounted for.

    KNOWN SIMPLIFICATION: a category isn't split between two cards (e.g.
    moving to the second card once the first one's cap is used up).

    `reward_tables` and `splits` are shared across wallets by
    optimize_top_wallets; they are computed here if not supplied.
    """
    if reward_tables is None:
        reward_tables = {card.id: _reward_table(card, spend_map) for card in combo}
    if splits is None:
        splits = _category_splits(spend_map, len(combo))
    best_split = _best_split([reward_tables[card.id] for card in combo], splits)

    # Track each card's ACTUAL contribution within this wallet -- not its
    # standalone full-spend value -- so per-card numbers sum to the total.
    category_assignment: Dict[str, str] = {}
    per_card_rewards: Dict[str, float] = {}
    per_card_breakdown: Dict[str, Dict[str, float]] = {}
    for card, cats in zip(combo, best_split):
        earned = reward_tables[card.id][cats]
        per_card_rewards[card.id] = sum(earned.values())
        per_card_breakdown[card.id] = {cat: round(v, 2) for cat, v in earned.items()}
        for cat in cats:
            category_assignment[cat] = card.id

    # Categories with no spend earn nothing either way; point them at the card
    # with the better ordinary rate.
    for cat in spend_map:
        if cat not in category_assignment:
            category_assignment[cat] = max(
                combo, key=lambda c: _base_rate(c, cat) * c.point_valuation
            ).id

    attainable = _attainable_bonuses(list(combo), sum(spend_map.values()))

    # Categories a card wasn't assigned still appear in its breakdown at $0,
    # so the UI can show a consistent set of categories per card.
    for card in combo:
        for cat in spend_map:
            per_card_breakdown[card.id].setdefault(cat, 0.0)

    total_rewards = sum(per_card_rewards.values())

    chosen_evals = []
    for card in combo:
        base_eval = card_evals[card.id]  # effective fee doesn't depend on the wallet
        bonus = card.signup_bonus_value if card.id in attainable else 0.0
        chosen_evals.append(
            CardEvaluationResult(
                card_id=card.id,
                card_name=card.card_name,
                issuer=card.issuer,
                annual_fee=card.annual_fee,
                effective_annual_fee=base_eval.effective_annual_fee,
                signup_bonus_earned=round(bonus, 2),
                missed_bonus=_missed_bonus(card, attainable, sum(spend_map.values())),
                annual_rewards=round(per_card_rewards[card.id], 2),
                net_first_year_value=round(
                    per_card_rewards[card.id] + bonus - base_eval.effective_annual_fee, 2
                ),
                breakdown=per_card_breakdown[card.id],
            )
        )

    total_fee = sum(c.effective_annual_fee for c in chosen_evals)
    total_sub = sum(c.signup_bonus_earned for c in chosen_evals)
    net_yield = total_rewards + total_sub - total_fee

    return MultiCardWalletResult(
        cards=chosen_evals,
        total_net_value=round(net_yield, 2),
        total_annual_rewards=round(total_rewards, 2),
        total_effective_fee=round(total_fee, 2),
        total_signup_bonus=round(total_sub, 2),
        best_category_assignments=category_assignment,
    )


def optimize_top_wallets(
    cards: List[CreditCard],
    spd: SpendingProfile,
    wallet_size: int = 2,
    top_n: int = 3,
    include_business: bool = False,
) -> List[MultiCardWalletResult]:
    filtered_cards = [c for c in cards if include_business or not c.is_business]
    spend_map = spd.model_dump()
    card_evals = {c.id: calculate_card_rewards(c, spd) for c in filtered_cards}
    reward_tables = {c.id: _reward_table(c, spend_map) for c in filtered_cards}
    splits = _category_splits(spend_map, wallet_size)

    evaluated_wallets = [
        evaluate_single_wallet(combo, card_evals, spend_map, reward_tables, splits)
        for combo in combinations(filtered_cards, wallet_size)
    ]
    evaluated_wallets.sort(key=lambda w: w.total_net_value, reverse=True)
    return evaluated_wallets[:top_n]


def optimize_wallet_combo(
    cards: List[CreditCard],
    spd: SpendingProfile,
    wallet_size: int = 2,
    include_business: bool = False,
) -> MultiCardWalletResult:
    top_wallets = optimize_top_wallets(
        cards, spd, wallet_size=wallet_size, top_n=1, include_business=include_business
    )
    if not top_wallets:
        raise ValueError("No eligible cards found to form a wallet.")
    return top_wallets[0]
from typing import List
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

import ai
from database import load_cards
from models import SpendingProfile, CardEvaluationResult, MultiCardWalletResult, Purchase, PurchaseResult
from engine import (
    rank_cards_for_profile,
    rank_cards_for_purchase,
    optimize_wallet_combo,
    optimize_top_wallets,
    STORE_RULES,
)

app = FastAPI(title="SpendWise API")

# Trying every group of three cards takes about 30 seconds, long enough for a
# few requests to tie up the server.
MAX_WALLET_SIZE = 2

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def health_check():
    cards, source = load_cards()
    return {
        "status": "ok",
        "message": "SpendWise API is running",
        "cards": len(cards),
        "card_source": source,
    }

@app.post("/api/optimize", response_model=List[CardEvaluationResult])
def optimize_cards(
    spending: SpendingProfile,
    include_business: bool = Query(default=False)
):
    try:
        cards, _ = load_cards()
        return rank_cards_for_profile(cards, spending, include_business=include_business)
    except Exception as e:
        print(f"Error in /api/optimize: {e}")
        raise HTTPException(status_code=500, detail=str(e))

def _check_card_ids(card_ids, cards):
    unknown = set(card_ids or []) - {c.id for c in cards}
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown card_ids: {sorted(unknown)}")

@app.get("/api/cards")
def list_cards():
    """Names and ids, for picking the cards you own."""
    cards, _ = load_cards()
    return [{"id": c.id, "name": c.card_name, "issuer": c.issuer} for c in cards]

@app.post("/api/purchase", response_model=List[PurchaseResult])
def best_card_for_purchase(
    purchase: Purchase,
    include_business: bool = Query(default=False),
    first_year: bool = Query(default=False),
):
    """Which card earns the most on one purchase, in any category."""
    cards, _ = load_cards()
    _check_card_ids(purchase.card_ids, cards)
    return rank_cards_for_purchase(
        cards, purchase, include_business=include_business, first_year=first_year
    )

def _visitor(request: Request) -> str:
    # Render sits behind Cloudflare, which sets this header itself. The usual
    # X-Forwarded-For can be faked by the visitor.
    return request.headers.get("cf-connecting-ip") or request.client.host

@app.post("/api/ask", response_model=ai.AskResult)
def ask(body: ai.AskRequest, request: Request):
    """Like /api/purchase, but takes a sentence and explains the answer."""
    cards, _ = load_cards()
    _check_card_ids(body.card_ids, cards)
    if not ai.is_configured():
        raise HTTPException(status_code=503, detail="The AI helper isn’t set up yet.")
    if not ai.visitor_limit.allow(_visitor(request)):
        raise HTTPException(status_code=429, detail="That’s a lot of questions. Please try again in an hour.")
    if not ai.total_limit.allow("all"):
        raise HTTPException(status_code=429, detail="The AI helper has reached its limit for today. Please try again tomorrow.")

    try:
        purchase, amount_note = ai.to_purchase(ai.read_question(body.question), body.card_ids)
    except ai.QuestionNotUnderstood as e:
        raise HTTPException(status_code=422, detail=str(e))
    except ai.AIUnavailable:
        raise HTTPException(status_code=503, detail="The AI helper isn’t available right now. Please try again soon.")

    results = rank_cards_for_purchase(cards, purchase)
    store_note = STORE_RULES.get(purchase.store)
    if not results:  # only possible when every chosen card is refused by the store
        raise HTTPException(status_code=422, detail=f"{store_note} None of the cards you picked will work there.")
    explanation, by_ai = ai.explain(purchase, results)
    return ai.AskResult(
        category=purchase.category,
        amount=purchase.amount,
        amount_note=amount_note,
        store_note=store_note,
        results=results[:3],
        explanation=explanation,
        explained_by_ai=by_ai,
    )

@app.post("/api/optimize-wallet", response_model=MultiCardWalletResult)
def optimize_wallet(
    spending: SpendingProfile,
    wallet_size: int = Query(default=2, ge=2, le=MAX_WALLET_SIZE),
    include_business: bool = Query(default=False)
):
    try:
        cards, _ = load_cards()
        return optimize_wallet_combo(
            cards, 
            spending, 
            wallet_size=wallet_size, 
            include_business=include_business
        )
    except Exception as e:
        print(f"Error in /api/optimize-wallet: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/optimize-wallets", response_model=List[MultiCardWalletResult])
def optimize_wallets(
    spending: SpendingProfile,
    wallet_size: int = Query(default=2, ge=2, le=MAX_WALLET_SIZE),
    top_n: int = Query(default=3, ge=1, le=5),
    include_business: bool = Query(default=False)
):
    try:
        cards, _ = load_cards()
        return optimize_top_wallets(
            cards, 
            spending, 
            wallet_size=wallet_size, 
            top_n=top_n, 
            include_business=include_business
        )
    except Exception as e:
        print(f"Error in /api/optimize-wallets: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/optimize-no-fee", response_model=List[CardEvaluationResult])
def optimize_no_annual_fee_cards(
    spending: SpendingProfile,
    include_business: bool = Query(default=False)
):
    try:
        cards, _ = load_cards()
        no_fee_cards = [c for c in cards if c.annual_fee == 0.0]
        return rank_cards_for_profile(
            no_fee_cards, 
            spending, 
            include_business=include_business
        )
    except Exception as e:
        print(f"Error in /api/optimize-no-fee: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/optimize-student", response_model=List[CardEvaluationResult])
def optimize_student_cards(
    spending: SpendingProfile,
):
    try:
        cards, _ = load_cards()
        student_cards = [c for c in cards if c.is_student]
        return rank_cards_for_profile(
            student_cards,
            spending,
            include_business=False,
        )
    except Exception as e:
        print(f"Error in /api/optimize-student: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/optimize-wallets-no-fee", response_model=List[MultiCardWalletResult])
def optimize_no_fee_wallets(
    spending: SpendingProfile,
    wallet_size: int = Query(default=2, ge=2, le=MAX_WALLET_SIZE),
    top_n: int = Query(default=3, ge=1, le=5),
    include_business: bool = Query(default=False)
):
    try:
        cards, _ = load_cards()
        no_fee_cards = [c for c in cards if c.annual_fee == 0.0]
        return optimize_top_wallets(
            no_fee_cards,
            spending,
            wallet_size=wallet_size,
            top_n=top_n,
            include_business=include_business
        )
    except Exception as e:
        print(f"Error in /api/optimize-wallets-no-fee: {e}")
        raise HTTPException(status_code=500, detail=str(e))
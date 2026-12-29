from typing import List
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from database import load_cards
from models import SpendingProfile, CardEvaluationResult, MultiCardWalletResult, Purchase, PurchaseResult
from engine import (
    rank_cards_for_profile,
    rank_cards_for_purchase,
    optimize_wallet_combo,
    optimize_top_wallets,
)

app = FastAPI(title="SpendWise API")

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

@app.post("/api/purchase", response_model=List[PurchaseResult])
def best_card_for_purchase(
    purchase: Purchase,
    include_business: bool = Query(default=False),
    first_year: bool = Query(default=False),
):
    """Which card earns the most on one purchase, in any category."""
    cards, _ = load_cards()
    unknown = set(purchase.card_ids or []) - {c.id for c in cards}
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown card_ids: {sorted(unknown)}")
    return rank_cards_for_purchase(
        cards, purchase, include_business=include_business, first_year=first_year
    )

@app.post("/api/optimize-wallet", response_model=MultiCardWalletResult)
def optimize_wallet(
    spending: SpendingProfile,
    wallet_size: int = Query(default=2, ge=2, le=3),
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
    wallet_size: int = Query(default=2, ge=2, le=3),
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
    wallet_size: int = Query(default=2, ge=2, le=3),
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
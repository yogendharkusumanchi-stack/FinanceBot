from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import (
    CATEGORY_METADATA,
    CATEGORY_SYNONYMS,
    DEFAULT_MERCHANT_RULES,
    MERCHANT_ALIASES,
)
from app.models.feedback import MerchantRule
from app.models.transaction import Transaction

# Subcategory synonyms (distinct from top-level category synonyms!)
SUBCATEGORY_SYNONYMS: dict[str, tuple[str, str]] = {
    "groceries": ("Food and Dining", "Groceries"),
    "grocery": ("Food and Dining", "Groceries"),
    "food delivery": ("Food and Dining", "Food Delivery"),
    "restaurants": ("Food and Dining", "Restaurants"),
    "restaurant": ("Food and Dining", "Restaurants"),
    "cafes": ("Food and Dining", "Cafes & Snacks"),
    "cafe": ("Food and Dining", "Cafes & Snacks"),
    "coffee": ("Food and Dining", "Cafes & Snacks"),
    "ride hailing": ("Transportation", "Ride Hailing"),
    "fuel": ("Transportation", "Fuel"),
    "petrol": ("Transportation", "Fuel"),
    "diesel": ("Transportation", "Fuel"),
    "public transit": ("Transportation", "Public Transit"),
    "metro": ("Transportation", "Public Transit"),
    "tolls": ("Transportation", "Tolls & Parking"),
    "parking": ("Transportation", "Tolls & Parking"),
    "online retail": ("Shopping", "Online Retail"),
    "electronics": ("Shopping", "Electronics"),
    "fashion": ("Shopping", "Fashion & Apparel"),
    "clothing": ("Shopping", "Fashion & Apparel"),
    "furniture": ("Shopping", "Home & Furniture"),
    "movies": ("Entertainment", "Movies & Cinema"),
    "cinema": ("Entertainment", "Movies & Cinema"),
    "gaming": ("Entertainment", "Gaming"),
    "pharmacy": ("Healthcare", "Pharmacy"),
    "medicine": ("Healthcare", "Pharmacy"),
    "medicines": ("Healthcare", "Pharmacy"),
    "hospital": ("Healthcare", "Hospital & Clinic"),
    "diagnostics": ("Healthcare", "Diagnostics & Labs"),
    "online learning": ("Education", "Online Learning"),
    "tuition": ("Education", "Tuition & Fees"),
    "electricity": ("Bills and Utilities", "Electricity"),
    "broadband": ("Bills and Utilities", "Internet & Broadband"),
    "internet": ("Bills and Utilities", "Internet & Broadband"),
    "wifi": ("Bills and Utilities", "Internet & Broadband"),
    "mobile recharge": ("Bills and Utilities", "Mobile & Telecom"),
    "house rent": ("Rent", "House Rent"),
    "society maintenance": ("Rent", "Society Maintenance"),
    "streaming": ("Subscriptions", "Streaming"),
    "cloud storage": ("Subscriptions", "Cloud & Software"),
    "flights": ("Travel", "Flights"),
    "flight": ("Travel", "Flights"),
    "hotels": ("Travel", "Hotels & Stays"),
    "hotel": ("Travel", "Hotels & Stays"),
    "trains": ("Travel", "Trains & Buses"),
    "train": ("Travel", "Trains & Buses"),
    "investments": ("Financial", "Investments"),
    "investment": ("Financial", "Investments"),
    "mutual fund": ("Financial", "Investments"),
    "sip": ("Financial", "Investments"),
    "loan": ("Financial", "Loan & EMI"),
    "emi": ("Financial", "Loan & EMI"),
    "bank charges": ("Financial", "Bank Charges"),
    "bank charge": ("Financial", "Bank Charges"),
    "insurance": ("Financial", "Insurance"),
    "merchant refund": ("Refund / Reversal", "Merchant Refund"),
    "payment reversal": ("Refund / Reversal", "Payment Reversal"),
    "chargeback": ("Refund / Reversal", "Chargeback"),
    "reimbursement": ("Refund / Reversal", "Reimbursement"),
    "incoming transfer": ("Other Income", "Incoming Transfer"),
}

# Words that represent merchants when users ask "How much did I spend on Swiggy?"
GENERIC_NON_MERCHANT_WORDS = {
    "rent", "food", "grocery", "groceries", "dining", "payroll", "freelance",
    "dividend", "cashback", "salary", "house rent", "apartment rent", "monthly rent",
    "electricity board", "water board", "interest credit", "salary credit",
    "loan emi", "mutual fund sip", "bank charge", "sms charge",
}


@dataclass
class ExtractedEntities:
    category: str | None = None
    subcategory: str | None = None
    merchant: str | None = None
    transaction_type: str | None = None  # "income" | "expense" | None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    limit: int | None = None


def _build_merchant_vocab(db: Session | None, owner_id: int | None) -> dict[str, str]:
    vocab: dict[str, str] = {}
    for r in DEFAULT_MERCHANT_RULES:
        kw = str(r["keyword"]).strip().lower()
        if kw and kw not in GENERIC_NON_MERCHANT_WORDS and len(kw) >= 3:
            vocab[kw] = kw.title()
    for a in MERCHANT_ALIASES:
        alias = a["alias"].strip().lower()
        canonical = a["canonical"].strip().lower()
        if len(alias) >= 3 and alias not in GENERIC_NON_MERCHANT_WORDS:
            vocab[alias] = canonical.title()
    if db is not None and owner_id is not None:
        # Include user's custom merchant rules
        custom = db.scalars(
            select(MerchantRule.keyword).where(MerchantRule.owner_id == owner_id)
        ).all()
        for kw in custom:
            k = kw.strip().lower()
            if len(k) >= 2:
                vocab[k] = k.title()
        # Include distinct stored merchant names belonging to THIS authenticated user only
        user_merchants = db.scalars(
            select(Transaction.merchant)
            .where(Transaction.owner_id == owner_id, Transaction.merchant.is_not(None))
            .distinct()
        ).all()
        for m in user_merchants:
            if m and len(m.strip()) >= 3:
                ml = m.strip().lower()
                if ml not in GENERIC_NON_MERCHANT_WORDS:
                    vocab[ml] = m.strip()
    return vocab


def extract_entities(
    normalized: str,
    db: Session | None = None,
    owner_id: int | None = None,
) -> ExtractedEntities:
    padded = f" {normalized} "
    entities = ExtractedEntities()

    # 1. Merchant extraction (longest match first, strict token boundaries)
    vocab = _build_merchant_vocab(db, owner_id)
    for key in sorted(vocab.keys(), key=len, reverse=True):
        if f" {key} " in padded:
            entities.merchant = vocab[key]
            break

    # 2. Subcategory extraction (check before broad category so "groceries" -> Food & Dining / Groceries)
    for phrase in sorted(SUBCATEGORY_SYNONYMS.keys(), key=len, reverse=True):
        if f" {phrase} " in padded:
            cat, subcat = SUBCATEGORY_SYNONYMS[phrase]
            entities.category = cat
            entities.subcategory = subcat
            break

    # Also match canonical subcategory names from CATEGORY_METADATA
    if entities.subcategory is None:
        for cat_name, meta in CATEGORY_METADATA.items():
            for sub in meta["subcategories"]:  # type: ignore[union-attr]
                sub_low = str(sub).lower()
                if f" {sub_low} " in padded:
                    entities.category = cat_name
                    entities.subcategory = str(sub)
                    break
            if entities.subcategory:
                break

    # 3. Category extraction
    if entities.category is None:
        for syn in sorted(CATEGORY_SYNONYMS.keys(), key=len, reverse=True):
            if f" {syn} " in padded:
                entities.category = CATEGORY_SYNONYMS[syn]
                break

    # If a merchant like Swiggy/Uber was explicitly named without mentioning another category,
    # keep merchant as primary filter (don't accidentally collapse "Swiggy" into all Food).
    if entities.merchant is not None and entities.category is not None:
        if entities.category.lower() in {"food and dining", "transportation", "shopping", "subscriptions"}:
            cat_words = {
                "food", "dining", "transport", "transportation", "shopping",
                "subscription", "subscriptions",
            }
            if entities.subcategory is None and not any(f" {w} " in padded for w in cat_words):
                entities.category = None

    # 4. Transaction type hint
    if re.search(r"\b(refund|refunds|reversal|reversals|chargeback)\b", normalized):
        entities.transaction_type = "income"
    elif re.search(r"\b(income|earned|earning|salary|received|deposit)\b", normalized):
        entities.transaction_type = "income"
    elif re.search(r"\b(spend|spent|spending|expense|expenses|paid|cost)\b", normalized):
        entities.transaction_type = "expense"

    # 5. Amount filters ("above 500", "over 1000", "under 300", "below 200")
    above_m = re.search(r"\b(?:above|over|more than|greater than)\s+(\d+(?:\.\d{1,2})?)\b", normalized)
    if above_m:
        entities.min_amount = Decimal(above_m.group(1))
    below_m = re.search(r"\b(?:under|below|less than)\s+(\d+(?:\.\d{1,2})?)\b", normalized)
    if below_m:
        entities.max_amount = Decimal(below_m.group(1))

    # 6. Top-N limit ("top 5 spending categories", "top 3 merchants")
    top_m = re.search(r"\btop\s+(\d{1,2})\b|\b(?:first|last)\s+(\d{1,2})\s+(?:transactions?|expenses?)\b", normalized)
    if top_m:
        raw_n = top_m.group(1) or top_m.group(2)
        entities.limit = max(1, min(20, int(raw_n)))

    return entities

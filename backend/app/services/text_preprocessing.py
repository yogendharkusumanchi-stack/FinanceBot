from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

import spacy
from spacy.language import Language

PAYMENT_NOISE_TOKENS = {
    "upi",
    "imps",
    "neft",
    "rtgs",
    "pos",
    "ach",
    "ecs",
    "nach",
    "atm",
    "dr",
    "cr",
    "ref",
    "refno",
    "txn",
    "txnid",
    "utr",
    "rrn",
    "id",
    "no",
    "num",
    "in",
    "ind",
    "pvt",
    "ltd",
    "llp",
    "inc",
    "com",
    "www",
    "http",
    "https",
    "pay",
    "paid",
    "payment",
    "payments",
    "purchase",
    "to",
    "from",
    "by",
    "via",
    "at",
    "on",
    "for",
    "of",
    "the",
    "a",
    "an",
}

ABBREVIATION_MAP: dict[str, str] = {
    "rest": "restaurant",
    "restro": "restaurant",
    "med": "medical",
    "meds": "medicine",
    "pharm": "pharmacy",
    "elec": "electricity",
    "elect": "electricity",
    "sub": "subscription",
    "subs": "subscription",
    "hosp": "hospital",
    "univ": "university",
    "ins": "insurance",
    "pymt": "payment",
    "pmt": "payment",
    "chq": "cheque",
    "bk": "bank",
    "trf": "transfer",
    "txfr": "transfer",
    "sal": "salary",
    "mob": "mobile",
    "broadbnd": "broadband",
    "petr": "petrol",
    "tkt": "ticket",
    "tkts": "ticket",
    "mkt": "market",
    "dept": "department",
    "rev": "reversal",
    "rfd": "refund",
    "reimb": "reimbursement",
}

# Lightweight financial lemmatization map (avoids requiring a large trained spaCy model)
LEMMA_MAP: dict[str, str] = {
    "subscriptions": "subscription",
    "memberships": "membership",
    "medicines": "medicine",
    "tablets": "tablet",
    "groceries": "grocery",
    "vegetables": "vegetable",
    "restaurants": "restaurant",
    "cafes": "cafe",
    "snacks": "snack",
    "meals": "meal",
    "movies": "movie",
    "cinemas": "cinema",
    "tickets": "ticket",
    "flights": "flight",
    "airlines": "airline",
    "hotels": "hotel",
    "trains": "train",
    "bills": "bill",
    "charges": "charge",
    "fees": "fee",
    "recharges": "recharge",
    "payments": "payment",
    "purchases": "purchase",
    "orders": "order",
    "deliveries": "delivery",
    "refunds": "refund",
    "refunded": "refund",
    "reversals": "reversal",
    "reversed": "reversal",
    "returned": "refund",
    "chargebacks": "chargeback",
    "transfers": "transfer",
    "transferred": "transfer",
    "credited": "credit",
    "debited": "debit",
    "investments": "investment",
    "loans": "loan",
    "cabs": "cab",
    "taxis": "taxi",
    "rides": "ride",
    "courses": "course",
    "books": "book",
    "textbooks": "textbook",
    "shoes": "shoes",
    "clothes": "clothing",
    "headphones": "headphone",
    "shops": "shop",
    "stores": "store",
    "clinics": "clinic",
    "hospitals": "hospital",
    "diagnostics": "diagnostic",
}

BANK_SUFFIX_PATTERN = re.compile(
    r"@[a-z0-9._-]+|\b(?:okaxis|okhdfcbank|okicici|oksbi|ybl|ibl|axl|paytm)\b",
    flags=re.IGNORECASE,
)
PAYMENT_RAIL_PATTERN = re.compile(
    r"\b(upi|pos|imps|neft|rtgs|ach|ecs|nach|atm|card)\b",
    flags=re.IGNORECASE,
)
REFERENCE_PATTERN = re.compile(
    r"\b(?:ref|txn|utr|rrn|order|inv)?[-_:/]?\d{4,}\b|\b(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{6,}\b",
    flags=re.IGNORECASE,
)
LONG_NUMERIC_ID_PATTERN = re.compile(r"\b\d{3,}\b")
ALPHANUMERIC_CODE_PATTERN = re.compile(r"\b(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{6,}\b")
DOMAIN_SUFFIX_PATTERN = re.compile(r"\.(?:com|in|co\.in|net|org|io)\b", flags=re.IGNORECASE)
PUNCTUATION_PATTERN = re.compile(r"[^a-z0-9\s]")
WHITESPACE_PATTERN = re.compile(r"\s+")
STOPWORD_ONLY_TOKENS = {"to", "from", "by", "via", "at", "on", "for", "of", "the", "a", "an", "in"}

REFUND_REVERSAL_PATTERN = re.compile(
    r"\b(refund|refunded|reversal|reversed|chargeback|credit\s+note|failed\s+txn\s+rev|auto\s+rev|reimbursement|order\s+cancel(?:led|ed)?)\b",
    flags=re.IGNORECASE,
)
INCOMING_TRANSFER_PATTERN = re.compile(
    r"\b((?:neft|imps|rtgs|upi)[\s/-]*cr|transferred\s+from|received\s+from|inward\s+remittance|incoming\s+transfer|fund\s+transfer\s+from|p2p\s+receive|deposit\s+from)\b",
    flags=re.IGNORECASE,
)
GENERIC_TRANSFER_PATTERN = re.compile(
    r"\b(self\s+transfer|own\s+account\s+transfer|internal\s+transfer|wallet\s+load|neft\s+transfer|imps\s+transfer)\b",
    flags=re.IGNORECASE,
)


@dataclass
class PreprocessedTransaction:
    raw_text: str
    normalized_text: str
    tokens: list[str] = field(default_factory=list)
    lemmas: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    payment_rail: str | None = None
    references: list[str] = field(default_factory=list)
    upi_handle: str | None = None
    is_refund_or_reversal: bool = False
    is_incoming_transfer: bool = False
    is_generic_transfer: bool = False
    detected_merchant: str | None = None


@lru_cache(maxsize=1)
def get_spacy_nlp() -> Language:
    """Return a lightweight spaCy English tokenizer pipeline (no large model download)."""
    return spacy.blank("en")


def _lemmatize_token(token: str) -> str:
    expanded = ABBREVIATION_MAP.get(token, token)
    return LEMMA_MAP.get(expanded, expanded)


def analyze_transaction_text(
    description: str,
    merchant: str | None = None,
) -> PreprocessedTransaction:
    """Inspect and normalize raw transaction text without destroying useful signals.

    Preserves payment rail, UPI handle, transaction references, and refund/transfer
    flags before producing normalized lowercase tokens and lemmas.
    """
    raw_text = " ".join(part.strip() for part in [merchant or "", description or ""] if part and part.strip())
    if not raw_text:
        return PreprocessedTransaction(raw_text="", normalized_text="")

    # 1. Detect metadata BEFORE stripping prefixes/identifiers
    rail_match = PAYMENT_RAIL_PATTERN.search(raw_text)
    payment_rail = rail_match.group(1).upper() if rail_match else None

    handle_match = re.search(r"[a-z0-9._-]+@[a-z0-9._-]+", raw_text, flags=re.IGNORECASE)
    upi_handle = handle_match.group(0).lower() if handle_match else None

    references = list(dict.fromkeys(m.group(0) for m in REFERENCE_PATTERN.finditer(raw_text)))

    is_refund = bool(REFUND_REVERSAL_PATTERN.search(raw_text))
    is_incoming_transfer = bool(INCOMING_TRANSFER_PATTERN.search(raw_text))
    is_generic_transfer = bool(GENERIC_TRANSFER_PATTERN.search(raw_text)) and not is_incoming_transfer

    # 2. Clean text while preserving brand/merchant tokens (e.g. "1mg", "NETFLIX.COM")
    cleaned = raw_text.lower()
    cleaned = BANK_SUFFIX_PATTERN.sub(" ", cleaned)
    cleaned = DOMAIN_SUFFIX_PATTERN.sub(" ", cleaned)
    cleaned = PUNCTUATION_PATTERN.sub(" ", cleaned)
    cleaned = LONG_NUMERIC_ID_PATTERN.sub(" ", cleaned)
    cleaned = ALPHANUMERIC_CODE_PATTERN.sub(" ", cleaned)
    cleaned = WHITESPACE_PATTERN.sub(" ", cleaned).strip()

    # Keep short brand codes like "1mg" or "3m" even though they mix letters/digits
    if re.search(r"\b1mg\b", raw_text, flags=re.IGNORECASE) and "1mg" not in cleaned.split():
        cleaned = f"{cleaned} 1mg".strip()

    nlp = get_spacy_nlp()
    doc = nlp.make_doc(cleaned)
    tokens: list[str] = []
    lemmas: list[str] = []
    for tok in doc:
        word = tok.text.strip()
        if not word:
            continue
        if word.isdigit() and len(word) >= 2:
            continue
        if word in PAYMENT_NOISE_TOKENS:
            continue
        expanded = ABBREVIATION_MAP.get(word, word)
        tokens.append(word)
        lemmas.append(_lemmatize_token(expanded))

    # Preserve order-insensitive unique keywords for rule/evidence inspection
    keywords: list[str] = []
    seen: set[str] = set()
    for word in tokens:
        if word in STOPWORD_ONLY_TOKENS or len(word) < 2:
            continue
        if word not in seen:
            seen.add(word)
            keywords.append(word)

    normalized_text = " ".join(tokens)
    detected_merchant = normalize_merchant_name(merchant, description)

    return PreprocessedTransaction(
        raw_text=raw_text,
        normalized_text=normalized_text,
        tokens=tokens,
        lemmas=lemmas,
        keywords=keywords,
        payment_rail=payment_rail,
        references=references[:5],
        upi_handle=upi_handle,
        is_refund_or_reversal=is_refund,
        is_incoming_transfer=is_incoming_transfer,
        is_generic_transfer=is_generic_transfer,
        detected_merchant=detected_merchant,
    )


def preprocess_text(text: str) -> str:
    """Normalize raw bank/UPI transaction descriptions into clean lowercase tokens.

    Example:
        "UPI-SWIGGY-ORDER-49283" -> "swiggy order"
    """
    if not text:
        return ""

    cleaned = text.strip().lower()
    cleaned = BANK_SUFFIX_PATTERN.sub(" ", cleaned)
    cleaned = DOMAIN_SUFFIX_PATTERN.sub(" ", cleaned)
    cleaned = PUNCTUATION_PATTERN.sub(" ", cleaned)
    cleaned = LONG_NUMERIC_ID_PATTERN.sub(" ", cleaned)
    cleaned = ALPHANUMERIC_CODE_PATTERN.sub(" ", cleaned)
    cleaned = WHITESPACE_PATTERN.sub(" ", cleaned).strip()

    if re.search(r"\b1mg\b", text, flags=re.IGNORECASE) and "1mg" not in cleaned.split():
        cleaned = f"{cleaned} 1mg".strip()

    if not cleaned:
        return ""

    # Keep "payment"/"payments"/"purchase" excluded only if they're noise tokens
    noise_without_order = PAYMENT_NOISE_TOKENS - {"payment", "payments", "purchase"}
    nlp = get_spacy_nlp()
    doc = nlp.make_doc(cleaned)
    tokens: list[str] = []
    for token in doc:
        tok = token.text.strip()
        if not tok:
            continue
        if tok.isdigit() and len(tok) >= 2:
            continue
        if tok in noise_without_order:
            continue
        if len(tok) == 1 and not tok.isalnum():
            continue
        tokens.append(tok)

    return " ".join(tokens)


def tokenize_text(text: str) -> list[str]:
    """Return normalized tokens produced via spaCy."""
    normalized = preprocess_text(text)
    if not normalized:
        return []
    nlp = get_spacy_nlp()
    return [tok.text for tok in nlp.make_doc(normalized) if tok.text.strip()]


def extract_keywords(text: str, max_keywords: int = 8) -> list[str]:
    """Extract ordered unique keywords from a transaction description."""
    tokens = tokenize_text(text)
    seen: set[str] = set()
    keywords: list[str] = []
    for tok in tokens:
        if tok in STOPWORD_ONLY_TOKENS or len(tok) < 2:
            continue
        if tok not in seen:
            seen.add(tok)
            keywords.append(tok)
        if len(keywords) >= max_keywords:
            break
    return keywords


def normalize_merchant_name(merchant: str | None, description: str) -> str | None:
    """Clean an explicit merchant field or infer a short merchant label from description."""
    if merchant and merchant.strip():
        cleaned_explicit = preprocess_text(merchant)
        if cleaned_explicit:
            return " ".join(cleaned_explicit.split()[:4]).title()
        return merchant.strip()[:80]

    cleaned = preprocess_text(description)
    if not cleaned:
        return None
    words = [
        w
        for w in cleaned.split()
        if w not in {"order", "payment", "payments", "purchase", "subscription", "bill", "trip"}
    ]
    chosen = words[:3] if words else cleaned.split()[:3]
    return " ".join(chosen).title() if chosen else None

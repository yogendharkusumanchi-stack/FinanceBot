from __future__ import annotations

from dataclasses import dataclass

from spacy.matcher import PhraseMatcher
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.constants import (
    DEFAULT_MERCHANT_RULES,
    MERCHANT_ALIASES,
    MERCHANT_KEYWORD_COMBOS,
    MERCHANT_SUBCATEGORY_MAP,
    RULE_PRIORITY,
)
from app.models.feedback import MerchantRule
from app.services.text_preprocessing import get_spacy_nlp, preprocess_text


@dataclass
class MerchantMatch:
    keyword: str
    category: str
    subcategory: str | None
    transaction_type: str
    merchant_name: str | None
    source: str  # "user_rule" | "merchant_rule" | "merchant_alias" | "keyword_combination"
    confidence: float
    priority: int
    evidence: str


# Extra contextual description patterns (matched after merchant/alias/combo rules)
CONTEXTUAL_PHRASE_RULES: list[dict[str, str]] = [
    {"keyword": "electricity bill", "category": "Bills and Utilities", "subcategory": "Electricity", "transaction_type": "expense"},
    {"keyword": "power bill", "category": "Bills and Utilities", "subcategory": "Electricity", "transaction_type": "expense"},
    {"keyword": "water bill", "category": "Bills and Utilities", "subcategory": "Water & Gas", "transaction_type": "expense"},
    {"keyword": "broadband bill", "category": "Bills and Utilities", "subcategory": "Internet & Broadband", "transaction_type": "expense"},
    {"keyword": "internet bill", "category": "Bills and Utilities", "subcategory": "Internet & Broadband", "transaction_type": "expense"},
    {"keyword": "gas cylinder", "category": "Bills and Utilities", "subcategory": "Water & Gas", "transaction_type": "expense"},
    {"keyword": "mobile recharge", "category": "Bills and Utilities", "subcategory": "Mobile & Telecom", "transaction_type": "expense"},
    {"keyword": "phone bill", "category": "Bills and Utilities", "subcategory": "Mobile & Telecom", "transaction_type": "expense"},
    {"keyword": "house rent", "category": "Rent", "subcategory": "House Rent", "transaction_type": "expense"},
    {"keyword": "apartment rent", "category": "Rent", "subcategory": "House Rent", "transaction_type": "expense"},
    {"keyword": "flat rent", "category": "Rent", "subcategory": "House Rent", "transaction_type": "expense"},
    {"keyword": "monthly rent", "category": "Rent", "subcategory": "House Rent", "transaction_type": "expense"},
    {"keyword": "rent payment", "category": "Rent", "subcategory": "House Rent", "transaction_type": "expense"},
    {"keyword": "pg rent", "category": "Rent", "subcategory": "House Rent", "transaction_type": "expense"},
    {"keyword": "society maintenance", "category": "Rent", "subcategory": "Society Maintenance", "transaction_type": "expense"},
    {"keyword": "tuition fee", "category": "Education", "subcategory": "Tuition & Fees", "transaction_type": "expense"},
    {"keyword": "college fee", "category": "Education", "subcategory": "Tuition & Fees", "transaction_type": "expense"},
    {"keyword": "school fee", "category": "Education", "subcategory": "Tuition & Fees", "transaction_type": "expense"},
    {"keyword": "online course", "category": "Education", "subcategory": "Online Learning", "transaction_type": "expense"},
    {"keyword": "doctor consultation", "category": "Healthcare", "subcategory": "Doctor Consultation", "transaction_type": "expense"},
    {"keyword": "hospital bill", "category": "Healthcare", "subcategory": "Hospital & Clinic", "transaction_type": "expense"},
    {"keyword": "medical store", "category": "Healthcare", "subcategory": "Pharmacy", "transaction_type": "expense"},
    {"keyword": "flight ticket", "category": "Travel", "subcategory": "Flights", "transaction_type": "expense"},
    {"keyword": "train ticket", "category": "Travel", "subcategory": "Trains & Buses", "transaction_type": "expense"},
    {"keyword": "hotel booking", "category": "Travel", "subcategory": "Hotels & Stays", "transaction_type": "expense"},
    {"keyword": "movie ticket", "category": "Entertainment", "subcategory": "Movies & Cinema", "transaction_type": "expense"},
    {"keyword": "cinema ticket", "category": "Entertainment", "subcategory": "Movies & Cinema", "transaction_type": "expense"},
    {"keyword": "petrol pump", "category": "Transportation", "subcategory": "Fuel", "transaction_type": "expense"},
    {"keyword": "bank charge", "category": "Financial", "subcategory": "Bank Charges", "transaction_type": "expense"},
    {"keyword": "maintenance charge", "category": "Financial", "subcategory": "Bank Charges", "transaction_type": "expense"},
    {"keyword": "loan emi", "category": "Financial", "subcategory": "Loan & EMI", "transaction_type": "expense"},
    {"keyword": "mutual fund sip", "category": "Financial", "subcategory": "Investments", "transaction_type": "expense"},
    {"keyword": "salary credited", "category": "Salary", "subcategory": "Monthly Salary", "transaction_type": "income"},
    {"keyword": "salary credit", "category": "Salary", "subcategory": "Monthly Salary", "transaction_type": "income"},
    {"keyword": "monthly salary", "category": "Salary", "subcategory": "Monthly Salary", "transaction_type": "income"},
    {"keyword": "freelance payment", "category": "Freelance Income", "subcategory": "Client Invoice", "transaction_type": "income"},
    {"keyword": "consulting fee", "category": "Freelance Income", "subcategory": "Consulting", "transaction_type": "income"},
    {"keyword": "client invoice", "category": "Freelance Income", "subcategory": "Client Invoice", "transaction_type": "income"},
    {"keyword": "bank interest", "category": "Other Income", "subcategory": "Interest", "transaction_type": "income"},
    {"keyword": "dividend payout", "category": "Other Income", "subcategory": "Dividend", "transaction_type": "income"},
]


def seed_default_merchant_rules(db: Session) -> int:
    """Idempotently seed global default merchant rules and backfill missing subcategories.

    Never deletes or duplicates existing merchant rules.
    """
    existing_rows = db.scalars(
        select(MerchantRule).where(MerchantRule.owner_id.is_(None))
    ).all()
    existing_by_kw = {row.keyword.strip().lower(): row for row in existing_rows}

    added = 0
    updated = 0
    for rule in DEFAULT_MERCHANT_RULES:
        kw = str(rule["keyword"]).strip().lower()
        subcat = str(rule["subcategory"]) if rule.get("subcategory") else None
        if kw not in existing_by_kw:
            new_rule = MerchantRule(
                owner_id=None,
                keyword=kw,
                category=str(rule["category"]),
                subcategory=subcat,
                transaction_type=str(rule["transaction_type"]),
                priority=RULE_PRIORITY["exact_merchant"],
            )
            db.add(new_rule)
            existing_by_kw[kw] = new_rule
            added += 1
        else:
            row = existing_by_kw[kw]
            if not row.subcategory and subcat:
                row.subcategory = subcat
                updated += 1

    if added > 0 or updated > 0:
        db.commit()
    return added


def _match_with_spacy(
    text: str,
    rules: list[dict[str, object]],
    transaction_type: str,
    source: str,
    confidence: float,
    priority: int,
) -> MerchantMatch | None:
    if not text or not rules:
        return None

    nlp = get_spacy_nlp()
    matcher = PhraseMatcher(nlp.vocab, attr="LOWER")
    rule_lookup: dict[str, dict[str, object]] = {}

    for rule in rules:
        rule_type = str(rule.get("transaction_type") or "")
        if rule_type and rule_type != transaction_type:
            continue
        raw_kw = str(rule["keyword"])
        kw = preprocess_text(raw_kw) or raw_kw.strip().lower()
        if not kw:
            continue
        if kw not in rule_lookup:
            rule_lookup[kw] = rule
            matcher.add(kw, [nlp.make_doc(kw)])

    if not rule_lookup:
        return None

    doc = nlp.make_doc(text)
    matches = matcher(doc)
    if not matches:
        return None

    # Prefer highest rule priority, then longest token span (e.g., "amazon prime" over "amazon")
    def _rank(m):
        key = nlp.vocab.strings[m[0]]
        r = rule_lookup[key]
        r_prio = int(r.get("priority", priority))
        return (r_prio, m[2] - m[1], len(key))

    best_match = max(matches, key=_rank)
    matched_key = nlp.vocab.strings[best_match[0]]
    matched_rule = rule_lookup[matched_key]
    kw_label = str(matched_rule["keyword"])
    subcat = (
        str(matched_rule["subcategory"])
        if matched_rule.get("subcategory")
        else MERCHANT_SUBCATEGORY_MAP.get(kw_label.lower())
    )
    merchant_display = kw_label.title()
    return MerchantMatch(
        keyword=kw_label,
        category=str(matched_rule["category"]),
        subcategory=subcat,
        transaction_type=str(matched_rule.get("transaction_type") or transaction_type),
        merchant_name=merchant_display,
        source=source,
        confidence=confidence,
        priority=int(matched_rule.get("priority", priority)),
        evidence=f"Matched {source.replace('_', ' ')} '{kw_label}'",
    )


def match_keyword_combination(
    tokens: list[str],
    transaction_type: str,
) -> MerchantMatch | None:
    """Match multi-token merchant + modifier combinations (e.g., amazon + prime)."""
    token_set = set(tokens)
    best: dict[str, object] | None = None
    best_len = 0
    for combo in MERCHANT_KEYWORD_COMBOS:
        if combo["transaction_type"] != transaction_type:
            continue
        required = list(combo["tokens"])  # type: ignore[arg-type]
        if all(tok in token_set for tok in required) and len(required) > best_len:
            best = combo
            best_len = len(required)
    if best is None:
        return None
    joined = " + ".join(str(t) for t in best["tokens"])  # type: ignore[attr-defined]
    return MerchantMatch(
        keyword=joined,
        category=str(best["category"]),
        subcategory=str(best["subcategory"]),
        transaction_type=str(best["transaction_type"]),
        merchant_name=str(best["merchant"]),
        source="keyword_combination",
        confidence=0.92,
        priority=RULE_PRIORITY["keyword_combination"],
        evidence=f"Matched merchant keyword combination ({joined})",
    )


def match_merchant_alias(
    normalized_text: str,
    transaction_type: str,
) -> MerchantMatch | None:
    """Match known merchant abbreviations/aliases with token boundaries."""
    alias_rules = [
        {
            "keyword": a["alias"],
            "canonical": a["canonical"],
            "category": a["category"],
            "subcategory": a["subcategory"],
            "transaction_type": a["transaction_type"],
            "priority": RULE_PRIORITY["merchant_alias"],
        }
        for a in MERCHANT_ALIASES
    ]
    match = _match_with_spacy(
        normalized_text,
        alias_rules,
        transaction_type,
        source="merchant_alias",
        confidence=0.90,
        priority=RULE_PRIORITY["merchant_alias"],
    )
    if match is None:
        return None
    # Replace displayed merchant name with canonical merchant
    for a in MERCHANT_ALIASES:
        if a["alias"].lower() == match.keyword.lower():
            match.merchant_name = a["canonical"].title()
            match.evidence = f"Matched merchant alias '{match.keyword}' → '{a['canonical']}'"
            break
    return match


def match_merchant_or_rule(
    description: str,
    merchant: str | None,
    transaction_type: str,
    db: Session | None = None,
    owner_id: int | None = None,
) -> MerchantMatch | None:
    """Deterministic merchant matcher respecting strict priority order."""
    combined_raw = " ".join(part for part in [merchant or "", description] if part).strip()
    normalized = preprocess_text(combined_raw)
    if not normalized:
        return None

    user_rules: list[dict[str, object]] = []
    global_rules: list[dict[str, object]] = []

    if db is not None:
        query = select(MerchantRule)
        if owner_id is not None:
            query = query.where(
                or_(MerchantRule.owner_id == owner_id, MerchantRule.owner_id.is_(None))
            )
        else:
            query = query.where(MerchantRule.owner_id.is_(None))
        db_rules = db.scalars(query).all()
        for r in db_rules:
            item: dict[str, object] = {
                "keyword": r.keyword,
                "category": r.category,
                "subcategory": r.subcategory or MERCHANT_SUBCATEGORY_MAP.get(r.keyword.lower()),
                "transaction_type": r.transaction_type,
                "priority": r.priority or (
                    RULE_PRIORITY["user_rule"] if r.owner_id is not None else RULE_PRIORITY["exact_merchant"]
                ),
            }
            if r.owner_id is not None:
                user_rules.append(item)
            else:
                global_rules.append(item)
    else:
        global_rules = list(DEFAULT_MERCHANT_RULES)

    if not global_rules:
        global_rules = list(DEFAULT_MERCHANT_RULES)

    # 1. User-defined custom rules (highest priority)
    if user_rules:
        match = _match_with_spacy(
            normalized,
            user_rules,
            transaction_type,
            source="user_rule",
            confidence=0.98,
            priority=RULE_PRIORITY["user_rule"],
        )
        if match:
            return match

    # 2. Merchant-specific keyword combinations (e.g., amazon + prime before bare amazon)
    combo_match = match_keyword_combination(normalized.split(), transaction_type)
    if combo_match:
        return combo_match

    # 3. Exact global merchant rules (token-boundary matched via spaCy PhraseMatcher)
    exact_match = _match_with_spacy(
        normalized,
        global_rules,
        transaction_type,
        source="merchant_rule",
        confidence=0.95,
        priority=RULE_PRIORITY["exact_merchant"],
    )
    if exact_match:
        return exact_match

    # 4. Merchant aliases (e.g., swgy -> swiggy, amzn -> amazon)
    alias_match = match_merchant_alias(normalized, transaction_type)
    if alias_match:
        return alias_match

    # 5. Contextual description patterns
    pattern_match = _match_with_spacy(
        normalized,
        CONTEXTUAL_PHRASE_RULES,
        transaction_type,
        source="description_pattern",
        confidence=0.86,
        priority=RULE_PRIORITY["description_pattern"],
    )
    return pattern_match

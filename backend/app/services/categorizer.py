from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import GENERAL_KEYWORD_RULES, NEEDS_REVIEW_CATEGORY
from app.services.merchant_matcher import match_merchant_or_rule
from app.services.ml_classifier import ml_classifier
from app.services.text_preprocessing import analyze_transaction_text


@dataclass
class CategorizationResult:
    normalized_text: str
    detected_merchant: str | None
    category: str
    confidence: float
    source: str  # "user_rule" | "merchant_rule" | "merchant_alias" | "keyword_combination" | "description_pattern" | "keyword_rule" | "refund_reversal_pattern" | "transfer_pattern" | "ml_model" | "needs_review" | "manual"
    needs_review: bool
    note: str
    subcategory: str | None = None
    review_status: str = "auto_approved"  # "auto_approved" | "needs_review" | "manually_corrected"
    evidence: str = ""
    payment_rail: str | None = None
    is_refund: bool = False
    is_transfer: bool = False

    @property
    def method(self) -> str:
        return self.source


def _match_general_keywords(lemmas: list[str], normalized_text: str) -> tuple[str | None, str | None, str, bool]:
    """Match general keywords with strict token boundaries and conflict detection.

    Returns:
        (category, subcategory, evidence, has_conflict)
    """
    token_set = set(lemmas) | set(normalized_text.split())
    scores: dict[str, tuple[int, str, list[str]]] = {}

    for category, kw_list in GENERAL_KEYWORD_RULES.items():
        matched_kws: list[str] = []
        chosen_subcat: str | None = None
        for kw, subcat in kw_list:
            if " " in kw:
                if f" {kw} " in f" {normalized_text} ":
                    matched_kws.append(kw)
                    chosen_subcat = chosen_subcat or subcat
            elif kw in token_set:
                matched_kws.append(kw)
                chosen_subcat = chosen_subcat or subcat
        if matched_kws:
            scores[category] = (len(matched_kws), chosen_subcat or "General", matched_kws)

    if not scores:
        return None, None, "", False

    ranked = sorted(scores.items(), key=lambda item: item[1][0], reverse=True)
    top_cat, (top_count, top_subcat, top_kws) = ranked[0]

    # Conflict resolution: if two distinct categories tie with equal score, flag for review!
    if len(ranked) > 1 and ranked[1][1][0] == top_count:
        other_cat, (_, _, other_kws) = ranked[1]
        evidence = (
            f"Conflicting keyword signals: {top_cat} ({', '.join(top_kws)}) "
            f"vs {other_cat} ({', '.join(other_kws)})"
        )
        return NEEDS_REVIEW_CATEGORY, "Conflicting Signals", evidence, True

    evidence = f"Matched general keyword(s) '{', '.join(top_kws)}'"
    return top_cat, top_subcat, evidence, False


def categorize_transaction(
    description: str,
    merchant: str | None = None,
    transaction_type: str = "expense",
    db: Session | None = None,
    owner_id: int | None = None,
    threshold: float | None = None,
) -> CategorizationResult:
    """Deterministic hybrid categorization pipeline.

    Strict Priority Order:
    1. User-defined custom merchant rules (DB, owner-scoped).
    2. Refund / reversal / incoming-transfer detection (prevents misclassifying
       refunds mentioning a merchant as normal expenses!).
    3. Merchant-specific keyword combinations (e.g., Amazon Prime vs Amazon).
    4. Exact global merchant rules (spaCy PhraseMatcher with token boundaries).
    5. Merchant aliases (e.g., swgy -> swiggy, amzn -> amazon).
    6. Transaction description patterns (e.g., electricity bill, loan emi).
    7. General keyword rules with conflict detection.
    8. Optional TF-IDF + LogisticRegression classifier (never overrides exact rules).
    9. Unknown / Needs Review fallback.

    Note: Rule confidence values are explicitly rule-derived priority indicators,
    not fabricated ML probabilities.
    """
    conf_threshold = (
        settings.categorization_confidence_threshold if threshold is None else threshold
    )
    analysis = analyze_transaction_text(description=description, merchant=merchant)
    normalized = analysis.normalized_text
    detected_merchant = analysis.detected_merchant
    rail_note = f" (rail: {analysis.payment_rail})" if analysis.payment_rail else ""

    # Guard empty / non-informative descriptions early
    if not normalized and not analysis.is_refund_or_reversal and not analysis.is_incoming_transfer:
        return CategorizationResult(
            normalized_text=normalized,
            detected_merchant=detected_merchant,
            category=NEEDS_REVIEW_CATEGORY,
            subcategory="Uncategorized",
            confidence=0.0,
            source="needs_review",
            needs_review=True,
            review_status="needs_review",
            evidence="Insufficient text after normalization.",
            note="Description did not contain recognizable merchant or category keywords.",
            payment_rail=analysis.payment_rail,
        )

    # 1. Refund / Reversal detection (takes precedence over merchant expense rules!)
    if analysis.is_refund_or_reversal:
        subcat = "Payment Reversal" if "revers" in analysis.raw_text.lower() else (
            "Chargeback" if "chargeback" in analysis.raw_text.lower() else (
                "Reimbursement" if "reimburs" in analysis.raw_text.lower() else "Merchant Refund"
            )
        )
        # If the user recorded a refund as an expense, flag direction mismatch for review!
        if transaction_type == "expense":
            return CategorizationResult(
                normalized_text=normalized,
                detected_merchant=detected_merchant,
                category=NEEDS_REVIEW_CATEGORY,
                subcategory="Direction Mismatch",
                confidence=0.45,
                source="refund_reversal_pattern",
                needs_review=True,
                review_status="needs_review",
                evidence=f"Refund/reversal keyword detected on an expense entry{rail_note}. Verify income vs expense.",
                note=(
                    f"Detected {subcat.lower()} language on a transaction marked as 'expense'. "
                    "Please confirm whether this should be recorded as income."
                ),
                payment_rail=analysis.payment_rail,
                is_refund=True,
            )
        return CategorizationResult(
            normalized_text=normalized,
            detected_merchant=detected_merchant,
            category="Refund / Reversal",
            subcategory=subcat,
            confidence=0.92,
            source="refund_reversal_pattern",
            needs_review=False,
            review_status="auto_approved",
            evidence=f"Detected {subcat.lower()} pattern{rail_note}.",
            note=f"Classified as Refund / Reversal ({subcat}) — explicit rule confidence.",
            payment_rail=analysis.payment_rail,
            is_refund=True,
        )

    # 2. Check user custom rules FIRST (always override default merchant/transfer rules)
    # 3-6. Then merchant combinations -> exact merchant rules -> aliases -> description patterns
    rule_match = match_merchant_or_rule(
        description=description,
        merchant=merchant,
        transaction_type=transaction_type,
        db=db,
        owner_id=owner_id,
    )
    if rule_match is not None:
        return CategorizationResult(
            normalized_text=normalized,
            detected_merchant=rule_match.merchant_name or detected_merchant,
            category=rule_match.category,
            subcategory=rule_match.subcategory,
            confidence=rule_match.confidence,
            source=rule_match.source,
            needs_review=False,
            review_status="auto_approved",
            evidence=f"{rule_match.evidence}{rail_note}.",
            note=f"{rule_match.evidence}{rail_note}. Rule-derived confidence indicator.",
            payment_rail=analysis.payment_rail,
        )

    # Incoming / generic transfer detection (never silently assume salary or expense)
    if analysis.is_incoming_transfer and transaction_type == "income":
        return CategorizationResult(
            normalized_text=normalized,
            detected_merchant=detected_merchant,
            category="Other Income",
            subcategory="Incoming Transfer",
            confidence=0.60,
            source="transfer_pattern",
            needs_review=True,
            review_status="needs_review",
            evidence=f"Incoming transfer pattern detected{rail_note}. Confirm whether income or reimbursement.",
            note="Incoming transfer detected. Marked for manual review to confirm source.",
            payment_rail=analysis.payment_rail,
            is_transfer=True,
        )
    if analysis.is_generic_transfer:
        return CategorizationResult(
            normalized_text=normalized,
            detected_merchant=detected_merchant,
            category=NEEDS_REVIEW_CATEGORY,
            subcategory="Uncategorized",
            confidence=0.40,
            source="transfer_pattern",
            needs_review=True,
            review_status="needs_review",
            evidence=f"Generic bank/account transfer detected{rail_note}.",
            note="Account transfer detected without clear merchant purpose. Marked for manual review.",
            payment_rail=analysis.payment_rail,
            is_transfer=True,
        )

    # 7. General keyword rules with conflict resolution (expense descriptions only)
    if transaction_type == "expense":
        kw_cat, kw_subcat, kw_evidence, has_conflict = _match_general_keywords(
            analysis.lemmas, normalized
        )
        if has_conflict:
            return CategorizationResult(
                normalized_text=normalized,
                detected_merchant=detected_merchant,
                category=NEEDS_REVIEW_CATEGORY,
                subcategory="Conflicting Signals",
                confidence=0.35,
                source="needs_review",
                needs_review=True,
                review_status="needs_review",
                evidence=f"{kw_evidence}{rail_note}.",
                note=f"{kw_evidence}. Flagged for manual review instead of guessing.",
                payment_rail=analysis.payment_rail,
            )
        if kw_cat is not None:
            return CategorizationResult(
                normalized_text=normalized,
                detected_merchant=detected_merchant,
                category=kw_cat,
                subcategory=kw_subcat,
                confidence=0.78,
                source="keyword_rule",
                needs_review=False,
                review_status="auto_approved",
                evidence=f"{kw_evidence}{rail_note}.",
                note=f"{kw_evidence}. Rule-derived confidence indicator.",
                payment_rail=analysis.payment_rail,
            )

    # 8. Optional ML prediction (never overrides deterministic rules; clearly documented as synthetic baseline)
    ml_pred = ml_classifier.predict(normalized, transaction_type=transaction_type)
    if ml_pred is not None:
        if ml_pred.confidence >= conf_threshold:
            return CategorizationResult(
                normalized_text=normalized,
                detected_merchant=detected_merchant,
                category=ml_pred.category,
                subcategory=None,
                confidence=ml_pred.confidence,
                source="ml_model",
                needs_review=False,
                review_status="auto_approved",
                evidence=(
                    f"Optional TF-IDF + Logistic Regression model score ({ml_pred.confidence:.0%}) "
                    "from baseline synthetic dataset."
                ),
                note=(
                    "Predicted by optional TF-IDF + Logistic Regression baseline model. "
                    "Probability score is not guaranteed real-world accuracy."
                ),
                payment_rail=analysis.payment_rail,
            )
        return CategorizationResult(
            normalized_text=normalized,
            detected_merchant=detected_merchant,
            category=NEEDS_REVIEW_CATEGORY,
            subcategory="Low Confidence",
            confidence=ml_pred.confidence,
            source="needs_review",
            needs_review=True,
            review_status="needs_review",
            evidence=(
                f"Model score {ml_pred.confidence:.0%} below threshold {conf_threshold:.0%} "
                f"(top guess: {ml_pred.category})."
            ),
            note=(
                f"Low confidence ({ml_pred.confidence:.0%} < {conf_threshold:.0%}). "
                f"Top guess was '{ml_pred.category}'. Marked for manual review."
            ),
            payment_rail=analysis.payment_rail,
        )

    # 9. Safe manual review fallback
    return CategorizationResult(
        normalized_text=normalized,
        detected_merchant=detected_merchant,
        category=NEEDS_REVIEW_CATEGORY,
        subcategory="Uncategorized",
        confidence=0.0,
        source="needs_review",
        needs_review=True,
        review_status="needs_review",
        evidence="No deterministic rule matched and no ML artifact loaded.",
        note="No matching rule found. Marked for manual review.",
        payment_rail=analysis.payment_rail,
    )

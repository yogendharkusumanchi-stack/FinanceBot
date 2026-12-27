from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.services.assistant.context_store import ConversationContext, conversation_context_store
from app.services.assistant.date_parser import (
    PeriodRange,
    current_date_for_tz,
    extract_comparison_periods,
    extract_period,
)
from app.services.assistant.entity_extractor import ExtractedEntities, extract_entities
from app.services.assistant.query_intent_detector import detect_intent
from app.services.assistant.query_preprocessor import preprocess_query


@dataclass
class ParsedFinancialQuery:
    question: str
    normalized: str
    intent: str
    entities: ExtractedEntities
    period: PeriodRange
    comparison: tuple[PeriodRange, PeriodRange] | None
    timezone_name: str
    follow_up_used: bool = False
    needs_clarification: bool = False
    clarification_message: str | None = None


def parse_financial_query(
    question: str,
    owner_id: int,
    db: Session | None = None,
    tz_name: str | None = None,
    reference_date: date | None = None,
    session_id: str | None = None,
    reset_context: bool = False,
) -> ParsedFinancialQuery:
    """Parse natural-language input into a validated, structured financial query."""
    tz = tz_name or "Asia/Kolkata"
    today = reference_date or current_date_for_tz(tz)

    if session_id and reset_context:
        conversation_context_store.clear(owner_id, session_id)

    prior = conversation_context_store.get(owner_id, session_id) if session_id else None

    norm = preprocess_query(question)
    entities = extract_entities(norm.normalized, db=db, owner_id=owner_id)
    comparison = extract_comparison_periods(norm.normalized, today)
    period = extract_period(norm.normalized, today)
    intent = detect_intent(norm.normalized, entities, comparison)

    follow_up_used = False
    needs_clarification = False
    clarification_msg: str | None = None

    # Resolve pure follow-up queries like "What about last month?" or "And food?"
    if intent == "follow_up":
        if prior is None:
            needs_clarification = True
            clarification_msg = (
                "I do not have a previous question to follow up on. "
                "Please specify what you would like to check (for example, "
                "\"How much did I spend on food last month?\")."
            )
            intent = "unknown"
        else:
            follow_up_used = True
            if entities.merchant is not None:
                intent = "merchant_spending"
            elif entities.subcategory is not None:
                intent = "subcategory_spending"
            elif entities.category is not None:
                intent = "category_spending"
            elif period.is_explicit:
                # Inherit previous subject & intent when only period changed
                intent = prior.intent or "total_expenses"
                entities.category = entities.category or prior.category
                entities.subcategory = entities.subcategory or prior.subcategory
                entities.merchant = entities.merchant or prior.merchant
                entities.transaction_type = entities.transaction_type or prior.transaction_type
            else:
                needs_clarification = True
                clarification_msg = (
                    "Could you clarify whether you want to change the category, merchant, or time period?"
                )
                intent = "unknown"

    # Follow-up period inheritance (e.g. Q1: "spent this month?", Q2: "How much on food?")
    if (
        not follow_up_used
        and prior is not None
        and not period.is_explicit
        and prior.period is not None
        and prior.period.is_explicit
        and intent in {"category_spending", "subcategory_spending", "merchant_spending", "refund_summary", "total_income"}
        and len(norm.tokens) <= 7
    ):
        period = prior.period
        follow_up_used = True

    return ParsedFinancialQuery(
        question=question,
        normalized=norm.normalized,
        intent=intent,
        entities=entities,
        period=period,
        comparison=comparison,
        timezone_name=tz,
        follow_up_used=follow_up_used,
        needs_clarification=needs_clarification,
        clarification_message=clarification_msg,
    )


def save_conversation_context(
    owner_id: int,
    session_id: str | None,
    parsed: ParsedFinancialQuery,
) -> None:
    if not session_id or parsed.intent == "unknown":
        return
    conversation_context_store.set(
        owner_id,
        session_id,
        ConversationContext(
            intent=parsed.intent,
            category=parsed.entities.category,
            subcategory=parsed.entities.subcategory,
            merchant=parsed.entities.merchant,
            period=parsed.period,
            transaction_type=parsed.entities.transaction_type,
        ),
    )

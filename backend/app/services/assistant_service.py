"""Backward-compatible façade over the modular Phase 5 NLP Financial Assistant."""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.schemas.assistant import AssistantQueryResponse
from app.services.assistant.context_store import conversation_context_store
from app.services.assistant.date_parser import (
    PeriodRange,
    current_date_for_tz,
    extract_comparison_periods,
    extract_named_months,
    extract_period,
)
from app.services.assistant.entity_extractor import extract_entities
from app.services.assistant.financial_query_parser import (
    parse_financial_query,
    save_conversation_context,
)
from app.services.assistant.financial_response_generator import (
    CASH_FLOW_DISCLAIMER,
    SUPPORTED_EXAMPLES,
    format_inr,
    generate_response,
)
from app.services.assistant.query_executor import execute_financial_query
from app.services.assistant.query_intent_detector import detect_intent
from app.services.assistant.query_preprocessor import preprocess_query


def extract_category(normalized: str) -> str | None:
    return extract_entities(normalized).category


def classify_intent(
    normalized: str,
    named_months: list[PeriodRange],
    category: str | None,
) -> str:
    entities = extract_entities(normalized)
    if category and not entities.category:
        entities.category = category
    comparison = (named_months[0], named_months[1]) if len(named_months) >= 2 else None
    return detect_intent(normalized, entities, comparison)


def answer_financial_question(
    question: str,
    owner_id: int,
    db: Session,
    tz_name: str | None = None,
    reference_date: date | None = None,
    session_id: str | None = None,
    reset_context: bool = False,
) -> AssistantQueryResponse:
    parsed = parse_financial_query(
        question=question,
        owner_id=owner_id,
        db=db,
        tz_name=tz_name,
        reference_date=reference_date,
        session_id=session_id,
        reset_context=reset_context,
    )
    data = execute_financial_query(parsed, owner_id=owner_id, db=db) if parsed.intent != "unknown" else {"supported_examples": SUPPORTED_EXAMPLES}
    answer, disclaimer = generate_response(parsed, data)
    if parsed.intent != "unknown":
        save_conversation_context(owner_id, session_id, parsed)

    parameters = {
        "period": parsed.period.label,
        "start_date": parsed.period.start_date.isoformat() if parsed.period.start_date else None,
        "end_date": parsed.period.end_date.isoformat() if parsed.period.end_date else None,
        "category": parsed.entities.category,
        "subcategory": parsed.entities.subcategory,
        "merchant": parsed.entities.merchant,
        "timezone": parsed.timezone_name,
    }
    if parsed.comparison:
        parameters["compared_periods"] = [parsed.comparison[0].label, parsed.comparison[1].label]

    return AssistantQueryResponse(
        question=question,
        intent=parsed.intent,
        understood=parsed.intent != "unknown" and not parsed.needs_clarification,
        answer=answer,
        parameters=parameters,
        data=data,
        disclaimer=disclaimer,
        session_id=session_id,
        follow_up_used=parsed.follow_up_used,
        needs_clarification=parsed.needs_clarification,
    )


def clear_assistant_context(owner_id: int, session_id: str | None = None) -> None:
    conversation_context_store.clear(owner_id, session_id)


__all__ = [
    "SUPPORTED_EXAMPLES",
    "CASH_FLOW_DISCLAIMER",
    "format_inr",
    "extract_category",
    "extract_period",
    "extract_named_months",
    "extract_comparison_periods",
    "classify_intent",
    "answer_financial_question",
    "clear_assistant_context",
    "current_date_for_tz",
    "preprocess_query",
]

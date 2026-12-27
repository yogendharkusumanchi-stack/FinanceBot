from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import (
    ALL_CATEGORIES,
    CATEGORY_METADATA,
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    NEEDS_REVIEW_CATEGORY,
    RULE_PRIORITY,
)
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.feedback import MerchantRule, TrainingFeedback
from app.models.user import User
from app.schemas.categorization import (
    CategorizePreviewRequest,
    CategorizePreviewResponse,
    CategoryDetail,
    CategoryListResponse,
    FeedbackStatsResponse,
    MerchantRuleCreate,
    MerchantRuleResponse,
)
from app.services.categorizer import categorize_transaction
from app.services.ml_classifier import ml_classifier

router = APIRouter(tags=["Categories & NLP"])


@router.get("/categories", response_model=CategoryListResponse)
def list_categories():
    details = [
        CategoryDetail(
            name=name,
            type=str(meta["type"]),
            icon=str(meta["icon"]),
            subcategories=list(meta["subcategories"]),  # type: ignore[arg-type]
        )
        for name, meta in CATEGORY_METADATA.items()
    ]
    return CategoryListResponse(
        expense_categories=EXPENSE_CATEGORIES,
        income_categories=INCOME_CATEGORIES,
        needs_review_category=NEEDS_REVIEW_CATEGORY,
        all_categories=ALL_CATEGORIES,
        category_details=details,
    )


@router.post("/categorize/preview", response_model=CategorizePreviewResponse)
def preview_categorization(
    payload: CategorizePreviewRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    result = categorize_transaction(
        description=payload.description,
        merchant=payload.merchant,
        transaction_type=payload.transaction_type,
        db=db,
        owner_id=current_user.id,
    )
    return CategorizePreviewResponse(
        normalized_text=result.normalized_text,
        detected_merchant=result.detected_merchant,
        category=result.category,
        subcategory=result.subcategory,
        confidence=result.confidence,
        source=result.source,
        method=result.source,
        review_status=result.review_status,
        evidence=result.evidence,
        payment_rail=result.payment_rail,
        is_refund=result.is_refund,
        is_transfer=result.is_transfer,
        needs_review=result.needs_review,
        note=result.note,
    )


@router.get("/merchant-rules", response_model=list[MerchantRuleResponse])
def list_merchant_rules(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    rows = db.scalars(
        select(MerchantRule)
        .where(
            or_(
                MerchantRule.owner_id == current_user.id,
                MerchantRule.owner_id.is_(None),
            )
        )
        .order_by(MerchantRule.owner_id.desc(), MerchantRule.priority.desc(), MerchantRule.keyword.asc())
    ).all()
    return [
        MerchantRuleResponse(
            id=r.id,
            owner_id=r.owner_id,
            keyword=r.keyword,
            category=r.category,
            subcategory=r.subcategory,
            transaction_type=r.transaction_type,
            priority=r.priority,
            is_default=r.owner_id is None,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post(
    "/merchant-rules",
    response_model=MerchantRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_merchant_rule(
    payload: MerchantRuleCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    keyword = payload.keyword.strip().lower()
    if payload.category not in ALL_CATEGORIES or payload.category == NEEDS_REVIEW_CATEGORY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid category '{payload.category}'.",
        )

    existing = db.scalar(
        select(MerchantRule).where(
            MerchantRule.owner_id == current_user.id,
            MerchantRule.keyword == keyword,
        )
    )
    if existing is not None:
        existing.category = payload.category
        existing.subcategory = payload.subcategory.strip() if payload.subcategory else None
        existing.transaction_type = payload.transaction_type
        existing.priority = RULE_PRIORITY["user_rule"]
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return MerchantRuleResponse(
            id=existing.id,
            owner_id=existing.owner_id,
            keyword=existing.keyword,
            category=existing.category,
            subcategory=existing.subcategory,
            transaction_type=existing.transaction_type,
            priority=existing.priority,
            is_default=False,
            created_at=existing.created_at,
        )

    rule = MerchantRule(
        owner_id=current_user.id,
        keyword=keyword,
        category=payload.category,
        subcategory=payload.subcategory.strip() if payload.subcategory else None,
        transaction_type=payload.transaction_type,
        priority=RULE_PRIORITY["user_rule"],
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return MerchantRuleResponse(
        id=rule.id,
        owner_id=rule.owner_id,
        keyword=rule.keyword,
        category=rule.category,
        subcategory=rule.subcategory,
        transaction_type=rule.transaction_type,
        priority=rule.priority,
        is_default=False,
        created_at=rule.created_at,
    )


@router.delete("/merchant-rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_merchant_rule(
    rule_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    rule = db.scalar(
        select(MerchantRule).where(
            MerchantRule.id == rule_id,
            MerchantRule.owner_id == current_user.id,
        )
    )
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Custom merchant rule not found.",
        )
    db.delete(rule)
    db.commit()
    return None


@router.get("/model/status", response_model=FeedbackStatsResponse)
def get_model_status(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    total_fb = int(
        db.scalar(
            select(func.count(TrainingFeedback.id)).where(
                TrainingFeedback.owner_id == current_user.id
            )
        )
        or 0
    )
    pending_fb = int(
        db.scalar(
            select(func.count(TrainingFeedback.id)).where(
                TrainingFeedback.owner_id == current_user.id,
                TrainingFeedback.included_in_model.is_(False),
            )
        )
        or 0
    )
    return FeedbackStatsResponse(
        total_feedback_entries=total_fb,
        pending_retrain_count=pending_fb,
        model_loaded=ml_classifier.is_loaded,
        confidence_threshold=settings.categorization_confidence_threshold,
        model_metrics=ml_classifier.get_metrics(),
    )

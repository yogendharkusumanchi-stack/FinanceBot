from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CategoryDetail(BaseModel):
    name: str
    type: str
    icon: str
    subcategories: list[str]


class CategoryListResponse(BaseModel):
    expense_categories: list[str]
    income_categories: list[str]
    needs_review_category: str
    all_categories: list[str]
    category_details: list[CategoryDetail] = []


class CategorizePreviewRequest(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    merchant: str | None = Field(default=None, max_length=200)
    transaction_type: str = Field(default="expense", pattern="^(income|expense)$")


class CategorizePreviewResponse(BaseModel):
    normalized_text: str
    detected_merchant: str | None
    category: str
    subcategory: str | None = None
    confidence: float
    source: str
    method: str = ""
    review_status: str = "auto_approved"
    evidence: str = ""
    payment_rail: str | None = None
    is_refund: bool = False
    is_transfer: bool = False
    needs_review: bool
    note: str


class TransactionCategorizeRequest(BaseModel):
    transaction_id: int | None = None
    description: str | None = Field(default=None, max_length=500)
    merchant: str | None = Field(default=None, max_length=200)
    transaction_type: str = Field(default="expense", pattern="^(income|expense)$")
    save: bool = True
    force_override: bool = False


class TransactionCategorizeResponse(BaseModel):
    transaction_id: int | None = None
    category: str
    subcategory: str | None = None
    merchant: str | None = None
    confidence: float
    method: str
    review_status: str
    evidence: str
    normalized_text: str
    payment_rail: str | None = None
    is_refund: bool = False
    is_transfer: bool = False
    needs_review: bool
    saved: bool = False
    skipped_reason: str | None = None


class BulkCategorizeRequest(BaseModel):
    transaction_ids: list[int] | None = None
    only_uncategorized: bool = True
    force_override: bool = False


class BulkCategorizeItem(BaseModel):
    transaction_id: int
    description: str
    category: str
    subcategory: str | None = None
    method: str
    confidence: float
    review_status: str


class BulkCategorizeResponse(BaseModel):
    processed_count: int
    updated_count: int
    skipped_corrected_count: int
    needs_review_count: int
    items: list[BulkCategorizeItem]


class CategoryOverrideRequest(BaseModel):
    category: str = Field(min_length=1, max_length=80)
    subcategory: str | None = Field(default=None, max_length=80)
    create_rule: bool = False
    rule_keyword: str | None = Field(default=None, max_length=160)


class MerchantRuleCreate(BaseModel):
    keyword: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=1, max_length=80)
    subcategory: str | None = Field(default=None, max_length=80)
    transaction_type: str = Field(default="expense", pattern="^(income|expense)$")


class MerchantRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int | None
    keyword: str
    category: str
    subcategory: str | None = None
    transaction_type: str
    priority: int = 200
    is_default: bool = False
    created_at: datetime


class FeedbackStatsResponse(BaseModel):
    total_feedback_entries: int
    pending_retrain_count: int
    model_loaded: bool
    confidence_threshold: float
    model_metrics: dict[str, Any] | None = None

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TransactionType = Literal["income", "expense"]


class TransactionBase(BaseModel):
    transaction_date: date
    description: str = Field(min_length=1, max_length=500)
    merchant: str | None = Field(default=None, max_length=200)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    transaction_type: TransactionType
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Description cannot be empty.")
        return cleaned

    @field_validator("merchant", "notes")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class TransactionCreate(TransactionBase):
    category: str | None = Field(default=None, max_length=80)


class TransactionUpdate(BaseModel):
    transaction_date: date | None = None
    description: str | None = Field(default=None, min_length=1, max_length=500)
    merchant: str | None = Field(default=None, max_length=200)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    transaction_type: TransactionType | None = None
    category: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Description cannot be empty.")
        return cleaned


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    transaction_date: date
    description: str
    merchant: str | None
    amount: Decimal
    transaction_type: TransactionType
    category: str
    subcategory: str | None = None
    confidence: float
    categorization_source: str
    review_status: str = "auto_approved"
    classification_evidence: str | None = None
    classified_at: datetime | None = None
    is_corrected: bool
    notes: str | None
    created_at: datetime


class TransactionListResponse(BaseModel):
    items: list[TransactionResponse]
    total: int
    page: int
    page_size: int


class ImportRowError(BaseModel):
    row_number: int
    reason: str
    raw_value: str | None = None


class CSVImportSummary(BaseModel):
    filename: str
    total_rows: int
    imported_count: int
    duplicate_count: int
    failed_count: int
    needs_review_count: int
    errors: list[ImportRowError]
    message: str

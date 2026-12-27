from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.core.constants import ALL_CATEGORIES, NEEDS_REVIEW_CATEGORY, RULE_PRIORITY
from app.core.rate_limit import limit_categorize
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.feedback import MerchantRule, TrainingFeedback
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.categorization import (
    BulkCategorizeItem,
    BulkCategorizeRequest,
    BulkCategorizeResponse,
    CategoryOverrideRequest,
    TransactionCategorizeRequest,
    TransactionCategorizeResponse,
)
from app.schemas.transaction import (
    CSVImportSummary,
    TransactionCreate,
    TransactionListResponse,
    TransactionResponse,
    TransactionUpdate,
)
from app.services.categorizer import categorize_transaction
from app.services.csv_importer import import_transactions_csv
from app.services.text_preprocessing import preprocess_text

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.post("/import", response_model=CSVImportSummary)
async def import_csv(
    file: Annotated[UploadFile, File(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    filename = file.filename or "statement.csv"
    if not filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only CSV (.csv) files are accepted.",
        )

    content = await file.read()
    try:
        summary = import_transactions_csv(
            file_bytes=content,
            filename=filename,
            owner_id=current_user.id,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return summary


@router.get("/uncategorized", response_model=TransactionListResponse)
def list_uncategorized_transactions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
):
    """Return transactions flagged as Needs Review or uncategorized for the current user."""
    condition = (
        Transaction.owner_id == current_user.id,
        or_(
            Transaction.category == NEEDS_REVIEW_CATEGORY,
            Transaction.review_status == "needs_review",
        ),
    )
    total = int(db.scalar(select(func.count(Transaction.id)).where(*condition)) or 0)
    stmt = (
        select(Transaction)
        .where(*condition)
        .order_by(desc(Transaction.transaction_date), desc(Transaction.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [TransactionResponse.model_validate(row) for row in db.scalars(stmt).all()]
    return TransactionListResponse(items=items, total=total, page=page, page_size=page_size)


@router.post(
    "/categorize",
    response_model=TransactionCategorizeResponse,
    dependencies=[Depends(limit_categorize)],
)
def categorize_single(
    payload: TransactionCategorizeRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Classify a raw transaction description or an existing user-owned transaction."""
    txn: Transaction | None = None
    if payload.transaction_id is not None:
        txn = db.scalar(
            select(Transaction).where(
                Transaction.id == payload.transaction_id,
                Transaction.owner_id == current_user.id,
            )
        )
        if txn is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Transaction not found.",
            )
        if txn.is_corrected and not payload.force_override:
            return TransactionCategorizeResponse(
                transaction_id=txn.id,
                category=txn.category,
                subcategory=txn.subcategory,
                merchant=txn.merchant,
                confidence=txn.confidence,
                method=txn.categorization_source,
                review_status=txn.review_status,
                evidence=txn.classification_evidence or "Manually corrected by user.",
                normalized_text=preprocess_text(txn.description),
                needs_review=txn.category == NEEDS_REVIEW_CATEGORY,
                saved=False,
                skipped_reason="Manually corrected categories are preserved unless force_override=true.",
            )
        description = payload.description or txn.description
        merchant = payload.merchant if payload.merchant is not None else txn.merchant
        txn_type = txn.transaction_type
    else:
        if not payload.description or not payload.description.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide either 'transaction_id' or a non-empty 'description'.",
            )
        description = payload.description.strip()
        merchant = payload.merchant
        txn_type = payload.transaction_type

    result = categorize_transaction(
        description=description,
        merchant=merchant,
        transaction_type=txn_type,
        db=db,
        owner_id=current_user.id,
    )

    saved = False
    if txn is not None and payload.save:
        txn.category = result.category
        txn.subcategory = result.subcategory
        txn.merchant = result.detected_merchant or txn.merchant
        txn.confidence = result.confidence
        txn.categorization_source = result.source
        txn.review_status = result.review_status
        txn.classification_evidence = result.evidence[:300]
        txn.classified_at = datetime.now(timezone.utc)
        if payload.force_override:
            txn.is_corrected = False
        db.add(txn)
        db.commit()
        db.refresh(txn)
        saved = True

    return TransactionCategorizeResponse(
        transaction_id=txn.id if txn else None,
        category=result.category,
        subcategory=result.subcategory,
        merchant=result.detected_merchant,
        confidence=result.confidence,
        method=result.source,
        review_status=result.review_status,
        evidence=result.evidence,
        normalized_text=result.normalized_text,
        payment_rail=result.payment_rail,
        is_refund=result.is_refund,
        is_transfer=result.is_transfer,
        needs_review=result.needs_review,
        saved=saved,
    )


@router.post(
    "/bulk-categorize",
    response_model=BulkCategorizeResponse,
    dependencies=[Depends(limit_categorize)],
)
def bulk_categorize_transactions(
    payload: BulkCategorizeRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Batch-categorize transactions owned by the current user without overwriting manual fixes."""
    conditions = [Transaction.owner_id == current_user.id]
    if payload.transaction_ids:
        conditions.append(Transaction.id.in_(payload.transaction_ids))
    elif payload.only_uncategorized:
        conditions.append(
            or_(
                Transaction.category == NEEDS_REVIEW_CATEGORY,
                Transaction.review_status == "needs_review",
                Transaction.subcategory.is_(None),
            )
        )

    rows = list(
        db.scalars(
            select(Transaction)
            .where(*conditions)
            .order_by(asc(Transaction.id))
        ).all()
    )

    updated_count = 0
    skipped_corrected_count = 0
    needs_review_count = 0
    items: list[BulkCategorizeItem] = []
    now = datetime.now(timezone.utc)

    for txn in rows:
        if txn.is_corrected and not payload.force_override:
            skipped_corrected_count += 1
            continue

        result = categorize_transaction(
            description=txn.description,
            merchant=txn.merchant,
            transaction_type=txn.transaction_type,
            db=db,
            owner_id=current_user.id,
        )
        txn.category = result.category
        txn.subcategory = result.subcategory
        txn.merchant = result.detected_merchant or txn.merchant
        txn.confidence = result.confidence
        txn.categorization_source = result.source
        txn.review_status = result.review_status
        txn.classification_evidence = result.evidence[:300]
        txn.classified_at = now
        if payload.force_override:
            txn.is_corrected = False
        db.add(txn)

        updated_count += 1
        if result.needs_review:
            needs_review_count += 1

        items.append(
            BulkCategorizeItem(
                transaction_id=txn.id,
                description=txn.description,
                category=result.category,
                subcategory=result.subcategory,
                method=result.source,
                confidence=result.confidence,
                review_status=result.review_status,
            )
        )

    if updated_count > 0:
        db.commit()

    return BulkCategorizeResponse(
        processed_count=len(rows),
        updated_count=updated_count,
        skipped_corrected_count=skipped_corrected_count,
        needs_review_count=needs_review_count,
        items=items[:200],
    )


@router.post("", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    now = datetime.now(timezone.utc)
    provided_cat = payload.category.strip() if payload.category else None
    if provided_cat and provided_cat.lower() not in {"auto", ""}:
        if provided_cat not in ALL_CATEGORIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown category '{provided_cat}'.",
            )
        category = provided_cat
        subcategory = None
        confidence = 1.0
        source = "manual"
        review_status = "needs_review" if provided_cat == NEEDS_REVIEW_CATEGORY else "auto_approved"
        evidence = "Category selected manually on creation."
        detected_merchant = payload.merchant
    else:
        result = categorize_transaction(
            description=payload.description,
            merchant=payload.merchant,
            transaction_type=payload.transaction_type,
            db=db,
            owner_id=current_user.id,
        )
        category = result.category
        subcategory = result.subcategory
        confidence = result.confidence
        source = result.source
        review_status = result.review_status
        evidence = result.evidence[:300]
        detected_merchant = payload.merchant or result.detected_merchant

    txn = Transaction(
        owner_id=current_user.id,
        transaction_date=payload.transaction_date,
        description=payload.description,
        merchant=detected_merchant,
        amount=payload.amount,
        transaction_type=payload.transaction_type,
        category=category,
        subcategory=subcategory,
        confidence=confidence,
        categorization_source=source,
        review_status=review_status,
        classification_evidence=evidence,
        classified_at=now,
        is_corrected=False,
        notes=payload.notes,
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return TransactionResponse.model_validate(txn)


@router.get("", response_model=TransactionListResponse)
def list_transactions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = Query(default=None, max_length=200),
    transaction_type: Literal["income", "expense"] | None = Query(default=None),
    category: str | None = Query(default=None, max_length=80),
    needs_review: bool | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    sort_by: Literal["transaction_date", "amount", "category", "created_at"] = Query(
        default="transaction_date"
    ),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
):
    conditions = [Transaction.owner_id == current_user.id]

    if transaction_type is not None:
        conditions.append(Transaction.transaction_type == transaction_type)
    if category is not None and category.strip():
        conditions.append(Transaction.category == category.strip())
    if needs_review is True:
        conditions.append(
            or_(
                Transaction.category == NEEDS_REVIEW_CATEGORY,
                Transaction.review_status == "needs_review",
            )
        )
    elif needs_review is False:
        conditions.append(Transaction.category != NEEDS_REVIEW_CATEGORY)
    if start_date is not None:
        conditions.append(Transaction.transaction_date >= start_date)
    if end_date is not None:
        conditions.append(Transaction.transaction_date <= end_date)
    if search is not None and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                Transaction.description.ilike(pattern),
                Transaction.merchant.ilike(pattern),
                Transaction.category.ilike(pattern),
                Transaction.subcategory.ilike(pattern),
                Transaction.notes.ilike(pattern),
            )
        )

    total = int(db.scalar(select(func.count(Transaction.id)).where(*conditions)) or 0)

    sort_col = {
        "transaction_date": Transaction.transaction_date,
        "amount": Transaction.amount,
        "category": Transaction.category,
        "created_at": Transaction.created_at,
    }[sort_by]
    order_fn = asc if sort_order == "asc" else desc

    stmt = (
        select(Transaction)
        .where(*conditions)
        .order_by(order_fn(sort_col), desc(Transaction.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [TransactionResponse.model_validate(row) for row in db.scalars(stmt).all()]
    return TransactionListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(
    transaction_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    txn = db.scalar(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.owner_id == current_user.id,
        )
    )
    if txn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
    return TransactionResponse.model_validate(txn)


def _apply_manual_category_override(
    txn: Transaction,
    new_cat: str,
    new_subcat: str | None,
    current_user: User,
    db: Session,
) -> None:
    previous_category = txn.category
    txn.category = new_cat
    txn.subcategory = new_subcat.strip() if new_subcat and new_subcat.strip() else None
    txn.is_corrected = True
    txn.confidence = 1.0
    txn.categorization_source = "user_corrected"
    txn.review_status = "needs_review" if new_cat == NEEDS_REVIEW_CATEGORY else "manually_corrected"
    txn.classification_evidence = f"Manually updated from '{previous_category}' to '{new_cat}'."
    txn.classified_at = datetime.now(timezone.utc)

    # Record correction as training feedback (do not retrain synchronously)
    if new_cat != NEEDS_REVIEW_CATEGORY and new_cat != previous_category:
        combined_text = " ".join(p for p in [txn.merchant or "", txn.description] if p)
        feedback = TrainingFeedback(
            owner_id=current_user.id,
            transaction_id=txn.id,
            raw_description=txn.description,
            normalized_text=preprocess_text(combined_text) or txn.description.lower(),
            transaction_type=txn.transaction_type,
            previous_category=previous_category,
            corrected_category=new_cat,
            included_in_model=False,
        )
        db.add(feedback)


@router.patch("/{transaction_id}/category", response_model=TransactionResponse)
def override_transaction_category(
    transaction_id: int,
    payload: CategoryOverrideRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Manually override a transaction's category/subcategory and optionally save a user rule."""
    txn = db.scalar(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.owner_id == current_user.id,
        )
    )
    if txn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")

    new_cat = payload.category.strip()
    if new_cat not in ALL_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown category '{new_cat}'.",
        )

    _apply_manual_category_override(txn, new_cat, payload.subcategory, current_user, db)

    if payload.create_rule and new_cat != NEEDS_REVIEW_CATEGORY:
        raw_kw = (payload.rule_keyword or txn.merchant or preprocess_text(txn.description)).strip().lower()
        kw = preprocess_text(raw_kw) or raw_kw
        if len(kw) >= 2:
            existing_rule = db.scalar(
                select(MerchantRule).where(
                    MerchantRule.owner_id == current_user.id,
                    MerchantRule.keyword == kw,
                )
            )
            if existing_rule is not None:
                existing_rule.category = new_cat
                existing_rule.subcategory = payload.subcategory
                existing_rule.transaction_type = txn.transaction_type
                existing_rule.priority = RULE_PRIORITY["user_rule"]
                db.add(existing_rule)
            else:
                db.add(
                    MerchantRule(
                        owner_id=current_user.id,
                        keyword=kw,
                        category=new_cat,
                        subcategory=payload.subcategory,
                        transaction_type=txn.transaction_type,
                        priority=RULE_PRIORITY["user_rule"],
                    )
                )

    db.add(txn)
    db.commit()
    db.refresh(txn)
    return TransactionResponse.model_validate(txn)


@router.patch("/{transaction_id}", response_model=TransactionResponse)
def update_transaction(
    transaction_id: int,
    payload: TransactionUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    txn = db.scalar(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.owner_id == current_user.id,
        )
    )
    if txn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")

    previous_category = txn.category

    if payload.transaction_date is not None:
        txn.transaction_date = payload.transaction_date
    if payload.description is not None:
        txn.description = payload.description
    if payload.merchant is not None:
        txn.merchant = payload.merchant.strip() or None
    if payload.amount is not None:
        txn.amount = payload.amount
    if payload.transaction_type is not None:
        txn.transaction_type = payload.transaction_type
    if payload.notes is not None:
        txn.notes = payload.notes.strip() or None

    if payload.category is not None:
        new_cat = payload.category.strip()
        if new_cat not in ALL_CATEGORIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown category '{new_cat}'.",
            )
        if new_cat != previous_category:
            _apply_manual_category_override(txn, new_cat, None, current_user, db)

    db.add(txn)
    db.commit()
    db.refresh(txn)
    return TransactionResponse.model_validate(txn)


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(
    transaction_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    txn = db.scalar(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.owner_id == current_user.id,
        )
    )
    if txn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
    db.delete(txn)
    db.commit()
    return None

from __future__ import annotations

import hashlib
import io
import math
import re
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import ALL_CATEGORIES, CATEGORY_SYNONYMS, NEEDS_REVIEW_CATEGORY
from app.models.transaction import Transaction
from app.schemas.transaction import CSVImportSummary, ImportRowError
from app.services.categorizer import categorize_transaction

HEADER_ALIASES: dict[str, set[str]] = {
    "date": {"date", "transaction_date", "txn_date", "txndate", "posting_date", "value_date"},
    "description": {
        "description",
        "narration",
        "details",
        "particulars",
        "memo",
        "transaction_details",
        "remarks_details",
    },
    "amount": {"amount", "txn_amount", "transaction_amount", "value"},
    "debit": {"debit", "withdrawal", "debit_amount", "withdrawal_amt", "dr"},
    "credit": {"credit", "deposit", "credit_amount", "deposit_amt", "cr"},
    "type": {"type", "transaction_type", "txn_type", "dr_cr", "direction", "entry_type"},
    "merchant": {"merchant", "payee", "vendor", "merchant_name", "counterparty"},
    "category": {"category", "expense_category", "tag"},
    "notes": {"notes", "note", "remarks", "comment"},
}

DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%B-%Y",
    "%d %B %Y",
    "%Y-%m-%d %H:%M:%S",
)

CURRENCY_STRIP_RE = re.compile(r"[₹$,\s]|(?i:\binr\b)|(?i:\brs\.?\b)")


def _normalize_header(col: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(col).strip().lower()).strip("_")


def _map_columns(raw_columns: list[str]) -> dict[str, str]:
    """Map canonical column names to actual CSV column names."""
    normalized_to_raw = {_normalize_header(c): c for c in raw_columns}
    mapping: dict[str, str] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in normalized_to_raw:
                mapping[canonical] = normalized_to_raw[alias]
                break
    return mapping


def _parse_date(raw: object) -> date | None:
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return None
    text = str(raw).strip()
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        parsed = pd.to_datetime(text, dayfirst=True, errors="raise")
        if pd.isna(parsed):
            return None
        return parsed.date()
    except (ValueError, TypeError, OverflowError):
        return None


def _parse_decimal(raw: object) -> Decimal | None:
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return None
    text = str(raw).strip()
    if not text:
        return None
    cleaned = CURRENCY_STRIP_RE.sub("", text)
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    if not cleaned:
        return None
    try:
        value = Decimal(cleaned)
        if not value.is_finite():
            return None
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def _normalize_type(raw: object) -> str | None:
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return None
    text = str(raw).strip().lower()
    if text in {"income", "credit", "cr", "deposit", "in"}:
        return "income"
    if text in {"expense", "debit", "dr", "withdrawal", "out", "spend"}:
        return "expense"
    return None


def _compute_import_hash(
    owner_id: int,
    txn_date: date,
    description: str,
    amount: Decimal,
    transaction_type: str,
    occurrence: int,
) -> str:
    norm_desc = " ".join(description.lower().split())
    payload = f"{owner_id}|{txn_date.isoformat()}|{norm_desc}|{amount:.2f}|{transaction_type}|{occurrence}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _resolve_category(raw_category: object) -> str | None:
    if raw_category is None or (isinstance(raw_category, float) and math.isnan(raw_category)):
        return None
    text = str(raw_category).strip()
    if not text or text.lower() in {"auto", "none", "n/a", "null"}:
        return None
    if text in ALL_CATEGORIES:
        return text
    mapped = CATEGORY_SYNONYMS.get(text.lower())
    return mapped


def import_transactions_csv(
    file_bytes: bytes,
    filename: str,
    owner_id: int,
    db: Session,
) -> CSVImportSummary:
    if not file_bytes:
        raise ValueError("Uploaded CSV file is empty.")
    if len(file_bytes) > settings.max_csv_upload_bytes:
        max_mb = settings.max_csv_upload_bytes // (1024 * 1024)
        raise ValueError(f"CSV file exceeds the maximum allowed size of {max_mb} MB.")

    try:
        decoded = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded = file_bytes.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise ValueError("Could not decode CSV file. Please upload a UTF-8 CSV.") from exc

    try:
        df = pd.read_csv(io.StringIO(decoded), dtype=str, keep_default_na=False)
    except Exception as exc:
        raise ValueError(f"Invalid CSV format: {exc}") from exc

    if df.empty:
        return CSVImportSummary(
            filename=filename,
            total_rows=0,
            imported_count=0,
            duplicate_count=0,
            failed_count=0,
            needs_review_count=0,
            errors=[],
            message="The CSV file contained no transaction rows.",
        )

    if len(df) > settings.max_csv_rows:
        raise ValueError(f"CSV file exceeds the maximum of {settings.max_csv_rows} rows per upload.")

    col_map = _map_columns(list(df.columns))
    if "date" not in col_map or "description" not in col_map:
        raise ValueError(
            "CSV must include 'date' and 'description' columns "
            "(canonical format: date,description,amount,type,merchant,category,notes)."
        )
    if "amount" not in col_map and not ("debit" in col_map or "credit" in col_map):
        raise ValueError(
            "CSV must include an 'amount' column or 'debit'/'credit' columns."
        )

    existing_hashes: set[str] = {
        row[0]
        for row in db.execute(
            select(Transaction.import_hash).where(
                Transaction.owner_id == owner_id,
                Transaction.import_hash.is_not(None),
            )
        ).all()
    }

    errors: list[ImportRowError] = []
    seen_occurrences: Counter[tuple[str, str, str, str]] = Counter()
    to_insert: list[Transaction] = []
    duplicate_count = 0
    needs_review_count = 0

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # Account for 1-indexed rows + header line

        raw_date = row.get(col_map["date"], "")
        txn_date = _parse_date(raw_date)
        if txn_date is None:
            errors.append(
                ImportRowError(
                    row_number=row_num,
                    reason="Invalid or missing transaction date.",
                    raw_value=str(raw_date)[:80],
                )
            )
            continue

        raw_desc = str(row.get(col_map["description"], "")).strip()
        if not raw_desc:
            errors.append(
                ImportRowError(
                    row_number=row_num,
                    reason="Missing transaction description.",
                    raw_value=None,
                )
            )
            continue

        txn_type: str | None = None
        amount: Decimal | None = None

        if "amount" in col_map and str(row.get(col_map["amount"], "")).strip():
            raw_amt = row.get(col_map["amount"], "")
            parsed_amt = _parse_decimal(raw_amt)
            if parsed_amt is None or parsed_amt == 0:
                errors.append(
                    ImportRowError(
                        row_number=row_num,
                        reason="Invalid or zero transaction amount.",
                        raw_value=str(raw_amt)[:80],
                    )
                )
                continue
            explicit_type = (
                _normalize_type(row.get(col_map["type"], "")) if "type" in col_map else None
            )
            if "type" in col_map and str(row.get(col_map["type"], "")).strip() and explicit_type is None:
                errors.append(
                    ImportRowError(
                        row_number=row_num,
                        reason="Invalid transaction type (use 'income' or 'expense').",
                        raw_value=str(row.get(col_map["type"], ""))[:40],
                    )
                )
                continue
            if explicit_type:
                txn_type = explicit_type
                amount = abs(parsed_amt)
            else:
                txn_type = "income" if parsed_amt > 0 else "expense"
                amount = abs(parsed_amt)
        else:
            raw_debit = row.get(col_map["debit"], "") if "debit" in col_map else ""
            raw_credit = row.get(col_map["credit"], "") if "credit" in col_map else ""
            debit_val = _parse_decimal(raw_debit) if str(raw_debit).strip() else None
            credit_val = _parse_decimal(raw_credit) if str(raw_credit).strip() else None
            if (debit_val is None or debit_val == 0) and (credit_val is None or credit_val == 0):
                errors.append(
                    ImportRowError(
                        row_number=row_num,
                        reason="Missing or invalid debit/credit amount.",
                        raw_value=f"debit={raw_debit!r}, credit={raw_credit!r}"[:80],
                    )
                )
                continue
            if debit_val and debit_val != 0 and credit_val and credit_val != 0:
                errors.append(
                    ImportRowError(
                        row_number=row_num,
                        reason="Both debit and credit contain non-zero values.",
                        raw_value=f"debit={raw_debit!r}, credit={raw_credit!r}"[:80],
                    )
                )
                continue
            if credit_val and credit_val != 0:
                txn_type = "income"
                amount = abs(credit_val)
            else:
                txn_type = "expense"
                amount = abs(debit_val)  # type: ignore[arg-type]

        if amount is None or amount <= 0 or amount >= Decimal("10000000000"):
            errors.append(
                ImportRowError(
                    row_number=row_num,
                    reason="Amount must be positive and within allowed numeric range.",
                    raw_value=str(amount),
                )
            )
            continue

        base_key = (
            txn_date.isoformat(),
            " ".join(raw_desc.lower().split()),
            f"{amount:.2f}",
            txn_type,
        )
        occurrence = seen_occurrences[base_key]
        seen_occurrences[base_key] += 1
        imp_hash = _compute_import_hash(owner_id, txn_date, raw_desc, amount, txn_type, occurrence)

        if imp_hash in existing_hashes:
            duplicate_count += 1
            continue
        existing_hashes.add(imp_hash)

        raw_merchant = str(row.get(col_map["merchant"], "")).strip() if "merchant" in col_map else ""
        merchant = raw_merchant or None
        raw_notes = str(row.get(col_map["notes"], "")).strip() if "notes" in col_map else ""
        notes = raw_notes or None
        provided_category = (
            _resolve_category(row.get(col_map["category"], "")) if "category" in col_map else None
        )

        if provided_category:
            category = provided_category
            subcategory = None
            confidence = 1.0
            source = "csv_provided"
            review_status = "auto_approved"
            evidence = "Category supplied in uploaded CSV file."
            detected_merchant = merchant
        else:
            cat_result = categorize_transaction(
                description=raw_desc,
                merchant=merchant,
                transaction_type=txn_type,
                db=db,
                owner_id=owner_id,
            )
            category = cat_result.category
            subcategory = cat_result.subcategory
            confidence = cat_result.confidence
            source = cat_result.source
            review_status = cat_result.review_status
            evidence = cat_result.evidence
            detected_merchant = merchant or cat_result.detected_merchant

        if category == NEEDS_REVIEW_CATEGORY or review_status == "needs_review":
            needs_review_count += 1

        to_insert.append(
            Transaction(
                owner_id=owner_id,
                transaction_date=txn_date,
                description=raw_desc[:500],
                merchant=detected_merchant[:200] if detected_merchant else None,
                amount=amount,
                transaction_type=txn_type,
                category=category,
                subcategory=subcategory,
                confidence=confidence,
                categorization_source=source,
                review_status=review_status,
                classification_evidence=evidence[:300] if evidence else None,
                classified_at=datetime.now(timezone.utc),
                is_corrected=False,
                import_hash=imp_hash,
                notes=notes[:500] if notes else None,
            )
        )

    if to_insert:
        db.add_all(to_insert)
        db.commit()

    imported_count = len(to_insert)
    failed_count = len(errors)
    total_rows = int(len(df))
    message = (
        f"Imported {imported_count} of {total_rows} rows"
        + (f", skipped {duplicate_count} duplicates" if duplicate_count else "")
        + (f", {failed_count} failed validation" if failed_count else "")
        + (f", {needs_review_count} marked Needs Review" if needs_review_count else "")
        + "."
    )

    return CSVImportSummary(
        filename=filename,
        total_rows=total_rows,
        imported_count=imported_count,
        duplicate_count=duplicate_count,
        failed_count=failed_count,
        needs_review_count=needs_review_count,
        errors=errors[:100],
        message=message,
    )

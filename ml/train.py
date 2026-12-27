"""Train and persist the classical ML expense categorization model.

Pipeline:
- Same text preprocessing as production (`app.services.text_preprocessing.preprocess_text`)
- Exact-normalized deduplication prior to splitting to prevent train/test leakage
- Stratified train/test split
- TfidfVectorizer (unigrams + bigrams, sublinear TF) + LogisticRegression
- Saves joblib model artifact and JSON evaluation metrics (accuracy, precision,
  recall, F1, per-class classification report, confusion matrix).

Usage:
    backend/.venv/bin/python ml/train.py
    backend/.venv/bin/python ml/train.py --include-db-feedback
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings  # noqa: E402
from app.services.text_preprocessing import preprocess_text  # noqa: E402

DATA_PATH = PROJECT_ROOT / "ml" / "data" / "training_transactions.csv"
ARTIFACTS_DIR = PROJECT_ROOT / "ml" / "artifacts"
MODEL_OUTPUT_PATH = ARTIFACTS_DIR / "expense_categorizer.joblib"
METRICS_OUTPUT_PATH = ARTIFACTS_DIR / "metrics.json"


def load_training_data(include_db_feedback: bool = False) -> tuple[pd.DataFrame, int, list[int]]:
    df = pd.read_csv(DATA_PATH)
    df["source"] = "synthetic_csv"
    df["normalized_text"] = df["description"].astype(str).apply(preprocess_text)

    feedback_count = 0
    feedback_ids: list[int] = []

    if include_db_feedback:
        from sqlalchemy import select
        from app.db.database import SessionLocal
        from app.models.feedback import TrainingFeedback

        with SessionLocal() as db:
            rows = db.scalars(select(TrainingFeedback)).all()
            if rows:
                fb_records = []
                for row in rows:
                    if row.corrected_category == "Needs Review":
                        continue
                    norm = row.normalized_text or preprocess_text(row.raw_description)
                    if not norm:
                        continue
                    fb_records.append(
                        {
                            "description": row.raw_description,
                            "category": row.corrected_category,
                            "transaction_type": row.transaction_type,
                            "source": "user_feedback",
                            "normalized_text": norm,
                        }
                    )
                    feedback_ids.append(row.id)
                if fb_records:
                    fb_df = pd.DataFrame(fb_records)
                    feedback_count = len(fb_df)
                    df = pd.concat([df, fb_df], ignore_index=True)

    # Filter blank normalized text and deduplicate to avoid train/test leakage
    df = df[df["normalized_text"].str.len() > 0].copy()
    # Keep user feedback if it overrides a duplicate normalized phrase;
    # deterministic ordering ensures train.py and evaluate.py split identically.
    df = df.sort_values(["normalized_text", "source"], ascending=[True, True]).drop_duplicates(
        subset=["normalized_text"], keep="last"
    )
    df = df.sort_values(["category", "normalized_text"]).reset_index(drop=True)
    return df, feedback_count, feedback_ids


def build_pipeline() -> Pipeline:
    return Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                    min_df=1,
                    max_features=5000,
                    strip_accents="unicode",
                ),
            ),
            (
                "clf",
                LogisticRegression(
                    alpha=0.25,
                    max_iter=1000,
                    class_weight="balanced",
                    random_state=42,
                ),
            ),
        ]
    )


def train_and_evaluate(
    include_db_feedback: bool = False,
    test_size: float = 0.25,
) -> dict:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    df, feedback_count, feedback_ids = load_training_data(include_db_feedback=include_db_feedback)

    X = df["normalized_text"].tolist()
    y = df["category"].tolist()

    # Ensure stratified split is safe (every class has at least 2 rows)
    class_counts = df["category"].value_counts()
    stratify_arg = y if class_counts.min() >= 2 else None

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=42,
        stratify=stratify_arg,
    )

    pipeline = build_pipeline()
    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)

    labels = sorted(set(y))
    accuracy = float(accuracy_score(y_test, y_pred))
    precision_macro = float(precision_score(y_test, y_pred, average="macro", zero_division=0))
    recall_macro = float(recall_score(y_test, y_pred, average="macro", zero_division=0))
    f1_macro = float(f1_score(y_test, y_pred, average="macro", zero_division=0))
    precision_weighted = float(
        precision_score(y_test, y_pred, average="weighted", zero_division=0)
    )
    recall_weighted = float(recall_score(y_test, y_pred, average="weighted", zero_division=0))
    f1_weighted = float(f1_score(y_test, y_pred, average="weighted", zero_division=0))

    report = classification_report(y_test, y_pred, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_test, y_pred, labels=labels).tolist()

    # Save evaluated artifact (and also persist metrics)
    joblib.dump(pipeline, MODEL_OUTPUT_PATH)

    metrics = {
        "model_type": "TF-IDF + Logistic Regression",
        "dataset_note": (
            "Initial dataset is synthetic (ml/data/training_transactions.csv). "
            "Metrics reflect held-out evaluation on deduplicated examples, not guaranteed real-world accuracy."
        ),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "total_samples": int(len(df)),
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "feedback_samples_included": int(feedback_count),
        "num_classes": int(len(labels)),
        "classes": labels,
        "confidence_threshold": float(settings.categorization_confidence_threshold),
        "accuracy": round(accuracy, 4),
        "precision_macro": round(precision_macro, 4),
        "recall_macro": round(recall_macro, 4),
        "f1_macro": round(f1_macro, 4),
        "precision_weighted": round(precision_weighted, 4),
        "recall_weighted": round(recall_weighted, 4),
        "f1_weighted": round(f1_weighted, 4),
        "classification_report": report,
        "confusion_matrix": {"labels": labels, "matrix": cm},
    }
    METRICS_OUTPUT_PATH.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    # Mark feedback entries as included if retraining used the database
    if include_db_feedback and feedback_ids:
        from sqlalchemy import update
        from app.db.database import SessionLocal
        from app.models.feedback import TrainingFeedback

        with SessionLocal() as db:
            db.execute(
                update(TrainingFeedback)
                .where(TrainingFeedback.id.in_(feedback_ids))
                .values(included_in_model=True)
            )
            db.commit()

    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Train FinanceBot expense categorizer.")
    parser.add_argument(
        "--include-db-feedback",
        action="store_true",
        help="Include user-corrected rows from training_feedback table.",
    )
    parser.add_argument(
        "--test-size",
        type=float,
        default=0.25,
        help="Fraction of deduplicated samples reserved for test evaluation.",
    )
    args = parser.parse_args()

    metrics = train_and_evaluate(
        include_db_feedback=args.include_db_feedback,
        test_size=args.test_size,
    )
    print(f"Model saved to:   {MODEL_OUTPUT_PATH}")
    print(f"Metrics saved to: {METRICS_OUTPUT_PATH}")
    print(f"Samples:          {metrics['total_samples']} (train={metrics['train_samples']}, test={metrics['test_samples']})")
    print(f"Feedback rows:    {metrics['feedback_samples_included']}")
    print(f"Accuracy:         {metrics['accuracy']:.4f}")
    print(f"Macro Precision:  {metrics['precision_macro']:.4f}")
    print(f"Macro Recall:     {metrics['recall_macro']:.4f}")
    print(f"Macro F1:         {metrics['f1_macro']:.4f}")
    print(f"Weighted F1:      {metrics['f1_weighted']:.4f}")


if __name__ == "__main__":
    main()

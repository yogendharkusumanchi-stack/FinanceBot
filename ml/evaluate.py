"""Evaluate the trained expense categorization model with detailed metrics.

Uses the exact same deterministic dataset loading and split ordering as `ml/train.py`
to prevent train/test data leakage during evaluation.

Usage:
    backend/.venv/bin/python ml/evaluate.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import joblib
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.train import MODEL_OUTPUT_PATH, load_training_data  # noqa: E402


def main() -> None:
    if not MODEL_OUTPUT_PATH.exists():
        print(f"Model artifact not found at {MODEL_OUTPUT_PATH}. Run ml/train.py first.")
        sys.exit(1)

    df, _, _ = load_training_data(include_db_feedback=False)
    X = df["normalized_text"].tolist()
    y = df["category"].tolist()

    _, X_test, _, y_test = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=y
    )

    pipeline = joblib.load(MODEL_OUTPUT_PATH)
    y_pred = pipeline.predict(X_test)
    labels = sorted(set(y))

    print("=== Expense Categorization Model Evaluation ===")
    print("NOTE: Evaluated on held-out synthetic split (deduplicated, zero leakage).")
    print(f"Test samples:       {len(X_test)}")
    print(f"Accuracy:           {accuracy_score(y_test, y_pred):.4f}")
    print(f"Precision (macro):  {precision_score(y_test, y_pred, average='macro', zero_division=0):.4f}")
    print(f"Recall (macro):     {recall_score(y_test, y_pred, average='macro', zero_division=0):.4f}")
    print(f"F1 (macro):         {f1_score(y_test, y_pred, average='macro', zero_division=0):.4f}")
    print("\n--- Classification Report ---")
    print(classification_report(y_test, y_pred, zero_division=0))
    print("--- Confusion Matrix (rows=true, cols=pred) ---")
    cm = confusion_matrix(y_test, y_pred, labels=labels)
    short_labels = [lbl[:6] for lbl in labels]
    header = f"{'':>18s} " + " ".join(f"{sl:>6s}" for sl in short_labels)
    print(header)
    for lbl, row in zip(labels, cm):
        print(f"{lbl[:18]:>18s} " + " ".join(f"{val:>6d}" for val in row))


if __name__ == "__main__":
    main()

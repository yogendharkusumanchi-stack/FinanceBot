from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib

from app.core.config import settings


@dataclass
class MLPrediction:
    category: str
    confidence: float
    probabilities: dict[str, float]


class ExpenseMLClassifier:
    """Lazy-loading wrapper around the trained scikit-learn TF-IDF + LogisticRegression pipeline."""

    def __init__(self, model_path: str | None = None, metrics_path: str | None = None) -> None:
        self.model_path = Path(model_path or settings.ml_model_path)
        self.metrics_path = Path(metrics_path or settings.ml_metrics_path)
        self._pipeline: Any = None
        self._loaded_mtime: float | None = None

    def _ensure_loaded(self) -> bool:
        if not self.model_path.exists():
            self._pipeline = None
            self._loaded_mtime = None
            return False
        mtime = self.model_path.stat().st_mtime
        if self._pipeline is None or self._loaded_mtime != mtime:
            self._pipeline = joblib.load(self.model_path)
            self._loaded_mtime = mtime
        return True

    @property
    def is_loaded(self) -> bool:
        return self._ensure_loaded()

    def predict(self, normalized_text: str, transaction_type: str | None = None) -> MLPrediction | None:
        if not normalized_text or not self._ensure_loaded():
            return None

        pipeline = self._pipeline
        classes = list(pipeline.classes_)
        probs = pipeline.predict_proba([normalized_text])[0]
        prob_map = {str(cls): float(prob) for cls, prob in zip(classes, probs)}

        # Filter to income vs expense categories when transaction_type is explicitly known
        income_cats = {"Salary", "Freelance Income", "Refund / Reversal", "Other Income"}
        if transaction_type == "income":
            candidates = {k: v for k, v in prob_map.items() if k in income_cats}
        elif transaction_type == "expense":
            candidates = {k: v for k, v in prob_map.items() if k not in income_cats}
        else:
            candidates = prob_map

        if not candidates:
            candidates = prob_map

        # Use raw calibrated probability when matching type naturally;
        # avoid artificially inflating out-of-domain scores above threshold.
        best_category = max(candidates, key=candidates.get)
        best_confidence = float(candidates[best_category])

        return MLPrediction(
            category=best_category,
            confidence=round(best_confidence, 4),
            probabilities={
                k: round(v, 4)
                for k, v in sorted(candidates.items(), key=lambda item: item[1], reverse=True)[:5]
            },
        )

    def get_metrics(self) -> dict[str, Any] | None:
        if not self.metrics_path.exists():
            return None
        try:
            return json.loads(self.metrics_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None


ml_classifier = ExpenseMLClassifier()

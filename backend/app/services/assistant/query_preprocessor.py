from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.text_preprocessing import get_spacy_nlp

CONTRACTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bwhat's\b"), "what is"),
    (re.compile(r"\bdidn't\b"), "did not"),
    (re.compile(r"\bi've\b"), "i have"),
    (re.compile(r"\bi'm\b"), "i am"),
    (re.compile(r"\bhow's\b"), "how is"),
    (re.compile(r"\bwhere's\b"), "where is"),
    (re.compile(r"\bcan't\b"), "cannot"),
    (re.compile(r"\bdon't\b"), "do not"),
    (re.compile(r"\bwasn't\b"), "was not"),
    (re.compile(r"\bweren't\b"), "were not"),
]

WORD_NUMBERS: dict[str, str] = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "thirty": "30",
    "fourteen": "14",
}

PHRASE_ALIASES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bwent towards\b|\bwent toward\b|\bwent to\b|\bspent toward\b"), "spent on"),
    (re.compile(r"\bgot from\b|\bmade from\b|\breceived from\b"), "income from"),
    (re.compile(r"\bmoney did i get\b|\bmoney i got\b"), "income did i receive"),
    (re.compile(r"\bmoney back\b"), "refund"),
    (re.compile(r"\bcostliest\b"), "highest"),
    (re.compile(r"\bsmallest\b|\bcheapest\b|\bminimum\b|\bmin\b"), "lowest"),
    (re.compile(r"\bbiggest\b|\blargest\b|\bmax\b|\bmaximum\b"), "highest"),
    (re.compile(r"\bavg\b|\bmean\b"), "average"),
    (re.compile(r"\bpast\s+"), "last "),
    (re.compile(r"\bprevious\s+"), "last "),
]


@dataclass
class NormalizedQuery:
    raw: str
    normalized: str
    tokens: list[str]


def preprocess_query(question: str) -> NormalizedQuery:
    """Normalize a natural-language financial question while preserving dates & numbers."""
    raw = (question or "").strip()
    text = raw.lower()
    for pattern, repl in CONTRACTIONS:
        text = pattern.sub(repl, text)

    # Preserve ISO dates (YYYY-MM-DD) and DD/MM/YYYY dates using lowercase placeholders
    text = re.sub(r"(\d{4})-(\d{2})-(\d{2})", r"\1datehyphen\2datehyphen\3", text)
    text = re.sub(r"(\d{1,2})/(\d{1,2})/(\d{4})", r"\1dateslash\2dateslash\3", text)
    text = re.sub(r"[^a-z0-9\s.]", " ", text)
    text = text.replace("datehyphen", "-").replace("dateslash", "/")
    text = re.sub(r"(?<!\d)\.(?!\d)", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    for pattern, repl in PHRASE_ALIASES:
        text = pattern.sub(repl, text)

    nlp = get_spacy_nlp()
    raw_tokens = [tok.text for tok in nlp.make_doc(text) if tok.text.strip()]
    tokens = [WORD_NUMBERS.get(tok, tok) for tok in raw_tokens]
    normalized = " ".join(tokens)
    # Re-join ISO / slash dates tokenized by spaCy (e.g. "2026 - 12 - 01" -> "2026-12-01")
    normalized = re.sub(r"\b(\d{4})\s*-\s*(\d{2})\s*-\s*(\d{2})\b", r"\1-\2-\3", normalized)
    normalized = re.sub(r"\b(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})\b", r"\1/\2/\3", normalized)
    return NormalizedQuery(raw=raw, normalized=normalized, tokens=tokens)

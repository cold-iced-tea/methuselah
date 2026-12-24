"""Seventeenth additions Point 6: The machinery is never heard.

Ensures no note about what was or was not recorded, invented-detail rules,
safe subjects, internal IDs, or engine command refusals ever reaches the player.
"""

from __future__ import annotations

import re

# Parenthetical or bracketed meta-notes (e.g., Iris round-4 Turn 29)
_META_PAREN_RE = re.compile(
    r"(?:\(\s*(?:note|system|ooc|engine|meta)\s*[:\-—][^)]*\)|"
    r"\[\s*(?:note|system|ooc|engine|meta)\s*[:\-—][^\]]*\))",
    re.IGNORECASE,
)

# Explicit machinery / recording-status phrases that never belong in player prose
_MACHINERY_PHRASE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "meta-note about recording",
        re.compile(
            r"\b(?:recording\s+(?:a|the|that|this|her|his|their)\s+\w+(?:\s+\w+){0,5}\s+(?:did\s+not|didn't|could\s+not|couldn't)\s+go\s+through|"
            r"(?:was|were|is|are|has\s+been|could\s+not\s+be|couldn't\s+be)\s+(?:not\s+)?recorded\s+(?:by|in|for|as)\s+(?:the\s+)?(?:engine|system|save|log|game|detail)|"
            r"not\s+recorded\s+(?:in|by)\s+(?:the\s+)?(?:engine|system|save|log)|"
            r"cannot\s+record\s+detail|could\s+not\s+record\s+(?:that|this|a)\s+detail)",
            re.IGNORECASE,
        ),
    ),
    (
        "invented-detail / safe-subject rule leak",
        re.compile(
            r"\b(?:invented\s+details?\s+(?:for|must|are\s+limited)|"
            r"limited\s+to\s+safe\s+subjects|"
            r"safe\s+subjects\s+(?:like|only|such\s+as))",
            re.IGNORECASE,
        ),
    ),
    (
        "engine/command machinery leak",
        re.compile(
            r"\b(?:detail\s+add|passerby\s+meet|appointment\s+go|"
            r"press\s+the\s+ask|did\s+not\s+go\s+through\s+as\s+a\s+clear\s+go-ahead|"
            r"costs\s+no\s+scrip\s+and\s+takes\s+five\s+minutes|"
            r"the\s+conditions\s+for\s+(?:it|that\s+action)\s+(?:are|were)\s+no\s+longer\s+met|"
            r"the\s+engine\s+(?:refused|rejected|blocked|recorded|did\s+not|doesn't)|"
            r"prop-\d{3,}|prom-\d{3,}|person-\d+)\b",
            re.IGNORECASE,
        ),
    ),
)

_SENTENCE_MACHINERY_RE = re.compile(
    r"(?:recording\s+[^.!?]{0,80}(?:did\s+not|didn't|could\s+not|couldn't)\s+go\s+through|"
    r"invented\s+details?\s+(?:for|must|are\s+limited)|"
    r"limited\s+to\s+safe\s+subjects|"
    r"cannot\s+record\s+detail|"
    r"was\s+not\s+recorded\s+(?:by|in)\s+(?:the\s+)?(?:engine|system|save|log)|"
    r"the\s+engine\s+(?:refused|rejected|blocked|recorded|did\s+not))",
    re.IGNORECASE,
)


def check_machinery_leak(narration: str) -> str | None:
    """Return a revision reason if `narration` contains any note about engine machinery or recording."""
    text = (narration or "").strip()
    if not text:
        return None
    if _META_PAREN_RE.search(text):
        return "Included a parenthetical/bracketed system note (such as '(Note: ...)') about recording or engine rules."
    for label, pat in _MACHINERY_PHRASE_PATTERNS:
        if pat.search(text):
            return f"Exposed engine machinery to the player ({label})."
    return None


def strip_machinery_notes(narration: str) -> str:
    """Remove any leftover parenthetical/standalone machinery notes while preserving in-character prose."""
    text = (narration or "").strip()
    if not text:
        return text

    # 1. Strip parenthetical or bracketed `(Note: ...)` / `[System: ...]` blocks completely
    cleaned = _META_PAREN_RE.sub("", text)

    # 2. Drop any standalone paragraph or line that is purely a machinery/recording note
    kept_paras: list[str] = []
    for para in re.split(r"\n\s*\n", cleaned):
        p = para.strip()
        if not p:
            continue
        # Filter individual sentences within the paragraph if one sentence is a machinery note
        sents = re.split(r"(?<=[.!?])\s+", p)
        good_sents = [s for s in sents if s.strip() and not _SENTENCE_MACHINERY_RE.search(s)]
        if good_sents:
            kept_paras.append(" ".join(good_sents).strip())

    result = "\n\n".join(kept_paras).strip()
    # Collapse stray whitespace left after parenthetical removal
    result = re.sub(r"[ \t]{2,}", " ", result)
    result = re.sub(r" +([,.!?])", r"\1", result)
    return result or text

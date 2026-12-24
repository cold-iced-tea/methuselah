"""Seventeenth additions Point 6 & Round-5 Fixes 3, 7, Playcheck 3 #4: The machinery is never heard.

Ensures:
  1. No note about what was or was not recorded, invented-detail rules, safe subjects,
     or internal IDs ever reaches the player.
  2. No raw engine error text (`Unknown request`, `Unknown recipient`, `Unknown action`,
     `Blocked by runner`, etc.) ever reaches the player — while preserving the plain
     truthful statement that the action did not happen.
  3. Turns do not end in an unsolicited menu of open jobs or choices when the player
     did not ask what is open.
  4. On a place's `first_visit`, the narration does not falsely tell the player they
     are "back at" or "back in" that place.
"""

from __future__ import annotations

import re
from typing import Any

# Parenthetical or bracketed meta-notes (e.g., Iris round-4 Turn 29)
_META_PAREN_RE = re.compile(
    r"(?:\(\s*(?:note|system|ooc|engine|meta)\s*[:\-—][^)]*\)|"
    r"\[\s*(?:note|system|ooc|engine|meta)\s*[:\-—][^\]]*\))",
    re.IGNORECASE,
)

# Raw engine error text that must NEVER reach the player verbatim
_ENGINE_ERROR_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "raw engine error label",
        re.compile(
            r"\b(?:refused\s+as\s+an?\s+unknown\s+\w+|"
            r"unknown\s+(?:request|recipient|action|person|place|command|job|contract|promise|course|skill|lot|wreck)|"
            r"refusalerror|invalid\s+command|command\s+failed|not\s+a\s+recognized\s+command|"
            r"blocked\s+by\s+runner|missing\s+--\w+|no\s+pending\s+proposal|proposal\s+(?:not\s+found|expired))\b",
            re.IGNORECASE,
        ),
    ),
)

# In-place rewrites for raw engine error text when stripping after retry:
# NEVER deletes the refusal (so the player is never misled into thinking it succeeded!),
# only replaces the system jargon with plain in-world prose.
_ENGINE_ERROR_INPLACE_REWRITES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bit\s+was\s+refused\s+as\s+an?\s+unknown\s+\w+\b", re.IGNORECASE), "it could not be handled here"),
    (re.compile(r"\brefused\s+as\s+an?\s+unknown\s+\w+\b", re.IGNORECASE), "could not be handled here"),
    (re.compile(r"\bunknown\s+request\b", re.IGNORECASE), "nothing here to hand that over to"),
    (re.compile(r"\bunknown\s+recipient\b", re.IGNORECASE), "no one here to take payment"),
    (re.compile(r"\bunknown\s+action\b", re.IGNORECASE), "not something that can be done here"),
    (re.compile(r"\bunknown\s+(?:person|place|command|job|contract|promise|course|skill|lot|wreck)\b", re.IGNORECASE), "not available here"),
    (re.compile(r"\bblocked\s+by\s+runner\b", re.IGNORECASE), "not carried out"),
    (re.compile(r"\brefusalerror\b", re.IGNORECASE), "unable to do that"),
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

# Unsolicited end-of-turn menu / job-list sign-offs (Fault 7)
_PLAYER_ASKED_OPTIONS_RE = re.compile(
    r"\b(?:what(?:'s| is| are)\s+(?:open|available|on\s+offer|next|left|my\s+options|on\s+the\s+board)|"
    r"options|choices|jobs?|shifts?|work\s+open|what\s+can\s+i\s+do|what\s+else)\b",
    re.IGNORECASE,
)
_MENU_ENDING_RE = re.compile(
    r"(?:"
    r"\bstill\s+open\s+(?:beside\s+it|here|for\s+now)\s*[:\-—]|"
    r"\b(?:your\s+)?(?:open\s+)?(?:options|choices)\s+(?:are|include|still\s+open)\s*[:\-—]|"
    r"\byou\s+(?:can|could)\s+(?:either\s+)?[^.!?]{8,90}\s+or\s+[^.!?]{8,90}\s+or\s+[^.!?]{5,90}[.?!]?\s*$|"
    r"(?:^|\n)\s*[-*•]\s+.+\n\s*[-*•]\s+.+\s*$"
    r")",
    re.IGNORECASE,
)


def check_machinery_leak(narration: str) -> str | None:
    """Return a revision reason if `narration` contains engine machinery, recording notes, or raw error labels."""
    text = (narration or "").strip()
    if not text:
        return None
    if _META_PAREN_RE.search(text):
        return "Included a parenthetical/bracketed system note (such as '(Note: ...)') about recording or engine rules."
    for label, pat in _ENGINE_ERROR_PATTERNS:
        if pat.search(text):
            return (
                f"Leaked raw engine error wording ({label}). Translate the refusal into plain, "
                "ordinary in-world prose stating what did not happen and why, without claiming anything succeeded."
            )
    for label, pat in _MACHINERY_PHRASE_PATTERNS:
        if pat.search(text):
            return f"Exposed engine machinery to the player ({label})."
    return None


def check_menu_ending(narration: str, *, player_line: str = "") -> str | None:
    """Flag turns that end in an unsolicited menu of open jobs or choices when the player did not ask for options."""
    text = (narration or "").strip()
    if not text:
        return None
    if _PLAYER_ASKED_OPTIONS_RE.search(player_line or ""):
        return None
    # Inspect the last paragraph / trailing 360 chars
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    tail = paras[-1] if paras else text
    if _MENU_ENDING_RE.search(tail):
        return (
            "Ended the turn with an unsolicited menu of jobs or options. Drop the trailing choice list "
            "and end cleanly on the scene beat or the resident's last line."
        )
    return None


def check_first_visit_back_error(narration: str, *, scene_json: dict[str, Any] | None = None) -> str | None:
    """Flag saying 'back at/in <place>' when `scene.place.first_visit` is True."""
    text = (narration or "").strip()
    if not text or not isinstance(scene_json, dict):
        return None
    place = scene_json.get("place")
    if not isinstance(place, dict) or not place.get("first_visit"):
        return None
    pname = str(place.get("name") or "").strip()
    if not pname:
        return None
    # Match "back at/in/to [the] <place name>" (or short trailing segment like "Deck 3" / "Hiring Hall")
    candidates = [pname]
    if "," in pname:
        candidates.append(pname.split(",")[-1].strip())
    for cand in candidates:
        if len(cand) < 4:
            continue
        pat = re.compile(
            r"\b(?:back\s+(?:at|in|to|on)|return(?:ed|ing|s)?\s+to)\s+(?:the\s+)?"
            + re.escape(cand),
            re.IGNORECASE,
        )
        if pat.search(text):
            return (
                f"Wrote 'back at/in {cand}' on the player's FIRST visit (`scene.place.first_visit` is true). "
                "Describe arriving there for the first time without saying 'back'."
            )
    return None


def strip_machinery_notes(narration: str) -> str:
    """Remove any leftover machinery notes and translate raw engine error labels without erasing refusals."""
    text = (narration or "").strip()
    if not text:
        return text

    # 1. Strip parenthetical or bracketed `(Note: ...)` / `[System: ...]` blocks completely
    cleaned = _META_PAREN_RE.sub("", text)

    # 2. Rewrite any raw engine error labels in-place so the truthful refusal remains intact
    for pat, repl in _ENGINE_ERROR_INPLACE_REWRITES:
        cleaned = pat.sub(repl, cleaned)

    # 3. Drop any standalone sentence that is purely a machinery/recording meta-note
    kept_paras: list[str] = []
    for para in re.split(r"\n\s*\n", cleaned):
        p = para.strip()
        if not p:
            continue
        sents = re.split(r"(?<=[.!?])\s+", p)
        good_sents = [s for s in sents if s.strip() and not _SENTENCE_MACHINERY_RE.search(s)]
        if good_sents:
            kept_paras.append(" ".join(good_sents).strip())

    result = "\n\n".join(kept_paras).strip()
    result = re.sub(r"[ \t]{2,}", " ", result)
    result = re.sub(r" +([,.!?])", r"\1", result)
    return result or text

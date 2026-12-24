#!/usr/bin/env python3
"""Interactive and one-shot AI storyteller runner for Methuselah.

Usage:
    python3 tools/play.py --save game.db --new --seed 1 --player "Ada"
    python3 tools/play.py --save game.db
    python3 tools/play.py --save game.db --say "I ask the woman behind the kettle for work."
    python3 tools/play.py --save game.db --resume --say "Where am I?"

Design invariants:
- Always uses a `--sealed` save (creates sealed saves on `--new`, verifies sealed on resume).
- Model runs via the shared isolated `call_agy` wrapper (empty dir, zero tools, no files/MCP).
- Trimmed `docs/storyteller.md` is loaded dynamically from the repository each run.
- Chat memory is strictly bounded to the last `chat_window` exchanges of the active session;
  resuming starts fresh chat memory and supplies `recap`, relying on the save (`recap`, `history`,
  `why`) for everything older.
- Runner enforces confirmation rules for prices, long stretches of time, and risks, and always
  replaces `--by-player` with the player's real verbatim line.
- Every turn takes a pre-turn backup and rolls back cleanly on model failure or malformed output,
  and logs full storyteller inputs, command outputs, timing, and token counts beside the save.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from methuselah.clock import parse_duration_seconds  # noqa: E402
from tools.runtime.bridge import EngineBridge  # noqa: E402
from tools.runtime.models import (  # noqa: E402
    SCRATCH_ROOT,
    ModelResponse,
    call_agy,
    extract_json_object,
)


DEFAULT_MODEL = "gemini-helium-high"
DEFAULT_CHAT_WINDOW = 6
MAX_COMMAND_ROUNDS = 4
MAX_COMMANDS_PER_ROUND = 4
LONG_TIME_MINUTES = 30
LONG_WAIT_SECONDS = 3600
RESUME_GAP_SECONDS = 1800  # 30 minutes between --say turns implies a resumed session

ModelCallable = Callable[[str, str], ModelResponse]


# ---------------------------------------------------------------------------
# Trimmed docs/storyteller.md loader
# ---------------------------------------------------------------------------

_DROP_H2_PREFIXES = (
    "starting a sealed campaign",
    "backing up, checking, and unsealing a save",
    "short example exchange",
)

_DROP_H3_PREFIXES = (
    "examples a narrator really needs",
    "worked example",
)

_SHELL_BLOCK_RE = re.compile(r"```sh\n.*?```\n?", flags=re.DOTALL)


def load_trimmed_storyteller_guide(guide_path: Path | None = None) -> str:
    """Read docs/storyteller.md and trim setup/admin/verbose-example sections."""
    path = guide_path or (REPO_ROOT / "docs" / "storyteller.md")
    raw = path.read_text(encoding="utf-8")

    out_lines: list[str] = []
    skip_h2 = False
    skip_h3 = False

    for line in raw.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip().lower()
            skip_h2 = any(heading.startswith(p) for p in _DROP_H2_PREFIXES)
            skip_h3 = False
            if not skip_h2:
                out_lines.append(line)
            continue
        if line.startswith("### "):
            if skip_h2:
                continue
            heading = line[4:].strip().lower()
            skip_h3 = any(heading.startswith(p) for p in _DROP_H3_PREFIXES)
            if not skip_h3:
                out_lines.append(line)
            continue
        if skip_h2 or skip_h3:
            continue
        out_lines.append(line)

    trimmed = "\n".join(out_lines)
    # Remove shell command examples (the runner takes JSON command arrays, not shell commands).
    trimmed = _SHELL_BLOCK_RE.sub("", trimmed)
    trimmed = re.sub(r"\n{3,}", "\n\n", trimmed).strip()
    return trimmed


# ---------------------------------------------------------------------------
# Runner-side approval & --by-player enforcement
# ---------------------------------------------------------------------------

_RISKY_ACTION_TYPES = frozenset({
    "contract_offer",
    "contract_sign",
    "heir_name",
    "tell",
    "promise_add",
    "unseal",
})

_RISKY_ATTEMPT_ACTS = frozenset({
    "steal",
    "damage",
    "hurt",
    "die",
    "pay",
    "give",
    "tell",
    "ask",
})

_RISKY_ACT_KEYWORDS_RE = re.compile(
    r"\b("
    r"report|file|sign|offer|cancel|warn|publish|disclose|steal|damage|hurt|kill|"
    r"bribe|loan|audit|ethics|name-source|protect-source|mediate|charter|correction"
    r")\b",
    flags=re.IGNORECASE,
)

_NON_REFUSAL_IDIOM_RES: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bno\s+(?:fee|charge|cost|scrip|money|upfront|problem|worries|doubt|rush|hurry|"
        r"need\s+to\s+wait|time\s+spent|time\s+lost)\b",
        flags=re.IGNORECASE,
    ),
    re.compile(r"\b(?:i'm|i\s+am)\s+not\s+asking\s+(?:you\s+)?to\b[^.!?;]*", flags=re.IGNORECASE),
    re.compile(
        r"\byou\s+(?:don't|do\s+not|won't|will\s+not)\s+(?:hold|have|own|need|keep|stamp|mind|lose)\b",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:can|will|'ll)\s+wait\s+(?:for|at|by|here|there|until|till)\b[^.!?;]*",
        flags=re.IGNORECASE,
    ),
    re.compile(r"\bnot\s+on\s+[^.!?;,]+", flags=re.IGNORECASE),
)

_REFUSAL_OR_HEDGE_RE = re.compile(
    r"(?:"
    r"(?:^|[.!?;,]\s*)(?:no|nope|nah)\b|"
    r"\b(?:never\s*mind|forget\s+it|not\s+yet|not\s+now|hold\s+on|hold\s+off|"
    r"wait\s+a\s+(?:sec|second|minute|moment)|cancel|decline|"
    r"pass\s+on\s+(?:it|that|this|the)|skip\s+(?:it|that|this|the)|"
    r"maybe\s+later|let\s+me\s+think|i'll\s+think|thinking\s+about|considering|"
    r"what\s+if|suppose|hypothetically|instead|refuse)\b|"
    r"\b(?:i\s+)?(?:don't|do\s+not|won't|will\s+not)\s+"
    r"(?:want|need|do|take|pay|buy|sign|confirm|put|pull|file|report|offer|start|go|proceed|agree)\b"
    r")",
    flags=re.IGNORECASE,
)


def _line_refuses_or_hedges(line: str) -> bool:
    """Return True when the player's line declines, cancels, or hedges on the action (ignoring idioms like 'no fee')."""
    cleaned = (line or "").strip()
    if not cleaned:
        return False
    for pat in _NON_REFUSAL_IDIOM_RES:
        cleaned = pat.sub(" ", cleaned)
    return bool(_REFUSAL_OR_HEDGE_RE.search(cleaned))

_QUESTION_START_RE = re.compile(
    r"^\s*(?:"
    r"what|who|where|when|why|how|is|are|was|were|can|could|would|should|"
    r"do|does|did|have|has|will|tell\s+me|ask|wonder|curious|explain"
    r")\b",
    flags=re.IGNORECASE,
)

_AFFIRMATIVE_RE = re.compile(
    r"\b("
    r"yes|yeah|yep|yup|sure|ok|okay|alright|all\s+right|fine|deal|agreed|agree|"
    r"confirm|accept|go\s+ahead|do\s+it|go\s+for\s+it|proceed|sounds\s+good|"
    r"count\s+me\s+in|let's\s+do\s+it|sign\s+me\s+(?:up|on)|put\s+me\s+(?:down|on)|i'm\s+in|"
    r"stepping\s+out|heading\s+out|on\s+my\s+way|going\s+now|"
    r"put\s+(?:the\s+|that\s+|it\s+)?(?:[\w-]+\s+){0,2}through|pull\s+(?:the|it)|start\s+the\s+search|"
    r"both|all\s+three|pass\s+(?:both|all\s+three)|warn\s+(?:him|her|them)|"
    r"i\s+(?:want|would\s+like)\s+to\s+(?:buy|pay|tell|warn|take|do|help|fetch|grab|run|get)|"
    r"i(?:'ll|\s+will)?\s+(?:take|work|pay|buy|order|sign|do|offer|give|tell|name|file|report|promise|extend|book|rent|warn|fetch|grab|drop|bring|pick\s+up)|"
    r"take\s+(?:it|the)|pay\s+(?:it|the|her|him|them|\d)|buy\s+(?:it|a|the|him|her|them)|"
    r"get\s+(?:him|her|them)\s+a\s+(?:bowl|cup|tea|meal)|"
    r"sign\s+(?:it|the|on)|file\s+it|report\s+it|tell\s+(?:her|him|them)|"
    r"hand\s+over|slide\s+\d+|give\s+(?:her|him|them)"
    r")\b",
    flags=re.IGNORECASE,
)

_COMMIT_VERBS_BY_ACTION: dict[str, re.Pattern[str]] = {
    "pay": re.compile(
        r"\b(pay|buy|order|put\s+(?:the\s+|that\s+|it\s+)?(?:[\w-]+\s+){0,2}through|go\s+ahead|"
        r"get\s+(?:a\s+)?(?:bowl|cup|tea)|have\s+(?:a\s+)?(?:bowl|cup|tea)|bowl\s+of\s+noodles|"
        r"grab\s+(?:a\s+)?(?:bowl|cup|tea)|rent|extend|renew|book|hand\s+over|slide|give|settle|cover|deal|agreed|yes|yeah|sure|ok|okay)\b",
        flags=re.IGNORECASE,
    ),
    "job_take": re.compile(
        r"\b(take|accept|sign\s+(?:me\s+)?(?:on|up)|put\s+me\s+(?:down|on)|count\s+me\s+in|"
        r"start\s+the\s+(?:shift|job)|work\s+the\s+(?:shift|job)|do\s+the\s+(?:shift|parcel|delivery|job)|"
        r"i(?:'ll|\s+will)\s+(?:take|do|work|run)|run\s+the\s+parcel|deliver\s+the\s+parcel)\b",
        flags=re.IGNORECASE,
    ),
    "contract_offer": re.compile(r"\b(offer|propose|put\s+in|escrow|lend)\b", flags=re.IGNORECASE),
    "contract_sign": re.compile(r"\b(sign|accept|execute)\b", flags=re.IGNORECASE),
    "heir_name": re.compile(r"\b(name|register|declare|make)\b", flags=re.IGNORECASE),
    "tell": re.compile(r"\b(tell|share|disclose|show|hand\s+over|give)\b", flags=re.IGNORECASE),
    "promise_add": re.compile(r"\b(promise|swear|commit|give\s+my\s+word)\b", flags=re.IGNORECASE),
    "request_do": re.compile(
        r"\b(do\s+it|take|accept|help|find|bring|grab|fetch|look\s+for|deal|sure|yes|yeah|ok|okay|"
        r"stepping\s+out|heading\s+out|on\s+my\s+way|going\s+now|head\s+back|drop\s+(?:these|them|it|off)|"
        r"buy\s+a\s+pack|pick(?:ing)?\s+up|deliver|go\s+ahead|put\s+(?:it|that)\s+through|"
        r"(?:i(?:'ll|\s+will)|let\s+me)\s+(?:do|help|grab|get|find|look|run|fetch|bring|buy|drop|pick))\b",
        flags=re.IGNORECASE,
    ),
}

_WAIT_INTENT_RE = re.compile(
    r"\b("
    r"wait|sleep|rest|nap|stay|pass\s+(?:the\s+)?time|kill\s+time|sit\s+out|"
    r"until|till|morning|afternoon|evening|night|midnight|noon|dawn|tomorrow|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"\d+\s*(?:h|hr|hrs|hour|hours|d|day|days|w|wk|wks|week|weeks)|"
    r"(?:an?|one|two|three|four|five|six|several)\s+(?:hour|hours|day|days|week|weeks)"
    r")\b",
    flags=re.IGNORECASE,
)

_WORK_INTENT_RE = re.compile(
    r"\b("
    r"work|shift|clock\s+in|start\s+(?:the\s+)?(?:shift|work|job|clock|tagging|sorting|scrubbing|loading|washing|on\s+the)|"
    r"finish\s+(?:the\s+)?(?:shift|work|job)|continue\s+(?:the\s+)?(?:shift|work|job)|"
    r"keep\s+working|do\s+(?:the\s+)?shift|get\s+to\s+work|get\s+started|"
    r"put\s+me\s+on\s+it|ready\s+when\s+you\s+are|where\s+do\s+you\s+want\s+me|"
    r"i(?:'ll|\s+will)\s+take\s+(?:the\s+)?(?:four|two|three|one|\d+)(?:[\s-]hour)?|"
    r"step\s+behind\s+the\s+counter|pull\s+on\b[^.?!]{0,30}\bgloves|knocking\s+the\s+dust|"
    r"scrub|sort|sweep|load|tag(?:ging)?\s+(?:the\s+)?(?:nearest\s+)?crates?|tend\s+the\s+counter|"
    r"yes|yeah|sure|ok|okay|go\s+ahead|do\s+it|proceed|let'?s\s+go"
    r")\b",
    flags=re.IGNORECASE,
)

_WORK_DEFER_RE = re.compile(
    r"\b(?:when\s+can\s+i\s+start|start\s+later|not\s+now|not\s+yet|hold\s+off|maybe\s+later|don'?t\s+start)\b",
    flags=re.IGNORECASE,
)

_QUIT_INTENT_RE = re.compile(
    r"\b(quit|leave\s+(?:the\s+)?job|drop\s+(?:the\s+)?job|resign|walk\s+off|stop\s+working|give\s+up\s+the\s+job)\b",
    flags=re.IGNORECASE,
)

_CANCEL_CONTRACT_RE = re.compile(
    r"\b(cancel|withdraw|pull\s+back|rescind|revoke|call\s+off)\b",
    flags=re.IGNORECASE,
)


def rewrite_by_player(argv: list[str], player_line: str) -> tuple[list[str], bool]:
    """Strip any model-written --by-player and inject the real verbatim player line."""
    if not argv or argv[0] not in ("confirm", "decline"):
        return list(argv), False

    out: list[str] = []
    replaced = False
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--by-player":
            replaced = True
            i += 2  # skip flag and its value
            continue
        if tok.startswith("--by-player="):
            replaced = True
            i += 1
            continue
        out.append(tok)
        i += 1
    out.extend(["--by-player", player_line])
    return out, replaced


def _parse_money_from_summary(summary: str) -> int:
    m = re.search(r"(\d[\d,]*)\s*scrip", summary or "", flags=re.IGNORECASE)
    if not m:
        return 0
    try:
        return int(m.group(1).replace(",", ""))
    except ValueError:
        return 0


def _parse_minutes_from_summary(summary: str) -> int:
    s = summary or ""
    m_h = re.search(r"(\d+)\s*(?:h|hr|hrs|hour|hours)\b", s, flags=re.IGNORECASE)
    if m_h:
        return int(m_h.group(1)) * 60
    m_m = re.search(r"(\d+)\s*(?:m|min|mins|minute|minutes)\b", s, flags=re.IGNORECASE)
    if m_m:
        return int(m_m.group(1))
    return 0


def classify_proposal_stakes(proposal: dict[str, Any]) -> dict[str, Any]:
    """Classify price, pay, time, and risk of a proposal from runner metadata or scene summary."""
    action = str(proposal.get("action") or "")
    summary = str(proposal.get("summary") or "")
    cost = proposal.get("cost") if isinstance(proposal.get("cost"), dict) else {}
    notice = str(proposal.get("notice") or "").strip()
    acts = proposal.get("acts") if isinstance(proposal.get("acts"), list) else None

    money = int(cost.get("money") or 0)
    minutes = int(cost.get("minutes") or 0)
    if not cost:
        if action != "job_take":
            money = _parse_money_from_summary(summary)
        minutes = _parse_minutes_from_summary(summary)

    pay_scrip = 0
    if action == "job_take":
        pay_scrip = int(proposal.get("pay") or 0) or _parse_money_from_summary(summary)

    has_price = money > 0
    has_pay = pay_scrip > 0
    has_long_time = minutes >= LONG_TIME_MINUTES

    risk_reasons: list[str] = []
    if notice:
        risk_reasons.append("engine notice/warning present")
    if action in _RISKY_ACTION_TYPES:
        risk_reasons.append(f"binding or sensitive action '{action}'")
    if action == "attempt":
        if acts is None:
            risk_reasons.append("improvised attempt")
        else:
            for item in acts:
                if isinstance(item, dict) and str(item.get("act") or "").lower() in _RISKY_ATTEMPT_ACTS:
                    risk_reasons.append(f"improvised '{item.get('act')}' act")
                    break
    if action == "act":
        act_id = str(proposal.get("action_id") or "")
        if act_id != "warn-applicant" and _RISKY_ACT_KEYWORDS_RE.search(f"{act_id} {summary}"):
            risk_reasons.append("consequential situation action")
    if action == "job_take" and minutes >= 60:
        risk_reasons.append("multi-hour work commitment")

    has_risk = bool(risk_reasons)
    needs_agreement = has_price or has_pay or has_long_time or has_risk

    # Actions that MUST always be confirmed on a separate turn after being shown to the player
    reveal_source = proposal.get("reveal_source")
    tell_exposes_source = action == "tell" and (reveal_source is True or reveal_source is None)
    always_wait_turn = (
        action in ("contract_offer", "contract_sign", "heir_name", "promise_add", "unseal")
        or tell_exposes_source
        or (action == "attempt" and needs_agreement)
        or (action == "act" and has_risk)
    )

    return {
        "action": action,
        "money": money,
        "pay_scrip": pay_scrip,
        "minutes": minutes,
        "has_price": has_price,
        "has_pay": has_pay,
        "has_long_time": has_long_time,
        "has_risk": has_risk,
        "risk_reasons": risk_reasons,
        "needs_agreement": needs_agreement,
        "always_wait_turn": always_wait_turn,
    }


def _number_mentioned(text: str, value: int) -> bool:
    if value <= 0:
        return True
    plain = str(value)
    comma = f"{value:,}"
    pattern = rf"(?<!\d)(?:{re.escape(plain)}|{re.escape(comma)})(?!\d)"
    if re.search(pattern, text):
        return True
    words = {v: k for k, v in _WORD_TO_INT.items()}
    w = words.get(value)
    if w and re.search(rf"\b{re.escape(w).replace(r'\-', r'[-\s]+')}\b", text, flags=re.IGNORECASE):
        return True
    return False


_WORD_TO_INT: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "fourteen": 14,
    "fifteen": 15,
    "twenty": 20,
    "twenty-five": 25,
    "thirty": 30,
    "thirty-five": 35,
    "forty": 40,
    "forty-five": 45,
    "fifty": 50,
    "sixty": 60,
}


def _duration_mentioned(text: str, minutes: int) -> bool:
    if minutes <= 0:
        return True
    low = text.lower()
    words = {v: k for k, v in _WORD_TO_INT.items()}
    if minutes % 60 == 0:
        hours = minutes // 60
        w = words.get(hours)
        if re.search(rf"\b{hours}\s*(?:-?\s*)?(?:h|hr|hrs|hour|hours)\b", low):
            return True
        if w and re.search(rf"\b{w}\s*(?:-?\s*)?(?:hour|hours)\b", low):
            return True
        if hours >= 24 and hours % 24 == 0:
            days = hours // 24
            w_d = words.get(days)
            if re.search(rf"\b{days}\s*(?:-?\s*)?(?:d|day|days)\b", low):
                return True
            if w_d and re.search(rf"\b{w_d}\s*(?:-?\s*)?(?:day|days)\b", low):
                return True
        if hours >= 24 * 7 and hours % (24 * 7) == 0:
            weeks = hours // (24 * 7)
            w_w = words.get(weeks)
            if re.search(rf"\b{weeks}\s*(?:-?\s*)?(?:w|wk|wks|week|weeks)\b", low):
                return True
            if w_w and re.search(rf"\b{w_w}\s*(?:-?\s*)?(?:week|weeks)\b", low):
                return True
    if re.search(rf"\b{minutes}\s*(?:-?\s*)?(?:m|min|mins|minute|minutes)\b", low):
        return True
    w_m = words.get(minutes)
    if w_m and re.search(rf"\b{re.escape(w_m).replace(r'\-', r'[-\s]+')}\s*(?:min|mins|minute|minutes)\b", low):
        return True
    return False


_BALANCE_PHRASE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:taking\s+you\s+from\s+\d[\d,]*\s*scrip\s+down\s+to|bringing\s+you\s+to|"
        r"brings?\s+(?:your\s+balance\s+to|you\s+to)|puts?\s+you\s+at|"
        r"leaving(?:\s+you)?|leaves?\s+(?:me|you)|balance(?:\s+of|:)?)\s+"
        r"(?:\d[\d,]*|[a-z]+(?:-[a-z]+)?)\s*(?:scrip\b)?",
        flags=re.IGNORECASE,
    ),
    re.compile(r"\b\d[\d,]*\s*scrip\s+(?:on\s+hand|left|remaining)\b", flags=re.IGNORECASE),
)


def _strip_balance_phrases(text: str) -> str:
    cleaned = text or ""
    for pat in _BALANCE_PHRASE_RES:
        cleaned = pat.sub(" ", cleaned)
    return cleaned


def _extract_explicit_scrip_amounts(text: str, *, exclude_balances: bool = True) -> list[int]:
    """Extract explicit scrip amounts stated in a line (digits AND word numbers, excluding balances)."""
    scope = _strip_balance_phrases(text) if exclude_balances else (text or "")
    found: list[int] = []
    for m in re.finditer(r"(?<!\d)(\d[\d,]*)\s*scrip\b", scope, flags=re.IGNORECASE):
        try:
            found.append(int(m.group(1).replace(",", "")))
        except ValueError:
            pass
    word_pat = "|".join(sorted((re.escape(w).replace(r"\-", r"[-\s]+") for w in _WORD_TO_INT), key=len, reverse=True))
    for m in re.finditer(rf"\b({word_pat})\s+scrip\b", scope, flags=re.IGNORECASE):
        tok = re.sub(r"\s+", "-", m.group(1).lower())
        val = _WORD_TO_INT.get(tok, 0)
        if val > 0:
            found.append(val)
    for m in re.finditer(
        r"\bfor\s+(\d[\d,]*)(?!\s*(?:h|hr|hrs|hour|hours|m|min|mins|minute|minutes|d|day|days|w|wk|wks|week|weeks|night|nights))\b",
        scope,
        flags=re.IGNORECASE,
    ):
        try:
            found.append(int(m.group(1).replace(",", "")))
        except ValueError:
            pass
    return found


def _extract_explicit_durations_minutes(text: str) -> list[int]:
    """Extract explicit durations in minutes from a line (e.g. '2-hour', 'forty-five minutes', '9 weeks')."""
    low = text.lower()
    found: list[int] = []
    num_pat = (
        r"(\d+|forty[-\s]+five|thirty[-\s]+five|twenty[-\s]+five|"
        r"sixty|fifty|forty|thirty|twenty|fifteen|fourteen|twelve|eleven|"
        r"ten|nine|eight|seven|six|five|four|three|two|one)"
    )
    unit_mult = [
        (r"(?:w|wk|wks|week|weeks)", 7 * 24 * 60),
        (r"(?:d|day|days)", 24 * 60),
        (r"(?:h|hr|hrs|hour|hours)", 60),
        (r"(?:m|min|mins|minute|minutes)", 1),
    ]
    for u_pat, mult in unit_mult:
        for m in re.finditer(rf"\b{num_pat}\s*(?:-?\s*)?{u_pat}\b", low):
            tok = re.sub(r"\s+", "-", m.group(1))
            val = int(tok) if tok.isdigit() else _WORD_TO_INT.get(tok, 0)
            if val > 0:
                found.append(val * mult)
    return found


def _subject_keywords_for_proposal(proposal: dict[str, Any]) -> list[str]:
    """Return distinctive phrases identifying what a proposal is about for changed-term checks."""
    action = str(proposal.get("action") or "")
    summary = str(proposal.get("summary") or "")
    title = str(proposal.get("title") or "")
    kws: list[str] = []
    if action == "job_take":
        raw_title = title
        if not raw_title:
            m = re.search(r"'([^']+)'", summary)
            if m:
                raw_title = m.group(1)
        if raw_title:
            cleaned = re.sub(
                r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s*-?\s*(?:hour|hours|day|days|week|weeks)\b",
                "",
                raw_title,
                flags=re.IGNORECASE,
            ).strip()
            if len(cleaned) >= 4:
                kws.append(cleaned.lower())
        jid = str(proposal.get("job_id") or "").replace("-", " ").strip().lower()
        if len(jid) >= 4 and jid not in kws:
            kws.append(jid)
    elif action == "pay":
        m = re.search(r"for:\s*(.+)$", summary, flags=re.IGNORECASE)
        if m:
            reason = m.group(1).strip().lower()
            for token in ("noodle", "bowl", "bunk", "night", "tab", "slate", "meal", "tea", "broth"):
                if token in reason:
                    kws.append(token)
    return kws


def _latest_relevant_narration_changed_terms(
    proposal: dict[str, Any],
    *,
    expected_scrip: int,
    expected_minutes: int,
    prior_narrations: list[str] | None,
) -> str | None:
    """Detect when a more recent narration quoted different terms than the proposal."""
    if not prior_narrations:
        return None
    kws = _subject_keywords_for_proposal(proposal)
    if not kws:
        return None

    for text in reversed(prior_narrations):
        low = text.lower()
        if not any(kw in low for kw in kws):
            continue
        # Isolate the sentence(s) mentioning the subject when possible
        relevant_sents = [
            seg.strip()
            for seg in re.split(r"[.!?\n;]+", text)
            if seg.strip() and any(kw in seg.lower() for kw in kws)
        ]
        scope = " ".join(relevant_sents) if relevant_sents else text

        if expected_scrip > 0:
            if not _number_mentioned(_strip_balance_phrases(scope), expected_scrip):
                mentioned_scrip = _extract_explicit_scrip_amounts(scope, exclude_balances=True)
                if mentioned_scrip and expected_scrip not in mentioned_scrip:
                    return (
                        f"Earlier narration quoted a different scrip amount ({mentioned_scrip[-1]} scrip) "
                        f"than this proposal ({expected_scrip} scrip)."
                    )
        if expected_minutes >= LONG_TIME_MINUTES:
            mentioned_durs = _extract_explicit_durations_minutes(scope)
            if mentioned_durs and expected_minutes not in mentioned_durs:
                return (
                    f"Earlier narration quoted a different duration ({mentioned_durs[-1]} min) "
                    f"than this proposal ({expected_minutes} min)."
                )
        if proposal.get("action") == "job_take" and proposal.get("includes_meal") is False:
            if re.search(r"\b(?:plus\s+a\s+meal|includes\s+a\s+meal|with\s+a\s+meal)\b", scope, flags=re.IGNORECASE):
                return "Earlier narration included a meal, which is no longer part of this offer."
        # Found the most recent narration covering this subject and its terms match
        return None
    return None


def _is_question_without_agreement(player_line: str) -> bool:
    line = player_line.strip()
    if not line:
        return True
    # A clear wish or consent anywhere outside a pure question counts as agreement (Part 4: one yes is enough).
    if _AFFIRMATIVE_RE.search(line):
        # If the entire line is a single question ("Can I take the shift?"), keep it a question.
        sentences = [s.strip() for s in re.split(r"[.!?\n]+", line) if s.strip()]
        non_q_parts = [seg.strip() for seg in re.split(r"[.!\n]+", line) if seg.strip() and "?" not in seg]
        if non_q_parts and any(_AFFIRMATIVE_RE.search(seg) for seg in non_q_parts):
            return False
        if len(sentences) >= 2 and "?" in line:
            after_q = line.rsplit("?", 1)[1].strip()
            if after_q and _AFFIRMATIVE_RE.search(after_q):
                return False
    has_question = line.endswith("?") or bool(_QUESTION_START_RE.search(line))
    if not has_question:
        return False
    if "?" in line:
        after_q = line.rsplit("?", 1)[1].strip()
        if after_q and _AFFIRMATIVE_RE.search(after_q):
            return False
        before_first_q = line.split("?", 1)[0]
        pre_sentences = [s.strip() for s in re.split(r"[.!\n]+", before_first_q) if s.strip()]
        if len(pre_sentences) >= 2 and any(_AFFIRMATIVE_RE.search(s) for s in pre_sentences[:-1]):
            return False
        return True
    return not bool(_AFFIRMATIVE_RE.search(line))


def check_confirm_allowed(
    proposal: dict[str, Any] | None,
    player_line: str,
    *,
    created_this_turn: bool,
    prior_context_text: str,
    prior_narrations: list[str] | None = None,
) -> tuple[bool, str]:
    """Enforce that costly, lengthy, or risky proposals require the player's own agreement.

    If the player was already shown all terms (in the opening or any earlier narration)
    and now clearly agrees without conflicting or changed terms, same-turn propose+confirm
    is allowed. Ask again only for a term not yet shown or one that has changed.
    """
    line = (player_line or "").strip()
    if not line:
        return False, "Empty player line cannot confirm a proposal."

    if proposal is None:
        # Unknown proposal metadata: require explicit affirmative agreement from the player.
        if _line_refuses_or_hedges(line) or _is_question_without_agreement(line):
            return False, "Player's line did not clearly agree to confirm this pending proposal."
        if not _AFFIRMATIVE_RE.search(line):
            return False, "Player's line did not clearly agree to confirm this pending proposal."
        return True, "ok"

    stakes = classify_proposal_stakes(proposal)
    action = stakes["action"]
    money = stakes["money"]
    pay_scrip = stakes["pay_scrip"]
    minutes = stakes["minutes"]

    # Always block if the player explicitly refused, negated, or hedged (ignoring harmless idioms like 'no fee')
    if _line_refuses_or_hedges(line):
        return (
            False,
            "Player's line declines, negates, hedges, or asks to wait. Do not confirm; present the situation or decline if asked.",
        )

    # Rule 2: A free, short, non-risky act needs no confirmation question at all.
    if not stakes["needs_agreement"]:
        return True, "ok"

    if _is_question_without_agreement(line):
        return (
            False,
            "Player's line asks a question rather than agreeing to this commitment. "
            "State the exact price, time, and risk plainly and wait for their answer.",
        )

    if not created_this_turn:
        # Pending from an earlier turn: require clear agreement (verbal OR action-specific start phrase)
        verb_re = _COMMIT_VERBS_BY_ACTION.get(action)
        agreed = (
            bool(_AFFIRMATIVE_RE.search(line))
            or bool(verb_re and verb_re.search(line))
            or (action == "job_take" and bool(_WORK_INTENT_RE.search(line)) and not bool(_WORK_DEFER_RE.search(line)))
        )
        if not agreed:
            return (
                False,
                "Player's line did not clearly agree to this pending proposal "
                f"({proposal.get('summary', action)}). Leave it pending or ask plainly.",
            )
        return True, "ok"

    # Created on THIS SAME turn: allow one-go confirm iff the player clearly agrees
    # and every term was already shown and unchanged.
    if stakes["always_wait_turn"]:
        reasons = ", ".join(stakes["risk_reasons"]) or action
        return (
            False,
            f"This proposal carries risk or binding terms ({reasons}) and was just created this turn. "
            "State the terms, price, time, and risk plainly to the player and wait for their reply before confirming.",
        )

    verb_re = _COMMIT_VERBS_BY_ACTION.get(action)
    has_commit = bool(verb_re.search(line)) if verb_re else bool(_AFFIRMATIVE_RE.search(line))
    if not has_commit:
        return (
            False,
            f"Player's line did not explicitly commit to '{proposal.get('summary', action)}'. "
            "Quote the exact price, duration, and risk plainly and wait for their agreement.",
        )

    expected_scrip = money if stakes["has_price"] else pay_scrip
    valid_scrip_amounts = {expected_scrip} if expected_scrip > 0 else set()
    if action == "request_do":
        rew = proposal.get("reward") if isinstance(proposal.get("reward"), dict) else {}
        if int(rew.get("money") or 0) > 0:
            valid_scrip_amounts.add(int(rew["money"]))
        m_rew = re.search(r"pays\s+(\d[\d,]*)\s*scrip", str(proposal.get("summary") or ""), flags=re.IGNORECASE)
        if m_rew:
            valid_scrip_amounts.add(int(m_rew.group(1).replace(",", "")))
    # Check if the player's own line names a conflicting scrip amount or duration (ignoring balance figures)
    line_scrip: list[int] = []
    if expected_scrip > 0:
        line_scrip = _extract_explicit_scrip_amounts(line, exclude_balances=True)
        if line_scrip and not (set(line_scrip) & valid_scrip_amounts):
            return (
                False,
                f"The player stated {line_scrip[-1]} scrip, but this proposal is for {expected_scrip} scrip. "
                f"Clarify the actual {expected_scrip} scrip term and wait for their confirmation.",
            )
    line_durs: list[int] = []
    if stakes["has_long_time"]:
        line_durs = _extract_explicit_durations_minutes(line)
        if line_durs and minutes not in line_durs:
            return (
                False,
                f"The player stated a different duration ({line_durs[-1]} min) than this proposal ({minutes} min). "
                "Clarify the actual duration and wait for their confirmation.",
            )

    # Check if the most recent relevant narration quoted changed terms (skip scrip mismatch when the
    # player explicitly stated the exact actual proposal scrip in their own confirmation line).
    changed_reason = _latest_relevant_narration_changed_terms(
        proposal,
        expected_scrip=(0 if (expected_scrip > 0 and expected_scrip in line_scrip) else expected_scrip),
        expected_minutes=(0 if (stakes["has_long_time"] and minutes in line_durs) else minutes),
        prior_narrations=prior_narrations,
    )
    if changed_reason:
        return (
            False,
            f"{changed_reason} State the updated terms plainly and wait for the player's reply.",
        )

    combined_known = f"{prior_context_text}\n{line}"
    if stakes["has_price"]:
        if not _number_mentioned(combined_known, money):
            return (
                False,
                f"The exact price ({money} scrip) has not been stated to the player yet (or has changed). "
                f"Tell them it costs {money} scrip and wait for their answer.",
            )

    if stakes["has_pay"]:
        if not _number_mentioned(combined_known, pay_scrip):
            return (
                False,
                f"The exact pay ({pay_scrip} scrip) has not been stated to the player yet (or has changed). "
                f"State the pay ({pay_scrip} scrip), hours, and terms plainly and wait for their answer.",
            )

    if stakes["has_long_time"]:
        if not _duration_mentioned(combined_known, minutes):
            return (
                False,
                f"This takes {minutes} minutes and the player has not heard that duration yet (or it changed). "
                "State the time commitment (and that other clocks keep advancing) and wait for their reply.",
            )

    return True, "ok"


def check_direct_command_allowed(argv: list[str], player_line: str) -> tuple[bool, str]:
    """Guard non-proposal commands that spend hours or cancel commitments without asking."""
    if not argv:
        return True, "ok"
    sub = argv[0]
    line = (player_line or "").strip()

    if sub in ("wait", "advance") and len(argv) >= 2:
        dur_spec = " ".join(tok for tok in argv[1:] if not tok.startswith("-"))
        try:
            secs = parse_duration_seconds(dur_spec)
        except Exception:
            secs = 0
        if secs >= LONG_WAIT_SECONDS and not _WAIT_INTENT_RE.search(line):
            return (
                False,
                f"Blocked long wait ('{dur_spec}'): player's line did not ask to pass that much time. "
                "Ask how long they want to wait and warn that other clocks keep advancing.",
            )

    if sub == "job" and len(argv) >= 2:
        if argv[1] == "work" and (not _WORK_INTENT_RE.search(line) or _WORK_DEFER_RE.search(line)):
            return (
                False,
                "Blocked `job work`: player's line did not ask to work the shift now. "
                "Ask before advancing hours of work.",
            )
        if argv[1] == "quit" and not _QUIT_INTENT_RE.search(line):
            return (
                False,
                "Blocked `job quit`: player's line did not ask to quit their job.",
            )

    if sub == "contract" and len(argv) >= 2 and argv[1] == "cancel":
        if not _CANCEL_CONTRACT_RE.search(line):
            return (
                False,
                "Blocked `contract cancel`: player's line did not ask to cancel the contract.",
            )

    return True, "ok"


_ASKED_TARIFF_RE = re.compile(
    r"\b(?:price|prices|cost|costs|how\s+much|scrip|rate|rates|rent|bunk|shift|shifts|work|job|jobs|"
    r"pay|pays|wage|wages|berth|cert|certificate|hours|open|opening|close|closing|menu|bowl|tea|noodles|board)\b",
    flags=re.IGNORECASE,
)

_TARIFF_PHRASE_RE = re.compile(
    r"(?:"
    r"\b(?:18|eighteen)\s+(?:scrip\s+)?a\s+night\b|"
    r"\b126\s+(?:scrip\s+)?a\s+week\b|"
    r"\b950\s+to\s+1,?400\b|"
    r"\b1,?100\s+to\s+2,?200\b|"
    r"\b1,?400\s+(?:scrip|on\s+return|rich)\b|"
    r"\b280\s+scrip\b|"
    r"\b(?:32|36|38|44|48)\s+scrip\b|"
    r"\b(?:6|six)\s+scrip\s+(?:a\s+bowl|for\s+noodles)\b|"
    r"\b(?:2|two)\s+scrip\s+(?:a\s+cup|for\s+tea)\b|"
    r"\bopen\s+\d{2}:\d{2}\s*[–-]\s*\d{2}:\d{2}\b"
    r")",
    flags=re.IGNORECASE,
)


_ASKED_HOURS_OR_EXITS_RE = re.compile(
    r"\b(?:hours?|open|opening|close|closing|when\s+(?:is|does|are)\s+.{0,30}\bopen|"
    r"exits?|directions?|way\s+out|how\s+to\s+get|where\s+(?:is|can\s+i|to\s+go)|"
    r"walk(?:ing)?\s+time|how\s+far|deadline|schedule)\b",
    flags=re.IGNORECASE,
)

_UNSOLICITED_OPEN_HOURS_RE = re.compile(
    r"(?:"
    r"\bopen\s+all\s+hours\b|"
    r"\bopen\s+\d{1,2}:\d{2}\s*[–-]\s*\d{1,2}:\d{2}\b|"
    r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s*[–-]\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+\d{1,2}:\d{2}\s*[–-]\s*\d{1,2}:\d{2}\b|"
    r"\bopen\s+\d{1,2}:\d{2}\s+to\s+\d{1,2}:\d{2}\b"
    r")",
    flags=re.IGNORECASE,
)


def _norm_words(sentence: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", sentence.lower()) if len(w) >= 3}


_CURRENT_TIME_RE = re.compile(
    r"\b(?:it(?:'s|\s+is)\s+|clock\s+(?:reads|shows|is\s+at|hits|reaches|stands\s+at)\s+|"
    r"arrives?\s+at\s+|reaches?\s+[^.?!;\n]{0,40}\s+at\s+|brings?\s+you\s+[^.?!;\n]{0,40}\s+at\s+|"
    r"puts?\s+you\s+[^.?!;\n]{0,40}\s+at\s+|still\s+blank\s+at\s+|back\s+at\s+)"
    r"(\d{1,2}):(\d{2})\b",
    flags=re.IGNORECASE,
)


def _hhmm_to_minutes(hhmm: str) -> int | None:
    m = re.match(r"^(\d{1,2}):(\d{2})$", hhmm.strip())
    if not m:
        return None
    h, mn = int(m.group(1)), int(m.group(2))
    if 0 <= h <= 23 and 0 <= mn <= 59:
        return h * 60 + mn
    return None


def check_clock_regression(
    narration: str,
    *,
    scene_time: str,
    recent_exchanges: list[dict[str, str]],
) -> str | None:
    """Rule 4: The time told to the player must never go backwards or contradict `<SCENE>['time']`."""
    cand = (narration or "").strip()
    if not cand or not scene_time or len(scene_time) < 16:
        return None
    actual_hhmm = scene_time[11:16]
    actual_mins = _hhmm_to_minutes(actual_hhmm)
    if actual_mins is None:
        return None

    # Ignore conditional/future phrasing ("putting the clock at 10:15", "reaching 10:15", "open until 19:00")
    stated_now: list[tuple[str, int]] = []
    for m in _CURRENT_TIME_RE.finditer(cand):
        prefix = cand[max(0, m.start() - 30) : m.start()].lower()
        if re.search(r"\b(?:would|will|putting|reach(?:ing)?|until|by|before|wake|due|open)\b", prefix):
            continue
        hhmm = f"{int(m.group(1)):02d}:{m.group(2)}"
        mins = _hhmm_to_minutes(hhmm)
        if mins is not None:
            stated_now.append((hhmm, mins))
    if not stated_now:
        return None

    # If the narration explicitly states a current clock time that disagrees with the real scene time:
    for hhmm, mins in stated_now:
        if abs(mins - actual_mins) > 1 and not (mins > actual_mins + 600):
            return (
                f"Stated current time {hhmm} contradicts the real scene clock ({actual_hhmm}). "
                f"State only the real current time ({actual_hhmm}) and never let the clock go backwards."
            )

    # Also ensure we don't state a current clock time earlier than a current time stated in the immediately prior turn
    # on the same day (unless the real clock actually crossed midnight).
    if recent_exchanges:
        prev_narr = str(recent_exchanges[-1].get("narration") or "")
        for pm in _CURRENT_TIME_RE.finditer(prev_narr):
            prefix = prev_narr[max(0, pm.start() - 30) : pm.start()].lower()
            if re.search(r"\b(?:would|will|putting|reach(?:ing)?|until|by|before|wake|due|open)\b", prefix):
                continue
            prev_hhmm = f"{int(pm.group(1)):02d}:{pm.group(2)}"
            prev_mins = _hhmm_to_minutes(prev_hhmm)
            if prev_mins is not None:
                for hhmm, mins in stated_now:
                    # Same-day backwards jump (e.g. 10:15 -> 09:55), excluding overnight rollover (e.g. 22:00 -> 06:30)
                    if 0 < (prev_mins - mins) < 360:
                        return (
                            f"Stated current time {hhmm} moved backwards from previously stated time {prev_hhmm} "
                            f"(real clock is {actual_hhmm}). Never let the stated clock go backwards."
                        )
    return None


def _extract_fresh_npc_question(
    talk_data: dict[str, Any],
    *,
    already_raised_questions: set[tuple[str, str]],
) -> dict[str, str] | None:
    """Rule 5: detect when a `talk` call just caused an NPC to ask the player a fresh question."""
    pinfo = talk_data.get("person") if isinstance(talk_data.get("person"), dict) else {}
    pid = str(pinfo.get("id") or "")
    pname = str(pinfo.get("name") or pid or "Someone")
    answered_qs = {
        str(a.get("question") or "").strip()
        for a in (pinfo.get("remembered_answers") or [])
        if isinstance(a, dict)
    }
    req = talk_data.get("request")
    if isinstance(req, dict):
        ask_q = str(req.get("ask_player") or "").strip()
        spoken_blob = " ".join(
            str(t.get("says") or "") for t in (talk_data.get("topics") or []) if isinstance(t, dict)
        )
        voiced_now = bool(ask_q and ask_q in spoken_blob)
        if (
            ask_q
            and ask_q not in answered_qs
            and (voiced_now or (pid, ask_q) not in already_raised_questions)
            and str(req.get("status") or "") not in ("done", "refused", "failed")
        ):
            return {"person_id": pid, "person": pname, "question": ask_q}
    rb = talk_data.get("refusal_beat")
    if isinstance(rb, dict) and rb.get("kind") in ("ask_player", "counter_question"):
        q = str(rb.get("question") or rb.get("cue") or "").strip()
        if q and q not in answered_qs and (pid, q) not in already_raised_questions:
            return {"person_id": pid, "person": pname, "question": q}
    return None


def check_narration_repetition(
    narration: str,
    *,
    player_line: str,
    recent_exchanges: list[dict[str, str]],
    command_results: list[dict[str, Any]],
    scene_json: dict[str, Any],
) -> str | None:
    """Fifteenth Part 3 & Playcheck Rules 3-4: detect repeated sentences, re-introductions,
    unsolicited opening hours/tariffs, hidden engine refusals, or backwards clocks.
    """
    cand = (narration or "").strip()
    if not cand:
        return None

    # Rule 3: Never hide an actual engine refusal behind repeating the same confirmation question
    engine_refusals = [
        str((cr.get("output") or {}).get("reason") or "")
        for cr in command_results
        if cr.get("rc", 0) != 0 and not cr.get("blocked_by_runner")
    ]
    if engine_refusals:
        hides_refusal_re = re.compile(
            r"\b(?:do\s+you\s+want\s+(?:me\s+|him\s+|her\s+)?to\s+(?:go\s+ahead|pull|put|finish)|"
            r"should\s+i\s+put\b|say\s+the\s+word\s+if\s+you)\b",
            flags=re.IGNORECASE,
        )
        if hides_refusal_re.search(cand):
            return (
                f"Engine refused a command ({engine_refusals[0]}). Tell the player plainly that it did not happen "
                "and why — never hide a refusal behind repeating a confirmation question."
            )

    # Rule 4: The time told to the player must never go backwards or contradict the real clock
    clock_issue = check_clock_regression(
        cand,
        scene_time=str(scene_json.get("time") or ""),
        recent_exchanges=recent_exchanges,
    )
    if clock_issue is not None:
        return clock_issue

    prior_texts: list[str] = [
        str(ex.get("narration") or "") for ex in recent_exchanges if ex.get("narration")
    ]
    for p in scene_json.get("people") or []:
        mem = p.get("memory") if isinstance(p, dict) else None
        if isinstance(mem, dict):
            for lex in mem.get("last_exchanges") or []:
                if lex.get("npc_said"):
                    prior_texts.append(str(lex["npc_said"]))

    # 1. Re-introducing an already-met person (who was already met BEFORE this turn)
    newly_met_ids: set[str] = set()
    already_met_names: set[str] = set()
    for cr in command_results:
        cmd = cr.get("command") or []
        out = cr.get("output") or {}
        if cmd and cmd[0] == "talk" and out.get("ok") and isinstance(out.get("data"), dict):
            pinfo = out["data"].get("person") or {}
            pid = str(pinfo.get("id") or "")
            pname = str(pinfo.get("name") or "")
            if pinfo.get("already_met") is False and pid:
                newly_met_ids.add(pid)
            elif pinfo.get("already_met") is True and pname and " " in pname:
                already_met_names.add(pname)
    for p in scene_json.get("people") or []:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or "")
        pname = str(p.get("name") or "")
        mem = p.get("memory") if isinstance(p.get("memory"), dict) else {}
        if pid and pid not in newly_met_ids and pname and " " in pname and mem.get("introduced"):
            already_met_names.add(pname)

    for pname in already_met_names:
        intro_pat = re.compile(
            rf'(?:["“]\s*{re.escape(pname)}\.\s+[A-Z]|i(?:\'m|\s+am)\s+{re.escape(pname)}\b|my\s+name\s+is\s+{re.escape(pname)}\b)',
            flags=re.IGNORECASE,
        )
        if intro_pat.search(cand):
            return f"Re-introduced already-met resident {pname}."

    # 2. Unsolicited opening hours for places the player did not ask about (check even on turn 1 / arrival)
    if not _ASKED_HOURS_OR_EXITS_RE.search(player_line or ""):
        if _UNSOLICITED_OPEN_HOURS_RE.search(cand):
            return "Listed unsolicited opening hours for places the player did not ask about."

    if not prior_texts:
        return None

    # 3. Repeated sentence (>= 40 chars, >= 80% word overlap with an earlier reply)
    prior_sents: list[set[str]] = []
    for pt in prior_texts:
        for s in re.split(r"[.!?\n]+", pt):
            s_c = s.strip()
            if len(s_c) >= 40:
                ws = _norm_words(s_c)
                if len(ws) >= 6:
                    prior_sents.append(ws)
    for s in re.split(r"[.!?\n]+", cand):
        s_c = s.strip()
        if len(s_c) < 40:
            continue
        ws = _norm_words(s_c)
        if len(ws) < 6:
            continue
        for pws in prior_sents:
            union = ws | pws
            if union and (len(ws & pws) / len(union)) >= 0.80:
                return "Repeated a sentence already spoken in a recent turn."

    # 4. Repeated unsolicited tariff/price list when player did not ask about prices/work/hours
    if not _ASKED_TARIFF_RE.search(player_line or ""):
        cand_tariffs = {m.group(0).lower() for m in _TARIFF_PHRASE_RE.finditer(cand)}
        if cand_tariffs:
            prior_blob = "\n".join(prior_texts).lower()
            prior_tariffs = {m.group(0).lower() for m in _TARIFF_PHRASE_RE.finditer(prior_blob)}
            if cand_tariffs & prior_tariffs:
                return "Repeated an unsolicited price, shift rate, or tariff that the player did not ask for."

    return None


# ---------------------------------------------------------------------------
# Prompt Builder
# ---------------------------------------------------------------------------

COMMAND_PROTOCOL = """\
## Runner Command Protocol & Output Format (STRICT)
You have NO direct shell, file, or external tools. Every turn you output ONLY a single valid JSON object (no text outside the JSON):
```json
{
  "commands": [["talk", "person-22", "--topic", "what work is open"]],
  "narration": null
}
```
Rules:
1. If you need engine commands first, list 1 to 4 commands in `"commands"` and set `"narration": null`. The runner executes them on the sealed save and gives you `<COMMAND_RESULTS>` plus the updated `<SCENE>`.
2. When ready to answer the player, set `"commands": []` and put your in-character reply in `"narration"`. Never leave both `"commands"` empty and `"narration"` null/empty.
3. Allowed command arrays (omit `python3 -m methuselah --save ... --json`):
   - `["talk", "<ref-or-name>", "--act", "<act>", "--topic", "<subject-in-plain-words>"]` — use whenever the player speaks to, sits with, comforts, jokes with, invites, tells, or says goodbye to someone here. ALWAYS pass `--act` from: `ask`, `tell`, `offer`, `comfort`, `joke`, `threaten`, `insult`, `invite`, `say_goodbye`, `sit_quietly`. Passing `--act` stops kind questions from being misread as threats; `--act tell` directly shares any matching facts the player already knows; `--act invite` evaluates an invitation directly without any "press the ask" prompt.
   - `["move", "<place-id-or-name>"]` — walk to a connected open exit when the player moves there.
   - `["look"]` or `["look", "<target>"]` — inspect the room or something here.
   - `["people"]` or `["people", "--all"]` — check who is here or who the player has met.
   - `["status"]`, `["ledger"]`, `["recap"]`, `["history"]`, `["history", "--about", "<term>"]`, `["history", "--search", "<term>"]`, `["why", "<note-ref>"]` — look up money, obligations, past events, or how the player learned a note. Use `history` and `why` whenever the player asks about anything older than `<RECENT_EXCHANGES>`.
   - `["wait", "<duration>"]` — e.g. `["wait", "30m"]` or `["wait", "2h"]`.
   - `["pay", "<person>", "<amount>", "--for", "<reason>"]` (optional `"--nights"`, `"<N>"` for bunk nights).
   - `["job", "list"]`, `["job", "take", "<job-id>"]`, `["job", "work"]`, `["job", "quit"]`.
   - `["contract", "show"]`, `["contract", "offer", "<id>"]`, `["contract", "sign", "<id>"]`, `["contract", "cancel", "<id>"]`.
   - `["promise", "list"]`, `["promise", "add", "--to", "<person>", "--text", "<text>"]`, `["promise", "keep", "<id>"]`, `["promise", "break", "<id>"]`.
   - `["heir", "name", "<person>"]`, `["tell", "<person>", "--fact", "<note-ref>"]`, `["record", "--with", "<person>", "--text", "<text>"]`.
   - `["detail", "add", "<person>", "--subject", "<subject>", "--text", "<text>"]`, `["detail", "list"]` — save small invented personal details (safe subjects ONLY: `tastes`, `habits`, `minor_memories`, `small_talk`, `ordinary_objects`; never money, law, ships, crimes, deaths, other people's conduct, or investigations). You may also return `"details": [{"person": "...", "subject": "...", "text": "..."}]` alongside `"narration"` and the runner will save each one through `detail add`.
   - `["request", "list"]`, `["request", "do", "<request-id>"]`, `["request", "refuse", "<request-id>"]`, `["request", "fail", "<request-id>"]`, `["request", "answer", "<person>", "--text", "<answer>"]` — handle personal requests residents raise and remember the player's answers to their questions.
   - `["act"]`, `["act", "<action-id>"]`.
   - `["attempt", "--text", "<description>", "--acts", "<json-array>"]` — e.g. `["attempt", "--text", "Slip 15 scrip to Tunde", "--acts", "[{\"act\":\"pay\",\"to\":\"Tunde Bhatt\",\"amount\":15,\"for\":\"a tip\"}]"]`.
   - `["confirm", "<proposal-id>"]` / `["decline", "<proposal-id>"]` — do NOT write `--by-player`; the runner supplies the player's exact line automatically.
4. Never request `--storyteller`, `brief`, `unseal`, `new`, `check`, `rebuild`, `backup`, or `load`.
5. Pacing, prose & restraint:
   - Keep narration crisp and grounded: usually 1–2 short paragraphs (around 40–110 words). Avoid walls of text.
   - NEVER print internal engine IDs (`prop-0001`, `prom-0001`, `note-1`, `person-4`) or game-UI phrasing (`queued`, `Confirm or decline?`, `- **Cost:**` bullet cards, `the room is open`). Always ask for confirmation in plain, natural in-world prose.
   - Do NOT repeat room descriptions, exit lists, or NPC appearance/mannerisms when `description_seen` / `exits_seen` is `true` in the same ongoing scene or already shown in `<RECENT_EXCHANGES>`.
   - **Answer the sentence first:** address what the player just said directly BEFORE anything else. NEVER volunteer jobs, prices, certificates, opening hours, or another desk unless the player asked or the resident has a personal reason of their own right now.
   - **Never volunteer opening hours or exit directories on arrival:** when arriving in a room, describe the room and who is there — NEVER recite opening hours (`open all hours`, `open 05:30–23:30`, `Mon–Sat 08:00–17:00`) or lists of other places unless the player specifically asked about hours, exits, directions, or a deadline.
   - **Keep common knowledge brief and earned:** when a resident mentions Ceres history or common knowledge, voice it in a sentence or two in their own tone—never a multi-sentence lecture—and never treat a casual figure of speech (like "I don't know a soul") as a factual question.
   - **Read `people[*].memory` and `bond` in `<SCENE>` and `talk`:** every person remembers how you met, what each told the other, promises, kindnesses, refusals, `last_exchanges`, and observable `bond` (`mood`, `greets_by_name`, `seat_saved`, `visible_cues`, `follow_up_cue`, `can_introduce`, `confides_personal`, `unreliable_note`). NEVER re-introduce a person when `already_met` or `memory.introduced` is `true`. Show relationships strictly through behaviour—greeting by name, saving a seat, asking how it went, walking over to check in (`friend_visit`), introducing a friend (`introduced`), confiding personally, or turning cool after broken promises—and NEVER mention any trust number, score, or standing label to the player.
   - **Talk takes time:** exchanges advance the clock by a minute or two (longer for a meal or a story); if `talk` or `confirm` reports `departed`, narrate naturally that they excused themselves to head off.
   - **NEVER describe engine machinery:** never write phrases like "costs no scrip and takes five minutes", "press the ask", "reply with a plain yes on its own", "neither names your source", or "that did not go through as a clear go-ahead". Invitations are made by saying them (`talk --act invite`); telling someone a known fact is done by saying it (`talk --act tell`).
   - NEVER recycle stock imagery or filler refrains (such as the opening's three-second falling spoon, or repeating "while the rest of the docks/station keeps moving"). Mention clock passage plainly once when proposing an unshown multi-hour wait/shift, not as a repeated catchphrase.
   - Exception: if the player only passed through a room on an earlier multi-hop walk without stopping, describe the room and who is there briefly when they actually stop. NEVER use meta-words like "unintroduced people" or say "the X from earlier is still here" for an unnamed stranger not described in `<RECENT_EXCHANGES>` — give a brief visual cue instead.
   - Batch independent commands (such as multi-hop `move` steps) in one `commands` array to avoid extra rounds. Do NOT call `talk` for a passing goodbye ("Thanks, I head out") unless the player asks a question or engages the person.
   - When a listed `act` already covers a conversation or warning (e.g. `warn-applicant`), do NOT also queue redundant `tell` proposals for the same facts on the same turn.
   - Do NOT volunteer unrelated jobs, exits, or unrequested `scene.actions` as unsolicited hints.
   - **A clear yes goes through on this turn (Rules 1–5):**
     1. When the player says yes to what was asked (together with any plain extra), carry it out in this turn across follow-up command rounds — NEVER ask a second time unless the price or time genuinely changed (and then state what changed).
     2. A free, short, non-risky `act` (like pulling a public terminal filing) or a small named purchase whose price the player already knows needs NO confirmation question at all — propose and confirm it in the same turn.
     3. If the engine refuses a command (`ok: false`), tell the player plainly that it did not happen and why; NEVER hide a refusal behind repeating the same confirmation question.
     4. State ONLY the actual current time from `<SCENE>` (`time`) when telling the player what time it is; NEVER state a future post-action time before the command has succeeded, and NEVER let the stated clock go backwards.
     5. If a resident just asked the player a fresh question during `talk`, stay in the scene and let the player answer BEFORE moving to another room or running a multi-hour shift.
   - If the player has already been shown a shift's hours and pay (or a proposal's terms) in the opening or any earlier narration, and now clearly agrees to take and start it (e.g., "I'll take the four hours here", "Put me on it now"), propose, confirm, AND run `["job", "work"]` in the same turn (across follow-up command rounds) so the player never has to accept the same shift twice or three times. Pause before `job work` only if the player asked to hold off / asked when they can start, if a resident here just asked the player a fresh question, or if the hours/pay were not shown yet.
   - When `talk` returns `refusal_beat`, follow its `kind` (`joke`, `price`, `counter_question`, `manner_shift`, `offer_request`, `ask_player`, `offer_subject`, `leave`): never give more than one flat refusal from the same person in a conversation.
   - When `talk` returns a `request` (with `pitch` and `ask_player`), let the resident raise it naturally in voice; when `people[*].details` or `remembered_answers` appear in `<SCENE>`, keep them true.
   - When pausing to ask about an unshown or changed commitment, state exact scrip prices, durations, deadlines, and clock-advance warnings clearly in natural prose.
   - Never act or speak for the player. Never use canned template lines.
"""


def build_play_prompt(
    *,
    trimmed_guide: str,
    scene_json: dict[str, Any],
    recent_exchanges: list[dict[str, str]],
    player_line: str,
    recap_json: dict[str, Any] | None = None,
    opening_text: str | None = None,
    pending_proposal_details: list[dict[str, Any]] | None = None,
    command_results: list[dict[str, Any]] | None = None,
    confirm_guidance: list[str] | None = None,
    extra_sections: list[str] | None = None,
    must_narrate: bool = False,
) -> str:
    """Assemble the stateless prompt for one storyteller call."""
    parts: list[str] = [
        f"<STORYTELLER_GUIDE>\n{trimmed_guide}\n</STORYTELLER_GUIDE>",
        COMMAND_PROTOCOL,
    ]
    if extra_sections:
        parts.extend(extra_sections)

    if recap_json is not None:
        parts.append(
            "<RECAP>\n"
            + json.dumps(recap_json, ensure_ascii=False, separators=(",", ":"))
            + "\n</RECAP>"
        )

    ex_lines: list[str] = []
    if opening_text:
        ex_lines.append(f"OPENING:\n{opening_text}")
    for ex in recent_exchanges:
        tnum = ex.get("turn", "?")
        ex_lines.append(f"TURN {tnum} PLAYER:\n{ex['player']}")
        ex_lines.append(f"TURN {tnum} STORYTELLER:\n{ex['narration']}")
    if ex_lines:
        parts.append("<RECENT_EXCHANGES>\n" + "\n\n".join(ex_lines) + "\n</RECENT_EXCHANGES>")
    else:
        parts.append(
            "<RECENT_EXCHANGES>\n(No recent chat exchanges in memory; rely on <RECAP>, <SCENE>, and history/why commands.)\n</RECENT_EXCHANGES>"
        )

    parts.append(
        "<SCENE>\n"
        + json.dumps(scene_json, ensure_ascii=False, separators=(",", ":"))
        + "\n</SCENE>"
    )

    if pending_proposal_details:
        parts.append(
            "<PENDING_PROPOSAL_DETAILS>\n"
            + json.dumps(pending_proposal_details, ensure_ascii=False, separators=(",", ":"))
            + "\n</PENDING_PROPOSAL_DETAILS>"
        )

    parts.append(f"<LATEST_PLAYER_LINE>\n{player_line}\n</LATEST_PLAYER_LINE>")

    if command_results:
        parts.append(
            "<COMMAND_RESULTS>\n"
            + json.dumps(command_results, ensure_ascii=False, indent=2)
            + "\n</COMMAND_RESULTS>"
        )

    if confirm_guidance and not must_narrate:
        parts.append(
            "<CONFIRM_GUIDANCE>\n"
            + "\n".join(f"- {line}" for line in confirm_guidance)
            + "\n</CONFIRM_GUIDANCE>"
        )

    if must_narrate:
        parts.append(
            "STEP INSTRUCTION: You have finished running commands for this turn. "
            "Output `\"commands\": []` and write your concise in-character `\"narration\"` "
            "grounded strictly in `<SCENE>` and `<COMMAND_RESULTS>`. Output ONLY valid JSON."
        )
    elif command_results:
        parts.append(
            "STEP INSTRUCTION: Review `<COMMAND_RESULTS>`, `<CONFIRM_GUIDANCE>` (if shown), and the updated `<SCENE>`. "
            "If a proposal's terms were already shown to the player and they clearly agreed, confirm it now in this follow-up round (`\"commands\": [[\"confirm\", \"<id>\"]]`, `\"narration\": null`) instead of asking again. "
            "If you need another follow-up command (such as talking after a move), output `\"commands\": [...]` and `\"narration\": null`; "
            "otherwise output `\"commands\": []` and your concise `\"narration\"`. Output ONLY valid JSON."
        )
    else:
        parts.append(
            "STEP INSTRUCTION: Decide if `<LATEST_PLAYER_LINE>` needs engine commands (`talk`, `move`, `pay`, `job`, `act`, `history`, `why`, `confirm`, etc.). "
            "If yes, return `\"commands\": [...]` and `\"narration\": null`. "
            "If no engine command is needed, return `\"commands\": []` and your concise `\"narration\"`. "
            "Output ONLY valid JSON."
        )

    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Transcript Store (JSONL beside save)
# ---------------------------------------------------------------------------

def transcript_path_for_save(save_path: Path) -> Path:
    """Return the transcript path beside the save file."""
    save = Path(save_path)
    return save.with_suffix(".transcript.jsonl")


class TranscriptStore:
    """Append-only JSONL transcript beside the save file."""

    def __init__(self, save_path: Path) -> None:
        self.save_path = Path(save_path)
        self.path = transcript_path_for_save(self.save_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def reset(self) -> None:
        if self.path.exists():
            self.path.unlink()

    def append(self, record: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        entries: list[dict[str, Any]] = []
        for raw in self.path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    entries.append(obj)
            except json.JSONDecodeError:
                continue
        return entries

    def load_state(
        self,
        *,
        chat_window: int,
        force_new_session: bool = False,
    ) -> dict[str, Any]:
        """Reconstruct turn counter, bounded recent exchanges, proposal metadata, and resume status."""
        entries = self.read_all()
        last_turn = 0
        opening_text: str | None = None
        proposals: dict[str, dict[str, Any]] = {}
        current_session_turns: list[dict[str, Any]] = []
        shown_narrations: list[str] = []
        last_event_ts: dt.datetime | None = None
        ended_last_session = False

        for entry in entries:
            kind = entry.get("kind")
            ts_raw = entry.get("timestamp_utc")
            if isinstance(ts_raw, str):
                try:
                    last_event_ts = dt.datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                except ValueError:
                    pass

            if kind == "campaign_created":
                opening_text = entry.get("opening")
                current_session_turns = []
                shown_narrations = [str(opening_text)] if opening_text else []
                ended_last_session = False
            elif kind == "session_end":
                current_session_turns = []
                ended_last_session = True
            elif kind == "session_start":
                if entry.get("resumed"):
                    current_session_turns = []
                ended_last_session = False
            elif kind == "turn":
                tnum = int(entry.get("turn") or 0)
                if tnum > last_turn:
                    last_turn = tnum
                for pid, pmeta in (entry.get("proposals_created") or {}).items():
                    if isinstance(pmeta, dict):
                        proposals[pid] = pmeta
                if entry.get("ok") and entry.get("narration"):
                    narr_str = str(entry.get("narration") or "")
                    shown_narrations.append(narr_str)
                    current_session_turns.append({
                        "turn": tnum,
                        "player": str(entry.get("player") or ""),
                        "narration": narr_str,
                    })
                ended_last_session = False

        now_utc = dt.datetime.now(dt.timezone.utc)
        long_gap = (
            last_event_ts is not None
            and (now_utc - last_event_ts).total_seconds() >= RESUME_GAP_SECONDS
        )

        # Determine if this invocation is resuming after a break / fresh session / missing transcript
        resuming = force_new_session or ended_last_session or long_gap or (len(entries) == 0)
        if resuming:
            recent_exchanges: list[dict[str, str]] = []
            include_opening = False
        else:
            recent_exchanges = current_session_turns[-chat_window:] if chat_window > 0 else []
            # Include the campaign opening only while still within the initial window of a brand-new session
            include_opening = bool(opening_text) and len(current_session_turns) < chat_window

        return {
            "last_turn": last_turn,
            "recent_exchanges": recent_exchanges,
            "opening_text": opening_text if include_opening else None,
            "shown_narrations": shown_narrations,
            "proposals": proposals,
            "resuming": resuming,
            "had_entries": len(entries) > 0,
        }


# ---------------------------------------------------------------------------
# Save Snapshot / Rollback
# ---------------------------------------------------------------------------

def _snapshot_path_for(save_path: Path) -> Path:
    snap_dir = SCRATCH_ROOT / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    return snap_dir / f"{save_path.stem}-{os.getpid()}-{uuid.uuid4().hex[:8]}.bak.db"


def _restore_snapshot(snapshot_path: Path, save_path: Path) -> None:
    """Atomically replace save_path with snapshot_path and clear stale WAL/SHM sidecars."""
    for suffix in ("-wal", "-shm"):
        sidecar = Path(str(save_path) + suffix)
        if sidecar.exists():
            sidecar.unlink()
    tmp_dest = save_path.with_name(f".{save_path.name}.restore.{os.getpid()}")
    shutil.copy2(snapshot_path, tmp_dest)
    os.replace(tmp_dest, save_path)


# ---------------------------------------------------------------------------
# Turn Result & Play Session
# ---------------------------------------------------------------------------

@dataclass
class TurnResult:
    ok: bool
    turn: int
    player: str
    narration: str
    error: str | None = None
    save_restored: bool = False
    resumed: bool = False
    commands_run: list[dict[str, Any]] = field(default_factory=list)
    timing: dict[str, float] = field(default_factory=dict)
    tokens: dict[str, int] = field(default_factory=dict)
    storyteller_inputs: list[dict[str, Any]] = field(default_factory=list)
    scene_before: dict[str, Any] | None = None
    scene_after: dict[str, Any] | None = None
    recap_used: dict[str, Any] | None = None


def _default_model_call(prompt: str, model: str) -> ModelResponse:
    return call_agy(
        prompt=prompt,
        model=model,
        agent_name="notools",
        timeout=180,
        retries=1,
    )


class PlaySession:
    """Manages one sealed Methuselah save, bounded chat memory, and storyteller turns."""

    def __init__(
        self,
        save_path: Path,
        *,
        model: str = DEFAULT_MODEL,
        chat_window: int = DEFAULT_CHAT_WINDOW,
        max_rounds: int = MAX_COMMAND_ROUNDS,
        model_fn: ModelCallable | None = None,
        guide_path: Path | None = None,
        store_prompts_in_transcript: bool = True,
    ) -> None:
        self.save_path = Path(save_path).expanduser().resolve()
        self.model = model
        self.chat_window = max(0, int(chat_window))
        self.max_rounds = max(1, int(max_rounds))
        self.model_fn: ModelCallable = model_fn or _default_model_call
        self.bridge = EngineBridge(save_path=self.save_path, sealed=True)
        self.transcript = TranscriptStore(self.save_path)
        self.trimmed_guide = load_trimmed_storyteller_guide(guide_path)
        self.session_id = uuid.uuid4().hex[:12]
        self.store_prompts_in_transcript = store_prompts_in_transcript

        self.turn_counter: int = 0
        self.recent_exchanges: list[dict[str, str]] = []
        self.opening_text: str | None = None
        self.shown_narrations: list[str] = []
        self.proposals: dict[str, dict[str, Any]] = {}
        self.needs_recap_on_next_turn: bool = False
        self._initial_session_turns: int = 0

    def _extra_prompt_sections(
        self,
        *,
        scene_json: dict[str, Any],
        round_idx: int,
    ) -> list[str]:
        """Protected hook for benchmark subclasses (empty for shipped sealed PlaySession)."""
        return []

    def start_new(
        self,
        *,
        seed: int = 1,
        player_name: str | None = None,
        clock_mode: str = "real",
        force: bool = False,
    ) -> dict[str, Any]:
        """Create a brand new sealed campaign and initialize a fresh transcript."""
        if self.save_path.exists() and not force:
            raise RuntimeError(
                f"Save file already exists at {self.save_path}. "
                "Omit --new to resume it, or pass --force to overwrite."
            )
        if force:
            self.transcript.reset()
        data = self.bridge.create_sealed_campaign(
            seed=seed,
            player_name=player_name,
            clock_mode=clock_mode,
            force=force,
        )
        self.opening_text = str(data.get("opening") or "").strip()
        self.shown_narrations = [self.opening_text] if self.opening_text else []
        self.turn_counter = 0
        self.recent_exchanges = []
        self.proposals = {}
        self.needs_recap_on_next_turn = False
        self._initial_session_turns = 0

        self.transcript.reset()
        self.transcript.append({
            "kind": "campaign_created",
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "session_id": self.session_id,
            "save": str(self.save_path),
            "seed": data.get("seed", seed),
            "player_name": data.get("player_name") or player_name,
            "clock": data.get("clock", clock_mode),
            "sealed": True,
            "opening": self.opening_text,
        })
        return data

    def open_existing(self, *, force_resume: bool = False) -> dict[str, Any] | None:
        """Open an existing save, verify it is sealed, and restore bounded session state."""
        if not self.save_path.exists():
            raise RuntimeError(
                f"Save file not found: {self.save_path}. Pass --new to start a new sealed campaign."
            )
        if not self.bridge.verify_sealed():
            raise RuntimeError(
                f"Refused: {self.save_path} is not a sealed save. tools/play.py only runs on sealed saves."
            )

        state = self.transcript.load_state(
            chat_window=self.chat_window,
            force_new_session=force_resume,
        )
        self.turn_counter = state["last_turn"]
        self.recent_exchanges = list(state["recent_exchanges"])
        self.opening_text = state["opening_text"]
        self.shown_narrations = list(state.get("shown_narrations") or [])
        self.proposals = dict(state["proposals"])
        self.needs_recap_on_next_turn = bool(state["resuming"])
        self._initial_session_turns = len(self.recent_exchanges)

        recap_data: dict[str, Any] | None = None
        if self.needs_recap_on_next_turn:
            recap_data = self.bridge.get_recap()
            self.transcript.append({
                "kind": "session_start",
                "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "session_id": self.session_id,
                "resumed": True,
                "recap_sentences": recap_data.get("sentences") or [],
            })
        return recap_data

    def end_session(self) -> None:
        """Mark clean end of an interactive session so next launch resumes via recap."""
        self.transcript.append({
            "kind": "session_end",
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "session_id": self.session_id,
            "last_turn": self.turn_counter,
        })

    def _prior_context_text(self, recap_json: dict[str, Any] | None) -> str:
        chunks: list[str] = list(self.shown_narrations)
        if self.opening_text and self.opening_text not in chunks:
            chunks.insert(0, self.opening_text)
        if recap_json:
            chunks.extend(str(s) for s in (recap_json.get("sentences") or []))
        for ex in self.recent_exchanges:
            if ex["player"] not in chunks:
                chunks.append(ex["player"])
            if ex["narration"] not in chunks:
                chunks.append(ex["narration"])
        return "\n".join(chunks)

    def _prior_narrations_list(self, recap_json: dict[str, Any] | None) -> list[str]:
        narrs = list(self.shown_narrations)
        if self.opening_text and (not narrs or narrs[0] != self.opening_text):
            narrs.insert(0, self.opening_text)
        if recap_json:
            sents = [str(s) for s in (recap_json.get("sentences") or []) if str(s).strip()]
            if sents:
                narrs.append(" ".join(sents))
        return narrs

    def _confirm_guidance_for_turn(
        self,
        *,
        scene_json: dict[str, Any],
        created_ids_this_turn: set[str],
        player_line: str,
        prior_context_text: str,
        prior_narrations: list[str],
    ) -> list[str]:
        """Build per-proposal guidance after Round 0 so already-agreed proposals confirm in one go."""
        guidance: list[str] = []
        for item in scene_json.get("pending_proposals") or []:
            pid = str(item.get("id") or "")
            if not pid or pid not in created_ids_this_turn:
                continue
            pmeta = self._lookup_proposal(pid, scene_json)
            summary = (pmeta or {}).get("summary") or item.get("summary") or pid
            allowed, reason = check_confirm_allowed(
                pmeta,
                player_line,
                created_this_turn=True,
                prior_context_text=prior_context_text,
                prior_narrations=prior_narrations,
            )
            if allowed:
                guidance.append(
                    f"{pid} ({summary}): all terms were already shown to the player and they clearly agreed; "
                    f"confirm {pid} now in this follow-up round instead of asking again."
                )
            else:
                guidance.append(
                    f"{pid} ({summary}): do NOT confirm yet ({reason}). "
                    "State the unshown or changed terms plainly in natural prose and wait for their reply."
                )
        return guidance

    def _pending_details_for_scene(self, scene_json: dict[str, Any]) -> list[dict[str, Any]]:
        details: list[dict[str, Any]] = []
        for item in scene_json.get("pending_proposals") or []:
            pid = str(item.get("id") or "")
            if not pid:
                continue
            meta = self.proposals.get(pid)
            if meta:
                details.append(meta)
            else:
                details.append({
                    "proposal_id": pid,
                    "action": item.get("action"),
                    "summary": item.get("summary"),
                })
        return details

    def _extract_proposal_meta(
        self,
        argv: list[str],
        cmd_output: dict[str, Any],
        scene_json: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if not cmd_output.get("ok"):
            return None
        data = cmd_output.get("data")
        if not isinstance(data, dict) or data.get("status") != "pending" or not data.get("proposal_id"):
            return None
        meta: dict[str, Any] = {
            "proposal_id": str(data["proposal_id"]),
            "action": str(data.get("action") or ""),
            "summary": str(data.get("summary") or ""),
            "cost": data.get("cost") or {},
        }
        if data.get("notice"):
            meta["notice"] = str(data["notice"])
        if data.get("improvised"):
            meta["improvised"] = True
        if argv and argv[0] == "job" and len(argv) >= 3 and argv[1] == "take":
            jid = argv[2]
            meta["job_id"] = jid
            for offer in (scene_json or {}).get("offers") or []:
                if isinstance(offer, dict) and str(offer.get("id") or "") == jid:
                    if offer.get("title"):
                        meta["title"] = str(offer["title"])
                    if offer.get("pay") is not None:
                        meta["pay"] = int(offer["pay"])
                    if offer.get("duration_hours") is not None:
                        meta["duration_hours"] = int(offer["duration_hours"])
                    if "includes_meal" in offer:
                        meta["includes_meal"] = bool(offer["includes_meal"])
                    if offer.get("due_at"):
                        meta["due_at"] = str(offer["due_at"])
                    break
        if argv and argv[0] == "act" and len(argv) >= 2:
            meta["action_id"] = " ".join(argv[1:])
        if argv and argv[0] == "tell":
            meta["reveal_source"] = "--reveal-source" in argv
        if argv and argv[0] == "attempt":
            for idx, tok in enumerate(argv):
                if tok == "--acts" and idx + 1 < len(argv):
                    try:
                        meta["acts"] = json.loads(argv[idx + 1])
                    except Exception:
                        meta["acts"] = None
        return meta

    def _lookup_proposal(
        self,
        proposal_id: str,
        scene_json: dict[str, Any],
    ) -> dict[str, Any] | None:
        if proposal_id in self.proposals:
            return self.proposals[proposal_id]
        for item in scene_json.get("pending_proposals") or []:
            if str(item.get("id") or "") == proposal_id:
                return {
                    "proposal_id": proposal_id,
                    "action": str(item.get("action") or ""),
                    "summary": str(item.get("summary") or ""),
                }
        return None

    def _execute_guarded_command(
        self,
        raw_argv: list[str],
        *,
        player_line: str,
        scene_json: dict[str, Any],
        created_this_turn: set[str],
        prior_context_text: str,
        prior_narrations: list[str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """Validate, rewrite --by-player, enforce approval gates, and execute one engine command."""
        try:
            cleaned = self.bridge.validate_narrator_command(raw_argv)
        except Exception as exc:
            return {
                "command": raw_argv,
                "rejected": True,
                "rc": 2,
                "duration_seconds": 0.0,
                "output": {"ok": False, "reason": str(exc)},
            }, None

        # 1. Direct non-proposal command guards (long waits, unasked job work/quit, contract cancel)
        ok_direct, direct_reason = check_direct_command_allowed(cleaned, player_line)
        if not ok_direct:
            return {
                "command": cleaned,
                "rejected": True,
                "blocked_by_runner": True,
                "rc": 2,
                "duration_seconds": 0.0,
                "output": {"ok": False, "reason": direct_reason},
            }, None

        # 2. Confirm / Decline handling: enforce approval & overwrite --by-player with real player_line
        replaced_by_player = False
        if cleaned[0] == "confirm":
            if len(cleaned) < 2:
                return {
                    "command": cleaned,
                    "rejected": True,
                    "blocked_by_runner": True,
                    "rc": 2,
                    "duration_seconds": 0.0,
                    "output": {"ok": False, "reason": "confirm requires a proposal ID."},
                }, None
            pid = cleaned[1]
            pmeta = self._lookup_proposal(pid, scene_json)
            allowed, deny_reason = check_confirm_allowed(
                pmeta,
                player_line,
                created_this_turn=(pid in created_this_turn),
                prior_context_text=prior_context_text,
                prior_narrations=prior_narrations,
            )
            if not allowed:
                return {
                    "command": cleaned,
                    "rejected": True,
                    "blocked_by_runner": True,
                    "rc": 2,
                    "duration_seconds": 0.0,
                    "output": {
                        "ok": False,
                        "reason": (
                            f"Runner blocked confirm of {pid}: {deny_reason} "
                            "Do not print proposal IDs or bullet menus to the player; "
                            "state the price, time, or risk in plain natural prose."
                        ),
                    },
                }, None
            cleaned, replaced_by_player = rewrite_by_player(cleaned, player_line)
        elif cleaned[0] == "decline":
            cleaned, replaced_by_player = rewrite_by_player(cleaned, player_line)

        res = self.bridge.run_narrator_command(cleaned)
        if replaced_by_player:
            res["replaced_model_by_player"] = True
        if cleaned[0] in ("confirm", "decline"):
            res["injected_real_by_player"] = True

        new_prop = self._extract_proposal_meta(cleaned, res.get("output") or {}, scene_json=scene_json)
        return res, new_prop

    def run_turn(self, player_line: str) -> TurnResult:
        """Run one full player turn with pre-turn backup, bounded rounds, and rollback on failure."""
        t_turn_start = time.monotonic()
        clean_line = player_line.strip()
        next_turn = self.turn_counter + 1
        resumed_this_turn = self.needs_recap_on_next_turn

        engine_seconds = 0.0
        model_wall_seconds = 0.0
        model_reported_seconds = 0.0
        total_in_tok = 0
        total_out_tok = 0
        total_think_tok = 0
        total_cache_tok = 0
        total_tok = 0

        storyteller_inputs: list[dict[str, Any]] = []
        command_results: list[dict[str, Any]] = []
        proposals_created_this_turn: dict[str, dict[str, Any]] = {}
        created_ids_this_turn: set[str] = set()

        snapshot_path = _snapshot_path_for(self.save_path)
        snapshot_taken = False

        try:
            # 1. Pre-turn backup so any model crash or malformed reply can restore the save cleanly.
            self.bridge.backup_to(snapshot_path, force=True)
            engine_seconds += self.bridge.last_exec_seconds
            snapshot_taken = True

            # 2. Fetch recap if resuming, and initial scene.
            recap_json: dict[str, Any] | None = None
            if resumed_this_turn:
                recap_json = self.bridge.get_recap()
                engine_seconds += self.bridge.last_exec_seconds

            scene_json = self.bridge.get_scene()
            engine_seconds += self.bridge.last_exec_seconds
            scene_before = scene_json

            prior_context = self._prior_context_text(recap_json)
            prior_narrations = self._prior_narrations_list(recap_json)
            chat_window_turns = [int(ex["turn"]) for ex in self.recent_exchanges]
            # Only show opening while within the initial window of a new campaign
            show_opening = (
                self.opening_text
                if (self.opening_text and not resumed_this_turn and len(self.recent_exchanges) < self.chat_window)
                else None
            )

            narration: str | None = None
            failure_reason: str | None = None

            # Rule 5: track questions already raised BEFORE this turn so we only pause on fresh NPC questions
            already_raised_questions: set[tuple[str, str]] = set()
            for p_item in scene_before.get("people") or []:
                if not isinstance(p_item, dict):
                    continue
                p_id = str(p_item.get("id") or "")
                for req_item in p_item.get("requests") or []:
                    if isinstance(req_item, dict) and req_item.get("ask_player"):
                        already_raised_questions.add((p_id, str(req_item["ask_player"]).strip()))
                for ans_item in p_item.get("remembered_answers") or []:
                    if isinstance(ans_item, dict) and ans_item.get("question"):
                        already_raised_questions.add((p_id, str(ans_item["question"]).strip()))
            fresh_npc_question: dict[str, str] | None = None

            for round_idx in range(self.max_rounds + 1):
                must_narrate = round_idx == self.max_rounds
                confirm_guidance = (
                    self._confirm_guidance_for_turn(
                        scene_json=scene_json,
                        created_ids_this_turn=created_ids_this_turn,
                        player_line=clean_line,
                        prior_context_text=prior_context,
                        prior_narrations=prior_narrations,
                    )
                    if (command_results and not must_narrate)
                    else []
                )
                extra_sections = self._extra_prompt_sections(
                    scene_json=scene_json,
                    round_idx=round_idx,
                )
                prompt = build_play_prompt(
                    trimmed_guide=self.trimmed_guide,
                    scene_json=scene_json,
                    recent_exchanges=self.recent_exchanges,
                    player_line=clean_line,
                    recap_json=recap_json,
                    opening_text=show_opening,
                    pending_proposal_details=self._pending_details_for_scene(scene_json) or None,
                    command_results=command_results or None,
                    confirm_guidance=confirm_guidance or None,
                    extra_sections=extra_sections or None,
                    must_narrate=must_narrate,
                )

                parsed: dict[str, Any] | None = None
                last_parse_err = ""
                for fmt_attempt in range(2):
                    call_prompt = (
                        prompt
                        if fmt_attempt == 0
                        else (
                            prompt
                            + f"\n\nFORMAT CORRECTION: Your previous reply could not be parsed ({last_parse_err}). "
                            + 'Return ONLY a single valid JSON object with keys "commands" and "narration".'
                        )
                    )
                    t_call = time.monotonic()
                    try:
                        resp = self.model_fn(call_prompt, self.model)
                    except Exception as exc:
                        wall_s = time.monotonic() - t_call
                        model_wall_seconds += wall_s
                        failure_reason = f"Model call failed: {exc}"
                        storyteller_inputs.append({
                            "round": round_idx,
                            "format_attempt": fmt_attempt,
                            "prompt": call_prompt,
                            "recap_included": recap_json is not None,
                            "chat_window_turns": chat_window_turns,
                            "scene_time": scene_json.get("time"),
                            "scene_place": (scene_json.get("place") or {}).get("id"),
                            "raw_response": None,
                            "parsed": None,
                            "parse_error": failure_reason,
                            "wall_seconds": round(wall_s, 3),
                            "model_seconds": 0.0,
                            "startup_overhead_seconds": round(wall_s, 3),
                            "input_tokens": 0,
                            "output_tokens": 0,
                            "thinking_tokens": 0,
                            "cache_read_tokens": 0,
                            "total_tokens": 0,
                        })
                        break

                    wall_s = resp.wall_seconds if resp.wall_seconds > 0 else (time.monotonic() - t_call)
                    model_s = float(resp.duration_seconds or 0.0)
                    model_wall_seconds += wall_s
                    model_reported_seconds += model_s
                    total_in_tok += resp.input_tokens
                    total_out_tok += resp.output_tokens
                    total_think_tok += resp.thinking_tokens
                    total_cache_tok += resp.cache_read_tokens
                    total_tok += resp.total_tokens

                    call_rec: dict[str, Any] = {
                        "round": round_idx,
                        "format_attempt": fmt_attempt,
                        "prompt": call_prompt,
                        "recap_included": recap_json is not None,
                        "chat_window_turns": chat_window_turns,
                        "scene_time": scene_json.get("time"),
                        "scene_place": (scene_json.get("place") or {}).get("id"),
                        "raw_response": resp.text,
                        "wall_seconds": round(wall_s, 3),
                        "model_seconds": round(model_s, 3),
                        "startup_overhead_seconds": round(max(0.0, wall_s - model_s), 3),
                        "input_tokens": resp.input_tokens,
                        "output_tokens": resp.output_tokens,
                        "thinking_tokens": resp.thinking_tokens,
                        "cache_read_tokens": resp.cache_read_tokens,
                        "total_tokens": resp.total_tokens,
                    }

                    try:
                        obj = extract_json_object(resp.text)
                        cmds = obj.get("commands")
                        narr = obj.get("narration")
                        raw_details = obj.get("details")
                        if cmds is None:
                            cmds = []
                        if not isinstance(cmds, list):
                            raise ValueError("'commands' must be a list of command arrays")
                        if cmds and not all(
                            isinstance(c, list) and all(isinstance(t, str) for t in c) for c in cmds
                        ):
                            raise ValueError("each entry in 'commands' must be a list of strings")
                        details_list: list[dict[str, str]] = []
                        if isinstance(raw_details, list):
                            for item in raw_details:
                                if (
                                    isinstance(item, dict)
                                    and isinstance(item.get("person"), str)
                                    and isinstance(item.get("subject"), str)
                                    and isinstance(item.get("text"), str)
                                    and item["person"].strip()
                                    and item["subject"].strip()
                                    and item["text"].strip()
                                ):
                                    details_list.append({
                                        "person": item["person"].strip(),
                                        "subject": item["subject"].strip(),
                                        "text": item["text"].strip(),
                                    })
                        if must_narrate:
                            cmds = []
                        if not cmds and (not isinstance(narr, str) or not narr.strip()):
                            raise ValueError("must provide non-empty 'narration' when 'commands' is empty")
                        call_rec["parsed"] = {"commands": cmds, "narration": narr, "details": details_list}
                        call_rec["parse_error"] = None
                        storyteller_inputs.append(call_rec)
                        parsed = {"commands": cmds, "narration": narr, "details": details_list}
                        break
                    except Exception as exc:
                        last_parse_err = str(exc)
                        call_rec["parsed"] = None
                        call_rec["parse_error"] = last_parse_err
                        storyteller_inputs.append(call_rec)

                if failure_reason is not None:
                    break

                if parsed is None:
                    failure_reason = f"Malformed storyteller reply: {last_parse_err}"
                    break

                cmds = parsed["commands"]
                if cmds and not must_narrate:
                    ran_any_engine = False
                    for raw_cmd in cmds[:MAX_COMMANDS_PER_ROUND]:
                        # Rule 5: Do not run a scene-leaving move, wait, or multi-hour job work right over
                        # a fresh question an NPC just asked the player in this same turn.
                        is_scene_advancing = bool(
                            raw_cmd
                            and (
                                raw_cmd[0] in ("move", "wait", "advance")
                                or (raw_cmd[0] == "job" and len(raw_cmd) >= 2 and raw_cmd[1] == "work")
                            )
                        )
                        if fresh_npc_question is not None and is_scene_advancing:
                            command_results.append({
                                "command": raw_cmd,
                                "rejected": True,
                                "blocked_by_runner": True,
                                "rc": 2,
                                "duration_seconds": 0.0,
                                "output": {
                                    "ok": False,
                                    "reason": (
                                        f"Paused before '{' '.join(raw_cmd)}' because {fresh_npc_question['person']} "
                                        f"just asked the player: \"{fresh_npc_question['question']}\". "
                                        "Stay in the room and let the player answer first before leaving or running the shift."
                                    ),
                                },
                            })
                            continue

                        res, new_prop = self._execute_guarded_command(
                            raw_cmd,
                            player_line=clean_line,
                            scene_json=scene_json,
                            created_this_turn=created_ids_this_turn,
                            prior_context_text=prior_context,
                            prior_narrations=prior_narrations,
                        )
                        engine_seconds += float(res.get("duration_seconds") or 0.0)
                        command_results.append(res)
                        if not res.get("rejected"):
                            ran_any_engine = True
                            if raw_cmd and raw_cmd[0] == "talk":
                                out_data = (res.get("output") or {}).get("data")
                                if isinstance(out_data, dict):
                                    fq = _extract_fresh_npc_question(
                                        out_data,
                                        already_raised_questions=already_raised_questions,
                                    )
                                    if fq is not None:
                                        fresh_npc_question = fq
                        if new_prop:
                            pid = new_prop["proposal_id"]
                            proposals_created_this_turn[pid] = new_prop
                            self.proposals[pid] = new_prop
                            created_ids_this_turn.add(pid)
                    if ran_any_engine:
                        scene_json = self.bridge.get_scene()
                        engine_seconds += self.bridge.last_exec_seconds
                    continue

                narration = str(parsed["narration"] or "").strip()

                # Fifteenth Part 3: check candidate narration against recent replies once for repeated line,
                # re-introduction, or repeated unsolicited tariff, and ask once for a revision if flagged.
                rep_issue = check_narration_repetition(
                    narration,
                    player_line=clean_line,
                    recent_exchanges=self.recent_exchanges,
                    command_results=command_results,
                    scene_json=scene_json,
                )
                if rep_issue is not None:
                    rev_prompt = (
                        prompt
                        + f"\n\nREVISION NEEDED (one retry only): Your previous draft narration was flagged: {rep_issue} "
                        + "Answer what the player just said directly first, honouring `people[*].memory`, without repeating "
                        + "that line, re-introducing an already-met person, or listing an unsolicited tariff/price/desk. "
                        + 'Output ONLY valid JSON with `"commands": []` and your revised `"narration"`.'
                    )
                    t_rev = time.monotonic()
                    try:
                        rev_resp = self.model_fn(rev_prompt, self.model)
                        rev_wall = time.monotonic() - t_rev
                        model_wall_seconds += rev_wall
                        model_reported_seconds += float(rev_resp.duration_seconds or 0.0)
                        total_in_tok += rev_resp.input_tokens
                        total_out_tok += rev_resp.output_tokens
                        total_think_tok += rev_resp.thinking_tokens
                        total_cache_tok += rev_resp.cache_read_tokens
                        total_tok += rev_resp.total_tokens
                        rev_obj = extract_json_object(rev_resp.text)
                        rev_narr = rev_obj.get("narration")
                        if isinstance(rev_narr, str) and rev_narr.strip():
                            narration = rev_narr.strip()
                    except Exception:
                        pass

                # Persist any safe per-person invented details returned with the narration via the one validated command
                saved_any_detail = False
                for det in (parsed.get("details") or [])[:4]:
                    det_cmd = [
                        "detail",
                        "add",
                        det["person"],
                        "--subject",
                        det["subject"],
                        "--text",
                        det["text"],
                    ]
                    det_res = self.bridge.run_narrator_command(det_cmd)
                    engine_seconds += float(det_res.get("duration_seconds") or 0.0)
                    command_results.append(det_res)
                    if not det_res.get("rejected") and det_res.get("rc") == 0:
                        saved_any_detail = True

                # Fifteenth Part 1: record both sides of every spoken exchange via one command (`record`)
                already_recorded_with: set[str] = set()
                spoken_targets: list[tuple[str, str, str]] = []
                for cr in command_results:
                    cmd = cr.get("command") or []
                    out = cr.get("output") or {}
                    if not cmd or not out.get("ok") or not isinstance(out.get("data"), dict):
                        continue
                    if cmd[0] == "record" and out["data"].get("exchange_id"):
                        already_recorded_with.add(str(out["data"].get("with") or ""))
                    elif cmd[0] == "talk":
                        pinfo = out["data"].get("person") or {}
                        pid = str(pinfo.get("id") or "")
                        if pid and pid not in already_recorded_with and not any(t[0] == pid for t in spoken_targets):
                            spoken_targets.append((
                                pid,
                                str(out["data"].get("act") or ""),
                                str(out["data"].get("topic") or ""),
                            ))
                recorded_any_ex = False
                for pid, act_val, subj_val in spoken_targets[:3]:
                    rec_cmd = [
                        "record",
                        "--with",
                        pid,
                        "--player-said",
                        clean_line[:350],
                        "--npc-said",
                        narration[:550],
                    ]
                    if act_val:
                        rec_cmd.extend(["--act", act_val])
                    if subj_val:
                        rec_cmd.extend(["--subject", subj_val[:180]])
                    rec_res = self.bridge.run_narrator_command(rec_cmd)
                    engine_seconds += float(rec_res.get("duration_seconds") or 0.0)
                    if not rec_res.get("rejected") and rec_res.get("rc") == 0:
                        recorded_any_ex = True

                if saved_any_detail or recorded_any_ex:
                    scene_json = self.bridge.get_scene()
                    engine_seconds += self.bridge.last_exec_seconds
                break

            if failure_reason is not None or not narration:
                # Roll back save to pre-turn snapshot so the save is completely unchanged!
                save_restored = False
                if snapshot_taken and snapshot_path.exists():
                    _restore_snapshot(snapshot_path, self.save_path)
                    chk = self.bridge.check_integrity()
                    engine_seconds += self.bridge.last_exec_seconds
                    save_restored = bool(chk.get("ok"))
                for pid in created_ids_this_turn:
                    self.proposals.pop(pid, None)

                total_s = time.monotonic() - t_turn_start
                startup_s = max(0.0, model_wall_seconds - model_reported_seconds)
                timing = {
                    "total_seconds": round(total_s, 3),
                    "engine_seconds": round(engine_seconds, 3),
                    "model_wall_seconds": round(model_wall_seconds, 3),
                    "model_reported_seconds": round(model_reported_seconds, 3),
                    "model_startup_seconds": round(startup_s, 3),
                    "other_seconds": round(max(0.0, total_s - engine_seconds - model_wall_seconds), 3),
                    "rounds": len(storyteller_inputs),
                }
                tokens = {
                    "input": total_in_tok,
                    "output": total_out_tok,
                    "thinking": total_think_tok,
                    "cache_read": total_cache_tok,
                    "total": total_tok,
                }
                plain_msg = (
                    "The storyteller could not finish that turn "
                    f"({failure_reason or 'empty reply'}). "
                    + (
                        "Your save was left unchanged — please try your line again."
                        if save_restored
                        else "Please check the save before continuing."
                    )
                )
                logged_inputs = (
                    storyteller_inputs
                    if self.store_prompts_in_transcript
                    else [{k: v for k, v in item.items() if k != "prompt"} for item in storyteller_inputs]
                )
                self.transcript.append({
                    "kind": "turn",
                    "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "session_id": self.session_id,
                    "turn": next_turn,
                    "ok": False,
                    "resumed": resumed_this_turn,
                    "player": clean_line,
                    "narration": None,
                    "error": failure_reason or "empty reply",
                    "save_restored": save_restored,
                    "commands_run": command_results,
                    "storyteller_inputs": logged_inputs,
                    "timing": timing,
                    "tokens": tokens,
                })
                return TurnResult(
                    ok=False,
                    turn=next_turn,
                    player=clean_line,
                    narration=plain_msg,
                    error=failure_reason or "empty reply",
                    save_restored=save_restored,
                    resumed=resumed_this_turn,
                    commands_run=command_results,
                    timing=timing,
                    tokens=tokens,
                    storyteller_inputs=storyteller_inputs,
                    scene_before=scene_before,
                    scene_after=scene_json,
                    recap_used=recap_json,
                )

            # Turn succeeded: commit in-memory bounded window & append transcript entry.
            self.turn_counter = next_turn
            self.needs_recap_on_next_turn = False
            self.shown_narrations.append(narration)
            if self.chat_window > 0:
                self.recent_exchanges.append({
                    "turn": next_turn,
                    "player": clean_line,
                    "narration": narration,
                })
                if len(self.recent_exchanges) > self.chat_window:
                    self.recent_exchanges = self.recent_exchanges[-self.chat_window:]
                if len(self.recent_exchanges) >= self.chat_window:
                    self.opening_text = None

            total_s = time.monotonic() - t_turn_start
            startup_s = max(0.0, model_wall_seconds - model_reported_seconds)
            timing = {
                "total_seconds": round(total_s, 3),
                "engine_seconds": round(engine_seconds, 3),
                "model_wall_seconds": round(model_wall_seconds, 3),
                "model_reported_seconds": round(model_reported_seconds, 3),
                "model_startup_seconds": round(startup_s, 3),
                "other_seconds": round(max(0.0, total_s - engine_seconds - model_wall_seconds), 3),
                "rounds": len(storyteller_inputs),
            }
            tokens = {
                "input": total_in_tok,
                "output": total_out_tok,
                "thinking": total_think_tok,
                "cache_read": total_cache_tok,
                "total": total_tok,
            }

            logged_inputs = (
                storyteller_inputs
                if self.store_prompts_in_transcript
                else [{k: v for k, v in item.items() if k != "prompt"} for item in storyteller_inputs]
            )
            self.transcript.append({
                "kind": "turn",
                "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "session_id": self.session_id,
                "turn": next_turn,
                "ok": True,
                "resumed": resumed_this_turn,
                "player": clean_line,
                "narration": narration,
                "error": None,
                "save_restored": False,
                "commands_run": command_results,
                "proposals_created": proposals_created_this_turn,
                "storyteller_inputs": logged_inputs,
                "timing": timing,
                "tokens": tokens,
                "scene_time_after": scene_json.get("time"),
                "scene_place_after": (scene_json.get("place") or {}).get("id"),
                "money_after": (scene_json.get("player") or {}).get("money"),
            })
            return TurnResult(
                ok=True,
                turn=next_turn,
                player=clean_line,
                narration=narration,
                resumed=resumed_this_turn,
                commands_run=command_results,
                timing=timing,
                tokens=tokens,
                storyteller_inputs=storyteller_inputs,
                scene_before=scene_before,
                scene_after=scene_json,
                recap_used=recap_json,
            )
        finally:
            if snapshot_path.exists():
                snapshot_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

_EXIT_WORDS = frozenset({"quit", "exit", "/quit", "/exit", ":q"})


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Play Methuselah with a sealed save and an isolated AI storyteller."
    )
    p.add_argument("--save", required=True, help="Path to the Methuselah SQLite save file.")
    p.add_argument("--new", action="store_true", help="Create a new sealed campaign at --save.")
    p.add_argument("--seed", type=int, default=1, help="Campaign seed for --new (default: 1).")
    p.add_argument("--player", default=None, help="Player character name for --new.")
    p.add_argument(
        "--clock",
        choices=["real", "test"],
        default="real",
        help="Clock mode for --new (default: real).",
    )
    p.add_argument("--force", action="store_true", help="Overwrite an existing save with --new.")
    p.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Storyteller model for agy (default: {DEFAULT_MODEL}).",
    )
    p.add_argument(
        "--say",
        default=None,
        help="Run a single player turn and exit (for scripts or automated play).",
    )
    p.add_argument(
        "--resume",
        action="store_true",
        help="Treat this invocation as resuming a fresh session (clears chat window and uses recap).",
    )
    p.add_argument(
        "--window",
        type=int,
        default=DEFAULT_CHAT_WINDOW,
        help=f"Max recent exchanges kept in chat memory (default: {DEFAULT_CHAT_WINDOW}).",
    )
    p.add_argument(
        "--show-timing",
        action="store_true",
        help="Print per-turn timing and token stats to stderr.",
    )
    return p


def _format_timing_line(res: TurnResult) -> str:
    t = res.timing
    tok = res.tokens
    return (
        f"[turn {res.turn}: {t.get('total_seconds', 0):.2f}s total "
        f"(model={t.get('model_reported_seconds', 0):.2f}s, "
        f"startup={t.get('model_startup_seconds', 0):.2f}s, "
        f"engine={t.get('engine_seconds', 0):.2f}s, "
        f"rounds={t.get('rounds', 0)}) | "
        f"tokens={tok.get('total', 0):,} (in={tok.get('input', 0):,}, out={tok.get('output', 0):,}, "
        f"think={tok.get('thinking', 0):,})]"
    )


def main(
    argv: list[str] | None = None,
    *,
    model_fn: ModelCallable | None = None,
) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    session = PlaySession(
        save_path=Path(args.save),
        model=args.model,
        chat_window=args.window,
        model_fn=model_fn,
    )

    try:
        if args.new:
            chosen_player = args.player
            if chosen_player is None and args.say is None and sys.stdin.isatty():
                try:
                    entered = input("Your name (leave blank for default): ").strip()
                    if entered:
                        chosen_player = entered
                except EOFError:
                    chosen_player = None
            created = session.start_new(
                seed=args.seed,
                player_name=chosen_player,
                clock_mode=args.clock,
                force=args.force,
            )
            opening = str(created.get("opening") or "").strip()
            if opening:
                print(opening, flush=True)
                if args.say is not None:
                    print("", flush=True)
        else:
            # Interactive startup on an existing save always resumes cleanly from recap
            force_resume = bool(args.resume or args.say is None)
            recap = session.open_existing(force_resume=force_resume)
            if args.say is None and recap:
                sents = recap.get("sentences") or []
                if sents:
                    print("\n".join(sents[:3]), flush=True)
                    print("", flush=True)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr, flush=True)
        return 2

    # One-shot mode (--say)
    if args.say is not None:
        if not args.say.strip():
            print("Error: --say line cannot be empty.", file=sys.stderr, flush=True)
            return 2
        res = session.run_turn(args.say)
        print(res.narration, flush=True)
        if args.show_timing:
            print(_format_timing_line(res), file=sys.stderr, flush=True)
        return 0 if res.ok else 1

    # Interactive mode
    turns_played = 0
    is_tty = sys.stdin.isatty()
    try:
        while True:
            try:
                if is_tty:
                    line = input("\n> ")
                else:
                    raw = sys.stdin.readline()
                    if not raw:
                        break
                    line = raw
            except EOFError:
                break
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.lower() in _EXIT_WORDS:
                break
            res = session.run_turn(stripped)
            turns_played += 1
            print("", flush=True)
            print(res.narration, flush=True)
            if args.show_timing:
                print(_format_timing_line(res), file=sys.stderr, flush=True)
    except KeyboardInterrupt:
        print("", flush=True)
    finally:
        if turns_played > 0:
            session.end_session()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

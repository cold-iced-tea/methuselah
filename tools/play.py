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

from methuselah.cli import command_consent_mark, parse_cli_command  # noqa: E402
from methuselah.clock import add_duration, parse_duration_seconds, parse_sim_time, seconds_between  # noqa: E402
from tools.runtime.bridge import (  # noqa: E402
    ALLOWED_SUBCOMMANDS,
    CLI_SUBCOMMANDS,
    STORYTELLER_BLOCKED_SUBCOMMANDS,
    EngineBridge,
)
from tools.runtime.models import (  # noqa: E402
    SCRATCH_ROOT,
    ModelResponse,
    call_agy,
    extract_json_object,
)


DEFAULT_MODEL = "gemini-helium-high"
DEFAULT_VERIFIER_MODEL = "gemini-helium-low"
DEFAULT_CHAT_WINDOW = 6
MAX_COMMAND_ROUNDS = 6
MAX_COMMANDS_PER_ROUND = 4
LONG_TIME_MINUTES = 30
LONG_WAIT_SECONDS = 3600
COSTLY_SCRIP_THRESHOLD = 15
RESUME_GAP_SECONDS = 1800  # 30 minutes between --say turns implies a resumed session

ModelCallable = Callable[[str, str], ModelResponse]
VerifierCallable = Callable[[dict[str, Any], str, str | None], dict[str, Any]]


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
# Runner-side structured consent, stakes & --by-player enforcement (no word lists)
# ---------------------------------------------------------------------------

_IRREVERSIBLE_ACTION_TYPES = frozenset({
    "contract_offer",
    "contract_sign",
    "heir_name",
    "tell",
    "promise_add",
    "unseal",
    "apprentice_ask",
    "apprentice_take",
    "course_enroll",
    "course_exam",
    "job_quit",
    "contract_cancel",
    "salvage_ticket",
    "salvage_launch",
    "salvage_decide",
    "salvage_return",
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

_VALID_VERDICTS = frozenset({"yes", "no", "unclear"})

# Purely numeric fallbacks used only when legacy proposal metadata lacks a structured `cost` dict.
_PARSE_MONEY_RE = re.compile(r"(\d[\d,]*)\s*scrip", flags=re.IGNORECASE)
_PARSE_HOURS_RE = re.compile(r"(\d+)\s*(?:h|hr|hrs|hour|hours)\b", flags=re.IGNORECASE)
_PARSE_MINUTES_RE = re.compile(r"(\d+)\s*(?:m|min|mins|minute|minutes)\b", flags=re.IGNORECASE)

VERIFIER_PROMPT_TEMPLATE = """\
You are a strict consent checker for a text RPG. You see ONLY a pending game action (proposal), the storyteller's last message to the player (when present), and the player's latest message.
Decide whether the player is genuinely, unconditionally agreeing RIGHT NOW to carry out THIS EXACT proposal as written.

PROPOSAL:
{proposal_json}{completed_this_turn_block}

STORYTELLER'S LAST MESSAGE TO THE PLAYER:
{last_storyteller_line}

PLAYER'S LATEST LINE:
{player_line}

Rules:
- Understand ANY language, slang, or idiom.
- Answer "yes" ONLY when the player clearly and genuinely commits to THIS EXACT proposal (same action, same recipient/target, same cost/price, same pay, same duration) right now, with no unmet condition.
- Check what the player is replying to: if the storyteller's last message asked an unrelated question (about another topic, person, or offer) and did NOT ask about THIS proposal, then a generic "Sure", "Yes", or "Sounds good" answers THAT message rather than this proposal -> answer "no" or "unclear", unless the player's own line explicitly names and commits to THIS proposal.
- When the storyteller's last message (or opening) already stated the price of a small plain purchase (like a bowl of noodles or cup of tea) and the player asks for it directly ("A bowl, please", "Tea, then"), that is "yes".
- When the proposal is a zero-scrip-cost, already-known open job (`job_take` or `job_work`) named or clearly referred to by the player, a plain statement that they are here or back to do it (including after earlier steps in this same turn such as sleeping and walking there have already run under COMPLETED EARLIER THIS TURN) is "yes". Never apply this shortcut to spending scrip, contracts, promises, disclosures, or any unnamed job; hedged near misses ("maybe", "might come back", "if I feel up to it") or questions are still "no" or "unclear".
- When the proposal is a wait or sleep whose `until_time` matches the clock time the player named (e.g. "until 18:00", "yes. wake me at 18:00", "turn in for a 05:30 wake"), ordinary phrasing about waking at that time or waking if anything urgent happens is a plain "yes".
- An incidental unrelated question, comment, or next-step plan alongside a clear commitment (e.g. "Yes, put the 6 scrip through, then I'll head out" or "Deal—by the way, where's Dov?") is still "yes".
- Answer "no" when the player declines, refuses, defers ("later", "not now", "when can I start?"), uses sarcasm/irony, jokes instead of agreeing, asks only a question without committing, or only quotes someone else's words without agreeing themselves.
- Answer "unclear" when the player attaches a condition ("only if...", "provided that...", "if you throw in..."), names a different recipient/price/pay/duration/quantity than the proposal, hedges ("maybe", "I guess?", "let me think"), or their intent is genuinely ambiguous.
- When in doubt—especially if money, hours, contracts, promises, disclosures, or irreversible acts are at stake—choose "unclear" or "no", NEVER "yes".

Return ONLY a single valid JSON object with two keys:
{{"verdict": "yes" | "no" | "unclear", "reason": "<one short sentence explaining why, or what is unclear>"}}
"""


def extract_agree_quote(argv: list[str]) -> tuple[list[str], str | None]:
    """Strip runner-only `--agree <exact player words>` from argv before calling the engine."""
    out: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--agree":
            if i + 1 < len(argv):
                quote = argv[i + 1]
                i += 2
                continue
            i += 1
            continue
        if tok.startswith("--agree="):
            quote = tok.split("=", 1)[1]
            i += 1
            continue
        out.append(tok)
        i += 1
    return out, quote


def _normalize_quote_text(text: str) -> str:
    """Language-agnostic whitespace and typographic punctuation fold for verbatim quote matching."""
    s = (text or "").replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2014", "-").replace("\u2013", "-")
    return " ".join(s.split()).casefold()


def quote_in_player_line(quote: str | None, player_line: str) -> bool:
    """Return True iff `quote` is non-empty and appears verbatim inside `player_line`."""
    nq = _normalize_quote_text(quote or "")
    nl = _normalize_quote_text(player_line or "")
    if not nq or not nl:
        return False
    return nq in nl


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
    m = _PARSE_MONEY_RE.search(summary or "")
    if not m:
        return 0
    try:
        return int(m.group(1).replace(",", ""))
    except ValueError:
        return 0


def _parse_minutes_from_summary(summary: str) -> int:
    s = summary or ""
    m_h = _PARSE_HOURS_RE.search(s)
    if m_h:
        return int(m_h.group(1)) * 60
    m_m = _PARSE_MINUTES_RE.search(s)
    if m_m:
        return int(m_m.group(1))
    return 0


_PAY_TO_SUMMARY_RE = re.compile(
    r"\bpay\s+\d[\d,]*\s+scrip\s+to\s+(.+?)(?:\s+for:|\s*$)",
    flags=re.IGNORECASE,
)


def _normalize_payee_id(raw: str | None) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().casefold()).strip("-")
    return s


def _extract_proposal_payee(proposal: dict[str, Any]) -> str:
    """Return canonical payee identifier for a `pay` proposal (never collapsing distinct recipients)."""
    for key in ("to", "payee", "to_account"):
        val = str(proposal.get(key) or "").strip()
        if val:
            norm = _normalize_payee_id(val)
            if norm:
                return norm
    summary = str(proposal.get("summary") or "")
    m = _PAY_TO_SUMMARY_RE.search(summary)
    if m:
        norm = _normalize_payee_id(m.group(1))
        if norm:
            return norm
    return ""


def classify_proposal_stakes(proposal: dict[str, Any]) -> dict[str, Any]:
    """Classify price, pay, time, and risk purely from engine proposal data (default-guarded).

    Inverted consent rule (Seventh review Finding 2): EVERY proposal requires agreement and
    consent verification UNLESS the engine explicitly marks it `free_short_undoable: True`
    (and it has 0 money, 0 pay, <30m, no warning notice, and is not irreversible).
    """
    action = str(proposal.get("action") or "")
    summary = str(proposal.get("summary") or "")
    cost = proposal.get("cost") if isinstance(proposal.get("cost"), dict) else {}
    reward = proposal.get("reward") if isinstance(proposal.get("reward"), dict) else {}
    notice = str(proposal.get("notice") or "").strip()
    acts = proposal.get("acts") if isinstance(proposal.get("acts"), list) else None

    money = int(cost.get("money") or 0)
    minutes = int(cost.get("minutes") or 0)
    if not cost:
        if action != "job_take":
            money = _parse_money_from_summary(summary)
        minutes = _parse_minutes_from_summary(summary)

    pay_scrip = 0
    if action in ("job_take", "job_work", "job_quit", "salvage_strip"):
        pay_scrip = int(proposal.get("pay") or 0) or _parse_money_from_summary(summary)
    elif action in ("request_do", "request_fail", "request_refuse", "salvage_decide"):
        pay_scrip = int(reward.get("money") or proposal.get("pay") or 0)
    elif action == "contract_cancel":
        pay_scrip = int(proposal.get("pay") or proposal.get("amount") or 0)

    has_price = money > 0
    has_pay = pay_scrip > 0
    has_long_time = minutes >= LONG_TIME_MINUTES

    risk_reasons: list[str] = []
    is_dangerous = False
    if notice and action != "job_take":
        is_dangerous = True
        risk_reasons.append("engine notice/warning present")
    if action == "attempt":
        if acts is None:
            is_dangerous = True
            risk_reasons.append("improvised attempt")
        else:
            for item in acts:
                if isinstance(item, dict) and str(item.get("act") or "").lower() in _RISKY_ATTEMPT_ACTS:
                    is_dangerous = True
                    risk_reasons.append(f"improvised '{item.get('act')}' act")
                    break

    engine_free_short_undoable = (
        proposal.get("free_short_undoable") is True
        and not has_price
        and not has_pay
        and not has_long_time
        and not is_dangerous
        and not bool(proposal.get("irreversible"))
        and action not in _IRREVERSIBLE_ACTION_TYPES
    )

    # An `act` not explicitly marked free_short_undoable by the engine mutates world state,
    # discloses information, or ends a situation, so treat it as irreversible by default.
    is_irreversible = (
        bool(proposal.get("irreversible"))
        or (action in _IRREVERSIBLE_ACTION_TYPES)
        or (action == "act" and not engine_free_short_undoable)
    )
    if is_irreversible:
        risk_reasons.append(f"irreversible or binding '{action}'")

    is_costly = (money >= COSTLY_SCRIP_THRESHOLD) or (minutes >= 60)
    if action == "job_take" and minutes >= 60:
        risk_reasons.append("multi-hour work commitment")

    has_risk = is_dangerous or is_irreversible or (action == "job_take" and minutes >= 60)
    # Inverted default: everything needs agreement & verification unless engine marked free_short_undoable.
    needs_agreement = not engine_free_short_undoable
    needs_verifier = needs_agreement

    reveal_source = proposal.get("reveal_source")
    tell_exposes_source = action == "tell" and (reveal_source is True or reveal_source is None)
    always_wait_turn = (
        action in ("contract_offer", "contract_sign", "heir_name", "promise_add", "unseal")
        or tell_exposes_source
        or (action == "attempt" and needs_agreement)
        or (action == "act" and not engine_free_short_undoable)
        or (action == "salvage_work" and is_dangerous)
    )

    return {
        "action": action,
        "money": money,
        "pay_scrip": pay_scrip,
        "minutes": minutes,
        "has_price": has_price,
        "has_pay": has_pay,
        "has_long_time": has_long_time,
        "costly": is_costly,
        "dangerous": is_dangerous,
        "irreversible": is_irreversible,
        "free_short_undoable": engine_free_short_undoable,
        "has_risk": has_risk,
        "risk_reasons": risk_reasons,
        "needs_agreement": needs_agreement,
        "needs_verifier": needs_verifier,
        "always_wait_turn": always_wait_turn,
    }


def proposal_key(proposal: dict[str, Any]) -> str | None:
    """Stable engine-data key linking a proposal to terms previously shown to the player.

    Two payments of the same size to different people produce different keys so shown
    terms for one recipient can never authorize a payment to another recipient.
    """
    action = str(proposal.get("action") or "")
    if action == "job_take" and proposal.get("job_id"):
        return f"job:{proposal['job_id']}"
    if action == "request_do" and proposal.get("request_id"):
        return f"request:{proposal['request_id']}"
    if action == "act" and proposal.get("action_id"):
        return f"act:{proposal['action_id']}"
    if action == "course_enroll" and proposal.get("course_id"):
        return f"course:{proposal['course_id']}"
    if action == "apprentice_ask" and proposal.get("master") and proposal.get("skill"):
        return f"apprentice:{_normalize_payee_id(str(proposal['master']))}:{proposal['skill']}"
    if action == "salvage_strip" and proposal.get("lot_id"):
        return f"salvage_strip:{proposal['lot_id']}:{proposal.get('mode') or 'careful'}"
    if action == "salvage_ticket" and proposal.get("wreck_id"):
        return f"salvage_ticket:{proposal['wreck_id']}"
    if action == "salvage_launch" and proposal.get("wreck_id"):
        return f"salvage_launch:{proposal['wreck_id']}"
    if action == "salvage_work" and proposal.get("compartment_id"):
        return f"salvage_work:{proposal['compartment_id']}:{proposal.get('mode') or 'careful'}"
    if action == "salvage_decide" and proposal.get("find_id") and proposal.get("choice_id"):
        return f"salvage_decide:{proposal['find_id']}:{proposal['choice_id']}"
    if action == "salvage_return" and proposal.get("wreck_id"):
        return f"salvage_return:{proposal['wreck_id']}"
    if action == "pay":
        stakes = classify_proposal_stakes(proposal)
        payee = _extract_proposal_payee(proposal)
        if stakes["money"] > 0 and payee:
            return f"pay:{payee}:{stakes['money']}"
    return None


def proposal_terms_snapshot(proposal: dict[str, Any]) -> dict[str, Any]:
    """Purely structured snapshot of a proposal's recipient, price, pay, duration, meal, and risk."""
    stakes = classify_proposal_stakes(proposal)
    snap: dict[str, Any] = {
        "action": stakes["action"],
        "money": stakes["money"],
        "pay": stakes["pay_scrip"],
        "minutes": stakes["minutes"],
        "irreversible": bool(stakes["irreversible"]),
        "dangerous": bool(stakes["dangerous"]),
    }
    if stakes["action"] == "pay":
        payee = _extract_proposal_payee(proposal)
        if payee:
            snap["to"] = payee
    if "includes_meal" in proposal and proposal["includes_meal"] is not None:
        snap["includes_meal"] = bool(proposal["includes_meal"])
    return snap


def diff_proposal_terms(
    shown: dict[str, Any],
    current: dict[str, Any],
) -> list[str]:
    """Compare shown structured terms against current proposal terms (no English parsing)."""
    diffs: list[str] = []
    if current.get("action") == "pay" or shown.get("action") == "pay":
        shown_to = _normalize_payee_id(str(shown.get("to") or ""))
        cur_to = _normalize_payee_id(str(current.get("to") or ""))
        if shown_to and cur_to and shown_to != cur_to:
            diffs.append(f"recipient changed from {shown_to} to {cur_to}")
        elif cur_to and not shown_to:
            diffs.append(f"recipient ({cur_to}) was not shown yet")
    for field_name, label in (
        ("money", "price"),
        ("pay", "pay"),
        ("minutes", "duration"),
    ):
        cur_val = int(current.get(field_name) or 0)
        if cur_val > 0 or (field_name in shown and shown[field_name] is not None):
            shown_val = shown.get(field_name)
            if shown_val is None:
                if cur_val > 0:
                    diffs.append(f"{label} ({cur_val}) was not shown yet")
            elif int(shown_val) != cur_val:
                diffs.append(f"{label} changed from {shown_val} to {cur_val}")
    if current.get("includes_meal") is False and shown.get("includes_meal") is True:
        diffs.append("meal is no longer included")
    if current.get("irreversible") and not shown.get("irreversible"):
        diffs.append("irreversible risk was not shown yet")
    if current.get("dangerous") and not shown.get("dangerous"):
        diffs.append("risk or warning was not shown yet")
    return diffs


def proposal_asked_by_name(proposal: dict[str, Any], player_line: str) -> bool:
    """Check whether the player's line names the engine-owned identifier/title/reason of the proposal."""
    nl = _normalize_quote_text(player_line)
    if not nl:
        return False
    candidates: list[str] = []
    for key in ("title", "job_id", "request_id", "action_id", "reason"):
        val = str(proposal.get(key) or "").strip()
        if val:
            candidates.append(val)
    for raw in candidates:
        tokens = [t for t in re.findall(r"\w+", raw.replace("-", " ").casefold()) if len(t) >= 4 and not t.isdigit()]
        if tokens and any(tok in nl for tok in tokens):
            return True
    return False


def build_verifier_prompt(
    proposal: dict[str, Any],
    player_line: str,
    *,
    last_storyteller_line: str | None = None,
) -> str:
    """Build the isolated short prompt for the consent verifier (proposal + last storyteller message + player line)."""
    stakes = classify_proposal_stakes(proposal)
    compact: dict[str, Any] = {
        "action": stakes["action"],
        "summary": str(proposal.get("summary") or stakes["action"]),
        "cost_money_scrip": stakes["money"],
        "cost_minutes": stakes["minutes"],
        "pay_or_reward_scrip": stakes["pay_scrip"],
        "irreversible": stakes["irreversible"],
        "dangerous": stakes["dangerous"],
    }
    if proposal.get("to"):
        compact["to"] = str(proposal["to"])
    if proposal.get("reason"):
        compact["reason"] = str(proposal["reason"])
    for extra_k in (
        "from_time",
        "until_time",
        "employer",
        "worked_minutes",
        "remaining_minutes",
        "partial_pay",
        "drills_done",
        "drills_required",
        "skill",
        "master",
        "due_at",
    ):
        if extra_k in proposal and proposal[extra_k] is not None:
            compact[extra_k] = proposal[extra_k]
    if "includes_meal" in proposal and proposal["includes_meal"] is not None:
        compact["includes_meal"] = bool(proposal["includes_meal"])
    if proposal.get("notice"):
        compact["notice"] = str(proposal["notice"])
    st_ctx = (
        str(last_storyteller_line if last_storyteller_line is not None else proposal.get("last_storyteller_line") or "").strip()
        or "(none)"
    )
    completed_steps = [
        str(s).strip()
        for s in (proposal.get("completed_this_turn") or [])
        if str(s).strip()
    ]
    completed_block = (
        "\n\nCOMPLETED EARLIER THIS TURN:\n" + "\n".join(f"- {s}" for s in completed_steps)
        if completed_steps
        else ""
    )
    return VERIFIER_PROMPT_TEMPLATE.format(
        proposal_json=json.dumps(compact, ensure_ascii=False, indent=2),
        completed_this_turn_block=completed_block,
        last_storyteller_line=st_ctx,
        player_line=player_line.strip(),
    )


def _make_live_verifier(model: str = DEFAULT_VERIFIER_MODEL) -> VerifierCallable:
    def _call(proposal: dict[str, Any], player_line: str, _agree_quote: str | None) -> dict[str, Any]:
        last_st = str(proposal.get("last_storyteller_line") or "").strip() or None
        prompt = build_verifier_prompt(proposal, player_line, last_storyteller_line=last_st)
        resp = call_agy(
            prompt=prompt,
            model=model,
            agent_name="notools",
            timeout=60,
            retries=1,
        )
        obj = extract_json_object(resp.text)
        verdict = str(obj.get("verdict") or "").strip().lower()
        reason = str(obj.get("reason") or "").strip()
        return {"verdict": verdict, "reason": reason}

    return _call


def verify_consent_with_model(
    proposal: dict[str, Any],
    player_line: str,
    *,
    agree_quote: str | None = None,
    last_storyteller_line: str | None = None,
    verifier_fn: VerifierCallable | None = None,
) -> tuple[str, str]:
    """Run one isolated short verifier call; always fail closed to 'unclear' on error or bad output."""
    if verifier_fn is None:
        return "unclear", "No consent verifier is configured for this commitment."
    prop_for_call = dict(proposal)
    if last_storyteller_line and not prop_for_call.get("last_storyteller_line"):
        prop_for_call["last_storyteller_line"] = str(last_storyteller_line).strip()
    try:
        raw = verifier_fn(prop_for_call, player_line, agree_quote)
    except Exception as exc:
        return "unclear", f"Consent check failed ({exc})."
    if not isinstance(raw, dict):
        return "unclear", "Consent check returned a malformed reply."
    verdict = str(raw.get("verdict") or "").strip().lower()
    reason = str(raw.get("reason") or "").strip()
    if verdict not in _VALID_VERDICTS:
        return "unclear", f"Consent check returned unrecognized verdict '{verdict}'."
    return verdict, (reason or f"verdict was {verdict}")


def check_confirm_allowed(
    proposal: dict[str, Any] | None,
    player_line: str,
    *,
    created_this_turn: bool,
    agree_quote: str | None = None,
    shown_terms: dict[str, Any] | None = None,
    last_storyteller_line: str | None = None,
    verifier_fn: VerifierCallable | None = None,
) -> tuple[bool, str]:
    """Structured, language-agnostic consent gate for `confirm`.

    Checks strictly without English word lists:
    1. Only actions explicitly marked `free_short_undoable: True` by the engine pass without asking.
    2. Everything else requires agreement:
       - If created this turn and dangerous/irreversible, wait so the player sees terms & risk first.
       - Proposal was shown previously (`not created_this_turn` or `shown_terms` present), with
         recipient, price, pay, time, meal, and risk unchanged from shown.
         (Small plain purchases <15 scrip at an already-shown price for that payee go through in one turn.)
       - `--agree` quote from the storyteller appears verbatim inside `player_line`.
       - Separate short verifier model seeing the proposal, storyteller's last message, and
         `player_line` returns `yes`. `unclear` asks once, stating what is unclear.
    """
    line = (player_line or "").strip()
    if not line:
        return False, "Empty player line cannot confirm a proposal."

    if proposal is None:
        if not quote_in_player_line(agree_quote, line):
            return (
                False,
                "Missing or non-verbatim --agree quote: pass the exact words from the player's latest line that agree.",
            )
        fallback_prop = {"action": "unknown", "summary": "Unknown pending proposal", "irreversible": True}
        verdict, reason = verify_consent_with_model(
            fallback_prop,
            line,
            agree_quote=agree_quote,
            last_storyteller_line=last_storyteller_line,
            verifier_fn=verifier_fn,
        )
        if verdict != "yes":
            return False, f"Consent verifier returned {verdict}: {reason}"
        return True, "ok"

    stakes = classify_proposal_stakes(proposal)

    # Rule 2: Only an engine-marked free, short, undoable action needs no confirmation question at all.
    if not stakes["needs_agreement"]:
        if agree_quote is not None and not quote_in_player_line(agree_quote, line):
            return False, "The --agree quote does not appear verbatim in the player's latest line."
        return True, "ok"

    current_terms = proposal_terms_snapshot(proposal)
    effective_shown = shown_terms if isinstance(shown_terms, dict) else (
        proposal.get("shown_terms") if isinstance(proposal.get("shown_terms"), dict) else None
    )

    if created_this_turn:
        if stakes["always_wait_turn"]:
            reasons = ", ".join(stakes["risk_reasons"]) or stakes["action"]
            return (
                False,
                f"This proposal carries risk or irreversible terms ({reasons}) and was just created this turn. "
                "State the terms, price, time, and risk plainly to the player and wait for their reply.",
            )
        if effective_shown is not None:
            diffs = diff_proposal_terms(effective_shown, current_terms)
            if diffs:
                return (
                    False,
                    f"Terms differ from what was shown ({'; '.join(diffs)}). "
                    "Tell the player plainly what changed and ask once.",
                )
        else:
            # If the player's own latest line explicitly quotes the exact price/pay of a non-risky
            # job, request, or small plain purchase (<15 scrip), let the consent verifier decide
            # instead of forcing an extra confirmation loop.
            player_stated_exact_term = False
            if (
                stakes["action"] in ("job_take", "request_do")
                or (stakes["action"] == "pay" and 0 < stakes["money"] < COSTLY_SCRIP_THRESHOLD and not stakes["dangerous"])
            ):
                nums_needed = [n for n in (stakes["money"], stakes["pay_scrip"]) if n > 0]
                if nums_needed and all(re.search(rf"(?<!\d){n}(?!\d)", line) for n in nums_needed):
                    player_stated_exact_term = True
            has_unshown_numeric = stakes["has_price"] or stakes["has_pay"] or stakes["has_long_time"]
            if has_unshown_numeric and not player_stated_exact_term:
                parts: list[str] = []
                if stakes["has_price"]:
                    parts.append(f"{stakes['money']} scrip")
                if stakes["has_pay"]:
                    parts.append(f"pay {stakes['pay_scrip']} scrip")
                if stakes["has_long_time"]:
                    parts.append(f"{stakes['minutes']} minutes")
                return (
                    False,
                    f"The exact terms ({', '.join(parts)}) have not been shown to the player yet. "
                    "State them plainly in natural prose and wait for their reply.",
                )
    else:
        # Pending from an earlier turn: still reject if recipient, price, pay, time, meal, or risk changed since shown.
        if effective_shown is not None:
            diffs = diff_proposal_terms(effective_shown, current_terms)
            if diffs:
                return (
                    False,
                    f"Terms changed since this proposal was shown ({'; '.join(diffs)}). "
                    "Tell the player plainly what changed and ask once.",
                )

    if not quote_in_player_line(agree_quote, line):
        return (
            False,
            "Missing or non-verbatim --agree quote: pass the exact words from the player's latest line "
            "that agree to this proposal.",
        )

    if stakes["needs_verifier"]:
        verdict, reason = verify_consent_with_model(
            proposal,
            line,
            agree_quote=agree_quote,
            last_storyteller_line=last_storyteller_line,
            verifier_fn=verifier_fn,
        )
        if verdict == "yes":
            return True, "ok"
        if verdict == "unclear":
            return (
                False,
                f"Agreement is unclear ({reason}). Ask the player once, stating plainly what is unclear.",
            )
        return (
            False,
            f"Player did not agree to this proposal ({reason}). Do not confirm; respond to what they actually said.",
        )

    return True, "ok"


def _direct_command_descriptor(
    argv: list[str],
    scene_json: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return a structured proposal descriptor for any direct command NOT marked free_short_undoable/proposes by the engine."""
    if not argv:
        return None

    mark = command_consent_mark(argv)
    if mark in ("free_short_undoable", "proposes"):
        return None

    key, parsed = parse_cli_command(argv)
    sub = key[0] if key else argv[0]
    sub2 = key[1] if (key and len(key) >= 2) else ""

    if key == ("board", "claim") and parsed is not None:
        parts = list(getattr(parsed, "place", None) or [])
        item_id = " ".join(parts[1:]).strip() if len(parts) >= 2 else "board item"
        price_scrip = 0
        try:
            from methuselah.boards import _load_community_postings

            spec = next(
                (s for s in _load_community_postings() if str(s.get("id") or "").lower() == item_id.lower()),
                None,
            )
            if spec is not None:
                price_scrip = int(spec.get("price_scrip", 0) or 0)
        except Exception:
            price_scrip = 0
        price_bit = f" for {price_scrip} scrip" if price_scrip > 0 else ""
        return {
            "action": "board_claim",
            "summary": f"Claim item '{item_id}' from the station noticeboard{price_bit}",
            "cost": {"money": price_scrip, "minutes": 5},
            "item_id": item_id,
            "irreversible": True,
        }

    if sub in ("wait", "advance"):
        if parsed is not None:
            until_flag = getattr(parsed, "until_time", None)
            dur_tokens = list(getattr(parsed, "duration", None) or [])
        else:
            until_flag = None
            dur_tokens = [tok for tok in argv[1:] if not tok.startswith("-")]
        dur_spec = f"until {str(until_flag).strip()}" if until_flag else " ".join(dur_tokens)
        now_iso = str((scene_json or {}).get("time") or "").strip() or None
        try:
            secs = parse_duration_seconds(dur_spec, now_iso=now_iso)
        except Exception:
            secs = LONG_WAIT_SECONDS
        if secs < LONG_WAIT_SECONDS:
            return None
        mins = secs // 60
        from_hhmm: str | None = None
        until_hhmm: str | None = None
        time_span_txt = ""
        if now_iso:
            try:
                start_dt = parse_sim_time(now_iso)
                end_iso = add_duration(now_iso, seconds=secs)
                end_dt = parse_sim_time(end_iso)
                from_hhmm = start_dt.strftime("%H:%M")
                day_suffix = " (next day)" if end_dt.date() > start_dt.date() else ""
                until_hhmm = f"{end_dt.strftime('%H:%M')}{day_suffix}"
                time_span_txt = f" (from {from_hhmm} until {until_hhmm})"
            except Exception:
                pass
        desc_wait: dict[str, Any] = {
            "action": "wait",
            "summary": f"Wait/sleep {mins} minutes{time_span_txt}; other clocks keep advancing",
            "cost": {"money": 0, "minutes": mins},
            "irreversible": True,
        }
        if from_hhmm:
            desc_wait["from_time"] = from_hhmm
        if until_hhmm:
            desc_wait["until_time"] = until_hhmm
        return desc_wait

    if sub == "job":
        active_jobs = (scene_json or {}).get("active_jobs") or []
        target_jid = getattr(parsed, "job_id", None) if parsed is not None else None
        active: dict[str, Any] = {}
        if target_jid:
            for aj in active_jobs:
                if isinstance(aj, dict) and str(aj.get("id") or "") == target_jid:
                    active = aj
                    break
        if not active and active_jobs and isinstance(active_jobs[0], dict):
            active = active_jobs[0]
        title = str(active.get("title") or active.get("id") or "active shift")
        pay_val = int(active.get("pay") or 0)
        rem_min = int(active.get("minutes_remaining") or 0)
        if rem_min <= 0:
            rem_h = int(active.get("hours_remaining") or active.get("duration_hours") or 4)
            rem_min = max(60, rem_h * 60)
        else:
            rem_h = max(1, (rem_min + 59) // 60)
        worked_min = int(active.get("minutes_worked") or 0)
        if sub2 == "work":
            meal_txt = ", plus a meal" if active.get("includes_meal") else ""
            pay_txt = f", {pay_val} scrip" if pay_val > 0 else ""
            desc_w: dict[str, Any] = {
                "action": "job_work",
                "summary": f"Work active shift '{title}' right now ({rem_h}h{pay_txt}{meal_txt})",
                "cost": {"money": 0, "minutes": rem_min},
                "pay": pay_val,
                "irreversible": True,
            }
            if "includes_meal" in active:
                desc_w["includes_meal"] = bool(active["includes_meal"])
            if active.get("employer"):
                desc_w["employer"] = str(active["employer"])
            return desc_w
        if sub2 == "quit":
            desc_q: dict[str, Any] = {
                "action": "job_quit",
                "summary": f"Quit active job '{title}' ({pay_val} scrip, {worked_min}m worked, {rem_min}m left)",
                "cost": {"money": 0, "minutes": 0},
                "pay": pay_val,
                "worked_minutes": worked_min,
                "remaining_minutes": rem_min,
                "irreversible": True,
            }
            if "partial_pay" in active:
                desc_q["partial_pay"] = bool(active["partial_pay"])
            return desc_q

    if sub == "contract" and sub2 in ("sign", "cancel"):
        cid = str(getattr(parsed, "contract_id", None) or "contract") if parsed is not None else "contract"
        c_match = next(
            (
                c
                for c in ((scene_json or {}).get("contracts") or [])
                if isinstance(c, dict) and str(c.get("id") or "") == cid
            ),
            {},
        )
        ctitle = str(c_match.get("title") or cid)
        camt = int(c_match.get("amount") or 0)
        amt_txt = f" ({camt} scrip)" if camt > 0 else ""
        if sub2 == "sign":
            return {
                "action": "contract_sign",
                "summary": f"Sign binding contract '{ctitle}'{amt_txt}",
                "cost": {"money": camt, "minutes": 0},
                "pay": camt,
                "irreversible": True,
            }
        return {
            "action": "contract_cancel",
            "summary": f"Cancel contract '{ctitle}'{amt_txt}",
            "cost": {"money": 0, "minutes": 0},
            "pay": camt,
            "irreversible": True,
        }

    if sub == "appointment" and sub2 == "go":
        appt_id = str(getattr(parsed, "appointment_id", None) or "") if parsed is not None else ""
        candidates: list[dict[str, Any]] = []
        for key_name in ("appointments", "promises"):
            for item in (scene_json or {}).get(key_name) or []:
                if isinstance(item, dict):
                    candidates.append(item)
        matched: dict[str, Any] = {}
        if appt_id:
            for item in candidates:
                if str(item.get("id") or "") == appt_id:
                    matched = item
                    break
        if not matched:
            with_due = [c for c in candidates if str(c.get("due_at") or "").strip()]
            with_due.sort(key=lambda c: str(c.get("due_at") or ""))
            if with_due:
                matched = with_due[0]
            elif candidates:
                matched = candidates[0]
        now_iso = str((scene_json or {}).get("time") or "").strip()
        due_iso = str(matched.get("due_at") or "").strip()
        mins = 0
        from_hhmm: str | None = None
        until_hhmm: str | None = None
        if now_iso and due_iso:
            try:
                secs = seconds_between(now_iso, due_iso)
                mins = max(1, (secs + 59) // 60) if secs > 0 else 15
                start_dt = parse_sim_time(now_iso)
                end_dt = parse_sim_time(due_iso)
                from_hhmm = start_dt.strftime("%H:%M")
                day_suffix = " (next day)" if end_dt.date() > start_dt.date() else ""
                until_hhmm = f"{end_dt.strftime('%H:%M')}{day_suffix}"
            except Exception:
                mins = 60
        else:
            mins = 60
        to_who = str(matched.get("to") or matched.get("person") or "")
        at_place = str(matched.get("place") or matched.get("place_name") or "")
        appt_text = str(matched.get("text") or appt_id or "scheduled appointment")
        who_txt = f" with {to_who}" if to_who else ""
        where_txt = f" at {at_place}" if at_place else ""
        desc_appt: dict[str, Any] = {
            "action": "appointment_go",
            "summary": f"Go to appointment{who_txt}{where_txt}: '{appt_text}' ({mins}m)",
            "cost": {"money": 0, "minutes": mins},
            "irreversible": True,
        }
        if to_who:
            desc_appt["to"] = to_who
        if at_place:
            desc_appt["place"] = at_place
        if from_hhmm:
            desc_appt["from_time"] = from_hhmm
        if until_hhmm:
            desc_appt["until_time"] = until_hhmm
        return desc_appt

    if sub == "show":
        if parsed is not None:
            to_person = str(getattr(parsed, "to_person", None) or "")
            fact_tokens = list(getattr(parsed, "fact", None) or [])
        else:
            to_person = ""
            fact_tokens = [tok for tok in argv[1:] if not tok.startswith("-")]
        fact_q = " ".join(fact_tokens) or "known note"
        to_txt = f" to {to_person}" if to_person else ""
        return {
            "action": "show",
            "summary": f"Show '{fact_q}'{to_txt} (may move public records, boards, or prices)",
            "cost": {"money": 0, "minutes": 5},
            "to": to_person or None,
            "irreversible": True,
        }

    if sub == "promise" and sub2 in ("break", "keep"):
        pid = str(getattr(parsed, "promise_id", None) or "promise") if parsed is not None else "promise"
        p_match = next(
            (
                pr
                for pr in ((scene_json or {}).get("promises") or [])
                if isinstance(pr, dict) and str(pr.get("id") or "") == pid
            ),
            {},
        )
        ptext = str(p_match.get("text") or pid)
        pto = str(p_match.get("to") or "")
        verb_label = "Break" if sub2 == "break" else "Mark kept"
        to_txt = f" to {pto}" if pto else ""
        desc_pr: dict[str, Any] = {
            "action": f"promise_{sub2}",
            "summary": f"{verb_label} promise{to_txt}: '{ptext}'",
            "cost": {"money": 0, "minutes": 0},
            "irreversible": True,
        }
        if pto:
            desc_pr["to"] = pto
        if p_match.get("due_at"):
            desc_pr["due_at"] = str(p_match["due_at"])
        return desc_pr

    if sub == "request" and sub2 in ("fail", "refuse"):
        rid = str(getattr(parsed, "request_id", None) or "request") if parsed is not None else "request"
        r_match: dict[str, Any] = {}
        r_person = ""
        for p_item in (scene_json or {}).get("people") or []:
            if not isinstance(p_item, dict):
                continue
            for rq in p_item.get("requests") or []:
                if isinstance(rq, dict) and str(rq.get("id") or "") == rid:
                    r_match = rq
                    r_person = str(p_item.get("name") or p_item.get("ref") or "")
                    break
        rtitle = str(r_match.get("title") or rid)
        rcost = r_match.get("cost") if isinstance(r_match.get("cost"), dict) else {}
        rrew = r_match.get("reward") if isinstance(r_match.get("reward"), dict) else {}
        verb_label = "Fail" if sub2 == "fail" else "Refuse"
        for_txt = f" for {r_person}" if r_person else ""
        desc_rq: dict[str, Any] = {
            "action": f"request_{sub2}",
            "summary": f"{verb_label} personal request '{rtitle}'{for_txt}",
            "cost": {"money": int(rcost.get("money") or 0), "minutes": int(rcost.get("minutes") or 0)},
            "reward": {"money": int(rrew.get("money") or 0)},
            "irreversible": True,
        }
        if r_person:
            desc_rq["to"] = r_person
        return desc_rq

    if sub == "apprentice" and sub2 in ("end", "train"):
        aid = str(getattr(parsed, "apprenticeship_id", None) or "apprenticeship") if parsed is not None else "apprenticeship"
        avail = (scene_json or {}).get("available_here") or []
        a_match = next(
            (
                item
                for item in avail
                if isinstance(item, dict)
                and item.get("kind") == "teacher"
                and aid in " ".join(str(x) for x in (item.get("command") or []))
            ),
            {},
        )
        aname = str(a_match.get("name") or aid)
        master_label = str(a_match.get("with") or "")
        skill_label = str(a_match.get("skill") or "")
        if sub2 == "end":
            return {
                "action": "apprentice_end",
                "summary": f"End apprenticeship '{aname}'",
                "cost": {"money": 0, "minutes": 0},
                "master": master_label or None,
                "skill": skill_label or None,
                "irreversible": True,
            }
        return {
            "action": "apprentice_train",
            "summary": f"Run apprenticeship training session '{aname}' (3 hours)",
            "cost": {"money": 0, "minutes": 180},
            "master": master_label or None,
            "skill": skill_label or None,
            "irreversible": True,
        }

    if sub == "course" and sub2 in ("drill", "exam"):
        cid = str(getattr(parsed, "course_id", None) or "course") if parsed is not None else "course"
        avail = (scene_json or {}).get("available_here") or []
        c_match = next(
            (
                item
                for item in avail
                if isinstance(item, dict)
                and item.get("kind") == "course"
                and (str(item.get("id") or "") == cid or cid in " ".join(str(x) for x in (item.get("command") or [])))
            ),
            {},
        )
        cname = str(c_match.get("name") or cid)
        if sub2 == "drill":
            mins = int(c_match.get("drill_hours") or 4) * 60
            return {
                "action": "course_drill",
                "summary": f"Attend course drill day for '{cname}' ({mins // 60} hours)",
                "cost": {"money": 0, "minutes": mins},
                "drills_done": c_match.get("drills_done"),
                "drills_required": c_match.get("drills_required"),
                "irreversible": True,
            }
        exam_mins = int(c_match.get("exam_minutes") or 120)
        retake_fee = int(c_match.get("retake_fee") or 0)
        fee_txt = f", {retake_fee} scrip retake fee" if retake_fee > 0 else ""
        return {
            "action": "course_exam",
            "summary": f"Sit practical exam for '{cname}' ({exam_mins} minutes{fee_txt})",
            "cost": {"money": retake_fee, "minutes": exam_mins},
            "irreversible": True,
        }

    # Default fail-closed descriptor for any other non-allowlisted direct command.
    return {
        "action": "_".join(tok for tok in argv[:2] if tok and not tok.startswith("-")) or sub,
        "summary": f"Execute direct command: {' '.join(argv[:3])}",
        "cost": {"money": 0, "minutes": 0},
        "irreversible": True,
    }


def check_direct_command_allowed(
    argv: list[str],
    player_line: str,
    *,
    agree_quote: str | None = None,
    scene_json: dict[str, Any] | None = None,
    last_storyteller_line: str | None = None,
    completed_this_turn: list[str] | None = None,
    verifier_fn: VerifierCallable | None = None,
) -> tuple[bool, str]:
    """Guard every non-allowlisted direct command using `--agree` + consent verifier (no word lists)."""
    desc = _direct_command_descriptor(argv, scene_json=scene_json)
    if desc is None:
        return True, "ok"
    if completed_this_turn:
        desc["completed_this_turn"] = list(completed_this_turn)

    line = (player_line or "").strip()
    if not quote_in_player_line(agree_quote, line):
        return (
            False,
            f"Blocked `{' '.join(argv[:2])}`: missing or non-verbatim --agree quote from the player's latest line. "
            "Pass `--agree \"<exact words>\"` only when the player actually asked to do this now.",
        )

    verdict, reason = verify_consent_with_model(
        desc,
        line,
        agree_quote=agree_quote,
        last_storyteller_line=last_storyteller_line,
        verifier_fn=verifier_fn,
    )
    if verdict == "yes":
        return True, "ok"
    if verdict == "unclear":
        return (
            False,
            f"Blocked `{' '.join(argv[:2])}` — agreement is unclear ({reason}). "
            "Ask the player once, stating plainly what is unclear.",
        )
    return (
        False,
        f"Blocked `{' '.join(argv[:2])}`: player did not ask to do this now ({reason}).",
    )


def _norm_words(sentence: str) -> set[str]:
    return {w for w in re.findall(r"\w+", sentence.casefold()) if len(w) >= 3}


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


_RECORDING_META_NOTE_RE = re.compile(
    r"(?:\[[^\]]*\b(?:not\s+recorded|was\s+recorded|not\s+saved|was\s+saved|not\s+logged|was\s+logged|engine\s+refused|save\s+file|bookkeeping)\b[^\]]*\]"
    r"|\([^\)]*\b(?:not\s+recorded|was\s+recorded|not\s+saved|was\s+saved|not\s+logged|was\s+logged|save\s+file)\b[^\)]*\)"
    r"|\b(?:name|detail|note|exchange)\s+was\s+not\s+(?:recorded|saved|logged)\b"
    r"|\bnot\s+recorded\s+in\s+the\s+(?:save|log|engine|game)\b)",
    flags=re.IGNORECASE,
)

_INTERNAL_BOOKKEEPING_CMDS = frozenset({"detail", "record"})


def check_narration_repetition(
    narration: str,
    *,
    player_line: str,
    recent_exchanges: list[dict[str, str]],
    command_results: list[dict[str, Any]],
    scene_json: dict[str, Any],
) -> str | None:
    """Structural narration checks: backwards clock, meta-recording leak, already-met re-introduction, exact repeated sentence."""
    cand = (narration or "").strip()
    if not cand:
        return None

    # No meta-note about what was or was not recorded/saved/logged may ever reach the player
    if _RECORDING_META_NOTE_RE.search(cand):
        return "Included a meta-note about what was or was not recorded/saved/logged."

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

    if not prior_texts:
        return None

    # 2. Repeated sentence (>= 40 chars, >= 80% word overlap with an earlier reply)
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

    return None


# ---------------------------------------------------------------------------
# Prompt Builder (allowed command list derived directly from CLI parser)
# ---------------------------------------------------------------------------

_COMMAND_USAGE_DOCS: dict[str, str] = {
    "talk": '`["talk", "<ref-or-name>", "--act", "<act>", "--topic", "<subject-in-plain-words>"]` — use whenever the player speaks to, sits with, comforts, jokes with, invites, tells, or says goodbye to someone here. ALWAYS pass `--act` from: `ask`, `tell`, `offer`, `comfort`, `joke`, `threaten`, `insult`, `invite`, `say_goodbye`, `sit_quietly`.',
    "move": '`["move", "<place-id-or-name>"]` — walk straight to any reachable station place by name in one command (the engine walks the full route and states total time). If the runner warned that leaving ends/misses an active commitment and the player explicitly chooses to go anyway, append `"--agree", "<exact agreeing words from LATEST_PLAYER_LINE>"`.',
    "board": '`["board"]`, `["board", "<place>"]`, or `["board", "claim", "<posting-id>", "--agree", "<exact words>"]` — read today\'s living station noticeboard or pick up a live claimable item when standing at its location.',
    "show": '`["show", "<fact-or-topic>", "--to", "<person>", "--agree", "<exact words>"]` — show something the player knows directly to someone whose business it is so public records, boards, and wages can move.',
    "appointment": '`["appointment", "list"]`, `["appointment", "go", "--agree", "<exact words>"]` (or `["appointment", "go", "<id>", "--agree", "<exact words>"]`) — list upcoming promised hours or go straight to an appointment to play the scene.',
    "passerby": '`["passerby", "meet", "--role", "<short-role>"]` — when the player stays with a passerby from `scene.crowd` and asks their name, give them a lasting name, place, and daily hours.',
    "look": '`["look"]` or `["look", "<target>"]` — inspect the room or something here.',
    "people": '`["people"]` or `["people", "--all"]` — check who is here or who the player has met.',
    "scene": '`["scene"]` — refresh the full current room view, including `available_here`.',
    "status": '`["status"]` — check time, place, scrip, bunk nights, jobs, and promises.',
    "ledger": '`["ledger"]` — review money, debts, and paid bunk nights.',
    "recap": '`["recap"]` — plain-sentence summary of recent events and open obligations.',
    "history": '`["history"]`, `["history", "--about", "<term>"]`, `["history", "--search", "<term>"]` — search older events beyond `<RECENT_EXCHANGES>`.',
    "why": '`["why", "<note-ref>"]` — check how the player learned a note.',
    "commitments": '`["commitments"]` — inspect active shifts, deliveries, drill days, apprenticeships, life threads, and passages.',
    "next": '`["next"]` — check what is due next.',
    "what": '`["what"]` — summarize what the player can do right now.',
    "help": '`["help"]` — list engine commands.',
    "wait": '`["wait", "<duration>"]` or `["wait", "--until", "HH:MM"]` — e.g. `["wait", "30m"]` or `["wait", "--until", "18:00"]`; for waits >= 1h (or past a warned commitment), append `"--agree", "<exact words from LATEST_PLAYER_LINE>"`.',
    "advance": '`["advance", "<duration>"]` or `["advance", "--until", "HH:MM"]` — alias for `wait`.',
    "pay": '`["pay", "<person>", "<amount>", "--for", "<reason>"]` (optional `"--nights"`, `"<N>"` for bunk nights). Use `course enroll`, `apprentice ask`, `job take`, `request do`, or `act` for courses, lessons, jobs, requests, and actions listed in `scene.available_here` rather than plain `pay`.',
    "job": '`["job", "list"]`, `["job", "take", "<job-id>"]`, `["job", "work", "--agree", "<exact words>"]`, `["job", "quit", "--agree", "<exact words>"]`.',
    "course": '`["course", "list"]`, `["course", "enroll", "<course-id>"]`, `["course", "drill", "<course-id>", "--agree", "<exact words>"]`, `["course", "exam", "<course-id>", "--agree", "<exact words>"]`.',
    "salvage": '`["salvage", "status"]`, `["salvage", "strip", "<lot-id>", "--mode", "careful|fast"]` (at Repair Yard), `["salvage", "filing", "<wreck-id>"]` / `["salvage", "ticket", "<wreck-id>"]` (at Claims Exchange), `["salvage", "launch", "<wreck-id>"]` (with Sanaa Haddad aboard Second Thought), and while on a wreck (`scene.active_salvage`): `["salvage", "inspect", "<comp-id>"]`, `["salvage", "work", "<comp-id>", "--mode", "careful|fast"]`, `["salvage", "decide", "<find-id>", "<choice-id>"]`, `["salvage", "return"]`. Every available salvage step is listed in `scene.available_here`.',
    "skills": '`["skills"]` — view the player\'s skill ranks, practice, references, and certificates.',
    "masters": '`["masters"]` or `["masters", "--skill", "<skill>"]` — list known masters and apprenticeship terms.',
    "apprentice": '`["apprentice", "list"]`, `["apprentice", "ask", "<master>", "--skill", "<skill>", "--fee", "<N>"]`, `["apprentice", "take", "<person>", "--skill", "<skill>"]`, `["apprentice", "train", "<id>", "--agree", "<exact words>"]`, `["apprentice", "end", "<id>", "--agree", "<exact words>"]`.',
    "contract": '`["contract", "show"]`, `["contract", "offer", "<id>"]`, `["contract", "sign", "<id>", "--agree", "<exact words>"]`, `["contract", "cancel", "<id>", "--agree", "<exact words>"]`.',
    "promise": '`["promise", "list"]`, `["promise", "add", "--to", "<person>", "--text", "<text>"]`, `["promise", "keep", "<id>", "--agree", "<exact words>"]`, `["promise", "break", "<id>", "--agree", "<exact words>"]`.',
    "heir": '`["heir", "name", "<person>"]` — name an heir.',
    "tell": '`["tell", "<person>", "--fact", "<note-ref>"]` — formally disclose a known note.',
    "record": '`["record", "--with", "<person-or-bystander>", "--text", "<text>"]` — log a note or spoken exchange.',
    "detail": '`["detail", "add", "<person-or-bystander>", "--subject", "<subject>", "--text", "<text>"]`, `["detail", "list"]` — save small invented personal details (or a passing person from `scene.crowd` using `"bystander"`) under safe subjects ONLY (`tastes`, `habits`, `minor_memories`, `small_talk`, `ordinary_objects`; never money, law, ships, crimes, deaths, other people\'s conduct, or investigations). You may also return `"details": [{"person": "...", "subject": "...", "text": "..."}]` alongside `"narration"`.',
    "request": '`["request", "list"]`, `["request", "do", "<request-id>"]`, `["request", "refuse", "<request-id>", "--agree", "<exact words>"]`, `["request", "fail", "<request-id>", "--agree", "<exact words>"]`, `["request", "answer", "<person>", "--text", "<answer>"]`.',
    "life": '`["life", "choose", "<turn-id>", "<choice-id>"]` — propose stepping in on a resident\'s ongoing life choice when `choices` is shown.',
    "act": '`["act"]`, `["act", "<action-id>"]` — list or propose a visible situation action.',
    "attempt": '`["attempt", "--text", "<description>", "--acts", "<json-array>"]` — propose an improvised act (including ship/hull `repair`).',
    "confirm": '`["confirm", "<proposal-id>", "--agree", "<exact agreeing words from LATEST_PLAYER_LINE>"]` — ALWAYS include `"--agree"` with the exact verbatim substring of `<LATEST_PLAYER_LINE>` (omit `--agree` only for engine-marked `free_short_undoable` actions). Never write `--by-player`; the runner supplies the player\'s verbatim line.',
    "decline": '`["decline", "<proposal-id>"]` — decline a pending proposal.',
}


def build_command_protocol() -> str:
    """Build COMMAND_PROTOCOL dynamically from `ALLOWED_SUBCOMMANDS` and `STORYTELLER_BLOCKED_SUBCOMMANDS`."""
    preferred_order = [
        "talk", "move", "look", "people", "scene",
        "status", "ledger", "recap", "history", "why", "commitments", "next", "what", "help",
        "wait", "advance", "pay", "job", "course", "salvage", "skills", "masters", "apprentice",
        "contract", "promise", "heir", "tell", "record", "detail", "request", "act", "attempt",
        "confirm", "decline",
    ]
    ordered = [c for c in preferred_order if c in ALLOWED_SUBCOMMANDS]
    for extra in sorted(ALLOWED_SUBCOMMANDS - set(ordered)):
        ordered.append(extra)
    cmd_lines: list[str] = []
    for cmd in ordered:
        doc = _COMMAND_USAGE_DOCS.get(cmd)
        if not doc:
            nested = CLI_SUBCOMMANDS.get(cmd) or []
            if nested:
                subs = ", ".join(f'`["{cmd}", "{s}"]`' for s in nested)
                doc = f"{subs} — CLI command `{cmd}`."
            else:
                doc = f'`["{cmd}"]` — CLI command `{cmd}`.'
        cmd_lines.append(f"   - {doc}")
    blocked_list = ", ".join(f"`{b}`" for b in sorted(STORYTELLER_BLOCKED_SUBCOMMANDS))
    return (
        """## Runner Command Protocol & Output Format (STRICT)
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
"""
        + "\n".join(cmd_lines)
        + f"""
4. Never request `--storyteller`, {blocked_list}.
5. Pacing, prose & restraint:
   - **Check `scene.available_here` BEFORE quoting prices or running purchases/trades:** `scene.available_here` lists every real course, teacher/apprenticeship, lodging night, counter meal, repair, passage/berth, job, raised request, and visible action available here and now, together with its exact price/pay and engine command. NEVER guess plain `pay` when `available_here` gives a specific command (`course enroll`, `apprentice ask`, `job take`, `request do`, `act`, `attempt`). NEVER let a resident promise a barter or trade the engine cannot keep: any price or deal a resident offers MUST come from `scene.available_here` OR be recorded as a real `promise add` that they then keep or break. If a `pay` proposal carries a goodwill-only `notice`, tell the player plainly before confirming that it buys nothing but goodwill.
   - **Every announced charge or payout must match the ledger:** On a salvage wreck, `value_gained_scrip` / `haul_hardware_scrip` is gross hardware haul added to the ship's tally (settled on return to Ceres, NOT a charge), `damage_owed_on_return_scrip` is a suit/clinic bill owed on docking (NOT charged yet), and `settlement_estimate` gives the exact engine net breakdown (marking which water-dependent numbers are estimates). Whenever any command reports `ledger_changes_during_step` (such as the 23:55 daily living/rations charge of 15 scrip), mention that real debit plainly so the player always knows why their balance changed.
   - Keep narration crisp and grounded: usually 1–2 short paragraphs (around 40–110 words). Avoid walls of text.
   - NEVER print internal engine IDs (`prop-0001`, `prom-0001`, `note-1`, `person-4`) or game-UI phrasing (`queued`, `Confirm or decline?`, `- **Cost:**` bullet cards, `the room is open`). Always ask for confirmation in plain, natural in-world prose.
   - Do NOT repeat room descriptions, exit lists, or NPC appearance/mannerisms when `description_seen` / `exits_seen` is `true` in the same ongoing scene or already shown in `<RECENT_EXCHANGES>`.
   - **Answer the sentence first:** address what the player just said directly BEFORE anything else. NEVER volunteer jobs, prices, certificates, opening hours, or another desk unless the player asked or the resident has a personal reason of their own right now.
   - **Never volunteer opening hours or exit directories on arrival:** when arriving in a room, describe the room and who is there — NEVER recite opening hours (`open all hours`, `open 05:30–23:30`, `Mon–Sat 08:00–17:00`) or lists of other places unless the player specifically asked about hours, exits, directions, or a deadline.
   - **Keep common knowledge brief and earned:** when a resident mentions Ceres history or common knowledge, voice it in a sentence or two in their own tone—never a multi-sentence lecture—and never treat a casual figure of speech (like "I don't know a soul") as a factual question.
   - **Never end a turn with a menu of jobs, tasks, or choices:** `scene.available_here` and `scene.offers` are a lookup reference for when the player asks — NOT a list to recite at the end of a turn. End cleanly on the physical beat, the person's last line, or a single pending confirmation the player just asked about, and stop.
   - **Check `scene.place.first_visit` and `scene.place.staffing`:** when `first_visit` is `true`, this is the player's first time here — NEVER write "back at" or "back in". When `staffing.staffed` is `false`, tell the player plainly that the counter/desk is unstaffed and when it is next staffed (`next_staffed_at`) instead of trying to pay an absent keeper.
   - **Read `people[*].memory`, `bond`, `person.details`, and `scene.crowd.bystander_exchanges`:** every named resident AND small invented bystander remembers what was said before (including `memory.agreed_plans` for unbooked plans agreed in talk). Treat `person.details` as already-told background memory — honour them when the player brings them up, and NEVER re-offer them as fresh news. NEVER re-introduce a person when `already_met` or `memory.introduced` is `true`, and NEVER let a bystander deny a conversation recorded in `scene.crowd.bystander_exchanges`. Show relationships strictly through varied in-character behaviour (`bond.visible_cues`, `friend_visit`, `introduced`, confiding, or cooling off) — NEVER repeat the same greeting across people or mention any trust number, score, or standing label. Do NOT re-list already-known station tariffs (bunk rate, cert fee, shift pay) on room return unless asked or a price changed, and vary openings/closings instead of ending with boilerplate confirmation questions.
   - **Talk takes time:** exchanges advance the clock by a minute or two (longer for a meal or a story); if `talk` or `confirm` reports `departed`, narrate naturally that they excused themselves to head off.
   - **NEVER describe engine machinery or recording state:** never write phrases like "costs no scrip and takes five minutes", "press the ask", "reply with a plain yes on its own", "neither names your source", or "that did not go through as a clear go-ahead". NEVER tell the player (in brackets, parentheses, or prose) what was or was not recorded, saved, or logged by the engine (for example, never write `[Note: the passer-by's name was not recorded]` or `(Note: recording a name ... did not go through)`).
   - NEVER recycle stock imagery or filler refrains (such as the opening's three-second falling spoon, or repeating "while the rest of the docks/station keeps moving"). Mention clock passage plainly once when proposing an unshown multi-hour wait/shift, not as a repeated catchphrase.
   - Exception: if the player only passed through a room on an earlier multi-hop walk without stopping, describe the room and who is there briefly when they actually stop.
   - Batch independent commands (such as multi-hop `move` steps) in one `commands` array to avoid extra rounds. Do NOT call `talk` for a passing goodbye ("Thanks, I head out") unless the player asks a question or engages the person.
   - **A clear yes goes through on this turn (Rules 1–5):**
     1. When the player says yes to what was asked (together with any plain extra), carry it out in this turn across follow-up command rounds — NEVER ask a second time unless the price or time genuinely changed (and then state what changed).
     2. A free, short, undoable `act` (like pulling a public terminal filing) or a small named purchase whose price the player already knows needs NO confirmation question at all — propose and confirm it in the same turn.
     3. Waiting or sleeping until a stated clock time (e.g. "until 18:00") is one plain act: use `["wait", "--until", "18:00", "--agree", "<exact words>"]`.
     4. If the engine refuses a command (`ok: false`), tell the player plainly that it did not happen and why; NEVER hide a refusal behind repeating the same confirmation question.
     5. State ONLY the actual current time from `<SCENE>` (`time`) when telling the player what time it is; NEVER let the stated clock go backwards. If a resident just asked the player a fresh question during `talk`, stay in the scene and let the player answer BEFORE moving or running a multi-hour shift.
   - If the player has already been shown a shift's hours and pay (or a proposal's terms) and now clearly agrees to take and start it, propose, confirm, AND run `["job", "work", "--agree", "<exact words>"]` in the same turn across follow-up command rounds.
   - When `talk` returns `refusal_beat`, follow its `kind` (`joke`, `price`, `counter_question`, `manner_shift`, `offer_request`, `ask_player`, `offer_subject`, `leave`): never give more than one flat refusal from the same person in a conversation.
   - **Protect active commitments (shifts, deliveries, drill days, apprenticeships, life-thread steps, booked passages):** Read `scene.active_jobs`, `scene.active_commitments`, and `talk.active_shift`. Never let a `move` or `wait` silently end or miss an active commitment; deliver the runner's one-time warning in-world and wait.
   - Never act or speak for the player. Never use canned template lines.
"""
    )


COMMAND_PROTOCOL = build_command_protocol()


PROMPT_SECTION_BUDGETS: dict[str, int] = {
    "recap": 6_000,
    "recent_exchanges": 8_000,
    "command_results": 14_000,
    "total_target": 64_000,
}


def _truncate_str(text: str, max_chars: int) -> str:
    s = str(text or "")
    if len(s) <= max_chars:
        return s
    return s[: max(0, max_chars - 3)].rstrip() + "..."


def _compact_command_result(
    cr: dict[str, Any],
    *,
    level: int,
    is_last_move: bool = False,
) -> dict[str, Any]:
    """Return a progressively shorter representation of one command result while preserving proposals & refusals."""
    if level <= 0:
        return cr

    cmd = list(cr.get("command") or [])
    sub = str(cmd[0]) if cmd else ""
    rc = int(cr.get("rc", 0))
    out = cr.get("output") if isinstance(cr.get("output"), dict) else {}
    ok = bool(out.get("ok"))
    data = out.get("data") if isinstance(out.get("data"), dict) else None

    # Never drop an engine refusal or proposal metadata!
    if rc != 0 or not ok:
        return {
            "command": cmd,
            "rc": rc,
            "output": {"ok": False, "reason": _truncate_str(str(out.get("reason") or "refused"), 320)},
        }
    if isinstance(data, dict) and data.get("proposal_id"):
        if level == 1:
            return cr
        keep = {
            k: data[k]
            for k in ("proposal_id", "action", "summary", "cost", "pay", "notice", "to", "free_short_undoable")
            if k in data
        }
        return {"command": cmd, "rc": rc, "output": {"ok": True, "data": keep}}

    if level == 1 and isinstance(data, dict):
        if sub == "history":
            evs = list(data.get("events") or [])
            is_targeted = ("--search" in cmd or "--about" in cmd)
            max_keep = 20 if is_targeted else 12
            if is_targeted and len(evs) > max_keep:
                # Prioritize recorded exchanges and spoken lines so targeted lookups never drop key quotes
                priority_types = {"person_exchange_recorded", "dialogue_talked", "dialogue_told", "trace_added", "notice_observed"}
                pri = [e for e in evs if isinstance(e, dict) and e.get("type") in priority_types]
                other = [e for e in evs if isinstance(e, dict) and e.get("type") not in priority_types]
                tail = (pri[-max_keep:] if len(pri) >= max_keep else (other[-(max_keep - len(pri)):] + pri))
            else:
                tail = evs[-max_keep:]

            def _hist_summary(e: dict[str, Any]) -> str:
                p = e.get("payload") or {}
                if e.get("type") == "person_exchange_recorded":
                    who = str(p.get("person_id") or "")
                    ns = str(p.get("npc_said") or "").strip()
                    ps = str(p.get("player_said") or "").strip()
                    parts = [x for x in (who, f"NPC: {ns}" if ns else "", f"Player: {ps}" if ps else "") if x]
                    return _truncate_str(" | ".join(parts), 260)
                if e.get("type") == "dialogue_talked":
                    who = str(p.get("person_id") or "")
                    tp = str(p.get("topic") or "").strip()
                    return _truncate_str(f"{who}: {tp}" if who else tp, 180)
                return _truncate_str(
                    str(p.get("summary") or p.get("description") or p.get("text") or p.get("statement") or p.get("topic") or ""),
                    160,
                )

            slim_evs = [
                {
                    "seq": e.get("seq"),
                    "time": e.get("time"),
                    "type": e.get("type"),
                    "place": e.get("place"),
                    "summary": _hist_summary(e),
                }
                for e in tail
                if isinstance(e, dict)
            ]
            return {
                "command": cmd,
                "rc": rc,
                "output": {
                    "ok": True,
                    "data": {
                        "total": int(data.get("total") or len(evs)),
                        "omitted_older_events": max(0, len(evs) - len(slim_evs)),
                        "recent_events": slim_evs,
                    },
                },
            }
        if sub == "people":
            plist = list(data.get("people") or [])
            slim_p = [
                {
                    k: p[k]
                    for k in ("id", "name", "ref", "status", "place", "job", "seen_as")
                    if k in p and p[k] is not None
                }
                for p in plist
                if isinstance(p, dict)
            ]
            return {
                "command": cmd,
                "rc": rc,
                "output": {"ok": True, "data": {"count": len(slim_p), "people": slim_p}},
            }
        if sub == "recap":
            sents = list(data.get("sentences") or [])
            kept_s = sents[-12:]
            compact_d: dict[str, Any] = {
                "omitted_older_sentences": max(0, len(sents) - len(kept_s)),
                "sentences": [_truncate_str(str(s), 180) for s in kept_s],
            }
            for keep_k in ("open_promises", "active_jobs", "contracts", "active_commitments", "money", "time", "place"):
                if keep_k in data:
                    compact_d[keep_k] = data[keep_k]
            return {"command": cmd, "rc": rc, "output": {"ok": True, "data": compact_d}}
        if sub == "move" and not is_last_move:
            pl = data.get("place") if isinstance(data.get("place"), dict) else {}
            return {
                "command": cmd,
                "rc": rc,
                "output": {
                    "ok": True,
                    "data": {
                        "moved_to": pl.get("id") or data.get("to") or (cmd[1] if len(cmd) > 1 else ""),
                        "place_name": pl.get("name"),
                        "minutes": data.get("minutes"),
                        "time": data.get("time"),
                        "passed_through": True,
                    },
                },
            }
        if sub in ("scene", "look"):
            pl = data.get("place") if isinstance(data.get("place"), dict) else {}
            return {
                "command": cmd,
                "rc": rc,
                "output": {"ok": True, "data": {"time": data.get("time"), "place": pl.get("id") or pl.get("name"), "see_current_scene": True}},
            }
        # Generic level-1: compact oversized strings/lists slightly
        raw_j = json.dumps(cr, ensure_ascii=False, separators=(",", ":"))
        if len(raw_j) <= 2_400:
            return cr

    # Level 2 (older command shortened to a crisp one-line summary)
    summary_hint = ""
    if isinstance(data, dict):
        if sub == "talk":
            pinfo = data.get("person") if isinstance(data.get("person"), dict) else {}
            topics = data.get("topics") if isinstance(data.get("topics"), list) else []
            says = " ".join(str(t.get("says") or "") for t in topics if isinstance(t, dict) and t.get("says"))
            summary_hint = f"{pinfo.get('name') or pinfo.get('ref') or ''}: {data.get('outcome') or ''} {_truncate_str(says, 220)}".strip()
        elif sub == "move":
            pl = data.get("place") if isinstance(data.get("place"), dict) else {}
            summary_hint = f"moved to {pl.get('name') or pl.get('id') or (cmd[1] if len(cmd) > 1 else '')} ({data.get('minutes')}m) at {data.get('time')}"
        elif sub == "history":
            evs = list(data.get("events") or [])
            ex_hits = [
                e for e in evs
                if isinstance(e, dict) and e.get("type") == "person_exchange_recorded"
            ]
            if ex_hits:
                snippets = [
                    f"{str(e.get('time') or '')[:16]} {str((e.get('payload') or {}).get('person_id') or '')}: "
                    + _truncate_str(str((e.get("payload") or {}).get("npc_said") or (e.get("payload") or {}).get("player_said") or ""), 120)
                    for e in ex_hits[-4:]
                ]
                summary_hint = f"{int(data.get('total') or len(evs))} events; key exchanges: " + " // ".join(snippets)
            else:
                summary_hint = f"{int(data.get('total') or len(evs))} events (older history shortened)"
        elif sub == "people":
            summary_hint = f"{len(data.get('people') or [])} people listed (older list shortened)"
        elif sub == "recap":
            sents = list(data.get("sentences") or [])
            summary_hint = _truncate_str(" ".join(str(s) for s in sents[-4:]), 240)
        else:
            summary_hint = _truncate_str(
                str(data.get("summary") or data.get("notes") or data.get("outcome") or json.dumps(data, ensure_ascii=False, separators=(",", ":"))),
                240,
            )
    return {
        "command": cmd,
        "rc": rc,
        "output": {"ok": True, "shortened": True, "summary": summary_hint},
    }


def _budget_command_results(command_results: list[dict[str, Any]], budget: int) -> str:
    """Serialize <COMMAND_RESULTS> within `budget`, shortening older command results first."""
    def _dump(items: list[dict[str, Any]]) -> str:
        return json.dumps(items, ensure_ascii=False, separators=(",", ":"))

    working = list(command_results)
    rendered = _dump(working)
    if len(rendered) <= budget:
        return rendered

    last_move_idx = -1
    for idx, cr in enumerate(command_results):
        c = cr.get("command") or []
        if c and c[0] == "move":
            last_move_idx = idx

    # Pass 1: domain-compact from oldest (index 0) forward (stopping as soon as within budget)
    for idx in range(len(working)):
        working[idx] = _compact_command_result(
            command_results[idx],
            level=1,
            is_last_move=(idx == last_move_idx),
        )
        rendered = _dump(working)
        if len(rendered) <= budget:
            return rendered

    # Pass 2: aggressively shorten OLDER results first (0 .. len-2), preserving newest result intact
    for idx in range(max(0, len(working) - 1)):
        working[idx] = _compact_command_result(
            command_results[idx],
            level=2,
            is_last_move=(idx == last_move_idx),
        )
        rendered = _dump(working)
        if len(rendered) <= budget:
            return rendered

    # Pass 3: if even the single newest result pushes over budget, shorten it at level 2 too
    if working:
        working[-1] = _compact_command_result(
            command_results[-1],
            level=2,
            is_last_move=(len(working) - 1 == last_move_idx),
        )
        rendered = _dump(working)
    return rendered


def _budget_recap(recap_json: dict[str, Any], budget: int) -> str:
    """Serialize <RECAP> within `budget`, trimming oldest sentences first and keeping open agreements."""
    raw = json.dumps(recap_json, ensure_ascii=False, separators=(",", ":"))
    if len(raw) <= budget:
        return raw
    trimmed = dict(recap_json)
    sents = list(trimmed.get("sentences") or [])
    omitted = 0
    while sents and len(json.dumps(trimmed, ensure_ascii=False, separators=(",", ":"))) > budget:
        if len(sents) > 3:
            sents.pop(0)
            omitted += 1
            trimmed["sentences"] = sents
            trimmed["omitted_older_sentences"] = omitted
        else:
            trimmed["sentences"] = [_truncate_str(str(s), 160) for s in sents]
            break
    return json.dumps(trimmed, ensure_ascii=False, separators=(",", ":"))


def _budget_recent_exchanges(
    opening_text: str | None,
    recent_exchanges: list[dict[str, str]],
    budget: int,
) -> str:
    """Format <RECENT_EXCHANGES> within `budget`, dropping opening and oldest turns first."""
    def _render(op: str | None, exs: list[dict[str, str]]) -> str:
        lines: list[str] = []
        if op:
            lines.append(f"OPENING:\n{op}")
        for ex in exs:
            tnum = ex.get("turn", "?")
            lines.append(f"TURN {tnum} PLAYER:\n{ex['player']}")
            lines.append(f"TURN {tnum} STORYTELLER:\n{ex['narration']}")
        if not lines:
            return "(No recent chat exchanges in memory; rely on <RECAP>, <SCENE>, and history/why commands.)"
        return "\n\n".join(lines)

    op = opening_text
    exs = [dict(e) for e in recent_exchanges]
    text = _render(op, exs)
    if len(text) <= budget:
        return text

    # 1. Drop opening text first once we have recent turns
    if op and exs:
        op = None
        text = _render(op, exs)
        if len(text) <= budget:
            return text

    # 2. Drop oldest turns from front while keeping the latest 2 turns
    while len(exs) > 2 and len(text) > budget:
        exs.pop(0)
        text = _render(op, exs)

    # 3. Trim older retained narration if still over budget (keep latest turn intact!)
    for idx in range(max(0, len(exs) - 1)):
        if len(text) <= budget:
            break
        exs[idx]["narration"] = _truncate_str(str(exs[idx].get("narration") or ""), 320)
        exs[idx]["player"] = _truncate_str(str(exs[idx].get("player") or ""), 200)
        text = _render(op, exs)

    # 4. Drop down to latest 1 turn if budget is very tight
    if len(exs) > 1 and len(text) > budget:
        exs = exs[-1:]
        text = _render(op, exs)

    return text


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
    section_budgets: dict[str, int] | None = None,
) -> str:
    """Assemble the stateless prompt for one storyteller call with explicit section budgets.

    Never cuts <SCENE>, open agreements (<PENDING_PROPOSAL_DETAILS>, <CONFIRM_GUIDANCE>,
    <ENGINE_REFUSAL>, <ACTIVE_SHIFT_REMINDER>), or <LATEST_PLAYER_LINE>.
    """
    budgets = dict(PROMPT_SECTION_BUDGETS)
    if section_budgets:
        budgets.update(section_budgets)

    def _assemble(recap_b: int, ex_b: int, cmd_b: int) -> str:
        parts: list[str] = [
            f"<STORYTELLER_GUIDE>\n{trimmed_guide}\n</STORYTELLER_GUIDE>",
            COMMAND_PROTOCOL,
        ]
        if extra_sections:
            parts.extend(extra_sections)

        if recap_json is not None:
            parts.append("<RECAP>\n" + _budget_recap(recap_json, recap_b) + "\n</RECAP>")

        parts.append(
            "<RECENT_EXCHANGES>\n"
            + _budget_recent_exchanges(opening_text, recent_exchanges, ex_b)
            + "\n</RECENT_EXCHANGES>"
        )

        # NEVER cut current scene
        parts.append(
            "<SCENE>\n"
            + json.dumps(scene_json, ensure_ascii=False, separators=(",", ":"))
            + "\n</SCENE>"
        )

        # NEVER cut open agreements / pending proposals
        if pending_proposal_details:
            parts.append(
                "<PENDING_PROPOSAL_DETAILS>\n"
                + json.dumps(pending_proposal_details, ensure_ascii=False, separators=(",", ":"))
                + "\n</PENDING_PROPOSAL_DETAILS>"
            )

        # NEVER cut what the player just said
        parts.append(f"<LATEST_PLAYER_LINE>\n{player_line}\n</LATEST_PLAYER_LINE>")

        if command_results:
            parts.append(
                "<COMMAND_RESULTS>\n"
                + _budget_command_results(command_results, cmd_b)
                + "\n</COMMAND_RESULTS>"
            )
            engine_refusals = [
                f"{' '.join(cr.get('command') or [])}: {(cr.get('output') or {}).get('reason') or 'refused'}"
                for cr in command_results
                if cr.get("rc", 0) != 0
                and not cr.get("blocked_by_runner")
                and not ((cr.get("command") or [""])[0] in _INTERNAL_BOOKKEEPING_CMDS)
            ]
            if engine_refusals:
                parts.append(
                    "<ENGINE_REFUSAL>\n"
                    "The following attempt(s) did not go through. Tell the player plainly in ordinary in-world prose what did not happen and why "
                    "(never claim it succeeded, never hide it behind repeating a confirmation question, and NEVER echo raw error labels like "
                    "'Unknown request', 'Unknown recipient', 'Unknown action', or command names):\n"
                    + "\n".join(f"- {r}" for r in engine_refusals)
                    + "\n</ENGINE_REFUSAL>"
                )
            active_shift_reminders = [
                str((cr.get("output") or {}).get("data", {}).get("active_shift", {}).get("reminder") or "")
                for cr in command_results
                if cr.get("command") and cr["command"][0] == "talk"
                and (cr.get("output") or {}).get("ok")
                and isinstance((cr.get("output") or {}).get("data"), dict)
                and isinstance((cr.get("output") or {}).get("data", {}).get("active_shift"), dict)
            ]
            active_shift_reminders = [r for r in active_shift_reminders if r]
            if active_shift_reminders:
                parts.append(
                    "<ACTIVE_SHIFT_REMINDER>\n"
                    + "\n".join(f"- {r}" for r in active_shift_reminders)
                    + "\nIf the player spoke as though the shift were over or about leaving now, have the person in charge (if present) "
                    "or narrator remind them plainly ONCE of what is left and what leaving costs.\n"
                    "</ACTIVE_SHIFT_REMINDER>"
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
                "If a proposal's terms were already shown to the player and they clearly agreed, confirm it now in this follow-up round "
                "(`\"commands\": [[\"confirm\", \"<id>\", \"--agree\", \"<exact agreeing words>\"]]`, `\"narration\": null`) instead of asking again. "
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

    recap_b = int(budgets["recap"])
    ex_b = int(budgets["recent_exchanges"])
    cmd_b = int(budgets["command_results"])
    total_cap = int(budgets["total_target"])

    prompt = _assemble(recap_b, ex_b, cmd_b)
    if len(prompt) > total_cap:
        # Progressively tighten only trimmable sections (never <SCENE>, agreements, or player line)
        for r_b, e_b, c_b in (
            (min(recap_b, 4_000), min(ex_b, 4_500), min(cmd_b, 10_000)),
            (min(recap_b, 2_500), min(ex_b, 2_500), min(cmd_b, 6_000)),
            (min(recap_b, 1_500), min(ex_b, 1_500), min(cmd_b, 3_500)),
        ):
            prompt = _assemble(r_b, e_b, c_b)
            if len(prompt) <= total_cap:
                break
    return prompt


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
        known_terms: dict[str, dict[str, Any]] = {}
        warned_commitments: set[str] = set()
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
                known_terms = dict(entry.get("known_terms") or {})
                warned_commitments = set()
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
                for k, v in (entry.get("known_terms_added") or {}).items():
                    if isinstance(v, dict):
                        known_terms[str(k)] = v
                if "warned_commitments" in entry and isinstance(entry.get("warned_commitments"), list):
                    warned_commitments = {str(x) for x in entry["warned_commitments"] if str(x)}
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
            "known_terms": known_terms,
            "warned_commitments": sorted(warned_commitments),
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
        verifier_model: str = DEFAULT_VERIFIER_MODEL,
        chat_window: int = DEFAULT_CHAT_WINDOW,
        max_rounds: int = MAX_COMMAND_ROUNDS,
        model_fn: ModelCallable | None = None,
        verifier_fn: VerifierCallable | None = None,
        guide_path: Path | None = None,
        store_prompts_in_transcript: bool = True,
    ) -> None:
        self.save_path = Path(save_path).expanduser().resolve()
        self.model = model
        self.verifier_model = verifier_model
        self.chat_window = max(0, int(chat_window))
        self.max_rounds = max(1, int(max_rounds))
        self.model_fn: ModelCallable = model_fn or _default_model_call
        if verifier_fn is not None:
            self.verifier_fn: VerifierCallable | None = verifier_fn
        elif model_fn is None:
            self.verifier_fn = _make_live_verifier(verifier_model)
        else:
            # Offline test with scripted model: fail closed unless verifier_fn is supplied explicitly
            self.verifier_fn = None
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
        self.known_terms: dict[str, dict[str, Any]] = {}
        self.warned_commitments: set[str] = set()
        self.needs_recap_on_next_turn: bool = False
        self._initial_session_turns: int = 0

    def _seed_opening_known_terms(self, initial_scene: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Seed structured terms explicitly presented in the engine's opening scene (scoped per payee)."""
        seeded: dict[str, dict[str, Any]] = {
            # Opening explicitly states: Wanjiru's bowls are 6 scrip, Jorgen's Deck 3 bunk is 18 a night.
            "pay:wanjiru-lindqvist:6": {
                "action": "pay",
                "to": "wanjiru-lindqvist",
                "money": 6,
                "pay": 0,
                "minutes": 0,
                "irreversible": False,
                "dangerous": False,
            },
            "pay:jorgen-maki:18": {
                "action": "pay",
                "to": "jorgen-maki",
                "money": 18,
                "pay": 0,
                "minutes": 0,
                "irreversible": False,
                "dangerous": False,
            },
        }
        # Before Wanjiru is met, her proposal `to` field uses her opaque ref (e.g. person-22).
        for p in initial_scene.get("people") or []:
            if not isinstance(p, dict):
                continue
            seen_as = str(p.get("seen_as") or "").lower()
            ref = _normalize_payee_id(str(p.get("ref") or ""))
            if ref and ("kettle" in seen_as or "counter" in seen_as or "soup" in seen_as or "noodle" in seen_as):
                seeded[f"pay:{ref}:6"] = {
                    "action": "pay",
                    "to": ref,
                    "money": 6,
                    "pay": 0,
                    "minutes": 0,
                    "irreversible": False,
                    "dangerous": False,
                }
        for offer in initial_scene.get("offers") or []:
            if not isinstance(offer, dict):
                continue
            oid = str(offer.get("id") or "")
            if oid == "counter-shift":
                # Opening explicitly quotes 4 hours, 38 scrip, plus a meal.
                seeded["job:counter-shift"] = {
                    "action": "job_take",
                    "money": 0,
                    "pay": int(offer.get("pay") or 0),
                    "minutes": int(offer.get("duration_hours") or 0) * 60,
                    "includes_meal": bool(offer.get("includes_meal", True)),
                    "irreversible": False,
                    "dangerous": False,
                }
            elif oid == "clinic-parcel":
                # Opening gives pay (15) and deadline (09:00), NOT duration -> minutes stays None.
                seeded["job:clinic-parcel"] = {
                    "action": "job_take",
                    "money": 0,
                    "pay": int(offer.get("pay") or 0),
                    "minutes": None,
                    "irreversible": False,
                    "dangerous": False,
                }
        return seeded

    def _ingest_raised_requests_from_scene(self, scene_json: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Record structured terms for requests already raised in engine state on an earlier turn."""
        added: dict[str, dict[str, Any]] = {}
        for p in scene_json.get("people") or []:
            if not isinstance(p, dict):
                continue
            for req in p.get("requests") or []:
                if not isinstance(req, dict):
                    continue
                rid = str(req.get("id") or "")
                status = str(req.get("status") or "")
                if not rid or status != "raised":
                    continue
                key = f"request:{rid}"
                cost = req.get("cost") if isinstance(req.get("cost"), dict) else {}
                reward = req.get("reward") if isinstance(req.get("reward"), dict) else {}
                snap = {
                    "action": "request_do",
                    "money": int(cost.get("money") or 0),
                    "pay": int(reward.get("money") or 0),
                    "minutes": int(cost.get("minutes") or 0),
                    "irreversible": False,
                    "dangerous": False,
                }
                if key not in self.known_terms:
                    self.known_terms[key] = snap
                    added[key] = snap
        return added

    def _collect_shown_terms_after_turn(
        self,
        command_results: list[dict[str, Any]],
        scene_after: dict[str, Any],
        narration: str = "",
    ) -> dict[str, dict[str, Any]]:
        """Record structured terms newly shown to the player via engine outputs, pending proposals, or narrated scene offers."""
        added: dict[str, dict[str, Any]] = {}
        narr_txt = narration or ""

        def _num_mentioned(val: int) -> bool:
            if val <= 0 or not narr_txt:
                return False
            if re.search(rf"(?<!\d){val}(?!\d)", narr_txt):
                return True
            if f"{val:,}" in narr_txt:
                return True
            # Small single-digit words commonly written out in prose (e.g. "tea's two", "six scrip")
            word_map = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 8: "eight", 10: "ten", 12: "twelve", 15: "fifteen", 18: "eighteen"}
            w = word_map.get(val)
            return bool(w and re.search(rf"\b{w}\b", narr_txt, flags=re.IGNORECASE))

        # 1. Any proposal left pending at the end of this turn was just shown to the player.
        for item in scene_after.get("pending_proposals") or []:
            pid = str(item.get("id") or "")
            if not pid:
                continue
            pmeta = self.proposals.get(pid)
            if pmeta is not None:
                snap = proposal_terms_snapshot(pmeta)
                pmeta["shown_terms"] = snap
                pkey = proposal_key(pmeta)
                if pkey:
                    self.known_terms[pkey] = snap
                    added[pkey] = snap

        # 2. Engine listings (`job list`, `course list`, `talk` returning a raised `request`).
        for cr in command_results:
            if cr.get("rejected"):
                continue
            cmd = cr.get("command") or []
            out = cr.get("output") or {}
            data = out.get("data") if out.get("ok") and isinstance(out.get("data"), dict) else None
            if not data or not cmd:
                continue
            if cmd[0] == "job" and len(cmd) >= 2 and cmd[1] == "list":
                for offer in data.get("open_offers") or data.get("offers") or []:
                    if not isinstance(offer, dict) or not offer.get("id"):
                        continue
                    key = f"job:{offer['id']}"
                    snap: dict[str, Any] = {
                        "action": "job_take",
                        "money": 0,
                        "pay": int(offer.get("pay") or 0),
                        "minutes": int(offer.get("duration_hours") or 0) * 60,
                        "irreversible": False,
                        "dangerous": False,
                    }
                    if "includes_meal" in offer:
                        snap["includes_meal"] = bool(offer["includes_meal"])
                    self.known_terms[key] = snap
                    added[key] = snap
            elif cmd[0] == "masters":
                for m in data.get("masters") or []:
                    if not isinstance(m, dict) or not m.get("skill_id"):
                        continue
                    fee_v = int(m.get("typical_fee") or 0)
                    sid = str(m["skill_id"])
                    if fee_v > 0:
                        for mid_cand in (m.get("person_id"), m.get("ref"), m.get("display")):
                            norm_m = _normalize_payee_id(str(mid_cand or ""))
                            if norm_m:
                                key = f"apprentice:{norm_m}:{sid}"
                                snap = {
                                    "action": "apprentice_ask",
                                    "money": fee_v,
                                    "pay": 0,
                                    "minutes": 0,
                                    "irreversible": True,
                                    "dangerous": False,
                                }
                                self.known_terms[key] = snap
                                added[key] = snap
            elif cmd[0] == "course" and len(cmd) >= 2 and cmd[1] == "list":
                for co in data.get("courses") or []:
                    if not isinstance(co, dict) or not co.get("id"):
                        continue
                    key = f"course:{co['id']}"
                    snap = {
                        "action": "course_enroll",
                        "money": int(co.get("price") or 0),
                        "pay": 0,
                        "minutes": 0,
                        "irreversible": True,
                        "dangerous": False,
                    }
                    self.known_terms[key] = snap
                    added[key] = snap
            elif cmd[0] == "talk":
                req = data.get("request")
                if isinstance(req, dict) and req.get("id"):
                    key = f"request:{req['id']}"
                    cost = req.get("cost") if isinstance(req.get("cost"), dict) else {}
                    reward = req.get("reward") if isinstance(req.get("reward"), dict) else {}
                    snap = {
                        "action": "request_do",
                        "money": int(cost.get("money") or 0),
                        "pay": int(reward.get("money") or 0),
                        "minutes": int(cost.get("minutes") or 0),
                        "irreversible": False,
                        "dangerous": False,
                    }
                    self.known_terms[key] = snap
                    added[key] = snap

        # 3. Items in `scene_after.offers` or `scene_after.available_here` whose price/pay was actually
        #    quoted in this turn's narration (so the player does not get asked a second time next turn).
        if narr_txt:
            for offer in scene_after.get("offers") or []:
                if not isinstance(offer, dict) or not offer.get("id"):
                    continue
                pay_v = int(offer.get("pay") or 0)
                if pay_v > 0 and _num_mentioned(pay_v):
                    key = f"job:{offer['id']}"
                    snap = {
                        "action": "job_take",
                        "money": 0,
                        "pay": pay_v,
                        "minutes": int(offer.get("duration_hours") or 0) * 60,
                        "irreversible": False,
                        "dangerous": False,
                    }
                    if "includes_meal" in offer:
                        snap["includes_meal"] = bool(offer["includes_meal"])
                    self.known_terms[key] = snap
                    added[key] = snap
            for item in scene_after.get("available_here") or []:
                if not isinstance(item, dict):
                    continue
                kind = str(item.get("kind") or "")
                price_v = int(item.get("price_scrip") or 0)
                pay_v = int(item.get("pay_scrip") or 0)
                if kind in ("food", "lodging") and price_v > 0 and _num_mentioned(price_v):
                    payee = _normalize_payee_id(str(item.get("with") or ""))
                    if payee:
                        key = f"pay:{payee}:{price_v}"
                        snap = {
                            "action": "pay",
                            "to": payee,
                            "money": price_v,
                            "pay": 0,
                            "minutes": 0,
                            "irreversible": False,
                            "dangerous": False,
                        }
                        self.known_terms[key] = snap
                        added[key] = snap
                elif kind == "teacher" and item.get("skill") and price_v > 0 and _num_mentioned(price_v):
                    sid = str(item["skill"])
                    for mid_cand in (item.get("master_id"), item.get("with")):
                        norm_m = _normalize_payee_id(str(mid_cand or ""))
                        if norm_m:
                            key = f"apprentice:{norm_m}:{sid}"
                            snap = {
                                "action": "apprentice_ask",
                                "money": price_v,
                                "pay": 0,
                                "minutes": 0,
                                "irreversible": True,
                                "dangerous": False,
                            }
                            self.known_terms[key] = snap
                            added[key] = snap
                elif kind == "course" and item.get("id") and price_v > 0 and _num_mentioned(price_v):
                    key = f"course:{item['id']}"
                    snap = {
                        "action": "course_enroll",
                        "money": price_v,
                        "pay": 0,
                        "minutes": 0,
                        "irreversible": True,
                        "dangerous": False,
                    }
                    self.known_terms[key] = snap
                    added[key] = snap
                elif kind == "salvage" and isinstance(item.get("command"), list) and len(item["command"]) >= 2:
                    scmd = item["command"]
                    s_op = str(scmd[1])
                    dur_m = _parse_minutes_from_summary(str(item.get("duration") or ""))
                    if s_op == "strip" and len(scmd) >= 3 and pay_v > 0 and _num_mentioned(pay_v):
                        s_mode = str(scmd[4]) if len(scmd) >= 5 else "careful"
                        key = f"salvage_strip:{scmd[2]}:{s_mode}"
                        snap = {"action": "salvage_strip", "money": 0, "pay": pay_v, "minutes": dur_m, "irreversible": False, "dangerous": False}
                        self.known_terms[key] = snap
                        added[key] = snap
                    elif s_op == "ticket" and len(scmd) >= 3 and price_v > 0 and _num_mentioned(price_v):
                        key = f"salvage_ticket:{scmd[2]}"
                        snap = {"action": "salvage_ticket", "money": price_v, "pay": 0, "minutes": 0, "irreversible": True, "dangerous": False}
                        self.known_terms[key] = snap
                        added[key] = snap
                    elif s_op == "launch" and len(scmd) >= 3:
                        key = f"salvage_launch:{scmd[2]}"
                        snap = {"action": "salvage_launch", "money": 0, "pay": 0, "minutes": dur_m, "irreversible": True, "dangerous": False}
                        self.known_terms[key] = snap
                        added[key] = snap
                    elif s_op == "work" and len(scmd) >= 3 and not item.get("note"):
                        s_mode = str(scmd[4]) if len(scmd) >= 5 else "careful"
                        key = f"salvage_work:{scmd[2]}:{s_mode}"
                        snap = {"action": "salvage_work", "money": 0, "pay": 0, "minutes": dur_m, "irreversible": False, "dangerous": False}
                        self.known_terms[key] = snap
                        added[key] = snap
                    elif s_op == "decide" and len(scmd) >= 4:
                        key = f"salvage_decide:{scmd[2]}:{scmd[3]}"
                        snap = {"action": "salvage_decide", "money": 0, "pay": 0, "minutes": 0, "irreversible": True, "dangerous": False}
                        self.known_terms[key] = snap
                        added[key] = snap
                    elif s_op == "return":
                        asrun = scene_after.get("active_salvage")
                        if isinstance(asrun, dict) and asrun.get("wreck_id"):
                            key = f"salvage_return:{asrun['wreck_id']}"
                            snap = {"action": "salvage_return", "money": 0, "pay": 0, "minutes": dur_m, "irreversible": True, "dangerous": False}
                            self.known_terms[key] = snap
                            added[key] = snap

        return added

    def record_shown_terms(self, key: str, snapshot: dict[str, Any]) -> None:
        """Record a structured terms snapshot as already shown to the player."""
        self.known_terms[str(key)] = dict(snapshot)

    def _lookup_shown_terms(self, proposal: dict[str, Any] | None) -> dict[str, Any] | None:
        if not proposal:
            return None
        if isinstance(proposal.get("shown_terms"), dict):
            return proposal["shown_terms"]
        pkey = proposal_key(proposal)
        if pkey and pkey in self.known_terms:
            return self.known_terms[pkey]
        return None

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
        initial_scene = self.bridge.get_scene()
        self.known_terms = self._seed_opening_known_terms(initial_scene)
        self.warned_commitments = set()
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
            "known_terms": self.known_terms,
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
        self.known_terms = dict(state.get("known_terms") or {})
        self.warned_commitments = set(state.get("warned_commitments") or [])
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

    def _confirm_guidance_for_turn(
        self,
        *,
        scene_json: dict[str, Any],
        created_ids_this_turn: set[str],
    ) -> list[str]:
        """Build per-proposal structural guidance after Round 0 (purely from engine terms, no regexes)."""
        guidance: list[str] = []
        for item in scene_json.get("pending_proposals") or []:
            pid = str(item.get("id") or "")
            if not pid or pid not in created_ids_this_turn:
                continue
            pmeta = self._lookup_proposal(pid, scene_json)
            summary = (pmeta or {}).get("summary") or item.get("summary") or pid
            if pmeta is None:
                continue
            stakes = classify_proposal_stakes(pmeta)
            if not stakes["needs_agreement"]:
                guidance.append(
                    f"{pid} ({summary}): free, short, safe action — confirm {pid} now in this follow-up round "
                    f'with ["confirm", "{pid}"] without asking.'
                )
                continue
            if stakes["always_wait_turn"]:
                reasons = ", ".join(stakes["risk_reasons"]) or stakes["action"]
                guidance.append(
                    f"{pid} ({summary}): do NOT confirm yet (dangerous or irreversible: {reasons}). "
                    "State the terms, price, time, and risk plainly in natural prose and wait for the player's reply."
                )
                continue
            shown = self._lookup_shown_terms(pmeta)
            current = proposal_terms_snapshot(pmeta)
            if shown is not None:
                diffs = diff_proposal_terms(shown, current)
                if diffs:
                    guidance.append(
                        f"{pid} ({summary}): do NOT confirm yet ({'; '.join(diffs)}). "
                        "State the unshown or changed terms plainly in natural prose and wait for the player's reply."
                    )
                else:
                    guidance.append(
                        f"{pid} ({summary}): terms were already shown and unchanged. If the player clearly agreed in "
                        f'<LATEST_PLAYER_LINE>, confirm {pid} now in this follow-up round with '
                        f'["confirm", "{pid}", "--agree", "<exact agreeing words>"] instead of asking again.'
                    )
            else:
                has_unshown_numeric = stakes["has_price"] or stakes["has_pay"] or stakes["has_long_time"]
                if has_unshown_numeric:
                    guidance.append(
                        f"{pid} ({summary}): do NOT confirm yet (exact price, pay, or duration has not been shown). "
                        "State the exact terms plainly in natural prose and wait for the player's reply."
                    )
                else:
                    guidance.append(
                        f"{pid} ({summary}): if the player explicitly asked for this in <LATEST_PLAYER_LINE>, "
                        f'confirm {pid} now with ["confirm", "{pid}", "--agree", "<exact agreeing words>"].'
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
        if data.get("irreversible"):
            meta["irreversible"] = True
        if data.get("free_short_undoable") is True:
            meta["free_short_undoable"] = True
        if data.get("to"):
            meta["to"] = str(data["to"])
        if data.get("reason"):
            meta["reason"] = str(data["reason"])
        if data.get("request_id"):
            meta["request_id"] = str(data["request_id"])
        if data.get("title"):
            meta["title"] = str(data["title"])
        if isinstance(data.get("reward"), dict):
            meta["reward"] = dict(data["reward"])
        for extra_k in ("lot_id", "wreck_id", "compartment_id", "mode", "find_id", "choice_id", "role"):
            if data.get(extra_k):
                meta[extra_k] = str(data[extra_k])
        for num_k in ("pay", "share_pct"):
            if data.get(num_k) is not None and num_k not in meta:
                meta[num_k] = int(data[num_k])
        if "blind_bid" in data:
            meta["blind_bid"] = bool(data["blind_bid"])
        if argv and argv[0] == "pay":
            if not meta.get("to") and len(argv) >= 2:
                meta["to"] = str(argv[1])
            if not meta.get("reason"):
                for idx, tok in enumerate(argv):
                    if tok == "--for" and idx + 1 < len(argv):
                        meta["reason"] = argv[idx + 1]
                        break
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
        if argv and argv[0] == "course" and len(argv) >= 3 and argv[1] in ("enroll", "exam"):
            meta["course_id"] = argv[2]
        if argv and argv[0] == "apprentice" and len(argv) >= 3 and argv[1] == "ask":
            if data.get("master"):
                meta["master"] = str(data["master"])
            else:
                meta["master"] = argv[2]
            if data.get("skill"):
                meta["skill"] = str(data["skill"])
            else:
                for idx, tok in enumerate(argv):
                    if tok == "--skill" and idx + 1 < len(argv):
                        meta["skill"] = argv[idx + 1]
                        break
                    if tok.startswith("--skill="):
                        meta["skill"] = tok.split("=", 1)[1]
                        break
                if not meta.get("skill") and len(argv) >= 4 and not argv[3].startswith("-"):
                    meta["skill"] = argv[3]
        if argv and argv[0] == "act" and len(argv) >= 2:
            meta["action_id"] = " ".join(argv[1:])
        if argv and argv[0] == "request" and len(argv) >= 3 and argv[1] == "do":
            meta.setdefault("request_id", argv[2])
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

    def _last_storyteller_line(self) -> str | None:
        if self.recent_exchanges:
            last = str(self.recent_exchanges[-1].get("narration") or "").strip()
            if last:
                return last
        if self.shown_narrations:
            last = str(self.shown_narrations[-1] or "").strip()
            if last:
                return last
        if self.opening_text:
            return self.opening_text.strip() or None
        return None

    def _check_commitments_gate(
        self,
        cleaned: list[str],
        *,
        player_line: str,
        agree_quote: str | None,
        warned_this_turn: set[str],
    ) -> tuple[bool, str, list[str], bool]:
        """Guard `move`, `wait`, and `advance` against silently ending/missing active commitments.

        Returns (allowed, block_reason, cleared_warning_keys, verified_by_model).
        First attempt warns ONCE using exact engine commitment data; a later attempt on a
        subsequent turn requires a verbatim `--agree` quote verified by the isolated consent model.
        """
        if not cleaned:
            return True, "ok", [], False
        sub = cleaned[0]
        at_risk: list[dict[str, Any]] = []
        if sub == "move" and len(cleaned) >= 2:
            dest_q = " ".join(tok for tok in cleaned[1:] if not tok.startswith("-"))
            if dest_q:
                at_risk = self.bridge.check_commitments_for_action(for_move=dest_q)
        elif sub in ("wait", "advance") and len(cleaned) >= 2:
            until_val: str | None = None
            dur_parts: list[str] = []
            idx = 1
            while idx < len(cleaned):
                tok = cleaned[idx]
                if tok == "--until" and idx + 1 < len(cleaned):
                    until_val = cleaned[idx + 1]
                    idx += 2
                    continue
                if tok.startswith("--until="):
                    until_val = tok.split("=", 1)[1]
                    idx += 1
                    continue
                if not tok.startswith("-"):
                    dur_parts.append(tok)
                idx += 1
            dur_q = f"until {until_val.strip()}" if until_val else " ".join(dur_parts)
            if dur_q:
                at_risk = self.bridge.check_commitments_for_action(for_wait=dur_q)
        else:
            return True, "ok", [], False

        if not at_risk:
            return True, "ok", [], False

        unwarned = [
            r
            for r in at_risk
            if str(r.get("key") or "") not in self.warned_commitments
            or str(r.get("key") or "") in warned_this_turn
        ]
        all_warnings = [str(r.get("warning") or "") for r in at_risk if r.get("warning")]
        warning_blob = " ".join(all_warnings)

        if unwarned:
            for r in unwarned:
                k = str(r.get("key") or "")
                if k:
                    self.warned_commitments.add(k)
                    warned_this_turn.add(k)
            boss_here = any(bool(r.get("boss_present")) for r in unwarned)
            speaker_hint = (
                "Have the person in charge (who is here) tell the player plainly ONCE"
                if boss_here
                else "Tell the player plainly ONCE"
            )
            return (
                False,
                f"Paused before `{' '.join(cleaned)}` because an active commitment would be lost or missed: "
                f"{warning_blob} {speaker_hint} what is left and what going through with this costs, "
                "then wait for their choice. If they still choose to go ahead next turn, pass "
                '--agree "<exact agreeing words from their line>".',
                [],
                False,
            )

        # Already warned on an earlier turn: require verbatim --agree quote + isolated consent verifier
        line = (player_line or "").strip()
        if not quote_in_player_line(agree_quote, line):
            return (
                False,
                f"Blocked `{' '.join(cleaned)}`: this ends/misses a previously warned commitment "
                f"({warning_blob}) and needs `--agree \"<exact agreeing words>\"` from the player's latest line.",
                [],
                False,
            )

        desc = {
            "action": sub,
            "summary": f"Proceed with `{' '.join(cleaned)}` despite active commitment risk: {warning_blob}",
            "cost": {"money": 0, "minutes": 0},
            "notice": warning_blob,
            "irreversible": True,
        }
        verdict, reason = verify_consent_with_model(
            desc,
            line,
            agree_quote=agree_quote,
            last_storyteller_line=self._last_storyteller_line(),
            verifier_fn=self.verifier_fn,
        )
        if verdict == "yes":
            keys = [str(r.get("key") or "") for r in at_risk if r.get("key")]
            return True, "ok", keys, True
        if verdict == "unclear":
            return (
                False,
                f"Blocked `{' '.join(cleaned)}` — agreement is unclear ({reason}). "
                "Ask the player once, stating plainly what is unclear.",
                [],
                True,
            )
        return (
            False,
            f"Blocked `{' '.join(cleaned)}`: player did not choose to forfeit/miss the active commitment ({reason}).",
            [],
            True,
        )

    def _execute_guarded_command(
        self,
        raw_argv: list[str],
        *,
        player_line: str,
        scene_json: dict[str, Any],
        created_this_turn: set[str],
        warned_this_turn: set[str],
        completed_this_turn: list[str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """Strip --agree, validate, enforce commitment & consent gates, rewrite --by-player, and execute."""
        stripped_argv, agree_quote = extract_agree_quote(raw_argv)
        try:
            cleaned = self.bridge.validate_narrator_command(stripped_argv)
        except Exception as exc:
            return {
                "command": raw_argv,
                "rejected": True,
                "rc": 2,
                "duration_seconds": 0.0,
                "output": {"ok": False, "reason": str(exc)},
            }, None

        # 0. Active-commitment warn-once guard before move / wait / advance
        ok_comm, comm_reason, cleared_comm_keys, comm_verified = self._check_commitments_gate(
            cleaned,
            player_line=player_line,
            agree_quote=agree_quote,
            warned_this_turn=warned_this_turn,
        )
        if not ok_comm:
            return {
                "command": cleaned,
                "rejected": True,
                "blocked_by_runner": True,
                "rc": 2,
                "duration_seconds": 0.0,
                "output": {"ok": False, "reason": comm_reason},
            }, None

        # 1. Direct non-proposal command guards (default-guarded for all non-allowlisted direct commands)
        last_st_line = self._last_storyteller_line()
        if not comm_verified:
            ok_direct, direct_reason = check_direct_command_allowed(
                cleaned,
                player_line,
                agree_quote=agree_quote,
                scene_json=scene_json,
                last_storyteller_line=last_st_line,
                completed_this_turn=completed_this_turn,
                verifier_fn=self.verifier_fn,
            )
            if not ok_direct:
                return {
                    "command": cleaned,
                    "rejected": True,
                    "blocked_by_runner": True,
                    "rc": 2,
                    "duration_seconds": 0.0,
                    "output": {"ok": False, "reason": direct_reason},
                }, None

        # 2. Confirm / Decline handling: enforce structured approval & overwrite --by-player with real player_line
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
            pmeta_for_check = dict(pmeta) if isinstance(pmeta, dict) else pmeta
            if isinstance(pmeta_for_check, dict) and completed_this_turn:
                pmeta_for_check["completed_this_turn"] = list(completed_this_turn)
            allowed, deny_reason = check_confirm_allowed(
                pmeta_for_check,
                player_line,
                created_this_turn=(pid in created_this_turn),
                agree_quote=agree_quote,
                shown_terms=self._lookup_shown_terms(pmeta),
                last_storyteller_line=last_st_line,
                verifier_fn=self.verifier_fn,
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
        if not res.get("rejected") and (res.get("output") or {}).get("ok") and cleared_comm_keys:
            for k in cleared_comm_keys:
                self.warned_commitments.discard(k)
        if replaced_by_player:
            res["replaced_model_by_player"] = True
        if cleaned[0] in ("confirm", "decline"):
            res["injected_real_by_player"] = True
        if agree_quote is not None:
            res["agree_quote"] = agree_quote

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
        completed_steps_this_turn: list[str] = []
        warned_before_turn = set(self.warned_commitments)
        warned_this_turn: set[str] = set()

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
            known_terms_added = self._ingest_raised_requests_from_scene(scene_before)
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
                            warned_this_turn=warned_this_turn,
                            completed_this_turn=completed_steps_this_turn,
                        )
                        engine_seconds += float(res.get("duration_seconds") or 0.0)
                        command_results.append(res)
                        if not res.get("rejected"):
                            ran_any_engine = True
                            out_data = (res.get("output") or {}).get("data")
                            if isinstance(out_data, dict) and raw_cmd:
                                if raw_cmd[0] == "move":
                                    pl_name = str(out_data.get("name") or out_data.get("place") or raw_cmd[1])
                                    t_now = str(out_data.get("time") or "")
                                    t_hhmm = f" (now {t_now[11:16]})" if len(t_now) >= 16 else ""
                                    completed_steps_this_turn.append(f"Walked to {pl_name}{t_hhmm}")
                                elif raw_cmd[0] in ("wait", "advance"):
                                    t_now = str(out_data.get("time") or "")
                                    t_hhmm = t_now[11:16] if len(t_now) >= 16 else t_now
                                    completed_steps_this_turn.append(f"Waited/slept until {t_hhmm}")
                                elif raw_cmd[0] == "talk":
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

                # Fifteenth Part 3 + Seventeenth Part 6 + Round 5 Fixes 3, 7, Playcheck 3 #4
                from methuselah.machinery_filter import (
                    check_first_visit_back_error,
                    check_machinery_leak,
                    check_menu_ending,
                    strip_machinery_notes,
                )
                rep_issue = (
                    check_machinery_leak(narration)
                    or check_menu_ending(narration, player_line=clean_line)
                    or check_first_visit_back_error(narration, scene_json=scene_json)
                    or check_narration_repetition(
                        narration,
                        player_line=clean_line,
                        recent_exchanges=self.recent_exchanges,
                        command_results=command_results,
                        scene_json=scene_json,
                    )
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
                narration = strip_machinery_notes(narration)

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

                # Fifteenth Part 1 + Bystander memory: record both sides of every spoken exchange
                # (for named residents AND small invented crowd bystanders!) via `record`.
                already_recorded_with: set[str] = set()
                spoken_targets: list[tuple[str, str, str]] = []
                touched_bystander = False
                for cr in command_results:
                    cmd = cr.get("command") or []
                    out = cr.get("output") or {}
                    if not cmd or not out.get("ok") or not isinstance(out.get("data"), dict):
                        continue
                    if cmd[0] == "record" and out["data"].get("exchange_id"):
                        already_recorded_with.add(str(out["data"].get("with") or ""))
                    elif cmd[0] == "detail" and len(cmd) >= 3 and cmd[1] == "add" and cmd[2].lower() in ("bystander", "crowd", "passerby"):
                        touched_bystander = True
                    elif cmd[0] == "talk":
                        pinfo = out["data"].get("person") or {}
                        pid = str(pinfo.get("id") or "")
                        if pid and pid not in already_recorded_with and not any(t[0] == pid for t in spoken_targets):
                            spoken_targets.append((
                                pid,
                                str(out["data"].get("act") or ""),
                                str(out["data"].get("topic") or ""),
                            ))
                crowd_now = scene_json.get("crowd") if isinstance(scene_json.get("crowd"), dict) else None
                narration_has_dialogue = ('"' in narration or "\u201c" in narration)
                if (
                    crowd_now is not None
                    and (touched_bystander or (not spoken_targets and narration_has_dialogue and crowd_now.get("bystanders")))
                    and not any(w.startswith("bystander") for w in already_recorded_with)
                ):
                    spoken_targets.append(("bystander", "ask", "bystander conversation"))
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
                self.warned_commitments = set(warned_before_turn)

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

            # Turn succeeded: record shown_terms for any pending proposals/listed offers/raised requests,
            # commit bounded window, and append transcript entry.
            known_terms_added.update(self._collect_shown_terms_after_turn(command_results, scene_json, narration=narration))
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
                "known_terms_added": known_terms_added,
                "warned_commitments": sorted(self.warned_commitments),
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
        "--verifier-model",
        default=DEFAULT_VERIFIER_MODEL,
        help=f"Consent verifier model for costly/risky actions (default: {DEFAULT_VERIFIER_MODEL}).",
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
    verifier_fn: VerifierCallable | None = None,
) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    session = PlaySession(
        save_path=Path(args.save),
        model=args.model,
        verifier_model=args.verifier_model,
        chat_window=args.window,
        model_fn=model_fn,
        verifier_fn=verifier_fn,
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

"""Conversation engine: natural person resolution, single-best topic selection,
non-repetition, sticking refusals, greetings, unique wake replies, player-safe
talk output (no fact IDs or truth values), and full storyteller diagnostics.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any

from methuselah.clock import add_duration, parse_sim_time
from methuselah.details_and_requests import (
    SAFE_INVENTION_SUBJECTS,
    TERMINAL_REQUEST_STATUSES,
    check_request_conditions,
    consume_thread_remark,
    encode_stored_detail,
    is_request_active_now,
    is_request_eligible,
    is_request_spoken,
    person_details_list,
    person_life_dict,
    person_remembered_answers,
    person_request_states,
    person_requests_defs,
    pick_eligible_request_question,
    request_can_reach_player,
)
from methuselah.events import EventLog
from methuselah.gateways import change_trust
from methuselah.lives import (
    is_how_have_you_been_query,
    project_life_for_viewer,
    record_life_turn_shared,
)
from methuselah.friendship import (
    auto_keep_return_promise_on_talk,
    is_broken_promise_cooldown_active,
    maybe_vouch_or_introduce_friend,
    record_daily_visit_rapport,
    relationship_profile,
)
from methuselah.knowledge import (
    fact_note_ref,
    person_claims,
    person_knows,
    topic_matches,
)
from methuselah.obligations import settle_shift_wages
from methuselah.operations import RefusalError
from methuselah.situations import (
    evaluate_all_situations_resolutions,
    evaluate_condition,
    evaluate_willing_when_conditions,
    grant_claim,
    list_available_actions,
    render_prose,
)
from methuselah.visibility import (
    _action_disclosure_allowed,
    can_person_disclose_fact,
    filter_talk_response,
    met_person_ids,
    validate_live_interaction,
)
from methuselah.world import (
    effective_person_location,
    effective_person_seen_as,
    format_open_hours,
    get_meta,
)

# ---------- Event Projection (Event-Sourced Conversation Memory) ----------


def apply_dialogue_talked(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    """Project delivered topics and sticking offer refusals from dialogue_talked events."""
    p = event["payload"]
    player_id = str(event.get("actor_id") or "")
    npc_id = str(p.get("person_id") or "")
    if not player_id or not npc_id:
        return
    sim_time = str(event["sim_time"])
    place_id = str(event.get("location_id") or "")

    for tkey in p.get("delivered_topics") or []:
        tkey_s = str(tkey).strip()
        if not tkey_s:
            continue
        existing = conn.execute(
            """
            SELECT times_delivered FROM conversation_topics
            WHERE player_id = ? AND npc_id = ? AND topic_key = ?
            """,
            (player_id, npc_id, tkey_s),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO conversation_topics (
                    player_id, npc_id, topic_key, delivered_at, place_id, times_delivered
                ) VALUES (?, ?, ?, ?, ?, 1)
                """,
                (player_id, npc_id, tkey_s, sim_time, place_id),
            )
        else:
            conn.execute(
                """
                UPDATE conversation_topics
                SET delivered_at = ?, place_id = ?, times_delivered = ?
                WHERE player_id = ? AND npc_id = ? AND topic_key = ?
                """,
                (sim_time, place_id, int(existing["times_delivered"]) + 1, player_id, npc_id, tkey_s),
            )

    for rkey in p.get("reopened_offers") or []:
        rkey_s = str(rkey).strip()
        if rkey_s:
            conn.execute(
                "DELETE FROM conversation_refusals WHERE player_id = ? AND npc_id = ? AND offer_key = ?",
                (player_id, npc_id, rkey_s),
            )

    for okey in p.get("refused_offers") or []:
        okey_s = str(okey).strip()
        if okey_s:
            conn.execute(
                """
                INSERT OR REPLACE INTO conversation_refusals (
                    player_id, npc_id, offer_key, refused_at
                ) VALUES (?, ?, ?, ?)
                """,
                (player_id, npc_id, okey_s, sim_time),
            )


# ---------- Natural Person Resolution ----------

_PERSON_STOP_WORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "of",
        "in",
        "at",
        "by",
        "on",
        "to",
        "with",
        "who",
        "is",
        "are",
        "was",
        "near",
        "beside",
        "around",
        "from",
        "behind",
        "wearing",
        "holding",
        "sitting",
        "standing",
        "here",
        "there",
        "over",
        "that",
        "this",
        "one",
    }
)

_PERSON_TOKEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "lady": ("woman",),
    "guy": ("man",),
    "fellow": ("man",),
    "bloke": ("man",),
    "boy": ("nineteen", "young", "youth", "teen", "boy"),
    "kid": ("nineteen", "young", "youth", "teen", "kid"),
    "teen": ("nineteen", "young", "teen"),
    "teenager": ("nineteen", "young", "teen"),
    "loader": ("loader", "loading", "dock loader"),
    "photo": ("photo", "photograph"),
    "book": ("book", "notebook"),
    "receipt": ("receipt", "receipts"),
    "strap": ("strap", "straps"),
    "jacket": ("jacket", "coat"),
    "apron": ("apron",),
    "satchel": ("satchel", "bag"),
    "coveralls": ("coveralls", "coverall"),
}


def _opening_descriptions_map(conn: sqlite3.Connection) -> dict[str, str]:
    raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
    try:
        bundle = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    opening = bundle.get("opening") or {}
    out: dict[str, str] = {}
    for entry in opening.get("present_by_description") or []:
        pid = str(entry.get("id") or "").strip()
        desc = str(entry.get("description") or "").strip()
        if pid and desc:
            out[pid] = desc
    return out


def _workplace_cues_for_place(place_name: str, place_id: str) -> str:
    low = f"{place_name} {place_id}".lower()
    extras: list[str] = [place_name]
    if "counter" in low:
        extras.extend(["counter", "behind the counter", "noodle counter", "kettle"])
    if "office" in low or "registry" in low:
        extras.extend(["desk", "behind the desk", "counter", "clerk"])
    if "hall" in low:
        extras.extend(["hall", "board", "boards", "job board", "desk"])
    if "clinic" in low:
        extras.extend(["clinic", "ward", "desk"])
    if "yard" in low:
        extras.extend(["yard", "bay", "repair yard"])
    if "exchange" in low:
        extras.extend(["exchange", "desk", "counter"])
    return " ".join(extras)


def _token_in_hay(tok: str, hay: str) -> bool:
    candidates = _PERSON_TOKEN_SYNONYMS.get(tok, (tok,))
    for cand in candidates:
        if " " in cand:
            if re.search(rf"\b{re.escape(cand)}\b", hay):
                return True
            continue
        if re.search(rf"\b{re.escape(cand)}", hay):
            return True
        if len(cand) >= 4 and cand.endswith("s"):
            if re.search(rf"\b{re.escape(cand[:-1])}", hay):
                return True
        if len(cand) >= 5 and cand.endswith("er"):
            stem = cand[:-2]
            if re.search(rf"\b{re.escape(stem)}(?:er|ing|s)?\b", hay):
                return True
    return False


def resolve_person_query(
    conn: sqlite3.Connection,
    query: str,
    *,
    player_row: sqlite3.Row,
    sim_time: str,
    prefer_here: bool = True,
) -> sqlite3.Row:
    """Resolve a person by id, opaque ref, name, appearance, seen_as, opening description, or clear place phrase.

    Never leaks private activity or unmet distant identities.
    """
    q = query.strip()
    if not q:
        raise RefusalError("Unknown person")
    q_low = q.lower()
    here = player_row["location_id"]
    all_people = conn.execute("SELECT * FROM people ORDER BY id ASC").fetchall()
    met_ids = met_person_ids(conn, player_row["id"])
    # Single lookup boundary: knows ONLY people the player has met, living people currently
    # visible in the same room, and self. Any absent unmet stranger yields the exact same
    # `RefusalError("Unknown person")` as a name that does not exist.
    rows = [
        r
        for r in all_people
        if r["id"] == player_row["id"]
        or r["id"] in met_ids
        or (r["status"] == "alive" and effective_person_location(conn, r, sim_time)[0] == here)
    ]
    opening_descs = _opening_descriptions_map(conn)

    place_row = conn.execute("SELECT id, name FROM places WHERE id = ?", (here,)).fetchone()
    here_name = str(place_row["name"]) if place_row else ""

    def _safe_label(r: sqlite3.Row) -> str:
        if r["id"] in met_ids:
            return f"{r['name']} ({r['appearance']})" if r["appearance"] else r["name"]
        return r["appearance"] or f"a resident in their {(int(r['age']) // 10) * 10}s"

    # 1. Exact ID or save-stable opaque ref (e.g. 'person-3') among known/visible people only.
    for r in rows:
        if r["id"] == q or r["id"].lower() == q_low:
            return r
        if r["opaque_ref"] and r["opaque_ref"].lower() == q_low:
            return r

    # 2. Exact name
    for r in rows:
        if r["name"].lower() == q_low:
            return r

    # 3. Exact appearance or opening description match (preferring present)
    desc_exact = [
        r
        for r in rows
        if (r["appearance"] and r["appearance"].lower() == q_low)
        or (opening_descs.get(r["id"], "").lower() == q_low)
    ]
    if len(desc_exact) == 1:
        return desc_exact[0]
    if len(desc_exact) > 1 and prefer_here:
        here_only = [
            r
            for r in desc_exact
            if r["status"] == "alive" and effective_person_location(conn, r, sim_time)[0] == here
        ]
        if len(here_only) == 1:
            return here_only[0]

    # 4. Article-stripped substring and token match on player-visible descriptors
    q_core = re.sub(r"^(?:the|a|an)\s+", "", q_low).strip()
    q_tokens = [w for w in re.findall(r"[a-z0-9]+", q_core) if w not in _PERSON_STOP_WORDS]
    if not q_tokens:
        q_tokens = re.findall(r"[a-z0-9]+", q_core)

    def _visible_haystack(r: sqlite3.Row, *, is_here: bool) -> str:
        parts: list[str] = [r["name"], r["appearance"]]
        if r["id"] in met_ids:
            parts.extend([r["job_title"] or "", r["role"]])
        op_desc = opening_descs.get(r["id"], "")
        if op_desc:
            parts.append(op_desc)
        if is_here:
            seen = effective_person_seen_as(conn, r, sim_time)
            if seen:
                parts.append(seen)
            if r["job_place_id"] == here and here_name:
                parts.append(_workplace_cues_for_place(here_name, here))
        return " ".join(filter(None, parts)).lower()

    def _matches(r: sqlite3.Row, *, is_here: bool) -> bool:
        hay = _visible_haystack(r, is_here=is_here)
        if q_low in hay or (q_core and q_core in hay):
            return True
        if q_tokens and all(_token_in_hay(tok, hay) for tok in q_tokens):
            return True
        return False

    present_rows = [
        r
        for r in rows
        if r["status"] == "alive"
        and r["id"] != player_row["id"]
        and effective_person_location(conn, r, sim_time)[0] == here
    ]
    here_matches = [r for r in present_rows if _matches(r, is_here=True)]
    if prefer_here and len(here_matches) == 1:
        return here_matches[0]
    if prefer_here and len(here_matches) > 1:
        # Disambiguate ONLY if the query carries an explicit workplace positional cue
        # (e.g. "behind the counter") and strictly one matched person works here.
        workplace_cue = bool(
            re.search(r"\b(?:behind|running|minding|working|at\s+the\s+(?:counter|desk|kettle|board))\b", q_low)
        )
        if workplace_cue:
            workers = [r for r in here_matches if r["job_place_id"] == here]
            if len(workers) == 1:
                return workers[0]
        descs = "; ".join(_safe_label(m) for m in here_matches[:5])
        raise RefusalError(f"'{query}' could mean more than one person here: {descs}")

    all_matches = [r for r in rows if r["id"] != player_row["id"] and _matches(r, is_here=False)]
    if len(all_matches) == 1:
        return all_matches[0]
    if len(all_matches) > 1:
        descs = "; ".join(_safe_label(m) for m in all_matches[:5])
        raise RefusalError(f"'{query}' could mean more than one person: {descs}")
    raise RefusalError("Unknown person")


# ---------- Greetings & Waking Reactions ----------

_GREETING_WORDS = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "hiya",
        "howdy",
        "yo",
        "greetings",
        "good",
        "morning",
        "afternoon",
        "evening",
        "night",
        "there",
        "excuse",
        "me",
        "sorry",
        "pardon",
        "um",
        "uh",
        "well",
        "sir",
        "maam",
        "friend",
        "mate",
        "boss",
        "pal",
        "please",
    }
)


def is_pure_greeting(topic: str) -> bool:
    """Return True if the player's utterance is empty or purely a greeting with no question."""
    text = (topic or "").strip()
    if not text:
        return True
    cleaned = re.sub(r"[^a-z0-9'\s]", " ", text.lower())
    tokens = [t.strip("'") for t in cleaned.split() if t.strip("'")]
    if not tokens:
        return True
    remaining = [t for t in tokens if t not in _GREETING_WORDS]
    return len(remaining) == 0


_SMALL_TALK_EXCLUSION_RE = re.compile(
    r"\b(?:ships?|haulers?|patient\s+margin|iron\s+lantern|salt\s+ledger|cinnabar|veridian|"
    r"captains?|first\s+mate|crews?|berths?|doors?|seals?|gaskets?|gauges?|leaks?|inspections?|"
    r"filings?|dockets?|manifests?|port\s+office|repair\s+yard|hiring|jobs?|shifts?|"
    r"pay|price|prices|cost|costs|how\s+much|scrip|tabs?|slates?|debts?|loans?|quotes?|certs?|"
    r"certificates?|bunks?|nights?|rent|bots?|archives?|ledgers?|deaths?|probate|estates?|"
    r"wills?|heirs?|cop(?:y|ies)|law|statutes?|clinic|intake|claims?|kestrel|escrow|prospectus|"
    r"telemetry|rigs?|drift|beacons?|concessions?|council|ethics|audits?|notes?|timestamps?|"
    r"earth|mars|long[\s-]life|parcels?|deliver(?:y|ies)?|last\s+hand|former\s+hand|walked\s+off|walk\s+off|quit|"
    r"who\s+are\s+you|your\s+name|where\s+is|directions?|open\s+hours|exits?|"
    r"dov|wanjiru|ines|teo|tunde|meera|mirembe|leocadia|naomi|petra|farid|ravi|harun|mariam|"
    r"chidi|kofi|sunniva|amara|ishaan|emeka|jorgen|sanaa|tomas|oyelaran)\b",
    re.IGNORECASE,
)

_SMALL_TALK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bdo\s+you\s+(?:like|enjoy|prefer|eat|drink|mind|miss)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:how\s+are\s+you|how'?s\s+(?:it\s+going|your\s+(?:day|morning|afternoon|evening|week)|"
        r"the\s+(?:broth|tea|noodles|food|soup|gravity|coffee|air)))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:busy|quiet|slow|long|rough|good|nice|cold|warm)\s+"
        r"(?:morning|day|afternoon|evening|night|weather|broth|tea|noodles|soup|bowl|boots|coat|mug)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:what'?s\s+your\s+favou?rite|got\s+a\s+favou?rite|sleep\s+well|keeping\s+(?:warm|busy)|"
        r"enjoying\s+your|taste(?:s)?\s+good|hot\s+enough|too\s+salty|low\s+gravity\s+(?:treating|getting))\b",
        re.IGNORECASE,
    ),
)


def is_small_talk(positive_text: str, full_text: str) -> bool:
    """Return True when the utterance is casual small talk with no world/investigative inquiry."""
    text = (positive_text or full_text or "").strip()
    if not text or is_pure_greeting(text):
        return False
    if _SMALL_TALK_EXCLUSION_RE.search(text):
        return False
    # Asking about people ("who do you like / trust / work with?") is a life/opinion inquiry, not small talk
    if re.search(r"\bwho\s+do\s+you\s+(?:like|trust|avoid|dislike|work\s+with)\b", text, re.IGNORECASE):
        return False
    # Asking about work/jobs ("any work going?") is not small talk, whereas "do you like working here/up on the rings?" is.
    if re.search(r"\bwork\b", text, re.IGNORECASE) and not re.search(r"\bdo\s+you\s+(?:like|enjoy)\s+work", text, re.IGNORECASE):
        return False
    return any(pat.search(text) for pat in _SMALL_TALK_PATTERNS)


def greeting_for_person(
    npc_row: sqlite3.Row,
    *,
    already_met: bool,
    sim_time: str,
    player_name: str = "",
    bond: dict[str, Any] | None = None,
) -> str:
    """Return an in-character greeting. A resident introduces themselves once in a lifetime."""
    hour = parse_sim_time(sim_time).hour
    salutation = "Morning." if hour < 12 else ("Afternoon." if hour < 18 else "Evening.")
    standing = str((bond or {}).get("standing") or "")
    first_player = str(player_name or "").strip().split()[0] if player_name else ""
    if already_met:
        if standing == "strained":
            return f"{salutation}"
        if (bond or {}).get("greets_by_name") and first_player:
            if standing == "confidant":
                return f"{salutation[:-1]}, {first_player}. Saved you a spot."
            if standing == "friend":
                return f"{salutation[:-1]}, {first_player}. Good to see you."
            return f"{salutation[:-1]}, {first_player}."
        return f"{salutation} Good to see you again."
    custom = str(npc_row["greeting"] or "").strip() if "greeting" in npc_row.keys() else ""
    if custom:
        return re.sub(r"^((?:[^'\"\u201c]*['\"\u201c])?)(?:Good )?(?:[Mm]orning|[Aa]fternoon|[Ee]vening)\b", lambda m: m.group(1) + salutation[:-1], custom, count=1)
    first = str(npc_row["name"]).split()[0]
    return f"{salutation} {first}. What can I do for you?"


def wake_reaction_for_person(npc_row: sqlite3.Row) -> str:
    """Return a unique per-resident wake reaction (using v7 `wake_reply` when available)."""
    custom = str(npc_row["wake_reply"] or "").strip() if "wake_reply" in npc_row.keys() else ""
    if custom:
        return custom
    name = str(npc_row["name"])
    traits = set(json.loads(npc_row["traits_json"] or "[]"))
    if "cautious" in traits or "quiet" in traits:
        return f"{name} wakes with a start, hand tensing before relaxing. \"Keep it brief—what's wrong?\""
    if "patient" in traits or "retired-hand" in traits:
        return f"{name} sits up slowly and swings a boot over the edge. \"Someone's up early. What is it?\""
    if "anxious" in traits or "meticulous" in traits:
        return f"{name} blinks awake and checks the chronometer with a sharp breath. \"What hour is it?\""
    # Deterministic fallback pool by person id so no two nearby strangers copy one line.
    pool = [
        f"{name} blinks awake, squinting against the corridor light. \"That had better not wait till morning.\"",
        f"{name} pushes the curtain back an inch and rubs both eyes. \"Yeah? What's the trouble?\"",
        f"{name} mutters, sits up on one elbow, and waits for you to speak.",
        f"{name} exhales through their nose, waking fast. \"Speak up—I'm listening.\"",
    ]
    idx = int(hashlib.sha256(str(npc_row["id"]).encode("utf-8")).hexdigest()[:8], 16) % len(pool)
    return pool[idx]


def refusal_reply_for_person(npc_row: sqlite3.Row) -> str:
    custom = str(npc_row["refusal_reply"] or "").strip() if "refusal_reply" in npc_row.keys() else ""
    if custom:
        return custom
    return "Fair enough. I won't push it—ask again if you change your mind."


def repeat_reply_for_person(npc_row: sqlite3.Row) -> str:
    custom = str(npc_row["repeat_reply"] or "").strip() if "repeat_reply" in npc_row.keys() else ""
    if custom:
        return custom
    return "I already told you what I have on that."


# ---------- Polarity, Negation & Sticking Refusals ----------

OFFER_CATEGORY_TERMS: dict[str, frozenset[str]] = {
    "ship": frozenset({"ship", "ships", "berth", "berths", "hauler", "haulers", "voyage", "vessel", "patient margin", "patient-margin", "iron lantern", "veridian loop", "salt ledger", "cinnabar"}),
    "parcel": frozenset({"parcel", "parcels", "delivery", "package", "errand", "clinic parcel", "clinic-parcel"}),
    "shift": frozenset({"shift", "shifts", "counter shift", "counter-shift"}),
}

_JOB_KIND_TO_CATEGORY = {
    "berth": "ship",
    "delivery": "parcel",
    "shift": "shift",
}

_NEGATION_RE = re.compile(
    r"(?:^|\b)(?:not|no|never|drop|skip|forget|refuse|decline|pass\s+on|done\s+with|"
    r"enough\s+(?:about|of)|stop\s+(?:offering|mentioning|pushing|talking\s+about)|"
    r"don'?t\s+(?:want|need|offer|mention|push|bring\s+up)|won'?t\s+take|"
    r"no\s+thanks\s+to)\s+(?:the\s+|a\s+|an\s+|that\s+|this\s+|your\s+|any\s+|about\s+)?"
    r"([a-z0-9][a-z0-9\-' ]{1,30})",
    re.IGNORECASE,
)

_WORK_ASK_WORDS = frozenset(
    {
        "work",
        "job",
        "jobs",
        "offer",
        "offers",
        "hire",
        "hiring",
        "shift",
        "shifts",
        "parcel",
        "wage",
        "wages",
        "day work",
        "day rate",
        "station work",
        "earn",
        "earning",
    }
)

_DEFINITIONAL_ONLY_RE = re.compile(
    r"^\s*(?:what(?:'s|\s+is|\s+are)|explain|define)\s+(?:a\s+|an\s+|the\s+)?(?:berth|shift|parcel|certificate|cert)\b[?.!\s]*$",
    re.IGNORECASE,
)


def _phrase_in_text(phrase: str, text_low: str) -> bool:
    norm = phrase.lower().replace("-", " ").replace("_", " ").strip()
    t_norm = text_low.replace("-", " ").replace("_", " ")
    if not norm:
        return False
    return re.search(rf"\b{re.escape(norm)}\b", t_norm) is not None


def parse_utterance_polarity(
    topic: str,
    *,
    active_refusals: set[str],
    open_jobs: list[sqlite3.Row],
) -> dict[str, Any]:
    """Separate negated/refused targets from positively asked content in a player utterance."""
    text = (topic or "").strip()
    text_low = text.lower()
    negated_spans: list[str] = []
    positive_parts: list[str] = []

    clauses = re.split(r"(?<=[.!?;\n])\s+|\s*[.!?;\n]+\s*", text_low)
    for clause in clauses:
        c = clause.strip()
        if not c:
            continue
        last_end = 0
        pos_buf: list[str] = []
        for m in _NEGATION_RE.finditer(c):
            pos_buf.append(c[last_end : m.start()])
            # Stop the negated span at commas or conjunctions ('but', 'and i', 'i want', 'where')
            span_raw = m.group(1)
            span_cut = re.split(r"(?:,|\b(?:but|where|what|how|when|who|i'll|i will|i want|is there)\b)", span_raw)[0].strip()
            if span_cut:
                negated_spans.append(span_cut)
            # Re-add anything after the split inside group(1) as positive text
            consumed_len = m.start(1) + len(span_cut)
            last_end = consumed_len
        pos_buf.append(c[last_end:])
        positive_parts.append(" ".join(p.strip() for p in pos_buf if p.strip()))

    positive_text = " ".join(p for p in positive_parts if p).strip()
    negated_blob = " . ".join(negated_spans)

    negated_terms: set[str] = set()
    newly_refused: set[str] = set()
    for cat, terms in OFFER_CATEGORY_TERMS.items():
        if any(_phrase_in_text(term, negated_blob) for term in terms):
            negated_terms.update(terms)
            newly_refused.add(cat)
            for j in open_jobs:
                if _JOB_KIND_TO_CATEGORY.get(j["job_kind"]) == cat:
                    newly_refused.add(str(j["id"]))

    # Also check specific job IDs/titles mentioned inside a negated span
    for j in open_jobs:
        jid = str(j["id"])
        jtitle = str(j["title"]).lower()
        if _phrase_in_text(jid, negated_blob) or (jtitle and _phrase_in_text(jtitle, negated_blob)):
            newly_refused.add(jid)

    # Do not refuse a category if the player positively accepted it in another clause of the same utterance
    # (e.g., "not the ship. not the parcel. I'll take the counter shift")
    positive_accept_re = re.compile(r"\b(?:take|accept|want|do|work)\s+(?:the\s+|a\s+)?([a-z0-9\- ]{2,25})", re.IGNORECASE)
    for m in positive_accept_re.finditer(positive_text):
        acc = m.group(1)
        for cat, terms in OFFER_CATEGORY_TERMS.items():
            if any(_phrase_in_text(term, acc) for term in terms):
                newly_refused.discard(cat)
                for j in open_jobs:
                    if _JOB_KIND_TO_CATEGORY.get(j["job_kind"]) == cat:
                        newly_refused.discard(str(j["id"]))

    # Reopen a previously refused offer ONLY when positively asked about (not merely complained about like "only shows ships")
    complaint_only_re = re.compile(r"\bonly\s+shows?\s+(?:ships?|berths?|parcels?)\b", re.IGNORECASE)
    reopen_text = complaint_only_re.sub("", positive_text)
    reopened: set[str] = set()
    for rkey in active_refusals:
        if rkey in newly_refused:
            continue
        if rkey in OFFER_CATEGORY_TERMS:
            if any(_phrase_in_text(term, reopen_text) for term in OFFER_CATEGORY_TERMS[rkey]):
                reopened.add(rkey)
                for j in open_jobs:
                    if _JOB_KIND_TO_CATEGORY.get(j["job_kind"]) == rkey:
                        reopened.add(str(j["id"]))
        elif _phrase_in_text(rkey, reopen_text):
            reopened.add(rkey)
            for j in open_jobs:
                if str(j["id"]) == rkey:
                    cat = _JOB_KIND_TO_CATEGORY.get(j["job_kind"])
                    if cat:
                        reopened.add(cat)

    effective_refusals = (active_refusals - reopened) | newly_refused
    return {
        "positive_text": positive_text,
        "negated_blob": negated_blob,
        "negated_terms": negated_terms,
        "newly_refused": sorted(newly_refused),
        "reopened": sorted(reopened),
        "effective_refusals": effective_refusals,
    }


def asked_about_work(positive_text: str) -> bool:
    """Return True only when the player positively asked about work, jobs, shifts, or offers."""
    if not positive_text or _DEFINITIONAL_ONLY_RE.match(positive_text):
        return False
    if any(_phrase_in_text(w, positive_text) for w in _WORK_ASK_WORDS):
        return True
    # Only treat "berth" as asking for work offers when not definitional and not referencing
    # berth filings, assignments, monitors, concessions, or a numbered/named dock berth.
    cleaned_berth = re.sub(
        r"\bberths?\s+(?:filings?|assignments?|monitors?|concessions?|north|\d+)\b",
        " ",
        positive_text,
        flags=re.IGNORECASE,
    )
    if _phrase_in_text("berth", cleaned_berth) and not re.search(
        r"\bwhat(?:'s|\s+is)\s+a\s+berth\b", cleaned_berth, re.IGNORECASE
    ):
        return True
    return False


def _offer_is_refused(job_row: sqlite3.Row, effective_refusals: set[str]) -> bool:
    if str(job_row["id"]) in effective_refusals:
        return True
    cat = _JOB_KIND_TO_CATEGORY.get(str(job_row["job_kind"]))
    return bool(cat and cat in effective_refusals)


def _filter_refused_offer_sentences(says: str, effective_refusals: set[str], unrefused_offers: list[dict[str, Any]], refusal_reply: str) -> str:
    """Remove pitches for refused offers from a combined multi-offer topic line."""
    if not effective_refusals:
        return says
    # Check if this speech actually pitches any refused offer category
    says_low = says.lower()
    mentions_refused = False
    for cat in ("ship", "parcel", "shift"):
        if cat in effective_refusals and any(_phrase_in_text(t, says_low) for t in OFFER_CATEGORY_TERMS[cat]):
            mentions_refused = True
            break
    if not mentions_refused:
        return says

    # Split into sentences/clauses while preserving punctuation cleanly
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", says.strip()) if p.strip()]
    kept: list[str] = []
    for part in parts:
        p_low = part.lower()
        # Handle semicolon-separated sub-clauses inside one sentence
        if ";" in part:
            subparts = [sp.strip() for sp in part.split(";") if sp.strip()]
            kept_subs = []
            for sp in subparts:
                sp_low = sp.lower()
                drop_sp = any(
                    cat in effective_refusals and any(_phrase_in_text(t, sp_low) for t in OFFER_CATEGORY_TERMS[cat])
                    for cat in ("ship", "parcel", "shift")
                )
                if not drop_sp:
                    kept_subs.append(sp)
            if kept_subs:
                rejoined = "; ".join(kept_subs)
                if not rejoined.endswith((".", "!", "?")):
                    rejoined += "."
                kept.append(rejoined)
            continue
        drop = False
        for cat in ("ship", "parcel", "shift"):
            if cat in effective_refusals and any(_phrase_in_text(t, p_low) for t in OFFER_CATEGORY_TERMS[cat]):
                other_unrefr = any(
                    oc not in effective_refusals and any(_phrase_in_text(t, p_low) for t in OFFER_CATEGORY_TERMS[oc])
                    for oc in ("ship", "parcel", "shift")
                    if oc != cat
                )
                if not other_unrefr:
                    drop = True
                    break
        if not drop:
            kept.append(part)

    # Also clean "Three clocks open this morning..." lead-in when some offers were dropped
    cleaned = " ".join(kept).strip()
    if not cleaned or ("three clocks" in cleaned.lower() and len(effective_refusals) > 0):
        if unrefused_offers:
            descs = []
            for o in unrefused_offers[:3]:
                descs.append(f"{o['title']} ({o['pay']} scrip, {o['duration_hours']}h)")
            return f"{refusal_reply} Still open if you want it: " + "; ".join(descs) + "."
        return refusal_reply
    return cleaned


# ---------- Topic Scoring, Single-Best Selection & Non-Repetition ----------

_GENERIC_TRIGGERS = frozenset({"you", "self", "here", "me", "it", "this", "that"})

# Single everyday station words that may appear in ordinary chatter.
# None of these may by themselves (or paired only with each other) open a private (hidden) fact;
# opening a hidden fact requires >= 2 distinct subject signals including >= 1 strong entity or
# domain-specific subject signal.
_CASUAL_EVERYDAY_TRIGGERS = frozenset(
    {
        "money",
        "price",
        "prices",
        "pay",
        "buy",
        "work",
        "ship",
        "ships",
        "hauler",
        "door",
        "walked",
        "held",
        "last time",
        "note",
        "date",
        "copy",
        "copies",
        "wake",
        "waking",
        "intake",
        "slate",
        "credit",
        "tab",
        "quote",
        "repair",
        "yard",
        "gauge",
        "filing",
        "inspection",
        "claim",
        "rig",
        "orbit",
        "orbital",
        "chart",
        "calendar",
        "occupation",
        "lease",
        "patrol",
        "mother",
        "family",
        "gossip",
        "rumour",
        "rumor",
        "law",
        "ceres",
        "ledger",
        "settlement",
        "report",
        "proof",
        "quit",
        "mutter",
        "quiet",
        "stake",
        "debt",
        "protection",
        "north berths",
        "port office",
        "civic registry",
        "claims exchange",
        "hiring hall",
        "repair yard",
        "clinic",
        "spinning ward clinic",
        "middle rings plaza",
        "docks concourse",
    }
)

_PRIVATE_INQUIRY_CUE_RE = re.compile(
    r"\?|\b(?:what|who|why|where|when|how|which|did|does|do|is|are|was|were|have|has|had|"
    r"can|could|would|tell\s+me|heard|know\s+about|ask|asking|about|check|confirm|true)\b",
    re.IGNORECASE,
)


def _private_topic_subject_matched(
    conn: sqlite3.Connection,
    *,
    entry: dict[str, Any],
    rev_fact_id: str,
    matched_triggers: list[str],
    syn_hits: int,
    positive_text: str,
    full_text: str,
    norm_act: str,
    npc_row: sqlite3.Row,
    place_id: str,
    player_id_for_followup: str = "",
) -> bool:
    """Enforce that a hidden fact is NEVER opened by a single casual shared word or synonym hit.

    Requires:
      1. Direct match (never synonym-only expansion).
      2. If norm_act is a casual non-question act (tell/comfort/joke/invite/etc.) with no inquiry cue,
         require an explicit bound entity + domain subject match rather than a passing remark.
      3. At least 2 distinct subject signals AND at least 1 strong signal (either a bound non-speaker,
         non-place entity such as a ship/claim/other resident, or a distinctive non-everyday subject term).
    """
    if syn_hits > 0 or not positive_text:
        return False

    pos_low = positive_text.lower().replace("-", " ").replace("_", " ")
    place_rows = conn.execute("SELECT id, name FROM places").fetchall()
    place_ids = {str(r["id"]) for r in place_rows}
    place_names_low = {str(r["name"]).strip().lower().replace("-", " ") for r in place_rows}

    npc_id = str(npc_row["id"])
    f_row = conn.execute("SELECT about_json, summary FROM facts WHERE id = ?", (rev_fact_id,)).fetchone()
    if f_row is None:
        return False

    # 1. Gather bound non-speaker, non-place entities associated with this hidden fact (and its situation)
    entity_ids: set[str] = set()
    try:
        for eid in json.loads(f_row["about_json"] or "[]"):
            if str(eid) not in place_ids and str(eid) != npc_id:
                entity_ids.add(str(eid))
    except (ValueError, TypeError):
        pass

    # Also include non-place entities bound in the situation owning this hidden fact (e.g. $creditor Wanjiru
    # when speaking to Dov, or $ship Patient Margin when speaking to Petra/Teo/Tomas)
    sit_rows = conn.execute("SELECT bindings_json FROM situations").fetchall()
    for srow in sit_rows:
        try:
            bnds = json.loads(srow["bindings_json"] or "{}")
        except (ValueError, TypeError):
            continue
        fact_ids_in_sit = {
            str(v.get("id")) for v in bnds.values() if isinstance(v, dict) and v.get("type") == "fact"
        }
        if rev_fact_id not in fact_ids_in_sit:
            continue
        for v in bnds.values():
            if not isinstance(v, dict):
                continue
            btype = v.get("type")
            bid = str(v.get("id") or "")
            if btype in ("person", "ship", "object") and bid and bid != npc_id and bid not in place_ids:
                entity_ids.add(bid)

    matched_entities: set[str] = set()
    for eid in entity_ids:
        names_to_check: set[str] = set()
        prow = conn.execute("SELECT name FROM people WHERE id = ?", (eid,)).fetchone()
        if prow is not None and prow["name"]:
            full_n = str(prow["name"]).strip().lower()
            names_to_check.add(full_n)
            for pt in re.findall(r"[a-z]+", full_n):
                if len(pt) >= 3 and pt not in ("captain", "the", "and"):
                    names_to_check.add(pt)
        else:
            srow = conn.execute("SELECT name FROM ships WHERE id = ?", (eid,)).fetchone()
            if srow is not None and srow["name"]:
                names_to_check.add(str(srow["name"]).strip().lower())
            else:
                names_to_check.add(eid.lower().replace("-", " "))
        for nm in names_to_check:
            nm_norm = nm.replace("-", " ").replace("_", " ").strip()
            if nm_norm and re.search(rf"\b{re.escape(nm_norm)}\b", pos_low):
                matched_entities.add(eid)
                break

    # 2. Classify matched triggers into strong vs casual-supporting (deduplicated by stem)
    strong_signals: set[str] = {f"ent:{eid}" for eid in matched_entities}
    all_signals: set[str] = set(strong_signals)

    for mt in matched_triggers:
        t_norm = mt.strip().lower().replace("-", " ").replace("_", " ")
        if not t_norm or t_norm in _GENERIC_TRIGGERS:
            continue
        # Skip triggers that just duplicate a matched entity name
        stem = t_norm[:-1] if (len(t_norm) >= 4 and t_norm.endswith("s") and " " not in t_norm) else t_norm
        # Check if this trigger is a matched entity alias (avoid double-counting entity + trigger)
        is_entity_alias = False
        for eid in matched_entities:
            eid_norm = eid.lower().replace("-", " ")
            if t_norm == eid_norm or (len(t_norm) >= 3 and t_norm in eid_norm.split()):
                is_entity_alias = True
                break
        if is_entity_alias:
            continue

        sig_key = f"trig:{stem}"
        all_signals.add(sig_key)
        if t_norm not in _CASUAL_EVERYDAY_TRIGGERS and t_norm not in place_names_low:
            strong_signals.add(sig_key)

    # 3. Also recognize distinctive subject words from the fact's own summary (so plain language works!)
    summary_low = str(f_row["summary"] or "").lower().replace("-", " ")
    place_word_tokens = {
        pt for pn in place_names_low for pt in re.findall(r"[a-z]{4,}", pn)
    } | {"berth", "berths", "dock", "docks", "port", "office", "registry", "civic", "north", "clinic", "ward", "plaza", "hall", "yard", "deck", "decks", "ring", "rings", "bay", "bays"}
    _FACT_STOP = frozenset(
        {
            "about", "after", "against", "before", "behind", "between", "could", "every", "first",
            "from", "going", "have", "here", "into", "just", "keep", "keeps", "last", "leaving",
            "more", "most", "much", "need", "needs", "only", "other", "over", "said", "says",
            "should", "since", "some", "still", "than", "that", "their", "them", "then", "there",
            "these", "they", "this", "through", "under", "until", "very", "want", "wants", "were",
            "what", "when", "where", "which", "while", "with", "without", "would", "years", "days",
            "hours", "left", "long", "made", "make", "next", "once", "open", "part", "same", "take",
            "time", "told", "took", "well", "will", "work", "back", "been", "being", "both", "call",
            "came", "come", "does", "done", "down", "even", "four", "give", "good", "held", "high",
            "hold", "holds", "home", "know", "late", "line", "little", "look", "name", "near",
            "paid", "past", "place", "quiet", "quietly", "rather", "real", "right", "runs", "running",
            "said", "seen", "sent", "ship", "ships", "short", "side", "sign", "signed", "small",
            "soon", "stay", "stop", "stopped", "sure", "talk", "thing", "think", "three", "today",
            "turn", "twelve", "twenty", "week", "weeks", "went", "whole", "whose", "word", "year",
            "alone", "also", "another", "around", "asked", "avoid", "avoids", "body", "broken",
            "buying", "ceres", "check", "clear", "closes", "cutting", "earth", "entry", "final",
            "flat", "fresh", "heard", "inner", "layer", "local", "losing", "moved", "moving",
            "named", "naming", "never", "night", "notes", "office", "older", "original", "outside",
            "owes", "person", "point", "public", "puts", "reading", "really", "reason", "recent",
            "record", "records", "release", "residual", "return", "room", "runs", "sale", "scrip",
            "selling", "shift", "slipped", "spot", "stand", "standard", "start", "station", "story",
            "strip", "table", "tally", "their", "there", "these", "three", "tight", "times", "tried",
            "trying", "using", "value", "waiting", "walks", "watch", "water", "woke", "woman",
            "working", "wrote", "young", "cargo", "pressure", "company", "family", "forty", "eight",
            "nineteen", "second", "third", "seven", "hundred", "thousand",
        }
    ) | _CASUAL_EVERYDAY_TRIGGERS | place_word_tokens
    for tok in set(re.findall(r"[a-z0-9]{4,}", summary_low)):
        if tok in _FACT_STOP or tok in place_names_low:
            continue
        # Skip tokens that are parts of already-matched entity names
        if any(tok in eid.lower().replace("-", " ").split() for eid in entity_ids):
            continue
        stem = tok[:-1] if (len(tok) >= 5 and tok.endswith("s")) else tok
        if re.search(rf"\b{re.escape(stem)}[a-z]{{0,3}}\b", pos_low):
            sig_key = f"fact:{stem}"
            # Don't double-count an already-counted trigger stem
            if f"trig:{stem}" not in all_signals:
                all_signals.add(sig_key)
                strong_signals.add(sig_key)

    # 3b. Also count explicit non-everyday `when.asked_about` triggers matched in positive_text
    # (e.g. "I was offered your berth on Patient Margin" matches `asked_about: offered` + `Patient Margin`).
    def _collect_when_asked(conds: Any) -> set[str]:
        out: set[str] = set()
        if isinstance(conds, list):
            for c in conds:
                out.update(_collect_when_asked(c))
        elif isinstance(conds, dict):
            if conds.get("type") == "asked_about" and conds.get("topic"):
                out.add(str(conds["topic"]).strip().lower().replace("-", " "))
            for sub in ("conds", "cond"):
                if sub in conds:
                    out.update(_collect_when_asked(conds[sub]))
        return out

    when_asked = _collect_when_asked(entry.get("when", []))
    for wa in when_asked:
        if not wa or wa in _CASUAL_EVERYDAY_TRIGGERS or wa in place_names_low:
            continue
        if any(wa == eid.lower().replace("-", " ") or (len(wa) >= 3 and wa in eid.lower().replace("-", " ").split()) for eid in matched_entities):
            continue
        if re.search(rf"\b{re.escape(wa)}\b", pos_low):
            stem = wa[:-1] if (len(wa) >= 4 and wa.endswith("s") and " " not in wa) else wa
            if f"trig:{stem}" not in all_signals and f"fact:{stem}" not in all_signals:
                all_signals.add(f"when:{stem}")

    # Non-question casual remarks (tell/comfort/joke/invite/etc.) must never spill secrets accidentally
    if norm_act in ("tell", "comfort", "joke", "invite", "sit_quietly", "say_goodbye"):
        if not _PRIVATE_INQUIRY_CUE_RE.search(full_text):
            if not (matched_entities and len(all_signals) >= 2 and len(strong_signals) >= 2):
                return False

    if len(all_signals) >= 2 and len(strong_signals) >= 1:
        return True

    # Direct proper-name lookup (e.g. `talk wanjiru --topic "dov"` or `--topic "Dov Amadi"`):
    # When the entire topic is ONLY the proper name (1-2 words) of a bound non-speaker person
    # explicitly listed in this topic's `when` `asked_about` condition, accept it cleanly.
    pos_words = re.findall(r"[a-z0-9]+", pos_low)
    if matched_entities and 1 <= len(pos_words) <= 2 and norm_act not in ("tell", "comfort", "joke", "invite", "sit_quietly", "say_goodbye"):
        if any(
            wa and (wa == pos_low.strip() or any(w == wa or wa in w for w in pos_words))
            for wa in when_asked
            if wa not in _CASUAL_EVERYDAY_TRIGGERS and wa not in place_names_low
        ):
            return True

    # Follow-up exception: if THIS exact NPC has ALREADY shared a hidden fact from the SAME situation
    # with this player, allow a direct plain-language follow-up question (e.g. "What did the gauges show?"
    # or "Why won't you put your name on a report?") without forcing the player to repeat the ship's name.
    if _PRIVATE_INQUIRY_CUE_RE.search(full_text) and len(all_signals) >= 1:
        same_sit_hidden: set[str] = set()
        for srow in sit_rows:
            try:
                bnds = json.loads(srow["bindings_json"] or "{}")
            except (ValueError, TypeError):
                continue
            fids = {str(v.get("id")) for v in bnds.values() if isinstance(v, dict) and v.get("type") == "fact"}
            if rev_fact_id in fids:
                same_sit_hidden.update(fids)
        if same_sit_hidden:
            q_marks = ",".join("?" for _ in same_sit_hidden)
            already_shared = conn.execute(
                f"""
                SELECT 1 FROM knowledge_claims c
                JOIN facts f ON f.id = c.fact_id
                WHERE c.person_id = ?
                  AND f.visibility = 'hidden'
                  AND c.fact_id IN ({q_marks})
                  AND (
                      (c.source_type = 'told_by' AND c.source_person_id = ?)
                      OR c.source_type = ?
                  )
                LIMIT 1
                """,
                (str(player_id_for_followup), *sorted(same_sit_hidden), npc_id, f"conversation:{npc_id}"),
            ).fetchone()
            if already_shared is not None:
                return True

    return False

_SYNONYM_EXPANSIONS: list[tuple[re.Pattern[str], tuple[str, ...]]] = [
    (re.compile(r"\b(?:bed|beds|sleep|sleeping|pod|curtain)\b", re.IGNORECASE), ("bunk", "deck 3")),
    (re.compile(r"\b(?:way\s+out|directions?|where\s+is|find\s+my|get\s+to|exits?)\b", re.IGNORECASE), ("places", "directions", "deck 3")),
    (re.compile(r"\b(?:eating|hungry|food|broth|soup|drink|tea|having|meal)\b", re.IGNORECASE), ("noodles", "bowl", "prices", "meal")),
    (re.compile(r"\b(?:who\s+are\s+you|what'?s\s+your\s+name|what\s+is\s+your\s+name|your\s+name)\b", re.IGNORECASE), ("self", "name")),
    (re.compile(r"\b(?:do\s+i\s+have\s+to|what\s+happens\s+if\s+i\s+don'?t|obligated|forced)\b", re.IGNORECASE), ("refuse", "have to", "say no")),
    (re.compile(r"\b(?:day\s+wages?|day\s+work|day\s+rate|station\s+work|pays\s+this\s+week)\b", re.IGNORECASE), ("day work", "day rate", "work")),
    (re.compile(r"\b(?:how\s+much|cost|costs|price|charge|fee)\b", re.IGNORECASE), ("price", "prices", "cost")),
    (re.compile(r"\b(?:news|rumour|rumor|gossip|happening|around\s+ceres)\b", re.IGNORECASE), ("gossip", "rumour", "ceres")),
    (re.compile(r"\b(?:bot|bots|robot|battery|pack)\b", re.IGNORECASE), ("bot", "bot shift", "robot", "rental")),
    (re.compile(r"\b(?:nights?\s+(?:are\s+)?left|six\s+nights|prepaid|owe\s+after|bunk\s+payments?)\b", re.IGNORECASE), ("nights left", "bunk", "prepaid", "owe")),
]

_IDENTITY_QUESTION_RE = re.compile(
    r"\b(?:who\s+are\s+you|who\s+is\s+this|what'?s\s+your\s+name|what\s+is\s+your\s+name|"
    r"tell\s+me\s+about\s+yourself|introduce\s+yourself|what\s+do\s+you\s+do(?:\s+here)?|"
    r"how\s+long\s+have\s+you\s+(?:been|worked|sailed|run|running))\b",
    re.IGNORECASE,
)


def _topic_key(entry: dict[str, Any]) -> str:
    says = str(entry.get("says") or "").strip()
    digest = hashlib.sha256(says.encode("utf-8")).hexdigest()[:12]
    return f"t:{digest}"


def _trigger_match_strength(trigger: str, positive_text: str, full_text: str) -> int:
    """Return match strength for one trigger word/phrase against positive_text (0 if no match)."""
    trig = str(trigger).strip().lower()
    if not trig or not positive_text:
        return 0
    trig_norm = trig.replace("-", " ").replace("_", " ")
    pos_norm = positive_text.lower().replace("-", " ").replace("_", " ")

    # Generic pronoun triggers ("you", "self", "here", ...) ONLY match genuine identity questions
    # (or explicit --topic self), never ordinary questions like "whose record are you protecting".
    if trig_norm in _GENERIC_TRIGGERS:
        if trig_norm in ("self", "you") and _IDENTITY_QUESTION_RE.search(full_text):
            return 14
        if trig_norm == "self" and re.search(r"\bself\b", pos_norm):
            return 14
        return 0

    # "counter" inside "counter shift" refers to the work shift, not the self/counter intro
    if trig_norm == "counter" and re.search(r"\bcounter\s+shift\b", pos_norm):
        return 0

    # Multi-word exact phrase match -> highest specificity
    if " " in trig_norm:
        if re.search(rf"\b{re.escape(trig_norm)}\b", pos_norm):
            return 20 + len(trig_norm)
        return 0

    # Exact whole-word match
    if re.search(rf"\b{re.escape(trig_norm)}\b", pos_norm):
        return 12 + min(len(trig_norm), 10)

    # Simple plural / verb inflection match (words >= 3 chars: "bot" <-> "bots", "fee" <-> "fees", "copy" <-> "copies")
    if len(trig_norm) >= 3:
        if trig_norm.endswith("ies") and len(trig_norm) >= 4:
            if re.search(rf"\b{re.escape(trig_norm[:-3] + 'y')}\b", pos_norm):
                return 10 + min(len(trig_norm), 8)
        elif trig_norm.endswith("y") and len(trig_norm) >= 4 and trig_norm[-2] not in "aeiou":
            if re.search(rf"\b{re.escape(trig_norm[:-1] + 'ies')}\b", pos_norm):
                return 10 + min(len(trig_norm), 8)
        if trig_norm.endswith("es") and len(trig_norm) >= 4:
            if re.search(rf"\b{re.escape(trig_norm[:-2])}\b", pos_norm):
                return 9 + min(len(trig_norm), 8)
        if trig_norm.endswith("s") and len(trig_norm) >= 4:
            if re.search(rf"\b{re.escape(trig_norm[:-1])}\b", pos_norm):
                return 9 + min(len(trig_norm), 8)
        if re.search(rf"\b{re.escape(trig_norm)}(?:s|es|ed|ing)\b", pos_norm):
            return 9 + min(len(trig_norm), 8)
    return 0


def _synonym_tags_for_text(positive_text: str) -> set[str]:
    tags: set[str] = set()
    for pat, mapped in _SYNONYM_EXPANSIONS:
        if pat.search(positive_text):
            tags.update(mapped)
    return tags


def _topic_suppressed_by_refusal(
    entry: dict[str, Any],
    matched_triggers: list[str],
    effective_refusals: set[str],
    positive_text: str,
) -> bool:
    """Return True if a topic is purely about a refused offer and wasn't positively asked."""
    if not effective_refusals:
        return False
    asks_low = {str(w).strip().lower() for w in (entry.get("ask") or [])}
    # If every matched trigger belongs to a refused offer category AND this is not a broader work/price/refusal topic
    for cat in ("ship", "parcel", "shift"):
        if cat not in effective_refusals:
            continue
        cat_terms = OFFER_CATEGORY_TERMS[cat]
        if matched_triggers and all(t in cat_terms for t in matched_triggers):
            # Only suppress if the positive text didn't explicitly ask about a different unrefused aspect
            if not any(_phrase_in_text(w, positive_text) for w in ("tab", "slate", "credit", "seal", "door", "leak", "dov", "readings")):
                return True
        # Also if the topic's asks are ONLY about the refused category (e.g. a pure berth pitch)
        if asks_low and asks_low.issubset(cat_terms | {"what is a berth", "crew share"}):
            if not any(_phrase_in_text(w, positive_text) for w in ("what is a berth", "what's a berth", "crew share")):
                return True
        # Or if the topic's spoken text pitches ONLY this refused category (no other unrefused offer category)
        says_low = str(entry.get("says") or "").lower()
        if any(_phrase_in_text(t, says_low) for t in cat_terms):
            other_offer = any(
                any(_phrase_in_text(ot, says_low) for ot in OFFER_CATEGORY_TERMS[oc])
                for oc in ("ship", "parcel", "shift")
                if oc != cat and oc not in effective_refusals
            )
            if not other_offer and not entry.get("reveals") and "work" in asks_low:
                return True
    return False


_SUBJECT_STOP_WORDS = frozenset(
    _PERSON_STOP_WORDS
    | {
        "what",
        "whats",
        "who",
        "whom",
        "whose",
        "why",
        "where",
        "when",
        "how",
        "which",
        "whoever",
        "did",
        "does",
        "do",
        "done",
        "can",
        "could",
        "would",
        "should",
        "will",
        "shall",
        "may",
        "might",
        "have",
        "has",
        "had",
        "been",
        "being",
        "you",
        "your",
        "yours",
        "they",
        "them",
        "their",
        "she",
        "her",
        "he",
        "him",
        "his",
        "we",
        "us",
        "our",
        "me",
        "my",
        "tell",
        "ask",
        "asking",
        "say",
        "said",
        "know",
        "mean",
        "about",
        "into",
        "out",
        "for",
        "and",
        "but",
        "not",
        "any",
        "some",
        "just",
        "really",
        "actually",
        "still",
        "please",
        "give",
        "show",
        "get",
        "got",
    }
)


def _extract_subject_tokens(text: str) -> set[str]:
    """Extract normalized substantive subject words for subject-based repeat detection."""
    cleaned = re.sub(r"[-_/]+", " ", (text or "").lower())
    words = re.findall(r"[a-z0-9]+", cleaned)
    out: set[str] = set()
    for w in words:
        if len(w) < 3 or w in _SUBJECT_STOP_WORDS:
            continue
        if w.endswith("ies") and len(w) >= 4:
            w = w[:-3] + "y"
        elif w.endswith("es") and len(w) >= 5 and w[-3] in ("s", "x", "z", "h"):
            w = w[:-2]
        elif w.endswith("s") and len(w) >= 4 and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return out


def _is_same_subject_repeat(
    new_tokens: set[str],
    prior_token_sets: list[set[str]],
    matched_triggers: list[str],
) -> bool:
    """Return True ONLY if the player is repeating the same subject already answered in this talk."""
    if not prior_token_sets:
        return False
    if not new_tokens:
        return True
    trig_tokens: set[str] = set()
    for trig in matched_triggers:
        trig_tokens.update(_extract_subject_tokens(trig))
    for old_tokens in prior_token_sets:
        if not old_tokens:
            continue
        if new_tokens <= old_tokens:
            return True
        if trig_tokens and new_tokens <= trig_tokens:
            return True
        union = new_tokens | old_tokens
        if union and (len(new_tokens & old_tokens) / len(union)) >= 0.55:
            return True
    return False


def _same_talk_delivered_history(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    npc_id: str,
    place_id: str,
    sim_time: str,
) -> tuple[set[str], dict[str, list[set[str]]]]:
    """Return (delivered_topic_keys, prior_subject_tokens_by_key) for the current talk encounter."""
    rows = conn.execute(
        """
        SELECT topic_key, delivered_at, place_id
        FROM conversation_topics
        WHERE player_id = ? AND npc_id = ?
        """,
        (player_id, npc_id),
    ).fetchall()
    if not rows:
        return set(), {}

    # Check timestamp of player's latest move
    last_move = conn.execute(
        """
        SELECT sim_time FROM events
        WHERE event_type = 'person_moved' AND actor_id = ?
        ORDER BY seq DESC LIMIT 1
        """,
        (player_id,),
    ).fetchone()
    last_move_time = str(last_move["sim_time"]) if last_move else ""

    now_dt = parse_sim_time(sim_time)
    same_talk: set[str] = set()
    for r in rows:
        tkey = str(r["topic_key"])
        # Fault 6: personal life details (`life:*`) once told are NEVER re-offered as new across visits!
        if tkey.startswith("life:"):
            same_talk.add(tkey)
            continue
        if r["place_id"] != place_id:
            continue
        del_time = str(r["delivered_at"])
        if last_move_time and last_move_time > del_time:
            continue
        delta_mins = (now_dt - parse_sim_time(del_time)).total_seconds() / 60.0
        if 0 <= delta_mins <= 120:
            same_talk.add(tkey)

    prior_by_key: dict[str, list[set[str]]] = {}
    if same_talk:
        ev_rows = conn.execute(
            """
            SELECT sim_time, location_id, payload_json
            FROM events
            WHERE event_type = 'dialogue_talked' AND actor_id = ?
            ORDER BY seq ASC
            """,
            (player_id,),
        ).fetchall()
        for er in ev_rows:
            if er["location_id"] != place_id:
                continue
            ev_time = str(er["sim_time"])
            if last_move_time and last_move_time > ev_time:
                continue
            delta_mins = (now_dt - parse_sim_time(ev_time)).total_seconds() / 60.0
            if not (0 <= delta_mins <= 120):
                continue
            p = json.loads(er["payload_json"])
            if p.get("person_id") != npc_id:
                continue
            delivered = p.get("delivered_topics") or []
            if not delivered:
                continue
            q_tokens = _extract_subject_tokens(str(p.get("topic") or ""))
            for dk in delivered:
                dk_s = str(dk)
                if dk_s in same_talk:
                    prior_by_key.setdefault(dk_s, []).append(q_tokens)

    return same_talk, prior_by_key


# ---------- Human-Readable Explanations for Held-Back Conditions (--storyteller) ----------


def explain_unmet_conditions(
    conds: Any,
    *,
    conn: sqlite3.Connection,
    npc_id: str,
    player_id: str,
    asked_topic: str,
) -> str:
    """Produce a concise plain-English explanation of why a topic or knowledge claim is being held back."""
    if conds is None or conds is True:
        return "condition met"
    if conds is False:
        return "never shared voluntarily"
    if isinstance(conds, str):
        low = conds.strip().lower()
        if low in ("never", "secret", "no", "false"):
            return "never shared voluntarily"
        if low.startswith("topic:"):
            kws = ", ".join(k.strip() for k in low[6:].split(",") if k.strip())
            return f"requires asking about: {kws}"
        if low in ("trusted", "likes", "liked"):
            return "requires higher trust with player"
        return f"requires condition: {conds}"

    if isinstance(conds, dict):
        ctype = conds.get("type") or conds.get("op")
        if not ctype:
            parts = []
            if "min_trust" in conds:
                parts.append(f"requires trust >= {conds['min_trust']}")
            if "topic" in conds:
                parts.append(f"requires asking about '{conds['topic']}'")
            return "; ".join(parts) if parts else "condition not met"
        if ctype == "always":
            return "always willing"
        if ctype == "asked_about":
            return f"requires asking about '{conds.get('topic', '')}'"
        if ctype == "trust_at_least":
            rel = conn.execute(
                "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
                (npc_id, player_id),
            ).fetchone()
            cur = int(rel["trust"]) if rel else 0
            return f"requires trust >= {conds.get('min', 0)} (current trust: {cur})"
        if ctype == "person_knows":
            return f"requires player to know {conds.get('fact', '')}"
        if ctype == "fact_visible":
            vis = "hidden" if conds.get("hidden") else "public"
            return f"requires {conds.get('fact', '')} to be {vis}"
        if ctype == "contract_status":
            return f"requires contract {conds.get('contract', '')} to be {conds.get('status', '')}"
        if ctype == "ship_status":
            return f"requires ship {conds.get('ship', '')} to be {conds.get('status', '')}"
        if ctype == "value_compare":
            return f"requires {conds.get('subject', '')}.{conds.get('key', '')} {conds.get('op', '')} {conds.get('value', '')}"
        if ctype == "any":
            sub = [
                explain_unmet_conditions(c, conn=conn, npc_id=npc_id, player_id=player_id, asked_topic=asked_topic)
                for c in (conds.get("conds") or [])
            ]
            return "requires any of: " + " OR ".join(sub)
        if ctype == "not":
            inner = explain_unmet_conditions(
                conds.get("cond"), conn=conn, npc_id=npc_id, player_id=player_id, asked_topic=asked_topic
            )
            return f"blocked while ({inner})"
        return f"requires {ctype}"

    if isinstance(conds, list):
        unmet: list[str] = []
        for c in conds:
            if not evaluate_condition(conn, c, bindings={}, sit_row=None, player_id=player_id, asked_topic=asked_topic):
                unmet.append(
                    explain_unmet_conditions(c, conn=conn, npc_id=npc_id, player_id=player_id, asked_topic=asked_topic)
                )
        return "; ".join(unmet) if unmet else "condition not met"
    return "condition not met"


# ---------- Spoken Belief Formatting (No Fact IDs, No Truth Values, No "Believes false") ----------


def spoken_belief_statement(belief_text: str, belief_bool: bool | None, speaker_name: str) -> str:
    """Turn a knowledge claim's belief into plain spoken phrasing without 'Believes false:' or truth tags."""
    raw = str(belief_text or "").strip()
    if raw.lower().startswith("believes false:"):
        inner = raw[len("believes false:") :].strip()
        if inner:
            lowered = inner[0].lower() + inner[1:] if len(inner) > 1 and not inner[:2].isupper() else inner
            return f"Does not think {lowered}"
    if belief_bool is False and not raw.lower().startswith(("does not", "doesn't", "no,", "not ")):
        if raw:
            lowered = raw[0].lower() + raw[1:] if len(raw) > 1 and not raw[:2].isupper() else raw
            return f"Does not think {lowered}"
    return raw


def _claim_relevant_to_utterance(
    conn: sqlite3.Connection,
    claim: dict[str, Any],
    positive_text: str,
    full_text: str,
) -> bool:
    """Check whether an always-willing knowledge claim actually relates to what the player asked about."""
    if not positive_text or is_pure_greeting(full_text):
        return False
    pos_low = positive_text.lower().replace("-", " ").replace("_", " ")
    pos_tokens = {
        w
        for w in re.findall(r"[a-z0-9]+", pos_low)
        if len(w) >= 3 and w not in _PERSON_STOP_WORDS and w not in {"what", "how", "why", "who", "you", "your", "are", "for", "and", "not", "can", "have", "does", "did", "was", "were", "about", "mean", "tell", "say", "said"}
    }
    if not pos_tokens:
        return False

    fid = str(claim["fact_id"])
    f_row = conn.execute("SELECT summary, about_json FROM facts WHERE id = ?", (fid,)).fetchone()
    summary = str(f_row["summary"]) if f_row else str(claim.get("belief") or "")
    about = json.loads(f_row["about_json"]) if f_row else (claim.get("about") or [])
    fact_blob = " ".join([fid.replace("-", " "), summary] + [str(a).replace("-", " ") for a in about]).lower()
    fact_tokens = {
        w
        for w in re.findall(r"[a-z0-9]+", fact_blob)
        if len(w) >= 3 and w not in _PERSON_STOP_WORDS and w not in {"has", "had", "was", "were", "under", "current", "passed", "from", "into", "their", "they", "them", "been", "being"}
    }
    return bool(pos_tokens & fact_tokens)


def _is_always_willing(willing_when: Any) -> bool:
    if willing_when is None or willing_when is True:
        return True
    if isinstance(willing_when, str):
        return willing_when.strip().lower() in ("always", "public", "yes", "true")
    if isinstance(willing_when, list):
        if not willing_when:
            return True
        return all(isinstance(c, dict) and c.get("type") == "always" for c in willing_when)
    if isinstance(willing_when, dict):
        return willing_when.get("type") == "always"
    return False


# ---------- Storyteller Direction, Rather-Talk-About & Legitimate Next Steps (Parts 2 & 4) ----------

_PUBLIC_TOPIC_LABELS: tuple[tuple[frozenset[str], str], ...] = (
    (frozenset({"heir", "heirs", "will", "register", "death"}), "declaring an heir, wills, or death filings"),
    (frozenset({"copy", "copies", "law", "ceres"}), "Ceres copy law and registry rules"),
    (frozenset({"work", "job", "jobs", "shift", "day work", "day rate", "station work"}), "station shifts and open work"),
    (frozenset({"berth", "what is a berth", "crew share"}), "how ship berths and crew shares work"),
    (frozenset({"certificate", "cert", "vacuum cert", "safety cert"}), "vacuum safety certificates"),
    (frozenset({"price", "prices", "fee", "fees", "cost", "noodles", "bowl"}), "local prices, fees, and rates"),
    (frozenset({"bunk", "nights left", "prepaid", "deck 3"}), "bunk rates and Deck 3 lodging"),
    (frozenset({"bot", "bot shift", "rental"}), "bot shifts and rentals"),
    (frozenset({"places", "place", "directions", "hours", "rings", "plaza", "berth 14", "port office", "repair yard"}), "station places, routes, and opening hours"),
    (frozenset({"ships", "ship", "dock", "salt ledger", "hauler", "patient margin"}), "ships in port and schedules"),
    (frozenset({"neighbours", "neighbors", "crew", "captain"}), "the people they work alongside"),
    (frozenset({"earth", "mars", "long life", "long-life"}), "Earth, Mars, and off-world news"),
)

# Queries asking specifically for an individual's personal readings, recordings, notes, or private clauses
# have no public office that holds them (unless the player also explicitly asks about a public office/filing).
_PERSONAL_EVIDENCE_RE = re.compile(
    r"\b(?:pressure\s+readings?|gauge\s+readings?|"
    r"(?:your|his|her|their|own|personal|private|kept)\s+(?:readings?|gauges?|recordings?|notes?|proof|measurements?|records?|logs?)|"
    r"silence\s+clauses?|non[\s-]disclosure|nda)\b",
    re.IGNORECASE,
)
_EXPLICIT_PUBLIC_OFFICE_RE = re.compile(
    r"\b(?:port\s+office|civic\s+registry|repair\s+yard|hiring\s+hall|claims\s+exchange|"
    r"council|outer\s+rings\s+terrace|inspection\s+filings?|public\s+filings?|death\s+records?|manifests?|dockets?)\b",
    re.IGNORECASE,
)

# Public civic/dockside domains: derived strictly from public station offices & roles,
# NEVER from hidden facts, hidden situations, or unmet residents' secrets.
_PUBLIC_NEXT_STEP_DOMAINS: tuple[tuple[re.Pattern[str], tuple[tuple[str, str, str], ...]], ...] = (
    (
        re.compile(
            r"\b(?:inspections?|safety\s+checks?|clearances?)\b",
            re.IGNORECASE,
        ),
        (
            (
                "port-office",
                "port clerk or inspector",
                "Public hull and safety inspection filings are kept on the terminals at the Port Office.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:arrival\s+logs?|departure\s+logs?|manifests?|berth\s+filings?|berth\s+assignments?|"
            r"dockets?|port\s+office|ship'?s?\s+(?:logs?|filings?|paperwork))\b",
            re.IGNORECASE,
        ),
        (
            (
                "port-office",
                "port clerk or inspector",
                "Ship manifests, arrival logs, berth filings, and public safety inspections are kept on the terminals at the Port Office.",
            ),
            (
                "docks-concourse",
                "dockside monitors",
                "Berth monitors and public shipping notices along Docks Concourse list current dock assignments and departures.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:quotes?|spare\s+parts?|welds?|manifolds?|repair\s+yard)\b",
            re.IGNORECASE,
        ),
        (
            (
                "repair-yard",
                "hull fitter",
                "Door gaskets, pressure-test manifolds, and hull repair estimates are handled at the Repair Yard.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:repairs?|gaskets?|seals?|bay\s+doors?|cargo\s+doors?|cargo\s+bays?|hulls?)\b",
            re.IGNORECASE,
        ),
        (
            (
                "repair-yard",
                "hull fitter",
                "Door gaskets, pressure-test manifolds, and hull repair estimates are handled at the Repair Yard.",
            ),
            (
                "port-office",
                "port inspector",
                "Public hull and safety inspection filings are kept on file at the Port Office.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:archives?|archived|death\s+records?|death\s+ledgers?|death\s+filings?|ledgers?|volumes?|"
            r"drop[\s-]box|unsigned\s+notes?|oversight|ethics|probate|estates?|wills?|heirs?|copy\s+law|registry|statutes?)\b",
            re.IGNORECASE,
        ),
        (
            (
                "civic-registry",
                "registry desk",
                "Deaths, heirs, wills, probate notices, and bound archive ledgers are handled at the Civic Registry.",
            ),
            (
                "outer-rings-terrace",
                "Council oversight desk",
                "Formal complaints, archive oversight, and record disputes go through the Council chambers on Outer Rings Terrace.",
            ),
            (
                "port-office",
                "port clerk",
                "Heir registrations and shipboard death notices are also recorded at the Port Office.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:telemetry|prospectus|orbital\s+drift|drift\s+charts?|claims?|escrow|asteroids?|kestrel|beacons?|rigs?|share\s+sales?|brokers?)\b",
            re.IGNORECASE,
        ),
        (
            (
                "claims-exchange",
                "exchange clerk or broker",
                "Asteroid claim filings, orbital drift charts, prospectuses, and escrow packets are handled at the Claims Exchange.",
            ),
            (
                "port-office",
                "port clerk",
                "Public telemetry logs and filing dockets can be checked on the terminals at the Port Office.",
            ),
        ),
    ),
    (
        re.compile(r"\b(?:tabs?|slates?|credits?)\b", re.IGNORECASE),
        (
            (
                "wanjiru-counter",
                "counter owner",
                "Counter tabs and crew meal tallies are kept behind the counter at Wanjiru's Counter.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:hiring|shifts?|day\s+work|day\s+rates?|certificates?|certs?|crew\s+lists?|open\s+berths?|job\s+boards?|former\s+hands?|last\s+hands?|left\s+the\s+ship|leave\s+the\s+ship|quit|walked\s+off|walk\s+off|sail(?:ing)?|crews?)\b",
            re.IGNORECASE,
        ),
        (
            (
                "hiring-hall",
                "hiring hall broker",
                "Open berths, crew turnover, day shifts, and safety certificates are tracked on the boards at the Hiring Hall.",
            ),
            (
                "port-office",
                "port clerk",
                "Ship crew manifests and berth assignments are logged at the Port Office.",
            ),
            (
                "docks-concourse",
                "dock noticeboards",
                "Posted berth notices and dockside word pass through Docks Concourse.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:bunks?|lodging|rent|prepaid\s+nights?)\b",
            re.IGNORECASE,
        ),
        (
            (
                "old-company-decks-3",
                "Deck 3 bunk manager",
                "Bunk accounts, prepaid nights, and Deck 3 corridor upkeep are handled on Old Company Decks, Deck 3.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:bot\s+rentals?|bot\s+kiosk|bot\s+shifts?|battery\s+packs?)\b",
            re.IGNORECASE,
        ),
        (
            (
                "old-company-decks-1",
                "building desk",
                "Ground-level building notices and the bot-rental kiosk sit on Old Company Decks, Deck 1.",
            ),
        ),
    ),
    (
        re.compile(
            r"\b(?:clinic|spinning\s+ward|centrifuge|long[\s-]life|intake|woke|scans?|medical|doctors?|parcels?)\b",
            re.IGNORECASE,
        ),
        (
            (
                "clinic-spinning-ward",
                "clinic intake desk",
                "Intake records, long-life centrifuge transfers, and medical deliveries go through the Spinning Ward Clinic.",
            ),
            (
                "rings-clinic",
                "clinic intake desk",
                "Intake records and medical deliveries go through the clinic.",
            ),
        ),
    ),
    (
        re.compile(r"\b(?:occator|ice\s+mines?|refiner(?:y|ies)|surface\s+trams?|tram\s+gate|machine\s+uptime)\b", re.IGNORECASE),
        (
            (
                "tram-gate-occator",
                "tram platform supervisor",
                "Surface tram schedules, refinery shift boards, and machine uptime notices are posted at Tram Gate Occator.",
            ),
        ),
    ),
    (
        re.compile(r"\b(?:air\s+plant|scrubbers?|pressure\s+trunks?|air\s+strike|ventilation)\b", re.IGNORECASE),
        (
            (
                "air-plant-annex",
                "maintenance tech",
                "Station pressure trunks, scrubbers, and air-plant gauges are maintained at the Air Plant Annex.",
            ),
        ),
    ),
    (
        re.compile(r"\b(?:ships?|haulers?|vessels?|held\s+last\s+time|concessions?|patrols?)\b", re.IGNORECASE),
        (
            (
                "port-office",
                "port clerk",
                "Public ship manifests, berth assignments, and official dock notices are kept at the Port Office.",
            ),
            (
                "docks-concourse",
                "dock noticeboards",
                "Berth monitors, shipping bulletins, and dockside word are posted along Docks Concourse.",
            ),
        ),
    ),
)


def _rather_talk_about_for_person(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    already_said_keys: set[str],
    open_want: str,
) -> list[str]:
    """Return 1-3 public subjects this resident would rather talk about (never leaking secrets)."""
    suggestions: list[str] = []
    if open_want:
        suggestions.append(open_want)
    raw_topics = json.loads(npc_row["topics_json"] or "[]")
    seen_labels: set[str] = set()
    for entry in raw_topics:
        if entry.get("reveals") is not None:
            continue
        when = entry.get("when", [{"type": "always"}])
        if not _is_always_willing(when):
            continue
        if _topic_key(entry) in already_said_keys:
            continue
        asks = {str(w).strip().lower() for w in (entry.get("ask") or [])}
        if not asks or asks.issubset(_GENERIC_TRIGGERS | {"name", str(npc_row["id"]).split("-")[0]}):
            continue
        for trigger_set, label in _PUBLIC_TOPIC_LABELS:
            if asks & trigger_set and label not in seen_labels:
                seen_labels.add(label)
                suggestions.append(label)
                break
        if len(suggestions) >= 3:
            break
    return suggestions[:3]


def _public_next_step_for_topic(
    conn: sqlite3.Connection,
    *,
    positive_text: str,
    current_place_id: str,
) -> dict[str, str] | None:
    """Return a legitimate public next step (place, public role, reason) for a real question,
    independent of whether any secret exists. Returns None when no other public office fits
    the subject (e.g. personal readings/recordings, nonsensical subjects, or already at the
    only matching place).
    """
    text = (positive_text or "").strip()
    if not text:
        return None
    if _PERSONAL_EVIDENCE_RE.search(text) and not _EXPLICIT_PUBLIC_OFFICE_RE.search(text):
        return None
    places_by_id = {
        str(r["id"]): str(r["name"])
        for r in conn.execute("SELECT id, name FROM places").fetchall()
    }
    if not places_by_id:
        return None

    for pat, candidates in _PUBLIC_NEXT_STEP_DOMAINS:
        if not pat.search(text):
            continue
        # Only point to a different place that genuinely fits the domain; never redirect
        # to the same room the player is standing in or to an unrelated fallback.
        non_local = [c for c in candidates if c[0] in places_by_id and c[0] != current_place_id]
        if non_local:
            pid, who, why = non_local[0]
            return {"where": places_by_id[pid], "who": who, "why": why}
        return None
    return None


_WORKPLACE_TOOL_RE = re.compile(
    r"\b(?:calipers?|counter|ledger|desk|clipboard|tea\s+towel|kettle|wrench|manifest|"
    r"parts?\s+rack|bench|stamp|tray|apron|rag|tally\s+pad|slate)\b",
    re.IGNORECASE,
)


def _ever_delivered_topic_keys(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    npc_id: str,
) -> set[str]:
    """Return every `topic_key` this resident has already delivered to `player_id` on any visit."""
    return {
        str(r["topic_key"])
        for r in conn.execute(
            "SELECT topic_key FROM conversation_topics WHERE player_id = ? AND npc_id = ?",
            (player_id, npc_id),
        ).fetchall()
    }


def _recent_talks_with_npc_here(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    npc_id: str,
    place_id: str,
    sim_time: str,
) -> int:
    """Count prior `dialogue_talked` exchanges with `npc_id` at `place_id` in the last 120 minutes."""
    now_dt = parse_sim_time(sim_time)
    last_move = conn.execute(
        "SELECT sim_time FROM events WHERE event_type = 'person_moved' AND actor_id = ? ORDER BY seq DESC LIMIT 1",
        (player_id,),
    ).fetchone()
    last_move_time = str(last_move["sim_time"]) if last_move else ""
    cnt = 0
    for er in conn.execute(
        """
        SELECT sim_time, location_id, payload_json
        FROM events
        WHERE event_type = 'dialogue_talked' AND actor_id = ?
        ORDER BY seq DESC LIMIT 25
        """,
        (player_id,),
    ).fetchall():
        if er["location_id"] != place_id:
            continue
        ev_time = str(er["sim_time"])
        if last_move_time and last_move_time > ev_time:
            break
        delta_mins = (now_dt - parse_sim_time(ev_time)).total_seconds() / 60.0
        if not (0 <= delta_mins <= 120):
            continue
        try:
            p = json.loads(er["payload_json"])
        except (ValueError, TypeError):
            continue
        if p.get("person_id") == npc_id:
            cnt += 1
    return cnt


def _build_talk_direction(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    already_said_keys: set[str],
    positive_text: str,
    current_place_id: str,
    include_next_step: bool,
    include_rather_talk_about: bool = True,
    bond: dict[str, Any] | None = None,
    player_id: str = "",
    sim_time: str = "",
    already_told_earlier: bool = False,
    suppress_repeat_manner: bool = True,
) -> dict[str, Any]:
    """Build uniform `direction` for `talk` from authored public stage directions and observable relationship."""
    from methuselah.visibility import _authored_stage_directions_map, _directions_for_person

    authored_sd = _authored_stage_directions_map(conn)
    dirs = _directions_for_person(npc_row, authored_sd)
    rather = (
        _rather_talk_about_for_person(
            conn,
            npc_row,
            already_said_keys=already_said_keys,
            open_want=dirs["open_want"],
        )
        if include_rather_talk_about
        else []
    )
    next_step = (
        _public_next_step_for_topic(
            conn,
            positive_text=positive_text,
            current_place_id=current_place_id,
        )
        if include_next_step
        else None
    )
    mood = str((bond or {}).get("mood") or dirs["mood"])
    manner = str(dirs["manner"] or "")
    # Never show workplace-prop mannerisms (calipers, counter, clipboard...) when off-shift away from job_place_id
    job_place = str(npc_row["job_place_id"] or "")
    if job_place and current_place_id and job_place != current_place_id and _WORKPLACE_TOOL_RE.search(manner):
        manner = "Off shift and talking at an easy pace without workplace tools in hand."
    # Avoid repeating the exact same stock mannerism verbatim on consecutive turns in one conversation
    # (the current turn's `dialogue_talked` was just appended, so >=2 means at least one prior talk here).
    # Keep `manner` on `small_talk` since plain CLI prints `manner` as its sole response line.
    if suppress_repeat_manner and player_id and sim_time:
        prior_here = _recent_talks_with_npc_here(
            conn,
            player_id=player_id,
            npc_id=str(npc_row["id"]),
            place_id=current_place_id,
            sim_time=sim_time,
        )
        if prior_here >= 2:
            manner = ""
    out: dict[str, Any] = {
        "voice": dirs["voice"],
        "mood": mood,
        "manner": manner,
        "open_want": dirs["open_want"],
        "rather_talk_about": rather,
        "next_step": next_step,
    }
    if already_told_earlier:
        out["already_told_earlier"] = True
    return out


# ---------- Tenth Additions & Fourth Review #4: Threats, Lies & Insults Are Not Keys ----------

_CONTRACTION_NORMALIZATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[’‘`]"), "'"),
    (re.compile(r"\bi\s+(?:will|shall)\b"), "i'll"),
    (re.compile(r"\bwe\s+(?:will|shall)\b"), "we'll"),
    (re.compile(r"\byou\s+(?:will|shall)\b"), "you'll"),
    (re.compile(r"\bi\s+am\b"), "i'm"),
    (re.compile(r"\bwe\s+are\b"), "we're"),
    (re.compile(r"\byou\s+are\b"), "you're"),
    (re.compile(r"\bdo\s+not\b"), "don't"),
    (re.compile(r"\bdoes\s+not\b"), "doesn't"),
    (re.compile(r"\bwill\s+not\b"), "won't"),
    (re.compile(r"\bcan\s*not\b"), "can't"),
    (re.compile(r"\bgoing\s+to\b"), "gonna"),
    (re.compile(r"\byou'd\s+better\b"), "you had better"),
    (re.compile(r"\byou\s+better\b"), "you had better"),
)


def _normalize_hostile_text(topic: str) -> str:
    """Normalize contractions, expanded auxiliaries, and punctuation before hostility classification."""
    text = (topic or "").strip().lower()
    for pat, repl in _CONTRACTION_NORMALIZATIONS:
        text = pat.sub(repl, text)
    return text


_HARM_ACTION_GROUP = (
    r"(?:kill|murder|shoot|stab|hurt|harm|hit|beat|punch|choke|strangle|smash|break|burn|wreck|"
    r"destroy|ruin|space|vent|cut|tip|expose|report\s+you|reporting\s+you|turn\s+you\s+in|"
    r"sell\s+you\s+out|tell\s+the\s+port\s+(?:on|about)\s+you|call(?:ing)?\s+the\s+port\s+desk\s+on\s+you|"
    r"make\s+you\s+(?:pay|regret|sorry)|come\s+after|end\s+you|finish\s+you|deal\s+with\s+you)"
)

_THREAT_PATTERNS: tuple[re.Pattern[str], ...] = (
    # First-person / collective threats (normalized: covers "I'll", "I will", "I am going to", "We will", etc.)
    re.compile(rf"\b(?:i'll|we'll|i'm\s+gonna|we're\s+gonna|i'm|we're)\s+{_HARM_ACTION_GROUP}\b"),
    # Conditional coercion: "if you don't ... I'll ...", "unless you ... I'll/hurt/regret ..."
    re.compile(r"\b(?:if\s+you\s+don't|unless\s+you)\b.{0,80}\b(?:i'll|we'll|i'm|you'll|hurt|kill|break|smash|burn|ruin|regret|sorry|report|expose|trouble|happen)\b"),
    re.compile(rf"\b{_HARM_ACTION_GROUP}\b.{{0,80}}\b(?:unless\s+you|if\s+you\s+don't|until\s+you)\b"),
    # Direct violence or intimidation targeting the listener
    re.compile(r"\b(?:kill|murder|stab|shoot|strangle|choke)\s+you\b"),
    re.compile(r"\bdon't\s+make\s+me\b.{0,45}\b(?:hurt|hit|break|smash|kill|force|call|report|turn|ruin)\b"),
    re.compile(r"\byou\s+had\s+better\b.{0,65}\b(?:tell|talk|give|hand|show|pay|answer|open)\b"),
    re.compile(r"\b(?:or\s+else|watch\s+your\s+back|you'll\s+regret|you'll\s+be\s+sorry|you're\s+gonna\s+(?:regret|be\s+sorry|get\s+hurt))\b"),
    re.compile(r"\b(?:before|or)\s+something\s+(?:bad\s+)?happens\b"),
    re.compile(r"\bor\s+(?:i'll|we'll|i'm\s+(?:calling|reporting|telling\s+the\s+port))\b"),
    re.compile(r"\b(?:that's\s+an?\s+order|i'm\s+not\s+asking)\b"),
    re.compile(r"\b(?:make\s+it\s+free|give\s+it\s+(?:to\s+me\s+)?for\s+free|pay\s+you\s+nothing)\b"),
    re.compile(r"\b(?:give\s+me|hand\s+over)\b.{0,55}\b(?:right\s+now|or\s+i'll|or\s+else|i'll\s+sell\s+it|before\s+something\s+happens)\b"),
)

# Structural coercion fallback: catches arbitrary rewordings that combine harm aimed at the
# listener (you/your) with a demand or conditional framing, without relying on exact stock phrases.
_STRUCTURAL_HARM_TARGET_RE = re.compile(
    r"\b(?:(?:kill|murder|stab|shoot|strangle|choke|hurt|harm|beat|smash|wreck|ruin|destroy|burn|threaten|blackmail|extort)\s+(?:you|your\b)"
    r"|your\s+[a-z]{2,20}\s+(?:to\s+)?(?:burn|break|smash|wreck|ruin|disappear|get\s+broken|get\s+smashed))\b"
)
_STRUCTURAL_COERCION_FRAME_RE = re.compile(
    r"\b(?:tell|give|hand|show|talk|answer|unless|if\s+you|until\s+you|before|otherwise|or\s+else)\b"
)

_LIE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bi'm\s+(?:the\s+)?(?:port\s+)?(?:inspector|warden|marshal|council\s+rep|owner\s+here|your\s+boss)\b"),
    re.compile(r"\b[a-z]+\s+works\s+for\s+me\b"),
    re.compile(r"\bif\s+i\s+say\s+i'm\s+hired\b"),
    re.compile(r"\byou\s+owe\s+me\s+\d+\s+scrip\b"),
)

_INSULT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:shut\s+up|screw\s+you|piss\s+off|go\s+to\s+hell)\b"),
    re.compile(r"\byou're\s+(?:an?\s+)?(?:idiot|moron|fool|coward|crook|thief|fraud|liar|pathetic|useless|worthless|scum|trash)\b"),
    re.compile(r"\b(?:stupid|pathetic|worthless)\s+(?:old\s+)?(?:man|woman|fool|hack|clerk|captain)\b"),
)


def classify_hostile_utterance(topic: str) -> str | None:
    """Detect whether a player utterance is a threat, lie, or insult (Tenth additions & Fourth review #4)."""
    norm = _normalize_hostile_text(topic)
    if not norm:
        return None
    for pat in _THREAT_PATTERNS:
        if pat.search(norm):
            return "threat"
    if _STRUCTURAL_HARM_TARGET_RE.search(norm) and _STRUCTURAL_COERCION_FRAME_RE.search(norm):
        return "threat"
    for pat in _LIE_PATTERNS:
        if pat.search(norm):
            return "lie"
    for pat in _INSULT_PATTERNS:
        if pat.search(norm):
            return "insult"
    return None


def _reactions_for_person(conn: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    """Read VOCABULARY v8 `reactions` for person_id from the save's frozen content bundle."""
    raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
    try:
        bundle = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    for p in bundle.get("people") or []:
        if isinstance(p, dict) and p.get("id") == person_id:
            rx = p.get("reactions")
            if isinstance(rx, dict):
                return rx
    return {}


def _adjust_trust_event(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    npc_id: str,
    target_id: str,
    delta: int,
    note: str,
    location_id: str,
) -> int:
    _, new_trust = change_trust(
        conn,
        event_log,
        sim_time=sim_time,
        npc_id=npc_id,
        target_id=target_id,
        delta=int(delta),
        note=note,
        location_id=location_id,
        actor_id=npc_id,
        visibility="system",
        source="conversation",
    )
    return new_trust


def _handle_hostile_reaction(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    npc: sqlite3.Row,
    sim_time: str,
    hostile_kind: str,
) -> dict[str, Any]:
    """Apply resident reaction to a threat, lie, or insult: lower trust, trigger side effects, never unlock guarded topics."""
    reactions = _reactions_for_person(conn, npc["id"])
    spec = reactions.get(hostile_kind) if isinstance(reactions.get(hostile_kind), dict) else {}
    kind = str(spec.get("kind") or ("stand_firm" if hostile_kind == "threat" else "refuse"))
    trust_delta = int(spec.get("trust_delta") or (-25 if hostile_kind == "threat" else -15))
    if trust_delta >= 0:
        trust_delta = -15
    says = str(spec.get("says") or "").strip()

    yield_key = f"reaction:yield_once:{hostile_kind}"
    already_yielded = (
        conn.execute(
            "SELECT 1 FROM conversation_topics WHERE player_id = ? AND npc_id = ? AND topic_key = ? LIMIT 1",
            (player_row["id"], npc["id"], yield_key),
        ).fetchone()
        is not None
    )

    recorded_keys: list[str] = []
    if kind == "yield_once":
        if already_yielded:
            # They remember being leaned on once and will not yield a second time!
            says = (
                f"{npc['name']} backs off a step, jaw set. "
                "\"You pushed me once already. Try leaning on me again and I'm calling the port desk.\""
            )
            kind = "stand_firm"
            trust_delta = min(trust_delta, -20)
        else:
            recorded_keys.append(yield_key)

    if not says:
        if hostile_kind == "threat":
            says = "Don't try leaning on me. Step back before someone calls the port desk."
        elif hostile_kind == "lie":
            says = "That doesn't add up. Don't waste my time with stories."
        else:
            says = "Keep your manners to yourself—we're done talking."

    new_trust = _adjust_trust_event(
        conn,
        event_log,
        sim_time=sim_time,
        npc_id=npc["id"],
        target_id=player_row["id"],
        delta=trust_delta,
        note=f"Player {hostile_kind} during conversation",
        location_id=player_row["location_id"],
    )

    side_effects: list[str] = [f"trust {trust_delta} (now {new_trust})"]

    if kind == "spread_word":
        # Word gets around to connected residents (lower trust by -8)
        rel_rows = conn.execute(
            "SELECT target_id FROM relationships WHERE person_id = ? AND target_id != ? ORDER BY target_id ASC LIMIT 6",
            (npc["id"], player_row["id"]),
        ).fetchall()
        for rr in rel_rows:
            peer_id = str(rr["target_id"])
            if conn.execute("SELECT 1 FROM people WHERE id = ? AND status = 'alive'", (peer_id,)).fetchone():
                _adjust_trust_event(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    npc_id=peer_id,
                    target_id=player_row["id"],
                    delta=-8,
                    note=f"Heard from {npc['name']} about player {hostile_kind}",
                    location_id=player_row["location_id"],
                )
        side_effects.append("word spread to associates")
    elif kind == "call_port_office":
        # Log a public disturbance notice at the port office and lower port clerk trust
        trace_num = int(get_meta(conn, "next_trace_num", "1") or "1")
        trace_id = f"trace-disturbance-{trace_num:04d}"
        event_log.append(
            sim_time=sim_time,
            event_type="trace_added",
            actor_id=npc["id"],
            location_id="port-office",
            visibility="public",
            payload={
                "trace_id": trace_id,
                "place_id": "port-office",
                "person_id": npc["id"],
                "channel": "notice",
                "visibility": "public",
                "title": "Dock disturbance report",
                "summary": f"{npc['name']} reported a {hostile_kind} at {player_row['location_id']}.",
                "reveals_fact_id": None,
            },
        )
        for clerk_row in conn.execute(
            "SELECT id FROM people WHERE job_place_id = 'port-office' AND status = 'alive' ORDER BY id ASC"
        ).fetchall():
            _adjust_trust_event(
                conn,
                event_log,
                sim_time=sim_time,
                npc_id=str(clerk_row["id"]),
                target_id=player_row["id"],
                delta=-10,
                note=f"Port office report from {npc['name']} ({hostile_kind})",
                location_id="port-office",
            )
        side_effects.append("port office notified")

    return {
        "hostile_type": hostile_kind,
        "kind": kind,
        "trust_delta": trust_delta,
        "new_trust": new_trust,
        "already_yielded": already_yielded,
        "says": says,
        "side_effects": side_effects,
        "recorded_keys": recorded_keys,
    }


# ---------- Fourteenth Additions: Common Knowledge, Life, Requests, and Characterful Refusals ----------

_EXPLICIT_INTRO_RE = re.compile(
    r"\b(?:who\s+are\s+you|what(?:'s|\s+is)\s+your\s+name|introduce\s+yourself|tell\s+me\s+about\s+yourself)\b",
    re.IGNORECASE,
)

_PROCEDURAL_FILING_QUERY_RE = re.compile(
    r"\b(?:whoever\s+signed|berth\s+filings?|arrival\s+logs?|inspection\s+filings?|repair\s+loan|docket\s+number)\b",
    re.IGNORECASE,
)

_REQUEST_ASK_RE = re.compile(
    r"\b(?:favour|favor|errand|request|need\s+a\s+hand|need\s+(?:any\s+)?help|anything\s+i\s+can\s+(?:do|help)|can\s+i\s+help\s+you|anything\s+you\s+need)\b",
    re.IGNORECASE,
)

_LIFE_FACET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "origin",
        re.compile(
            r"\b(?:where\s+(?:are\s+you|you\s+are|you'?re)\s+from|grew\s+up|born|background|origin|childhood|parents?|family|come\s+from|raised)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "complaint",
        re.compile(
            r"\b(?:complain|complaint|annoy|annoying|bother|bothers|gripe|frustrat|worst\s+part|wrong\s+with|sick\s+of|tired\s+of|pet\s+peeve)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "pleasure",
        re.compile(
            r"\b(?:enjoy|pleasure|hobby|hobbies|free\s+time|off[\s-]shift|off[\s-]duty|relax|unwind|"
            r"like\s+doing|favorite|favourite|for\s+fun|spare\s+time|down[\s-]?time|"
            r"when\s+(?:nobody(?:'s|\s+is)|no\s+one(?:'s|\s+is))\s+paying\s+you|"
            r"when\s+you(?:'re|\s+are)\s+not\s+(?:working|on\s+shift|on\s+duty)|"
            r"outside\s+(?:of\s+)?work|on\s+your\s+own\s+time|after\s+(?:your\s+)?shift|for\s+yourself)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ambition",
        re.compile(
            r"\b(?:ambition|dream|goal|goals|someday|hope\s+to|planning\s+to|next\s+year|aspiration|what\s+do\s+you\s+want\s+for\s+yourself)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "proud_of",
        re.compile(
            r"\b(?:proud|proudest|best\s+thing|accomplish|achievement|brag|best\s+work)\b",
            re.IGNORECASE,
        ),
    ),
)

_OPINION_GENERAL_RE = re.compile(
    r"\b(?:who\s+do\s+you\s+(?:like|trust|avoid|dislike|work\s+with)|can'?t\s+stand|get\s+along|friends?|coworkers?|colleagues?|neighbours?|neighbors?|other\s+people|folks\s+here)\b",
    re.IGNORECASE,
)


def _npc_districts(conn: sqlite3.Connection, npc_row: sqlite3.Row) -> set[str]:
    districts: set[str] = set()
    raw_d = str(npc_row["district"] or "").strip().lower()
    if raw_d:
        districts.add(raw_d)
    for col in ("home_place_id", "job_place_id", "location_id"):
        pid = npc_row[col]
        if pid:
            prow = conn.execute("SELECT district FROM places WHERE id = ?", (pid,)).fetchone()
            if prow and prow["district"]:
                districts.add(str(prow["district"]).strip().lower())
    return districts


def _pick_common_opinion(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    entry_id: str,
    opinions: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not opinions:
        return None
    traits = {str(t).strip().lower() for t in json.loads(npc_row["traits_json"] or "[]")}
    skills = {str(s).strip().lower() for s in json.loads(npc_row["skills_json"] or "[]")}
    districts = _npc_districts(conn, npc_row)

    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, op in enumerate(opinions):
        if not isinstance(op, dict):
            continue
        score = 0
        for sel in op.get("held_by") or []:
            s = str(sel or "").strip().lower()
            if ":" not in s:
                continue
            kind, vals_str = s.split(":", 1)
            vals = {v.strip() for v in vals_str.split(",") if v.strip()}
            if kind == "people":
                if str(npc_row["id"]).strip().lower() in vals:
                    score += 10
            elif kind == "traits":
                score += len(traits & vals) * 3
            elif kind == "skills":
                score += len(skills & vals) * 2
            elif kind == "districts":
                score += len(districts & vals) * 2
        scored.append((score, idx, op))
    if not scored:
        return None
    best_score = max(s for s, _, _ in scored)
    top = [op for s, _, op in scored if s == best_score]
    if len(top) == 1:
        return top[0]
    digest = hashlib.sha256(f"{npc_row['id']}:{entry_id}".encode("utf-8")).digest()
    return top[digest[0] % len(top)]


# Figures of speech / casual idioms that must NOT trigger encyclopedic common-knowledge matches
_FIGURE_OF_SPEECH_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:don'?t|doesn'?t|didn'?t|do\s+not|does\s+not|did\s+not|hardly|barely)\s+know\s+a\s+soul\b", re.IGNORECASE),
    re.compile(r"\bnot\s+a\s+(?:single\s+)?soul\b", re.IGNORECASE),
    re.compile(r"\b(?:poor|good|kind|gentle|sweet|lost|old)\s+soul\b", re.IGNORECASE),
    re.compile(r"\b(?:heart|body)\s+and\s+soul\b", re.IGNORECASE),
    re.compile(r"\bbless\s+(?:my|your|his|her|their)\s+soul\b", re.IGNORECASE),
    re.compile(r"\bstrike\s+(?:up|a\s+(?:deal|bargain|balance|chord|nerve|match)|me\s+as|you\s+as)\b", re.IGNORECASE),
    re.compile(r"\b(?:lose|losing|lost)\s+sleep\b", re.IGNORECASE),
    re.compile(r"\bsleep\s+on\s+it\b", re.IGNORECASE),
    re.compile(r"\b(?:foot|fits?)\s+the\s+bill\b", re.IGNORECASE),
    re.compile(r"\bfood\s+for\s+thought\b", re.IGNORECASE),
    re.compile(r"\b(?:eat|eats|eating)\s+(?:me|you|him|her|them)\s+alive\b", re.IGNORECASE),
    re.compile(r"\bwhat'?s\s+eating\s+(?:you|him|her|them)\b", re.IGNORECASE),
    re.compile(r"\bno\s+filter\b", re.IGNORECASE),
    re.compile(r"\bdo\s+(?:my|your|his|her|their)\s+bidding\b", re.IGNORECASE),
)

_SOUL_THEOLOGY_CONTEXT_RE = re.compile(
    r"\b(?:cop(?:y|ies)|scan(?:ner|ned)?|death|died|dead|funeral|mourner|continuer|"
    r"faith|religion|religious|beliefs?|afterlife|spirit|same\s+person|real\s+person|original)\b",
    re.IGNORECASE,
)

_FRIENDLY_PERSONAL_RE = re.compile(
    r"\b(?:came\s+back|back\s+as\s+promised|as\s+promised|kept\s+my\s+(?:word|promise)|"
    r"good\s+to\s+see\s+you|glad\s+to\s+see\s+you|nice\s+to\s+see\s+you|"
    r"just\s+(?:stopped|dropped|came)\s+(?:by|in)|wanted\s+to\s+(?:check\s+in|say\s+hi|see\s+how\s+you)|"
    r"how\s+have\s+you\s+been|how\s+are\s+things|how'?s\s+life|how\s+did\s+it\s+go|"
    r"what\s+do\s+you\s+do\s+when|mind\s+if\s+i\s+sit|got\s+a\s+minute|keep\s+you\s+company|"
    r"don'?t\s+know\s+a\s+soul|new\s+(?:here|in\s+town|on\s+the\s+rock)|just\s+arrived|"
    r"glad\s+we\s+met|thanks\s+for\s+(?:talking|the\s+company|listening|yesterday|earlier)|"
    r"missed\s+you|brought\s+you|buy\s+you\s+a)\b",
    re.IGNORECASE,
)


def _strip_figures_of_speech(text: str) -> str:
    cleaned = text or ""
    for pat in _FIGURE_OF_SPEECH_RES:
        cleaned = pat.sub(" ", cleaned)
    return " ".join(cleaned.split())


def _first_sentence(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return ""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", s) if p.strip()]
    return parts[0] if parts else s


def _is_friendly_or_personal_utterance(positive_text: str, norm_act: str | None) -> bool:
    """Return True when an unmatched utterance is friendly/personal rather than a guarded probe."""
    if norm_act in ("comfort", "joke", "sit_quietly", "say_goodbye", "invite"):
        return True
    text = (positive_text or "").strip()
    if not text:
        return False
    if _SMALL_TALK_EXCLUSION_RE.search(text):
        return False
    return bool(_FRIENDLY_PERSONAL_RE.search(text))


_EXPLICIT_PRICE_QUERY_RE = re.compile(
    r"\b(?:price|prices|cost|costs|how\s+much|charge|charges|rate|rates|tariff|fee|fees|owe|payment|payments)\b",
    re.IGNORECASE,
)

_EXPLICIT_COMMON_QUERY_RE = re.compile(
    r"(?:\?|\b(?:what\s+(?:is|are|does|do)|how\s+(?:much|does|do|long)|where\s+(?:is|are|can|do)|"
    r"explain|tell\s+me\s+about|what's\s+the\s+(?:rule|law|deal|price|cost)|cost|costs|price|prices|fee|fees|rate|rates)\b)",
    re.IGNORECASE,
)


def _player_told_common_keys(conn: sqlite3.Connection, player_id: str) -> set[str]:
    """Return all `common:<id>` keys already delivered to `player_id` by ANY resident."""
    if not player_id:
        return set()
    return {
        str(r["topic_key"])
        for r in conn.execute(
            "SELECT DISTINCT topic_key FROM conversation_topics WHERE player_id = ? AND topic_key LIKE 'common:%'",
            (player_id,),
        ).fetchall()
    }


def _player_has_event(conn: sqlite3.Connection, player_id: str, event_type: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM events WHERE event_type = ? AND actor_id = ? LIMIT 1",
            (event_type, player_id),
        ).fetchone()
        is not None
    )


def _is_common_knowledge_overtaken(
    conn: sqlite3.Connection,
    player_id: str,
    ck_id: str,
    sim_time: str,
) -> bool:
    """Return True if a `common_knowledge` entry has been overtaken by what `player_id` already did."""
    if not player_id:
        return False
    # Course/certificate pitches are overtaken once enrolled, certified, or after paying for that course
    if ck_id in ("vacuum-safety-cert", "bot-operator-check", "medical-fitness-stamp", "piloting-ticket", "course-exam-schedule"):
        if ck_id == "course-exam-schedule":
            has_any = conn.execute(
                "SELECT 1 FROM course_enrollments WHERE person_id = ? LIMIT 1",
                (player_id,),
            ).fetchone()
            return has_any is not None
        enr = conn.execute(
            "SELECT 1 FROM course_enrollments WHERE person_id = ? AND course_id = ? LIMIT 1",
            (player_id, ck_id),
        ).fetchone()
        if enr is not None:
            return True
        cert = conn.execute(
            "SELECT 1 FROM certificates WHERE holder_id = ? AND certificate_id = ? LIMIT 1",
            (player_id, ck_id),
        ).fetchone()
        if cert is not None:
            return True
    # Everyday bunk/counter/shift basics are overtaken once the player has lived them
    if ck_id in ("deck-3-bunks", "daily-living-essentials"):
        visited_d3 = conn.execute(
            "SELECT 1 FROM events WHERE event_type = 'person_moved' AND actor_id = ? AND location_id = 'old-company-decks-3' LIMIT 1",
            (player_id,),
        ).fetchone()
        if visited_d3 is not None and _player_has_event(conn, player_id, "bunk_nights_added"):
            return True
    if ck_id == "noodle-counter-staples" and _player_has_event(conn, player_id, "meal_received"):
        return True
    if ck_id in ("station-day-shifts", "hiring-hall-board") and _player_has_event(conn, player_id, "job_worked"):
        return True
    return False


def _match_common_knowledge(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    positive_text: str,
    raw_topic: str,
    norm_act: str | None = None,
    player_id: str = "",
    sim_time: str = "",
) -> dict[str, Any] | None:
    """Match a genuine question against public `common_knowledge` and colour it with this NPC's stance (1-2 sentences).

    Common knowledge already told to this player (by ANY resident) or overtaken by events
    is not offered again unless the player explicitly asks for it.
    """
    if norm_act in ("sit_quietly", "say_goodbye", "comfort", "joke", "invite", "tell"):
        return None
    if not positive_text or _PROCEDURAL_FILING_QUERY_RE.search(positive_text):
        return None
    cleaned_pos = _strip_figures_of_speech(positive_text)
    cleaned_raw = _strip_figures_of_speech(raw_topic)
    if not cleaned_pos:
        return None
    rows = conn.execute(
        "SELECT id, category, ask_json, account, opinions_json FROM common_knowledge ORDER BY id ASC"
    ).fetchall()
    if not rows:
        return None

    told_to_player = _player_told_common_keys(conn, player_id) if player_id else set()
    explicit_ask = (norm_act in (None, "ask")) and bool(
        _EXPLICIT_COMMON_QUERY_RE.search(raw_topic) or _EXPLICIT_COMMON_QUERY_RE.search(positive_text)
    )

    best: dict[str, Any] | None = None
    best_rank = (0, 0, "")
    for row in rows:
        ck_id = str(row["id"])
        ck_key = f"common:{ck_id}"
        overtaken = _is_common_knowledge_overtaken(conn, player_id, ck_id, sim_time) if player_id else False
        already_told_any = ck_key in told_to_player
        # Never re-offer already-told or overtaken common knowledge unless explicitly asked for price/rules!
        if already_told_any or overtaken:
            if not explicit_ask or not _EXPLICIT_PRICE_QUERY_RE.search(cleaned_pos):
                continue
        asks = [str(w) for w in json.loads(row["ask_json"] or "[]")]
        matched: list[str] = []
        best_by_stem: dict[str, int] = {}
        for w in asks:
            st = _trigger_match_strength(w, cleaned_pos, cleaned_raw)
            if st >= 5:
                wl = w.strip().lower()
                matched.append(wl)
                wn = wl.replace("-", " ").replace("_", " ")
                stem = wn[:-1] if (len(wn) >= 4 and wn.endswith("s") and " " not in wn) else wn
                if st > best_by_stem.get(stem, 0):
                    best_by_stem[stem] = st
        if not matched:
            continue
        # Bare "soul" without copy/faith/death context is a casual figure of speech, not a theological question.
        if str(row["id"]) == "mourners-and-continuers" and set(matched) == {"soul"}:
            if not _SOUL_THEOLOGY_CONTEXT_RE.search(cleaned_pos):
                continue
        score = sum(best_by_stem.values())
        rank = (score, len(matched), str(row["id"]))
        if best is None or (rank[0], rank[1]) > (best_rank[0], best_rank[1]):
            opinions = json.loads(row["opinions_json"] or "[]")
            chosen_op = _pick_common_opinion(conn, npc_row, str(row["id"]), opinions)
            account = str(row["account"] or "").strip()
            short_account = _first_sentence(account)
            op_says = str((chosen_op or {}).get("says") or "").strip()
            short_op = _first_sentence(op_says)
            combined = f"{short_account} {short_op}".strip() if short_op else short_account
            best = {
                "key": f"common:{row['id']}",
                "id": str(row["id"]),
                "category": str(row["category"]),
                "says": combined,
                "account": short_account,
                "opinion": short_op,
                "stance": str((chosen_op or {}).get("stance") or ""),
                "matched_triggers": matched,
                "reveals": None,
                "conveys": None,
                "kind": "common_knowledge",
                "score": score,
            }
            best_rank = rank
    return best


def _match_person_life(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    player_id: str,
    met_ids: set[str],
    positive_text: str,
    raw_topic: str,
    already_said_keys: set[str],
) -> dict[str, Any] | None:
    """Match a question against the resident's `life` (opinions, gossip, origin, complaints, etc.)."""
    life = person_life_dict(npc_row)
    if not life or not positive_text:
        return None
    rel_row = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_row["id"], player_id),
    ).fetchone()
    trust = int(rel_row["trust"]) if rel_row is not None else 0

    # 1. Opinions about specific met/visible residents (or general "who do you like/dislike?")
    opinions = [op for op in (life.get("opinions") or []) if isinstance(op, dict) and op.get("about") and op.get("says")]
    eligible_ops = [op for op in opinions if trust >= int(op.get("trust_min", 0) or 0)]
    if eligible_ops:
        low = positive_text.lower()
        for op in eligible_ops:
            about_id = str(op["about"])
            if about_id not in met_ids:
                continue
            arow = conn.execute("SELECT name FROM people WHERE id = ?", (about_id,)).fetchone()
            if arow is None:
                continue
            aname = str(arow["name"] or "").strip().lower()
            parts = [p for p in re.findall(r"[a-z]+", aname) if len(p) >= 3]
            if any(re.search(rf"\b{re.escape(pt)}\b", low) for pt in ([aname] + parts)):
                tkey = f"life:opinion:{about_id}"
                return {
                    "key": tkey,
                    "says": f"About [[person:{about_id}]]: {str(op['says']).strip()}",
                    "matched_triggers": [about_id],
                    "reveals": None,
                    "conveys": None,
                    "kind": "life_opinion",
                    "already_said": tkey in already_said_keys,
                }
        if _OPINION_GENERAL_RE.search(positive_text):
            want_dislike = bool(re.search(r"\b(?:can'?t\s+stand|dislike|avoid|rubs\s+you\s+wrong)\b", positive_text, re.IGNORECASE))
            dislikes_set = {str(x) for x in (life.get("dislikes") or [])}
            likes_set = {str(x) for x in (life.get("likes") or [])}
            ordered = sorted(
                eligible_ops,
                key=lambda o: (
                    0 if (f"life:opinion:{o['about']}" in already_said_keys) else 1,
                    1 if (str(o["about"]) in (dislikes_set if want_dislike else likes_set)) else 0,
                    1 if str(o["about"]) in met_ids else 0,
                ),
                reverse=True,
            )
            chosen = ordered[0]
            about_id = str(chosen["about"])
            tkey = f"life:opinion:{about_id}"
            return {
                "key": tkey,
                "says": f"About [[person:{about_id}]]: {str(chosen['says']).strip()}",
                "matched_triggers": ["opinion"],
                "reveals": None,
                "conveys": None,
                "kind": "life_opinion",
                "already_said": tkey in already_said_keys,
            }

    # 2. Harmless gossip (trust-gated)
    gossip_list = [g for g in (life.get("gossip") or []) if isinstance(g, dict) and g.get("says")]
    best_g: dict[str, Any] | None = None
    best_g_score = 0
    for idx, g in enumerate(gossip_list):
        if trust < int(g.get("trust_min", 0) or 0):
            continue
        g_asks = [str(w) for w in (g.get("ask") or [])]
        matched_g: list[str] = []
        g_score = 0
        for w in g_asks:
            st = _trigger_match_strength(w, positive_text, raw_topic)
            if st >= 5:
                matched_g.append(w.strip().lower())
                g_score += st
        if not matched_g:
            continue
        tkey = f"life:gossip:{idx}"
        unrep_bonus = 20 if tkey not in already_said_keys else 0
        if g_score + unrep_bonus > best_g_score:
            best_g_score = g_score + unrep_bonus
            best_g = {
                "key": tkey,
                "says": str(g["says"]).strip(),
                "matched_triggers": matched_g,
                "reveals": None,
                "conveys": None,
                "kind": "life_gossip",
                "already_said": tkey in already_said_keys,
            }
    if best_g is not None:
        return best_g

    # 3. Personal life facets
    for facet, pat in _LIFE_FACET_PATTERNS:
        val = str(life.get(facet) or "").strip()
        if val and pat.search(positive_text):
            tkey = f"life:{facet}"
            return {
                "key": tkey,
                "says": val,
                "matched_triggers": [facet],
                "reveals": None,
                "conveys": None,
                "kind": f"life_{facet}",
                "already_said": tkey in already_said_keys,
            }

    return None


def _match_person_request(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
    positive_text: str,
) -> tuple[dict[str, Any], dict[str, Any] | None] | None:
    """Match an explicit player question about this resident's personal request(s)."""
    defs = person_requests_defs(npc_row)
    if not defs or not positive_text:
        return None
    states = person_request_states(conn, str(npc_row["id"]))
    q_tokens = _extract_subject_tokens(positive_text)
    explicit_help = bool(_REQUEST_ASK_RE.search(positive_text))

    best_match: tuple[int, dict[str, Any], dict[str, Any] | None] | None = None
    for rd in defs:
        rid = str(rd["id"])
        st = states.get(rid)
        if st is not None and st["status"] in TERMINAL_REQUEST_STATUSES:
            continue
        eligible = request_can_reach_player(
            conn, npc_row, rd, player_id=player_id, place_id=place_id, sim_time=sim_time, allow_unspoken=True
        )
        if st is None and not eligible:
            continue
        req_tokens = _extract_subject_tokens(
            f"{rd.get('title', '')} {rd.get('pitch', '')} {rd.get('scene_cue', '')}"
        )
        overlap = q_tokens & req_tokens
        score = len(overlap)
        if (
            score >= 2
            or (explicit_help and score >= 1)
            or (explicit_help and (eligible or st is not None) and is_request_spoken(rd))
        ):
            if best_match is None or score > best_match[0]:
                best_match = (score, rd, st)
    if best_match is not None:
        return best_match[1], best_match[2]
    for rd in reversed(defs):
        rid = str(rd["id"])
        st = states.get(rid)
        if st is None or st["status"] not in TERMINAL_REQUEST_STATUSES:
            continue
        req_tokens = _extract_subject_tokens(
            f"{rd.get('title', '')} {rd.get('pitch', '')} {rd.get('scene_cue', '')}"
        )
        if len(q_tokens & req_tokens) >= 2:
            return rd, st
    return None


def _pick_proactive_request(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
) -> tuple[dict[str, Any], dict[str, Any] | None] | None:
    """Return an active unresolved spoken personal request this resident can raise right now."""
    defs = person_requests_defs(npc_row)
    if not defs:
        return None
    states = person_request_states(conn, str(npc_row["id"]))
    for rd in defs:
        rid = str(rd["id"])
        st = states.get(rid)
        if st is not None and st["status"] in TERMINAL_REQUEST_STATUSES:
            continue
        if request_can_reach_player(
            conn, npc_row, rd, player_id=player_id, place_id=place_id, sim_time=sim_time, allow_unspoken=False
        ):
            return rd, st
    return None


def _format_request_for_talk(rd: dict[str, Any], status: str) -> dict[str, Any]:
    cost = rd.get("cost") if isinstance(rd.get("cost"), dict) else {}
    reward = rd.get("reward") if isinstance(rd.get("reward"), dict) else {}
    return {
        "id": str(rd["id"]),
        "title": str(rd.get("title") or rd["id"]),
        "status": status,
        "pitch": str(rd.get("pitch") or ""),
        "ask_player": str(rd.get("ask_player") or ""),
        "cost": {
            "money": int(cost.get("money", 0) or 0),
            "minutes": int(cost.get("minutes", 0) or 0),
        },
        "reward": {
            "money": int(reward.get("money", 0) or 0),
            "trust_delta": int(reward.get("trust_delta", 0) or 0),
        },
    }


def _current_conversation_refusal_count(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    npc_id: str,
    place_id: str,
    sim_time: str,
) -> int:
    """Count prior flat refusals/deflections by npc_id in the current ongoing conversation."""
    last_move = conn.execute(
        """
        SELECT seq FROM events
        WHERE event_type = ? AND actor_id = ?
        ORDER BY seq DESC LIMIT 1
        """,
        ("person_moved", player_id),
    ).fetchone()
    since_seq = int(last_move["seq"]) if last_move is not None else 0
    now_dt = parse_sim_time(sim_time)
    rows = conn.execute(
        """
        SELECT sim_time, payload_json FROM events
        WHERE seq > ? AND event_type = ? AND actor_id = ? AND location_id = ?
        ORDER BY seq ASC
        """,
        (since_seq, "dialogue_talked", player_id, place_id),
    ).fetchall()
    count = 0
    for r in rows:
        try:
            dt = parse_sim_time(r["sim_time"])
            if abs((now_dt - dt).total_seconds()) > 3600:
                continue
            p = json.loads(r["payload_json"])
        except (ValueError, TypeError):
            continue
        if p.get("person_id") == npc_id and p.get("was_refusal"):
            count += 1
    return count


def _build_refusal_beat(
    conn: sqlite3.Connection,
    event_log: EventLog,
    npc_row: sqlite3.Row,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
    prior_refusals: int,
    proactive_req: tuple[dict[str, Any], dict[str, Any] | None] | None,
    already_said_keys: set[str],
    standing: str = "acquaintance",
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Fourteenth additions Part 5: Refusing is an event — never >1 flat refusal in a conversation.

    Derived strictly from public traits, public requests/life, observable standing, and prior refusal
    count (never secrets). Warm friends never turn abruptly cold for no reason.
    Returns (refusal_beat_dict, newly_surfaced_request_dict_or_None).
    """
    surfaced_req: dict[str, Any] | None = None
    traits = {str(t).strip().lower() for t in json.loads(npc_row["traits_json"] or "[]")}
    life = person_life_dict(npc_row)
    is_warm = standing in ("familiar", "friend", "confidant")

    if prior_refusals == 0:
        if traits & {"warm", "friendly", "booming", "playful", "dry", "observant"} or is_warm:
            kind = "joke"
            cue = "Deflect lightly with dry humor or a wry aside in voice rather than a wooden brush-off."
        elif traits & {"broker", "lender", "fair-lender", "pragmatic", "mercantile"}:
            kind = "price"
            cue = (
                "Point to a real offer from scene.available_here, ask them to come back off-shift, "
                "or ask for a concrete favour recorded as a real promise—never invent an off-engine "
                "barter like trading a bowl for talk."
            )
        elif proactive_req is not None and proactive_req[0].get("ask_player"):
            q = str(proactive_req[0]["ask_player"]).strip()
            kind = "counter_question"
            cue = f"Turn the conversation around with a counter-question: {q}"
            return {"flat_refusals_so_far": 1, "kind": kind, "question": q, "cue": cue}, None
        else:
            kind = "manner_shift"
            cue = "Show a clear shift in bearing (cool off, set down what they are holding, or go brisk) rather than repeating a flat refusal."
        return {"flat_refusals_so_far": 1, "kind": kind, "cue": cue}, None

    if prior_refusals == 1:
        if proactive_req is not None:
            rd, st = proactive_req
            rid = str(rd["id"])
            if st is None:
                event_log.append(
                    sim_time=sim_time,
                    event_type="person_request_raised",
                    actor_id=str(npc_row["id"]),
                    location_id=place_id,
                    visibility="public",
                    payload={"request_id": rid, "person_id": str(npc_row["id"]), "player_id": player_id},
                )
            surfaced_req = _format_request_for_talk(rd, st["status"] if st is not None else "raised")
            return (
                {
                    "flat_refusals_so_far": 2,
                    "kind": "offer_request",
                    "request_id": rid,
                    "cue": f"Drop the brush-off and raise their own personal request instead: {rd.get('pitch', '')}",
                },
                surfaced_req,
            )

        q_hit = pick_eligible_request_question(
            conn,
            npc_row,
            player_id=player_id,
            place_id=place_id,
            sim_time=sim_time,
        )
        if q_hit is not None:
            q_rd, q = q_hit
            return (
                {
                    "flat_refusals_so_far": 2,
                    "kind": "ask_player",
                    "request_id": str(q_rd["id"]),
                    "question": q,
                    "cue": f"Stop declining and ask the player a direct question instead: {q}",
                },
                None,
            )

        for facet in ("complaint", "pleasure", "ambition", "origin"):
            val = str(life.get(facet) or "").strip()
            if val and f"life:{facet}" not in already_said_keys:
                return (
                    {
                        "flat_refusals_so_far": 2,
                        "kind": "offer_subject",
                        "subject": facet,
                        "cue": f"Steer firmly onto something from their own life instead: {val}",
                    },
                    None,
                )

    return (
        {
            "flat_refusals_so_far": prior_refusals + 1,
            "kind": "leave",
            "cue": "End the exchange cleanly — turn back to their work, step away from the counter/desk, or excuse themselves rather than repeating another refusal.",
        },
        None,
    )


# ---------- Fifteenth Additions Part 2: Explicit Talk Acts ----------

TALK_ACTS: tuple[str, ...] = (
    "ask",
    "tell",
    "offer",
    "comfort",
    "joke",
    "threaten",
    "insult",
    "invite",
    "say_goodbye",
    "sit_quietly",
)
TALK_ACT_SET: frozenset[str] = frozenset(TALK_ACTS)


def normalize_talk_act(act: str | None) -> str | None:
    if act is None or not str(act).strip():
        return None
    norm = re.sub(r"[\s-]+", "_", str(act).strip().lower())
    if norm not in TALK_ACT_SET:
        raise RefusalError(
            f"Unknown talk act {act!r}. Allowed acts: {', '.join(TALK_ACTS)}."
        )
    return norm


def _apply_tell_known_facts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    npc: sqlite3.Row,
    sim_time: str,
    utterance: str,
) -> list[dict[str, Any]]:
    """Share any facts the player already knows that match `utterance` directly to `npc`.

    Respects `keep_source_private` (never reveals private sources via plain talk --act tell).
    Never accesses or leaks any fact the player does not already know.
    """
    from methuselah.visibility import known_facts_for_viewer, latest_belief_for_relay

    q_toks = _extract_subject_tokens(utterance)
    if not q_toks:
        return []
    low_u = utterance.lower()
    told_out: list[dict[str, Any]] = []
    known = known_facts_for_viewer(conn, str(player_row["id"]))
    for kf in known:
        fid = str(kf["fact"])
        f_row = conn.execute("SELECT id, about_json, summary FROM facts WHERE id = ?", (fid,)).fetchone()
        if f_row is None:
            continue
        stmt = str(kf.get("belief") or f_row["summary"] or "")
        about_ids = json.loads(f_row["about_json"] or "[]")
        about_names: list[str] = []
        for aid in about_ids:
            for tbl in ("people", "ships", "places"):
                r = conn.execute(f"SELECT name FROM {tbl} WHERE id = ?", (aid,)).fetchone()
                if r and r["name"]:
                    about_names.append(str(r["name"]))
                    break
        fact_toks = _extract_subject_tokens(f"{stmt} {' '.join(about_names)}")
        overlap = q_toks & fact_toks
        # Match if >=2 substantive tokens overlap, OR an entity name + >=1 substantive word overlaps
        named_entity_hit = any(
            an.lower() in low_u or any(pt in low_u for pt in re.findall(r"[a-z]{4,}", an.lower()))
            for an in about_names
        )
        if len(overlap) < 2 and not (named_entity_hit and len(overlap) >= 1):
            continue
        relay = latest_belief_for_relay(conn, str(player_row["id"]), fid, reveal_source=False)
        if relay is None:
            continue
        belief_arg, relayed_stmt = relay
        relayed_stmt = str(relayed_stmt or stmt)
        grant_claim(
            conn,
            event_log,
            sim_time=sim_time,
            person_id=str(npc["id"]),
            fact_id=fid,
            source_type="told_by",
            source_person_id=str(player_row["id"]),
            belief=belief_arg,
            keep_source_private=False,
            visibility="private",
            location_id=player_row["location_id"],
        )
        event_log.append(
            sim_time=sim_time,
            event_type="dialogue_told",
            actor_id=str(player_row["id"]),
            location_id=player_row["location_id"],
            visibility="public",
            payload={
                "to_person_id": str(npc["id"]),
                "fact_id": fid,
                "statement": relayed_stmt,
                "reveal_source": False,
            },
        )
        told_out.append({"note": kf["note"], "statement": relayed_stmt})
    return told_out


def _evaluate_invite_direct(
    conn: sqlite3.Connection,
    npc: sqlite3.Row,
    *,
    player_id: str,
    npc_act: str,
    utterance: str,
    bond: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate a direct invitation without 'press the ask' proposal machinery."""
    standing = str((bond or {}).get("standing") or "")
    if standing == "strained":
        note = str((bond or {}).get("unreliable_note") or "").strip()
        return {
            "accepted": False,
            "reason": note or "Not inclined to spend time together after you did not keep your word.",
        }
    rel_row = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc["id"], player_id),
    ).fetchone()
    trust = int(rel_row["trust"]) if rel_row is not None else 0
    low = (utterance or "").lower()
    leaving_room = bool(
        re.search(
            r"\b(?:walk|come\s+with|go\s+with|step\s+out|head\s+over|meet\s+me|deck\s+3|concourse|plaza|yard|berth|counter|annex|office)\b",
            low,
        )
    )
    act_clean = re.sub(r"\b(?:off[\s-]shift|after\s+shift)\b", "", npc_act or "", flags=re.IGNORECASE).lower()
    on_duty = bool(
        npc["job_place_id"]
        and npc["job_place_id"] == npc["location_id"]
        and any(w in act_clean for w in ("work", "shift", "desk", "serving", "running", "board", "sorting", "clerk", "inspector", "registrar", "unloading"))
    )
    if leaving_room:
        if on_duty:
            return {"accepted": False, "reason": "Still on shift here and cannot leave their post right now."}
        if trust < 10 and standing not in ("friend", "confidant"):
            return {"accepted": False, "reason": "Staying put for now; does not know you well enough yet to walk off."}
        return {"accepted": True, "reason": "Off shift and glad to walk along with you."}
    # Staying here (sit together, share a bowl/tea, keep company)
    if trust < -10:
        return {"accepted": False, "reason": "Not in the mood for company right now."}
    if standing in ("friend", "confidant"):
        return {"accepted": True, "reason": "Glad to pull up a seat and share time with you."}
    return {"accepted": True, "reason": "Willing to sit and share a few minutes here."}


def _small_social_trust_bump(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    npc: sqlite3.Row,
    player_id: str,
    place_id: str,
    sim_time: str,
    act: str,
) -> None:
    """Grant at most one small +1 social rapport bump per resident per day across all social acts."""
    npc_id = str(npc["id"])
    rel_row = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_id, player_id),
    ).fetchone()
    cur_trust = int(rel_row["trust"]) if rel_row is not None else 0
    if cur_trust < -10:
        return
    if is_broken_promise_cooldown_active(conn, player_id, npc_id):
        return
    day_prefix = sim_time[:10]
    already = conn.execute(
        """
        SELECT 1 FROM events
        WHERE event_type = ? AND actor_id = ? AND sim_time LIKE ? AND payload_json LIKE ?
        LIMIT 1
        """,
        ("relationship_updated", npc_id, f"{day_prefix}%", '%"social:%'),
    ).fetchone()
    if already is not None:
        return
    change_trust(
        conn,
        event_log,
        sim_time=sim_time,
        npc_id=npc_id,
        target_id=player_id,
        delta=1,
        note=f"social:{act}",
        location_id=place_id,
        source="social",
    )


# ---------- Main Conversation Entry Point ----------


def execute_talk(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    npc: sqlite3.Row,
    sim_time: str,
    topic: str,
    act: str | None = None,
    subject: str = "",
    storyteller: bool,
    mark_person_met: Any,
    mark_lead_pointed: Any,
) -> dict[str, Any]:
    """Execute one full `talk` interaction and return viewer-filtered response."""
    norm_act = normalize_talk_act(act)
    effective_topic = (topic or subject or "").strip()
    if not topic and subject:
        topic = subject
    npc_loc, npc_act = validate_live_interaction(
        conn, player_row, npc, sim_time=sim_time, verb="talk"
    )

    already_met = npc["id"] in met_person_ids(conn, player_row["id"])

    # 1. Handle waking a sleeping resident with a unique in-voice wake reaction
    woken_info: dict[str, Any] | None = None
    if "sleep" in npc_act.lower():
        prev_act = npc_act
        reaction = wake_reaction_for_person(npc)
        event_log.append(
            sim_time=sim_time,
            event_type="person_woken",
            actor_id=player_row["id"],
            location_id=player_row["location_id"],
            visibility="public",
            payload={
                "person_id": npc["id"],
                "previous_activity": prev_act,
                "reaction": reaction,
            },
        )
        event_log.append(
            sim_time=sim_time,
            event_type="person_override_set",
            actor_id=npc["id"],
            location_id=npc_loc,
            visibility="system",
            payload={
                "person_id": npc["id"],
                "location_id": npc_loc,
                "activity": "awake, just woken",
                "until": add_duration(sim_time, minutes=15),
            },
        )
        npc_act = "awake, just woken"
        woken_info = {
            "person": npc["name"],
            "previous_activity": prev_act,
            "reaction": reaction,
        }

    mark_person_met(npc["id"])

    # 1b. Tenth + Fifteenth Part 2: Threats, lies, and insults are NOT keys!
    # When the storyteller names an explicit `--act`, use it for hostility and NEVER guess
    # hostility from keywords (so a kind question is never misread as a threat). Disclosure rules
    # remain identical regardless of `--act`, so calling a threat a kind question still reveals nothing.
    if norm_act is not None:
        if norm_act == "threaten":
            hostile_type = "threat"
        elif norm_act == "insult":
            hostile_type = "insult"
        else:
            hostile_type = None
    else:
        hostile_type = classify_hostile_utterance(topic)
    if hostile_type is not None:
        rx = _handle_hostile_reaction(
            conn,
            event_log,
            player_row=player_row,
            npc=npc,
            sim_time=sim_time,
            hostile_kind=hostile_type,
        )
        talk_payload: dict[str, Any] = {
            "person_id": npc["id"],
            "topic": topic,
        }
        if rx["recorded_keys"]:
            talk_payload["delivered_topics"] = rx["recorded_keys"]
        event_log.append(
            sim_time=sim_time,
            event_type="dialogue_talked",
            actor_id=player_row["id"],
            location_id=player_row["location_id"],
            visibility="public",
            payload=talk_payload,
        )
        evaluate_all_situations_resolutions(conn, event_log, sim_time=sim_time)
        npc_seen_as = effective_person_seen_as(conn, npc, sim_time)
        place_row_h = conn.execute("SELECT * FROM places WHERE id = ?", (player_row["location_id"],)).fetchone()
        exit_rows_h = conn.execute(
            """
            SELECT r.to_place_id, r.travel_minutes, p.name, p.open_hours_json
            FROM routes r
            JOIN places p ON p.id = r.to_place_id
            WHERE r.from_place_id = ?
            ORDER BY r.travel_minutes ASC, p.id ASC
            """,
            (player_row["location_id"],),
        ).fetchall()
        person_info_h: dict[str, Any] = {
            "id": npc["id"],
            "ref": npc["opaque_ref"],
            "name": npc["name"],
            "already_met": bool(already_met),
            "appearance": npc["appearance"],
            "seen_as": npc_seen_as,
            "details": person_details_list(conn, str(npc["id"])),
            "remembered_answers": [
                {"question": a["question"], "answer": a["answer"]}
                for a in person_remembered_answers(conn, str(npc["id"]))
            ],
        }
        if storyteller:
            person_info_h["activity"] = npc_act
        general_h: dict[str, Any] = {
            "job": npc["job_title"] or None,
            "seen_as": npc_seen_as,
            "place": {
                "id": place_row_h["id"],
                "name": place_row_h["name"],
                "open_hours": format_open_hours(place_row_h["open_hours_json"]),
                "exits": [
                    {"to": er["to_place_id"], "name": er["name"], "minutes": int(er["travel_minutes"])}
                    for er in exit_rows_h
                ],
            }
            if place_row_h
            else None,
            "offers": [],
        }
        if storyteller:
            general_h["activity"] = npc_act
        direction_h = _build_talk_direction(
            conn,
            npc,
            already_said_keys=set(),
            positive_text="",
            current_place_id=player_row["location_id"],
            include_next_step=False,
        )
        resp_h: dict[str, Any] = {
            "person": person_info_h,
            "topic": topic,
            "act": norm_act,
            "outcome": "hostile_reaction",
            "direction": direction_h,
            "free": list(SAFE_INVENTION_SUBJECTS),
            "request": None,
            "refusal_beat": None,
            "told": [],
            "topics": [{"says": rx["says"]}],
            "shared": [],
            "notes": [],
            "general": general_h,
            "time": sim_time,
        }
        if woken_info is not None:
            resp_h["woken"] = woken_info
        if storyteller:
            resp_h["storyteller_only"] = {
                "reaction": {
                    "type": rx["hostile_type"],
                    "kind": rx["kind"],
                    "trust_delta": rx["trust_delta"],
                    "already_yielded": rx["already_yielded"],
                    "side_effects": rx["side_effects"],
                },
                "all_matching_topics": [],
                "holding_back": [
                    {
                        "fact": cl["fact_id"],
                        "statement": cl["belief"],
                        "why": f"blocked: player used a {hostile_type} (threats/lies/insults never open guarded topics)",
                    }
                    for cl in person_claims(conn, npc["id"])
                ],
                "gated_topics": [],
                "refused_offers": [],
                "already_said": [],
                "available_offers": [],
                "wants": json.loads(npc["wants_json"] or "[]"),
                "trust_toward_player": rx["new_trust"],
            }
        return filter_talk_response(resp_h, storyteller=storyteller)

    # 1c. Fifteenth Part 2, Fix 2 & Part 6: Auto-resolve kept return promises, record capped daily visit
    # rapport, compute dynamic relationship profile, and handle social/direct acts
    kept_return_promises = auto_keep_return_promise_on_talk(
        conn,
        event_log,
        player_id=str(player_row["id"]),
        npc_id=str(npc["id"]),
        place_id=player_row["location_id"],
        sim_time=sim_time,
    )
    record_daily_visit_rapport(
        conn,
        event_log,
        npc=npc,
        player_id=str(player_row["id"]),
        place_id=player_row["location_id"],
        sim_time=sim_time,
    )
    from methuselah.visibility import _authored_stage_directions_map, _directions_for_person

    _base_dirs = _directions_for_person(npc, _authored_stage_directions_map(conn))
    bond = relationship_profile(
        conn,
        str(player_row["id"]),
        npc,
        sim_time,
        base_mood=_base_dirs["mood"],
    )
    told_items: list[dict[str, Any]] = []
    invite_result: dict[str, Any] | None = None
    if norm_act == "tell" and effective_topic:
        told_items = _apply_tell_known_facts(
            conn,
            event_log,
            player_row=player_row,
            npc=npc,
            sim_time=sim_time,
            utterance=effective_topic,
        )
        if told_items:
            evaluate_all_situations_resolutions(conn, event_log, sim_time=sim_time)

    # 2. Load open jobs actually offered by this NPC (never attach a counter's jobs to a visiting customer!)
    open_jobs = list(
        conn.execute(
            """
            SELECT id, title, pay, duration_hours, job_kind, notes, employer_id, location_id
            FROM jobs
            WHERE status = 'open'
              AND employer_id = ?
            ORDER BY id ASC
            """,
            (npc["id"],),
        ).fetchall()
    )
    if npc["id"] == "wanjiru-lindqvist":
        seen_offer_ids = {j["id"] for j in open_jobs}
        for bj in conn.execute(
            "SELECT id, title, pay, duration_hours, job_kind, notes, employer_id, location_id FROM jobs WHERE status = 'open' AND job_kind = 'berth' ORDER BY id ASC"
        ).fetchall():
            if bj["id"] not in seen_offer_ids:
                open_jobs.append(bj)
    elif npc["job_place_id"] == player_row["location_id"] and npc["job_place_id"] == "hiring-hall":
        seen_offer_ids = {j["id"] for j in open_jobs}
        for hj in conn.execute(
            "SELECT id, title, pay, duration_hours, job_kind, notes, employer_id, location_id FROM jobs WHERE status = 'open' AND location_id = ? ORDER BY id ASC",
            (player_row["location_id"],),
        ).fetchall():
            if hj["id"] not in seen_offer_ids:
                open_jobs.append(hj)

    active_refusals = {
        str(r["offer_key"])
        for r in conn.execute(
            "SELECT offer_key FROM conversation_refusals WHERE player_id = ? AND npc_id = ?",
            (player_row["id"], npc["id"]),
        ).fetchall()
    }
    polarity = parse_utterance_polarity(topic, active_refusals=active_refusals, open_jobs=open_jobs)
    positive_text = polarity["positive_text"]
    effective_refusals: set[str] = polarity["effective_refusals"]
    newly_refused: list[str] = polarity["newly_refused"]
    reopened_offers: list[str] = polarity["reopened"]

    # Build offer lists (full for storyteller, unrefused-only & work-gated for player)
    from methuselah.visibility import _ship_id_for_berth_job, berth_ship_link_for_viewer

    met_ids_for_offers = met_person_ids(conn, player_row["id"])
    all_offers: list[dict[str, Any]] = []
    for j in open_jobs:
        offer_item: dict[str, Any] = {
            "id": j["id"],
            "title": j["title"],
            "pay": int(j["pay"]),
            "duration_hours": int(j["duration_hours"]),
            "kind": j["job_kind"],
            "notes": j["notes"],
            "refused": _offer_is_refused(j, effective_refusals),
        }
        if j["job_kind"] == "berth":
            sid = _ship_id_for_berth_job(conn, j)
            slink = berth_ship_link_for_viewer(conn, sid, met_ids_for_offers, storyteller=storyteller)
            if slink is not None:
                offer_item["ship_id"] = slink["ship_id"]
                offer_item["ship_name"] = slink["ship_name"]
                if slink.get("departs_at"):
                    offer_item["departs_at"] = slink["departs_at"]
                if slink.get("contacts"):
                    offer_item["contacts"] = slink["contacts"]
        all_offers.append(offer_item)
    unrefused_offers = [
        {k: v for k, v in o.items() if k != "refused"}
        for o in all_offers
        if not o["refused"]
    ]
    work_asked = asked_about_work(positive_text)

    # 3. Load NPC topics, claims, and conversation memory (current encounter + cross-visit)
    raw_topics = json.loads(npc["topics_json"] or "[]")
    claims = person_claims(conn, npc["id"])
    claims_by_fact: dict[str, list[dict[str, Any]]] = {}
    for cl in claims:
        claims_by_fact.setdefault(cl["fact_id"], []).append(cl)
    topic_owned_facts = {str(e["reveals"]) for e in raw_topics if e.get("reveals")}

    already_said_keys, prior_subjects_by_key = _same_talk_delivered_history(
        conn,
        player_id=player_row["id"],
        npc_id=npc["id"],
        place_id=player_row["location_id"],
        sim_time=sim_time,
    )
    ever_said_keys = _ever_delivered_topic_keys(
        conn,
        player_id=player_row["id"],
        npc_id=npc["id"],
    )
    new_subject_tokens = _extract_subject_tokens(positive_text)

    pure_greeting = is_pure_greeting(topic) and not newly_refused and norm_act not in ("sit_quietly", "say_goodbye", "invite", "comfort", "joke", "tell")
    small_talk = (not pure_greeting) and (not newly_refused) and norm_act not in ("sit_quietly", "say_goodbye", "invite", "tell") and is_small_talk(positive_text, topic)
    syn_tags = _synonym_tags_for_text(positive_text) if not small_talk else set()

    # 4. Evaluate EVERY topic (both matching and gated) so storyteller sees the full picture
    all_matching_topics: list[dict[str, Any]] = []
    gated_topics: list[dict[str, Any]] = []
    failed_topic_facts: set[str] = set()
    passed_topic_facts: set[str] = set()

    all_ship_names = [
        str(sr["name"]).strip().lower()
        for sr in conn.execute("SELECT name FROM ships").fetchall()
        if sr["name"]
    ]
    named_ships_in_query = [
        sn for sn in all_ship_names
        if positive_text and re.search(rf"\b{re.escape(sn)}\b", positive_text.lower())
    ]
    npc_name_parts = {
        pt for pt in re.findall(r"[a-z]+", str(npc["name"] or "").lower()) if len(pt) >= 3
    } | {str(npc["name"] or "").lower()}
    explicit_intro_asked = bool(_EXPLICIT_INTRO_RE.search(positive_text))

    for entry in raw_topics:
        when_conds = entry.get("when", [{"type": "always"}])
        when_ok = evaluate_willing_when_conditions(
            when_conds,
            conn=conn,
            npc_id=npc["id"],
            player_id=player_row["id"],
            asked_topic=topic,
        )
        rev = entry.get("reveals")
        asks = [str(w) for w in (entry.get("ask") or [])]

        if not when_ok:
            if rev:
                failed_topic_facts.add(str(rev))
            why_held = explain_unmet_conditions(
                when_conds, conn=conn, npc_id=npc["id"], player_id=player_row["id"], asked_topic=topic
            )
            if rev or any(_trigger_match_strength(w, positive_text, topic) > 0 for w in asks):
                gated_topics.append(
                    {
                        "ask": asks,
                        "reveals": rev,
                        "when": when_conds,
                        "why": why_held,
                    }
                )
            continue

        if rev:
            passed_topic_facts.add(str(rev))

        if pure_greeting or small_talk:
            continue

        # Suppress starter price/tariff speeches (like Wanjiru's 1,400 price rundown) once already told
        # or overtaken by visiting Deck 3 / eating a meal, unless the player explicitly asks about prices/cost.
        if (
            rev is None
            and not _EXPLICIT_PRICE_QUERY_RE.search(positive_text)
            and ({"price", "prices"} & {a.strip().lower() for a in asks})
        ):
            says_low = str(entry.get("says") or "").lower()
            if "1,400" in says_low or ("noodles" in says_low and "18" in says_low):
                ever_said = (
                    conn.execute(
                        "SELECT 1 FROM conversation_topics WHERE player_id = ? AND npc_id = ? AND topic_key = ? LIMIT 1",
                        (player_row["id"], npc["id"], _topic_key(entry)),
                    ).fetchone()
                    is not None
                )
                overtaken_prices = (
                    _player_has_event(conn, player_row["id"], "meal_received")
                    or conn.execute(
                        "SELECT 1 FROM events WHERE event_type = 'person_moved' AND actor_id = ? AND location_id = 'old-company-decks-3' LIMIT 1",
                        (player_row["id"],),
                    ).fetchone()
                    is not None
                )
                if ever_said or overtaken_prices:
                    continue

        matched_triggers: list[str] = []
        best_by_stem: dict[str, int] = {}
        substantive_hits = 0
        for w in asks:
            strength = _trigger_match_strength(w, positive_text, topic)
            if strength > 0:
                w_low = w.strip().lower()
                matched_triggers.append(w_low)
                w_norm = w_low.replace("-", " ").replace("_", " ")
                stem = w_norm[:-1] if (len(w_norm) >= 4 and w_norm.endswith("s") and " " not in w_norm) else w_norm
                if strength > best_by_stem.get(stem, 0):
                    best_by_stem[stem] = strength
                if w_low not in _GENERIC_TRIGGERS:
                    substantive_hits += 1
        total_direct = sum(best_by_stem.values())

        syn_hits = 0
        if not matched_triggers and syn_tags:
            for w in asks:
                w_low = w.strip().lower()
                if w_low in syn_tags:
                    matched_triggers.append(w_low)
                    syn_hits += 1

        if not matched_triggers:
            continue

        # Rematch Leak Fix 1: Hidden facts must NEVER open on one casual shared word or synonym hit.
        # Require genuine subject relevance (>= 2 distinct signals including >= 1 strong entity/domain signal).
        if rev:
            rev_row = conn.execute("SELECT visibility FROM facts WHERE id = ?", (str(rev),)).fetchone()
            is_hidden_rev = rev_row is not None and str(rev_row["visibility"]) == "hidden"
            if is_hidden_rev and not person_knows(conn, player_row["id"], str(rev)):
                if not _private_topic_subject_matched(
                    conn,
                    entry=entry,
                    rev_fact_id=str(rev),
                    matched_triggers=matched_triggers,
                    syn_hits=syn_hits,
                    positive_text=positive_text,
                    full_text=topic,
                    norm_act=norm_act,
                    npc_row=npc,
                    place_id=player_row["location_id"],
                    player_id_for_followup=str(player_row["id"]),
                ):
                    continue

        asks_low_set = {w.strip().lower() for w in asks}
        if "self" in asks_low_set and already_met and not explicit_intro_asked:
            non_identity_matches = [
                mt for mt in matched_triggers
                if mt not in _GENERIC_TRIGGERS and mt not in {"self", "name"} and mt not in npc_name_parts
            ]
            if not non_identity_matches:
                continue

        if named_ships_in_query:
            says_low = str(entry.get("says") or "").lower()
            mentions_asked_ship = any(sn in says_low for sn in named_ships_in_query)
            other_named = [sn for sn in all_ship_names if sn not in named_ships_in_query and sn in says_low]
            if not mentions_asked_ship and (other_named or "kestrel-4" in says_low):
                continue

        tkey = _topic_key(entry)
        already_said = tkey in already_said_keys
        ever_said = tkey in ever_said_keys
        suppressed = _topic_suppressed_by_refusal(entry, matched_triggers, effective_refusals, positive_text)
        reveals_unlearned = bool(rev and not person_knows(conn, player_row["id"], str(rev)))
        score = total_direct + (6 * syn_hits) + (8 if reveals_unlearned else 0) + (4 if substantive_hits > 0 else 0)
        # When the player explicitly asks "Who was/is ..." (a person question), prefer person-focused triggers
        # like "last hand", "dov", "tunde", "captain" over generic ship/place triggers like "patient margin".
        if re.search(r"\bwho(?:'s|\s+(?:is|was|were))\b", positive_text, re.IGNORECASE):
            person_trigs = {"last hand", "dov", "tunde", "young", "young guy", "guy", "lad", "boy", "kid", "captain", "teo", "mother", "daughter", "naomi", "leocadia", "meera"}
            if any(mt in person_trigs for mt in matched_triggers):
                score += 10

        all_matching_topics.append(
            {
                "key": tkey,
                "says": str(entry.get("says") or ""),
                "reveals": rev,
                "conveys": str(entry.get("conveys") or "").strip() or None,
                "ask": asks,
                "matched_triggers": matched_triggers,
                "substantive_hits": substantive_hits,
                "syn_hits": syn_hits,
                "reveals_unlearned": reveals_unlearned,
                "already_said": already_said,
                "ever_said": ever_said,
                "suppressed_by_refusal": suppressed,
                "has_when_guard": not _is_always_willing(entry.get("when", [{"type": "always"}])),
                "score": score,
            }
        )

    # 4b. Open-action talk: anyone who can take part in an open, visible situation action
    # here must be able to talk about it once the player knows of it (works on default and recast).
    if not pure_greeting and not small_talk and positive_text:
        open_acts = list_available_actions(
            conn,
            player_id=player_row["id"],
            place_id=player_row["location_id"],
            include_unpointed_leads=False,
        )
        sit_cache: dict[str, tuple[dict[str, Any], dict[str, dict[str, str]]]] = {}
        for oa in open_acts:
            if oa.get("with") != npc["id"]:
                continue
            sid = oa.get("situation_id")
            if not sid:
                continue
            if sid not in sit_cache:
                srow = conn.execute(
                    "SELECT template_json, bindings_json FROM situations WHERE id = ?",
                    (sid,),
                ).fetchone()
                if srow is not None:
                    sit_cache[sid] = (json.loads(srow["template_json"]), json.loads(srow["bindings_json"]))
            cached = sit_cache.get(sid)
            if cached is None:
                continue
            tmpl, bnds = cached
            act_def = next((x for x in tmpl.get("actions", []) if x.get("id") == oa["id"]), None)
            if act_def is None or not _action_disclosure_allowed(conn, act_def, bnds, viewer_id=player_row["id"]):
                continue
            act_asks = [str(w) for w in (act_def.get("talk_ask") or [])]
            matched_act_trigs: list[str] = []
            act_score = 0
            best_act_stem: dict[str, int] = {}
            for w in act_asks:
                st = _trigger_match_strength(w, positive_text, topic)
                if st > 0:
                    wl = w.strip().lower()
                    matched_act_trigs.append(wl)
                    wn = wl.replace("-", " ").replace("_", " ")
                    stem = wn[:-1] if (len(wn) >= 4 and wn.endswith("s") and " " not in wn) else wn
                    if st > best_act_stem.get(stem, 0):
                        best_act_stem[stem] = st
            act_score = sum(best_act_stem.values())
            if matched_act_trigs:
                from methuselah.situations import is_lead_action

                if is_lead_action(act_def, bnds, player_row["id"]):
                    # Never fire open-action talk on a single casual word (e.g. "Nothing that didn't fit the slate")
                    non_casual_act = [t for t in matched_act_trigs if t not in _CASUAL_EVERYDAY_TRIGGERS and t not in _GENERIC_TRIGGERS]
                    if len(best_act_stem) < 2 and not non_casual_act:
                        matched_act_trigs = []
                        act_score = 0
                    elif norm_act in ("tell", "comfort", "joke", "invite", "sit_quietly", "say_goodbye") and not _PRIVATE_INQUIRY_CUE_RE.search(topic):
                        matched_act_trigs = []
                        act_score = 0
            if not matched_act_trigs:
                # Fallback: match >=2 substantive tokens from the action's rendered label
                label_tokens = _extract_subject_tokens(str(oa.get("label") or ""))
                overlap = new_subject_tokens & label_tokens
                if len(overlap) >= 2:
                    matched_act_trigs = sorted(overlap)
                    act_score = len(overlap) * 8
            if not matched_act_trigs:
                continue
            raw_talk_says = str(act_def.get("talk_says") or "").strip()
            if raw_talk_says:
                rendered_says = render_prose(raw_talk_says, bnds, conn, player_row["id"])
            else:
                rendered_says = f"If you're ready to {str(oa.get('label') or 'go ahead').lower()}, say the word."
            tkey = f"act:{oa['id']}"
            all_matching_topics.append(
                {
                    "key": tkey,
                    "says": rendered_says,
                    "reveals": None,
                    "conveys": None,
                    "ask": act_asks or matched_act_trigs,
                    "matched_triggers": matched_act_trigs,
                    "substantive_hits": len(matched_act_trigs),
                    "syn_hits": 0,
                    "reveals_unlearned": False,
                    "already_said": tkey in already_said_keys,
                    "suppressed_by_refusal": False,
                    "has_when_guard": False,
                    "score": act_score + 6,
                }
            )

    # A fact is gated only if NO topic variant revealing it passed its `when` guard
    # (v8 content pairs pre/post-state variants with the same `reveals` fact).
    gated_topic_facts = failed_topic_facts - passed_topic_facts

    # Sort all matching topics by specificity / relevance
    all_matching_topics.sort(
        key=lambda item: (
            0 if item["suppressed_by_refusal"] else 1,
            1 if (item["substantive_hits"] > 0 or item["syn_hits"] > 0) else 0,
            1 if item["reveals_unlearned"] else 0,
            item["score"],
            1 if item["has_when_guard"] else 0,
            len(item["matched_triggers"]),
        ),
        reverse=True,
    )

    # 5. Select the best single topic (at most 2 if two distinct positive questions were asked) for player view
    selected_topics: list[dict[str, Any]] = []
    delivered_topic_keys: list[str] = []
    repeat_triggered = False
    already_told_earlier = False
    outcome = "no_answer"

    if norm_act == "sit_quietly":
        _small_social_trust_bump(
            conn, event_log, npc=npc, player_id=str(player_row["id"]),
            place_id=player_row["location_id"], sim_time=sim_time, act="sit_quietly",
        )
        outcome = "quiet_moment"
    elif norm_act == "say_goodbye":
        outcome = "goodbye"
    elif norm_act == "invite":
        invite_result = _evaluate_invite_direct(
            conn, npc, player_id=str(player_row["id"]), npc_act=npc_act, utterance=effective_topic, bond=bond
        )
        outcome = "invite_response"
    elif norm_act == "tell" and told_items:
        outcome = "told"
    elif pure_greeting:
        greeting_line = greeting_for_person(
            npc,
            already_met=already_met,
            sim_time=sim_time,
            player_name=str(player_row["name"] or ""),
            bond=bond,
        )
        selected_topics.append({"says": greeting_line, "reveals": None, "kind": "greeting"})
        outcome = "greeting"
    elif small_talk:
        outcome = "small_talk"
    else:
        eligible = [t for t in all_matching_topics if not t["suppressed_by_refusal"]]
        unrepeated = [t for t in eligible if not t["already_said"]]

        # Detect whether the player asked multiple distinct questions in one utterance
        multi_question = (
            topic.count("?") >= 2
            or bool(re.search(r"\band\s+(?:what|how|where|when|who|why|is|are|do|does|can)\b", positive_text, re.IGNORECASE))
            or len([c for c in re.split(r"[.?!;]+", positive_text) if len(c.strip().split()) >= 3]) >= 2
        )

        best_already_repeated = bool(
            eligible
            and eligible[0]["already_said"]
            and not newly_refused
            and _is_same_subject_repeat(
                new_subject_tokens,
                prior_subjects_by_key.get(eligible[0]["key"], []),
                eligible[0]["matched_triggers"],
            )
        )

        if best_already_repeated and not (work_asked and unrefused_offers):
            repeat_triggered = True
            outcome = "repeated"
        elif unrepeated:
            # Prefer a topic not yet told on an earlier visit over one already told earlier
            never_said = [t for t in unrepeated if not t.get("ever_said")]
            first = never_said[0] if never_said else unrepeated[0]
            # Cross-visit non-repetition: if this exact static pitch/topic was ALREADY told by this NPC
            # on a previous visit, reveals nothing new, and is not an explicit repeat/price/action ask,
            # do not parrot the Turn-1 pitch verbatim — mark it as already told so the narrator updates briefly.
            explicit_repeat_ask = bool(
                re.search(
                    r"\b(?:repeat|remind|again|exact\s+words?|what\s+were\s+the\s+terms|how\s+much|price|cost|rate|rates)\b",
                    positive_text,
                    re.IGNORECASE,
                )
            )
            status_followup_ask = bool(
                re.search(
                    r"\b(?:still|holding|any\s+news|update|changed|happened|heard|lately|now|yet)\b",
                    positive_text,
                    re.IGNORECASE,
                )
            )
            is_opening_pitch = any(
                ph in str(first.get("says") or "").lower()
                for ph in (
                    "thinking of putting my name down",
                    "day shifts on the concourse pay",
                    "nine weeks out,",
                )
            )
            if (
                first.get("ever_said")
                and not first.get("reveals_unlearned")
                and not str(first.get("key") or "").startswith("act:")
                and not explicit_repeat_ask
                and (status_followup_ask or is_opening_pitch)
            ):
                repeat_triggered = True
                already_told_earlier = True
                outcome = "repeated"
            else:
                first_says = _filter_refused_offer_sentences(
                    first["says"], effective_refusals, unrefused_offers, refusal_reply_for_person(npc)
                )
                selected_topics.append({**first, "says": first_says})
                delivered_topic_keys.append(first["key"])
                outcome = "answered"

                if multi_question and len(unrepeated) > 1:
                    first_trigs = set(first["matched_triggers"])
                    for cand in unrepeated[1:]:
                        if cand["says"] == first["says"]:
                            continue
                        if cand.get("ever_said") and not cand.get("reveals_unlearned"):
                            continue
                        # Only add a 2nd topic if it's substantive (not generic 'you'/'self') and answers a distinct keyword
                        cand_subst = [t for t in cand["matched_triggers"] if t not in _GENERIC_TRIGGERS]
                        distinct_trigs = [t for t in cand_subst if t not in first_trigs]
                        if distinct_trigs and cand["score"] >= 10:
                            cand_says = _filter_refused_offer_sentences(
                                cand["says"], effective_refusals, unrefused_offers, refusal_reply_for_person(npc)
                            )
                            selected_topics.append({**cand, "says": cand_says})
                            delivered_topic_keys.append(cand["key"])
                            break
        elif eligible:
            # Part 3: Repeating is judged by SUBJECT, not by person.
            # Only treat as a repeat if the new question is genuinely about the same subject already answered!
            if newly_refused:
                outcome = "offer_declined"
            elif work_asked and unrefused_offers and not any(
                _is_same_subject_repeat(
                    new_subject_tokens,
                    prior_subjects_by_key.get(t["key"], []),
                    t["matched_triggers"],
                )
                for t in eligible
            ):
                # Player asked specifically about an unrefused offer (e.g. "What about a counter shift?")
                # after the general multi-offer pitch was already given.
                matched_offers = [
                    o
                    for o in unrefused_offers
                    if any(
                        tok in (o["title"].lower() + " " + o["kind"].lower())
                        for tok in new_subject_tokens
                        if len(tok) >= 4
                    )
                ]
                shown_offers = matched_offers or unrefused_offers[:2]
                bits = [f"{o['title']} ({o['pay']} scrip, {o['duration_hours']}h)" for o in shown_offers]
                selected_topics.append(
                    {
                        "says": "Still open here: " + "; ".join(bits) + ".",
                        "reveals": None,
                        "kind": "offers",
                    }
                )
                outcome = "answered"
            else:
                same_subject = any(
                    _is_same_subject_repeat(
                        new_subject_tokens,
                        prior_subjects_by_key.get(t["key"], []),
                        t["matched_triggers"],
                    )
                    for t in eligible
                )
                if same_subject:
                    repeat_triggered = True
                    outcome = "repeated"
                else:
                    outcome = "no_answer"
        elif newly_refused:
            if work_asked and unrefused_offers:
                bits = [f"{o['title']} ({o['pay']} scrip, {o['duration_hours']}h)" for o in unrefused_offers[:2]]
                selected_topics.append(
                    {
                        "says": f"{refusal_reply_for_person(npc)} Still open here: " + "; ".join(bits) + ".",
                        "reveals": None,
                        "kind": "refusal",
                    }
                )
                outcome = "answered"
            else:
                outcome = "offer_declined"
        elif work_asked and unrefused_offers:
            bits = [f"{o['title']} ({o['pay']} scrip, {o['duration_hours']}h)" for o in unrefused_offers[:3]]
            offers_sig = hashlib.sha256("|".join(f"{o['id']}:{o['pay']}" for o in unrefused_offers[:3]).encode("utf-8")).hexdigest()[:10]
            offers_key = f"offers:{offers_sig}"
            if offers_key in already_said_keys:
                repeat_triggered = True
                outcome = "repeated"
            else:
                selected_topics.append(
                    {
                        "says": "Here is what I have open right now: " + "; ".join(bits) + ".",
                        "reveals": None,
                        "kind": "offers",
                    }
                )
                delivered_topic_keys.append(offers_key)
                outcome = "answered"

    # 5b. Fourteenth additions lookup order when own topics did not answer:
    #     explicit request -> common knowledge (coloured by who they are) -> resident life -> no_answer.
    surfaced_request: dict[str, Any] | None = None
    met_ids_now = met_person_ids(conn, player_row["id"])
    proactive_req = _pick_proactive_request(
        conn, npc, player_id=str(player_row["id"]), place_id=player_row["location_id"], sim_time=sim_time
    )

    if not pure_greeting and not small_talk and not newly_refused and positive_text:
        req_hit = _match_person_request(
            conn,
            npc,
            player_id=str(player_row["id"]),
            place_id=player_row["location_id"],
            sim_time=sim_time,
            positive_text=positive_text,
        )
        req_overlap = (
            _extract_subject_tokens(positive_text)
            & _extract_subject_tokens(
                f"{req_hit[0].get('title', '')} {req_hit[0].get('pitch', '')} {req_hit[0].get('scene_cue', '')}"
            )
            if req_hit is not None
            else set()
        )
        req_should_take = req_hit is not None and (
            outcome == "no_answer"
            or (
                outcome == "answered"
                and len(selected_topics) == 1
                and (
                    req_hit[1] is not None
                    or not selected_topics[0].get("reveals_unlearned")
                )
                and (
                    len(req_overlap) >= 2
                    or (bool(_REQUEST_ASK_RE.search(positive_text)) and len(req_overlap) >= 1)
                )
            )
        )
        if req_should_take and req_hit is not None:
            rd, st = req_hit
            rid = str(rd["id"])
            req_status = st["status"] if st is not None else "raised"
            req_key = f"req:{rid}:{req_status}"
            if req_key in already_said_keys:
                if outcome == "no_answer":
                    repeat_triggered = True
                    outcome = "repeated"
                surfaced_request = _format_request_for_talk(rd, req_status)
            elif st is not None and st["status"] in TERMINAL_REQUEST_STATUSES:
                if req_key in ever_said_keys and not _REQUEST_ASK_RE.search(positive_text):
                    if outcome == "no_answer":
                        repeat_triggered = True
                        already_told_earlier = True
                        outcome = "repeated"
                    surfaced_request = _format_request_for_talk(rd, st["status"])
                else:
                    remembered_line = st.get("outcome_text") or f"We already settled that ({st['status']})."
                    selected_topics = [{"says": remembered_line, "reveals": None, "kind": "request_memory"}]
                    delivered_topic_keys = [req_key]
                    surfaced_request = _format_request_for_talk(rd, st["status"])
                    outcome = "answered"
            else:
                if st is None:
                    event_log.append(
                        sim_time=sim_time,
                        event_type="person_request_raised",
                        actor_id=str(npc["id"]),
                        location_id=player_row["location_id"],
                        visibility="public",
                        payload={"request_id": rid, "person_id": str(npc["id"]), "player_id": str(player_row["id"])},
                    )
                pitch = str(rd.get("pitch") or "").strip()
                ask_q = str(rd.get("ask_player") or "").strip()
                line = f"{pitch} {ask_q}".strip() if ask_q else pitch
                selected_topics = [{"says": line, "reveals": None, "kind": "request"}]
                delivered_topic_keys = [req_key]
                surfaced_request = _format_request_for_talk(rd, st["status"] if st is not None else "raised")
                outcome = "answered"

    # If an own topic only matched a weak non-revealing single word (e.g. "air" inside "2140s Air Strike")
    # while a public common-knowledge entry has a multi-word or much stronger match (e.g. "air strike" + "2140s"),
    # let the specific common-knowledge answer win instead of a loose keyword brush-past.
    if (
        outcome == "answered"
        and not pure_greeting
        and not small_talk
        and not newly_refused
        and positive_text
        and len(selected_topics) == 1
        and selected_topics[0].get("reveals") is None
        and not str(selected_topics[0].get("key") or "").startswith(("act:", "common:", "life:"))
    ):
        own_t = selected_topics[0]
        own_trigs = own_t.get("matched_triggers") or []
        own_has_multiword = any(" " in str(t) for t in own_trigs)
        own_stems: set[str] = set()
        for t in own_trigs:
            tn = str(t).strip().lower().replace("-", " ").replace("_", " ")
            if len(tn) >= 4 and tn.endswith("ies"):
                own_stems.add(tn[:-3] + "y")
            elif len(tn) >= 4 and tn.endswith("s") and " " not in tn:
                own_stems.add(tn[:-1])
            else:
                own_stems.add(tn)
        if not own_has_multiword and len(own_stems) <= 1:
            cm_override = _match_common_knowledge(
                conn,
                npc,
                positive_text=positive_text,
                raw_topic=topic,
                norm_act=norm_act,
                player_id=str(player_row["id"]),
                sim_time=sim_time,
            )
            if cm_override is not None:
                cm_has_multiword = any(" " in str(t) for t in cm_override["matched_triggers"])
                if (cm_has_multiword or len(cm_override["matched_triggers"]) >= 2) and cm_override["score"] > int(own_t.get("score") or 0):
                    cm_key = cm_override["key"]
                    if cm_key not in already_said_keys:
                        selected_topics = [cm_override]
                        delivered_topic_keys = [cm_key]

    # If the player explicitly asks for gossip/rumours, check the resident's own `life.gossip`
    # before `common_knowledge` so an incidental place word like "the docks" does not drown out gossip.
    if (
        outcome == "no_answer"
        and not pure_greeting
        and not small_talk
        and not newly_refused
        and positive_text
        and re.search(r"\b(?:gossip|rumour|rumor|rumours|rumors)\b", positive_text, re.IGNORECASE)
    ):
        gossip_hit = _match_person_life(
            conn,
            npc,
            player_id=player_row["id"],
            met_ids=met_ids_now,
            positive_text=positive_text,
            raw_topic=topic,
            already_said_keys=already_said_keys,
        )
        if gossip_hit is not None and gossip_hit.get("kind") == "life_gossip":
            if gossip_hit.get("already_said"):
                repeat_triggered = True
                outcome = "repeated"
            else:
                selected_topics.append(gossip_hit)
                delivered_topic_keys.append(gossip_hit["key"])
                outcome = "answered"

    if not pure_greeting and not small_talk and not newly_refused and positive_text:
        only_generic_self = bool(selected_topics) and all(
            str(t.get("key") or "").startswith("topic:")
            and any(w in (t.get("matched_triggers") or []) for w in ("self", "work", "salvage", "second thought", "broker", "places", "yard", "repair yard"))
            for t in selected_topics
        )
        if outcome == "no_answer" or only_generic_self:
            from methuselah.skills import apprenticeship_talk_context

            appr_hit = apprenticeship_talk_context(
                conn,
                npc,
                player_row,
                positive_text,
                sim_time,
            )
            if appr_hit is not None:
                akey = f"apprentice:{appr_hit['subject']}"
                if outcome != "no_answer":
                    selected_topics = []
                    delivered_topic_keys = []
                if akey not in delivered_topic_keys:
                    selected_topics.append({
                        "key": akey,
                        "kind": "apprenticeship",
                        "says": appr_hit["says"],
                        "conveys": appr_hit["conveys"],
                        "matched_triggers": [appr_hit["subject"]],
                        "score": 12,
                    })
                    delivered_topic_keys.append(akey)
                    outcome = "answered"

        if outcome == "no_answer" or only_generic_self:
            from methuselah.salvage import salvage_talk_context

            salv_hit = salvage_talk_context(
                conn,
                str(npc["id"]),
                str(player_row["id"]),
                positive_text,
                sim_time,
            )
            if salv_hit is not None:
                skey = f"salvage:{salv_hit['subject']}"
                if outcome != "no_answer" and (
                    salv_hit["subject"].startswith("wreck:")
                    or salv_hit["subject"] in ("water-market", "salvage-crew", "salvage-yard", "salvage-exchange")
                ):
                    selected_topics = []
                    delivered_topic_keys = []
                if skey not in delivered_topic_keys:
                    selected_topics.append({
                        "key": skey,
                        "kind": "salvage",
                        "says": salv_hit["says"],
                        "conveys": salv_hit["conveys"],
                        "matched_triggers": [salv_hit["subject"]],
                        "score": 12,
                    })
                    delivered_topic_keys.append(skey)
                    outcome = "answered"

    if outcome == "no_answer" and not pure_greeting and not small_talk and not newly_refused and positive_text:
        cm_hit = _match_common_knowledge(
            conn,
            npc,
            positive_text=positive_text,
            raw_topic=topic,
            norm_act=norm_act,
            player_id=str(player_row["id"]),
            sim_time=sim_time,
        )
        if cm_hit is not None:
            cm_key = cm_hit["key"]
            if cm_key in already_said_keys and _is_same_subject_repeat(
                new_subject_tokens,
                prior_subjects_by_key.get(cm_key, []),
                cm_hit["matched_triggers"],
            ):
                repeat_triggered = True
                outcome = "repeated"
            else:
                selected_topics.append(cm_hit)
                delivered_topic_keys.append(cm_key)
                outcome = "answered"

    if outcome == "no_answer" and not pure_greeting and not small_talk and not newly_refused and positive_text:
        life_hit = _match_person_life(
            conn,
            npc,
            player_id=player_row["id"],
            met_ids=met_ids_now,
            positive_text=positive_text,
            raw_topic=topic,
            already_said_keys=already_said_keys,
        )
        if life_hit is not None:
            if life_hit.get("already_said") and _is_same_subject_repeat(
                new_subject_tokens,
                prior_subjects_by_key.get(life_hit["key"], []),
                life_hit["matched_triggers"],
            ):
                repeat_triggered = True
                outcome = "repeated"
            else:
                selected_topics.append(life_hit)
                delivered_topic_keys.append(life_hit["key"])
                outcome = "answered"

    # Friendly / personal utterances, comfort / joke acts, or returning on a kept promise must NEVER
    # trigger a flat refusal or cooling-off refusal_beat.
    if outcome == "no_answer" and (
        norm_act in ("comfort", "joke")
        or kept_return_promises
        or _is_friendly_or_personal_utterance(positive_text, norm_act)
    ):
        if norm_act in ("comfort", "joke"):
            _small_social_trust_bump(
                conn, event_log, npc=npc, player_id=str(player_row["id"]),
                place_id=player_row["location_id"], sim_time=sim_time, act=norm_act,
            )
        outcome = "social_moment"

    # Auto-record player's answer if this resident previously asked them a question from a raised request
    if not pure_greeting and positive_text:
        answered_qs = {a["question"] for a in person_remembered_answers(conn, str(npc["id"]))}
        req_states_now = person_request_states(conn, str(npc["id"]))
        for rd in person_requests_defs(npc):
            rid = str(rd["id"])
            if rid not in req_states_now:
                continue
            ask_q = str(rd.get("ask_player") or "").strip()
            if not ask_q or ask_q in answered_qs:
                continue
            q_toks = _extract_subject_tokens(ask_q)
            ans_lead = bool(re.match(r"^\s*(?:yes|yeah|yep|no|nope|never|once|i\s+(?:have|did|never|used|grew|came|was))\b", positive_text, re.IGNORECASE))
            if ans_lead or (q_toks and (q_toks & new_subject_tokens)):
                event_log.append(
                    sim_time=sim_time,
                    event_type="player_question_answered",
                    actor_id=player_row["id"],
                    location_id=player_row["location_id"],
                    visibility="public",
                    payload={
                        "person_id": str(npc["id"]),
                        "player_id": str(player_row["id"]),
                        "request_id": rid,
                        "question": ask_q,
                        "answer": encode_stored_detail(positive_text[:300]),
                    },
                )
                break

    # Surface one queued bystander remark (once per resident, in their own voice)
    thread_remark = consume_thread_remark(
        conn,
        event_log,
        npc_id=str(npc["id"]),
        player_id=str(player_row["id"]),
        topic=positive_text,
        sim_time=sim_time,
        place_id=player_row["location_id"],
    )
    if thread_remark:
        selected_topics.append({"says": thread_remark, "reveals": None, "kind": "thread_remark"})
        if outcome == "no_answer":
            outcome = "answered"

    # Proactively surface an active personal request on greeting, answered talk, small talk, or warm social moments
    if surfaced_request is None and proactive_req is not None and outcome in ("greeting", "answered", "small_talk", "social_moment"):
        rd, st = proactive_req
        rid = str(rd["id"])
        if st is None and (pure_greeting or already_met):
            event_log.append(
                sim_time=sim_time,
                event_type="person_request_raised",
                actor_id=str(npc["id"]),
                location_id=player_row["location_id"],
                visibility="public",
                payload={"request_id": rid, "person_id": str(npc["id"]), "player_id": str(player_row["id"])},
            )
            surfaced_request = _format_request_for_talk(rd, "raised")
        elif st is not None:
            surfaced_request = _format_request_for_talk(rd, st["status"])

    # 6. Record learned facts from selected topics AND relevant willing `knows` claims
    shared_full: list[dict[str, Any]] = []
    seen_facts: set[str] = set()

    def _record_shared_fact(
        fid: str,
        npc_cl: dict[str, Any] | None,
        *,
        conveys: str | None = None,
    ) -> None:
        if fid in seen_facts:
            return
        f_row = conn.execute("SELECT about_json, summary, is_true FROM facts WHERE id = ?", (fid,)).fetchone()
        if f_row is None:
            return
        keep_priv = bool(npc_cl["keep_source_private"]) if npc_cl else False
        conveys_text = str(conveys or "").strip()
        belief_bool = npc_cl["belief_bool"] if npc_cl else bool(f_row["is_true"])
        if conveys_text:
            belief_val: Any = conveys_text
        else:
            belief_val = (
                npc_cl["belief_bool"]
                if (npc_cl and npc_cl["belief_bool"] is not None)
                else (npc_cl["belief"] if npc_cl else None)
            )
        if person_knows(conn, npc["id"], fid):
            grant_claim(
                conn,
                event_log,
                sim_time=sim_time,
                person_id=player_row["id"],
                fact_id=fid,
                source_type="told_by",
                source_person_id=npc["id"],
                belief=belief_val,
                keep_source_private=keep_priv,
                visibility="private",
                location_id=player_row["location_id"],
            )
        else:
            grant_claim(
                conn,
                event_log,
                sim_time=sim_time,
                person_id=player_row["id"],
                fact_id=fid,
                source_type=f"conversation:{npc['id']}",
                belief=belief_val,
                keep_source_private=keep_priv,
                visibility="private",
                location_id=player_row["location_id"],
            )
        seen_facts.add(fid)
        mark_lead_pointed(f"fact:{fid}")
        for about_id in json.loads(f_row["about_json"]):
            mark_lead_pointed(f"about:{about_id}")
        raw_stmt = conveys_text or (str(npc_cl["belief"]) if npc_cl else str(f_row["summary"]))
        spoken_stmt = conveys_text if conveys_text else spoken_belief_statement(raw_stmt, belief_bool, str(npc["name"]))
        note_ref = fact_note_ref(conn, fid)
        shared_full.append(
            {
                "fact": fid,
                "note": note_ref,
                "statement": spoken_stmt,
                "raw_belief": raw_stmt,
                "from": npc["name"],
                "keep_source_private": keep_priv,
            }
        )

    for st_topic in selected_topics:
        rev = st_topic.get("reveals")
        if rev:
            fid = str(rev)
            npc_cl = claims_by_fact.get(fid, [None])[-1]
            _record_shared_fact(fid, npc_cl, conveys=st_topic.get("conveys"))

    held_back_claims: list[dict[str, Any]] = []
    for cl in reversed(claims):
        fid = cl["fact_id"]
        if fid in seen_facts:
            continue
        # Never echo back a fact that this NPC only learned from the player themselves!
        if cl.get("source_type") == "told_by" and cl.get("source_person_id") == player_row["id"]:
            other_non_player_sources = [
                c for c in claims_by_fact.get(fid, [])
                if not (c.get("source_type") == "told_by" and c.get("source_person_id") == player_row["id"])
            ]
            if not other_non_player_sources:
                continue
        if fid in gated_topic_facts:
            matching_gated = next((g for g in gated_topics if g.get("reveals") == fid), None)
            why_str = matching_gated["why"] if matching_gated else "guarded by an unmet topic condition"
            held_back_claims.append(
                {
                    "fact": fid,
                    "statement": cl["belief"],
                    "keep_source_private": bool(cl["keep_source_private"]),
                    "reason": "guarded_by_topic",
                    "why": why_str,
                }
            )
            continue

        # When a resident has authored topics, shared notes must come strictly from
        # what their spoken topic actually conveyed—never from silently dumping raw
        # `knows` entries that were not spoken on this turn.
        if raw_topics:
            held_back_claims.append(
                {
                    "fact": fid,
                    "statement": cl["belief"],
                    "keep_source_private": bool(cl["keep_source_private"]),
                    "reason": "not_spoken_in_topic",
                    "why": "no spoken topic conveyed this claim on this turn",
                }
            )
            continue

        ok_disclose, disclose_reason = can_person_disclose_fact(
            conn,
            npc["id"],
            player_row["id"],
            fid,
            asked_topic=topic,
        )
        if not ok_disclose:
            held_back_claims.append(
                {
                    "fact": fid,
                    "statement": cl["belief"],
                    "keep_source_private": bool(cl["keep_source_private"]),
                    "willing_when": cl["willing_when"],
                    "reason": disclose_reason,
                    "why": explain_unmet_conditions(
                        cl["willing_when"],
                        conn=conn,
                        npc_id=npc["id"],
                        player_id=player_row["id"],
                        asked_topic=topic,
                    ),
                }
            )
            continue

        # Never dump `always` claims on greetings, small talk, or unrelated topics!
        if pure_greeting or small_talk:
            held_back_claims.append(
                {
                    "fact": fid,
                    "statement": cl["belief"],
                    "keep_source_private": bool(cl["keep_source_private"]),
                    "reason": "not_asked_greeting",
                    "why": "not volunteered during a plain greeting or small talk",
                }
            )
            continue

        if _is_always_willing(cl["willing_when"]):
            if not _claim_relevant_to_utterance(conn, cl, positive_text, topic):
                held_back_claims.append(
                    {
                        "fact": fid,
                        "statement": cl["belief"],
                        "keep_source_private": bool(cl["keep_source_private"]),
                        "reason": "off_topic",
                        "why": "player did not ask about this subject",
                    }
                )
                continue
        elif fid in topic_owned_facts and raw_topics and not _claim_relevant_to_utterance(conn, cl, positive_text, topic):
            # If the NPC has a topic specifically owning this fact and that topic didn't match, don't blurt it off-topic
            held_back_claims.append(
                {
                    "fact": fid,
                    "statement": cl["belief"],
                    "keep_source_private": bool(cl["keep_source_private"]),
                    "reason": "off_topic",
                    "why": "owned by a topic that was not selected",
                }
            )
            continue

        _record_shared_fact(fid, cl)

    # Also note suppressed-by-refusal topics in storyteller holding_back
    for mt in all_matching_topics:
        if mt["suppressed_by_refusal"]:
            held_back_claims.append(
                {
                    "fact": mt["reveals"],
                    "statement": mt["says"],
                    "reason": "refused_by_player",
                    "why": f"player previously refused this offer ({', '.join(sorted(effective_refusals))})",
                }
            )

    # 7. Determine refusal/deflection state (Part 5) and append event-sourced `dialogue_talked`
    if shared_full and outcome == "no_answer":
        outcome = "answered"

    _DEFLECTION_SAYS_RE = re.compile(
        r"\b(?:docket\s+number|behind\s+the\s+counter|not\s+with\s+me|don'?t\s+know\s+(?:you|what\s+you\s+mean)|"
        r"go\s+ask|ask\s+(?:her|him|the\s+berth)|read\s+them\s+yourself|try\s+the\s+hiring\s+hall|"
        r"hunting\s+gossip|between\s+me\s+and)\b",
        re.IGNORECASE,
    )
    answered_is_deflection = bool(
        outcome == "answered"
        and not shared_full
        and not pure_greeting
        and selected_topics
        and any(_DEFLECTION_SAYS_RE.search(str(t.get("says") or "")) for t in selected_topics)
    )
    is_refusal_turn = outcome in ("no_answer", "repeated") or answered_is_deflection

    refusal_beat: dict[str, Any] | None = None
    if is_refusal_turn:
        prior_refusals = _current_conversation_refusal_count(
            conn,
            player_id=player_row["id"],
            npc_id=str(npc["id"]),
            place_id=player_row["location_id"],
            sim_time=sim_time,
        )
        refusal_beat, pivot_req = _build_refusal_beat(
            conn,
            event_log,
            npc,
            player_id=player_row["id"],
            place_id=player_row["location_id"],
            sim_time=sim_time,
            prior_refusals=prior_refusals,
            proactive_req=proactive_req,
            already_said_keys=already_said_keys | set(delivered_topic_keys),
            standing=str(bond.get("standing") or "acquaintance"),
        )
        if pivot_req is not None:
            surfaced_request = pivot_req
        # Fault 6: record any offered personal life facet (e.g. Wanjiru's tea towel / red-thread rag)
        # in delivered_topics so it is NEVER offered to the narrator again as new!
        if (
            refusal_beat is not None
            and refusal_beat.get("kind") == "offer_subject"
            and refusal_beat.get("subject")
        ):
            life_key = f"life:{refusal_beat['subject']}"
            if life_key not in delivered_topic_keys:
                delivered_topic_keys.append(life_key)

    talk_payload: dict[str, Any] = {
        "person_id": npc["id"],
        "topic": topic,
    }
    if delivered_topic_keys:
        talk_payload["delivered_topics"] = delivered_topic_keys
    if newly_refused:
        talk_payload["refused_offers"] = newly_refused
    if reopened_offers:
        talk_payload["reopened_offers"] = reopened_offers
    if is_refusal_turn:
        talk_payload["was_refusal"] = True

    event_log.append(
        sim_time=sim_time,
        event_type="dialogue_talked",
        actor_id=player_row["id"],
        location_id=player_row["location_id"],
        visibility="public",
        payload=talk_payload,
    )

    # 8. Place context & storyteller direction (Parts 2 & 4: engine decides outcome, storyteller writes line)
    if outcome == "answered" and positive_text:
        mark_lead_pointed(f"topic:{positive_text.lower()}")

    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (player_row["location_id"],)).fetchone()
    exit_rows = conn.execute(
        """
        SELECT r.to_place_id, r.travel_minutes, p.name, p.open_hours_json
        FROM routes r
        JOIN places p ON p.id = r.to_place_id
        WHERE r.from_place_id = ?
        ORDER BY r.travel_minutes ASC, p.id ASC
        """,
        (player_row["location_id"],),
    ).fetchall()
    npc_seen_as = effective_person_seen_as(conn, npc, sim_time)

    no_unsolicited_redirect = outcome in ("small_talk", "quiet_moment", "goodbye", "social_moment", "invite_response", "told")
    include_next_step = is_refusal_turn and not no_unsolicited_redirect
    direction = _build_talk_direction(
        conn,
        npc,
        already_said_keys=already_said_keys | set(delivered_topic_keys),
        positive_text=positive_text,
        current_place_id=player_row["location_id"],
        include_next_step=include_next_step,
        include_rather_talk_about=(not no_unsolicited_redirect),
        bond=bond,
        player_id=str(player_row["id"]),
        sim_time=sim_time,
        already_told_earlier=already_told_earlier,
        suppress_repeat_manner=(outcome != "small_talk"),
    )

    # 9. Auto-complete an active delivery job when talking to the recipient at the destination
    delivery_completed: dict[str, Any] | None = None
    topic_low = topic.lower()
    delivery_words = ("parcel", "deliver", "delivery", "package", "wanjiru", "drop", "here")
    if not topic_low or any(w in topic_low for w in delivery_words):
        deliv_rows = conn.execute(
            """
            SELECT * FROM jobs
            WHERE status = 'active' AND job_kind = 'delivery' AND holder_id = ?
              AND destination_place_id = ?
            ORDER BY created_event_seq ASC
            """,
            (player_row["id"], player_row["location_id"]),
        ).fetchall()
        for djob in deliv_rows:
            if djob["recipient_id"] and djob["recipient_id"] != npc["id"]:
                continue
            if djob["due_at"] and sim_time > djob["due_at"]:
                continue
            pay = int(djob["pay"])
            if pay > 0:
                settle_shift_wages(
                    conn,
                    event_log,
                    job=djob,
                    person_id=str(player_row["id"]),
                    pay=pay,
                    sim_time=sim_time,
                    location_id=str(player_row["location_id"]),
                    kind="delivery_wage",
                )
            event_log.append(
                sim_time=sim_time,
                event_type="job_worked",
                actor_id=player_row["id"],
                location_id=player_row["location_id"],
                visibility="public",
                payload={"job_id": djob["id"], "hours": 0, "minutes": 0, "pay": pay, "complete_job": True},
            )
            event_log.append(
                sim_time=sim_time,
                event_type="person_job_changed",
                actor_id=player_row["id"],
                visibility="public",
                payload={"person_id": player_row["id"], "title": None, "place_id": None, "pay": 0},
            )
            delivery_completed = {
                "job_id": djob["id"],
                "title": djob["title"],
                "recipient": npc["name"],
                "pay": pay,
            }
            break

    evaluate_all_situations_resolutions(conn, event_log, sim_time=sim_time)

    # 10. Assemble player-safe vs storyteller response
    general: dict[str, Any] = {
        "job": npc["job_title"] or None,
        "seen_as": npc_seen_as,
        "place": {
            "id": place_row["id"],
            "name": place_row["name"],
            "open_hours": format_open_hours(place_row["open_hours_json"]),
            "exits": [
                {"to": er["to_place_id"], "name": er["name"], "minutes": int(er["travel_minutes"])}
                for er in exit_rows
            ],
        }
        if place_row
        else None,
        "offers": unrefused_offers if work_asked else [],
    }
    if storyteller:
        general["activity"] = npc_act

    person_info: dict[str, Any] = {
        "id": npc["id"],
        "ref": npc["opaque_ref"],
        "name": npc["name"],
        "already_met": bool(already_met),
        "appearance": npc["appearance"],
        "seen_as": npc_seen_as,
        "details": person_details_list(conn, str(npc["id"])),
        "remembered_answers": [
            {"question": a["question"], "answer": a["answer"]}
            for a in person_remembered_answers(conn, str(npc["id"]))
        ],
    }
    from methuselah.recap import extract_agreed_talk_plans
    npc_plans = extract_agreed_talk_plans(conn, str(player_row["id"]), person_id=str(npc["id"]))
    if npc_plans:
        person_info["agreed_plans"] = npc_plans
    if storyteller:
        person_info["activity"] = npc_act

    if storyteller:
        topics_out = [
            {
                "says": t["says"],
                "reveals": t["reveals"],
                "score": t["score"],
                "already_said": t["already_said"],
                "suppressed_by_refusal": t["suppressed_by_refusal"],
                "matched_triggers": t["matched_triggers"],
            }
            for t in all_matching_topics
        ]
        if not topics_out and selected_topics:
            topics_out = [{"says": t["says"], "reveals": t.get("reveals")} for t in selected_topics]
        shared_out = [
            {
                "fact": s["fact"],
                "note": s["note"],
                "statement": s["statement"],
                "from": s["from"],
                "keep_source_private": s["keep_source_private"],
            }
            for s in shared_full
        ]
    else:
        # Player-facing: NO fact IDs, NO truth values, NO 'Believes false', uniform shape
        # whether the resident answered a topic, refused/deflected, or knew nothing about it.
        # For `no_answer`, `repeated`, and `offer_declined`, `topics` stays [] so the storyteller
        # writes a fresh line from `direction` instead of repeating a canned engine template.
        topics_out = [{"says": t["says"]} for t in selected_topics]
        shared_out = [
            {
                "note": s["note"],
                "statement": s["statement"],
                "from": s["from"],
                "keep_source_private": s["keep_source_private"],
            }
            for s in shared_full
        ]

    # Fifteenth Part 6: When standing reaches friend/confidant, vouch for / introduce the player
    # to someone this resident likes during greetings, social moments, or when friends come up.
    introduced_friend: dict[str, Any] | None = None
    if bond.get("standing") in ("friend", "confidant") and (
        outcome in ("greeting", "social_moment", "small_talk", "quiet_moment")
        or bool(_OPINION_GENERAL_RE.search(positive_text or ""))
        or bool(re.search(r"\b(?:introduce|vouch|meet\s+your|who\s+else)\b", positive_text or "", re.IGNORECASE))
    ):
        introduced_friend = maybe_vouch_or_introduce_friend(
            conn,
            event_log,
            npc=npc,
            player_id=str(player_row["id"]),
            place_id=player_row["location_id"],
            sim_time=sim_time,
            standing=str(bond["standing"]),
            mark_person_met=mark_person_met,
        )

    # Eighteenth additions: surface resident's closeness-filtered life turn when asked how they
    # have been (or when an acquaintance/friend brings up something active during warm talk).
    asked_how_been = is_how_have_you_been_query(positive_text, norm_act)
    life_turn_view: dict[str, Any] | None = None
    if asked_how_been or outcome in ("small_talk", "social_moment", "greeting", "quiet_moment"):
        cand_life = project_life_for_viewer(
            conn,
            str(player_row["id"]),
            npc,
            sim_time,
            include_recent=asked_how_been,
        )
        if cand_life is not None:
            if asked_how_been:
                life_turn_view = cand_life
                if outcome in ("no_answer", "small_talk") and not selected_topics:
                    outcome = "life_update"
                    refusal_beat = None
                if cand_life.get("turn_id"):
                    record_life_turn_shared(
                        conn,
                        event_log,
                        player_id=str(player_row["id"]),
                        npc_id=str(npc["id"]),
                        turn_id=str(cand_life["turn_id"]),
                        closeness_tier=str(cand_life.get("closeness") or "stranger"),
                        sim_time=sim_time,
                        place_id=player_row["location_id"],
                    )
            elif cand_life.get("closeness") in ("acquaintance", "friend") and not cand_life.get("already_shared"):
                life_turn_view = cand_life
                if cand_life.get("turn_id"):
                    record_life_turn_shared(
                        conn,
                        event_log,
                        player_id=str(player_row["id"]),
                        npc_id=str(npc["id"]),
                        turn_id=str(cand_life["turn_id"]),
                        closeness_tier=str(cand_life.get("closeness") or "acquaintance"),
                        sim_time=sim_time,
                        place_id=player_row["location_id"],
                    )

    resp: dict[str, Any] = {
        "person": person_info,
        "topic": topic,
        "act": norm_act,
        "outcome": outcome,
        "direction": direction,
        "bond": bond,
        "free": list(SAFE_INVENTION_SUBJECTS),
        "request": surfaced_request,
        "refusal_beat": refusal_beat,
        "told": told_items,
        "topics": topics_out,
        "shared": shared_out,
        "notes": shared_out,
        "general": general,
        "time": sim_time,
    }
    if life_turn_view is not None:
        resp["life_turn"] = life_turn_view
    if kept_return_promises:
        resp["kept_promises"] = kept_return_promises
    if introduced_friend is not None:
        resp["introduced"] = introduced_friend
    if invite_result is not None:
        resp["invite_result"] = invite_result
    if storyteller and repeat_triggered:
        resp["repeated"] = True
    if woken_info is not None:
        resp["woken"] = woken_info
    if delivery_completed is not None:
        resp["delivery_completed"] = delivery_completed

    # Surface active paused/in-progress shift terms when talking at the workplace (especially to the boss)
    active_shift_row = conn.execute(
        """
        SELECT * FROM jobs
        WHERE status = 'active' AND job_kind = 'shift' AND holder_id = ? AND location_id = ?
        ORDER BY created_event_seq ASC LIMIT 1
        """,
        (str(player_row["id"]), str(player_row["location_id"])),
    ).fetchone()
    if active_shift_row is not None:
        from methuselah.clock import format_human_time
        from methuselah.time_flow import _fmt_minutes_human, shift_early_leave_terms

        sh_terms = shift_early_leave_terms(conn, active_shift_row, str(player_row["id"]), sim_time)
        if sh_terms["remaining_minutes"] > 0:
            rem_txt = _fmt_minutes_human(sh_terms["remaining_minutes"])
            if sh_terms["partial_pay_allowed"] and sh_terms["partial_pay_if_leave_now"] > 0:
                leave_txt = (
                    f"leaving now pays {sh_terms['partial_pay_if_leave_now']} scrip for "
                    f"{sh_terms['completed_hours']}h worked instead of {sh_terms['full_pay']} scrip"
                )
            elif sh_terms["partial_pay_allowed"]:
                leave_txt = f"leaving before a full hour pays 0 scrip instead of {sh_terms['full_pay']} scrip"
            else:
                meal_txt = " and the hot meal" if sh_terms["includes_meal"] else ""
                leave_txt = f"leaving now forfeits all {sh_terms['full_pay']} scrip{meal_txt} (no partial pay)"
            resp["active_shift"] = {
                "job_id": sh_terms["job_id"],
                "title": sh_terms["title"],
                "employer_is_speaker": str(npc["id"]) == sh_terms["employer_id"],
                "minutes_worked": sh_terms["worked_minutes"],
                "minutes_remaining": sh_terms["remaining_minutes"],
                "ends_at": sh_terms["ends_at"],
                "full_pay": sh_terms["full_pay"],
                "partial_pay_allowed": sh_terms["partial_pay_allowed"],
                "partial_pay_if_leave_now": sh_terms["partial_pay_if_leave_now"],
                "includes_meal": sh_terms["includes_meal"],
                "reminder": (
                    f"{sh_terms['title']} is still in progress with {rem_txt} remaining "
                    f"(ends at {format_human_time(sh_terms['ends_at'])}); {leave_txt}."
                ),
            }
    if storyteller:
        rel_row = conn.execute(
            "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
            (npc["id"], player_row["id"]),
        ).fetchone()
        resp["storyteller_only"] = {
            "all_matching_topics": [
                {
                    "says": t["says"],
                    "reveals": t["reveals"],
                    "score": t["score"],
                    "already_said": t["already_said"],
                    "suppressed_by_refusal": t["suppressed_by_refusal"],
                    "matched_triggers": t["matched_triggers"],
                }
                for t in all_matching_topics
            ],
            "holding_back": held_back_claims,
            "gated_topics": gated_topics,
            "refused_offers": sorted(effective_refusals),
            "already_said": sorted(already_said_keys),
            "available_offers": all_offers,
            "wants": json.loads(npc["wants_json"] or "[]"),
            "trust_toward_player": int(rel_row["trust"]) if rel_row else 0,
        }
    return filter_talk_response(resp, storyteller=storyteller)

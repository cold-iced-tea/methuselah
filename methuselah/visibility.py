"""Centralized viewer-filtering and secrecy boundary for all player-facing Methuselah commands.

Every player-facing read, lookup, projection, and refusal passes through this module so that:
- A player sees only their own money, contracts, promises, proposals, and conversations,
  public notices/movements, and facts they have personally learned (never unlearned hidden
  facts, private contract terms, other residents' accounts, or storyteller-only notes).
- Pre-lookup filtering ensures hidden/private IDs and unknown IDs yield identical refusals.
- Switching characters after death cleanly scopes all memory, promises, conversations,
  contracts, and money to the new viewer.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
import re
import sqlite3
from typing import Any

from methuselah.knowledge import (
    canonical_source_key,
    fact_note_ref,
    get_attribute,
    person_claims,
    person_knows,
    player_visible_fact_ids,
    player_visible_fact_lookup,
    resolve_visible_fact_id,
)
from methuselah.ledger import account_balance, verify_ledger
from methuselah.operations import RefusalError
from methuselah.refs import (
    format_belief_for_player,
    load_people_projection_cache,
    resolve_person_tokens,
    resolve_person_tokens_in_text,
    unprotect_player_text,
)
from methuselah.situations import (
    _extract_unlearned_target_facts,
    _required_facts_for_action,
    evaluate_action_conditions,
    evaluate_all_conditions,
    evaluate_willing_when_conditions,
    find_situation_action,
    is_lead_action,
    is_lead_pointed,
    list_available_actions,
    render_prose,
    resolve_ref,
)
from methuselah.world import (
    effective_person_location,
    effective_person_seen_as,
    format_open_hours,
    get_meta,
    people_at_place,
    shortest_path,
)

# ---------- Sealed Campaign Guards (Eleventh additions) ----------

SEALED_STORYTELLER_REFUSAL = (
    "This save is sealed; storyteller views are disabled until the campaign is unsealed."
)


def is_save_sealed(conn: sqlite3.Connection) -> bool:
    """Return True if this save was created with `new --sealed` and has not been unsealed."""
    try:
        return get_meta(conn, "sealed", "0") == "1"
    except sqlite3.Error:
        return False


def require_unsealed_for_storyteller(conn: sqlite3.Connection, *, storyteller: bool) -> None:
    """Refuse any `--storyteller` view on a sealed save with a plain reason naming no secret."""
    if storyteller and is_save_sealed(conn):
        raise RefusalError(SEALED_STORYTELLER_REFUSAL)


def sanitize_maintenance_error(message: str, *, sealed: bool = False) -> str:
    """Summarize a check/rebuild/backup error on a sealed save without naming hidden people, facts, or situations."""
    if not sealed:
        return message
    low = str(message or "").lower()
    if "no events table" in low or "no campaign_created" in low:
        return "Save file is missing required campaign data."
    if "destination must be" in low or "destination must differ" in low:
        return str(message)
    if "integrity check failed" in low or "chain" in low or "hash" in low or "tamper" in low:
        return "Event log integrity check failed; save left untouched."
    if "replay failed" in low:
        return "Rebuild replay failed; save left untouched."
    if "validation failed" in low or "ledger" in low or "knowledge" in low or "provenance" in low:
        return "Rebuild validation failed (internal consistency error); save left untouched."
    return "Maintenance check failed on this sealed save; save left untouched."


def view_rebuild_result(full_result: dict[str, Any], *, sealed: bool = False) -> dict[str, Any]:
    """Strip raw event counts from rebuild output on a sealed save."""
    if not sealed:
        return full_result
    out: dict[str, Any] = {"ok": bool(full_result.get("ok"))}
    if not out["ok"]:
        out["problem"] = "Rebuild failed due to an integrity error."
    return out


def view_backup_result(full_result: dict[str, Any], *, sealed: bool = False) -> dict[str, Any]:
    """Strip raw event and WAL frame counts from backup output on a sealed save."""
    if not sealed:
        return full_result
    out: dict[str, Any] = {
        "source": full_result.get("source"),
        "destination": full_result.get("destination"),
        "checkpoint_busy": bool(full_result.get("checkpoint_busy", False)),
    }
    if full_result.get("warning"):
        out["warning"] = full_result["warning"]
    return out


# ---------- Unified Payee Policy (Fourth Review Finding 5) ----------

RESERVED_PAYEE_PREFIXES = ("hold:", "escrow:", "system:", "civic:", "external:", "credit:", "world-")
RESERVED_PAYEE_NAMES = frozenset({"world-treasury", "treasury", "public-auction"})
RESERVED_ACCOUNT_OWNER_TYPES = frozenset({"system", "hold", "escrow"})


def _is_reserved_account_id(account_id: str) -> bool:
    low = account_id.strip().lower()
    return low.startswith(RESERVED_PAYEE_PREFIXES) or low in RESERVED_PAYEE_NAMES


def resolve_and_validate_payee(
    conn: sqlite3.Connection,
    query: str,
    *,
    player_row: sqlite3.Row,
    sim_time: str,
    dead_people: set[str] | None = None,
    at_confirm: bool = False,
    require_present_override: bool | None = None,
) -> tuple[str, sqlite3.Row | None, str, bool]:
    """Single payee policy enforced identically across `pay`, `confirm(pay)`, and `attempt(pay)`.

    Rejects internal/system/hold/escrow/reserved accounts and unintroduced remote residents,
    while allowing payments to living present residents (by ref, phrase, name, or id),
    already-met living residents addressed directly by name/id from anywhere, and
    non-reserved visible entity accounts.

    Returns (account_id, person_row_or_None, safe_target_label, require_present).
    """
    from methuselah.conversation import resolve_person_query

    q = (query or "").strip()
    if not q:
        raise RefusalError("Unknown recipient")
    q_low = q.lower()
    if _is_reserved_account_id(q_low):
        raise RefusalError("Cannot pay a reserved or system account")

    player_id = str(player_row["id"])
    place_id = str(player_row["location_id"])
    met_ids = met_person_ids(conn, player_id)
    dead_set = dead_people or set()

    person: sqlite3.Row | None = None
    acc_id: str | None = None

    # 1. At confirm time we already have a bound account_id; look it up directly first.
    if at_confirm:
        acc_row = conn.execute(
            "SELECT id, owner_type, allow_negative, name FROM accounts WHERE id = ?",
            (q,),
        ).fetchone()
        if acc_row is None:
            raise RefusalError("Unknown recipient")
        acc_id = str(acc_row["id"])
        person = conn.execute("SELECT * FROM people WHERE id = ?", (acc_id,)).fetchone()
    else:
        # 2. At proposal time, resolve people through the unified viewer-safe person resolver first.
        try:
            person = resolve_person_query(
                conn,
                q,
                player_row=player_row,
                sim_time=sim_time,
                prefer_here=True,
            )
            acc_id = str(person["id"])
        except RefusalError as exc:
            # Propagate ambiguity among present people; otherwise fall through to non-person accounts.
            if "could mean more than one person" in str(exc):
                raise
            person = None

        if acc_id is None:
            # Check non-person accounts (rejecting reserved/system/hold/escrow and person accounts)
            exact_acc = conn.execute(
                "SELECT id, owner_type, allow_negative, name FROM accounts WHERE LOWER(id) = ?",
                (q_low,),
            ).fetchone()
            if exact_acc is not None:
                if (
                    _is_reserved_account_id(str(exact_acc["id"]))
                    or str(exact_acc["owner_type"] or "") in RESERVED_ACCOUNT_OWNER_TYPES
                    or bool(exact_acc["allow_negative"])
                ):
                    raise RefusalError("Cannot pay a reserved or system account")
                if str(exact_acc["owner_type"] or "") == "person":
                    raise RefusalError("Unknown recipient")
                acc_id = str(exact_acc["id"])
            else:
                non_person_rows = conn.execute(
                    """
                    SELECT id, owner_type, allow_negative, name FROM accounts
                    WHERE owner_type NOT IN ('person', 'system', 'hold', 'escrow')
                      AND allow_negative = 0
                    ORDER BY id ASC
                    """
                ).fetchall()
                matches = [
                    r
                    for r in non_person_rows
                    if not _is_reserved_account_id(str(r["id"]))
                    and (q_low == str(r["name"]).lower() or q_low in str(r["name"]).lower())
                ]
                if len(matches) == 1:
                    acc_id = str(matches[0]["id"])
                else:
                    raise RefusalError("Unknown recipient")

    assert acc_id is not None
    if acc_id == player_id:
        raise RefusalError("Cannot pay yourself")

    acc_row = conn.execute(
        "SELECT id, owner_type, allow_negative, name FROM accounts WHERE id = ?",
        (acc_id,),
    ).fetchone()
    if acc_row is None:
        raise RefusalError("Unknown recipient")
    if (
        _is_reserved_account_id(acc_id)
        or str(acc_row["owner_type"] or "") in RESERVED_ACCOUNT_OWNER_TYPES
        or bool(acc_row["allow_negative"])
    ):
        raise RefusalError("Cannot pay a reserved or system account")

    if person is not None:
        pid = str(person["id"])
        is_met = pid in met_ids
        if person["status"] != "alive" or pid in dead_set:
            if is_met:
                raise RefusalError(f"{person['name']} cannot receive payment")
            raise RefusalError("Unknown recipient")

        p_loc, _ = effective_person_location(conn, person, sim_time)
        is_here = p_loc == place_id
        named_by_user = q_low in (pid.lower(), str(person["name"]).lower())

        if at_confirm and require_present_override is True:
            if not is_here:
                raise RefusalError(f"{person['name']} is no longer here" if is_met else "Recipient is no longer here")
        elif not is_here:
            # Remote transfer is ONLY allowed to an already-met person named directly (or already bound at confirm)
            if not (is_met and (named_by_user or at_confirm)):
                if is_met:
                    raise RefusalError(f"{person['name']} is not here")
                raise RefusalError("Unknown recipient")

        require_present = not (is_met and (named_by_user or at_confirm))
        target_label = (
            str(person["name"])
            if (is_met or (is_here and named_by_user))
            else str(person["opaque_ref"] or person["appearance"] or "recipient")
        )
        return acc_id, person, target_label, require_present

    # Non-person non-reserved account (e.g., ship or entity): if it is a ship, verify visibility
    if str(acc_row["owner_type"] or "") == "ship":
        srow = conn.execute("SELECT berth_place_id, status FROM ships WHERE id = ?", (acc_id,)).fetchone()
        berthed_here = bool(srow is not None and srow["berth_place_id"] == place_id)
        has_contract = conn.execute(
            "SELECT 1 FROM contracts WHERE subject_id = ? LIMIT 1",
            (acc_id,),
        ).fetchone() is not None
        if not berthed_here and not has_contract and not at_confirm:
            raise RefusalError("Unknown recipient")
    return acc_id, None, str(acc_row["name"] or acc_id), False


# ---------- Claims, Knowledge & Privacy ----------


def safe_source_label(claim: dict[str, Any]) -> str:
    """Return a player-safe source label that never exposes a private source."""
    if claim.get("keep_source_private"):
        # For non-person observations the player only saw/read themselves (documents, notices, witnessed),
        # never dump the raw private source path; for confidential told_by informants, keep 'private source'.
        if str(claim.get("source_type") or "").lower() in ("document", "witnessed", "public", "notice", "trace"):
            return "observed"
        return "private source"
    if claim.get("source_type") == "told_by" and claim.get("source_person_id"):
        return f"told_by:{claim['source_person_id']}"
    return str(claim.get("source_detail") or claim.get("source_type") or "unknown")


def effective_claims_for_viewer(
    conn: sqlite3.Connection,
    viewer_id: str,
    fact_id: str | None = None,
) -> list[dict[str, Any]]:
    """Collapse per-source updates so privacy and belief changes take effect on the latest claim per source.

    Preserves chronological order of each distinct source's latest claim.
    """
    raw = person_claims(conn, viewer_id, fact_id)
    latest_by_source: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for cl in raw:
        st, sd, sp = canonical_source_key(
            cl.get("source_type"),
            cl.get("source_detail"),
            cl.get("source_person_id"),
        )
        src_key = (str(cl["fact_id"]), st, sd, sp)
        latest_by_source[src_key] = cl
    return sorted(latest_by_source.values(), key=lambda c: int(c["id"]))


def _is_pure_subject_ask(cond: Any) -> bool:
    """Return True if a condition only checks asked_about (subject routing), with no trust/knowledge/state gate."""
    if isinstance(cond, dict):
        ctype = cond.get("type")
        if ctype == "asked_about":
            return True
        if ctype == "any":
            subs = cond.get("conds") or []
            return bool(subs) and all(_is_pure_subject_ask(s) for s in subs)
        return False
    if isinstance(cond, list):
        return bool(cond) and all(_is_pure_subject_ask(s) for s in cond)
    if isinstance(cond, str):
        return cond.strip().lower().startswith("topic:")
    return False


def can_person_disclose_fact(
    conn: sqlite3.Connection,
    speaker_id: str,
    listener_id: str,
    fact_id: str,
    *,
    asked_topic: str | None = None,
    is_explicit_action: bool = False,
) -> tuple[bool, str]:
    """Single disclosure predicate deciding whether speaker_id will tell listener_id fact_id.

    Enforced identically across `talk` topics, `talk` fallback claims, and situation `actions`
    whose effects include `learn_fact(source="told_by:<speaker>")` (Finding 13).
    """
    speaker = conn.execute("SELECT id, topics_json FROM people WHERE id = ?", (speaker_id,)).fetchone()
    if speaker is None:
        return False, "unknown speaker"

    claims = person_claims(conn, speaker_id, fact_id)
    if not claims:
        return False, "speaker does not know this fact"

    # 1. If any topic on speaker explicitly governs `reveals == fact_id`, at least one must pass `when`.
    raw_topics = json.loads(speaker["topics_json"] or "[]")
    governing_topics = [t for t in raw_topics if str(t.get("reveals") or "") == fact_id]
    if governing_topics:
        any_topic_open = any(
            evaluate_willing_when_conditions(
                t.get("when", [{"type": "always"}]),
                conn=conn,
                npc_id=speaker_id,
                player_id=listener_id,
                asked_topic=asked_topic,
            )
            for t in governing_topics
        )
        if not any_topic_open:
            return False, "guarded_by_topic"

    # 2. Latest knowledge claim's willing_when (which on recasts also carries the remapped topic guard) must pass.
    latest = claims[-1]
    ww = latest.get("willing_when")
    if ww is not None:
        if is_explicit_action:
            # Invoking an explicit questioning action for this fact satisfies pure subject-routing
            # (`asked_about`-only) clauses, while still strictly enforcing every trust/evidence/state guard.
            if isinstance(ww, list):
                gate_conds = [c for c in ww if not _is_pure_subject_ask(c)]
                if gate_conds and not evaluate_willing_when_conditions(
                    gate_conds,
                    conn=conn,
                    npc_id=speaker_id,
                    player_id=listener_id,
                    asked_topic=asked_topic,
                ):
                    return False, "willing_when_not_met"
            elif not _is_pure_subject_ask(ww):
                if not evaluate_willing_when_conditions(
                    ww,
                    conn=conn,
                    npc_id=speaker_id,
                    player_id=listener_id,
                    asked_topic=asked_topic,
                ):
                    return False, "willing_when_not_met"
        else:
            if not evaluate_willing_when_conditions(
                ww,
                conn=conn,
                npc_id=speaker_id,
                player_id=listener_id,
                asked_topic=asked_topic,
            ):
                return False, "willing_when_not_met"

    return True, ""


def _strip_source_from_relay_text(
    conn: sqlite3.Connection,
    fact_id: str,
    text: str,
    source_person_ids: set[str],
) -> str:
    """Remove source speaker names from relayed claim text when the player tells a fact with reveal_source=False."""
    out = str(text or "").strip()
    if not out or not source_person_ids:
        return out

    # Collect full names and distinct first names for all source speakers (plus private-source holders of this fact)
    names_to_strip: list[str] = []
    for spid in sorted(source_person_ids):
        row = conn.execute("SELECT name FROM people WHERE id = ?", (spid,)).fetchone()
        if row is None or not row["name"]:
            continue
        full = str(row["name"]).strip()
        if full:
            names_to_strip.append(full)
            parts = full.split()
            if len(parts) > 1 and len(parts[0]) >= 3 and parts[0].lower() not in ("captain", "doctor"):
                names_to_strip.append(parts[0])
    # Longest names first so "Dov Amadi" matches before "Dov"
    names_to_strip = sorted(set(names_to_strip), key=len, reverse=True)
    if not names_to_strip:
        return out

    # 1. Strip leading attribution "<Name> said/heard/confirmed/reported/told ... [that]"
    for nm in names_to_strip:
        m = re.match(
            rf"^(?i:{re.escape(nm)})\s+(?:said|heard|confirmed|reported|mentioned|claimed|claims|told\s+\w+)\s+(?:that\s+)?(.+)$",
            out,
        )
        if m:
            rest = m.group(1).strip()
            if rest:
                out = rest[0].upper() + rest[1:]
                break

    # 2. Replace any remaining possessive or bare occurrences of source names (e.g. "Teo watched...", "Dov's recorded readings")
    for nm in names_to_strip:
        out = re.sub(rf"(?i)\b{re.escape(nm)}'s\s+recorded\b", "the recorded", out)
        out = re.sub(rf"(?i)\b{re.escape(nm)}'s\b", "a source's", out)
        def _repl_bare(match: re.Match[str]) -> str:
            prefix = match.string[: match.start()].rstrip()
            return "A source" if (not prefix or prefix[-1] in '.!?"\'\n') else "a source"
        out = re.sub(rf"(?i)\b{re.escape(nm)}\b", _repl_bare, out)

    return out


def latest_belief_for_relay(
    conn: sqlite3.Connection,
    teller_id: str,
    fact_id: str,
    *,
    reveal_source: bool = False,
) -> tuple[Any, str] | None:
    """Return (belief_arg_for_grant_claim, belief_text) from teller's latest claim on fact_id.

    When `reveal_source` is False, strips any source speaker name from the relayed text so
    `tell` never exposes Dov, Teo, or another informant unless the player chose to reveal them.
    """
    claims = person_claims(conn, teller_id, fact_id)
    if not claims:
        return None
    latest = claims[-1]
    raw_text = str(latest["belief"])
    if reveal_source:
        belief_arg = latest["belief_bool"] if latest["belief_bool"] is not None else latest["belief"]
        return belief_arg, raw_text

    source_ids: set[str] = set()
    for cl in claims:
        if cl.get("source_person_id"):
            source_ids.add(str(cl["source_person_id"]))
        st = str(cl.get("source_type") or "")
        if st.startswith("conversation:"):
            source_ids.add(st.split(":", 1)[1].strip())
    # Also strip any resident who holds a confidential (keep_source_private) claim on this fact
    # (for instance Teo's note referring to Dov's confidential readings).
    for priv_row in conn.execute(
        """
        SELECT DISTINCT person_id, source_person_id FROM knowledge_claims
        WHERE fact_id = ? AND keep_source_private = 1
        """,
        (fact_id,),
    ).fetchall():
        if priv_row["person_id"] and priv_row["person_id"] != teller_id:
            source_ids.add(str(priv_row["person_id"]))
        if priv_row["source_person_id"] and priv_row["source_person_id"] != teller_id:
            source_ids.add(str(priv_row["source_person_id"]))

    cleaned = _strip_source_from_relay_text(conn, fact_id, raw_text, source_ids)
    if cleaned != raw_text:
        return cleaned, cleaned
    belief_arg = latest["belief_bool"] if latest["belief_bool"] is not None else latest["belief"]
    return belief_arg, raw_text


def _dedup_viewer_claims_preserve_sources(eff_claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep every distinct source (with its earliest/latest timestamp) in chronological order.

    Private sources stay masked via `safe_source_label` ('private source') and are NEVER
    erased just because a later public source also confirmed the same note.
    """
    kept: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for c in eff_claims:
        src_lbl = safe_source_label(c)
        # Group repeated identical claims from the same speaker/source while keeping distinct sources
        dedup_key = (
            src_lbl,
            str(c.get("source_person_id") or "") if not c.get("keep_source_private") else "__private__",
        )
        if dedup_key in seen_pairs:
            continue
        seen_pairs.add(dedup_key)
        kept.append(c)
    return kept


def known_facts_for_viewer(conn: sqlite3.Connection, viewer_id: str) -> list[dict[str, Any]]:
    """Build player-safe known_facts list for `brief`, preserving every distinct source safely."""
    all_raw = person_claims(conn, viewer_id)
    raw_by_fact: dict[str, list[dict[str, Any]]] = {}
    for cl in all_raw:
        raw_by_fact.setdefault(cl["fact_id"], []).append(cl)

    effective = effective_claims_for_viewer(conn, viewer_id)
    eff_by_fact: dict[str, list[dict[str, Any]]] = {}
    for cl in effective:
        eff_by_fact.setdefault(cl["fact_id"], []).append(cl)

    known_facts: list[dict[str, Any]] = []
    for fid, eff_list in eff_by_fact.items():
        non_priv = [c for c in eff_list if not c["keep_source_private"]]
        chosen_src = non_priv[-1] if non_priv else eff_list[-1]
        latest_belief = raw_by_fact[fid][-1]["belief"]
        distinct = _dedup_viewer_claims_preserve_sources(eff_list)
        entry: dict[str, Any] = {
            "fact": fid,
            "note": fact_note_ref(conn, fid),
            "belief": latest_belief,
            "source": safe_source_label(chosen_src),
            "time": chosen_src["learned_at"],
            "sources": [
                {"source": safe_source_label(c), "time": c["learned_at"]}
                for c in distinct
            ],
        }
        known_facts.append(entry)
    return known_facts


def view_why(
    conn: sqlite3.Connection,
    viewer_id: str,
    fact_id: str,
    *,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return viewer-filtered provenance chain for a fact (or full storyteller view)."""
    if not storyteller:
        fact = player_visible_fact_lookup(conn, viewer_id, fact_id)
        if fact is None:
            raise RefusalError("Unknown fact")
        real_fact_id = fact["id"]
        raw_claims = person_claims(conn, viewer_id, real_fact_id)
        eff_claims = effective_claims_for_viewer(conn, viewer_id, real_fact_id)
        visible_claims = _dedup_viewer_claims_preserve_sources(eff_claims)
        chain = [
            {
                "belief": c["belief"],
                "source": safe_source_label(c),
                "time": c["learned_at"],
                "event_seq": c["source_event_seq"],
            }
            for c in visible_claims
        ]
        statement = raw_claims[-1]["belief"] if raw_claims else fact["belief"]
        return {
            "note": fact["note"],
            "fact": real_fact_id,
            "statement": statement,
            "chain": chain,
        }

    resolved_st_id = resolve_visible_fact_id(conn, viewer_id, fact_id, storyteller=True)
    if resolved_st_id is None:
        raise RefusalError("Unknown fact")
    f_row = conn.execute("SELECT * FROM facts WHERE id = ?", (resolved_st_id,)).fetchone()
    if f_row is None:
        raise RefusalError("Unknown fact")
    all_claims = conn.execute(
        "SELECT * FROM knowledge_claims WHERE fact_id = ? ORDER BY id ASC",
        (resolved_st_id,),
    ).fetchall()
    claims_by_person: dict[str, list[dict[str, Any]]] = {}
    for c in all_claims:
        claims_by_person.setdefault(c["person_id"], []).append(
            {
                "belief": c["belief"],
                "source": c["source_detail"] or c["source_type"],
                "source_person": c["source_person_id"],
                "keep_source_private": bool(c["keep_source_private"]),
                "time": c["learned_at"],
                "event_seq": c["source_event_seq"],
            }
        )
    return {
        "note": f_row["opaque_ref"] or resolved_st_id,
        "fact": resolved_st_id,
        "statement": f_row["summary"],
        "truth": bool(f_row["is_true"]),
        "hidden": f_row["visibility"] == "hidden",
        "created_event_seq": f_row["created_event_seq"],
        "updated_event_seq": f_row["updated_event_seq"],
        "claims_by_person": claims_by_person,
    }


# ---------- People, Presence & Live Interaction Checks ----------


def met_person_ids(conn: sqlite3.Connection, viewer_id: str) -> set[str]:
    """Return the set of person IDs viewer_id has personally met."""
    return {
        r["person_id"]
        for r in conn.execute(
            "SELECT person_id FROM met_people WHERE player_id = ?",
            (viewer_id,),
        ).fetchall()
    }


def person_ref_for_viewer(
    conn: sqlite3.Connection,
    person_id: str,
    met_ids: set[str],
    *,
    storyteller: bool = False,
) -> str:
    """Return person_id if met, deceased/missing, or storyteller; else their stable opaque ref."""
    if storyteller or person_id in met_ids:
        return person_id
    row = conn.execute("SELECT opaque_ref, status FROM people WHERE id = ?", (person_id,)).fetchone()
    if row is not None and row["status"] != "alive":
        return person_id
    if row is not None and row["opaque_ref"]:
        return str(row["opaque_ref"])
    return person_id


def format_person_for_viewer(
    person_row: sqlite3.Row,
    met_ids: set[str],
    *,
    seen_as: str | None = None,
    activity: str | None = None,
    include_live_activity: bool = True,
    show_status: bool = False,
    is_here: bool = False,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Format a person row for the viewer, showing opaque `ref` in place of `id` until met."""
    pid = person_row["id"]
    ref = str(person_row["opaque_ref"] or "")
    is_met = storyteller or (pid in met_ids)
    desc = person_row["appearance"] or f"a resident in their {(int(person_row['age']) // 10) * 10}s"
    if include_live_activity or storyteller:
        obs_str = seen_as if seen_as is not None else "around here"
    else:
        obs_str = person_row["status"] if person_row["status"] != "alive" else "elsewhere"

    view: dict[str, Any] = {}
    if is_met:
        view["id"] = pid
    if ref:
        view["ref"] = ref
    view["display"] = person_row["name"] if is_met else desc
    view["name"] = person_row["name"] if is_met else None
    view["description"] = desc
    view["met"] = pid in met_ids
    view["seen_as"] = obs_str
    if storyteller:
        view["activity"] = activity if activity is not None else person_row["activity"]
    if show_status:
        view["status"] = person_row["status"]
        if is_here:
            view["here"] = True
    return view


def validate_live_interaction(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    npc_row: sqlite3.Row | None,
    *,
    sim_time: str,
    verb: str = "talk",
) -> tuple[str, str]:
    """Enforce living & same-place presence for live face-to-face commands (talk, tell, record).

    Returns (npc_location_id, npc_activity) on success; raises RefusalError otherwise.
    """
    if player_row["status"] != "alive":
        raise RefusalError("Cannot act while deceased")
    if npc_row is None:
        raise RefusalError("Unknown person")
    if npc_row["id"] == player_row["id"]:
        if verb == "talk":
            raise RefusalError("You cannot hold a conversation with yourself")
        if verb == "tell":
            raise RefusalError("Cannot tell yourself")
        raise RefusalError("Cannot record a conversation with yourself")

    met_ids = met_person_ids(conn, player_row["id"])
    npc_loc, npc_act = effective_person_location(conn, npc_row, sim_time)
    is_here = npc_loc == player_row["location_id"]
    if not is_here and npc_row["id"] not in met_ids:
        raise RefusalError("Unknown person")
    label = npc_row["name"] if (npc_row["id"] in met_ids or is_here) else "That person"

    if npc_row["status"] != "alive":
        raise RefusalError(f"{label} is not available")
    if not is_here:
        raise RefusalError(f"{label} is not here")
    return npc_loc, npc_act


def berth_ship_link_for_viewer(
    conn: sqlite3.Connection,
    ship_id: str | None,
    met_ids: set[str],
    *,
    storyteller: bool = False,
) -> dict[str, Any] | None:
    """Return public ship/departure/met-contact linkage for a ship or berth job (zero unmet name leaks)."""
    if not ship_id:
        return None
    srow = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if srow is None:
        return None

    departs_at: str | None = None
    due_row = conn.execute(
        """
        SELECT due_time FROM due_events
        WHERE status = 'pending' AND kind = 'ship_departure'
          AND json_extract(payload_json, '$.ship_id') = ?
        ORDER BY due_time ASC LIMIT 1
        """,
        (ship_id,),
    ).fetchone()
    if due_row is not None and due_row["due_time"]:
        departs_at = str(due_row["due_time"])
    else:
        tt_row = conn.execute(
            "SELECT first_departure_at FROM ship_timetable WHERE ship_id = ? ORDER BY id ASC LIMIT 1",
            (ship_id,),
        ).fetchone()
        if tt_row is not None and tt_row["first_departure_at"]:
            departs_at = str(tt_row["first_departure_at"])

    member_ids: list[str] = []
    if srow["captain_id"]:
        member_ids.append(str(srow["captain_id"]))
    try:
        for cid in json.loads(srow["crew_ids_json"] or "[]"):
            if isinstance(cid, dict):
                pid = str(cid.get("person") or cid.get("id") or "")
            else:
                pid = str(cid or "")
            if pid and pid not in member_ids:
                member_ids.append(pid)
    except (ValueError, TypeError):
        pass

    contacts: list[dict[str, str]] = []
    for pid in member_ids:
        if not storyteller and pid not in met_ids:
            continue
        prow = conn.execute("SELECT id, name, job_title, role FROM people WHERE id = ?", (pid,)).fetchone()
        if prow is None:
            continue
        contacts.append(
            {
                "id": str(prow["id"]),
                "name": str(prow["name"]),
                "role": str(prow["job_title"] or prow["role"] or ("Captain" if pid == srow["captain_id"] else "Crew")),
            }
        )

    out: dict[str, Any] = {
        "ship_id": str(srow["id"]),
        "ship_name": str(srow["name"]),
        "berth": srow["berth_place_id"],
        "status": str(srow["status"]),
    }
    if departs_at:
        out["departs_at"] = departs_at
    if contacts:
        out["contacts"] = contacts
    return out


def _ship_id_for_berth_job(conn: sqlite3.Connection, job_row: sqlite3.Row) -> str | None:
    if job_row["job_kind"] != "berth":
        return None
    if "subject_id" in job_row.keys() and job_row["subject_id"]:
        sid = str(job_row["subject_id"])
        if conn.execute("SELECT 1 FROM ships WHERE id = ?", (sid,)).fetchone():
            return sid
    jid = str(job_row["id"] or "")
    for srow in conn.execute("SELECT id FROM ships ORDER BY length(id) DESC").fetchall():
        sid = str(srow["id"])
        if jid == sid or jid.startswith(f"{sid}-"):
            return sid
    return None


def _ship_links_by_person_id(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Map crew/captain person_id -> {ship_id, ship_name, departs_at, open_berths}."""
    links: dict[str, dict[str, Any]] = {}
    open_berths_by_ship: dict[str, list[str]] = {}
    for jrow in conn.execute("SELECT id, subject_id, job_kind FROM jobs WHERE status = 'open' AND job_kind = 'berth' ORDER BY id ASC").fetchall():
        sid = _ship_id_for_berth_job(conn, jrow)
        if sid:
            open_berths_by_ship.setdefault(sid, []).append(str(jrow["id"]))

    for srow in conn.execute("SELECT * FROM ships ORDER BY id ASC").fetchall():
        sid = str(srow["id"])
        departs_at: str | None = None
        due_row = conn.execute(
            """
            SELECT due_time FROM due_events
            WHERE status = 'pending' AND kind = 'ship_departure'
              AND json_extract(payload_json, '$.ship_id') = ?
            ORDER BY due_time ASC LIMIT 1
            """,
            (sid,),
        ).fetchone()
        if due_row is not None and due_row["due_time"]:
            departs_at = str(due_row["due_time"])
        else:
            tt_row = conn.execute(
                "SELECT first_departure_at FROM ship_timetable WHERE ship_id = ? ORDER BY id ASC LIMIT 1",
                (sid,),
            ).fetchone()
            if tt_row is not None and tt_row["first_departure_at"]:
                departs_at = str(tt_row["first_departure_at"])
        member_ids: list[str] = []
        if srow["captain_id"]:
            member_ids.append(str(srow["captain_id"]))
        try:
            for cid in json.loads(srow["crew_ids_json"] or "[]"):
                pid = str(cid.get("person") or cid.get("id") or "") if isinstance(cid, dict) else str(cid or "")
                if pid and pid not in member_ids:
                    member_ids.append(pid)
        except (ValueError, TypeError):
            pass
        info: dict[str, Any] = {
            "ship_id": sid,
            "ship_name": str(srow["name"]),
        }
        if departs_at:
            info["departs_at"] = departs_at
        if open_berths_by_ship.get(sid):
            info["open_berths"] = list(open_berths_by_ship[sid])
        for pid in member_ids:
            links[pid] = dict(info)
    return links


def view_people(
    conn: sqlite3.Connection,
    viewer_id: str,
    place_id: str,
    sim_time: str,
    *,
    show_all: bool = False,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return people visible to viewer_id (present only, or present + met with --all)."""
    met_ids = met_person_ids(conn, viewer_id)
    ship_links = _ship_links_by_person_id(conn) if show_all else {}
    people_list: list[dict[str, Any]] = []
    if show_all:
        rows = conn.execute(
            "SELECT * FROM people WHERE id != ? ORDER BY id ASC",
            (viewer_id,),
        ).fetchall()
        for r in rows:
            loc, act = effective_person_location(conn, r, sim_time)
            here = r["status"] == "alive" and loc == place_id
            if not storyteller and not here and r["id"] not in met_ids:
                continue
            entry = format_person_for_viewer(
                r,
                met_ids,
                seen_as=effective_person_seen_as(conn, r, sim_time) if (here or storyteller) else None,
                activity=act,
                include_live_activity=here or storyteller,
                show_status=True,
                is_here=here,
                storyteller=storyteller,
            )
            if (storyteller or r["id"] in met_ids) and r["id"] in ship_links:
                entry.update(ship_links[str(r["id"])])
            people_list.append(entry)
    else:
        for r, _, act in people_at_place(conn, place_id, sim_time, exclude_id=viewer_id):
            people_list.append(
                format_person_for_viewer(
                    r,
                    met_ids,
                    seen_as=effective_person_seen_as(conn, r, sim_time),
                    activity=act,
                    include_live_activity=True,
                    storyteller=storyteller,
                )
            )
    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
    crowd_info = None
    if place_row is not None and not show_all:
        from methuselah.crowds import crowd_for_place
        crowd_info = crowd_for_place(conn, place_row, sim_time)
    out: dict[str, Any] = {
        "time": sim_time,
        "place": place_id,
        "people": people_list,
    }
    if crowd_info is not None:
        out["crowd"] = crowd_info
    return out


# ---------- Places, Ships & Public Notices ----------


def visible_ships_at(conn: sqlite3.Connection, place_id: str) -> list[dict[str, Any]]:
    """Return public berth information for ships docked at place_id (never private notes)."""
    rows = conn.execute(
        """
        SELECT id, name, ship_kind, status, destination
        FROM ships
        WHERE berth_place_id = ? AND status IN ('berthed', 'arrived', 'grounded', 'docked')
        ORDER BY id ASC
        """,
        (place_id,),
    ).fetchall()
    return [dict(s) for s in rows]


def _public_trace_id(
    raw_id: Any,
    situation_id: Any,
    *,
    sim_time: Any = "",
    place_id: Any = "",
    summary: Any = "",
) -> str:
    """Mask auto-generated trace IDs that embed internal situation IDs using a seq-independent hash."""
    tid = str(raw_id or "")
    sit = str(situation_id or "")
    if not tid or (sit and sit in tid) or "-sit:" in tid or ":sit:" in tid:
        digest = hashlib.sha256(f"{sim_time}|{place_id}|{summary}".encode("utf-8")).hexdigest()[:12]
        return f"notice-{digest}"
    return tid


def visible_traces(
    conn: sqlite3.Connection,
    viewer_id: str,
    *,
    place_id: str | None = None,
    storyteller: bool = False,
) -> list[dict[str, Any]]:
    """Return traces visible to viewer_id (public notices or facts already known by viewer)."""
    if storyteller:
        if place_id is not None:
            rows = conn.execute(
                "SELECT * FROM traces WHERE place_id = ? ORDER BY created_event_seq ASC",
                (place_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM traces ORDER BY created_event_seq ASC").fetchall()
        return [
            {
                "id": r["id"],
                "situation_id": r["situation_id"],
                "place": r["place_id"],
                "person": r["person_id"],
                "visibility": r["visibility"],
                "title": r["title"],
                "text": r["summary"],
                "fact": r["reveals_fact_id"],
                "time": r["created_at"],
            }
            for r in rows
        ]

    vis_facts = player_visible_fact_ids(conn, viewer_id)
    if place_id is not None:
        rows = conn.execute(
            "SELECT * FROM traces WHERE place_id = ? AND visibility = 'public' ORDER BY created_event_seq ASC",
            (place_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM traces WHERE visibility = 'public' ORDER BY created_event_seq ASC"
        ).fetchall()

    # Supersede older traces replaced by a newer notice for the same (situation_id, place_id, reveals_fact_id),
    # or pre-resolution traces at a place where the resolved situation posted a newer outcome notice.
    latest_by_key: dict[tuple[str, str, str], int] = {}
    resolved_seq_by_sit: dict[str, int] = {}
    for ev_row in conn.execute(
        "SELECT seq, payload_json FROM events WHERE event_type = 'situation_resolved'"
    ).fetchall():
        sp = json.loads(ev_row["payload_json"])
        sid_res = sp.get("situation_id")
        if sid_res:
            resolved_seq_by_sit[str(sid_res)] = int(ev_row["seq"])
    has_post_res_trace: set[tuple[str, str]] = set()
    for r in rows:
        sid = r["situation_id"]
        pid = r["place_id"]
        rfid = r["reveals_fact_id"]
        seq = int(r["created_event_seq"])
        if sid and pid and rfid:
            k = (str(sid), str(pid), str(rfid))
            if seq > latest_by_key.get(k, -1):
                latest_by_key[k] = seq
        if sid and pid and str(sid) in resolved_seq_by_sit and seq >= resolved_seq_by_sit[str(sid)]:
            has_post_res_trace.add((str(sid), str(pid)))

    out: list[dict[str, Any]] = []
    for r in rows:
        fid = r["reveals_fact_id"]
        if fid and fid not in vis_facts:
            continue
        sid = r["situation_id"]
        pid = r["place_id"]
        seq = int(r["created_event_seq"])
        if sid and pid and fid:
            if seq < latest_by_key.get((str(sid), str(pid), str(fid)), seq):
                continue
        if sid and pid and str(sid) in resolved_seq_by_sit:
            if seq < resolved_seq_by_sit[str(sid)] and (str(sid), str(pid)) in has_post_res_trace:
                continue
        out.append(
            {
                "id": _public_trace_id(
                    r["id"],
                    r["situation_id"],
                    sim_time=r["created_at"],
                    place_id=r["place_id"],
                    summary=r["summary"],
                ),
                "place": r["place_id"],
                "channel": r["channel"],
                "title": r["title"],
                "text": r["summary"],
                "fact": fid,
                "time": r["created_at"],
            }
        )
    return out


def view_look(
    conn: sqlite3.Connection,
    viewer_id: str,
    place_id: str,
    sim_time: str,
    game_minute: int,
    *,
    storyteller: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Build viewer-filtered `look` payload and list of trace fact IDs observed here."""
    place = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
    if place is None:
        return (
            {
                "time": sim_time,
                "game_minute": game_minute,
                "place": {
                    "id": place_id,
                    "name": place_id,
                    "description": "Aboard ship in transit.",
                    "open_hours": "24h",
                    "exits": [],
                },
                "people": [],
                "ships": [],
                "traces": [],
            },
            [],
        )

    exit_rows = conn.execute(
        """
        SELECT r.to_place_id, r.travel_minutes, p.name, p.open_hours_json
        FROM routes r
        JOIN places p ON p.id = r.to_place_id
        WHERE r.from_place_id = ?
        ORDER BY r.travel_minutes ASC, p.id ASC
        """,
        (place_id,),
    ).fetchall()
    exits = [
        {
            "to": er["to_place_id"],
            "name": er["name"],
            "minutes": int(er["travel_minutes"]),
            "open_hours": format_open_hours(er["open_hours_json"]),
        }
        for er in exit_rows
    ]

    met_ids = met_person_ids(conn, viewer_id)
    present = people_at_place(conn, place_id, sim_time, exclude_id=viewer_id)
    people_here = [
        format_person_for_viewer(
            r,
            met_ids,
            seen_as=effective_person_seen_as(conn, r, sim_time),
            activity=act,
            storyteller=storyteller,
        )
        for r, _, act in present
    ]
    ships_here = visible_ships_at(conn, place_id)
    traces_here = visible_traces(conn, viewer_id, place_id=place_id, storyteller=storyteller)
    trace_fact_ids = [str(tr["fact"]) for tr in traces_here if tr.get("fact")]
    from methuselah.crowds import crowd_for_place
    crowd_here = crowd_for_place(conn, place, sim_time, viewer_id=viewer_id)

    place_dict: dict[str, Any] = {
        "id": place["id"],
        "name": place["name"],
        "district": place["district"],
        "gravity_g": place["gravity_g"],
        "description": place["description"],
        "open_hours": format_open_hours(place["open_hours_json"]),
        "exits": exits,
    }
    _STAFFED_SERVICE_PLACES = frozenset({
        "wanjiru-counter",
        "port-office",
        "claims-exchange",
        "civic-registry",
        "hiring-hall",
        "repair-yard",
        "clinic-spinning-ward",
        "old-company-decks-1",
    })
    present_id_set = {str(r["id"]) for r, _, _ in present}
    staff_rows = (
        conn.execute(
            "SELECT id FROM people WHERE job_place_id = ? AND status = 'alive' AND is_player = 0",
            (place_id,),
        ).fetchall()
        if place_id in _STAFFED_SERVICE_PLACES
        else []
    )
    if staff_rows and not any(str(sr["id"]) in present_id_set for sr in staff_rows):
        from methuselah.clock import weekday_and_minutes as _wd_mins
        _wd_now, _min_now = _wd_mins(sim_time)
        staff_ids = [str(sr["id"]) for sr in staff_rows]
        q_marks = ",".join("?" for _ in staff_ids)
        sched_rows = conn.execute(
            f"SELECT from_minute, to_minute, activity FROM schedules WHERE person_id IN ({q_marks}) AND location_id = ? ORDER BY from_minute ASC",
            (*staff_ids, place_id),
        ).fetchall()
        work_starts = [
            int(sr["from_minute"])
            for sr in sched_rows
            if "transit" not in str(sr["activity"] or "").lower()
            and "sleeping" not in str(sr["activity"] or "").lower()
            and "off watch" not in str(sr["activity"] or "").lower()
        ]
        if not work_starts:
            work_starts = [int(sr["from_minute"]) for sr in sched_rows]
        later = [m for m in work_starts if m > _min_now]
        next_m = min(later) if later else (min(work_starts) if work_starts else None)
        next_hhmm = f"{next_m // 60:02d}:{next_m % 60:02d}" if next_m is not None else None
        note_s = (
            f"Unstaffed right now (no one is behind the counter/desk); next staffed at {next_hhmm}."
            if next_hhmm
            else "Unstaffed right now (no one is behind the counter/desk)."
        )
        place_dict["staffing"] = {
            "staffed": False,
            "next_staffed_at": next_hhmm,
            "note": note_s,
        }

    result: dict[str, Any] = {
        "time": sim_time,
        "game_minute": game_minute,
        "place": place_dict,
        "people": people_here,
        "ships": ships_here,
        "traces": traces_here,
    }
    if crowd_here is not None:
        result["crowd"] = crowd_here

    viewer_row = conn.execute(
        "SELECT bunk_place_id, bunk_nights_left, bunk_nightly_rate, bunk_overdue_nights FROM people WHERE id = ?",
        (viewer_id,),
    ).fetchone()
    if viewer_row is not None and viewer_row["bunk_place_id"] == place_id:
        nights_left = int(viewer_row["bunk_nights_left"] or 0)
        rate = int(viewer_row["bunk_nightly_rate"] or 18)
        overdue = int(viewer_row["bunk_overdue_nights"] or 0)
        locked = bool(get_attribute(conn, viewer_id, "bunk_locked", False)) or nights_left <= 0
        warning: str | None = None
        if nights_left <= 0:
            warning = "No paid bunk nights left; your bunk is locked until you pay."
        elif nights_left == 1:
            warning = "Only 1 paid night left on your bunk."
        result["bunk"] = {
            "nights_left": nights_left,
            "nightly_rate": rate,
            "overdue_nights": overdue,
            "locked": locked,
            "warning": warning,
        }

    if game_minute <= 60:
        _, _, known_place_ids = _parse_bundle_people_meta(
            get_meta(conn, "content_bundle_json", "{}") or "{}"
        )
        if known_place_ids:
            known_places = []
            for kpid in known_place_ids:
                kp = conn.execute("SELECT * FROM places WHERE id = ?", (kpid,)).fetchone()
                if kp is None:
                    continue
                sp = shortest_path(conn, place_id, kpid)
                known_places.append(
                    {
                        "id": kp["id"],
                        "name": kp["name"],
                        "minutes": sp[0] if sp else None,
                        "open_hours": format_open_hours(kp["open_hours_json"]),
                    }
                )
            result["known_places"] = known_places

    from methuselah.details_and_requests import place_notices_for_place, scene_noticed_requests

    p_notices = place_notices_for_place(conn, place_id)
    if p_notices:
        result["place_notices"] = p_notices
    noticed_here = scene_noticed_requests(conn, viewer_id, place_id, sim_time)
    if noticed_here:
        result["noticed"] = noticed_here

    from methuselah.records import visible_public_records_for_place
    pub_recs = visible_public_records_for_place(conn, place_id)
    if pub_recs:
        result["public_records"] = pub_recs
    from methuselah.boards import visible_board_for_scene, visible_board_items_at_place
    board_posts = visible_board_for_scene(conn, place_id=place_id, sim_time=sim_time)
    if board_posts:
        result["board"] = board_posts
    board_items = visible_board_items_at_place(conn, place_id=place_id, sim_time=sim_time)
    if board_items:
        result["board_items_here"] = board_items

    return result, trace_fact_ids


# ---------- Actions (`act`) ----------


def _action_disclosure_allowed(
    conn: sqlite3.Connection,
    act: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    *,
    viewer_id: str,
) -> bool:
    """Enforce the single disclosure rule (`can_person_disclose_fact`) for actions with `told_by` effects."""
    rendered_label = render_prose(str(act.get("label") or ""), bindings, conn, viewer_id)
    effects = act.get("effects") or []
    speakers_warned_by_player: set[str] = set()
    for eff in effects:
        etype = str(eff.get("type") or "").replace("-", "_")
        if etype in ("learn_fact", "fact_learned"):
            who_id = resolve_ref(eff.get("who"), bindings, viewer_id)
            src_str = str(resolve_ref(eff.get("source") or "", bindings, viewer_id))
            if src_str == f"told_by:{viewer_id}" and who_id and who_id != viewer_id:
                speakers_warned_by_player.add(str(who_id))
    for eff in effects:
        etype = str(eff.get("type") or "").replace("-", "_")
        if etype in ("learn_fact", "fact_learned"):
            who_id = resolve_ref(eff.get("who"), bindings, viewer_id)
            src_str = str(resolve_ref(eff.get("source") or "", bindings, viewer_id))
            if who_id == viewer_id and src_str.startswith("told_by:"):
                speaker_id = src_str.split(":", 1)[1].strip()
                if speaker_id in speakers_warned_by_player:
                    continue
                fid = str(resolve_ref(eff.get("fact") or "", bindings, viewer_id))
                ok_disclose, _ = can_person_disclose_fact(
                    conn,
                    speaker_id,
                    viewer_id,
                    fid,
                    asked_topic=rendered_label,
                    is_explicit_action=True,
                )
                if not ok_disclose:
                    return False
    return True


def view_act_list(
    conn: sqlite3.Connection,
    viewer_id: str,
    place_id: str,
    sim_time: str,
    *,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return player-safe listed actions at place_id (never leaking internal situation_id)."""
    raw_acts = list_available_actions(
        conn,
        player_id=viewer_id,
        place_id=place_id,
        include_unpointed_leads=False,
    )
    if storyteller:
        acts = raw_acts
    else:
        # Enforce the single disclosure rule on listed actions too, so an action whose
        # speaker will not disclose the fact never appears in `act` or `scene.actions`.
        sit_cache: dict[str, tuple[dict[str, Any], dict[str, dict[str, str]]]] = {}
        filtered_raw: list[dict[str, Any]] = []
        for a in raw_acts:
            sid = a.get("situation_id")
            if sid:
                if sid not in sit_cache:
                    srow = conn.execute(
                        "SELECT template_json, bindings_json FROM situations WHERE id = ?",
                        (sid,),
                    ).fetchone()
                    if srow is not None:
                        sit_cache[sid] = (
                            json.loads(srow["template_json"]),
                            json.loads(srow["bindings_json"]),
                        )
                cached = sit_cache.get(sid)
                if cached is not None:
                    tmpl, bnds = cached
                    act_def = next(
                        (x for x in tmpl.get("actions", []) if x.get("id") == a["id"]),
                        None,
                    )
                    if act_def is not None and not _action_disclosure_allowed(
                        conn, act_def, bnds, viewer_id=viewer_id
                    ):
                        continue
            filtered_raw.append(a)

        met_ids = met_person_ids(conn, viewer_id)
        acts = [
            {
                "id": a["id"],
                "label": a["label"],
                "at": a["at"],
                "with": person_ref_for_viewer(conn, a["with"], met_ids) if a.get("with") else None,
                "cost": a["cost"],
            }
            for a in filtered_raw
        ]
    return {
        "place": place_id,
        "time": sim_time,
        "actions": acts,
    }


def _check_action_visibility_and_preconditions(
    conn: sqlite3.Connection,
    sit: sqlite3.Row,
    act: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    *,
    viewer_id: str,
    place_id: str,
    sim_time: str,
    at_confirm: bool = False,
) -> tuple[int, int]:
    """Verify action visibility, presence, conditions, and affordability without leaking hidden prose.

    Returns (cost_money, cost_minutes).
    """
    if act.get("npc") and not act.get("player_allowed", False):
        raise RefusalError("Unknown action")

    req_facts = _required_facts_for_action(act, bindings, viewer_id)
    if any(not person_knows(conn, viewer_id, fid) for fid in req_facts):
        raise RefusalError("Unknown action")

    at_id = resolve_ref(act.get("at"), bindings, viewer_id) if act.get("at") else None
    if at_id and at_id != place_id:
        raise RefusalError("You are no longer in the right place for that action" if at_confirm else "Unknown action")

    with_id = resolve_ref(act.get("with"), bindings, viewer_id) if act.get("with") else None
    if with_id:
        w_row = conn.execute("SELECT * FROM people WHERE id = ?", (with_id,)).fetchone()
        w_loc = effective_person_location(conn, w_row, sim_time)[0] if w_row is not None else None
        if w_row is None or w_row["status"] != "alive" or w_loc != place_id:
            raise RefusalError("The required person is no longer present" if at_confirm else "Unknown action")

    if not evaluate_action_conditions(conn, act, bindings=bindings, sit_row=sit, player_id=viewer_id):
        raise RefusalError("Conditions for that action are no longer met" if at_confirm else "Unknown action")

    # Never allow an unpointed hidden-fact lead to be confirmed or discovered by guessing a lucky
    # action search phrase or action ID before anything in play has pointed to it.
    # For public wall-boards/terminals (`with_id is None`, like Repair Yard's board or Port Office's
    # terminal), they are never LISTED in `scene.actions` until pointed, but explicit inspection is
    # allowed once the player already knows any fact about that ship/entity (e.g. the public berth ad).
    if not at_confirm and is_lead_action(act, bindings, viewer_id):
        if not is_lead_pointed(conn, action=act, bindings=bindings, player_id=viewer_id, place_id=place_id):
            target_fids = _extract_unlearned_target_facts(act.get("if", []), bindings, viewer_id)
            has_hidden_target = any(
                (
                    conn.execute(
                        "SELECT 1 FROM facts WHERE id = ? AND visibility = 'hidden' LIMIT 1",
                        (fid,),
                    ).fetchone()
                    is not None
                )
                for fid in target_fids
            )
            if has_hidden_target:
                allow_public_board = False
                if with_id is None:
                    place_ids = {str(r["id"]) for r in conn.execute("SELECT id FROM places").fetchall()}
                    target_entities: set[str] = set()
                    for fid in target_fids:
                        fr = conn.execute("SELECT about_json FROM facts WHERE id = ?", (fid,)).fetchone()
                        if fr is not None:
                            target_entities.update(set(json.loads(fr["about_json"] or "[]")) - place_ids)
                    if target_entities:
                        for kr in conn.execute(
                            """
                            SELECT f.about_json FROM knowledge_claims c
                            JOIN facts f ON f.id = c.fact_id
                            WHERE c.person_id = ?
                            """,
                            (viewer_id,),
                        ).fetchall():
                            k_ents = set(json.loads(kr["about_json"] or "[]")) - place_ids
                            if k_ents & target_entities:
                                allow_public_board = True
                                break
                if not allow_public_board:
                    raise RefusalError("Unknown action")

    # Finding 13: One disclosure rule across talk and equivalent actions.
    if not _action_disclosure_allowed(conn, act, bindings, viewer_id=viewer_id):
        raise RefusalError(
            "They are not willing to share that with you yet"
            if at_confirm
            else "Unknown action"
        )

    cost = act.get("cost") or {}
    cost_money = int(cost.get("money", 0))
    cost_minutes = int(cost.get("minutes", 0))
    if cost_money > 0 and account_balance(conn, viewer_id) < cost_money:
        raise RefusalError(f"Insufficient funds: need {cost_money} scrip")

    return cost_money, cost_minutes


def resolve_visible_action(
    conn: sqlite3.Connection,
    query: str,
    *,
    viewer_id: str,
    place_id: str,
    sim_time: str,
) -> tuple[sqlite3.Row, dict[str, Any], dict[str, dict[str, str]], int, int]:
    """Pre-lookup filter for `act <query>`: unseen or out-of-place actions give one generic refusal."""
    found = find_situation_action(conn, query, player_id=viewer_id, place_id=place_id)
    if found is None:
        raise RefusalError("Unknown action")
    sit, act, bindings = found
    cost_money, cost_minutes = _check_action_visibility_and_preconditions(
        conn,
        sit,
        act,
        bindings,
        viewer_id=viewer_id,
        place_id=place_id,
        sim_time=sim_time,
        at_confirm=False,
    )
    return sit, act, bindings, cost_money, cost_minutes


def validate_action_at_confirm(
    conn: sqlite3.Connection,
    *,
    situation_id: str,
    action_id: str,
    viewer_id: str,
    place_id: str,
    sim_time: str,
) -> tuple[sqlite3.Row, dict[str, Any], dict[str, dict[str, str]], int, int]:
    """Re-verify every visibility, presence, condition, and affordability check at `confirm(act)`."""
    sit = conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone()
    if sit is None or sit["resolved"]:
        raise RefusalError("That situation is already resolved")
    template = json.loads(sit["template_json"])
    bindings = json.loads(sit["bindings_json"])
    act = next((a for a in template.get("actions", []) if a.get("id") == action_id), None)
    if act is None:
        raise RefusalError("Unknown action")
    cost_money, cost_minutes = _check_action_visibility_and_preconditions(
        conn,
        sit,
        act,
        bindings,
        viewer_id=viewer_id,
        place_id=place_id,
        sim_time=sim_time,
        at_confirm=True,
    )
    return sit, act, bindings, cost_money, cost_minutes


# ---------- Contracts ----------


def _viewer_participated_in_hold(conn: sqlite3.Connection, viewer_id: str, hold_account_id: str) -> bool:
    dep = conn.execute(
        "SELECT 1 FROM hold_deposits WHERE hold_account_id = ? AND depositor_account_id = ? LIMIT 1",
        (hold_account_id, viewer_id),
    ).fetchone()
    if dep is not None:
        return True
    linked = conn.execute(
        """
        SELECT 1
        FROM ledger_lines l1
        JOIN ledger_lines l2 ON l1.entry_id = l2.entry_id
        WHERE l1.account_id = ? AND l2.account_id = ?
        LIMIT 1
        """,
        (viewer_id, hold_account_id),
    ).fetchone()
    return linked is not None


def viewer_can_see_contract(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    viewer_id: str,
) -> bool:
    """Return True iff viewer_id is a party/contributor/depositor or the contract is a public open berth offer."""
    if viewer_id in (row["proposer_id"], row["counterparty_id"], row["payee_account_id"]):
        return True
    parties = json.loads(row["parties_json"] or "[]")
    if viewer_id in parties:
        return True
    signed_by = json.loads(row["signed_by_json"] or "[]")
    if viewer_id in signed_by:
        return True
    contributors = json.loads(row["contributors_json"] or "[]")
    if any(c.get("account_id") == viewer_id for c in contributors):
        return True
    hold_acc = row["hold_account_id"] or f"hold:{row['id']}"
    if _viewer_participated_in_hold(conn, viewer_id, hold_acc):
        return True
    if row["status"] == "available" and row["contract_type"] == "crew-berth":
        return True
    return False


def visible_contract_ids_for_viewer(conn: sqlite3.Connection, viewer_id: str) -> set[str]:
    rows = conn.execute("SELECT * FROM contracts ORDER BY id ASC").fetchall()
    return {r["id"] for r in rows if viewer_can_see_contract(conn, r, viewer_id)}


def lookup_visible_contract(
    conn: sqlite3.Connection,
    viewer_id: str,
    contract_id: str,
    *,
    storyteller: bool = False,
) -> sqlite3.Row:
    """Pre-lookup filtered contract fetch: hidden private contracts and unknown IDs raise identical refusal."""
    row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    if row is None:
        raise RefusalError("Unknown contract")
    if not storyteller and not viewer_can_see_contract(conn, row, viewer_id):
        raise RefusalError("Unknown contract")
    return row


def _viewer_share_for_contract(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    viewer_id: str,
) -> int:
    """Compute viewer_id's own contributed share on a contract without exposing other lenders."""
    contributors = json.loads(row["contributors_json"] or "[]")
    for c in contributors:
        if c.get("account_id") == viewer_id:
            return int(c.get("amount", 0))
    hold_acc = row["hold_account_id"] or f"hold:{row['id']}"
    dep = conn.execute(
        """
        SELECT COALESCE(SUM(l1.delta), 0) AS s
        FROM ledger_lines l1
        JOIN ledger_lines l2 ON l1.entry_id = l2.entry_id
        WHERE l1.account_id = ? AND l2.account_id = ? AND l1.delta < 0 AND l2.delta > 0
        """,
        (viewer_id, hold_acc),
    ).fetchone()
    if dep is not None and int(dep["s"]) < 0:
        return -int(dep["s"])
    return 0


def format_contract(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    *,
    viewer_id: str | None = None,
    storyteller: bool = False,
) -> dict[str, Any]:
    hold_acc = row["hold_account_id"] or f"hold:{row['id']}"
    hold_row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (hold_acc,)).fetchone()
    hold_bal = int(hold_row["balance"]) if hold_row else 0
    signed_by_list = json.loads(row["signed_by_json"])
    signed_by = signed_by_list[-1] if signed_by_list else None
    out: dict[str, Any] = {
        "id": row["id"],
        "title": row["title"],
        "type": row["contract_type"],
        "state": row["status"],
        "status": row["status"],
        "amount": int(row["amount"]),
        "hold_balance": hold_bal,
        "repayment_rate": float(row["repayment_rate"]),
        "loss_recorded": int(row["loss_recorded"]),
        "parties": json.loads(row["parties_json"]),
        "signed_by": signed_by,
        "signed_by_list": signed_by_list,
        "terms": row["terms_text"],
        "expires_at": row["expires_at"],
    }
    if viewer_id is not None and not storyteller:
        share = _viewer_share_for_contract(conn, row, viewer_id)
        if share > 0:
            out["your_share"] = share
    if storyteller:
        out["contributors"] = json.loads(row["contributors_json"] or "[]")
    return out


def view_contracts(
    conn: sqlite3.Connection,
    viewer_id: str,
    contract_id: str | None = None,
    *,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return viewer-filtered contract(s), or all contracts in storyteller mode."""
    if contract_id:
        row = lookup_visible_contract(conn, viewer_id, contract_id, storyteller=storyteller)
        return {"contract": format_contract(conn, row, viewer_id=viewer_id, storyteller=storyteller)}
    rows = conn.execute("SELECT * FROM contracts ORDER BY id ASC").fetchall()
    if not storyteller:
        rows = [r for r in rows if viewer_can_see_contract(conn, r, viewer_id)]
    return {"contracts": [format_contract(conn, r, viewer_id=viewer_id, storyteller=storyteller) for r in rows]}


# ---------- Money & Ledger ----------


def visible_account_ids_for_viewer(conn: sqlite3.Connection, viewer_id: str) -> set[str]:
    """Return accounts viewer_id is entitled to inspect: own account + own holds + heir estate holds."""
    visible: set[str] = {viewer_id}

    # Any hold account linked via hold_deposits or ledger entries with viewer_id
    for r in conn.execute(
        "SELECT DISTINCT hold_account_id FROM hold_deposits WHERE depositor_account_id = ?",
        (viewer_id,),
    ).fetchall():
        visible.add(r["hold_account_id"])

    for r in conn.execute(
        """
        SELECT DISTINCT l2.account_id AS hold_acc
        FROM ledger_lines l1
        JOIN ledger_lines l2 ON l1.entry_id = l2.entry_id
        WHERE l1.account_id = ? AND (l2.account_id LIKE 'hold:%' OR l2.account_id LIKE 'escrow:%')
        """,
        (viewer_id,),
    ).fetchall():
        visible.add(r["hold_acc"])

    # Any estate hold for a deceased person whose named heir is viewer_id
    for r in conn.execute(
        "SELECT id FROM people WHERE status = 'dead' AND heir_id = ?",
        (viewer_id,),
    ).fetchall():
        estate_acc = f"hold:estate-{r['id']}"
        if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (estate_acc,)).fetchone():
            visible.add(estate_acc)

    return visible


def _project_ledger_entry_for_viewer(
    entry_type: str,
    description: str,
    raw_lines: list[tuple[str, int]],
    *,
    viewer_id: str,
    vis_accounts: set[str],
) -> tuple[list[tuple[str, int]], int, str] | None:
    """Project a ledger entry for viewer_id, hiding other residents' balances and co-lender amounts.

    Returns (projected_lines, amount, projected_description) or None if not visible.
    """
    touched = {acc for acc, _ in raw_lines}
    if not (touched & vis_accounts):
        return None

    if entry_type == "opening":
        viewer_delta = sum(d for acc, d in raw_lines if acc == viewer_id)
        if viewer_delta == 0:
            return None
        return (
            [("system:opening-equity", -viewer_delta), (viewer_id, viewer_delta)],
            abs(viewer_delta),
            "Opening balance",
        )

    hold_accs = [acc for acc, _ in raw_lines if acc.startswith(("hold:", "escrow:"))]
    if hold_accs:
        if viewer_id in touched:
            other_non_hold = [
                (acc, d)
                for acc, d in raw_lines
                if acc != viewer_id and not acc.startswith(("hold:", "escrow:"))
            ]
            if other_non_hold:
                # Joint multi-lender hold deposit or refund: expose ONLY viewer's own share!
                viewer_delta = sum(d for acc, d in raw_lines if acc == viewer_id)
                if viewer_delta == 0:
                    return None
                hold_acc = hold_accs[0]
                return (
                    [(viewer_id, viewer_delta), (hold_acc, -viewer_delta)],
                    abs(viewer_delta),
                    description,
                )
        else:
            # Touches a visible hold account WITHOUT touching viewer_id directly.
            # Hide co-lender deposits into hold and co-lender refunds out of hold;
            # keep total hold release to payee and estate_hold/estate_release for heir.
            is_deposit_into_hold = any(
                acc in vis_accounts and acc.startswith(("hold:", "escrow:")) and d > 0
                for acc, d in raw_lines
            )
            if is_deposit_into_hold and entry_type != "estate_hold":
                return None
            if entry_type == "contract_refund" or "refund" in description.lower():
                return None

    credits = sum(d for _, d in raw_lines if d > 0)
    return raw_lines, credits, description


def view_ledger(
    conn: sqlite3.Connection,
    viewer_id: str,
    *,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return player-scoped ledger (own accounts, entries, debts) or full world ledger for storyteller."""
    errs = verify_ledger(conn)

    if storyteller:
        accounts = conn.execute("SELECT id, name, owner_type, balance FROM accounts ORDER BY id ASC").fetchall()
        balances = {a["id"]: int(a["balance"]) for a in accounts}
        entries_rows = conn.execute(
            "SELECT id, event_seq, sim_time, entry_type, description FROM ledger_entries ORDER BY id ASC"
        ).fetchall()
        entries: list[dict[str, Any]] = []
        total_debits = 0
        total_credits = 0
        for er in entries_rows:
            lines = conn.execute(
                "SELECT account_id, delta FROM ledger_lines WHERE entry_id = ? ORDER BY id ASC",
                (er["id"],),
            ).fetchall()
            debits = sum(-int(l["delta"]) for l in lines if int(l["delta"]) < 0)
            credits = sum(int(l["delta"]) for l in lines if int(l["delta"]) > 0)
            total_debits += debits
            total_credits += credits
            entries.append(
                {
                    "id": int(er["id"]),
                    "seq": int(er["event_seq"]),
                    "time": er["sim_time"],
                    "type": er["entry_type"],
                    "description": er["description"],
                    "amount": credits,
                    "lines": [{"account": l["account_id"], "delta": int(l["delta"])} for l in lines],
                }
            )
        debts = [
            dict(d)
            for d in conn.execute("SELECT * FROM debts ORDER BY created_event_seq ASC").fetchall()
        ]
        return {
            "balanced": len(errs) == 0 and total_debits == total_credits,
            "total_debits": total_debits,
            "total_credits": total_credits,
            "balances": balances,
            "entries": entries,
            "debts": debts,
        }

    vis_accounts = visible_account_ids_for_viewer(conn, viewer_id)
    accounts = conn.execute("SELECT id, name, balance FROM accounts ORDER BY id ASC").fetchall()
    balances = {a["id"]: int(a["balance"]) for a in accounts if a["id"] in vis_accounts}
    account_names = {a["id"]: a["name"] for a in accounts if a["id"] in vis_accounts}

    met_ids = met_person_ids(conn, viewer_id)
    person_ids = {
        str(r["id"]) for r in conn.execute("SELECT id FROM people").fetchall()
    }

    def _safe_acc(acc: str) -> str:
        if acc == viewer_id or acc not in person_ids:
            return acc
        return person_ref_for_viewer(conn, acc, met_ids, storyteller=False)

    entries_rows = conn.execute(
        "SELECT id, event_seq, sim_time, entry_type, description FROM ledger_entries ORDER BY id ASC"
    ).fetchall()
    entries = []
    total_debits = 0
    total_credits = 0
    for er in entries_rows:
        lines = conn.execute(
            "SELECT account_id, delta FROM ledger_lines WHERE entry_id = ? ORDER BY id ASC",
            (er["id"],),
        ).fetchall()
        raw_lines = [(str(l["account_id"]), int(l["delta"])) for l in lines]
        projected = _project_ledger_entry_for_viewer(
            str(er["entry_type"]),
            str(er["description"]),
            raw_lines,
            viewer_id=viewer_id,
            vis_accounts=vis_accounts,
        )
        if projected is None:
            continue
        proj_lines, amt, proj_desc = projected
        safe_lines = [(_safe_acc(acc), d) for acc, d in proj_lines]
        debits = sum(-d for _, d in safe_lines if d < 0)
        credits = sum(d for _, d in safe_lines if d > 0)
        total_debits += debits
        total_credits += credits
        entries.append(
            {
                "id": int(er["id"]),
                "seq": int(er["event_seq"]),
                "time": er["sim_time"],
                "type": er["entry_type"],
                "description": proj_desc,
                "amount": amt,
                "lines": [{"account": acc, "delta": d} for acc, d in safe_lines],
            }
        )

    debts = []
    for d in conn.execute(
        """
        SELECT * FROM debts
        WHERE debtor_account_id = ? OR creditor_account_id = ?
        ORDER BY created_event_seq ASC
        """,
        (viewer_id, viewer_id),
    ).fetchall():
        item = dict(d)
        item.pop("situation_id", None)
        debts.append(item)

    viewer_bunk = conn.execute(
        "SELECT bunk_place_id, bunk_nights_left, bunk_nightly_rate, bunk_overdue_nights FROM people WHERE id = ?",
        (viewer_id,),
    ).fetchone()
    bunk_info: dict[str, Any] | None = None
    if viewer_bunk is not None and viewer_bunk["bunk_place_id"]:
        nights_left = int(viewer_bunk["bunk_nights_left"] or 0)
        rate = int(viewer_bunk["bunk_nightly_rate"] or 18)
        overdue = int(viewer_bunk["bunk_overdue_nights"] or 0)
        locked = bool(get_attribute(conn, viewer_id, "bunk_locked", False)) or nights_left <= 0
        warning = None
        if nights_left <= 0:
            warning = "No paid bunk nights left; your bunk is locked until you pay."
        elif nights_left == 1:
            warning = "Only 1 paid night left on your bunk."
        bunk_info = {
            "place_id": viewer_bunk["bunk_place_id"],
            "nights_left": nights_left,
            "nightly_rate": rate,
            "overdue_nights": overdue,
            "locked": locked,
            "warning": warning,
        }

    out_ledger: dict[str, Any] = {
        "balanced": len(errs) == 0 and total_debits == total_credits,
        "total_debits": total_debits,
        "total_credits": total_credits,
        "balances": balances,
        "account_names": account_names,
        "entries": entries,
        "debts": debts,
    }
    if bunk_info is not None:
        out_ledger["bunk"] = bunk_info
    return out_ledger


# ---------- Promises & Proposals ----------


def view_promises(
    conn: sqlite3.Connection,
    viewer_id: str,
    *,
    open_only: bool = False,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return promises involving viewer_id (promiser or promisee), or all promises for storyteller."""
    if storyteller:
        if open_only:
            rows = conn.execute(
                "SELECT * FROM promises WHERE status = 'open' ORDER BY created_event_seq ASC"
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM promises ORDER BY created_event_seq ASC").fetchall()
    else:
        if open_only:
            rows = conn.execute(
                """
                SELECT * FROM promises
                WHERE status = 'open' AND (promiser_id = ? OR promisee_id = ?)
                ORDER BY created_event_seq ASC
                """,
                (viewer_id, viewer_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM promises
                WHERE promiser_id = ? OR promisee_id = ?
                ORDER BY created_event_seq ASC
                """,
                (viewer_id, viewer_id),
            ).fetchall()

    return {
        "promises": [
            {
                "id": r["id"],
                "by": r["promiser_id"],
                "to": r["promisee_id"],
                "text": r["summary"],
                "status": r["status"],
                "due_at": r["due_at"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


def lookup_resolvable_promise(
    conn: sqlite3.Connection,
    viewer_id: str,
    promise_id: str,
) -> sqlite3.Row:
    """Pre-lookup filter: only the promiser can keep/break their own promise."""
    row = conn.execute(
        "SELECT * FROM promises WHERE id = ? AND promiser_id = ?",
        (promise_id, viewer_id),
    ).fetchone()
    if row is None:
        raise RefusalError("Unknown promise")
    return row


def lookup_viewer_proposal(
    conn: sqlite3.Connection,
    viewer_id: str,
    proposal_id: str,
) -> sqlite3.Row:
    """Pre-lookup filter: only the proposer can confirm/decline their own proposal."""
    row = conn.execute(
        "SELECT * FROM proposals WHERE id = ? AND proposer_id = ?",
        (proposal_id, viewer_id),
    ).fetchone()
    if row is None:
        raise RefusalError("Unknown proposal")
    return row


# ---------- Jobs ----------


def view_jobs(
    conn: sqlite3.Connection,
    viewer_id: str,
    *,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return open public jobs (local jobs first) and viewer's own active jobs."""
    p_row = conn.execute("SELECT location_id FROM people WHERE id = ?", (viewer_id,)).fetchone()
    here = p_row["location_id"] if p_row is not None else ""
    now = get_meta(conn, "current_time", "") or ""
    today = now[:10] if now else ""
    raw_avail = conn.execute(
        """
        SELECT * FROM jobs
        WHERE status = 'open'
        ORDER BY
            CASE WHEN location_id = ? THEN 0 ELSE 1 END,
            CASE WHEN job_kind = 'shift' THEN 0 WHEN job_kind = 'delivery' THEN 1 ELSE 2 END,
            id ASC
        """,
        (here,),
    ).fetchall()
    avail: list[sqlite3.Row] = []
    for r in raw_avail:
        if r["employer_id"] == viewer_id:
            continue
        if r["due_at"] and now and now > r["due_at"]:
            continue
        if r["job_kind"] == "berth" and r["subject_id"]:
            srow = conn.execute("SELECT status FROM ships WHERE id = ?", (r["subject_id"],)).fetchone()
            if srow is not None and srow["status"] not in ("berthed", "docked"):
                continue
        if r["job_kind"] == "shift" and today and r["last_completed_day"] == today:
            max_day = int(r["max_per_day"] or 1)
            if int(r["completed_today_count"] or 0) >= max_day:
                continue
        avail.append(r)
    if storyteller:
        active = conn.execute("SELECT * FROM jobs WHERE status = 'active' ORDER BY id ASC").fetchall()
    else:
        active = conn.execute(
            "SELECT * FROM jobs WHERE status = 'active' AND holder_id = ? ORDER BY id ASC",
            (viewer_id,),
        ).fetchall()

    met_ids = met_person_ids(conn, viewer_id)

    def _fmt(r: sqlite3.Row) -> dict[str, Any]:
        emp = (
            r["employer_id"]
            if storyteller or r["employer_id"] == viewer_id
            else person_ref_for_viewer(conn, str(r["employer_id"]), met_ids, storyteller=False)
        )
        item: dict[str, Any] = {
            "id": r["id"],
            "title": r["title"],
            "employer": emp,
            "place": r["location_id"],
            "pay": int(r["pay"]),
            "duration_hours": int(r["duration_hours"]),
            "kind": r["job_kind"],
            "status": r["status"],
        }
        if int(r["minutes_worked"] or 0) > 0:
            item["minutes_worked"] = int(r["minutes_worked"])
        if r["job_kind"] == "shift" and "partial_pay" in r.keys():
            item["partial_pay_allowed"] = bool(r["partial_pay"])
        if r["status"] == "active" and r["job_kind"] == "shift" and r["holder_id"] and now:
            from methuselah.time_flow import shift_early_leave_terms

            terms = shift_early_leave_terms(conn, r, str(r["holder_id"]), now)
            item["minutes_worked"] = terms["worked_minutes"]
            item["minutes_remaining"] = terms["remaining_minutes"]
            item["ends_at"] = terms["ends_at"]
            item["partial_pay_allowed"] = terms["partial_pay_allowed"]
            item["partial_pay_if_leave_now"] = terms["partial_pay_if_leave_now"]
            item["paused"] = terms["paused"]
        if int(r["meal_included"] or 0):
            item["includes_meal"] = True
        if r["slot"]:
            item["slot"] = r["slot"]
        if r["destination_place_id"]:
            item["destination"] = r["destination_place_id"]
        if r["recipient_id"]:
            item["recipient"] = (
                r["recipient_id"]
                if storyteller or r["recipient_id"] == viewer_id
                else person_ref_for_viewer(conn, str(r["recipient_id"]), met_ids, storyteller=False)
            )
        if r["due_at"]:
            item["due_at"] = r["due_at"]
        if r["notes"]:
            item["notes"] = r["notes"]
        if r["job_kind"] == "berth":
            sid = _ship_id_for_berth_job(conn, r)
            slink = berth_ship_link_for_viewer(conn, sid, met_ids, storyteller=storyteller)
            if slink is not None:
                item["ship_id"] = slink["ship_id"]
                item["ship_name"] = slink["ship_name"]
                if slink.get("departs_at"):
                    item["departs_at"] = slink["departs_at"]
                if slink.get("contacts"):
                    item["contacts"] = slink["contacts"]
        if storyteller and r["holder_id"]:
            item["holder"] = r["holder_id"]
        return item

    return {
        "available": [_fmt(r) for r in avail],
        "active": [_fmt(r) for r in active],
    }


# ---------- History ----------


PLAYER_VISIBLE_EVENT_TYPES = frozenset(
    {
        "transcript_recorded",
        "dialogue_talked",
        "dialogue_told",
        "proposal_confirmed",
        "ledger_posted",
        "promise_created",
        "promise_resolved",
        "job_taken",
        "job_progress",
        "job_ended",
        "job_worked",
        "meal_received",
        "notice_observed",
        "bunk_night_charged",
        "bunk_nights_added",
        "contract_offered",
        "contract_signed",
        "contract_activated",
        "contract_ended",
        "contract_upserted",
        "heir_named",
        "person_died",
        "player_switched",
        "ship_departed",
        "ship_arrived",
        "ship_lost",
        "ship_status_changed",
        "trace_added",
        "action_executed",
        "improvised_attempt_applied",
        "person_moved",
        "person_detail_recorded",
        "person_request_raised",
        "person_request_updated",
        "salvage_lot_stripped",
        "salvage_filing_inspected",
        "salvage_ticket_bought",
        "salvage_run_launched",
        "salvage_compartment_inspected",
        "salvage_compartment_worked",
        "salvage_find_resolved",
        "salvage_run_completed",
        "player_question_answered",
        "person_exchange_recorded",
        "campaign_unsealed",
    }
)


def _project_event_for_viewer(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    *,
    viewer_id: str,
    met_ids: set[str],
    vis_facts: set[str],
    vis_accounts: set[str],
    vis_contracts: set[str],
    vis_promise_ids: set[str],
    visited_windows: list[tuple[int, int, str]] | None = None,
    all_person_ids: set[str] | None = None,
    people_map: dict[str, tuple[str, str, str]] | None = None,
) -> dict[str, Any] | None:
    """Filter one event row and strip private/storyteller fields BEFORE search or about matching."""
    etype = row["event_type"]
    if row["visibility"] != "public" or etype not in PLAYER_VISIBLE_EVENT_TYPES:
        return None

    actor = row["actor_id"]
    payload = json.loads(row["payload_json"])
    safe_payload: dict[str, Any]

    if etype == "transcript_recorded":
        if actor != viewer_id and payload.get("with_person_id") != viewer_id:
            return None
        safe_payload = dict(payload)
        wp = safe_payload.get("with_person_id")
        if wp and wp != viewer_id:
            safe_payload["with_person_id"] = person_ref_for_viewer(conn, str(wp), met_ids)

    elif etype == "dialogue_talked":
        if actor != viewer_id and payload.get("person_id") != viewer_id:
            return None
        safe_payload = {
            "person_id": payload.get("person_id"),
            "topic": payload.get("topic", ""),
        }

    elif etype == "dialogue_told":
        if actor != viewer_id and payload.get("to_person_id") != viewer_id:
            return None
        if payload.get("fact_id") not in vis_facts:
            return None
        safe_payload = payload

    elif etype == "proposal_confirmed":
        if actor != viewer_id:
            return None
        safe_payload = payload

    elif etype == "ledger_posted":
        raw_lines = [
            (str(l.get("account_id", "")), int(l.get("delta", 0)))
            for l in (payload.get("lines") or [])
        ]
        projected = _project_ledger_entry_for_viewer(
            str(payload.get("entry_type", "")),
            str(payload.get("description", "")),
            raw_lines,
            viewer_id=viewer_id,
            vis_accounts=vis_accounts,
        )
        if projected is None:
            return None
        proj_lines, _, proj_desc = projected
        person_ids = (
            all_person_ids
            if all_person_ids is not None
            else {str(r["id"]) for r in conn.execute("SELECT id FROM people").fetchall()}
        )
        safe_lines_list = []
        for acc, d in proj_lines:
            if acc == viewer_id or acc not in person_ids:
                safe_acc = acc
            elif people_map is not None and acc in people_map:
                pname, pref, pstatus = people_map[acc]
                safe_acc = acc if (acc in met_ids or pstatus != "alive") else (pref or acc)
            else:
                safe_acc = person_ref_for_viewer(conn, acc, met_ids, storyteller=False)
            safe_lines_list.append({"account_id": safe_acc, "delta": d})
        safe_payload = {
            "entry_type": payload.get("entry_type"),
            "description": proj_desc,
            "lines": safe_lines_list,
        }

    elif etype == "promise_created":
        if payload.get("promiser_id") != viewer_id and payload.get("promisee_id") != viewer_id:
            return None
        safe_payload = payload

    elif etype == "promise_resolved":
        if payload.get("promise_id") not in vis_promise_ids:
            return None
        safe_payload = payload

    elif etype in ("job_taken", "job_worked", "job_progress", "meal_received", "notice_observed"):
        if actor != viewer_id and payload.get("person_id") != viewer_id:
            return None
        safe_payload = payload

    elif etype in ("person_detail_recorded", "person_request_raised", "person_request_updated", "player_question_answered"):
        if actor != viewer_id and payload.get("person_id") not in met_ids:
            return None
        safe_payload = payload

    elif etype == "person_exchange_recorded":
        if actor != viewer_id and payload.get("player_id") != viewer_id:
            return None
        safe_payload = payload

    elif etype in ("bunk_night_charged", "bunk_nights_added"):
        if actor != viewer_id and payload.get("person_id") != viewer_id:
            return None
        safe_payload = payload

    elif etype == "job_ended":
        if actor != viewer_id:
            return None
        safe_payload = payload

    elif etype in (
        "contract_offered",
        "contract_signed",
        "contract_activated",
        "contract_ended",
        "contract_upserted",
    ):
        cid = payload.get("contract_id")
        if not cid or cid not in vis_contracts:
            return None
        safe_payload = {k: v for k, v in payload.items() if k != "situation_id"}

    elif etype == "heir_named":
        if (
            payload.get("person_id") != viewer_id
            and payload.get("heir_id") != viewer_id
            and payload.get("named_person_id") != viewer_id
        ):
            return None
        safe_payload = payload

    elif etype == "player_switched":
        if payload.get("new_player_id") != viewer_id and payload.get("previous_player_id") != viewer_id:
            return None
        safe_payload = payload

    elif etype == "person_died":
        pid = payload.get("person_id")
        name = payload.get("name")
        if not name and pid:
            if people_map is not None and str(pid) in people_map and people_map[str(pid)][0]:
                name = people_map[str(pid)][0]
            else:
                p_row = conn.execute("SELECT name FROM people WHERE id = ?", (pid,)).fetchone()
                name = p_row["name"] if p_row else pid
        safe_payload = {
            "person_id": pid,
            "name": name,
            "date": payload.get("date") or str(row["sim_time"])[:10],
        }
        if payload.get("official_cause"):
            safe_payload["cause"] = payload["official_cause"]

    elif etype == "person_moved":
        if actor != viewer_id:
            return None
        safe_payload = payload

    elif etype == "ship_departed":
        safe_payload = {
            k: payload[k]
            for k in ("ship_id", "destination", "expected_return_at")
            if k in payload
        }

    elif etype == "ship_arrived":
        safe_payload = {
            k: payload[k]
            for k in ("ship_id", "berth_place_id", "status", "condition", "outcome")
            if k in payload
        }

    elif etype == "ship_lost":
        safe_payload = {
            k: payload[k]
            for k in ("ship_id", "outcome")
            if k in payload
        }

    elif etype == "ship_status_changed":
        # Public ship movement only — strip private/storyteller `note`!
        safe_payload = {
            "ship_id": payload.get("ship_id"),
            "status": payload.get("status"),
        }
        if "condition" in payload:
            safe_payload["condition"] = payload["condition"]

    elif etype == "trace_added":
        if payload.get("visibility", "public") != "public":
            return None
        rfid = payload.get("reveals_fact_id")
        if rfid and rfid not in vis_facts:
            return None
        # Only show traces the viewer was actually in the room to witness (or public death notices).
        trace_place = payload.get("place_id") or row["location_id"]
        trace_seq = int(row["seq"])
        is_death_notice = payload.get("channel") == "death_notice"
        if visited_windows is not None and not is_death_notice:
            was_in_room = any(
                pl == trace_place and w_start <= trace_seq <= w_end
                for w_start, w_end, pl in visited_windows
            )
            if not was_in_room:
                return None
        safe_payload = {
            k: payload[k]
            for k in ("trace_id", "place_id", "channel", "title", "summary", "reveals_fact_id")
            if k in payload
        }
        if "trace_id" in safe_payload:
            safe_payload["trace_id"] = _public_trace_id(
                safe_payload["trace_id"],
                payload.get("situation_id"),
                sim_time=row["sim_time"],
                place_id=payload.get("place_id"),
                summary=payload.get("summary"),
            )

    elif etype == "action_executed":
        if actor != viewer_id:
            return None
        safe_payload = {
            "action_id": payload.get("action_id"),
            "succeeded": payload.get("succeeded"),
        }

    elif etype == "improvised_attempt_applied":
        if actor != viewer_id:
            return None
        safe_payload = payload

    elif etype == "campaign_unsealed":
        safe_payload = {"unsealed": True}

    elif etype.startswith("salvage_"):
        if actor != viewer_id and payload.get("player_id") != viewer_id:
            return None
        safe_payload = payload

    else:
        return None

    return {
        "seq": int(row["seq"]),
        "time": row["sim_time"],
        "type": etype,
        "actor": actor,
        "place": row["location_id"],
        "payload": safe_payload,
    }


_PLAYER_VISIBLE_EVENT_TYPES_SQL = ",".join(
    f"'{et}'" for et in sorted(PLAYER_VISIBLE_EVENT_TYPES)
)


def _extract_searchable_values(obj: Any, *, met_names: dict[str, str] | None = None) -> str:
    """Collect searchable leaf values from an event dict, NEVER matching JSON key names like 'lines'."""
    parts: list[str] = []

    def _walk(val: Any) -> None:
        if val is None or isinstance(val, bool):
            return
        if isinstance(val, str):
            parts.append(val)
            if "-" in val or "_" in val:
                parts.append(val.replace("-", " ").replace("_", " "))
            if met_names and val in met_names:
                parts.append(met_names[val])
        elif isinstance(val, (int, float)):
            parts.append(str(val))
        elif isinstance(val, list):
            for item in val:
                _walk(item)
        elif isinstance(val, dict):
            for v in val.values():
                _walk(v)

    _walk(obj)
    return " ".join(parts).lower()


def view_history(
    conn: sqlite3.Connection,
    viewer_id: str,
    *,
    about: str | None = None,
    search: str | None = None,
    storyteller: bool = False,
    limit: int = 200,
    _ctx: _ViewerProjectionContext | None = None,
) -> dict[str, Any]:
    """Return viewer-filtered event history (or complete storyteller history).

    Loads projection state once per call and slices to `limit` before projecting
    unfiltered history so latency stays flat even on multi-year saves.
    """
    matched: list[dict[str, Any]] = []
    about_low = about.lower() if about else None
    search_low = search.lower() if search else None

    if storyteller:
        if not about_low and not search_low and limit:
            rows = conn.execute(
                "SELECT * FROM events ORDER BY seq DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            rows = list(reversed(rows))
            for r in rows:
                entry = {
                    "seq": int(r["seq"]),
                    "time": r["sim_time"],
                    "type": r["event_type"],
                    "actor": r["actor_id"],
                    "place": r["location_id"],
                    "payload": json.loads(r["payload_json"]),
                }
                matched.append(resolve_person_tokens(conn, viewer_id, entry, storyteller=True))
        else:
            cur = conn.execute("SELECT * FROM events ORDER BY seq DESC")
            for r in cur:
                entry = {
                    "seq": int(r["seq"]),
                    "time": r["sim_time"],
                    "type": r["event_type"],
                    "actor": r["actor_id"],
                    "place": r["location_id"],
                    "payload": json.loads(r["payload_json"]),
                }
                entry = resolve_person_tokens(conn, viewer_id, entry, storyteller=True)
                all_names = {
                    str(pr["id"]): str(pr["name"])
                    for pr in conn.execute("SELECT id, name FROM people").fetchall()
                    if pr["name"]
                }
                blob = _extract_searchable_values(entry, met_names=all_names)
                if about_low and about_low not in blob:
                    continue
                if search_low and search_low not in blob:
                    continue
                matched.append(entry)
                if limit and len(matched) >= limit:
                    break
            matched.reverse()
        return {"events": matched, "total": len(matched)}

    vis_facts = player_visible_fact_ids(conn, viewer_id)
    if about:
        hidden_check = conn.execute(
            "SELECT id FROM facts WHERE id = ? AND visibility = 'hidden'",
            (about,),
        ).fetchone()
        if hidden_check is not None and about not in vis_facts:
            return {"events": [], "total": 0}

    ctx = _ctx if _ctx is not None else _build_viewer_projection_context(conn, viewer_id)
    vis_accounts = visible_account_ids_for_viewer(conn, viewer_id)
    vis_contracts = visible_contract_ids_for_viewer(conn, viewer_id)
    met_ids = ctx.met_ids
    vis_promise_ids = {
        r["id"]
        for r in conn.execute(
            "SELECT id FROM promises WHERE promiser_id = ? OR promisee_id = ?",
            (viewer_id, viewer_id),
        ).fetchall()
    }
    switch_row = conn.execute(
        """
        SELECT MAX(seq) AS s FROM events
        WHERE event_type = ?
          AND json_extract(payload_json, '$.new_player_id') = ?
        """,
        ("player_switched", viewer_id),
    ).fetchone()
    active_from_seq = int(switch_row["s"]) if (switch_row and switch_row["s"] is not None) else 0
    viewer_row = conn.execute("SELECT location_id FROM people WHERE id = ?", (viewer_id,)).fetchone()
    move_rows = conn.execute(
        """
        SELECT seq, payload_json FROM events
        WHERE event_type = 'person_moved' AND actor_id = ? AND seq >= ?
        ORDER BY seq ASC
        """,
        (viewer_id, active_from_seq),
    ).fetchall()
    visited_windows: list[tuple[int, int, str]] = []
    inf_seq = 10**12
    if move_rows:
        first_from = json.loads(move_rows[0]["payload_json"]).get("from_place_id")
        if first_from:
            visited_windows.append((active_from_seq, int(move_rows[0]["seq"]), str(first_from)))
        for idx, mr in enumerate(move_rows):
            mp = json.loads(mr["payload_json"])
            to_pid = mp.get("to_place_id")
            w_start = int(mr["seq"])
            w_end = int(move_rows[idx + 1]["seq"]) if idx + 1 < len(move_rows) else inf_seq
            if to_pid:
                visited_windows.append((w_start, w_end, str(to_pid)))
    elif viewer_row and viewer_row["location_id"]:
        visited_windows.append((active_from_seq, inf_seq, str(viewer_row["location_id"])))

    cur = conn.execute(
        f"""
        SELECT * FROM events
        WHERE visibility = 'public' AND event_type IN ({_PLAYER_VISIBLE_EVENT_TYPES_SQL})
        ORDER BY seq DESC
        """
    )
    if not about_low and not search_low:
        # Slice to `limit` BEFORE calling project_output_for_viewer.
        raw_slice: list[dict[str, Any]] = []
        for r in cur:
            entry = _project_event_for_viewer(
                conn,
                r,
                viewer_id=viewer_id,
                met_ids=met_ids,
                vis_facts=vis_facts,
                vis_accounts=vis_accounts,
                vis_contracts=vis_contracts,
                vis_promise_ids=vis_promise_ids,
                visited_windows=visited_windows,
                all_person_ids=ctx.all_person_ids,
                people_map=ctx.people_map,
            )
            if entry is None:
                continue
            raw_slice.append(entry)
            if limit and len(raw_slice) >= limit:
                break
        raw_slice.reverse()
        matched = [
            project_output_for_viewer(conn, viewer_id, entry, storyteller=False, _ctx=ctx)
            for entry in raw_slice
        ]
    else:
        # Fourth review Finding 11: finalize viewer projection BEFORE matching --about / --search
        # so hidden unmet IDs/names never match and displayed opaque refs DO match.
        # Reuse `ctx` so metadata is loaded once per call, and stop as soon as `limit` match.
        met_names_map = {
            pid: pname
            for pid, (pname, _pref, pstatus) in ctx.people_map.items()
            if pname and (pid in met_ids or pstatus != "alive")
        }
        for r in cur:
            entry = _project_event_for_viewer(
                conn,
                r,
                viewer_id=viewer_id,
                met_ids=met_ids,
                vis_facts=vis_facts,
                vis_accounts=vis_accounts,
                vis_contracts=vis_contracts,
                vis_promise_ids=vis_promise_ids,
                visited_windows=visited_windows,
                all_person_ids=ctx.all_person_ids,
                people_map=ctx.people_map,
            )
            if entry is None:
                continue
            entry = project_output_for_viewer(conn, viewer_id, entry, storyteller=False, _ctx=ctx)
            blob = _extract_searchable_values(entry, met_names=met_names_map)
            if about_low and about_low not in blob:
                continue
            if search_low and search_low not in blob:
                continue
            matched.append(entry)
            if limit and len(matched) >= limit:
                break
        matched.reverse()

    return {"events": matched, "total": len(matched)}


# ---------- Brief ----------


def view_brief(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    sim_time: str,
    game_minute: int,
    *,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return bounded public scene brief (and optional storyteller_only section)."""
    viewer_id = player_row["id"]
    place_id = player_row["location_id"]
    place = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
    met_ids = met_person_ids(conn, viewer_id)
    present = people_at_place(conn, place_id, sim_time, exclude_id=viewer_id)

    active_job = conn.execute(
        "SELECT id, title FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC LIMIT 1",
        (viewer_id,),
    ).fetchone()

    open_promises = [
        {
            "id": p["id"],
            "to": p["to"],
            "text": p["text"],
            "due_at": p["due_at"],
        }
        for p in view_promises(conn, viewer_id, open_only=True, storyteller=False)["promises"]
    ]
    pending_proposals = [
        {"id": r["id"], "action": r["action_type"], "summary": r["summary"]}
        for r in conn.execute(
            "SELECT * FROM proposals WHERE status = 'pending' AND proposer_id = ? ORDER BY created_event_seq ASC",
            (viewer_id,),
        ).fetchall()
    ]

    public_section = {
        "time": sim_time,
        "game_minute": game_minute,
        "place": {
            "id": place["id"] if place else place_id,
            "name": place["name"] if place else place_id,
            "open_hours": format_open_hours(place["open_hours_json"]) if place else "24h",
        },
        "player": {
            "id": viewer_id,
            "name": player_row["name"],
            "money": account_balance(conn, viewer_id),
            "place": place_id,
            "job": active_job["id"] if active_job else None,
            "heir": player_row["heir_id"],
            "heir_registered": bool(player_row["heir_registered"]),
            "bunk_paid_until": player_row["bunk_paid_until"],
        },
        "people": [
            format_person_for_viewer(
                r,
                met_ids,
                seen_as=effective_person_seen_as(conn, r, sim_time),
                activity=act,
                storyteller=False,
            )
            for r, _, act in present
        ],
        "known_facts": known_facts_for_viewer(conn, viewer_id),
        "promises": open_promises,
        "traces": visible_traces(conn, viewer_id, storyteller=False),
        "pending_proposals": pending_proposals,
    }

    if not storyteller:
        return {"public": public_section}

    all_knowledge: dict[str, list[dict[str, Any]]] = {}
    for pr in conn.execute("SELECT id FROM people ORDER BY id ASC").fetchall():
        pid = pr["id"]
        all_knowledge[pid] = [
            {
                "fact": c["fact_id"],
                "belief": c["belief"],
                "source": c["source_detail"] or c["source_type"],
                "source_person": c["source_person_id"],
                "time": c["learned_at"],
                "keep_source_private": c["keep_source_private"],
                "accurate": c["is_accurate"],
            }
            for c in person_claims(conn, pid)
        ]

    hidden_facts = [
        {
            "id": r["id"],
            "summary": r["summary"],
            "truth": bool(r["is_true"]),
            "about": json.loads(r["about_json"]),
            "details": json.loads(r["details_json"]),
        }
        for r in conn.execute("SELECT * FROM facts WHERE visibility = 'hidden' ORDER BY id ASC").fetchall()
    ]

    ships_map: dict[str, Any] = {}
    for s in conn.execute("SELECT * FROM ships ORDER BY id ASC").fetchall():
        sid = s["id"]
        ships_map[sid] = {
            "id": sid,
            "name": s["name"],
            "kind": s["ship_kind"],
            "status": s["status"],
            "outcome": s["outcome"],
            "condition": s["condition"],
            "berth": s["berth_place_id"],
            "crew": json.loads(s["crew_ids_json"]),
            "seal_repaired": bool(get_attribute(conn, sid, "seal_repaired", False)),
        }

    situations_map: dict[str, Any] = {}
    for sit in conn.execute("SELECT * FROM situations ORDER BY id ASC").fetchall():
        situations_map[sit["id"]] = {
            "id": sit["id"],
            "name": sit["name"],
            "status": sit["status"],
            "resolved": bool(sit["resolved"]),
            "outcome": sit["resolved_outcome"],
            "summary": sit["resolved_summary"],
            "bindings": json.loads(sit["bindings_json"]),
        }

    all_traces = visible_traces(conn, viewer_id, storyteller=True)

    return {
        "public": public_section,
        "storyteller_only": {
            "all_knowledge": all_knowledge,
            "hidden_facts": hidden_facts,
            "ships": ships_map,
            "situations": situations_map,
            "traces": all_traces,
        },
    }


def filter_talk_response(resp: dict[str, Any], *, storyteller: bool = False) -> dict[str, Any]:
    """Ensure player-facing talk responses have uniform shape with no storyteller-only fields, fact IDs, or truth values."""
    if storyteller:
        return resp
    out = {k: v for k, v in resp.items() if k not in ("storyteller_only", "reply", "repeated")}
    if isinstance(out.get("topics"), list):
        out["topics"] = [
            {k: v for k, v in t.items() if k not in ("reveals", "fact", "truth")}
            for t in out["topics"]
            if isinstance(t, dict)
        ]
    else:
        out["topics"] = []
    for key in ("shared", "notes"):
        if isinstance(out.get(key), list):
            out[key] = [
                {k: v for k, v in s.items() if k not in ("fact", "truth", "raw_belief")}
                for s in out[key]
                if isinstance(s, dict)
            ]
    return out


@lru_cache(maxsize=8)
def _parse_bundle_people_meta(
    raw: str,
) -> tuple[dict[str, str], dict[str, dict[str, str]], tuple[str, ...]]:
    """Parse frozen `content_bundle_json` once per unique raw bundle string."""
    if not raw or raw == "{}":
        return {}, {}, ()
    try:
        bundle = json.loads(raw)
    except (ValueError, TypeError):
        return {}, {}, ()
    referred_as: dict[str, str] = {}
    stage_dirs: dict[str, dict[str, str]] = {}
    for p in bundle.get("people") or []:
        if not isinstance(p, dict) or not p.get("id"):
            continue
        pid = str(p["id"])
        ref_as = str(p.get("referred_as") or "").strip()
        if ref_as:
            referred_as[pid] = ref_as
        sd = p.get("stage_directions")
        if isinstance(sd, dict):
            stage_dirs[pid] = {
                "voice": str(sd.get("voice") or "").strip(),
                "mood": str(sd.get("mood") or "").strip(),
                "open_want": str(sd.get("open_want") or "").strip(),
                "manner": str(sd.get("manner") or "").strip(),
            }
    opening = bundle.get("opening") or {}
    known_places = tuple(str(x) for x in (opening.get("known_places") or []) if x)
    return referred_as, stage_dirs, known_places


def _authored_stage_directions_map(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Read authored visible `stage_directions` from the save's frozen content bundle."""
    raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
    return _parse_bundle_people_meta(raw)[1]


def _directions_for_person(
    person_row: sqlite3.Row,
    authored_map: dict[str, dict[str, str]],
) -> dict[str, str]:
    """Build uniform 6-key stage directions for a resident in `scene`.

    Every resident—whether holding a secret or not—receives the exact same keys
    sourced only from authored public fields, never from private `wants` or `knows`.
    """
    pid = str(person_row["id"])
    sd = authored_map.get(pid) or {}
    greeting = str(person_row["greeting"] or "").strip() if "greeting" in person_row.keys() else ""
    refusal = str(person_row["refusal_reply"] or "").strip() if "refusal_reply" in person_row.keys() else ""
    return {
        "voice": sd.get("voice") or "Plain-spoken and practical.",
        "mood": sd.get("mood") or "Steady and occupied with the day.",
        "open_want": sd.get("open_want") or "Get through the shift without trouble.",
        "manner": sd.get("manner") or "Keeps an eye on the room while listening.",
        "greeting": greeting or "A brief nod and a quiet hello.",
        "refusal": refusal or "Fair enough. Ask again if you change your mind.",
    }


def _scene_digest(value: Any) -> str:
    blob = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def _load_scene_seen(conn: sqlite3.Connection, viewer_id: str) -> dict[str, Any]:
    empty: dict[str, Any] = {
        "places": {},
        "exits": {},
        "people": {},
        "people_seen_as": {},
        "notices": [],
        "pending": None,
    }
    try:
        row = conn.execute(
            "SELECT value FROM runtime_meta WHERE key = ?",
            (f"scene_seen:{viewer_id}",),
        ).fetchone()
    except sqlite3.Error:
        return empty
    if row is None:
        return empty
    try:
        loaded = json.loads(row["value"])
        if isinstance(loaded, dict):
            pend = loaded.get("pending")
            return {
                "places": dict(loaded.get("places") or {}),
                "exits": dict(loaded.get("exits") or {}),
                "people": dict(loaded.get("people") or {}),
                "people_seen_as": dict(loaded.get("people_seen_as") or {}),
                "notices": list(loaded.get("notices") or []),
                "pending": dict(pend) if isinstance(pend, dict) else None,
            }
    except (ValueError, TypeError):
        pass
    return empty


def _commit_pending_scene_seen(seen_state: dict[str, Any]) -> None:
    pend = seen_state.get("pending")
    if not isinstance(pend, dict):
        seen_state["pending"] = None
        return
    pid = pend.get("place_id")
    if pid:
        if pend.get("place_hash"):
            seen_state["places"][str(pid)] = str(pend["place_hash"])
        if pend.get("exits_hash"):
            seen_state["exits"][str(pid)] = str(pend["exits_hash"])
    for pk, ph in (pend.get("people") or {}).items():
        if pk:
            seen_state["people"][str(pk)] = str(ph)
    for pk, sa in (pend.get("people_seen_as") or {}).items():
        if pk:
            seen_state["people_seen_as"][str(pk)] = str(sa)
    notices = set(seen_state.get("notices") or [])
    for nid in pend.get("notices") or []:
        if nid:
            notices.add(str(nid))
    seen_state["notices"] = sorted(notices)
    seen_state["pending"] = None


def _latest_arrival_seq(conn: sqlite3.Connection, viewer_id: str, place_id: str) -> int:
    row = conn.execute(
        """
        SELECT seq FROM events
        WHERE event_type = ? AND actor_id = ? AND location_id = ?
        ORDER BY seq DESC LIMIT 1
        """,
        ("person_moved", viewer_id, place_id),
    ).fetchone()
    return int(row["seq"]) if row is not None else 0


def _player_stopped_in_pending_place(
    conn: sqlite3.Connection, viewer_id: str, pending: dict[str, Any]
) -> bool:
    """Return True iff the player actually stopped in `pending['place_id']` before leaving
    (performed any non-move action or waited there), rather than passing straight through on a walk.
    """
    pend_place = str(pending.get("place_id") or "")
    arrived_seq = int(pending.get("arrived_seq", 0))
    if not pend_place:
        return False
    dep = conn.execute(
        """
        SELECT seq FROM events
        WHERE event_type = ? AND actor_id = ? AND seq > ? AND location_id != ?
        ORDER BY seq ASC LIMIT 1
        """,
        ("person_moved", viewer_id, arrived_seq, pend_place),
    ).fetchone()
    if dep is None:
        return True
    dep_seq = int(dep["seq"])

    act_row = conn.execute(
        """
        SELECT 1 FROM events
        WHERE seq > ? AND seq < ? AND actor_id = ?
          AND event_type NOT IN (?, ?)
        LIMIT 1
        """,
        (arrived_seq, dep_seq, viewer_id, "person_moved", "notice_observed"),
    ).fetchone()
    if act_row is not None:
        return True

    clk_rows = conn.execute(
        """
        SELECT payload_json FROM events
        WHERE seq > ? AND seq < ? AND event_type = ?
        """,
        (arrived_seq, dep_seq, "clock_advanced"),
    ).fetchall()
    for cr in clk_rows:
        try:
            cp = json.loads(cr["payload_json"])
        except (ValueError, TypeError):
            continue
        reason = str(cp.get("reason") or "")
        if not (reason.startswith("move:") or reason.startswith("walk:")):
            return True
    return False


def _save_scene_seen(conn: sqlite3.Connection, viewer_id: str, state: dict[str, Any]) -> None:
    try:
        conn.execute(
            "INSERT OR REPLACE INTO runtime_meta (key, value) VALUES (?, ?)",
            (
                f"scene_seen:{viewer_id}",
                json.dumps(state, sort_keys=True, ensure_ascii=True, separators=(",", ":")),
            ),
        )
    except sqlite3.Error:
        pass


def _build_available_here(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    place_id: str,
    sim_time: str,
    *,
    met_ids: set[str],
    present_rows: dict[str, sqlite3.Row],
    jobs_data: dict[str, Any],
    act_data: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build ONE short, player-safe `available_here` catalog for the current room and people present.

    Covers every kind of thing the engine can sell, start, or teach right here and now:
    courses, teachers/apprenticeships, lodging, counter food, repairs, passages/berths,
    jobs, raised personal requests, and visible situation actions.
    Strictly respects viewer visibility (never leaks unmet names, unraised requests, or
    undiscovered ship faults).
    """
    from methuselah import courses as courses_mod
    from methuselah.details_and_requests import person_visible_requests
    from methuselah.improvise import _physical_fault_context
    from methuselah.lodging import _is_food_vendor, bunk_status_for_person, lodging_provider_info
    from methuselah.refs import person_ref_token
    from methuselah.skills import RANK_ORDER, effective_skill_rank, skill_catalog

    viewer_id = str(player_row["id"])
    items: list[dict[str, Any]] = []

    def _cmd_person(pid: str) -> str:
        prow = present_rows.get(pid)
        if pid in met_ids:
            return pid
        if prow is not None and prow["opaque_ref"]:
            return str(prow["opaque_ref"])
        return pid

    # 1. Courses hosted at this place
    for co in courses_mod.list_courses(conn, viewer_id, sim_time):
        if str(co.get("location_id") or "") != place_id:
            continue
        if co.get("certified"):
            continue
        cid = str(co["id"])
        enr = co.get("enrollment")
        cdef = courses_mod.course_catalog(conn).get(cid) or {}
        examiner_id = str(cdef.get("examiner_id") or "")
        with_tok = person_ref_token(examiner_id) if examiner_id and examiner_id in present_rows else None
        if isinstance(enr, dict):
            drills_done = int(enr.get("drills_done") or 0)
            drills_req = int(enr.get("drills_required") or 0)
            if drills_done < drills_req:
                entry: dict[str, Any] = {
                    "kind": "course",
                    "id": cid,
                    "name": f"{co['name']} — suit/course drill",
                    "price_scrip": 0,
                    "drill_hours": int(co.get("drill_hours") or 4),
                    "drills_done": drills_done,
                    "drills_required": drills_req,
                    "exam_minutes": int(co.get("exam_minutes") or 120),
                    "retake_fee": int(co.get("retake_fee") or 0),
                    "duration": f"{int(co.get('drill_hours') or 4)}h ({drills_done}/{drills_req} drills done)",
                    "command": ["course", "drill", cid],
                }
            else:
                attempts = int(enr.get("exam_attempts") or 0)
                fee = int(co.get("retake_fee") or 0) if attempts > 0 else 0
                entry = {
                    "kind": "course",
                    "id": cid,
                    "name": f"{co['name']} — practical exam",
                    "price_scrip": fee,
                    "exam_minutes": int(co.get("exam_minutes") or 120),
                    "retake_fee": int(co.get("retake_fee") or 0),
                    "duration": f"{int(co.get('exam_minutes') or 120)}m",
                    "command": ["course", "exam", cid],
                }
        else:
            drills_req = int(co.get("drills_required") or 0)
            exam_m = int(co.get("exam_minutes") or 120)
            dur_txt = (
                f"{drills_req} drill day(s) + {exam_m}m exam" if drills_req > 0 else f"{exam_m}m practical exam"
            )
            entry = {
                "kind": "course",
                "id": cid,
                "name": str(co["name"]),
                "price_scrip": int(co.get("price") or 0),
                "drill_hours": int(co.get("drill_hours") or 4),
                "drills_required": drills_req,
                "exam_minutes": exam_m,
                "retake_fee": int(co.get("retake_fee") or 0),
                "duration": dur_txt,
                "command": ["course", "enroll", cid],
            }
            try:
                courses_mod._check_course_prerequisites(conn, cdef, viewer_id, sim_time)
            except RefusalError as exc:
                entry["note"] = str(exc)
        if with_tok:
            entry["with"] = with_tok
        items.append(entry)

    # 2. Teachers & active apprenticeships with masters currently present here
    from methuselah.skills import (
        APPRENTICE_REFERENCE_HOURS,
        APPRENTICE_SESSION_HOURS,
        next_rank_progress,
        teacher_bench_hours,
    )

    skill_cat = skill_catalog(conn)
    active_appr_keys: set[tuple[str, str]] = set()
    for arow in conn.execute(
        "SELECT * FROM apprenticeships WHERE apprentice_id = ? AND status = 'active' ORDER BY started_at ASC",
        (viewer_id,),
    ).fetchall():
        mid = str(arow["master_id"])
        sid = str(arow["skill_id"])
        active_appr_keys.add((mid, sid))
        if mid not in present_rows:
            continue
        m_row = present_rows[mid]
        _, m_act = effective_person_location(conn, m_row, sim_time)
        if "sleeping" in str(m_act or "").lower():
            continue
        wp_id, wp_name, bench_hours = teacher_bench_hours(conn, m_row)
        # Lessons run at the trade's workplace, never in a bunk aisle or off-shift room.
        if wp_id and place_id != wp_id:
            continue
        sname = str((skill_cat.get(sid) or {}).get("name") or sid)
        sessions_done = int(arow["sessions_done"] or 0)
        hours_done = sessions_done * APPRENTICE_SESSION_HOURS
        hours_owed = max(0, APPRENTICE_REFERENCE_HOURS - hours_done)
        prog = next_rank_progress(conn, viewer_id, sid, sim_time, master_id=mid)
        note_parts = [f"{sessions_done} sessions done ({hours_done}h), {hours_owed}h owed toward reference"]
        if prog.get("next_rank"):
            note_parts.append(f"standing: {prog['current_rank']} -> {prog['next_rank']}")
        if bench_hours:
            note_parts.append(f"bench hours: {bench_hours}")
        items.append(
            {
                "kind": "teacher",
                "id": str(arow["id"]),
                "name": f"Apprenticeship training in {sname}",
                "with": person_ref_token(mid),
                "skill": sid,
                "price_scrip": 0,
                "duration": "3h",
                "workplace": wp_name,
                "bench_hours": bench_hours or None,
                "note": "; ".join(note_parts),
                "command": ["apprentice", "train", str(arow["id"])],
            }
        )

    if present_rows:
        placeholders = ",".join("?" for _ in present_rows)
        sk_rows = conn.execute(
            f"""
            SELECT person_id, skill_id
            FROM person_skills
            WHERE person_id IN ({placeholders})
            ORDER BY skill_id ASC, level DESC, person_id ASC
            """,
            tuple(present_rows.keys()),
        ).fetchall()
        for sr in sk_rows:
            mid = str(sr["person_id"])
            sid = str(sr["skill_id"])
            if (mid, sid) in active_appr_keys:
                continue
            sdef = skill_cat.get(sid)
            if not sdef:
                continue
            rank = effective_skill_rank(conn, mid, sid, sim_time)
            if RANK_ORDER.get(rank, 0) < RANK_ORDER["expert"]:
                continue
            is_met = mid in met_ids
            has_public_rep = any(
                isinstance(m, dict)
                and str(m.get("person_id") or "") == mid
                and str(m.get("reputation") or "").strip()
                for m in (sdef.get("masters") or [])
            )
            if not is_met and not has_public_rep:
                continue
            fee = int(sdef.get("apprentice_fee", 240))
            wp_id, wp_name, bench_hours = teacher_bench_hours(conn, present_rows[mid])
            note_bits = ["fee waived with strong trust or debt"]
            if wp_name and bench_hours:
                note_bits.append(f"lessons at {wp_name} ({bench_hours})")
            elif wp_name:
                note_bits.append(f"lessons at {wp_name}")
            items.append(
                {
                    "kind": "teacher",
                    "name": f"Apprenticeship in {sdef.get('name', sid)}",
                    "with": person_ref_token(mid),
                    "master_id": mid if is_met else None,
                    "skill": sid,
                    "price_scrip": fee,
                    "duration": "3h sessions",
                    "workplace": wp_name,
                    "bench_hours": bench_hours or None,
                    "note": "; ".join(note_bits),
                    "command": ["apprentice", "ask", _cmd_person(mid), "--skill", sid, "--fee", str(fee)],
                }
            )

    # 3. Lodging (present lodging provider)
    bunk_info = bunk_status_for_person(conn, player_row)
    for pid, prow in sorted(present_rows.items()):
        linfo = lodging_provider_info(conn, pid, player_row=player_row)
        if linfo is None:
            continue
        rate = int(linfo["nightly_rate"])
        unit_label = str(bunk_info.get("unit") or "bunk")
        nights_left = int(bunk_info.get("nights_left") or 0)
        items.append(
            {
                "kind": "lodging",
                "name": f"Pay bunk nights ({unit_label})",
                "with": person_ref_token(pid),
                "price_scrip": rate,
                "note": f"{rate} scrip per night ({nights_left} paid night{'' if nights_left == 1 else 's'} left)",
                "command": ["pay", _cmd_person(pid), str(rate), "--for", "1 bunk night", "--nights", "1"],
            }
        )

    # 4. Counter food & drink (present food vendor at their counter)
    for pid, prow in sorted(present_rows.items()):
        if _is_food_vendor(conn, pid) and str(prow["job_place_id"] or "") == place_id:
            target = _cmd_person(pid)
            items.append(
                {
                    "kind": "food",
                    "name": "Hot bowl of noodles",
                    "with": person_ref_token(pid),
                    "price_scrip": 6,
                    "duration": "10m",
                    "command": ["pay", target, "6", "--for", "hot bowl of noodles"],
                }
            )
            items.append(
                {
                    "kind": "food",
                    "name": "Cup of tea",
                    "with": person_ref_token(pid),
                    "price_scrip": 2,
                    "duration": "5m",
                    "command": ["pay", target, "2", "--for", "cup of tea"],
                }
            )

    # 4b. Deck 1 bot-rental kiosk rentals & suit battery swaps (when clerk is on duty)
    from methuselah.lodging import _is_kiosk_clerk

    for pid, prow in sorted(present_rows.items()):
        if _is_kiosk_clerk(conn, pid) and str(prow["job_place_id"] or "") == place_id:
            _, k_act = effective_person_location(conn, prow, sim_time)
            if "sleeping" in str(k_act or "").lower():
                continue
            target = _cmd_person(pid)
            items.append(
                {
                    "kind": "rental",
                    "name": "4-hour loader-bot shift rental",
                    "with": person_ref_token(pid),
                    "price_scrip": 22,
                    "duration": "4h",
                    "command": ["pay", target, "22", "--for", "4-hour loader-bot shift rental"],
                }
            )
            items.append(
                {
                    "kind": "rental",
                    "name": "8-hour full-day loader-bot rental",
                    "with": person_ref_token(pid),
                    "price_scrip": 40,
                    "duration": "8h",
                    "command": ["pay", target, "40", "--for", "8-hour full-day loader-bot rental"],
                }
            )
            items.append(
                {
                    "kind": "rental",
                    "name": "Suit battery pack swap",
                    "with": person_ref_token(pid),
                    "price_scrip": 4,
                    "command": ["pay", target, "4", "--for", "suit battery swap"],
                }
            )

    # 4c. Live claimable station noticeboard items right here (e.g. Locker 18, swap shelf, items for sale)
    from methuselah.boards import visible_board_items_at_place

    for b_item in visible_board_items_at_place(conn, place_id=place_id, sim_time=sim_time):
        if not b_item.get("claimable"):
            continue
        b_entry: dict[str, Any] = {
            "kind": "board_item",
            "id": str(b_item["id"]),
            "name": str(b_item.get("title") or b_item["id"]),
            "price_scrip": int(b_item.get("price_scrip") or 0),
            "command": ["board", "claim", str(b_item["id"])],
        }
        items.append(b_entry)

    # 5. Repairs: discovered unrepaired ship faults berthed right here (strictly gated by viewer knowledge!)
    ship_rows = conn.execute(
        "SELECT id, name, berth_place_id, status FROM ships WHERE berth_place_id = ? AND status IN ('berthed', 'docked') ORDER BY id ASC",
        (place_id,),
    ).fetchall()
    for srow in ship_rows:
        sid = str(srow["id"])
        fctx = _physical_fault_context(conn, subj_id=sid, key="seal_leak_kpa_hr")
        if fctx is None:
            continue
        disc_fid = fctx.get("discovery_fact_id")
        if not disc_fid or not person_knows(conn, viewer_id, str(disc_fid)):
            continue
        rep_flag = fctx.get("repaired_flag_key")
        if rep_flag and bool(get_attribute(conn, sid, str(rep_flag), False)):
            continue
        cur_leak = float(get_attribute(conn, sid, "seal_leak_kpa_hr", 0.0) or 0.0)
        if cur_leak <= 0.0:
            continue
        declared_price = int(fctx["declared_price"])
        repair_mins = int(fctx["repair_minutes"])
        seal_label = str(fctx.get("seal_label") or "cargo seal")
        fitter_id = str(fctx.get("fitter_id") or "")
        repair_acts = json.dumps(
            [{"act": "repair", "target": str(srow["name"]), "key": "seal_leak_kpa_hr", "amount": round(cur_leak, 3)}]
        )
        rep_item: dict[str, Any] = {
            "kind": "repair",
            "name": f"Repair {seal_label} on {srow['name']}",
            "price_scrip": declared_price,
            "duration": f"{repair_mins}m",
            "command": ["attempt", "--text", f"Repair {seal_label} on {srow['name']}", "--acts", repair_acts],
        }
        if fitter_id and fitter_id in present_rows:
            rep_item["with"] = person_ref_token(fitter_id)
        items.append(rep_item)

    # 6. Passages / working ship berths (berthed at this place, or posted on Hiring Hall board)
    for offer in jobs_data.get("available") or []:
        if not isinstance(offer, dict):
            continue
        jkind = str(offer.get("kind") or "")
        jplace = str(offer.get("place") or "")
        jid = str(offer.get("id") or "")
        if jkind == "berth":
            if jplace == place_id or place_id == "hiring-hall":
                entry = {
                    "kind": "passage",
                    "id": jid,
                    "name": str(offer.get("title") or jid),
                    "pay_scrip": int(offer.get("pay") or 0),
                    "duration": f"{int(offer.get('duration_hours') or 0)}h",
                    "command": ["job", "take", jid],
                }
                if offer.get("notes"):
                    entry["note"] = str(offer["notes"])
                items.append(entry)
        elif jplace == place_id:
            entry = {
                "kind": "job",
                "id": jid,
                "name": str(offer.get("title") or jid),
                "pay_scrip": int(offer.get("pay") or 0),
                "duration": f"{int(offer.get('duration_hours') or 0)}h",
                "command": ["job", "take", jid],
            }
            if offer.get("includes_meal"):
                entry["note"] = "includes a meal"
            items.append(entry)

    # Active shift right here
    for aj in jobs_data.get("active") or []:
        if not isinstance(aj, dict):
            continue
        if str(aj.get("kind") or "") == "shift" and str(aj.get("place") or "") == place_id:
            rem_m = int(aj.get("minutes_remaining") or int(aj.get("duration_hours") or 4) * 60)
            items.append(
                {
                    "kind": "job",
                    "id": str(aj["id"]),
                    "name": f"Work active shift: {aj.get('title') or aj['id']}",
                    "pay_scrip": int(aj.get("pay") or 0),
                    "duration": f"{rem_m}m left",
                    "command": ["job", "work"],
                }
            )

    # 7. Already-raised personal requests of people present here, OR fetch errands whose stall/bin is right here
    from methuselah.details_and_requests import find_request_by_id, request_action_places

    seen_req_ids: set[str] = set()
    for pid, prow in sorted(present_rows.items()):
        reqs = person_visible_requests(
            conn, prow, viewer_id=viewer_id, place_id=place_id, sim_time=sim_time, include_unraised=False
        )
        for rq in reqs:
            if str(rq.get("status") or "") != "raised":
                continue
            rid = str(rq["id"])
            seen_req_ids.add(rid)
            rcost = rq.get("cost") if isinstance(rq.get("cost"), dict) else {}
            rrew = rq.get("reward") if isinstance(rq.get("reward"), dict) else {}
            entry = {
                "kind": "request",
                "id": rid,
                "name": str(rq.get("title") or rid),
                "with": person_ref_token(pid),
                "price_scrip": int(rcost.get("money") or 0),
                "pay_scrip": int(rrew.get("money") or 0),
                "duration": f"{int(rcost.get('minutes') or 0)}m",
                "command": ["request", "do", rid],
            }
            items.append(entry)

    for exp_row in conn.execute(
        """
        SELECT request_id, person_id FROM player_request_log
        WHERE player_id = ? AND seen_via IN ('raised', 'noticed') AND status = 'raised'
        ORDER BY updated_event_seq ASC
        """,
        (viewer_id,),
    ).fetchall():
        rid = str(exp_row["request_id"])
        if rid in seen_req_ids:
            continue
        found = find_request_by_id(conn, rid)
        if found is None:
            continue
        npc_r, rd = found
        if npc_r["status"] != "alive" or npc_r["ship_id"] is not None:
            continue
        if place_id not in request_action_places(conn, rd):
            continue
        seen_req_ids.add(rid)
        rcost = rd.get("cost") if isinstance(rd.get("cost"), dict) else {}
        rrew = rd.get("reward") if isinstance(rd.get("reward"), dict) else {}
        items.append(
            {
                "kind": "request",
                "id": rid,
                "name": str(rd.get("title") or rid),
                "with": person_ref_token(str(npc_r["id"])),
                "price_scrip": int(rcost.get("money") or 0),
                "pay_scrip": int(rrew.get("money") or 0),
                "duration": f"{int(rcost.get('minutes') or 0)}m",
                "command": ["request", "do", rid],
            }
        )

    # 8. Visible situation actions at this place (repair-tagged if repair action, else action)
    for act_item in act_data.get("actions") or []:
        if not isinstance(act_item, dict) or not act_item.get("id"):
            continue
        aid = str(act_item["id"])
        acost = act_item.get("cost") if isinstance(act_item.get("cost"), dict) else {}
        is_rep = "repair" in aid.lower()
        entry = {
            "kind": "repair" if is_rep else "action",
            "id": aid,
            "name": str(act_item.get("label") or aid),
            "price_scrip": int(acost.get("money") or 0),
            "duration": f"{int(acost.get('minutes') or 0)}m",
            "command": ["act", aid],
        }
        if act_item.get("with"):
            entry["with"] = act_item["with"]
        items.append(entry)

    # 9. Salvage trade (yard stripping, filings/tickets, crew launches, and active on-wreck actions)
    from methuselah.salvage import salvage_available_here

    salvage_items = salvage_available_here(
        conn,
        player_row,
        place_id,
        sim_time,
        present_ids=set(present_rows.keys()),
    )
    if salvage_items:
        # While out on an active salvage wreck, show only on-wreck actions so the storyteller never mixes station offers.
        from methuselah.salvage import active_salvage_run
        if active_salvage_run(conn, viewer_id) is not None:
            return salvage_items
        items.extend(salvage_items)

    return items


def view_scene(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    sim_time: str,
    game_minute: int,
    *,
    recent_limit: int = 12,
) -> tuple[dict[str, Any], list[str]]:
    """Build the narrator's single player-safe starting view (`scene`).

    Uses only the existing player-safe viewer projections and passes once through
    `project_output_for_viewer`, never exposing storyteller-only state, raw event
    sequence numbers, hidden fact IDs, or private wants.
    Marks which room, exit, person, and notice descriptions were already given
    to this player so the storyteller does not repeat them each turn.
    """
    viewer_id = str(player_row["id"])
    place_id = str(player_row["location_id"])
    scene_ctx = _build_viewer_projection_context(conn, viewer_id)
    seen_state = _load_scene_seen(conn, viewer_id)
    cur_arrived_seq = _latest_arrival_seq(conn, viewer_id, place_id)
    pend = seen_state.get("pending")
    if isinstance(pend, dict):
        if pend.get("place_id") == place_id and int(pend.get("arrived_seq", -1)) == cur_arrived_seq:
            _commit_pending_scene_seen(seen_state)
        elif _player_stopped_in_pending_place(conn, viewer_id, pend):
            _commit_pending_scene_seen(seen_state)
        else:
            seen_state["pending"] = None
    seen_notices = set(seen_state["notices"])

    look_data, trace_fact_ids = view_look(
        conn, viewer_id, place_id, sim_time, game_minute, storyteller=False
    )
    place_obj = dict(look_data["place"])
    place_desc_hash = _scene_digest(place_obj.get("description", ""))
    exits_hash = _scene_digest(place_obj.get("exits", []))
    place_obj["description_seen"] = seen_state["places"].get(place_id) == place_desc_hash
    place_obj["exits_seen"] = seen_state["exits"].get(place_id) == exits_hash
    # Playcheck 3 #4: explicitly state visit_count and first_visit so the narrator never says "back at" on visit 1
    move_rows = conn.execute(
        "SELECT location_id, payload_json FROM events WHERE event_type = 'person_moved' AND actor_id = ? ORDER BY seq ASC",
        (viewer_id,),
    ).fetchall()
    arrivals_here = 0
    initial_place: str | None = None
    for mr in move_rows:
        try:
            mp = json.loads(mr["payload_json"])
        except (ValueError, TypeError):
            continue
        if initial_place is None and (mp.get("from_place_id") or mp.get("from")):
            initial_place = str(mp.get("from_place_id") or mp.get("from"))
        to_pid = str(mp.get("to_place_id") or mp.get("to") or mr["location_id"] or "")
        if to_pid == place_id:
            arrivals_here += 1
    if initial_place is None:
        initial_place = place_id
    visit_count = arrivals_here + (1 if initial_place == place_id else 0)
    if visit_count < 1:
        visit_count = 1
    place_obj["visit_count"] = visit_count
    place_obj["first_visit"] = visit_count == 1
    look_data["place"] = place_obj

    authored_sd = _authored_stage_directions_map(conn)
    present_rows = {
        str(r["id"]): r
        for r, _, _ in people_at_place(conn, place_id, sim_time, exclude_id=viewer_id)
    }
    present_by_ref = {
        str(r["opaque_ref"]): r
        for r in present_rows.values()
        if r["opaque_ref"]
    }
    from methuselah.details_and_requests import (
        person_details_list,
        person_memory_for_viewer,
        person_remembered_answers,
        person_visible_requests,
        player_items_list,
    )
    from methuselah.friendship import relationship_profile
    from methuselah.lives import project_life_for_viewer

    met_ids_scene = scene_ctx.met_ids
    people_with_dirs: list[dict[str, Any]] = []
    pending_people: dict[str, str] = {}
    pending_people_seen_as: dict[str, str] = {}
    for p_entry in look_data["people"]:
        prow = present_rows.get(str(p_entry.get("id") or "")) or present_by_ref.get(str(p_entry.get("ref") or ""))
        enriched = dict(p_entry)
        if prow is not None:
            base_dirs = _directions_for_person(prow, authored_sd)
            bond = relationship_profile(
                conn, viewer_id, prow, sim_time, base_mood=base_dirs["mood"]
            )
            base_dirs["mood"] = bond["mood"]
            enriched["directions"] = base_dirs
            p_details = person_details_list(conn, str(prow["id"]))
            if p_details:
                enriched["details"] = [{"subject": d["subject"], "text": d["text"]} for d in p_details]
            p_reqs = person_visible_requests(
                conn, prow, viewer_id=viewer_id, place_id=place_id, sim_time=sim_time, include_unraised=False
            )
            if p_reqs:
                enriched["requests"] = p_reqs
            p_ans = person_remembered_answers(conn, str(prow["id"]))
            if p_ans:
                enriched["remembered_answers"] = [
                    {"question": a["question"], "answer": a["answer"]} for a in p_ans
                ]
            p_mem = person_memory_for_viewer(conn, viewer_id, prow, met_ids_scene, sim_time=sim_time)
            from methuselah.recap import extract_agreed_talk_plans
            p_plans = extract_agreed_talk_plans(conn, viewer_id, person_id=str(prow["id"]))
            if p_mem is not None:
                p_mem["bond"] = bond
                if p_plans:
                    p_mem["agreed_plans"] = p_plans
                enriched["memory"] = p_mem
            elif bond["standing"] != "stranger" or p_plans:
                mem_stub: dict[str, Any] = {"introduced": False, "bond": bond}
                if p_plans:
                    mem_stub["agreed_plans"] = p_plans
                enriched["memory"] = mem_stub
            p_life = project_life_for_viewer(conn, viewer_id, prow, sim_time, include_recent=False)
            if p_life is not None:
                enriched["life_now"] = p_life
        pkey = str(enriched.get("ref") or enriched.get("id") or "")
        p_desc_hash = _scene_digest(
            {
                "description": enriched.get("description", ""),
                "directions": enriched.get("directions", {}),
            }
        )
        prev_seen_as = seen_state["people_seen_as"].get(pkey)
        cur_seen_as = str(enriched.get("seen_as") or "")
        enriched["description_seen"] = bool(pkey and seen_state["people"].get(pkey) == p_desc_hash)
        enriched["activity_changed"] = bool(prev_seen_as is not None and prev_seen_as != cur_seen_as)
        if pkey:
            pending_people[pkey] = p_desc_hash
            pending_people_seen_as[pkey] = cur_seen_as
        people_with_dirs.append(enriched)
    look_data["people"] = people_with_dirs
    jobs_data = view_jobs(conn, viewer_id, storyteller=False)
    promises_data = view_promises(conn, viewer_id, open_only=False, storyteller=False)
    contracts_data = view_contracts(conn, viewer_id, contract_id=None, storyteller=False)
    act_data = view_act_list(conn, viewer_id, place_id, sim_time, storyteller=False)
    hist_data = view_history(conn, viewer_id, storyteller=False, limit=recent_limit, _ctx=scene_ctx)

    recent_events: list[dict[str, Any]] = []
    for ev in hist_data.get("events", []):
        recent_events.append(
            {
                "time": ev.get("time"),
                "type": ev.get("type"),
                "place": ev.get("place"),
                "payload": ev.get("payload") or {},
            }
        )

    # Player's own notes (opaque note refs only, no raw fact IDs or 'Believes false:' prefixes)
    notes: list[dict[str, Any]] = []
    for kf in known_facts_for_viewer(conn, viewer_id):
        belief_text = str(kf.get("belief") or "").strip()
        if belief_text.lower().startswith("believes false:"):
            inner = belief_text[len("believes false:") :].strip()
            if inner:
                lowered = inner[0].lower() + inner[1:] if len(inner) > 1 and not inner[:2].isupper() else inner
                belief_text = f"Does not think {lowered}"
        notes.append(
            {
                "note": kf.get("note") or fact_note_ref(conn, str(kf["fact"])),
                "statement": belief_text,
                "source": kf.get("source"),
                "time": kf.get("time"),
            }
        )

    active_job = conn.execute(
        "SELECT id, title FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC LIMIT 1",
        (viewer_id,),
    ).fetchone()

    pending_proposals = [
        {"id": r["id"], "action": r["action_type"], "summary": r["summary"]}
        for r in conn.execute(
            "SELECT * FROM proposals WHERE status = 'pending' AND proposer_id = ? ORDER BY created_event_seq ASC",
            (viewer_id,),
        ).fetchall()
    ]

    # Strip raw fact IDs from scene traces (replace with opaque note ref if present)
    safe_traces: list[dict[str, Any]] = []
    pending_notices: list[str] = []
    for tr in look_data.get("traces", []):
        nid = str(tr.get("id") or "")
        entry: dict[str, Any] = {
            "id": nid,
            "place": tr.get("place"),
            "channel": tr.get("channel"),
            "title": tr.get("title"),
            "text": tr.get("text"),
            "time": tr.get("time"),
            "already_seen": bool(nid and nid in seen_notices),
        }
        if nid:
            pending_notices.append(nid)
        if tr.get("fact"):
            entry["note"] = fact_note_ref(conn, str(tr["fact"]))
        safe_traces.append(entry)

    seen_state["pending"] = {
        "place_id": place_id,
        "arrived_seq": cur_arrived_seq,
        "place_hash": place_desc_hash,
        "exits_hash": exits_hash,
        "people": pending_people,
        "people_seen_as": pending_people_seen_as,
        "notices": sorted(set(pending_notices)),
    }
    _save_scene_seen(conn, viewer_id, seen_state)

    available_here = _build_available_here(
        conn,
        player_row,
        place_id,
        sim_time,
        met_ids=met_ids_scene,
        present_rows=present_rows,
        jobs_data=jobs_data,
        act_data=act_data,
    )

    scene_payload: dict[str, Any] = {
        "time": sim_time,
        "game_minute": game_minute,
        "place": look_data["place"],
        "people": look_data["people"],
        "ships": look_data.get("ships", []),
        "notices": safe_traces,
        "available_here": available_here,
        "already_described": {
            "place": bool(place_obj["description_seen"]),
            "exits": bool(place_obj["exits_seen"]),
            "people": [
                str(p.get("id") or p.get("ref"))
                for p in look_data["people"]
                if p.get("description_seen")
            ],
            "notices": [
                str(n.get("id"))
                for n in safe_traces
                if n.get("already_seen")
            ],
        },
        "player": {
            "id": viewer_id,
            "name": player_row["name"],
            "money": account_balance(conn, viewer_id),
            "bunk_place": player_row["bunk_place_id"],
            "bunk_nights_left": int(player_row["bunk_nights_left"] or 0),
            "job": active_job["id"] if active_job else None,
            "heir": player_row["heir_id"],
            "heir_registered": bool(player_row["heir_registered"]),
        },
        "offers": jobs_data.get("available", []),
        "active_jobs": jobs_data.get("active", []),
        "promises": promises_data.get("promises", []),
        "contracts": contracts_data.get("contracts", []),
        "recent_events": recent_events,
        "actions": act_data.get("actions", []),
        "notes": notes,
        "pending_proposals": pending_proposals,
    }
    from methuselah.time_flow import active_commitments_summary

    act_commitments = active_commitments_summary(conn, viewer_id, sim_time)
    if act_commitments:
        scene_payload["active_commitments"] = act_commitments
    from methuselah.salvage import active_run_view, water_market_snapshot

    active_srun = active_run_view(conn, viewer_id, sim_time)
    if active_srun is not None:
        scene_payload["active_salvage"] = active_srun
    if place_id in ("repair-yard", "claims-exchange", "berths-north", "docks-concourse") or active_srun is not None:
        wm = water_market_snapshot(conn, sim_time)
        scene_payload["water_market"] = {
            "ice_price_scrip_per_t": wm["ice_price_scrip_per_t"],
            "propellant_price_scrip_per_t": wm["propellant_price_scrip_per_t"],
            "headline": wm["headline"],
        }
    if look_data.get("crowd"):
        scene_payload["crowd"] = look_data["crowd"]
    if "known_places" in look_data:
        scene_payload["known_places"] = look_data["known_places"]
    if "bunk" in look_data:
        scene_payload["bunk"] = look_data["bunk"]
    if look_data.get("place_notices"):
        scene_payload["place_notices"] = look_data["place_notices"]
    if look_data.get("noticed"):
        scene_payload["noticed"] = look_data["noticed"]
    if look_data.get("public_records"):
        scene_payload["public_records"] = look_data["public_records"]
    if look_data.get("board"):
        scene_payload["board"] = look_data["board"]
    if look_data.get("board_items_here"):
        scene_payload["board_items_here"] = look_data["board_items_here"]
    from methuselah.appointments import active_appointment_for_scene
    active_appt = active_appointment_for_scene(conn, player_id=viewer_id, place_id=place_id, sim_time=sim_time)
    if active_appt is not None:
        scene_payload["active_appointment"] = active_appt
    p_items = player_items_list(conn, viewer_id)
    if p_items:
        scene_payload["player"]["items"] = p_items

    projected = project_output_for_viewer(
        conn, viewer_id, scene_payload, storyteller=False, _ctx=scene_ctx
    )
    return projected, trace_fact_ids


def view_check(
    full_result: dict[str, Any],
    *,
    storyteller: bool = False,
    sealed: bool = False,
) -> dict[str, Any]:
    """Give players only `ok`; on sealed saves also report failing check categories without naming hidden entities."""
    if storyteller and not sealed:
        return full_result
    ok = bool(full_result.get("ok"))
    if ok:
        return {"ok": True}
    if sealed:
        checks = full_result.get("checks") or {}
        labels = {
            "event_chain": "event chain",
            "ledger": "ledger",
            "knowledge": "knowledge",
            "obligations": "obligations",
            "appointments_and_queue": "appointments and pending events",
            "rebuild_matches_live": "rebuild",
        }
        failed = [label for key, label in labels.items() if checks.get(key) is False]
        if failed:
            problem = "Integrity check failed: " + ", ".join(failed) + "."
        else:
            problem = "Integrity check failed."
        return {"ok": False, "problem": problem}
    return {"ok": False}


# ---------- One Door Out: Unified Output & Error Projection (Part D, Finding 12) ----------


def _authored_referred_as_map(conn: sqlite3.Connection) -> dict[str, str]:
    """Read authored natural `referred_as` descriptions from the save's frozen content bundle."""
    raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
    return _parse_bundle_people_meta(raw)[0]


@dataclass(slots=True)
class _ViewerProjectionContext:
    """Per-call projection snapshot loaded once for `view_history`, `view_scene`, `build_recap`, etc."""

    viewer_id: str
    sealed: bool
    met_ids: set[str]
    people_map: dict[str, tuple[str, str, str]]
    all_person_ids: set[str]
    id_to_ref: dict[str, str]
    name_to_ref: dict[str, str]
    id_to_desc: dict[str, str]
    name_to_desc: dict[str, str]
    note_ref_cache: dict[str, str]


def _build_viewer_projection_context(
    conn: sqlite3.Connection,
    viewer_id: str,
) -> _ViewerProjectionContext:
    """Load viewer projection tables and authored `referred_as` once per view call."""
    sealed = is_save_sealed(conn)
    met_ids, people_map = load_people_projection_cache(conn, viewer_id)
    authored = _authored_referred_as_map(conn)
    id_to_ref: dict[str, str] = {}
    name_to_ref: dict[str, str] = {}
    id_to_desc: dict[str, str] = {}
    name_to_desc: dict[str, str] = {}
    for pid, (pname, pref, pstatus) in people_map.items():
        if pid == viewer_id or pid in met_ids or pstatus != "alive":
            continue
        if pref:
            id_to_ref[pid] = pref
            if pname:
                name_to_ref[pname] = pref
        desc = authored.get(pid) or "another resident"
        id_to_desc[pid] = desc
        if pname:
            name_to_desc[pname] = desc
    return _ViewerProjectionContext(
        viewer_id=str(viewer_id),
        sealed=sealed,
        met_ids=met_ids,
        people_map=people_map,
        all_person_ids=set(people_map.keys()),
        id_to_ref=id_to_ref,
        name_to_ref=name_to_ref,
        id_to_desc=id_to_desc,
        name_to_desc=name_to_desc,
        note_ref_cache={},
    )


def _unmet_living_person_maps(
    conn: sqlite3.Connection,
    viewer_id: str,
) -> tuple[dict[str, str], dict[str, str]]:
    """Return (id -> opaque_ref, name -> opaque_ref) for all living residents viewer_id has not met."""
    met_ids = met_person_ids(conn, viewer_id)
    rows = conn.execute(
        "SELECT id, name, opaque_ref, status FROM people WHERE id != ?",
        (viewer_id,),
    ).fetchall()
    id_to_ref: dict[str, str] = {}
    name_to_ref: dict[str, str] = {}
    for r in rows:
        pid = str(r["id"])
        if pid in met_ids or r["status"] != "alive":
            continue
        ref = str(r["opaque_ref"] or "").strip()
        if not ref:
            continue
        id_to_ref[pid] = ref
        if r["name"]:
            name_to_ref[str(r["name"])] = ref
    return id_to_ref, name_to_ref


def _unmet_living_referred_maps(
    conn: sqlite3.Connection,
    viewer_id: str,
) -> tuple[dict[str, str], dict[str, str]]:
    """Return (id -> natural description, name -> natural description) for unmet living residents."""
    met_ids = met_person_ids(conn, viewer_id)
    authored = _authored_referred_as_map(conn)
    rows = conn.execute(
        "SELECT id, name, status FROM people WHERE id != ?",
        (viewer_id,),
    ).fetchall()
    id_to_desc: dict[str, str] = {}
    name_to_desc: dict[str, str] = {}
    for r in rows:
        pid = str(r["id"])
        if pid in met_ids or r["status"] != "alive":
            continue
        desc = authored.get(pid) or "another resident"
        id_to_desc[pid] = desc
        if r["name"]:
            name_to_desc[str(r["name"])] = desc
    return id_to_desc, name_to_desc


def _capitalize_at_sentence_start(full_text: str, match_start: int, replacement: str) -> str:
    if not replacement:
        return replacement
    prefix = full_text[:match_start].rstrip()
    if not prefix or prefix[-1] in '.!?"\'\n':
        return replacement[0].upper() + replacement[1:]
    return replacement


def _replace_unmet_with_natural(
    text: str,
    id_to_desc: dict[str, str],
    name_to_desc: dict[str, str],
) -> str:
    """Replace unmet resident IDs/names in spoken or prose text with authored natural descriptions."""
    if not text:
        return text
    out = text
    for pid, desc in sorted(id_to_desc.items(), key=lambda kv: len(kv[0]), reverse=True):
        if pid in out:
            pat = re.compile(rf"(?<![a-zA-Z0-9_\-]){re.escape(pid)}(?![a-zA-Z0-9_\-])")
            out = pat.sub(lambda m, d=desc: _capitalize_at_sentence_start(m.string, m.start(), d), out)
    for name, desc in sorted(name_to_desc.items(), key=lambda kv: len(kv[0]), reverse=True):
        if name.lower() in out.lower():
            pat = re.compile(rf"(?i)\b{re.escape(name)}\b")
            out = pat.sub(lambda m, d=desc: _capitalize_at_sentence_start(m.string, m.start(), d), out)
    return out


def _replace_unmet_in_text(
    text: str,
    id_to_ref: dict[str, str],
    name_to_ref: dict[str, str],
    *,
    mask_ref_override: str | None = None,
) -> str:
    if not text:
        return text
    if text in id_to_ref:
        return mask_ref_override or id_to_ref[text]
    if text in name_to_ref:
        return mask_ref_override or name_to_ref[text]
    out = text
    for pid, ref in id_to_ref.items():
        if pid in out:
            out = re.sub(rf"(?<![a-zA-Z0-9_\-]){re.escape(pid)}(?![a-zA-Z0-9_\-])", mask_ref_override or ref, out)
    for name, ref in name_to_ref.items():
        if name.lower() in out.lower():
            out = re.sub(rf"(?i)\b{re.escape(name)}\b", mask_ref_override or ref, out)
    return out


def _sanitize_death_dict(d: dict[str, Any]) -> dict[str, Any]:
    """Return public death notice fields only (name, date, and cause only if officially stated)."""
    out: dict[str, Any] = {}
    for k in ("person_id", "name", "died_at", "notice"):
        if k in d and d[k] is not None:
            out[k] = d[k]
    if d.get("official_cause"):
        out["cause"] = d.get("cause")
    if "notice" not in out and out.get("name") and out.get("died_at"):
        if out.get("cause"):
            out["notice"] = f"Public notice: {out['name']} died on {out['died_at']} ({out['cause']})."
        else:
            out["notice"] = f"Public notice: {out['name']} died on {out['died_at']}."
    return out


_SEALED_STRIP_KEYS = frozenset(
    {
        "seq",
        "event_seq",
        "events_processed",
        "event_count",
        "replayed_events",
        "wal_frames_total",
        "wal_frames_checkpointed",
        "created_event_seq",
        "updated_event_seq",
    }
)


def _strip_believes_false_prefix(text: str) -> str:
    return format_belief_for_player(text)


_PLAYER_ECHO_KEYS = frozenset({"topic", "by_player", "reason", "answer", "player_said", "npc_said", "subject", "follow_up_cue", "unreliable_note"})
_SPOKEN_PROSE_KEYS = frozenset(
    {
        "says",
        "reaction",
        "statement",
        "belief",
        "reply",
        "text",
        "label",
        "summary",
        "title",
        "description",
        "what_changed",
        "why_now",
        "caused_by",
        "plain_line",
        "who_else_touched",
        "says_stance",
        "visible_sign",
        "outcome",
    }
)


def _is_pure_player_authored_field(parent_obj: dict[str, Any], key: str, parent_key: str) -> bool:
    """Return True when (parent_obj, key) holds purely player-written text that must NEVER be scanned for refs."""
    if key in _PLAYER_ECHO_KEYS:
        return True
    if key == "text":
        # Transcripts (`record` / `transcript_recorded`), improvised attempt text, and per-person details
        if (
            "with" in parent_obj
            or "with_person_id" in parent_obj
            or "acts" in parent_obj
            or "step_count" in parent_obj
            or "subject" in parent_obj
            or parent_key == "details"
            or parent_obj.get("type") in ("improvised_attempt_applied", "person_detail_recorded")
        ):
            return True
    if key == "note" and "promise_id" in parent_obj and "status" in parent_obj:
        return True
    if key == "description":
        # Player payment memos and custom-contract hold/refund memos in ledger/history/meal_received
        if (
            parent_obj.get("type") == "payment"
            or parent_obj.get("entry_type") == "payment"
            or ("vendor_id" in parent_obj and "paid" in parent_obj)
            or (
                (
                    parent_obj.get("type") in ("contract_hold", "contract_refund")
                    or parent_obj.get("entry_type") in ("contract_hold", "contract_refund")
                )
                and bool(re.search(r"\bcontract-\d+\b", str(parent_obj.get("description") or "")))
            )
        ):
            return True
    if key in ("title", "terms", "terms_text"):
        # Player-authored custom contract titles and terms (id like contract-0001)
        cid = str(parent_obj.get("id") or parent_obj.get("contract_id") or "")
        if re.match(r"^contract-\d+$", cid):
            return True
    return False


def _is_mixed_engine_and_player_field(parent_obj: dict[str, Any], key: str, parent_key: str) -> bool:
    """Return True when a field mixes engine-authored `[[person:...]]` tokens with protected player text."""
    if key == "text":
        if (
            "promise_id" in parent_obj
            or ("by" in parent_obj and "to" in parent_obj and "status" in parent_obj)
            or parent_key == "promises"
        ):
            return True
    if key == "summary":
        if (
            ("proposal_id" in parent_obj and parent_obj.get("action") in ("pay", "promise_add", "attempt", "contract_offer"))
            or ("paid" in parent_obj and "reason" in parent_obj)
            or ("promise_id" in parent_obj and "text" in parent_obj)
            or ("promiser_id" in parent_obj and "promisee_id" in parent_obj)
            or ("action" in parent_obj and parent_obj.get("action") in ("pay", "promise_add", "attempt", "contract_offer"))
        ):
            return True
    return False


class _ProjectedDict(dict):
    """Dict subclass marking an output structure already projected for `(viewer_id, storyteller)`.

    Behaves identically to `dict` for JSON serialization, equality, and indexing, while making
    `project_output_for_viewer` strictly idempotent so already-projected player text is never
    re-scanned on a second exit pass.
    """

    __slots__ = ("_projected_for",)

    def __init__(self, data: dict[str, Any], projected_for: tuple[str, bool]) -> None:
        super().__init__(data)
        self._projected_for = projected_for


def project_output_for_viewer(
    conn: sqlite3.Connection,
    viewer_id: str,
    data: Any,
    *,
    storyteller: bool = False,
    _ctx: _ViewerProjectionContext | None = None,
) -> Any:
    """Single exit gate for all player-facing output: turns unmet resident IDs/names into opaque refs,
    keeps player-authored echoed text separate from engine entity fields (Finding 11), strips private
    estate/cause fields from death results, and on sealed saves also removes raw event counts,
    sequence numbers, and internal fact IDs so paired saves remain indistinguishable.
    """
    proj_key = (str(viewer_id or ""), bool(storyteller))
    if isinstance(data, _ProjectedDict) and getattr(data, "_projected_for", None) == proj_key:
        return data
    if storyteller:
        res_st = resolve_person_tokens(conn, viewer_id, data, storyteller=True)
        return _ProjectedDict(res_st, proj_key) if isinstance(res_st, dict) else res_st
    if not viewer_id:
        return data
    try:
        ctx = _ctx if _ctx is not None else _build_viewer_projection_context(conn, viewer_id)
    except sqlite3.Error:
        return data
    sealed = ctx.sealed
    id_to_ref = ctx.id_to_ref
    name_to_ref = ctx.name_to_ref
    id_to_desc = ctx.id_to_desc
    name_to_desc = ctx.name_to_desc
    met_ids = ctx.met_ids
    people_map = ctx.people_map
    note_ref_cache = ctx.note_ref_cache

    def _note_for_fid(raw_fid: Any) -> str:
        s = str(raw_fid or "").strip()
        if not s:
            return s
        if s.startswith("note-") and s.split("-", 1)[1].isdigit():
            return s
        cached = note_ref_cache.get(s)
        if cached is not None:
            return cached
        try:
            ref = fact_note_ref(conn, s)
        except sqlite3.Error:
            return s
        note_ref_cache[s] = ref
        return ref

    def _walk(obj: Any, *, key_name: str = "") -> Any:
        if isinstance(obj, _ProjectedDict) and getattr(obj, "_projected_for", None) == proj_key:
            return obj
        if isinstance(obj, dict):
            # Preserve public death notices while stripping private estate/unofficial cause fields.
            if (
                obj.get("type") == "person_died"
                or ("died_at" in obj and ("estate_remainder" in obj or "estate_destination" in obj or "debts_paid" in obj))
            ):
                if obj.get("type") == "person_died" and isinstance(obj.get("payload"), dict):
                    copy_ev = dict(obj)
                    if sealed:
                        copy_ev.pop("seq", None)
                    copy_ev["payload"] = _sanitize_death_dict(obj["payload"])
                    return copy_ev
                return _sanitize_death_dict(obj)
            out: dict[str, Any] = {}
            for k, v in obj.items():
                if k in ("storyteller_only", "estate_remainder", "estate_destination", "debts_paid"):
                    continue
                if sealed and k in _SEALED_STRIP_KEYS:
                    continue
                if sealed and k in ("fact", "fact_id", "reveals_fact_id") and isinstance(v, str) and v:
                    note_ref = _note_for_fid(v)
                    if "note" not in obj and "note" not in out:
                        out["note"] = note_ref
                    continue
                if k == "person" and isinstance(v, dict) and v.get("name"):
                    # `talk` response: the player just met this person.
                    out[k] = v
                    continue
                if isinstance(v, list) and k == "kindnesses" and "introduced" in obj:
                    # Pure player-authored payment/meal descriptions in person memory: never scan for tokens
                    out[k] = [unprotect_player_text(item) if isinstance(item, str) else item for item in v]
                    continue
                if isinstance(v, list) and k in ("doing", "moments", "agreed_plans", "promises", "obligations", "sentences") and "sentences" in obj:
                    # Recap lists combine engine `[[person:...]]` tokens with protected player text:
                    # expand only engine tokens without rewriting player-typed IDs/names into opaque refs.
                    out[k] = [
                        resolve_person_tokens_in_text(
                            conn,
                            viewer_id,
                            item,
                            storyteller=False,
                            met_ids=met_ids,
                            people_map=people_map,
                        )
                        if isinstance(item, str)
                        else _walk(item, key_name=str(k))
                        for item in v
                    ]
                    continue
                if isinstance(v, str) and _is_pure_player_authored_field(obj, str(k), key_name):
                    # Pure player-written text: NEVER scan for person tokens or unmet names!
                    out[k] = unprotect_player_text(v)
                    continue
                if isinstance(v, str) and _is_mixed_engine_and_player_field(obj, str(k), key_name):
                    # Mixed engine+player text: expand ONLY unescaped engine `[[person:...]]` tokens,
                    # leaving protected player text verbatim without rewriting unmet names.
                    out[k] = resolve_person_tokens_in_text(
                        conn,
                        viewer_id,
                        v,
                        storyteller=False,
                        met_ids=met_ids,
                        people_map=people_map,
                    )
                    continue
                if sealed and k == "entries" and isinstance(v, list) and "balances" in obj:
                    # Re-index visible ledger entries sequentially so hidden NPC transfers never shift entry IDs.
                    projected_entries: list[Any] = []
                    for idx, item in enumerate(v, start=1):
                        walked = _walk(item, key_name="entries")
                        if isinstance(walked, dict) and "id" in walked:
                            walked["id"] = idx
                        projected_entries.append(walked)
                    out[k] = projected_entries
                    continue
                out[k] = _walk(v, key_name=str(k))
            # If an inspect-hull confirmation returned facts_learned=[], surface the recorded
            # observation note so every result summary disclosure is recorded and visible as learned.
            if (
                isinstance(out.get("action_id"), str)
                and out["action_id"].startswith("inspect-hull-")
                and out.get("succeeded") is True
                and isinstance(out.get("facts_learned"), list)
                and not out["facts_learned"]
            ):
                ship_id = out["action_id"][len("inspect-hull-") :]
                for obs_fid in (f"obs:inspect-hull-{ship_id}-repaired", f"obs:inspect-hull-{ship_id}"):
                    obs_claims = person_claims(conn, viewer_id, obs_fid)
                    if obs_claims:
                        obs_entry: dict[str, Any] = {
                            "note": _note_for_fid(obs_fid),
                            "statement": str(obs_claims[-1]["belief"]),
                        }
                        if not sealed:
                            obs_entry["fact"] = obs_fid
                        out["facts_learned"] = [_ProjectedDict(obs_entry, proj_key)]
                        break
            return _ProjectedDict(out, proj_key)
        if isinstance(obj, list):
            return [_walk(item, key_name=key_name) for item in obj]
        if isinstance(obj, str):
            val = resolve_person_tokens_in_text(
                conn,
                viewer_id,
                obj,
                storyteller=False,
                met_ids=met_ids,
                people_map=people_map,
            )
            val = _strip_believes_false_prefix(val)
            if key_name in _SPOKEN_PROSE_KEYS:
                return _replace_unmet_with_natural(val, id_to_desc, name_to_desc)
            return _replace_unmet_in_text(val, id_to_ref, name_to_ref)
        return obj

    return _walk(data)


def sanitize_error_for_viewer(
    conn: sqlite3.Connection,
    viewer_id: str,
    message: str,
    *,
    storyteller: bool = False,
) -> str:
    """Single exit gate for player-facing refusal and error messages (Finding 12)."""
    if storyteller or not message:
        return message
    out = str(message)
    # Never expose another account's balance in an insufficient-funds refusal
    m = re.match(r"^Insufficient funds(?:\s+in|\s+for|\s*:)\s*(.+)$", out, re.IGNORECASE)
    if m and viewer_id and viewer_id not in out:
        if re.search(r"\b(?:has|have|balance)\s+\d+", out, re.IGNORECASE):
            return "Insufficient funds"
    if not viewer_id:
        return out
    try:
        id_to_ref, name_to_ref = _unmet_living_person_maps(conn, viewer_id)
        out = resolve_person_tokens_in_text(
            conn,
            viewer_id,
            out,
            storyteller=False,
            mask_ref_override="that person",
        )
    except sqlite3.Error:
        return out
    return _replace_unmet_in_text(out, id_to_ref, name_to_ref, mask_ref_override="that person")

"""Command-line interface for Methuselah (JSON and readable text output)."""

from __future__ import annotations

import argparse
from functools import lru_cache
import json
import sys
from typing import Any

from methuselah.clock import format_human_time, parse_sim_time
from methuselah.engine import Engine
from methuselah.operations import RefusalError
from methuselah.visibility import (
    is_save_sealed,
    project_output_for_viewer,
    require_unsealed_for_storyteller,
    sanitize_error_for_viewer,
)


def _extract_global_flags(argv: list[str]) -> tuple[list[str], str | None, bool, bool]:
    """Allow --save, --json, and --storyteller anywhere before or after the subcommand."""
    cleaned: list[str] = []
    save_path: str | None = None
    json_mode = False
    storyteller = False
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--json":
            json_mode = True
            i += 1
        elif tok == "--storyteller":
            storyteller = True
            i += 1
        elif tok in ("--save", "--db") and i + 1 < len(argv):
            save_path = argv[i + 1]
            i += 2
        elif tok.startswith("--save="):
            save_path = tok.split("=", 1)[1]
            i += 1
        elif tok.startswith("--db="):
            save_path = tok.split("=", 1)[1]
            i += 1
        else:
            cleaned.append(tok)
            i += 1
    return cleaned, save_path, json_mode, storyteller


def _format_prose_fallback(data: Any, indent: int = 0) -> str:
    """Render arbitrary structured values as clean prose/bullet lines, never raw JSON."""
    pad = "  " * indent
    if isinstance(data, dict):
        lines = []
        for k, v in data.items():
            label = str(k).replace("_", " ").capitalize()
            if isinstance(v, (dict, list)):
                if not v:
                    continue
                lines.append(f"{pad}{label}:")
                lines.append(_format_prose_fallback(v, indent + 1))
            elif v is not None and v != "":
                lines.append(f"{pad}{label}: {v}")
        return "\n".join(lines) if lines else f"{pad}(none)"
    if isinstance(data, list):
        if not data:
            return f"{pad}(none)"
        lines = []
        for item in data:
            if isinstance(item, dict):
                summary = ", ".join(f"{k}={v}" for k, v in item.items() if v is not None and v != "")
                lines.append(f"{pad}- {summary}")
            else:
                lines.append(f"{pad}- {item}")
        return "\n".join(lines)
    return f"{pad}{data}"


def _pretty_id(raw: Any) -> str:
    if not raw:
        return ""
    s = str(raw).strip()
    if s.startswith(("person-", "note-")) and s.split("-", 1)[1].isdigit():
        return s
    return s.replace("-", " ").replace("_", " ").strip()


def _pretty_person_name(raw: Any) -> str:
    s = _pretty_id(raw)
    if not s:
        return "Someone"
    if s.startswith(("person-", "note-")) and s.split("-", 1)[1].isdigit():
        return s
    return " ".join(w.capitalize() for w in s.split())


def _format_history_sentence(ev: dict[str, Any], *, viewer_id: str = "") -> str | None:
    """Turn one history event into a plain English sentence for players (no internal ids or event names)."""
    etype = ev.get("type", "")
    p = ev.get("payload") or {}
    actor = str(ev.get("actor") or "")
    place = ev.get("place") or ""
    is_self = (not viewer_id) or (actor == viewer_id)
    actor_label = _pretty_person_name(actor)

    if etype == "proposal_confirmed":
        # The actual resulting event (ledger_posted, job_taken, promise_created, etc.) carries the story.
        return None
    if etype == "person_moved":
        dest = _pretty_id(p.get("to_place_id") or place)
        mins = p.get("minutes")
        subj = "You" if is_self else actor_label
        return f"{subj} walked to {dest} ({mins}m)." if mins else f"{subj} walked to {dest}."
    if etype == "dialogue_talked":
        from methuselah.recap import format_talk_summary_sentence
        topic = (p.get("topic") or "").strip()
        if is_self:
            who = _pretty_id(p.get("person_id"))
            return format_talk_summary_sentence(
                who, topic, npc_initiated=False, you_subject=True, protect_text=False
            )
        return format_talk_summary_sentence(
            actor_label, topic, npc_initiated=True, you_subject=False, protect_text=False
        )
    if etype == "dialogue_told":
        fact = p.get("note") or _pretty_id(p.get("fact_id"))
        if is_self:
            who = _pretty_id(p.get("to_person_id"))
            return f"You told {who} about {fact}."
        return f"{actor_label} told you about {fact}."
    if etype == "transcript_recorded":
        who = _pretty_id(p.get("with_person_id")) if is_self else actor_label
        text = p.get("text", "")
        return f"Conversation with {who}: {text}"
    if etype == "person_woken":
        who = _pretty_id(p.get("person_id"))
        subj = "You" if is_self else actor_label
        return f"{subj} woke {who}."
    if etype == "ledger_posted":
        entry_type = p.get("entry_type", "")
        desc = p.get("description", "")
        lines = p.get("lines") or []
        if entry_type == "opening":
            pos = [int(l["delta"]) for l in lines if int(l.get("delta", 0)) > 0]
            if pos and ((not viewer_id) or any(l.get("account_id") == viewer_id for l in lines)):
                return f"You arrived with {pos[0]} scrip."
        if len(lines) == 2:
            out_l = next((l for l in lines if int(l.get("delta", 0)) < 0), None)
            in_l = next((l for l in lines if int(l.get("delta", 0)) > 0), None)
            if out_l and in_l:
                amt = int(in_l["delta"])
                if (viewer_id and out_l["account_id"] == viewer_id) or (not viewer_id and out_l["account_id"] == actor):
                    return f"You paid {amt} scrip to {_pretty_id(in_l['account_id'])} ({desc})."
                return f"{amt} scrip moved from {_pretty_id(out_l['account_id'])} to {_pretty_id(in_l['account_id'])} ({desc})."
        return f"{desc}." if desc else "Scrip changed hands."
    if etype == "job_taken":
        subj = "You" if is_self else actor_label
        return f"{subj} took the job {_pretty_id(p.get('job_id'))}."
    if etype == "job_worked":
        pay = int(p.get("pay", 0))
        meal = " and a hot meal" if p.get("meal_included") else ""
        subj = "You" if is_self else actor_label
        return f"{subj} completed work on {_pretty_id(p.get('job_id'))} and earned {pay} scrip{meal}."
    if etype == "job_progress":
        worked = int(p.get("minutes_worked", 0))
        rem = int(p.get("remaining_minutes", 0))
        subj = "You" if is_self else actor_label
        return f"{subj} paused {_pretty_id(p.get('job_id'))} ({worked}m worked, {rem}m remaining)."
    if etype == "job_ended":
        if p.get("status") == "expired":
            return f"The offer {_pretty_id(p.get('job_id'))} expired."
        subj = "You" if is_self else actor_label
        return f"{subj} left the job {_pretty_id(p.get('job_id'))}."
    if etype == "meal_received":
        return f"Meal: {p.get('description') or 'You had a hot meal.'}"
    if etype == "notice_observed":
        return f"You noticed: {p.get('text', '')}"
    if etype == "person_detail_recorded":
        who = _pretty_id(p.get("person_id"))
        return f"Noted about {who} ({p.get('subject', '')}): {p.get('text', '')}"
    if etype == "person_request_raised":
        who = _pretty_id(p.get("person_id"))
        return f"{who} raised a personal request ({_pretty_id(p.get('request_id'))})."
    if etype == "person_request_updated":
        who = _pretty_id(p.get("person_id"))
        return f"Request for {who} ({_pretty_id(p.get('request_id'))}) was marked {p.get('status', '')}."
    if etype == "player_question_answered":
        who = _pretty_id(p.get("person_id"))
        subj = "You" if is_self else actor_label
        return f"{subj} answered {who}: {p.get('answer', '')}"
    if etype == "person_exchange_recorded":
        who = _pretty_id(p.get("person_id"))
        ps = str(p.get("player_said") or "").strip()
        ns = str(p.get("npc_said") or "").strip()
        subj = "You" if is_self else actor_label
        if ps and ns:
            return f"{subj} spoke with {who}: \"{ps[:90]}\" -> {who}: \"{ns[:110]}\""
        return f"{subj} exchanged words with {who}."
    if etype == "bunk_night_charged":
        left = int(p.get("nights_after", 0))
        if left == 0:
            return "Your paid bunk nights ran out; your bunk is locked until you pay."
        return f"One bunk night charged ({left} paid {'night' if left == 1 else 'nights'} left)."
    if etype == "bunk_nights_added":
        added = int(p.get("nights_added", 0))
        left = int(p.get("nights_after", 0))
        return f"Paid for {added} bunk {'night' if added == 1 else 'nights'} ({left} paid)."
    if etype == "promise_created":
        promiser = str(p.get("promiser_id") or actor or "")
        if (not viewer_id) or promiser == viewer_id:
            return f"You promised {_pretty_id(p.get('promisee_id'))}: {p.get('summary', '')}"
        return f"{_pretty_person_name(promiser)} promised you: {p.get('summary', '')}"
    if etype == "promise_resolved":
        if is_self:
            return f"Your promise ({p.get('promise_id', '')}) was marked {p.get('status', '')}."
        return f"Promise ({p.get('promise_id', '')}) was marked {p.get('status', '')}."
    if etype in ("contract_offered", "contract_signed", "contract_activated", "contract_ended", "contract_upserted"):
        cid = _pretty_id(p.get("contract_id"))
        st = p.get("status") or etype.replace("contract_", "")
        return f"Contract {cid} was {st}."
    if etype == "heir_named":
        raw_heir = str(p.get("named_person_id") or p.get("heir_id") or "")
        reg = "registered at the office" if p.get("registered") else "declared as intent"
        if is_self:
            who = _pretty_id(raw_heir)
            if p.get("accepted") is False:
                return f"You named {who} as your heir, and they declined."
            return f"You named {who} as your heir ({reg})."
        target = "you" if (viewer_id and raw_heir == viewer_id) else _pretty_id(raw_heir)
        if p.get("accepted") is False:
            return f"{actor_label} named {target} as their heir, and it was declined."
        return f"{actor_label} named {target} as their heir ({reg})."
    if etype == "person_died":
        name = p.get("name") or _pretty_id(p.get("person_id"))
        cause = p.get("cause")
        return f"{name} died ({cause})." if cause else f"{name} died."
    if etype == "player_switched":
        return f"Control passed to {_pretty_id(p.get('new_player_id'))}."
    if etype in ("ship_departed", "ship_arrived", "ship_lost", "ship_status_changed"):
        ship = _pretty_id(p.get("ship_id"))
        st = p.get("status") or etype.replace("ship_", "")
        return f"Ship {ship} {st}."
    if etype == "trace_added":
        summary = p.get("summary") or p.get("title") or "a notice"
        if p.get("channel") == "death_notice":
            return f"Public notice: {summary}"
        return f"You noticed: {summary}"
    if etype == "action_executed":
        subj = "You" if is_self else actor_label
        return f"{subj} carried out {_pretty_id(p.get('action_id'))}."
    if etype == "improvised_attempt_applied":
        subj = "You" if is_self else actor_label
        return f"{subj} tried: {p.get('text', '')}"
    if etype == "campaign_unsealed":
        return "This campaign save was permanently unsealed."
    if etype == "salvage_lot_stripped":
        return f"Stripped yard salvage lot {p.get('lot_name') or p.get('lot_id')} ({p.get('mode')}) for {int(p.get('pay', 0))} scrip."
    if etype == "salvage_filing_inspected":
        return f"Read salvage filing {p.get('docket', '')} for {p.get('wreck_name') or p.get('wreck_id')}."
    if etype == "salvage_ticket_bought":
        return f"Bought salvage ticket for {p.get('wreck_name') or p.get('wreck_id')} ({int(p.get('price_paid', 0))} scrip)."
    if etype == "salvage_run_launched":
        return f"Launched aboard Second Thought to salvage {p.get('wreck_name') or p.get('wreck_id')} ({p.get('role')})."
    if etype == "salvage_compartment_inspected":
        return f"Inspected {p.get('compartment_name') or p.get('compartment_id')} on salvage wreck."
    if etype == "salvage_compartment_worked":
        return f"Worked {p.get('compartment_name') or p.get('compartment_id')} ({p.get('mode')})."
    if etype == "salvage_find_resolved":
        return f"Resolved salvage find {p.get('find_id')} ({p.get('choice_id')})."
    if etype == "salvage_run_completed":
        return str(p.get("summary") or f"Returned from salvage run on {p.get('wreck_name') or p.get('wreck_id')}.")
    return None


def _format_text(cmd: str, data: Any, *, viewer_id: str = "") -> str:
    """Render command data as concise, player-safe readable prose or tables (never raw JSON)."""
    if not isinstance(data, dict):
        return str(data)

    if cmd == "new":
        lines = []
        if data.get("opening"):
            lines.append(data["opening"])
            lines.append("")
        pname = data.get("player_name") or data.get("player", "")
        sealed_tag = ", sealed" if data.get("sealed") else ""
        lines.append(
            f"Campaign started for {pname} (seed={data['seed']}, clock={data['clock']}{sealed_tag}, {format_human_time(data['time'])})."
        )
        return "\n".join(lines)

    if cmd == "load":
        lines = [f"Loaded campaign (seed={data['seed']}, clock={data['clock']})."]
        recap_data = data.get("recap") or {}
        sents = recap_data.get("sentences") or []
        if sents:
            lines.extend(sents)
        else:
            lines.append(
                f"Time: {format_human_time(data['time'])} | Place: {data['place']} | Money: {data['money']} scrip"
            )
        return "\n".join(lines)

    if cmd == "recap":
        sents = data.get("sentences") or []
        return "\n".join(sents) if sents else "Nothing to recap yet."

    if cmd in ("status", "next", "what"):
        pl = data["place"]
        pr = data["player"]
        bk = data.get("bunk") or {}
        lines = [
            f"Time: {format_human_time(data['time'])} | Place: {pl['name']} (open {pl.get('open_hours', '24h')})",
            f"Player: {pr['name']} | Money: {pr['money']} scrip",
        ]
        if bk.get("place_id"):
            nights = int(bk.get("nights_left", 0))
            n_word = "night" if nights == 1 else "nights"
            unit_part = f"{bk['unit']}, " if bk.get("unit") else ""
            b_line = f"Bunk: {nights} paid {n_word} at {bk.get('place_name') or bk['place_id']} ({unit_part}{bk.get('nightly_rate', 18)} scrip/night)"
            if bk.get("warning"):
                b_line += f" — {bk['warning']}"
            lines.append(b_line)
        jobs = data.get("jobs") or []
        if jobs:
            j_bits = []
            for j in jobs:
                prog = f" ({j['minutes_worked']}m worked, {j['minutes_remaining']}m left)" if j.get("minutes_worked") else ""
                due = f", due {format_human_time(j['due_at'])}" if j.get("due_at") else ""
                j_bits.append(f"{j['title']}{prog}{due}")
            lines.append("Jobs: " + "; ".join(j_bits))
        else:
            lines.append("Jobs: none")
        promises = data.get("promises") or []
        if promises:
            lines.append("Promises: " + "; ".join(f"{p['id']}: {p['text']}" for p in promises))
        else:
            lines.append("Promises: none")
        debts = data.get("debts") or []
        if debts:
            lines.append("Debts: " + "; ".join(f"{d['remaining']} scrip ({d['reason']})" for d in debts))
        else:
            lines.append("Debts: none")
        due_next = data.get("due_next") or []
        if due_next:
            lines.append("Due next:")
            for item in due_next:
                lines.append(f"  - {format_human_time(item['at'])}: {item['label']}")
        if data.get("suggestions"):
            lines.append("You could:")
            for sug in data["suggestions"]:
                lines.append(f"  - {sug}")
        return "\n".join(lines)

    if cmd == "help":
        lines = [data.get("summary", ""), ""]
        for c in data.get("commands", []):
            lines.append(f"  {c['command']:<38} {c['description']}")
        if data.get("can_attempt"):
            lines.append("")
            lines.append(data["can_attempt"])
        return "\n".join(lines)

    if cmd == "scene":
        pl = data["place"]
        pinfo = data.get("player") or {}
        lines = [
            f"{pl['name']} ({format_human_time(data['time'])}, open {pl.get('open_hours', '24h')})",
        ]
        if not pl.get("description_seen") and pl.get("description"):
            lines.append(pl["description"])
        lines.append(
            f"You: {pinfo.get('name', '')} | {pinfo.get('money', 0)} scrip | Bunk nights left: {pinfo.get('bunk_nights_left', 0)}"
        )
        if data.get("your_bunk"):
            lines.append(str(data["your_bunk"]["summary"]))
        if data.get("people"):
            lines.append("Here:")
            for p in data["people"]:
                obs = p.get("seen_as") or ""
                seen_tag = " [already described]" if p.get("description_seen") else ""
                lines.append(f"  - {p['display']} ({obs}){seen_tag}")
                dirs = p.get("directions") or {}
                if dirs and not p.get("description_seen"):
                    dir_bits = [f"{k.replace('_', ' ')}: {v}" for k, v in dirs.items() if v]
                    if dir_bits:
                        lines.append(f"    [{'; '.join(dir_bits)}]")
        if data.get("ships"):
            ships = ", ".join(f"{s['name']} [{s['status']}]" for s in data["ships"])
            lines.append(f"Ships: {ships}")
        if pl.get("exits") and not pl.get("exits_seen"):
            ex_str = ", ".join(f"{e['name']} ({e['minutes']}m, {e['open_hours']})" for e in pl["exits"])
            lines.append(f"Exits: {ex_str}")
        if data.get("notices"):
            lines.append("Notices:")
            for n in data["notices"]:
                lines.append(f"  - {n['text']}")
        if data.get("offers"):
            lines.append("Open offers:")
            for o in data["offers"]:
                lines.append(f"  - {o['title']} ({o['id']}): {o['pay']} scrip, {o['duration_hours']}h")
        if data.get("promises"):
            lines.append("Promises:")
            for pr in data["promises"]:
                lines.append(f"  - [{pr['status']}] {pr['id']}: {pr['text']}")
        if data.get("contracts"):
            lines.append("Contracts:")
            for c in data["contracts"]:
                lines.append(f"  - [{c['state']}] {c['id']}: {c['title']}")
        if data.get("actions"):
            lines.append("Available acts:")
            for a in data["actions"]:
                lines.append(f"  - {a['id']}: {a['label']}")
        if data.get("recent_events"):
            lines.append("Recent events:")
            for ev in data["recent_events"][-6:]:
                sent = _format_history_sentence(ev)
                if sent:
                    lines.append(f"  - {format_human_time(ev.get('time'))}: {sent}")
        return "\n".join(lines)

    if cmd == "look":
        pl = data["place"]
        lines = [
            f"{pl['name']} ({format_human_time(data['time'])}, open {pl.get('open_hours', '24h')})",
            pl.get("description", ""),
        ]
        if data.get("people"):
            lines.append("Here:")
            for p in data["people"]:
                obs = p.get("seen_as") or p.get("activity", "")
                lines.append(f"  - {p['display']} ({obs})")
        if isinstance(data.get("crowd"), dict) and data["crowd"].get("summary"):
            lines.append(f"Crowd: {data['crowd']['summary']}")
            for b in data["crowd"].get("bystanders") or []:
                if isinstance(b, dict) and b.get("text"):
                    lines.append(f"  - Passing face: {b['text']}")
        if data.get("ships"):
            ships = ", ".join(f"{s['name']} [{s['status']}]" for s in data["ships"])
            lines.append(f"Ships: {ships}")
        if pl.get("exits"):
            ex_str = ", ".join(
                f"{e['name']} ({e['minutes']}m, {e['open_hours']})" for e in pl["exits"]
            )
            lines.append(f"Exits: {ex_str}")
        if data.get("known_places"):
            lines.append("Known places:")
            for kp in data["known_places"]:
                mins = f"{kp['minutes']}m" if kp.get("minutes") is not None else "?"
                lines.append(f"  - {kp['name']} ({mins}, open {kp['open_hours']})")
        if data.get("your_bunk"):
            lines.append(str(data["your_bunk"]["summary"]))
        elif data.get("bunk"):
            bk = data["bunk"]
            nights = int(bk.get("nights_left", 0))
            n_word = "night" if nights == 1 else "nights"
            b_line = f"Bunk: {nights} paid {n_word} remaining ({bk.get('nightly_rate', 18)} scrip/night)."
            if bk.get("warning"):
                b_line += f" {bk['warning']}"
            lines.append(b_line)
        if data.get("traces"):
            lines.append("Notices:")
            for tr in data["traces"]:
                lines.append(f"  - {tr['text']}")
        if data.get("place_notices"):
            lines.append("Posted here:")
            for pn in data["place_notices"]:
                lines.append(f"  - {pn['text']}")
        if data.get("noticed"):
            lines.append("Noticed:")
            for nr in data["noticed"]:
                lines.append(f"  - [{nr['id']}] {nr['cue']}")
        return "\n".join(lines)

    if cmd == "people":
        crowd = data.get("crowd") if isinstance(data.get("crowd"), dict) else None
        if not data.get("people"):
            if crowd and crowd.get("summary"):
                lines = [f"No familiar faces here right now. {crowd['summary']}"]
                for b in crowd.get("bystanders") or []:
                    if isinstance(b, dict) and b.get("text"):
                        lines.append(f"- Passing face: {b['text']}")
                return "\n".join(lines)
            return "Nobody else is here."
        lines = []
        for p in data["people"]:
            extra = []
            if p.get("status") and p["status"] != "alive":
                extra.append(p["status"])
            if p.get("here"):
                extra.append("here")
            tag = f" [{', '.join(extra)}]" if extra else ""
            obs = p.get("seen_as") or p.get("activity", "")
            lines.append(f"- {p['display']} ({obs}){tag}")
        if crowd and crowd.get("summary"):
            lines.append(f"Crowd: {crowd['summary']}")
            for b in crowd.get("bystanders") or []:
                if isinstance(b, dict) and b.get("text"):
                    lines.append(f"- Passing face: {b['text']}")
        return "\n".join(lines)

    if cmd == "move":
        base = f"Walked to {data['name']} ({data['minutes']}m). Time is now {format_human_time(data['time'])}."
        left = data.get("shift_left_early") or []
        if left:
            notes = [str(item.get("employer_reaction") or "").strip() for item in left if isinstance(item, dict)]
            notes = [n for n in notes if n]
            if notes:
                return base + "\n" + "\n".join(notes)
        return base

    if cmd in ("wait", "advance"):
        if "events_processed" in data:
            hdr = (
                f"Time advanced from {format_human_time(data['from_time'])} to "
                f"{format_human_time(data['time'])} ({data.get('events_processed', 0)} world events)."
            )
        else:
            hdr = f"Time advanced from {format_human_time(data['from_time'])} to {format_human_time(data['time'])}."
        lines = [hdr]
        if data.get("living_costs_summary"):
            lines.append(str(data["living_costs_summary"]))
        seen_n: set[str] = set()
        for n in data.get("notices") or []:
            txt = f"Noticed ({format_human_time(n['time'])}): {n['text']}"
            seen_n.add(n["text"])
            lines.append(txt)
        for ch in data.get("world_changes") or []:
            if not any(sn in ch for sn in seen_n):
                lines.append(f"  - {ch}")
        if data.get("stopped_for_decision"):
            lines.append(f"Paused for decision: {data.get('stop_reason', 'player decision required')}")
        elif data.get("stopped_for_notice"):
            lines.append(f"Stopped at {format_human_time(data['time'])} because something happened here.")
        return "\n".join(lines)

    if cmd == "talk":
        who = data["person"]["name"]
        obs = data["person"].get("seen_as") or data["person"].get("activity", "")
        lines = [f"{who} ({obs}):"]
        spoken = False
        if data.get("woken"):
            lines.append(f"  {data['woken']['reaction']}")
        topics_list = data.get("topics") or []
        for t in topics_list:
            if t.get("says"):
                lines.append(f"  \"{t['says']}\"")
                spoken = True
        # Only render shared claim prose when no topic spoke for the resident (e.g. claim-only NPCs),
        # and NEVER print fact IDs, truth values, or 'Believes false'.
        if not spoken and data.get("shared"):
            for item in data["shared"]:
                stmt = str(item.get("statement") or "").strip()
                if stmt:
                    lines.append(f"  \"{stmt}\"")
                    spoken = True
        if data.get("delivery_completed"):
            dc = data["delivery_completed"]
            lines.append(f"  Delivered {dc['title']} to {dc['recipient']} (+{dc['pay']} scrip).")
            spoken = True
        if not spoken and data.get("reply"):
            lines.append(f"  \"{data['reply']}\"")
            spoken = True
        gen = data.get("general") or {}
        outcome = data.get("outcome") or ""
        direction = data.get("direction") or {}
        if data.get("life_turn"):
            from methuselah.lives import plain_life_sentence

            lsent = plain_life_sentence(data["life_turn"])
            if lsent:
                lines.append(f"  {lsent}")
                spoken = True
        if not spoken:
            manner = str(direction.get("manner") or "").strip()
            rather = direction.get("rather_talk_about") or []
            if outcome == "small_talk":
                if manner:
                    lines.append(f"  {manner}")
                else:
                    lines.append(f"  {who} nods briefly.")
                spoken = True
            elif outcome == "repeated":
                lines.append(f"  {who} has already covered that subject.")
                if manner:
                    lines.append(f"  ({manner})")
                spoken = True
            elif outcome == "offer_declined":
                lines.append(f"  {who} drops the offer.")
                if manner:
                    lines.append(f"  ({manner})")
                spoken = True
            else:
                if manner:
                    lines.append(f"  {manner}")
                if rather:
                    lines.append(f"  Would rather talk about: {'; '.join(str(x) for x in rather)}.")
                else:
                    lines.append(f"  {who} has no answer on that.")
                spoken = True
        next_step = direction.get("next_step")
        if isinstance(next_step, dict) and next_step.get("where") and outcome in ("no_answer", "repeated"):
            who_role = f" ({next_step['who']})" if next_step.get("who") else ""
            why_txt = f" — {next_step['why']}" if next_step.get("why") else ""
            lines.append(f"  Try: {next_step['where']}{who_role}{why_txt}")
        if gen.get("offers") and outcome != "repeated" and not data.get("repeated"):
            lines.append("  Open offers:")
            for o in gen["offers"]:
                lines.append(f"    - {o['title']} ({o['id']}): {o['pay']} scrip, {o['duration_hours']}h")
            spoken = True
        if data.get("request"):
            rq = data["request"]
            if rq.get("status") in ("raised", "open") and rq.get("pitch"):
                lines.append(f"  Request [{rq['id']}]: {rq['title']} — \"{rq['pitch']}\"")
                if rq.get("ask_player"):
                    lines.append(f"  Asks: \"{rq['ask_player']}\"")
                spoken = True
        if not spoken:
            lines.append(f"  {who} turns back to what they were doing.")
        if "storyteller_only" in data:
            st = data["storyteller_only"]
            lines.append("--- STORYTELLER ONLY ---")
            lines.append(f"Trust toward player: {st.get('trust_toward_player', 0)}")
            if st.get("wants"):
                lines.append("Wants: " + "; ".join(st["wants"]))
            if st.get("refused_offers"):
                lines.append("Refused offers: " + ", ".join(st["refused_offers"]))
            if st.get("all_matching_topics"):
                lines.append(f"All matching topics ({len(st['all_matching_topics'])}):")
                for mt in st["all_matching_topics"]:
                    flags = []
                    if mt.get("reveals"):
                        flags.append(f"reveals={mt['reveals']}")
                    if mt.get("already_said"):
                        flags.append("already_said")
                    if mt.get("suppressed_by_refusal"):
                        flags.append("suppressed_by_refusal")
                    tag = f" [{', '.join(flags)}]" if flags else ""
                    lines.append(f"  - \"{mt['says']}\"{tag}")
            if st.get("holding_back"):
                lines.append("Holding back:")
                for hb in st["holding_back"]:
                    fid_tag = f"[{hb['fact']}] " if hb.get("fact") else ""
                    why_tag = f" (why: {hb['why']})" if hb.get("why") else ""
                    lines.append(f"  - {fid_tag}{hb['statement']}{why_tag}")
            else:
                lines.append("Holding back: nothing")
            if st.get("gated_topics"):
                lines.append("Gated topics:")
                for gt in st["gated_topics"]:
                    rev_tag = f" -> {gt['reveals']}" if gt.get("reveals") else ""
                    why_tag = f" (why: {gt['why']})" if gt.get("why") else ""
                    lines.append(f"  - ask={', '.join(gt.get('ask', []))}{rev_tag}{why_tag}")
        return "\n".join(lines)

    if cmd == "record":
        if "seq" in data:
            return f"Recorded note with {data['with']} at {format_human_time(data['time'])} (event #{data['seq']}): {data['text']}"
        return f"Recorded note with {data['with']} at {format_human_time(data['time'])}: {data['text']}"

    if "proposal_id" in data and data.get("status") == "pending":
        lines = [f"Proposal {data['proposal_id']}: {data['summary']}"]
        cost = data.get("cost") or {}
        cost_parts = []
        if cost.get("money"):
            cost_parts.append(f"{cost['money']} scrip")
        if cost.get("minutes"):
            cost_parts.append(f"{cost['minutes']}m")
        if cost_parts:
            lines.append(f"Cost: {', '.join(cost_parts)}")
        if data.get("notice"):
            lines.append(f"Note: {data['notice']}")
        lines.append(f"Run `confirm {data['proposal_id']}` or `decline {data['proposal_id']}`.")
        return "\n".join(lines)

    if cmd == "confirm":
        res = data.get("result") or {}
        if isinstance(res, dict) and res.get("summary"):
            lines = [str(res["summary"])]
            if res.get("next_step"):
                lines.append(f"Next: {res['next_step']}")
            return "\n".join(lines)
        lines = [f"Confirmed {data['proposal_id']} at {format_human_time(data['time'])}."]
        next_step = res.get("next_step") if isinstance(res, dict) else None
        if isinstance(res, dict):
            shown = {k: v for k, v in res.items() if k not in ("next_step", "action_id", "succeeded")}
            if shown:
                lines.append(_format_prose_fallback(shown, indent=1))
        elif res:
            lines.append(_format_prose_fallback(res, indent=1))
        if next_step:
            lines.append(f"Next: {next_step}")
        return "\n".join(lines)

    if cmd == "decline":
        return f"Declined {data['proposal_id']} at {format_human_time(data['time'])}."

    if cmd == "act":
        acts = data.get("actions") or []
        if not acts:
            return f"No listed actions here right now ({format_human_time(data.get('time', ''))})."
        lines = [f"Available actions at {data.get('place', '')} ({format_human_time(data.get('time', ''))}):"]
        for a in acts:
            cost = a.get("cost") or {}
            c_bits = []
            if cost.get("money"):
                c_bits.append(f"{cost['money']} scrip")
            if cost.get("minutes"):
                c_bits.append(f"{cost['minutes']}m")
            c_str = f" [{', '.join(c_bits)}]" if c_bits else ""
            lines.append(f"  - {a['id']}: {a['label']}{c_str}")
        return "\n".join(lines)

    if cmd == "job":
        if "available" in data or "active" in data:
            lines = []
            active = data.get("active") or []
            avail = data.get("available") or []
            if active:
                lines.append("Active jobs:")
                for j in active:
                    dest = f" -> {j['destination']}" if j.get("destination") else ""
                    due = f" (due {format_human_time(j['due_at'])})" if j.get("due_at") else ""
                    lines.append(f"  - {j['id']}: {j['title']} ({j['pay']} scrip, {j['kind']}{dest}{due})")
            if avail:
                lines.append("Open jobs:")
                for j in avail:
                    dest = f" -> {j['destination']}" if j.get("destination") else ""
                    due = f" (due {format_human_time(j['due_at'])})" if j.get("due_at") else ""
                    proof = ""
                    if j.get("requires_proof") and not j.get("qualified", True) and j.get("missing_proof"):
                        proof = f" [needs: {'; '.join(j['missing_proof'])}]"
                    lines.append(f"  - {j['id']}: {j['title']} ({j['pay']} scrip, {j['duration_hours']}h, {j['kind']} at {j['place']}{dest}{due}){proof}")
            return "\n".join(lines) if lines else "No open or active jobs."
        if data.get("status") == "quit":
            return f"Quit job {data['job_id']} at {format_human_time(data['time'])}."
        if data.get("paused"):
            lines = [f"Paused {data.get('title', data['job_id'])} at {format_human_time(data['time'])} ({data.get('minutes_worked', 0)}m worked, {data.get('minutes_remaining', 0)}m left)."]
            for b in data.get("beats") or []:
                lines.append(f"  {b['text']}")
            for n in data.get("notices") or []:
                lines.append(f"Noticed: {n['text']}")
            if data.get("next_step"):
                lines.append(f"Next: {data['next_step']}")
            return "\n".join(lines)
        if data.get("summary"):
            lines = []
            for se in data.get("shift_events") or []:
                lines.append(f"  - {se['text']}")
                if se.get("noticed"):
                    lines.append(f"    ({se['noticed']})")
            lines.append(str(data["summary"]))
            sp = data.get("skill_progress")
            if isinstance(sp, dict):
                rank_note = f"{sp['skill_name']}: {sp['rank']}"
                if sp.get("ranked_up"):
                    rank_note += f" (improved from {sp['previous_rank']})"
                lines.append(f"  Skill: {rank_note}")
                if sp.get("better_than_last"):
                    lines.append(f"  {sp['better_than_last']}")
                if sp.get("coworker_remark"):
                    lines.append(f"  {sp['coworker_remark']}")
            if data.get("reference_granted"):
                lines.append(f"  Reference: {data['reference_granted'].get('note', 'Written reference granted.')}")
            return "\n".join(lines)
        if data.get("delivered_to"):
            return f"Delivered {data['job_id']} to {data['delivered_to']} (+{data['pay']} scrip). Time is now {format_human_time(data['time'])}."
        if "hours" in data:
            return f"Worked {data['job_id']} for {data['hours']}h (+{data['pay']} scrip). Time is now {format_human_time(data['time'])}."

    if cmd == "course":
        if "courses" in data:
            courses = data.get("courses") or []
            if not courses:
                return "No courses listed."
            lines = ["Courses & certificates:"]
            for c in courses:
                tag = " [certified]" if c.get("certified") else ""
                enr = c.get("enrollment")
                if enr:
                    tag = f" [enrolled: {enr['drills_done']}/{enr['drills_required']} drills]"
                lines.append(
                    f"  - {c['id']}: {c['name']} — {c['price']} scrip at {c['location_name']} "
                    f"({c['drills_required']} drill days, retake {c['retake_fee']} scrip){tag}"
                )
            return "\n".join(lines)
        if data.get("summary"):
            lines = [str(data["summary"])]
            if data.get("next_step"):
                lines.append(f"Next: {data['next_step']}")
            return "\n".join(lines)

    if cmd == "skills":
        lines = []
        sks = data.get("skills") or []
        if sks:
            lines.append("Your standing:")
            for s in sks:
                stale = f", {s['staleness']}" if s.get("staleness") and s["staleness"] != "sharp" else ""
                lines.append(f"  - {s['name']}: {s['rank']}{stale}")
        else:
            lines.append("Your standing: novice (no trades practiced yet).")
        certs = data.get("certificates") or []
        if certs:
            lines.append("Certificates:")
            for c in certs:
                exp = f", valid until {c['expires_at'][:10]}" if c.get("expires_at") else ""
                lines.append(f"  - {c['name']} ({c['card_number']}, issued {c['issued_at'][:10]}{exp}) [{c['status']}]")
        refs = data.get("references") or []
        if refs:
            lines.append("References:")
            for r in refs:
                lines.append(f"  - {r['from']}: {r['note']}")
        apprs = data.get("apprenticeships") or []
        if apprs:
            lines.append("Apprenticeships:")
            for a in apprs:
                lines.append(f"  - [{a['status']}] {a['id']}: {a['role']} in {a['skill_name']} with {a['other']} ({a['sessions_done']} sessions)")
        return "\n".join(lines)

    if cmd == "masters":
        ms = data.get("masters") or []
        if not ms:
            return "No recognized masters listed."
        lines = ["Recognized specialists & masters on Ceres:"]
        for m in ms:
            where = f" at {m['workplace']}" if m.get("workplace") else ""
            lines.append(f"  - {m['display']} — {m['skill_name']} ({m['rank']}){where}, typical fee {m['typical_fee']} scrip")
            if m.get("reputation"):
                lines.append(f"    {m['reputation']}")
            if m.get("heard_from"):
                lines.append(f"    Heard via: {m['heard_from']}")
        return "\n".join(lines)

    if cmd == "apprentice":
        if "apprenticeships" in data:
            apprs = data.get("apprenticeships") or []
            if not apprs:
                return "No apprenticeships on record."
            lines = ["Apprenticeships:"]
            for a in apprs:
                lines.append(
                    f"  - [{a['status']}] {a['id']}: {a['role']} in {a['skill_name']} with {a['other']} ({a['sessions_done']} sessions)"
                )
            return "\n".join(lines)
        if data.get("summary"):
            return str(data["summary"])

    if cmd == "contract":
        if "contract" in data:
            c = data["contract"]
            return (
                f"Contract {c['id']}: {c['title']} [{c['status']}]\n"
                f"  Amount: {c['amount']} scrip (held: {c.get('hold_balance', 0)}) | Parties: {', '.join(c.get('parties', []))}\n"
                f"  Terms: {c.get('terms') or '(none)'}"
            )
        if "contracts" in data:
            if not data["contracts"]:
                return "No contracts on record."
            lines = ["Contracts:"]
            for c in data["contracts"]:
                lines.append(f"  - {c['id']} [{c['status']}]: {c['title']} ({c['amount']} scrip, held {c.get('hold_balance', 0)})")
            return "\n".join(lines)

    if cmd == "promise":
        if "promises" in data:
            if not data["promises"]:
                return "No promises recorded."
            lines = ["Promises:"]
            for pr in data["promises"]:
                due = f" (due {format_human_time(pr['due_at'])})" if pr.get("due_at") else ""
                lines.append(f"  - {pr['id']} [{pr['status']}] to {pr['to']}: {pr['text']}{due}")
            return "\n".join(lines)
        return f"Promise {data.get('promise_id', '')} marked {data.get('status', '')} at {format_human_time(data.get('time', ''))}."

    if cmd == "detail":
        if "detail" in data:
            d = data["detail"]
            pinfo = data.get("person") or {}
            who = pinfo.get("name") or pinfo.get("id") or "resident"
            return f"Saved detail for {who} ({d.get('subject', '')}): {d.get('text', '')}"
        if "details" in data:
            pinfo = data.get("person") or {}
            who = pinfo.get("name") or pinfo.get("id") or "resident"
            dets = data.get("details") or []
            if not dets:
                return f"No saved details for {who}."
            return f"Details for {who}:\n" + "\n".join(f"  - [{d['subject']}] {d['text']}" for d in dets)
        ppl = data.get("people") or []
        if not ppl:
            return "No saved per-person details."
        lines = ["Saved details:"]
        for item in ppl:
            lines.append(f"  {item.get('name') or item.get('person')}:")
            for d in item.get("details") or []:
                lines.append(f"    - [{d['subject']}] {d['text']}")
        return "\n".join(lines)

    if cmd == "request":
        if "requests" in data:
            reqs = data.get("requests") or []
            if not reqs:
                return "No personal requests remembered yet."
            lines = ["Personal requests:"]
            for r in reqs:
                lines.append(f"  - {r['id']} [{r['status']}] ({r.get('person_name', r.get('person', ''))}): {r['title']}")
            return "\n".join(lines)
        if "answer" in data:
            pinfo = data.get("person") or {}
            who = pinfo.get("name") or pinfo.get("id") or "resident"
            return f"Recorded your answer to {who}: {data['answer']}"
        if "outcome" in data:
            return f"Request {data.get('request_id', '')} [{data.get('status', '')}]: {data['outcome']}"

    if cmd == "brief":
        pub = data["public"]
        lines = [
            f"Time: {format_human_time(pub['time'])} | Place: {pub['place']['name']} | Player: {pub['player']['name']} ({pub['player']['money']} scrip)",
        ]
        if pub["player"].get("job"):
            lines.append(f"Job: {pub['player']['job']}")
        if pub["player"].get("heir"):
            reg = "registered" if pub["player"].get("heir_registered") else "declared"
            lines.append(f"Heir: {pub['player']['heir']} ({reg})")
        if pub.get("people"):
            lines.append("Present: " + ", ".join(p["display"] for p in pub["people"]))
        if pub.get("known_facts"):
            lines.append("Known facts:")
            for kf in pub["known_facts"]:
                ref_label = kf.get("fact") or kf.get("note") or "note"
                lines.append(f"  - [{ref_label}] {kf['belief']} ({kf['source']})")
        if pub.get("promises"):
            lines.append("Open promises: " + "; ".join(f"{p['id']}: {p['text']}" for p in pub["promises"]))
        if pub.get("pending_proposals"):
            lines.append("Pending proposals: " + "; ".join(f"{p['id']} ({p['summary']})" for p in pub["pending_proposals"]))
        if "storyteller_only" in data:
            lines.append("--- STORYTELLER ONLY ---")
            st = data["storyteller_only"]
            lines.append(f"Hidden facts: {len(st.get('hidden_facts', []))}")
            for sid, sit in st.get("situations", {}).items():
                lines.append(f"Situation {sid}: status={sit['status']} outcome={sit['outcome']}")
        return "\n".join(lines)

    if cmd == "history":
        evs = data.get("events") or []
        if not evs:
            return "Nothing recorded yet."
        eff_viewer = viewer_id or str(data.get("viewer") or "")
        by_day: list[tuple[str, list[str]]] = []
        day_index: dict[str, int] = {}
        for ev in evs:
            sentence = _format_history_sentence(ev, viewer_id=eff_viewer)
            if not sentence:
                continue
            ts = ev.get("time", "")
            try:
                dt = parse_sim_time(ts)
                day_hdr = f"{dt.strftime('%A')} {dt.day} {dt.strftime('%B')}"
                hm = dt.strftime("%H:%M")
            except ValueError:
                day_hdr = "Undated"
                hm = ""
            if day_hdr not in day_index:
                day_index[day_hdr] = len(by_day)
                by_day.append((day_hdr, []))
            prefix = f"  {hm}  " if hm else "  "
            by_day[day_index[day_hdr]][1].append(f"{prefix}{sentence}")
        if not by_day:
            return "Nothing recorded yet."
        lines: list[str] = []
        for idx, (day_hdr, entries) in enumerate(by_day):
            if idx > 0:
                lines.append("")
            lines.append(day_hdr)
            lines.extend(entries)
        return "\n".join(lines)

    if cmd == "why":
        ref_label = data.get("fact") or data.get("note") or "note"
        lines = [f"Fact {ref_label}: {data['statement']}"]
        if "chain" in data:
            for step in data.get("chain", []):
                lines.append(f"  - {format_human_time(step['time'])} via {step['source']}: {step['belief']}")
        elif "claims_by_person" in data:
            lines.append(f"Truth={data.get('truth')} | Hidden={data.get('hidden')}")
            for pid, clist in data["claims_by_person"].items():
                for c in clist:
                    lines.append(f"  - {pid} ({format_human_time(c['time'])} via {c['source']}): {c['belief']}")
        return "\n".join(lines)

    if cmd == "ledger":
        lines = [f"Ledger balanced={data['balanced']} (debits={data['total_debits']}, credits={data['total_credits']})"]
        acc_names = data.get("account_names") or {}
        for acc, bal in sorted(data.get("balances", {}).items()):
            label = acc_names.get(acc, acc)
            lines.append(f"  {label:<34} {bal:>8} scrip")
        if data.get("bunk"):
            bk = data["bunk"]
            nights = int(bk.get("nights_left", 0))
            n_word = "night" if nights == 1 else "nights"
            b_line = f"  Bunk nights paid: {nights} {n_word} ({bk.get('nightly_rate', 18)} scrip/night)"
            if bk.get("warning"):
                b_line += f" — {bk['warning']}"
            lines.append(b_line)
        entries = data.get("entries") or []
        if entries:
            lines.append("Transactions:")
            own_accs = set((data.get("balances") or {}).keys())
            for ent in entries:
                when = format_human_time(ent.get("time", ""))
                desc = ent.get("description") or ent.get("type") or "entry"
                el = ent.get("lines") or []
                own_delta = sum(int(x.get("delta", 0)) for x in el if x.get("account") in own_accs)
                if own_delta > 0:
                    amt_str = f"+{own_delta} scrip"
                elif own_delta < 0:
                    amt_str = f"{own_delta} scrip"
                else:
                    amt_str = f"{int(ent.get('amount', 0))} scrip"
                lines.append(f"  {when:<28} {amt_str:>11}  {desc}")
        return "\n".join(lines)

    if cmd == "check":
        status = "OK" if data.get("ok") else "FAILED"
        if "event_count" not in data and "checks" not in data and "errors" not in data:
            if data.get("problem"):
                return f"Integrity check: {status} — {data['problem']}"
            return f"Integrity check: {status}"
        lines = [f"Integrity check: {status} ({data.get('event_count', 0)} events)"]
        for k, v in (data.get("checks") or {}).items():
            lines.append(f"  - {k}: {'pass' if v else 'FAIL'}")
        for err in data.get("errors") or []:
            lines.append(f"  ERROR: {err}")
        return "\n".join(lines)

    if cmd == "rebuild":
        status = "OK" if data.get("ok") else "FAILED"
        if "replayed_events" not in data:
            if data.get("problem"):
                return f"Rebuild: {status} — {data['problem']}"
            return f"Rebuild: {status}"
        return f"Rebuild: {status} (replayed {data.get('replayed_events', 0)} events, errors={len(data.get('errors') or [])})"

    if cmd == "repair":
        status = "OK" if data.get("ok") else "FAILED"
        if data.get("repaired"):
            n_merged = len(data.get("merged_obligations") or []) + len(data.get("merged_debts") or [])
            if "merged_count" in data:
                n_merged = int(data["merged_count"])
            return f"Repair: {status} (settled {n_merged} self-owed obligation(s)/debt(s))."
        return f"Repair: {status} (nothing needed repair)."

    if cmd == "backup":
        if "event_count" in data:
            line = f"Backup saved to {data['destination']} ({data.get('event_count', 0)} events)."
        else:
            line = f"Backup saved to {data['destination']}."
        if data.get("checkpoint_busy"):
            line += f"\nNote: {data.get('warning', 'WAL checkpoint was busy because another reader is open.')}"
        return line

    return _format_prose_fallback(data)


def _emit(ok: bool, payload: Any, *, json_mode: bool, cmd: str = "", exit_code: int = 0, viewer_id: str = "") -> int:
    if json_mode:
        if ok:
            print(json.dumps({"ok": True, "data": payload}, ensure_ascii=True))
        else:
            print(json.dumps({"ok": False, "reason": str(payload)}, ensure_ascii=True))
    else:
        if ok:
            print(_format_text(cmd, payload, viewer_id=viewer_id))
        else:
            print(f"Refused: {payload}" if exit_code == 2 else f"Error: {payload}")
    return exit_code


class _CLIUsageError(Exception):
    """Raised when CLI command parsing fails so we emit a plain sentence instead of an argparse dump."""


class _QuietArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise _CLIUsageError(message)


_KNOWN_TOP_COMMANDS = frozenset(
    {
        "new",
        "load",
        "help",
        "status",
        "recap",
        "next",
        "what",
        "scene",
        "look",
        "people",
        "move",
        "wait",
        "advance",
        "talk",
        "tell",
        "record",
        "pay",
        "contract",
        "job",
        "course",
        "skills",
        "masters",
        "apprentice",
        "promise",
        "heir",
        "act",
        "attempt",
        "confirm",
        "decline",
        "brief",
        "history",
        "why",
        "ledger",
        "check",
        "rebuild",
        "repair",
        "backup",
        "unseal",
    }
)


def _friendly_cli_error(cleaned: list[str], raw_message: str) -> str:
    """Turn an argparse failure into a plain English sentence (never dumping internal command lists)."""
    if not cleaned:
        return "Tell me what you want to do, or run 'help' to see the commands."
    first = cleaned[0]
    if first not in _KNOWN_TOP_COMMANDS:
        return (
            f"I don't know the command '{first}'. Try 'look', 'people', 'move <place>', "
            f"'talk <person> --topic <words>', 'status', or 'help' to see what you can do."
        )
    hints = {
        "move": "Tell me where to walk: move <place>.",
        "wait": "Tell me how long to wait: wait <duration> (for example 30m, 4h, 2d, or Friday).",
        "advance": "Tell me how long to advance: advance <duration>.",
        "talk": "Tell me who to speak with: talk <person> --topic <words>.",
        "tell": "Tell me who to inform and which note: tell <person> --fact <note>.",
        "record": "Use: record --with <person> --text <words>.",
        "pay": "Use: pay <person> <amount> --for <reason>.",
        "contract": "Use: contract offer|sign|show (for example: contract show, or contract sign <id>).",
        "job": "Use: job list|take <id>|work [id]|quit [id].",
        "course": "Use: course list|enroll <id>|drill <id>|exam <id>.",
        "skills": "Use: skills.",
        "masters": "Use: masters [--skill <id>].",
        "apprentice": "Use: apprentice list|ask <person> --skill <id> [--fee N]|take <person> --skill <id>|train [id]|end <id>.",
        "promise": "Use: promise list, promise add --to <person> --text <words>, or promise keep|break <id>.",
        "heir": "Use: heir name <person>.",
        "confirm": "Use: confirm <proposal-id> [--by-player <words>].",
        "decline": "Use: decline <proposal-id>.",
        "why": "Use: why <note-id>.",
        "attempt": "Use: attempt --text <what you try> --acts <json>.",
    }
    return hints.get(first, f"That '{first}' command was missing something. Run 'help' to see how to use it.")


def _build_parser() -> argparse.ArgumentParser:
    parser = _QuietArgumentParser(prog="methuselah", add_help=False)
    sub = parser.add_subparsers(dest="command", parser_class=_QuietArgumentParser)

    p_new = sub.add_parser("new")
    p_new.add_argument("--seed", type=int, default=1)
    p_new.add_argument("--content", default="content")
    p_new.add_argument("--clock", choices=["test", "real"], default="real")
    p_new.add_argument("--player", default=None)
    p_new.add_argument("--recast", action="store_true")
    p_new.add_argument("--sealed", action="store_true")
    p_new.add_argument("--force", action="store_true")

    sub.add_parser("load")
    sub.add_parser("help")
    sub.add_parser("status")
    sub.add_parser("recap")
    sub.add_parser("next")
    p_what = sub.add_parser("what")
    p_what.add_argument("rest", nargs="*")

    sub.add_parser("scene")

    p_look = sub.add_parser("look")
    p_look.add_argument("target", nargs="?")

    p_people = sub.add_parser("people")
    p_people.add_argument("--all", action="store_true")

    p_move = sub.add_parser("move")
    p_move.add_argument("place", nargs="+")

    p_comm = sub.add_parser("commitments")
    p_comm.add_argument("--for-move", dest="for_move", default=None)
    p_comm.add_argument("--for-wait", dest="for_wait", default=None)

    for wname in ("wait", "advance"):
        p_w = sub.add_parser(wname)
        p_w.add_argument("duration", nargs="*")
        p_w.add_argument("--until", dest="until_time", default=None)
        p_w.add_argument("--through", action="store_true")

    p_talk = sub.add_parser("talk")
    p_talk.add_argument("person", nargs="+")
    p_talk.add_argument("--topic", default="")
    p_talk.add_argument("--act", default=None)
    p_talk.add_argument("--subject", default="")

    p_tell = sub.add_parser("tell")
    p_tell.add_argument("person", nargs="+")
    p_tell.add_argument("--fact", required=True)
    p_tell.add_argument("--reveal-source", action="store_true")

    p_show = sub.add_parser("show")
    p_show.add_argument("fact", nargs="+")
    p_show.add_argument("--to", dest="to_person", required=True)

    p_appt = sub.add_parser("appointment")
    ap_sub = p_appt.add_subparsers(dest="appt_cmd")
    ap_sub.add_parser("list")
    ap_go = ap_sub.add_parser("go")
    ap_go.add_argument("appointment_id", nargs="?", default=None)

    p_board = sub.add_parser("board")
    p_board.add_argument("place", nargs="*")
    p_board.add_argument("--category", default=None)

    p_pb = sub.add_parser("passerby")
    pb_sub = p_pb.add_subparsers(dest="pb_cmd")
    pb_meet = pb_sub.add_parser("meet")
    pb_meet.add_argument("--role", default="")
    pb_meet.add_argument("--detail", default="")
    pb_name = pb_sub.add_parser("name")
    pb_name.add_argument("--role", default="")
    pb_name.add_argument("--detail", default="")

    p_rec = sub.add_parser("record")
    p_rec.add_argument("--with", dest="with_person", required=True)
    p_rec.add_argument("--text", default="")
    p_rec.add_argument("--player-said", dest="player_said", default="")
    p_rec.add_argument("--npc-said", dest="npc_said", default="")
    p_rec.add_argument("--act", default="")
    p_rec.add_argument("--subject", default="")

    p_detail = sub.add_parser("detail")
    d_sub = p_detail.add_subparsers(dest="detail_cmd")
    d_add = d_sub.add_parser("add")
    d_add.add_argument("person", nargs="+")
    d_add.add_argument("--subject", required=True)
    d_add.add_argument("--text", required=True)
    d_list = d_sub.add_parser("list")
    d_list.add_argument("person", nargs="*")

    p_req = sub.add_parser("request")
    rq_sub = p_req.add_subparsers(dest="request_cmd")
    rq_sub.add_parser("list")
    rq_do = rq_sub.add_parser("do")
    rq_do.add_argument("request_id")
    rq_ref = rq_sub.add_parser("refuse")
    rq_ref.add_argument("request_id")
    rq_fail = rq_sub.add_parser("fail")
    rq_fail.add_argument("request_id")
    rq_ans = rq_sub.add_parser("answer")
    rq_ans.add_argument("person", nargs="+")
    rq_ans.add_argument("--text", required=True)
    rq_ans.add_argument("--request", dest="request_id", default=None)

    p_life = sub.add_parser("life")
    lf_sub = p_life.add_subparsers(dest="life_cmd")
    lf_ch = lf_sub.add_parser("choose")
    lf_ch.add_argument("turn_id")
    lf_ch.add_argument("choice_id")

    p_pay = sub.add_parser("pay")
    p_pay.add_argument("person")
    p_pay.add_argument("amount", type=int)
    p_pay.add_argument("--for", dest="reason", required=True)
    p_pay.add_argument("--product", default=None)
    p_pay.add_argument("--nights", type=int, default=None)

    p_contract = sub.add_parser("contract")
    c_sub = p_contract.add_subparsers(dest="contract_cmd")
    c_off = c_sub.add_parser("offer")
    c_off.add_argument("contract_id", nargs="?")
    c_off.add_argument("--with", dest="counterparty")
    c_off.add_argument("--title")
    c_off.add_argument("--amount", type=int, default=0)
    c_off.add_argument("--interest", type=float, default=0.0)
    c_off.add_argument("--payee")
    c_off.add_argument("--due")
    c_off.add_argument("--terms", default="")

    c_sign = c_sub.add_parser("sign")
    c_sign.add_argument("contract_id")
    c_sign.add_argument("--by")

    c_show = c_sub.add_parser("show")
    c_show.add_argument("contract_id", nargs="?")

    c_cancel = c_sub.add_parser("cancel")
    c_cancel.add_argument("contract_id")

    p_job = sub.add_parser("job")
    j_sub = p_job.add_subparsers(dest="job_cmd")
    j_sub.add_parser("list")
    j_take = j_sub.add_parser("take")
    j_take.add_argument("job_id")
    j_quit = j_sub.add_parser("quit")
    j_quit.add_argument("job_id", nargs="?")
    j_work = j_sub.add_parser("work")
    j_work.add_argument("job_id", nargs="?")

    p_course = sub.add_parser("course")
    co_sub = p_course.add_subparsers(dest="course_cmd")
    co_sub.add_parser("list")
    co_enr = co_sub.add_parser("enroll")
    co_enr.add_argument("course_id")
    co_dr = co_sub.add_parser("drill")
    co_dr.add_argument("course_id")
    co_ex = co_sub.add_parser("exam")
    co_ex.add_argument("course_id")

    p_salv = sub.add_parser("salvage")
    sv_sub = p_salv.add_subparsers(dest="salvage_cmd")
    sv_sub.add_parser("status")
    sv_sub.add_parser("market")
    sv_sub.add_parser("lots")
    sv_sub.add_parser("wrecks")
    sv_strip = sv_sub.add_parser("strip")
    sv_strip.add_argument("lot_id")
    sv_strip.add_argument("--mode", default="careful")
    sv_filing = sv_sub.add_parser("filing")
    sv_filing.add_argument("wreck_id")
    sv_ticket = sv_sub.add_parser("ticket")
    sv_ticket.add_argument("wreck_id")
    sv_launch = sv_sub.add_parser("launch")
    sv_launch.add_argument("wreck_id")
    sv_insp = sv_sub.add_parser("inspect")
    sv_insp.add_argument("compartment_id")
    sv_work = sv_sub.add_parser("work")
    sv_work.add_argument("compartment_id")
    sv_work.add_argument("--mode", default="careful")
    sv_dec = sv_sub.add_parser("decide")
    sv_dec.add_argument("find_id")
    sv_dec.add_argument("choice_id")
    sv_sub.add_parser("return")

    sub.add_parser("skills")

    p_mast = sub.add_parser("masters")
    p_mast.add_argument("--skill", default=None)

    p_appr = sub.add_parser("apprentice")
    ap_sub = p_appr.add_subparsers(dest="apprentice_cmd")
    ap_sub.add_parser("list")
    ap_ask = ap_sub.add_parser("ask")
    ap_ask.add_argument("person", nargs="+")
    ap_ask.add_argument("--skill", required=True)
    ap_ask.add_argument("--fee", type=int, default=None)
    ap_take = ap_sub.add_parser("take")
    ap_take.add_argument("person", nargs="+")
    ap_take.add_argument("--skill", required=True)
    ap_tr = ap_sub.add_parser("train")
    ap_tr.add_argument("apprenticeship_id", nargs="?")
    ap_end = ap_sub.add_parser("end")
    ap_end.add_argument("apprenticeship_id")

    p_prom = sub.add_parser("promise")
    pr_sub = p_prom.add_subparsers(dest="promise_cmd")
    pr_add = pr_sub.add_parser("add")
    pr_add.add_argument("--to", required=True)
    pr_add.add_argument("--text", required=True)
    pr_add.add_argument("--due")
    pr_keep = pr_sub.add_parser("keep")
    pr_keep.add_argument("promise_id")
    pr_keep.add_argument("--note", default="")
    pr_break = pr_sub.add_parser("break")
    pr_break.add_argument("promise_id")
    pr_break.add_argument("--note", default="")
    pr_list = pr_sub.add_parser("list")
    pr_list.add_argument("--open", action="store_true")

    p_heir = sub.add_parser("heir")
    h_sub = p_heir.add_subparsers(dest="heir_cmd")
    h_name = h_sub.add_parser("name")
    h_name.add_argument("person", nargs="+")

    p_act = sub.add_parser("act")
    p_act.add_argument("action", nargs="*")

    p_att = sub.add_parser("attempt")
    p_att.add_argument("--text", required=True)
    p_att.add_argument("--acts", default=None)
    p_att.add_argument("--effects", default=None)

    p_conf = sub.add_parser("confirm")
    p_conf.add_argument("proposal_id")
    p_conf.add_argument("--by-player", default="")

    p_dec = sub.add_parser("decline")
    p_dec.add_argument("proposal_id")
    p_dec.add_argument("--by-player", default="")

    sub.add_parser("brief")

    p_hist = sub.add_parser("history")
    p_hist.add_argument("--about")
    p_hist.add_argument("--search")
    p_hist.add_argument("--limit", type=int, default=200)

    p_why = sub.add_parser("why")
    p_why.add_argument("fact_id")

    sub.add_parser("ledger")
    sub.add_parser("check")
    sub.add_parser("rebuild")
    sub.add_parser("repair")
    sub.add_parser("unseal")

    p_bak = sub.add_parser("backup")
    p_bak.add_argument("dest", nargs="?")
    p_bak.add_argument("--to", dest="dest_flag", default=None)
    p_bak.add_argument("--force", action="store_true")

    return parser


def all_cli_subcommands() -> dict[str, list[str]]:
    """Introspect `_build_parser()` and return `{top_command: [nested_subcommands...]}`."""
    parser = _build_parser()
    out: dict[str, list[str]] = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, subp in action.choices.items():
                nested: list[str] = []
                for sub_act in subp._actions:
                    if isinstance(sub_act, argparse._SubParsersAction):
                        nested.extend(sorted(sub_act.choices.keys()))
                out[str(name)] = nested
    return out


VALID_CONSENT_MARKS: frozenset[str] = frozenset({
    "free_short_undoable",
    "proposes",
    "guarded_direct",
    "admin_blocked",
})

# Engine-owned consent classification for EVERY CLI command and subcommand.
# Adding a new command to `_build_parser()` without marking it here fails the unit test.
CLI_COMMAND_CONSENT_MARKS: dict[tuple[str, ...], str] = {
    # Maintenance / runner-owned / admin commands (never allowed for an in-play storyteller)
    ("new",): "admin_blocked",
    ("load",): "admin_blocked",
    ("brief",): "admin_blocked",
    ("check",): "admin_blocked",
    ("rebuild",): "admin_blocked",
    ("repair",): "admin_blocked",
    ("unseal",): "admin_blocked",
    ("backup",): "admin_blocked",
    # Read-only views, ordinary talk/move/bookkeeping, or short free inspection
    ("scene",): "free_short_undoable",
    ("look",): "free_short_undoable",
    ("people",): "free_short_undoable",
    ("status",): "free_short_undoable",
    ("recap",): "free_short_undoable",
    ("next",): "free_short_undoable",
    ("what",): "free_short_undoable",
    ("help",): "free_short_undoable",
    ("history",): "free_short_undoable",
    ("why",): "free_short_undoable",
    ("ledger",): "free_short_undoable",
    ("commitments",): "free_short_undoable",
    ("skills",): "free_short_undoable",
    ("masters",): "free_short_undoable",
    ("board",): "free_short_undoable",
    ("talk",): "free_short_undoable",
    ("record",): "free_short_undoable",
    ("move",): "free_short_undoable",
    ("confirm",): "free_short_undoable",
    ("decline",): "free_short_undoable",
    ("appointment", "list"): "free_short_undoable",
    ("apprentice", "list"): "free_short_undoable",
    ("contract", "show"): "free_short_undoable",
    ("course", "list"): "free_short_undoable",
    ("detail", "list"): "free_short_undoable",
    ("detail", "add"): "free_short_undoable",
    ("job", "list"): "free_short_undoable",
    ("passerby", "meet"): "free_short_undoable",
    ("passerby", "name"): "free_short_undoable",
    ("promise", "list"): "free_short_undoable",
    ("request", "list"): "free_short_undoable",
    ("request", "answer"): "free_short_undoable",
    ("salvage", "status"): "free_short_undoable",
    ("salvage", "market"): "free_short_undoable",
    ("salvage", "lots"): "free_short_undoable",
    ("salvage", "wrecks"): "free_short_undoable",
    ("salvage", "filing"): "free_short_undoable",
    ("salvage", "inspect"): "free_short_undoable",
    # Proposal-creating commands (queue only; `confirm` enforces consent)
    ("act",): "proposes",
    ("attempt",): "proposes",
    ("pay",): "proposes",
    ("tell",): "proposes",
    ("heir", "name"): "proposes",
    ("life", "choose"): "proposes",
    ("job", "take"): "proposes",
    ("contract", "offer"): "proposes",
    ("course", "enroll"): "proposes",
    ("apprentice", "ask"): "proposes",
    ("apprentice", "take"): "proposes",
    ("promise", "add"): "proposes",
    ("request", "do"): "proposes",
    ("salvage", "strip"): "proposes",
    ("salvage", "ticket"): "proposes",
    ("salvage", "launch"): "proposes",
    ("salvage", "work"): "proposes",
    ("salvage", "decide"): "proposes",
    ("salvage", "return"): "proposes",
    # Direct mutating / binding / time-committing commands (require consent gate in runner)
    ("wait",): "guarded_direct",
    ("advance",): "guarded_direct",
    ("appointment", "go"): "guarded_direct",
    ("contract", "sign"): "guarded_direct",
    ("contract", "cancel"): "guarded_direct",
    ("job", "work"): "guarded_direct",
    ("job", "quit"): "guarded_direct",
    ("course", "drill"): "guarded_direct",
    ("course", "exam"): "guarded_direct",
    ("apprentice", "train"): "guarded_direct",
    ("apprentice", "end"): "guarded_direct",
    ("promise", "keep"): "guarded_direct",
    ("promise", "break"): "guarded_direct",
    ("request", "refuse"): "guarded_direct",
    ("request", "fail"): "guarded_direct",
    ("show",): "guarded_direct",
}


def all_cli_command_keys() -> set[tuple[str, ...]]:
    """Return every executable `(cmd,)` or `(cmd, sub)` key from `_build_parser()`."""
    keys: set[tuple[str, ...]] = set()
    for top, nested in all_cli_subcommands().items():
        if nested:
            for sub in nested:
                keys.add((top, sub))
        else:
            keys.add((top,))
    return keys


_DEFAULT_SUBCOMMAND_FOR_GROUP: dict[str, str] = {
    "appointment": "list",
    "salvage": "status",
    "passerby": "meet",
}


@lru_cache(maxsize=1)
def _cached_parser_and_dests() -> tuple[argparse.ArgumentParser, dict[str, str]]:
    """Build the CLI parser once and map each subparser group to its parsed dest attribute."""
    parser = _build_parser()
    dests: dict[str, str] = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, subp in action.choices.items():
                for sub_act in subp._actions:
                    if isinstance(sub_act, argparse._SubParsersAction):
                        dests[str(name)] = str(sub_act.dest)
    return parser, dests


def parse_cli_command(argv: list[str]) -> tuple[tuple[str, ...] | None, argparse.Namespace | None]:
    """Parse `argv` using `_build_parser()` and return `(canonical_command_key, parsed_namespace)`.

    Returns `(None, None)` if `argv` fails to parse (missing required args, unknown flags, or
    illegal flag placement) so callers always fail closed.
    """
    cleaned, _save_path, _json_mode, _storyteller = _extract_global_flags(list(argv))
    if not cleaned:
        return None, None
    if len(cleaned) == 1 and cleaned[0].strip().lower() in ("what can i do", "what can i do?"):
        cleaned = ["what", "can", "i", "do"]
    parser, dests = _cached_parser_and_dests()
    try:
        args = parser.parse_args(cleaned)
    except (_CLIUsageError, SystemExit):
        return None, None
    top = str(getattr(args, "command", None) or "")
    if not top:
        return None, None
    if top == "board":
        parts = list(getattr(args, "place", None) or [])
        if parts and str(parts[0]).lower() == "claim":
            return ("board", "claim"), args
        return ("board",), args
    dest = dests.get(top)
    if dest:
        sub = str(getattr(args, dest, None) or _DEFAULT_SUBCOMMAND_FOR_GROUP.get(top) or "")
        if sub:
            return (top, sub), args
        return None, None
    return (top,), args


def command_consent_mark(argv: list[str]) -> str:
    """Return the engine's consent mark from the parsed CLI command, never raw argument positions.

    Unknown, unparseable, or flag-smuggled commands fail closed as `guarded_direct`.
    """
    if not argv:
        return "free_short_undoable"
    key, _args = parse_cli_command(argv)
    if key is None:
        return "guarded_direct"
    if key == ("board", "claim"):
        # `board` takes free text, so argparse has no `claim` subcommand to mark. Taking an item is not reading.
        return "guarded_direct"
    if key in CLI_COMMAND_CONSENT_MARKS:
        return CLI_COMMAND_CONSENT_MARKS[key]
    return "guarded_direct"


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    cleaned, save_path, json_mode, storyteller = _extract_global_flags(raw_argv)

    if any(tok in ("-h", "--help") for tok in cleaned):
        with Engine(":memory:") as eng:
            return _emit(True, eng.help_info(), json_mode=json_mode, cmd="help", exit_code=0)

    if len(cleaned) == 1 and cleaned[0].strip().lower() in ("what can i do", "what can i do?"):
        cleaned = ["what", "can", "i", "do"]

    parser = _build_parser()
    try:
        args = parser.parse_args(cleaned)
    except _CLIUsageError as exc:
        return _emit(False, _friendly_cli_error(cleaned, str(exc)), json_mode=json_mode, exit_code=1)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        return _emit(False, _friendly_cli_error(cleaned, ""), json_mode=json_mode, exit_code=1)

    cmd = args.command
    if not cmd:
        return _emit(False, "No command specified (try `help`)", json_mode=json_mode, exit_code=1)

    if cmd == "help":
        with Engine(":memory:") as eng:
            return _emit(True, eng.help_info(), json_mode=json_mode, cmd="help", exit_code=0)

    if not save_path:
        return _emit(False, "Missing --save <file>", json_mode=json_mode, exit_code=1)

    try:
        with Engine(save_path) as eng:
            if cmd != "new" and storyteller:
                require_unsealed_for_storyteller(eng.conn, storyteller=True)
            if cmd == "new":
                chosen_player = args.player
                if chosen_player is None and not json_mode and sys.stdin.isatty() and sys.stdout.isatty():
                    try:
                        entered = input("Your name (leave blank for default): ").strip()
                        if entered:
                            chosen_player = entered
                    except EOFError:
                        chosen_player = None
                data = eng.new_campaign(
                    seed=args.seed,
                    content_dir=args.content,
                    clock_mode=args.clock,
                    player_name=chosen_player,
                    recast=args.recast,
                    sealed=args.sealed,
                    force=args.force,
                )
            elif cmd == "load":
                data = eng.load()
            elif cmd == "recap":
                data = eng.recap()
            elif cmd == "status":
                data = eng.status(include_suggestions=False)
            elif cmd in ("next", "what"):
                data = eng.status(include_suggestions=True)
            elif cmd == "scene":
                data = eng.scene()
            elif cmd == "look":
                data = eng.look(target=args.target, storyteller=storyteller)
            elif cmd == "people":
                data = eng.people(show_all=args.all, storyteller=storyteller)
            elif cmd == "move":
                data = eng.move(" ".join(args.place))
            elif cmd == "commitments":
                data = eng.commitments(for_move=args.for_move, for_wait=args.for_wait)
            elif cmd in ("wait", "advance"):
                if getattr(args, "until_time", None):
                    dur_str = f"until {args.until_time.strip()}"
                else:
                    dur_str = " ".join(args.duration) if isinstance(args.duration, list) else str(args.duration or "")
                if not dur_str.strip():
                    raise RefusalError("wait requires a duration (e.g. '30m') or --until HH:MM")
                data = eng.wait(dur_str, through=args.through)
            elif cmd == "talk":
                effective_topic = args.topic or args.subject
                data = eng.talk(
                    " ".join(args.person),
                    topic=effective_topic,
                    act=args.act,
                    subject=args.subject,
                    storyteller=storyteller,
                )
            elif cmd == "tell":
                data = eng.propose_tell(" ".join(args.person), fact_id=args.fact, reveal_source=args.reveal_source)
            elif cmd == "show":
                data = eng.show_fact(" ".join(args.fact), to_person=args.to_person)
            elif cmd == "appointment":
                if args.appt_cmd in (None, "list"):
                    data = eng.appointment_list()
                elif args.appt_cmd == "go":
                    data = eng.appointment_go(args.appointment_id)
                else:
                    return _emit(False, "Usage: appointment list | appointment go [ID]", json_mode=json_mode, exit_code=1)
            elif cmd == "board":
                parts = list(args.place or [])
                if len(parts) >= 2 and parts[0].lower() == "claim":
                    data = eng.claim_board_item(" ".join(parts[1:]).strip())
                else:
                    pq = " ".join(parts).strip() or None
                    data = eng.board(pq, category=args.category)
            elif cmd == "passerby":
                if args.pb_cmd in (None, "meet", "name"):
                    data = eng.passerby_meet(
                        role=getattr(args, "role", "") or "",
                        detail=getattr(args, "detail", "") or "",
                    )
                else:
                    return _emit(False, "Usage: passerby meet [--role ROLE] [--detail TEXT]", json_mode=json_mode, exit_code=1)
            elif cmd == "record":
                data = eng.record(
                    with_person=args.with_person,
                    text=args.text,
                    player_said=args.player_said,
                    npc_said=args.npc_said,
                    act=args.act,
                    subject=args.subject,
                )
            elif cmd == "detail":
                if args.detail_cmd == "add":
                    data = eng.add_person_detail(" ".join(args.person), subject=args.subject, text=args.text)
                elif args.detail_cmd == "list":
                    pq = " ".join(args.person).strip() or None
                    data = eng.list_person_details(pq)
                else:
                    return _emit(False, "Usage: detail add PERSON --subject SUBJECT --text TEXT | detail list [PERSON]", json_mode=json_mode, exit_code=1)
            elif cmd == "request":
                if args.request_cmd == "list":
                    data = eng.list_requests()
                elif args.request_cmd == "do":
                    data = eng.propose_request_do(args.request_id)
                elif args.request_cmd == "refuse":
                    data = eng.resolve_request_direct(args.request_id, status="refused")
                elif args.request_cmd == "fail":
                    data = eng.resolve_request_direct(args.request_id, status="failed")
                elif args.request_cmd == "answer":
                    data = eng.answer_person_question(
                        " ".join(args.person), text=args.text, request_id=args.request_id
                    )
                else:
                    return _emit(False, "Usage: request list|do|refuse|fail|answer ...", json_mode=json_mode, exit_code=1)
            elif cmd == "life":
                if args.life_cmd == "choose":
                    data = eng.propose_life_choice(args.turn_id, args.choice_id)
                else:
                    return _emit(False, "Usage: life choose TURN_ID CHOICE_ID", json_mode=json_mode, exit_code=1)
            elif cmd == "pay":
                data = eng.propose_pay(
                    args.person,
                    args.amount,
                    reason=args.reason,
                    product=args.product,
                    nights=args.nights,
                )
            elif cmd == "contract":
                if args.contract_cmd == "offer":
                    data = eng.propose_contract_offer(
                        args.contract_id,
                        counterparty=args.counterparty,
                        title=args.title,
                        amount=args.amount,
                        interest_pct=args.interest,
                        payee=args.payee,
                        due=args.due,
                        terms=args.terms,
                    )
                elif args.contract_cmd == "sign":
                    data = eng.contract_sign(args.contract_id, by=args.by)
                elif args.contract_cmd == "show":
                    data = eng.contract_show(args.contract_id, storyteller=storyteller)
                elif args.contract_cmd == "cancel":
                    data = eng.contract_cancel(args.contract_id)
                else:
                    return _emit(False, "Usage: contract offer|sign|show|cancel", json_mode=json_mode, exit_code=1)
            elif cmd == "job":
                if args.job_cmd == "list":
                    data = eng.job_list(storyteller=storyteller)
                elif args.job_cmd == "take":
                    data = eng.propose_job_take(args.job_id)
                elif args.job_cmd == "quit":
                    data = eng.job_quit(args.job_id)
                elif args.job_cmd == "work":
                    data = eng.job_work(args.job_id)
                else:
                    return _emit(False, "Usage: job list|take|quit|work", json_mode=json_mode, exit_code=1)
            elif cmd == "course":
                if args.course_cmd == "list":
                    data = eng.course_list()
                elif args.course_cmd == "enroll":
                    data = eng.propose_course_enroll(args.course_id)
                elif args.course_cmd == "drill":
                    data = eng.course_drill(args.course_id)
                elif args.course_cmd == "exam":
                    data = eng.course_exam(args.course_id)
                else:
                    return _emit(False, "Usage: course list|enroll|drill|exam", json_mode=json_mode, exit_code=1)
            elif cmd == "salvage":
                sc = args.salvage_cmd or "status"
                if sc in ("status", "market", "lots", "wrecks"):
                    data = eng.salvage_status()
                elif sc == "strip":
                    data = eng.propose_salvage_strip(args.lot_id, mode=args.mode)
                elif sc == "filing":
                    data = eng.salvage_inspect_filing(args.wreck_id)
                elif sc == "ticket":
                    data = eng.propose_salvage_ticket(args.wreck_id)
                elif sc == "launch":
                    data = eng.propose_salvage_launch(args.wreck_id)
                elif sc == "inspect":
                    data = eng.salvage_inspect_compartment(args.compartment_id)
                elif sc == "work":
                    data = eng.propose_salvage_work(args.compartment_id, mode=args.mode)
                elif sc == "decide":
                    data = eng.propose_salvage_decide(args.find_id, args.choice_id)
                elif sc == "return":
                    data = eng.propose_salvage_return()
                else:
                    return _emit(
                        False,
                        "Usage: salvage status|market|lots|wrecks|strip|filing|ticket|launch|inspect|work|decide|return",
                        json_mode=json_mode,
                        exit_code=1,
                    )
            elif cmd == "skills":
                data = eng.skills_view(storyteller=storyteller)
            elif cmd == "masters":
                data = eng.masters_list(skill_id=args.skill, storyteller=storyteller)
            elif cmd == "apprentice":
                if args.apprentice_cmd == "list":
                    data = eng.skills_view(storyteller=storyteller)
                elif args.apprentice_cmd == "ask":
                    data = eng.propose_apprentice_ask(" ".join(args.person), args.skill, fee=args.fee)
                elif args.apprentice_cmd == "take":
                    data = eng.propose_apprentice_take(" ".join(args.person), args.skill)
                elif args.apprentice_cmd == "train":
                    data = eng.apprentice_train(args.apprenticeship_id)
                elif args.apprentice_cmd == "end":
                    data = eng.apprentice_end(args.apprenticeship_id)
                else:
                    return _emit(False, "Usage: apprentice list|ask|take|train|end", json_mode=json_mode, exit_code=1)
            elif cmd == "promise":
                if args.promise_cmd == "add":
                    data = eng.propose_promise_add(to_person=args.to, text=args.text, due=args.due)
                elif args.promise_cmd == "keep":
                    data = eng.resolve_promise(args.promise_id, status="kept", note=args.note)
                elif args.promise_cmd == "break":
                    data = eng.resolve_promise(args.promise_id, status="broken", note=args.note)
                elif args.promise_cmd == "list":
                    data = eng.promise_list(open_only=args.open, storyteller=storyteller)
                else:
                    return _emit(False, "Usage: promise add|keep|break|list", json_mode=json_mode, exit_code=1)
            elif cmd == "heir":
                if args.heir_cmd == "name":
                    data = eng.propose_heir_name(" ".join(args.person))
                else:
                    return _emit(False, "Usage: heir name PERSON", json_mode=json_mode, exit_code=1)
            elif cmd == "act":
                if args.action:
                    data = eng.propose_act(" ".join(args.action))
                else:
                    data = eng.act_list(storyteller=storyteller)
            elif cmd == "attempt":
                from methuselah.improvise import PLAIN_ATTEMPT_GUIDE

                if args.effects is not None:
                    raise RefusalError(
                        f"attempt no longer takes raw --effects. {PLAIN_ATTEMPT_GUIDE}"
                    )
                if args.acts is None:
                    raise RefusalError(
                        f"attempt requires --acts with a JSON list of ordinary acts. {PLAIN_ATTEMPT_GUIDE}"
                    )
                try:
                    acts = json.loads(args.acts)
                except json.JSONDecodeError as exc:
                    raise RefusalError(f"Invalid --acts JSON: {exc}. {PLAIN_ATTEMPT_GUIDE}") from exc
                data = eng.propose_attempt(text=args.text, acts=acts)
            elif cmd == "confirm":
                data = eng.confirm(args.proposal_id, by_player=args.by_player)
            elif cmd == "decline":
                data = eng.decline(args.proposal_id, by_player=args.by_player)
            elif cmd == "brief":
                data = eng.brief(storyteller=storyteller)
            elif cmd == "history":
                data = eng.history(about=args.about, search=args.search, storyteller=storyteller, limit=args.limit)
            elif cmd == "why":
                data = eng.why(args.fact_id, storyteller=storyteller)
            elif cmd == "ledger":
                data = eng.ledger(storyteller=storyteller)
            elif cmd == "check":
                data = eng.check(storyteller=storyteller)
            elif cmd == "rebuild":
                data = eng.rebuild()
            elif cmd == "repair":
                data = eng.repair()
            elif cmd == "unseal":
                data = eng.propose_unseal()
            elif cmd == "backup":
                dest = args.dest_flag or args.dest
                if not dest:
                    return _emit(False, "Usage: backup <destination>", json_mode=json_mode, exit_code=1)
                data = eng.backup(dest)
            else:
                return _emit(False, f"Unknown command: {cmd}", json_mode=json_mode, exit_code=1)

            # One door out (Part D, Finding 12): project every output once through visibility.py
            # (for storyteller=True this only expands stored `[[person:...]]` reference tokens).
            try:
                viewer_id = eng._player_id()
            except Exception:
                viewer_id = ""
            if viewer_id or storyteller:
                data = project_output_for_viewer(eng.conn, viewer_id, data, storyteller=storyteller)
            return _emit(True, data, json_mode=json_mode, cmd=cmd, exit_code=0, viewer_id=viewer_id)

    except RefusalError as exc:
        msg = str(exc)
        if not storyteller and save_path:
            try:
                with Engine(save_path) as err_eng:
                    vid = err_eng._player_id()
                    msg = sanitize_error_for_viewer(err_eng.conn, vid, msg, storyteller=False)
            except Exception:
                pass
        return _emit(False, msg, json_mode=json_mode, exit_code=2)
    except Exception as exc:
        msg = f"Internal error: {exc}"
        if save_path:
            try:
                with Engine(save_path) as err_eng:
                    if is_save_sealed(err_eng.conn):
                        msg = "Internal error on sealed save."
            except Exception:
                pass
        return _emit(False, msg, json_mode=json_mode, exit_code=1)

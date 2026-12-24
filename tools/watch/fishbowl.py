"""Plain-text fishbowl commands over the Station boundary (docs/living-station.md)."""

from __future__ import annotations

import json
import re
import resource
import shlex
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

DEFAULT_START = "2260-08-14T06:50:00Z"

_DURATION_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*(m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days|w|wk|wks|week|weeks|mo|mon|month|months)\s*$",
    re.I,
)

_UNIT_MINUTES = {
    "m": 1, "min": 1, "mins": 1, "minute": 1, "minutes": 1,
    "h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60,
    "d": 1440, "day": 1440, "days": 1440,
    "w": 10080, "wk": 10080, "wks": 10080, "week": 10080, "weeks": 10080,
    "mo": 43200, "mon": 43200, "month": 43200, "months": 43200,
}

# Event grouping templates for compact one-screen summaries.
_EVENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("completed training in", re.compile(r"^(.+?)\s+completed training in\s+(.+?)\.?$")),
    ("moved up to", re.compile(r"^(.+?)\s+moved up to\s+(.+?)\.?$")),
    ("moved down to", re.compile(r"^(.+?)\s+moved down to\s+(.+?)\.?$")),
    ("moved to", re.compile(r"^(.+?)\s+moved to\s+(.+?)\.?$")),
    ("signed aboard", re.compile(r"^(.+?)\s+signed aboard\s+(.+?)(?:\s+for\s+.+?)?\.?$")),
    ("defaulted on loan", re.compile(r"^(.+?)\s+defaulted on loan #\d+\s+\((\d+)\s+scrip unpaid\)\.?$")),
    ("took a shift with", re.compile(r"^(.+?)\s+took a shift with\s+(.+?)\s+at\s+\d+\s+scrip\.?$")),
    ("took open shift at", re.compile(r"^(.+?)\s+took open shift at\s+(.+?)\.?$")),
    ("docked at", re.compile(r"^(.+?)\s+docked at\s+(.+?)\.?$")),
    ("undocked from", re.compile(r"^(.+?)\s+undocked from\s+(.+?)\.?$")),
    ("departed", re.compile(r"^(.+?)\s+departed\s+(.+?)(?:\s+on\s+.+?)?\.?$")),
)

HELP_TEXT = """Commands:
  run <dur>              Advance (e.g. run 1d, run 30d, run 6h) and summarize changes
  person <name|id>       Show one resident's day, work, money, ties, and recent choices
  follow <name|id> <dur> Trace that life on a scratch copy without moving the live world
  place [filter]         Short table of places (or details when one matches)
  employer [filter]      Short table of employers (or details when one matches)
  ships [filter]         Short table of ships and their current state
  goods [filter]         Short table of goods stock, cover, price, flow
  odd                    Report things that look wrong, stuck, or lifeless
  cost                   CPU time, events, and memory per simulated day and resident
  help                   Show this list
  quit                   Leave the fishbowl"""


def parse_duration(raw: str) -> int:
    """Parse a duration like '1d', '30d', '6h', '90m', '2w', '1mo' into whole minutes."""
    m = _DURATION_RE.match(raw)
    if not m:
        raise ValueError(f"invalid duration {raw!r}; use e.g. 30m, 6h, 1d, 30d, 2w, 1mo")
    amount = float(m.group(1))
    unit = m.group(2).lower()
    minutes = int(round(amount * _UNIT_MINUTES[unit]))
    if minutes <= 0:
        raise ValueError("duration must be positive")
    return minutes


def _short_time(iso: str | None) -> str:
    if not iso:
        return "—"
    m = re.match(r"^(\d{4})-(\d{2}-\d{2})T(\d{2}:\d{2})", iso)
    return f"{m.group(1)}-{m.group(2)} {m.group(3)}" if m else iso


def _short_md_hm(iso: str | None) -> str:
    if not iso:
        return "—"
    m = re.match(r"^\d{4}-(\d{2}-\d{2})T(\d{2}:\d{2})", iso)
    return f"{m.group(1)} {m.group(2)}" if m else iso


def _hour_of_iso(iso: str | None) -> int | None:
    if not iso:
        return None
    m = re.match(r"^\d{4}-\d{2}-\d{2}T(\d{2}):", iso)
    return int(m.group(1)) if m else None


def _fmt_int(val: Any) -> str:
    if val is None:
        return "—"
    try:
        return f"{int(round(float(val))):,}"
    except (TypeError, ValueError):
        return str(val)


def _fmt_signed(val: int) -> str:
    return f"+{val:,}" if val > 0 else f"{val:,}"


def _fmt_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def _fmt_duration(minutes: int) -> str:
    if minutes % 1440 == 0:
        return f"{minutes // 1440}d"
    if minutes % 60 == 0:
        return f"{minutes // 60}h"
    return f"{minutes}m"


def _rss_bytes() -> int:
    try:
        with open("/proc/self/statm", encoding="utf-8") as fh:
            pages = int(fh.read().split()[1])
        return pages * 4096
    except (OSError, ValueError, IndexError):
        kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(kb) * 1024


def _table(headers: list[str], rows: list[list[str]], align_right: set[int] | None = None) -> str:
    if not rows:
        return "(none)"
    right = align_right or set()
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            if len(cell) > widths[i]:
                widths[i] = len(cell)

    def fmt_row(cells: list[str]) -> str:
        parts = [cell.rjust(widths[i]) if i in right else cell.ljust(widths[i]) for i, cell in enumerate(cells)]
        return "  ".join(parts).rstrip()

    out = [fmt_row(headers), "  ".join("-" * w for w in widths)]
    out.extend(fmt_row(r) for r in rows)
    return "\n".join(out)


def _normalize_pct(val: Any) -> float | None:
    """Normalize a health score that may be 0..1 (fraction) or 0..100 (percent) into 0..100."""
    if not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f * 100.0 if 0.0 <= f <= 1.0 else f


def _person_money(p: dict[str, Any]) -> int | None:
    """Cash on hand (real Station uses 'money'; older stand-ins may use 'savings')."""
    if isinstance(p.get("money"), (int, float)):
        return int(p["money"])
    if isinstance(p.get("savings"), (int, float)):
        return int(p["savings"])
    return None


def _person_deposit(p: dict[str, Any]) -> int:
    val = p.get("deposit")
    return int(val) if isinstance(val, (int, float)) else 0


def _person_loan_total(p: dict[str, Any]) -> int:
    loans = p.get("loans")
    if isinstance(loans, list):
        return sum(int(item.get("remaining", 0)) for item in loans if isinstance(item, dict))
    if isinstance(p.get("loan"), (int, float)):
        return int(p["loan"])
    return 0


def _choices_of(person: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize recent choices / reasons from real or stand-in Station."""
    raw = person.get("recent_choices") or person.get("reasons") or []
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, str):
            out.append({"label": "", "choice": item, "reason": ""})
        elif isinstance(item, dict):
            day = item.get("day")
            tm = item.get("time")
            label = f"day {day}" if day is not None else (_short_md_hm(str(tm)) if tm else "")
            choice = item.get("choice") or item.get("action") or ""
            reason = item.get("reason") or item.get("why") or ""
            out.append({"label": label, "choice": str(choice), "reason": str(reason)})
    return out


def _person_summary_tuple(p: dict[str, Any]) -> tuple[Any, ...]:
    return (p.get("place"), p.get("doing"), p.get("employer"))


def _clone_station(station: Any) -> Any:
    """Create a scratch copy using only the Station save/load boundary."""
    with tempfile.TemporaryDirectory(prefix="methuselah-scratch-") as tmp_dir:
        path = Path(tmp_dir) / "station.json"
        station.save(path)
        return type(station).load(path)


def _group_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group similar events into concise summary buckets, keeping notable singles readable."""
    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    singles: list[dict[str, Any]] = []

    for ev in events:
        text = str(ev.get("text", "")).strip()
        kind = str(ev.get("kind", "event"))
        matched = False
        for verb, pat in _EVENT_PATTERNS:
            m = pat.match(text)
            if not m:
                continue
            actor, target = m.group(1), m.group(2)
            if verb == "defaulted on loan":
                key = (kind, verb)
                b = buckets.setdefault(key, {"kind": kind, "verb": verb, "target": "", "actors": [], "count": 0, "amount": 0})
                b["actors"].append(actor)
                b["count"] += 1
                b["amount"] += int(target)
            else:
                key = (kind, f"{verb}:{target}")
                b = buckets.setdefault(key, {"kind": kind, "verb": verb, "target": target, "actors": [], "count": 0, "amount": 0})
                b["actors"].append(actor)
                b["count"] += 1
            matched = True
            break
        if not matched:
            singles.append(ev)

    groups: list[dict[str, Any]] = []
    # Put high-signal categories before routine bulk events (like training).
    priority = {"default": 0, "loan": 1, "employer": 2, "shortage": 2, "air": 2, "ship": 3, "housing": 4, "job": 4, "skill": 6}
    for b in buckets.values():
        count = b["count"]
        verb = b["verb"]
        target = b["target"]
        actors = b["actors"]
        if count == 1 and verb != "defaulted on loan":
            # Keep single events as clean plain sentences.
            text = f"{actors[0]} {verb} {target}."
            groups.append({"kind": b["kind"], "count": 1, "text": text, "priority": priority.get(b["kind"], 5)})
        elif verb == "defaulted on loan":
            sample = ", ".join(actors[:3]) + (f", +{count - 3} more" if count > 3 else "")
            text = f"{count} loan default{'s' if count != 1 else ''} ({b['amount']:,} scrip unpaid: {sample})."
            groups.append({"kind": b["kind"], "count": count, "text": text, "priority": 0})
        else:
            sample = ", ".join(actors[:2]) + (f", +{count - 2} more" if count > 2 else "")
            text = f"{count} {verb} {target} ({sample})."
            groups.append({"kind": b["kind"], "count": count, "text": text, "priority": priority.get(b["kind"], 5)})

    for ev in singles:
        k = str(ev.get("kind", "event"))
        groups.append({"kind": k, "count": 1, "text": str(ev.get("text", "")), "priority": priority.get(k, 3)})

    groups.sort(key=lambda g: (g["priority"], -g["count"], g["text"]))
    return groups


@dataclass
class _HistoryPoint:
    sim_minutes: int
    time: str
    hour: int | None
    totals: dict[str, Any]
    prices: dict[str, int]
    ship_states: dict[str, str]
    events_count: int
    person_states: dict[str, tuple[Any, ...]]


class Fishbowl:
    """Read-only inspector + explicit run command over a Station instance."""

    def __init__(self, station: Any, source: str = "fake") -> None:
        self.station = station
        self.source = source
        self._last_event_seq = 0
        self._history: list[_HistoryPoint] = []
        snap = self.station.snapshot()
        self._record_point(snap)
        initial_events = self.station.events_since(0, limit=200)
        if initial_events:
            self._last_event_seq = max(int(e.get("seq", 0)) for e in initial_events)

    def _record_point(self, snap: dict[str, Any]) -> None:
        cost = snap.get("cost") or {}
        sim_m = int(cost.get("sim_minutes", 0))
        if self._history and self._history[-1].sim_minutes == sim_m:
            return
        pt = _HistoryPoint(
            sim_minutes=sim_m,
            time=str(snap.get("time", "")),
            hour=_hour_of_iso(snap.get("time")),
            totals=dict(snap.get("totals") or {}),
            prices={g["id"]: int(g.get("price", 0)) for g in (snap.get("goods") or [])},
            ship_states={s["id"]: str(s.get("state", "")) for s in (snap.get("ships") or [])},
            events_count=int(cost.get("events", 0)),
            person_states={p["id"]: _person_summary_tuple(p) for p in (snap.get("people") or [])},
        )
        self._history.append(pt)
        if len(self._history) > 120:
            self._history = [self._history[0], *self._history[-119:]]

    def _resolve_person(self, query: str, snap: dict[str, Any] | None = None) -> tuple[str | None, str | None]:
        q = query.strip()
        if not q:
            return None, "missing person name or id"
        direct = self.station.person(q)
        if direct is not None:
            return str(direct["id"]), None
        snap = snap or self.station.snapshot()
        people = snap.get("people") or []
        ql = q.lower()
        exact = [p for p in people if str(p.get("name", "")).lower() == ql or str(p.get("id", "")).lower() == ql]
        if len(exact) == 1:
            return str(exact[0]["id"]), None
        if len(exact) > 1:
            sample = ", ".join(f"{p['name']} ({p['id']})" for p in exact[:5])
            return None, f"ambiguous name {q!r}: {sample}"
        partial = [p for p in people if ql in str(p.get("name", "")).lower() or ql in str(p.get("id", "")).lower()]
        if len(partial) == 1:
            return str(partial[0]["id"]), None
        if not partial:
            return None, f"no resident matches {q!r}"
        sample = ", ".join(f"{p['name']} ({p['id']})" for p in partial[:6])
        more = f" (+{len(partial) - 6} more)" if len(partial) > 6 else ""
        return None, f"ambiguous {q!r}: {sample}{more}"

    def _shortages(self, snap: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for g in snap.get("goods") or []:
            stock = int(g.get("stock", 0))
            used = max(0, int(g.get("used_per_day", 0)))
            cover = (stock / used) if used > 0 else 999.0
            if stock == 0 or (used > 0 and cover < 2.0):
                out.append({
                    "id": g["id"],
                    "name": g["name"],
                    "stock": stock,
                    "unit": g.get("unit", ""),
                    "days_cover": round(cover, 1) if used > 0 else None,
                })
        air = _normalize_pct((snap.get("totals") or {}).get("air_health"))
        if air is not None and air < 85.0:
            out.append({
                "id": "air",
                "name": "Air health",
                "stock": round(air, 1),
                "unit": "%",
                "days_cover": None,
            })
        return out

    def cmd_run(self, duration: str) -> dict[str, Any]:
        minutes = parse_duration(duration)
        before = self.station.snapshot()
        before_seq = self._last_event_seq
        self.station.advance(minutes)
        after = self.station.snapshot()
        self._record_point(after)

        events: list[dict[str, Any]] = []
        cursor = before_seq
        # Drain events beyond 200 so counts/groups stay accurate for busy months.
        for _ in range(10):
            batch = self.station.events_since(cursor, limit=200)
            if not batch:
                break
            events.extend(batch)
            cursor = max(int(e.get("seq", cursor)) for e in batch)
            if len(batch) < 200:
                break
        if cursor > self._last_event_seq:
            self._last_event_seq = cursor

        b_tot = before.get("totals") or {}
        a_tot = after.get("totals") or {}
        b_goods = {g["id"]: g for g in (before.get("goods") or [])}
        a_goods = {g["id"]: g for g in (after.get("goods") or [])}
        b_emps = {e["id"]: e for e in (before.get("employers") or [])}
        a_emps = {e["id"]: e for e in (after.get("employers") or [])}

        price_changes = []
        for gid, ag in a_goods.items():
            bg = b_goods.get(gid)
            if not bg:
                continue
            bp, ap = int(bg.get("price", 0)), int(ag.get("price", 0))
            bs, as_ = int(bg.get("stock", 0)), int(ag.get("stock", 0))
            if bp != ap or as_ != bs:
                price_changes.append({
                    "id": gid,
                    "name": ag.get("name", gid),
                    "price_before": bp,
                    "price_after": ap,
                    "stock_before": bs,
                    "stock_after": as_,
                    "unit": ag.get("unit", ""),
                })
        # Rank largest relative price movement first.
        price_changes.sort(
            key=lambda g: (
                -abs(g["price_after"] - g["price_before"]) / max(1, g["price_before"]),
                -abs(g["stock_after"] - g["stock_before"]),
            )
        )

        emp_changes = []
        for eid, ae in a_emps.items():
            be = b_emps.get(eid)
            if not be:
                continue
            dw = int(ae.get("wage", 0)) - int(be.get("wage", 0))
            ds = int(ae.get("staff", 0)) - int(be.get("staff", 0))
            dc = int(ae.get("cash", 0)) - int(be.get("cash", 0))
            status_chg = be.get("status") != ae.get("status")
            if dw != 0 or ds != 0 or status_chg or abs(dc) >= 20_000:
                emp_changes.append({
                    "id": eid,
                    "name": ae.get("name", eid),
                    "staff_delta": ds,
                    "cash_delta": dc,
                    "wage_before": int(be.get("wage", 0)),
                    "wage_after": int(ae.get("wage", 0)),
                    "openings": int(ae.get("openings", 0)),
                    "status_before": be.get("status"),
                    "status_after": ae.get("status"),
                })
        # Lead with status distress, then staff/wage moves, then biggest cash moves.
        emp_changes.sort(
            key=lambda e: (
                0 if e["status_after"] in ("failed", "closed", "strained", "tight") and e["status_before"] != e["status_after"] else 1,
                -abs(e["staff_delta"]),
                -abs(e["wage_after"] - e["wage_before"]),
                -abs(e["cash_delta"]),
            )
        )

        d_on = int(a_tot.get("money_on_station", 0)) - int(b_tot.get("money_on_station", 0))
        d_in = int(a_tot.get("money_in", 0)) - int(b_tot.get("money_in", 0))
        d_out = int(a_tot.get("money_out", 0)) - int(b_tot.get("money_out", 0))
        imbalance = d_on - (d_in - d_out)

        event_groups = _group_events(events)
        shortages = self._shortages(after)

        # Build concise "biggest changes" headline list.
        highlights: list[str] = []
        if imbalance != 0:
            highlights.append(f"BOOKS OFF by {_fmt_signed(imbalance)} scrip")
        for sh in shortages:
            detail = f"{sh['days_cover']}d cover" if sh["days_cover"] is not None else f"{sh['stock']}{sh['unit']}"
            highlights.append(f"shortage: {sh['name']} ({detail})")
        for ec in emp_changes:
            if ec["status_before"] != ec["status_after"] and ec["status_after"] in ("strained", "tight", "failed", "closed"):
                highlights.append(f"{ec['name']} -> {ec['status_after']}")
        for pc in price_changes:
            dp = pc["price_after"] - pc["price_before"]
            if dp != 0 and abs(dp) / max(1, pc["price_before"]) >= 0.15:
                highlights.append(f"{pc['name']} price {pc['price_before']} -> {pc['price_after']} ({_fmt_signed(dp)})")
        if int(a_tot.get("defaults", 0)) > int(b_tot.get("defaults", 0)):
            highlights.append(f"{int(a_tot['defaults']) - int(b_tot['defaults'])} default(s)")

        return {
            "command": "run",
            "duration": _fmt_duration(minutes),
            "advanced_minutes": minutes,
            "from_time": before.get("time"),
            "to_time": after.get("time"),
            "highlights": highlights,
            "events": events,
            "event_groups": event_groups,
            "jobs": {
                "employed_before": int(b_tot.get("employed", 0)),
                "employed_after": int(a_tot.get("employed", 0)),
                "seeking_before": int(b_tot.get("seeking", 0)),
                "seeking_after": int(a_tot.get("seeking", 0)),
                "openings_before": sum(int(e.get("openings", 0)) for e in b_emps.values()),
                "openings_after": sum(int(e.get("openings", 0)) for e in a_emps.values()),
                "employer_changes": emp_changes,
            },
            "prices": price_changes,
            "shortages": shortages,
            "money": {
                "on_station_before": int(b_tot.get("money_on_station", 0)),
                "on_station_after": int(a_tot.get("money_on_station", 0)),
                "delta_on_station": d_on,
                "delta_in": d_in,
                "delta_out": d_out,
                "books_balanced": imbalance == 0,
                "imbalance": imbalance,
                "median_savings_before": int(b_tot.get("median_savings", 0)),
                "median_savings_after": int(a_tot.get("median_savings", 0)),
                "top_tenth_before": float(b_tot.get("top_tenth_share", 0.0)),
                "top_tenth_after": float(a_tot.get("top_tenth_share", 0.0)),
                "loans_delta": int(a_tot.get("loans", 0)) - int(b_tot.get("loans", 0)),
                "defaults_delta": int(a_tot.get("defaults", 0)) - int(b_tot.get("defaults", 0)),
            },
        }

    def format_run(self, data: dict[str, Any]) -> str:
        m = data["money"]
        j = data["jobs"]
        book = "balanced" if m["books_balanced"] else f"IMBALANCE {_fmt_signed(m['imbalance'])}"
        lines = [
            f"Ran {data['duration']}: {_short_time(data['from_time'])} -> {_short_time(data['to_time'])}  ({len(data['events'])} events, books {book})"
        ]

        # Lead with biggest changes.
        if data["highlights"]:
            lines.append("Biggest: " + " | ".join(data["highlights"][:5]))

        # Compact economy & jobs headline.
        de = j["employed_after"] - j["employed_before"]
        do = j["openings_after"] - j["openings_before"]
        lines.append(
            f"Jobs: {j['employed_before']:,}->{j['employed_after']:,} ({_fmt_signed(de)}), "
            f"seeking {j['seeking_after']:,}, open {j['openings_after']:,} ({_fmt_signed(do)})"
        )
        lines.append(
            f"Money: {_fmt_signed(m['delta_on_station'])} sc "
            f"(in +{_fmt_int(m['delta_in'])}, out -{_fmt_int(m['delta_out'])}), "
            f"median {m['median_savings_before']:,}->{m['median_savings_after']:,}, "
            f"top 10% {m['top_tenth_before'] * 100:.1f}%->{m['top_tenth_after'] * 100:.1f}%, "
            f"loans {_fmt_signed(m['loans_delta'])}, defaults {_fmt_signed(m['defaults_delta'])}"
        )

        # Compact single-line prices sorted by biggest movement.
        if data["prices"]:
            p_parts = []
            for g in data["prices"]:
                dp = g["price_after"] - g["price_before"]
                tag = f"{g['price_before']}->{g['price_after']}" if dp else f"{g['price_after']}="
                short_name = g["name"].split("&")[0].strip()
                p_parts.append(f"{short_name} {tag}")
            lines.append("Prices: " + ", ".join(p_parts))

        if data["shortages"]:
            s_parts = [
                f"{sh['name']} ({sh['days_cover']}d)" if sh["days_cover"] is not None else f"{sh['name']} {sh['stock']}{sh['unit']}"
                for sh in data["shortages"]
            ]
            lines.append("Shortages: " + ", ".join(s_parts))

        # Top employer moves (capped tightly to keep one screen).
        if j["employer_changes"]:
            shown = j["employer_changes"][:3]
            e_parts = []
            for ec in shown:
                bits = []
                if ec["status_before"] != ec["status_after"]:
                    bits.append(f"{ec['status_before']}->{ec['status_after']}")
                if ec["staff_delta"]:
                    bits.append(f"staff {_fmt_signed(ec['staff_delta'])}")
                if ec["wage_before"] != ec["wage_after"]:
                    bits.append(f"wage {ec['wage_before']}->{ec['wage_after']}")
                if not bits and ec["cash_delta"]:
                    bits.append(f"cash {_fmt_signed(ec['cash_delta'])}")
                e_parts.append(f"{ec['name']} ({', '.join(bits)})")
            more = f" +{len(j['employer_changes']) - 3} more" if len(j["employer_changes"]) > 3 else ""
            lines.append("Employers: " + "; ".join(e_parts) + more)

        # Grouped notable events (capped so a full month reads in one screen).
        groups = data["event_groups"]
        lines.append(f"Events ({len(data['events'])} total, {len(groups)} groups):")
        if not groups:
            lines.append("  (none)")
        else:
            for grp in groups[:13]:
                lines.append(f"  {grp['text']}")
            if len(groups) > 13:
                lines.append(f"  ... (+{len(groups) - 13} more groups)")
        return "\n".join(lines)

    def cmd_person(self, name: str) -> dict[str, Any]:
        snap = self.station.snapshot()
        pid, err = self._resolve_person(name, snap)
        if err or pid is None:
            raise LookupError(err or "person not found")
        detail = self.station.person(pid)
        if detail is None:
            raise LookupError(f"person {pid!r} disappeared")
        place_names = {p["id"]: p.get("name", p["id"]) for p in (snap.get("places") or [])}
        emp_names = {e["id"]: e.get("name", e["id"]) for e in (snap.get("employers") or [])}
        people_names = {p["id"]: p.get("name", p["id"]) for p in (snap.get("people") or [])}
        out = dict(detail)
        out["_place_name"] = place_names.get(detail.get("place"), detail.get("place"))
        out["_to_name"] = place_names.get(detail.get("to"), detail.get("to")) if detail.get("to") else None
        out["_home_name"] = detail.get("home_name") or place_names.get(detail.get("home"), detail.get("home"))
        out["_employer_name"] = detail.get("employer_name") or emp_names.get(detail.get("employer"), detail.get("employer"))
        out["_people_names"] = people_names
        return out

    def format_person(self, p: dict[str, Any]) -> str:
        age_str = f", age {p['age']}" if p.get("age") is not None else ""
        lines = [f"{p.get('name', p.get('id'))} ({p.get('id')}{age_str})"]
        doing = p.get("doing") or "—"
        now_place = p.get("_place_name") or p.get("place") or "—"
        if p.get("to"):
            dest = p.get("_to_name") or p.get("to")
            arr = _short_md_hm(p.get("arrives"))
            lines.append(f"  Now:     {doing}, {now_place} -> {dest} (arrives {arr})")
        else:
            lines.append(f"  Now:     {doing} at {now_place}")
        if p.get("home"):
            lines.append(f"  Home:    {p.get('_home_name') or p.get('home')}")
        emp = p.get("_employer_name") or p.get("employer") or "none (seeking)"
        job_title = p.get("job_title")
        wage = p.get("wage")
        job_str = f"{job_title} — {emp}" if job_title and job_title != emp else str(emp)
        if wage:
            job_str += f" ({wage}/d)"
        lines.append(f"  Work:    {job_str}")

        sched = p.get("schedule")
        if isinstance(sched, dict) and "shift_start_hour" in sched:
            s0 = int(sched["shift_start_hour"])
            s1 = (s0 + int(sched.get("shift_hours", 8))) % 24
            lp = sched.get("leisure_place") or "—"
            lines.append(f"  Day:     shift {s0:02d}:00-{s1:02d}:00, leisure {lp}")
        elif sched:
            lines.append(f"  Day:     {sched}")

        money_parts = []
        cash = _person_money(p)
        if cash is not None:
            money_parts.append(f"{cash:,} sc")
        dep = _person_deposit(p)
        if dep > 0:
            money_parts.append(f"deposit {dep:,} sc")
        if p.get("rent") is not None:
            money_parts.append(f"rent {_fmt_int(p['rent'])}/d")
        if p.get("rent_arrears"):
            money_parts.append(f"arrears {_fmt_int(p['rent_arrears'])} sc")
        if p.get("credit_score") is not None:
            money_parts.append(f"credit {p['credit_score']}")
        loans = p.get("loans")
        if isinstance(loans, list) and loans:
            rem = sum(int(x.get("remaining", 0)) for x in loans if isinstance(x, dict))
            money_parts.append(f"loans {len(loans)} ({rem:,} sc left)")
        elif p.get("loan"):
            money_parts.append(f"loan {_fmt_int(p['loan'])} sc")
        if p.get("bot_payments_left"):
            money_parts.append(f"bot payments left {p['bot_payments_left']}")
        if money_parts:
            lines.append(f"  Money:   {', '.join(money_parts)}")

        hlt = _normalize_pct(p.get("health"))
        if hlt is not None:
            sick_str = f" (sick days: {p['sick_days']})" if p.get("sick_days") else ""
            lines.append(f"  Health:  {round(hlt)}%{sick_str}")
        if p.get("ambition"):
            lines.append(f"  Goal:    {p['ambition']}")
        skills = p.get("skills")
        if isinstance(skills, dict) and skills:
            ordered = sorted(skills.items(), key=lambda kv: (-kv[1], kv[0]))
            lines.append(f"  Skills:  {', '.join(f'{k} {v}' for k, v in ordered)}")

        ties = p.get("ties") or []
        people_names = p.get("_people_names") or {}
        if ties:
            t_parts = []
            for t in ties:
                if isinstance(t, dict):
                    tid = t.get("to") or t.get("id") or ""
                    tname = t.get("name") or people_names.get(tid) or tid or "unknown"
                    tkind = t.get("kind") or t.get("relation") or ""
                    trust = t.get("trust")
                    meta = []
                    if tkind:
                        meta.append(str(tkind))
                    if isinstance(trust, (int, float)):
                        meta.append(f"trust {_fmt_signed(int(trust))}")
                    t_parts.append(f"{tname} ({', '.join(meta)})" if meta else tname)
                else:
                    t_parts.append(people_names.get(str(t), str(t)))
            lines.append(f"  Ties:    {', '.join(t_parts)}")
        else:
            lines.append("  Ties:    (none)")

        choices = _choices_of(p)
        lines.append("  Recent choices:")
        if not choices:
            lines.append("    (none recorded)")
        else:
            for ch in choices:
                prefix = f"[{ch['label']}] " if ch["label"] else ""
                if ch["choice"] and ch["reason"]:
                    body = f"{ch['choice']} — {ch['reason']}"
                else:
                    body = ch["reason"] or ch["choice"]
                lines.append(f"    {prefix}{body}")
        return "\n".join(lines)

    def cmd_follow(self, name: str, duration: str) -> dict[str, Any]:
        """Trace one life across <duration> on a scratch copy without moving self.station."""
        minutes = parse_duration(duration)
        snap0 = self.station.snapshot()
        pid, err = self._resolve_person(name, snap0)
        if err or pid is None:
            raise LookupError(err or "person not found")
        place_names = {p["id"]: p.get("name", p["id"]) for p in (snap0.get("places") or [])}
        emp_names = {e["id"]: e.get("name", e["id"]) for e in (snap0.get("employers") or [])}

        # Clone into a scratch copy so follow strictly only looks.
        scratch = _clone_station(self.station)
        step = 60 if minutes <= 2 * 1440 else 1440
        p0 = scratch.person(pid)
        if p0 is None:
            raise LookupError(f"person {pid!r} not found")

        start_time = str(snap0.get("time", ""))
        start_cash = _person_money(p0)
        start_dep = _person_deposit(p0)
        start_emp = p0.get("employer")
        start_loan = _person_loan_total(p0)
        seen_choices = {(c["label"], c["choice"], c["reason"]) for c in _choices_of(p0)}

        # Initialize event cursor from scratch copy's existing events.
        existing_ev = scratch.events_since(0, limit=500)
        ev_cursor = max((int(e.get("seq", 0)) for e in existing_ev), default=0)

        init_bits = [
            f"{p0.get('doing', '—')} at {place_names.get(p0.get('place'), p0.get('place'))}",
            f"job {emp_names.get(start_emp, start_emp) if start_emp else 'seeking'}",
            f"money {_fmt_int(start_cash)} sc" + (f" (+{start_dep:,} dep)" if start_dep else ""),
        ]
        if start_loan:
            init_bits.append(f"loan {start_loan:,} sc")
        log_lines: list[dict[str, Any]] = [{"time": start_time, "offset_minutes": 0, "text": " | ".join(init_bits)}]

        prev_p = p0
        prev_cash = start_cash
        prev_loan = start_loan
        elapsed = 0
        choice_changes = 0
        events_seen = 0

        while elapsed < minutes:
            chunk = min(step, minutes - elapsed)
            scratch.advance(chunk)
            elapsed += chunk
            snap = scratch.snapshot()
            new_events = scratch.events_since(ev_cursor, limit=200)
            if new_events:
                ev_cursor = max(ev_cursor, max(int(e.get("seq", 0)) for e in new_events))
            cur = scratch.person(pid)
            if cur is None:
                log_lines.append({"time": snap.get("time", ""), "offset_minutes": elapsed, "text": "no longer on station"})
                break

            notes: list[str] = []
            for ev in new_events:
                if pid in (ev.get("people") or []):
                    notes.append(f"event: {ev.get('text', '')}")
                    events_seen += 1

            for ch in _choices_of(cur):
                key = (ch["label"], ch["choice"], ch["reason"])
                if key not in seen_choices:
                    seen_choices.add(key)
                    choice_changes += 1
                    body = f"{ch['choice']} — {ch['reason']}" if ch["choice"] and ch["reason"] else (ch["reason"] or ch["choice"])
                    tag = f"[{ch['label']}] " if ch["label"] else ""
                    notes.append(f"choice: {tag}{body}")

            if cur.get("employer") != prev_p.get("employer"):
                old_e = emp_names.get(prev_p.get("employer"), prev_p.get("employer")) if prev_p.get("employer") else "seeking"
                new_e = emp_names.get(cur.get("employer"), cur.get("employer")) if cur.get("employer") else "seeking"
                notes.append(f"job {old_e} -> {new_e}")

            cur_loan = _person_loan_total(cur)
            if cur_loan != prev_loan:
                notes.append(f"loan {prev_loan:,} -> {cur_loan:,}")

            if step < 1440 and (cur.get("place") != prev_p.get("place") or cur.get("doing") != prev_p.get("doing")):
                pl_name = place_names.get(cur.get("place"), cur.get("place"))
                notes.append(f"{cur.get('doing')} at {pl_name}")

            cur_cash = _person_money(cur)
            if cur_cash is not None and prev_cash is not None:
                ds = cur_cash - prev_cash
                if notes or (step >= 1440 and abs(ds) >= 120):
                    if ds != 0:
                        notes.append(f"money {prev_cash:,} -> {cur_cash:,} ({_fmt_signed(ds)})")

            if notes:
                log_lines.append({"time": str(snap.get("time", "")), "offset_minutes": elapsed, "text": " | ".join(notes)})

            prev_p = cur
            prev_cash = cur_cash
            prev_loan = cur_loan

        end_time = str(scratch.snapshot().get("time", ""))
        return {
            "command": "follow",
            "person_id": pid,
            "person_name": p0.get("name", pid),
            "duration": _fmt_duration(minutes),
            "from_time": start_time,
            "to_time": end_time,
            "scratch": True,
            "lines": log_lines,
            "summary": {
                "money_before": start_cash,
                "money_after": prev_cash,
                "deposit_before": start_dep,
                "deposit_after": _person_deposit(prev_p),
                "employer_before": start_emp,
                "employer_after": prev_p.get("employer"),
                "choice_changes": choice_changes,
                "events": events_seen,
                "entries": len(log_lines),
            },
        }

    def format_follow(self, data: dict[str, Any]) -> str:
        out = [
            f"Following {data['person_name']} ({data['person_id']}) for {data['duration']} "
            f"(scratch copy): {_short_time(data['from_time'])} -> {_short_time(data['to_time'])}"
        ]
        for entry in data["lines"]:
            off = entry["offset_minutes"]
            tag = f"d{off // 1440:02d}" if off % 1440 == 0 else f"h{off // 60:02d}"
            out.append(f"  {tag}  {_short_md_hm(entry['time'])}  {entry['text']}")
        s = data["summary"]
        if isinstance(s.get("money_before"), int) and isinstance(s.get("money_after"), int):
            dm = s["money_after"] - s["money_before"]
            m_str = f"{s['money_before']:,} -> {s['money_after']:,} sc ({_fmt_signed(dm)})"
        else:
            m_str = "—"
        dep_note = (
            f", deposit {s['deposit_before']:,} -> {s['deposit_after']:,}"
            if (s.get("deposit_before") or s.get("deposit_after"))
            else ""
        )
        out.append(f"Summary: money {m_str}{dep_note}, {s['choice_changes']} choice change(s), {s['events']} event(s)")
        return "\n".join(out)

    def cmd_place(self, filt: str = "") -> dict[str, Any]:
        snap = self.station.snapshot()
        ql = filt.strip().lower()
        places = snap.get("places") or []
        if ql:
            places = [
                p for p in places
                if ql in str(p.get("id", "")).lower()
                or ql in str(p.get("name", "")).lower()
                or ql in str(p.get("ring", "")).lower()
                or ql in str(p.get("kind", "")).lower()
            ]
        detail = None
        if len(places) == 1 and ql:
            pid = places[0]["id"]
            detail = {
                "employers": [e for e in (snap.get("employers") or []) if e.get("place") == pid],
                "ships": [s for s in (snap.get("ships") or []) if s.get("place") == pid],
                "people_sample": [
                    {"id": p["id"], "name": p["name"], "doing": p.get("doing")}
                    for p in (snap.get("people") or [])
                    if p.get("place") == pid and p.get("doing") != "away"
                ][:15],
            }
        return {"command": "place", "time": snap.get("time"), "places": places, "detail": detail}

    def format_place(self, data: dict[str, Any]) -> str:
        places = data["places"]
        if data.get("detail") and len(places) == 1:
            pl = places[0]
            det = data["detail"]
            lines = [
                f"{pl.get('name')} ({pl.get('id')})",
                f"  Ring: {pl.get('ring')} | Kind: {pl.get('kind')} | Open: {pl.get('open')} | People: {_fmt_int(pl.get('people'))}",
            ]
            if det["employers"]:
                lines.append("  Employers: " + ", ".join(f"{e['name']} ({e['staff']} staff, {e['wage']}/d)" for e in det["employers"]))
            if det["ships"]:
                lines.append("  Ships: " + ", ".join(f"{s['name']} ({s['state']})" for s in det["ships"]))
            if det["people_sample"]:
                lines.append("  Here: " + ", ".join(f"{p['name']} [{p['doing']}]" for p in det["people_sample"][:10]))
            return "\n".join(lines)
        rows = [
            [
                str(p.get("ring", "")),
                str(p.get("kind", "")),
                "open" if p.get("open", True) else "closed",
                _fmt_int(p.get("people", 0)),
                str(p.get("name", "")),
                str(p.get("id", "")),
            ]
            for p in sorted(places, key=lambda x: (str(x.get("ring", "")), str(x.get("name", ""))))
        ]
        return _table(["RING", "KIND", "OPEN", "PEOPLE", "NAME", "ID"], rows, align_right={3})

    def cmd_employer(self, filt: str = "") -> dict[str, Any]:
        snap = self.station.snapshot()
        ql = filt.strip().lower()
        emps = snap.get("employers") or []
        if ql:
            emps = [
                e for e in emps
                if ql in str(e.get("id", "")).lower()
                or ql in str(e.get("name", "")).lower()
                or ql in str(e.get("place", "")).lower()
                or ql in str(e.get("status", "")).lower()
            ]
        return {"command": "employer", "time": snap.get("time"), "employers": emps}

    def format_employer(self, data: dict[str, Any]) -> str:
        rows = [
            [
                str(e.get("status", "")),
                _fmt_int(e.get("staff", 0)),
                _fmt_int(e.get("openings", 0)),
                _fmt_int(e.get("wage", 0)),
                _fmt_int(e.get("cash", 0)),
                str(e.get("place", "")),
                str(e.get("name", "")),
            ]
            for e in sorted(data["employers"], key=lambda x: -int(x.get("staff", 0)))
        ]
        return _table(["STATUS", "STAFF", "OPEN", "WAGE", "CASH", "PLACE", "NAME"], rows, align_right={1, 2, 3, 4})

    def cmd_ships(self, filt: str = "") -> dict[str, Any]:
        snap = self.station.snapshot()
        ql = filt.strip().lower()
        ships = snap.get("ships") or []
        if ql:
            ships = [
                s for s in ships
                if ql in str(s.get("id", "")).lower()
                or ql in str(s.get("name", "")).lower()
                or ql in str(s.get("state", "")).lower()
                or ql in str(s.get("place") or "").lower()
            ]
        return {"command": "ships", "time": snap.get("time"), "ships": ships}

    def format_ships(self, data: dict[str, Any]) -> str:
        rows = [
            [
                str(s.get("state", "")),
                str(s.get("place") or "—"),
                _short_md_hm(s.get("departs")),
                _short_md_hm(s.get("arrives")),
                str(len(s.get("crew") or [])),
                str(s.get("name", "")),
            ]
            for s in data["ships"]
        ]
        return _table(["STATE", "PLACE", "DEPARTS", "ARRIVES", "CREW", "NAME"], rows, align_right={4})

    def cmd_goods(self, filt: str = "") -> dict[str, Any]:
        snap = self.station.snapshot()
        ql = filt.strip().lower()
        goods = snap.get("goods") or []
        if ql:
            goods = [
                g for g in goods
                if ql in str(g.get("id", "")).lower() or ql in str(g.get("name", "")).lower()
            ]
        return {"command": "goods", "time": snap.get("time"), "goods": goods}

    def format_goods(self, data: dict[str, Any]) -> str:
        rows = []
        for g in data["goods"]:
            stock = int(g.get("stock", 0))
            made = int(g.get("made_per_day", 0))
            used = int(g.get("used_per_day", 0))
            net = made - used
            cover = f"{stock / used:.1f}d" if used > 0 else "—"
            rows.append([
                str(g.get("name", "")),
                f"{stock:,} {g.get('unit', '')}".strip(),
                cover,
                _fmt_int(g.get("price", 0)),
                _fmt_int(made),
                _fmt_int(used),
                _fmt_signed(net),
            ])
        return _table(["GOOD", "STOCK", "COVER", "PRICE", "MADE/D", "USED/D", "NET/D"], rows, align_right={1, 2, 3, 4, 5, 6})

    def _sample_diurnal_states(self, snap: dict[str, Any]) -> tuple[list[dict[str, tuple[Any, ...]]], str]:
        """Compare lives across different hours of the day so sleep schedules aren't false-flagged."""
        hours_seen = {pt.hour for pt in self._history if pt.hour is not None}
        # If history already spans >= 3 distinct hours across the day, reuse it directly.
        if len(hours_seen) >= 3:
            return [pt.person_states for pt in self._history], "history"
        # Otherwise probe a scratch copy at +6h, +12h, +18h without touching self.station.
        try:
            scratch = _clone_station(self.station)
        except Exception:
            return [pt.person_states for pt in self._history], "history-only"
        samples = [{p["id"]: _person_summary_tuple(p) for p in (snap.get("people") or [])}]
        for _ in range(3):
            scratch.advance(360)
            sc_snap = scratch.snapshot()
            samples.append({p["id"]: _person_summary_tuple(p) for p in (sc_snap.get("people") or [])})
        return samples, "diurnal-scratch"

    def cmd_odd(self) -> dict[str, Any]:
        snap = self.station.snapshot()
        self._record_point(snap)
        tot = snap.get("totals") or {}
        emps = snap.get("employers") or []
        goods = snap.get("goods") or []
        people = snap.get("people") or []
        findings: list[dict[str, str]] = []
        notes: list[str] = []

        span_min = self._history[-1].sim_minutes - self._history[0].sim_minutes if len(self._history) >= 2 else 0

        def add(severity: str, kind: str, message: str) -> None:
            findings.append({"severity": severity, "kind": kind, "message": message})

        # 1. People whose routine never changes across different hours of the day.
        diurnal_samples, sample_mode = self._sample_diurnal_states(snap)
        if len(diurnal_samples) >= 2:
            base = diurnal_samples[0]
            unchanged_ids = [
                pid for pid, st0 in base.items()
                if all(s.get(pid) == st0 for s in diurnal_samples[1:])
            ]
            if len(unchanged_ids) >= max(5, len(base) // 5):
                name_by_id = {p["id"]: p.get("name", p["id"]) for p in people}
                sample = ", ".join(name_by_id.get(i, i) for i in unchanged_ids[:4])
                add(
                    "warn", "static_lives",
                    f"{len(unchanged_ids)}/{len(base)} people kept identical (place, doing, employer) across {len(diurnal_samples)} different hours ({sample}).",
                )
        if span_min < 1440:
            notes.append("Advance at least 7d (e.g. run 7d) to check frozen prices and event activity.")

        # 2. Jobs nobody wants / distressed employers.
        wages = sorted(int(e.get("wage", 0)) for e in emps if int(e.get("wage", 0)) > 0)
        med_wage = wages[len(wages) // 2] if wages else 0
        for e in emps:
            staff = int(e.get("staff", 0))
            openings = int(e.get("openings", 0))
            wage = int(e.get("wage", 0))
            status = str(e.get("status", "open"))
            if status in ("tight", "strained", "failed", "closed"):
                add("warn", "employer_distress", f"{e['name']} is {status} (cash {_fmt_int(e.get('cash', 0))}, staff {staff}, openings {openings}).")
            if openings >= 3 and (openings >= max(3, staff // 3) or (med_wage > 0 and wage < med_wage * 0.8)):
                add("info", "unfilled_jobs", f"{e['name']} has {openings} open seat(s) with {staff} staff at wage {wage}/d (median {med_wage}/d).")

        # 3. Frozen or runaway prices.
        if span_min >= 7 * 1440 and len(self._history) >= 2:
            p0 = self._history[0].prices
            p_last = self._history[-1].prices
            frozen = [g["name"] for g in goods if g["id"] in p0 and p0[g["id"]] == p_last.get(g["id"])]
            if frozen:
                add("warn", "frozen_prices", f"Prices unchanged over {span_min // 1440}d: {', '.join(frozen)}.")
        if len(self._history) >= 2:
            p0 = self._history[0].prices
            for g in goods:
                old_p = p0.get(g["id"], 0)
                cur_p = int(g.get("price", 0))
                if old_p > 0 and (cur_p >= old_p * 2 or cur_p <= max(1, old_p // 2)):
                    add("warn", "runaway_price", f"{g['name']} moved sharply from {old_p} to {cur_p} sc.")

        # 4. Shortages & air health.
        for sh in self._shortages(snap):
            if sh["id"] == "air":
                add("warn", "air_health", f"Air health is low ({sh['stock']}%).")
            else:
                add("warn", "shortage", f"{sh['name']} stock low: {sh['stock']:,} {sh['unit']} ({sh['days_cover']}d cover).")

        # 5. Concentration ("one owner of everything").
        total_cash = sum(max(0, int(e.get("cash", 0))) for e in emps)
        total_staff = sum(max(0, int(e.get("staff", 0))) for e in emps)
        for e in emps:
            if total_cash > 0 and int(e.get("cash", 0)) / total_cash > 0.5:
                pct = int(e.get("cash", 0)) * 100 / total_cash
                add("warn", "cash_concentration", f"{e['name']} holds {pct:.1f}% of all employer cash.")
            if total_staff > 0 and int(e.get("staff", 0)) / total_staff > 0.5:
                pct = int(e.get("staff", 0)) * 100 / total_staff
                add("warn", "job_concentration", f"{e['name']} employs {pct:.1f}% of all workers.")
        top10 = float(tot.get("top_tenth_share", 0.0))
        if top10 >= 0.70:
            add("warn", "wealth_concentration", f"Top 10% holds {top10 * 100:.1f}% of resident savings.")

        # 6. People broke with no way out (bounded read-only scan).
        seekers = [p for p in people if not p.get("employer")]
        broke_stuck: list[str] = []
        scan_ids = [p["id"] for p in seekers[:200]] or [p["id"] for p in people[:80]]
        for pid in scan_ids:
            det = self.station.person(pid)
            if not det:
                continue
            cash = _person_money(det)
            rent = det.get("rent", 20)
            loan_rem = _person_loan_total(det)
            if cash is not None and not det.get("employer"):
                if cash <= max(10, int(rent)) or (loan_rem > 0 and cash < loan_rem):
                    broke_stuck.append(det.get("name", pid))
        if broke_stuck:
            sample = ", ".join(broke_stuck[:5])
            more = f" (+{len(broke_stuck) - 5} more in sample)" if len(broke_stuck) > 5 else ""
            add("warn", "broke_no_exit", f"{len(broke_stuck)} jobless resident(s) broke or debt-trapped: {sample}{more}.")

        # 7. Books balance check.
        if len(self._history) >= 2:
            t0 = self._history[0].totals
            tn = self._history[-1].totals
            d_on = int(tn.get("money_on_station", 0)) - int(t0.get("money_on_station", 0))
            d_in = int(tn.get("money_in", 0)) - int(t0.get("money_in", 0))
            d_out = int(tn.get("money_out", 0)) - int(t0.get("money_out", 0))
            if d_on != (d_in - d_out):
                add("error", "books_imbalance", f"Money books off by {_fmt_signed(d_on - (d_in - d_out))} scrip.")

        # 8. Lifeless events / stuck ships over time.
        if span_min >= 7 * 1440:
            ev_delta = self._history[-1].events_count - self._history[0].events_count
            if ev_delta == 0:
                add("warn", "no_events", f"Zero events logged across {span_min // 1440}d.")
        if span_min >= 3 * 1440:
            if self._history[0].ship_states and self._history[0].ship_states == self._history[-1].ship_states:
                add("info", "static_ships", f"All {len(self._history[0].ship_states)} ships in the same state as {span_min // 1440}d ago.")

        return {
            "command": "odd",
            "time": snap.get("time"),
            "observed_minutes": span_min,
            "snapshots": len(self._history),
            "life_check": sample_mode,
            "findings": findings,
            "notes": notes,
        }

    def format_odd(self, data: dict[str, Any]) -> str:
        lines: list[str] = []
        if not data["findings"]:
            lines.append("Nothing obviously odd.")
        else:
            for f in data["findings"]:
                tag = f["severity"].upper().ljust(5)
                lines.append(f"  [{tag}] {f['kind']}: {f['message']}")
        for note in data["notes"]:
            lines.append(f"  (note) {note}")
        return "\n".join(lines)

    def cmd_cost(self) -> dict[str, Any]:
        snap = self.station.snapshot()
        cost = snap.get("cost") or {}
        pop = max(1, int((snap.get("totals") or {}).get("population", len(snap.get("people") or []))))
        sim_min = int(cost.get("sim_minutes", 0))
        sim_days = sim_min / 1440.0 if sim_min > 0 else 0.0
        cpu_s = float(cost.get("cpu_seconds", 0.0))
        events = int(cost.get("events", 0))
        state_b = int(cost.get("state_bytes", 0))
        model_calls = int(cost.get("model_calls", 0))
        rss = _rss_bytes()
        return {
            "command": "cost",
            "source": self.source,
            "population": pop,
            "sim_minutes": sim_min,
            "sim_days": round(sim_days, 3),
            "cpu_seconds": round(cpu_s, 4),
            "ms_per_day": round((cpu_s * 1000.0) / sim_days, 2) if sim_days > 0 else None,
            "us_per_resident_day": round((cpu_s * 1_000_000.0) / (sim_days * pop), 2) if sim_days > 0 else None,
            "events": events,
            "events_per_day": round(events / sim_days, 2) if sim_days > 0 else None,
            "events_per_resident_day": round(events / (sim_days * pop), 4) if sim_days > 0 else None,
            "state_bytes": state_b,
            "state_bytes_per_resident": round(state_b / pop, 1),
            "rss_bytes": rss,
            "rss_bytes_per_resident": round(rss / pop, 1),
            "model_calls": model_calls,
        }

    def format_cost(self, c: dict[str, Any]) -> str:
        lines = [
            f"Cost ({c['source']}, {c['population']:,} residents, {c['sim_days']:.2f} sim day(s))",
            f"  CPU time:    {c['cpu_seconds']:.4f} s"
            + (
                f"  ({c['ms_per_day']:.2f} ms/day, {c['us_per_resident_day']:.2f} us/resident/day)"
                if c["ms_per_day"] is not None
                else "  (run time first for per-day rate)"
            ),
            f"  Events:      {c['events']:,}"
            + (
                f"  ({c['events_per_day']:.2f}/day, {c['events_per_resident_day']:.4f}/resident/day)"
                if c["events_per_day"] is not None
                else ""
            ),
            f"  State size:  {_fmt_bytes(c['state_bytes'])}  ({c['state_bytes_per_resident']:.1f} B/resident)",
            f"  Process RSS: {_fmt_bytes(c['rss_bytes'])}  ({c['rss_bytes_per_resident']:.1f} B/resident)",
            f"  Model calls: {c['model_calls']}",
        ]
        return "\n".join(lines)

    def execute(self, argv: list[str], as_json: bool = False) -> tuple[int, str]:
        if not argv:
            return 0, ""
        cmd = argv[0].lower()
        rest = argv[1:]
        try:
            if cmd in ("help", "?"):
                return (0, json.dumps({"commands": HELP_TEXT})) if as_json else (0, HELP_TEXT)
            if cmd == "run":
                if len(rest) != 1:
                    raise ValueError("usage: run <duration> (e.g. run 1d, run 30d)")
                data = self.cmd_run(rest[0])
                return (0, json.dumps(data)) if as_json else (0, self.format_run(data))
            if cmd == "person":
                if not rest:
                    raise ValueError("usage: person <name|id>")
                data = self.cmd_person(" ".join(rest))
                if as_json:
                    clean = {k: v for k, v in data.items() if not k.startswith("_")}
                    return 0, json.dumps(clean)
                return 0, self.format_person(data)
            if cmd == "follow":
                if len(rest) < 2:
                    raise ValueError("usage: follow <name|id> <duration>")
                duration = rest[-1]
                name = " ".join(rest[:-1])
                data = self.cmd_follow(name, duration)
                return (0, json.dumps(data)) if as_json else (0, self.format_follow(data))
            if cmd in ("place", "places"):
                data = self.cmd_place(" ".join(rest))
                return (0, json.dumps(data)) if as_json else (0, self.format_place(data))
            if cmd in ("employer", "employers"):
                data = self.cmd_employer(" ".join(rest))
                return (0, json.dumps(data)) if as_json else (0, self.format_employer(data))
            if cmd in ("ship", "ships"):
                data = self.cmd_ships(" ".join(rest))
                return (0, json.dumps(data)) if as_json else (0, self.format_ships(data))
            if cmd in ("good", "goods"):
                data = self.cmd_goods(" ".join(rest))
                return (0, json.dumps(data)) if as_json else (0, self.format_goods(data))
            if cmd == "odd":
                data = self.cmd_odd()
                return (0, json.dumps(data)) if as_json else (0, self.format_odd(data))
            if cmd == "cost":
                data = self.cmd_cost()
                return (0, json.dumps(data)) if as_json else (0, self.format_cost(data))
            raise ValueError(f"unknown command {cmd!r}; try 'help'")
        except (ValueError, LookupError) as exc:
            if as_json:
                return 1, json.dumps({"error": str(exc)})
            return 1, f"error: {exc}"

    def repl(self, stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
        inp = stdin or sys.stdin
        out = stdout or sys.stdout
        snap = self.station.snapshot()
        out.write(
            f"Ceres fishbowl ({self.source}, seed={snap.get('seed')}, "
            f"residents={(snap.get('totals') or {}).get('population')}, "
            f"time={_short_time(snap.get('time'))}). Type 'help' or 'quit'.\n"
        )
        out.flush()
        while True:
            out.write("ceres> ")
            out.flush()
            line = inp.readline()
            if not line:
                out.write("\n")
                return 0
            text = line.strip()
            if not text:
                continue
            try:
                tokens = shlex.split(text)
            except ValueError as exc:
                out.write(f"error: {exc}\n")
                continue
            if tokens[0].lower() in ("quit", "exit", "q"):
                return 0
            _rc, output = self.execute(tokens, as_json=False)
            if output:
                out.write(output + "\n")
                out.flush()

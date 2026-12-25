"""Turn engine output into plain sentences. Pure text helpers, no game state."""

from __future__ import annotations

import re
from typing import Any

from methuselah.clock import parse_sim_time

_NOUN = r"(?:woman|man|person|youth|boy|girl|\w+-year-old)"
_HEAD_RE = re.compile(rf"^(?:an?|the)\s+(.*?\b{_NOUN})\b", re.IGNORECASE)
_TICKED_RE = re.compile(r"\s*[^.;(]*`[^`]*`[^.;)]*[.;)]?")
_CLI_TAIL_RE = re.compile(
    r"\s*(?:[;,(]|--|\u2014)?\s*(?:\bat [\w-]+ )?\b(?:use|run|using|try|see)\s*:?\s+(?:the\s+)?"
    r"(?:job|course|apprentice|act|attempt|move|pay|salvage|contract|promise|request|board|talk|look|status)\b[^.]*\.?",
    re.IGNORECASE,
)
_SLUG_PAREN_RE = re.compile(r"\s*\((?:[a-z0-9]+-)+[a-z0-9]+\)")


def short_look(appearance: str) -> str:
    """'A watchful woman in her forties, apron...' -> 'watchful woman'."""
    text = " ".join(str(appearance or "").split())
    m = _HEAD_RE.match(text)
    if m:
        return m.group(1).lower() if m.group(1).isupper() else m.group(1)
    text = re.sub(r"^(?:an?|the)\s+", "", text, flags=re.IGNORECASE)
    return " ".join(re.split(r"[,.;]", text)[0].split()[:5]) or "stranger"


def pronouns(appearance: str) -> tuple[str, str, str]:
    """Subject, object and possessive from the written description, never from a name."""
    low = f" {str(appearance or '').lower()} "
    if re.search(r"\b(?:woman|girl)\b", low):
        return "she", "her", "her"
    if re.search(r"\b(?:man|boy)\b", low):
        return "he", "him", "his"
    return "they", "them", "their"


def lower_first(text: str) -> str:
    text = str(text or "").strip()
    if len(text) > 1 and (text[1].isupper() or text.split()[0] in ("I", "Ceres", "Earth", "Mars")):
        return text
    return text[:1].lower() + text[1:]


def upper_first(text: str) -> str:
    text = str(text or "").strip()
    return text[:1].upper() + text[1:]


def stop(text: str) -> str:
    """End a sentence once."""
    text = str(text or "").strip()
    return text if not text or text[-1] in ".!?\u201d\"'" else text + "."


def beat(manner: str, who: str) -> str:
    """'Wipes the counter...' + 'Wanjiru' -> 'Wanjiru wipes the counter...'."""
    manner = str(manner or "").strip()
    if not manner:
        return ""
    first = manner.split()[0]
    if first.lower() in ("she", "he", "they", "her", "his", "their") or manner.lower().startswith(("a ", "the ")):
        return stop(manner)
    if first.lower() in ("off", "keeps") or first.lower().endswith("s"):
        joiner = " is " if first.lower() == "off" else " "
        return stop(upper_first(who) + joiner + lower_first(manner))
    return stop(manner)


def minutes(n: int | float) -> str:
    """A duration a person would say."""
    n = int(round(n))
    if n < 60:
        return f"{n} minute" + ("" if n == 1 else "s")
    if n < 48 * 60:
        h, m = divmod(n, 60)
        out = f"{h} hour" + ("" if h == 1 else "s")
        return out + (f" {m} min" if m else "")
    if n < 21 * 1440:
        d, rest = divmod(n, 1440)
        h = rest // 60
        return f"{d} days" + (f" {h} h" if h else "")
    return f"{round(n / 10080)} weeks"


def count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def clock(iso: str | None) -> str:
    return parse_sim_time(iso).strftime("%H:%M") if iso else ""


def day_clock(iso: str | None, now: str | None = None) -> str:
    """'14:00', 'tomorrow 06:30', 'Friday 06:00', 'Friday 24 August'."""
    if not iso:
        return ""
    t = parse_sim_time(iso)
    if now:
        gap = (t.date() - parse_sim_time(now).date()).days
        if gap == 0:
            return t.strftime("%H:%M")
        if gap == 1:
            return "tomorrow " + t.strftime("%H:%M")
        if gap == -1:
            return "yesterday " + t.strftime("%H:%M")
        if 1 < gap < 7:
            return t.strftime("%A %H:%M")
    return f"{t.strftime('%A')} {t.day} {t.strftime('%B')}, {t.strftime('%H:%M')}"


def hours(spec: str | None) -> str:
    """Opening hours as a person reads them."""
    s = str(spec or "").strip()
    if not s or s in ("00:00-24:00", "24h", "24/7"):
        return "Always open"
    s = s.replace("mon,tue,wed,thu,fri,sat ", "Mon to Sat, ").replace("mon,tue,wed,thu,fri ", "Mon to Fri, ")
    return s.replace("-", " to ")


def hours_inline(text: str) -> str:
    """Opening hours in the middle of a sentence. Day names keep their capitals."""
    return "always open" if text == "Always open" else text


def plain(text: Any) -> str:
    """Drop command-line instructions the engine writes for a terminal."""
    s = " ".join(str(text or "").split())
    s = _TICKED_RE.sub("", s)
    s = _CLI_TAIL_RE.sub(".", s)
    s = _SLUG_PAREN_RE.sub("", s)
    s = re.sub(r"\s*\(?--\w[\w-]*\)?", "", s)
    s = re.sub(r"\bTell the player plainly before confirming\.?", "", s)
    s = re.sub(r"\s*(?:\u2014 meal recorded)?\s*\((?:new )?balance:? [^)]*\)", "", s)
    s = re.sub(r"^Paid (\d+) scrip to (.+?) for (.+)$", r"You pay \2 \1 scrip: \3", s)
    s = re.sub(r"^Enrolled in (.+?) for (\d+) scrip", r"You pay \2 scrip and your name goes on the list: \1", s)
    s = re.sub(r"\.{2,}", ".", s).replace("'..", "'.")
    s = re.sub(r"\s+([.,;])", r"\1", s).strip(" ;,")
    return stop(upper_first(s))

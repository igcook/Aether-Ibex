"""
Zero-LLM deterministic natural-language command parser for IBEX // AETHER RK-2038.
Uses regex pre-normalization + dateparser.search.search_dates for sub-20ms intent,
date, time, category, and priority extraction matching frontend/index.html schema.
"""

from __future__ import annotations

import calendar
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from dateparser.search import search_dates

WEEKDAYS = {
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}

WEEKDAY_PATTERN = r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues|tue|wed|thurs|thur|thu|fri|sat|sun)"

SHUTDOWN_RE = re.compile(
    r"\b(shut\s*down|shutdown|power\s*down|dismiss|deactivate|go\s*to\s*sleep|sleep\s*mode|close\s*ibex|that'?s\s*all|goodbye)\b",
    re.IGNORECASE,
)

COMPLETE_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:complete|finish|mark\s+(?:as\s+)?done|check\s+off)\b\s*",
    re.IGNORECASE,
)
DELETE_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:delete|remove|cancel)\b\s*",
    re.IGNORECASE,
)
ADD_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:add|schedule|create|book|set(?:\s+up)?|put|new|remind\s+me(?:\s+(?:to|about))?)\b\s*",
    re.IGNORECASE,
)

TIME_CUE_RE = re.compile(
    r"(?:\b\d{1,2}:\d{2}\b|\b\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?)\b|\bat\s+\d{1,2}\b|\b(?:noon|midnight|o'?clock|morning|afternoon|evening|tonight)\b)",
    re.IGNORECASE,
)
DATE_ONLY_CUE_RE = re.compile(
    r"(?:\b\d{4}-\d{2}-\d{2}\b|\b(?:today|tomorrow|tonight|yesterday)\b|\b"
    + WEEKDAY_PATTERN
    + r"\b|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b|\b\d{1,2}(?:st|nd|rd|th)\b|\bin\s+\d+\s+(?:day|days|week|weeks|month|months)\b)",
    re.IGNORECASE,
)

CLINICAL_KEYWORDS = {
    "doctor", "doctor's", "dentist", "dentist's", "clinic", "hospital", "therapy",
    "physio", "pharmacy", "checkup", "gym", "workout", "appointment", "medical",
    "blood", "wellness", "health", "prescription", "physician", "optometrist",
}
RESEARCH_KEYWORDS = {
    "thesis", "paper", "research", "experiment", "literature", "study", "grant",
    "benchmark", "seminar", "journal", "manuscript", "lab",
}
WORK_KEYWORDS = {
    "meeting", "review", "deadline", "presentation", "report", "submit",
    "submission", "interview", "client", "standup", "sprint", "audit",
    "deploy", "release", "sync", "work", "project", "proposal",
}
MILESTONE_KEYWORDS = {
    "milestone", "launch", "summit", "roadmap", "freeze", "graduation",
    "defense", "exam", "final",
}

CRITICAL_RE = re.compile(r"\b(urgent|critical|asap|exam|deadline|final)\b", re.IGNORECASE)
HIGH_PRIORITY_RE = re.compile(r"\b(important|doctor(?:'s)?|flight|interview|high\s+priority)\b", re.IGNORECASE)


@dataclass
class ParsedCommand:
    intent: str  # "SHUT_DOWN" | "ADD_ENTRY" | "COMPLETE_ENTRY" | "DELETE_ENTRY" | "EMPTY" | "UNKNOWN"
    raw_text: str = ""
    entry: dict[str, Any] | None = None
    query: str = ""
    date: str | None = None


def _next_week_weekday(now: datetime, target_wd: int) -> datetime:
    """Compute exact date for target_wd in the *following* ISO/calendar week (Mon-Sun)."""
    days_until_next_monday = 7 - now.weekday()
    return (now + timedelta(days=days_until_next_monday + target_wd)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def _this_weekday(now: datetime, target_wd: int) -> datetime:
    """Compute upcoming occurrence of target_wd in the current week (or next week if passed)."""
    delta = (target_wd - now.weekday()) % 7
    if delta == 0:
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    return (now + timedelta(days=delta)).replace(hour=0, minute=0, second=0, microsecond=0)


def _upcoming_day_of_month(now: datetime, day: int) -> datetime:
    """Resolve an ordinal day of month (e.g., 'on the 1st') to the next upcoming date."""
    year, month = now.year, now.month
    last_day = calendar.monthrange(year, month)[1]
    clamped = min(day, last_day)
    candidate = datetime(year, month, clamped)
    if candidate.date() < now.date():
        month += 1
        if month > 12:
            month = 1
            year += 1
        last_day = calendar.monthrange(year, month)[1]
        candidate = datetime(year, month, min(day, last_day))
    return candidate


def _pre_normalize_text(text: str, now: datetime) -> str:
    """Normalize Whisper spoken-time quirks and relative-week phrases before dateparser."""
    s = text.strip()

    # 1. "next week [on] <weekday>" or "<weekday> next week"
    def repl_next_week(m: re.Match[str]) -> str:
        wd_name = (m.group("wd1") or m.group("wd2")).lower()
        dt = _next_week_weekday(now, WEEKDAYS[wd_name])
        return dt.strftime("%Y-%m-%d")

    s = re.sub(
        rf"\b(?:next\s+week\s+(?:on\s+)?(?P<wd1>{WEEKDAY_PATTERN})|(?P<wd2>{WEEKDAY_PATTERN})\s+next\s+week)\b",
        repl_next_week,
        s,
        flags=re.IGNORECASE,
    )

    # 2. "this <weekday>"
    def repl_this_wd(m: re.Match[str]) -> str:
        wd_name = m.group(1).lower()
        dt = _this_weekday(now, WEEKDAYS[wd_name])
        return dt.strftime("%Y-%m-%d")

    s = re.sub(
        rf"\bthis\s+{WEEKDAY_PATTERN}\b",
        repl_this_wd,
        s,
        flags=re.IGNORECASE,
    )

    # 3. "on the <N>st/nd/rd/th" (without explicit month name following) -> explicit YYYY-MM-DD
    def repl_ordinal_dom(m: re.Match[str]) -> str:
        day = int(m.group(1))
        if 1 <= day <= 31:
            dt = _upcoming_day_of_month(now, day)
            return f"on {dt.strftime('%Y-%m-%d')}"
        return m.group(0)

    s = re.sub(
        r"\bon\s+the\s+(\d{1,2})(?:st|nd|rd|th)\b(?!\s+of\b)",
        repl_ordinal_dom,
        s,
        flags=re.IGNORECASE,
    )

    # 4. Spoken relative clock expressions: half past, quarter past, quarter to
    def repl_half_past(m: re.Match[str]) -> str:
        hr = int(m.group(1))
        return f"{hr}:30"

    def repl_quarter_past(m: re.Match[str]) -> str:
        hr = int(m.group(1))
        return f"{hr}:15"

    def repl_quarter_to(m: re.Match[str]) -> str:
        hr = int(m.group(1))
        prev_hr = 12 if hr == 1 else (hr - 1 if hr > 0 else 23)
        return f"{prev_hr}:45"

    s = re.sub(r"\bhalf\s+past\s+(\d{1,2})\b", repl_half_past, s, flags=re.IGNORECASE)
    s = re.sub(r"\bquarter\s+past\s+(\d{1,2})\b", repl_quarter_past, s, flags=re.IGNORECASE)
    s = re.sub(r"\bquarter\s+to\s+(\d{1,2})\b", repl_quarter_to, s, flags=re.IGNORECASE)

    # 5. noon / midnight
    s = re.sub(r"\bnoon\b", "12:00", s, flags=re.IGNORECASE)
    s = re.sub(r"\bmidnight\b", "00:00", s, flags=re.IGNORECASE)

    # 6. Spoken 24-hour times without colons: "at 15 30" -> "at 15:30", "at 1530" -> "at 15:30"
    s = re.sub(r"\bat\s+([01]?\d|2[0-3])\s+([0-5]\d)\b", r"at \1:\2", s, flags=re.IGNORECASE)
    s = re.sub(r"\bat\s+([01]?\d|2[0-3])([0-5]\d)\b", r"at \1:\2", s, flags=re.IGNORECASE)

    # 7. Bare "at <hour>" without minutes or am/pm (e.g. "at 12" -> "at 12:00")
    s = re.sub(
        r"\bat\s+([01]?\d|2[0-3])\b(?!\s*(?::|\d|a\.?m\.?|p\.?m\.?))",
        r"at \1:00",
        s,
        flags=re.IGNORECASE,
    )

    return s


def _extract_date_and_time(
    normalized_text: str, now: datetime
) -> tuple[str | None, str, list[str]]:
    """
    Extract (date_iso, time_hhmm, matched_substrings) using dateparser.search.search_dates.
    Combines date and time across multiple spans if they appear separately.
    """
    matches = search_dates(
        normalized_text,
        languages=["en"],
        settings={
            "PREFER_DATES_FROM": "future",
            "RELATIVE_BASE": now,
            "RETURN_AS_TIMEZONE_AWARE": False,
        },
    )
    if not matches:
        return None, "", []

    matched_spans: list[str] = []
    chosen_date: str | None = None
    chosen_time: str = ""

    for span_text, dt in matches:
        span_clean = span_text.strip()
        if not span_clean:
            continue
        has_time = bool(TIME_CUE_RE.search(span_clean))
        has_date = bool(DATE_ONLY_CUE_RE.search(span_clean))

        # Ignore false-positive bare numbers/words that are neither a date nor time cue
        if not has_time and not has_date:
            continue

        matched_spans.append(span_clean)

        if has_date and chosen_date is None:
            chosen_date = dt.strftime("%Y-%m-%d")
        if has_time and not chosen_time:
            chosen_time = dt.strftime("%H:%M")

    # Fallback: if we had a time-only span like "at 15:30" with no explicit date span,
    # chosen_date remains None (caller defaults to today).
    return chosen_date, chosen_time, matched_spans


def _clean_title(normalized_text: str, matched_spans: list[str], strip_intent_re: re.Pattern[str] | None) -> str:
    """Remove matched date/time spans, command verbs, leading articles, and dangling prepositions."""
    s = normalized_text

    # Remove matched spans longest-first so substrings don't break longer matches
    for span in sorted(matched_spans, key=len, reverse=True):
        s = re.sub(re.escape(span), " ", s, count=1, flags=re.IGNORECASE)

    # Collapse spaces & strip outer punctuation
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-")

    # Strip leading command verbs
    if strip_intent_re is not None:
        s = strip_intent_re.sub("", s).strip(" ,.;:-")
    else:
        s = ADD_PREFIX_RE.sub("", s).strip(" ,.;:-")

    # Strip leading articles
    s = re.sub(r"^(?:a|an|the)\b\s*", "", s, flags=re.IGNORECASE).strip(" ,.;:-")

    # Strip trailing / dangling prepositions (repeat in case of "on next week" etc.)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(
            r"\b(?:on|at|for|by|in|to|next\s+week|this\s+week)\s*$",
            "",
            s,
            flags=re.IGNORECASE,
        ).strip(" ,.;:-")

    # Collapse whitespace
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""

    # Sentence-case (capitalize first character, preserve remaining casing)
    return s[0].upper() + s[1:]


def _classify_category(text: str) -> str:
    tokens = set(re.findall(r"[a-z']+", text.lower()))
    # Check Clinical first so "doctor's appointment" / "clinic checkup" maps cleanly to Clinical
    if tokens & CLINICAL_KEYWORDS:
        return "Clinical"
    if tokens & RESEARCH_KEYWORDS:
        return "Research"
    if tokens & WORK_KEYWORDS:
        return "Work"
    if tokens & MILESTONE_KEYWORDS:
        return "Milestone"
    return "Personal"


def _classify_priority(text: str) -> str:
    if CRITICAL_RE.search(text):
        return "Critical"
    if HIGH_PRIORITY_RE.search(text):
        return "Priority"
    return "Standard"


def parse_command(transcript: str, now: datetime | None = None) -> ParsedCommand:
    """
    Parse a raw voice transcript into a deterministic ParsedCommand.
    """
    now = now or datetime.now()
    raw = (transcript or "").strip()

    # 0. Empty / noise check (< 2 alphabetic chars)
    alpha_count = sum(1 for ch in raw if ch.isalpha())
    if alpha_count < 2:
        return ParsedCommand(intent="EMPTY", raw_text=raw)

    # 1. Shutdown intent check (first priority)
    cleaned_for_shutdown = re.sub(r"[^\w\s']", " ", raw)
    if SHUTDOWN_RE.search(cleaned_for_shutdown):
        return ParsedCommand(intent="SHUT_DOWN", raw_text=raw)

    # 2. Pre-normalize relative-week and spoken time expressions
    normalized = _pre_normalize_text(raw, now)
    date_iso, time_hhmm, matched_spans = _extract_date_and_time(normalized, now)

    # 3. Complete intent
    if COMPLETE_PREFIX_RE.match(raw):
        query = _clean_title(normalized, matched_spans, COMPLETE_PREFIX_RE)
        if not query:
            return ParsedCommand(intent="UNKNOWN", raw_text=raw)
        return ParsedCommand(
            intent="COMPLETE_ENTRY",
            raw_text=raw,
            query=query,
            date=date_iso,
        )

    # 4. Delete intent
    if DELETE_PREFIX_RE.match(raw):
        query = _clean_title(normalized, matched_spans, DELETE_PREFIX_RE)
        if not query:
            return ParsedCommand(intent="UNKNOWN", raw_text=raw)
        return ParsedCommand(
            intent="DELETE_ENTRY",
            raw_text=raw,
            query=query,
            date=date_iso,
        )

    # 5. Add intent (explicit add verb OR contains a recognized date/time)
    has_add_verb = bool(ADD_PREFIX_RE.match(raw))
    has_temporal = bool(date_iso or time_hhmm)
    if has_add_verb or has_temporal:
        title = _clean_title(normalized, matched_spans, ADD_PREFIX_RE)
        if not title:
            return ParsedCommand(intent="UNKNOWN", raw_text=raw)

        entry_date = date_iso or now.strftime("%Y-%m-%d")
        category = _classify_category(raw)
        priority = _classify_priority(raw)

        entry = {
            "id": f"rk_{uuid.uuid4().hex[:8]}",
            "title": title,
            "date": entry_date,
            "endDate": "",
            "time": time_hhmm,
            "category": category,
            "priority": priority,
            "annual": False,
            "notes": "",
            "completed": False,
        }
        return ParsedCommand(
            intent="ADD_ENTRY",
            raw_text=raw,
            entry=entry,
            query=title,
            date=entry_date,
        )

    return ParsedCommand(intent="UNKNOWN", raw_text=raw)

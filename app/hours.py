"""Night-time notes (B4): a step that is closed for part of the day.

A segment may carry `closed: {"from": "23:00", "to": "06:00"}` (Mumbai time). While
the clock is inside that window the resolver treats the step like a closed road:
the customer's other way if they saved one, otherwise an honest "closed now" and
the customer. Only the customer sets it (typed, or read from their own words with
the time checked against what they said); a rider can't.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .lang import words

IST = timezone(timedelta(hours=5, minutes=30))
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def parse(t) -> int | None:
    """'23:30' -> 1410 minutes after midnight; None if it isn't HH:MM."""
    m = _HHMM.match(str(t or "").strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def valid(closed) -> dict | None:
    """A clean {'from','to'} or None (bad times, or from == to)."""
    if not isinstance(closed, dict):
        return None
    a, b = parse(closed.get("from")), parse(closed.get("to"))
    if a is None or b is None or a == b:
        return None
    return {"from": f"{a // 60:02d}:{a % 60:02d}", "to": f"{b // 60:02d}:{b % 60:02d}"}


def is_closed(closed, now_min: int | None) -> bool:
    """Inside [from, to). Windows may run past midnight (23:00-06:00)."""
    c = valid(closed)
    if not c or now_min is None:
        return False
    a, b = parse(c["from"]), parse(c["to"])
    return a <= now_min < b if a < b else (now_min >= a or now_min < b)


FIXED_NOW: int | None = None     # tests pin the clock (tests/conftest.py) so they pass at night too


def now_minutes(override: str | None = None) -> int:
    """Minutes after midnight in Mumbai, or the demo's pretend time."""
    o = parse(override)
    if o is not None:
        return o
    if FIXED_NOW is not None:
        return FIXED_NOW
    n = datetime.now(IST)
    return n.hour * 60 + n.minute


def _h12(m: int) -> tuple[int, int]:
    h = (m // 60) % 12
    return (h or 12), m % 60


def say_time(t: str, lang: str) -> str:
    """'23:00' -> 'raat 11 baje' / 'रात्री 11 वाजता' / '11 pm'."""
    m = parse(t)
    if m is None:
        return t
    h, mm = _h12(m)
    hr = m // 60
    clock = f"{h}:{mm:02d}" if mm else f"{h}"
    if lang == "en":
        return f"{clock} {'am' if hr < 12 else 'pm'}"
    if lang == "mr":
        part = "रात्री" if hr >= 20 or hr < 4 else "पहाटे" if hr < 6 else "सकाळी" if hr < 12 else "दुपारी" if hr < 17 else "संध्याकाळी"
        return f"{part} {clock} वाजता"
    part = ("raat", "रात") if hr >= 20 or hr < 4 else ("subah", "सुबह") if hr < 12 else ("dopahar", "दोपहर") if hr < 17 else ("shaam", "शाम")
    return f"{part[0]} {clock} baje"


def say_time_dev(t: str) -> str:
    """Hindi in Devanagari (the voice reads Devanagari best)."""
    m = parse(t)
    if m is None:
        return t
    h, mm = _h12(m)
    hr = m // 60
    part = "रात" if hr >= 20 or hr < 4 else "सुबह" if hr < 12 else "दोपहर" if hr < 17 else "शाम"
    return f"{part} {h}{':' + format(mm, '02d') if mm else ''} बजे"


def label(closed) -> str:
    """Short English label for the customer's screen: 'Closed 11 pm – 6 am'."""
    c = valid(closed)
    return f"Closed {say_time(c['from'], 'en')} – {say_time(c['to'], 'en')}" if c else ""


# ------------------------------------------------------------------ reading it from the customer's words

_NUM = {
    1: ("1", "one", "ek", "एक"), 2: ("2", "two", "do", "दो", "दोन"), 3: ("3", "three", "teen", "तीन"),
    4: ("4", "four", "char", "chaar", "चार"), 5: ("5", "five", "paanch", "panch", "पांच", "पाँच", "पाच"),
    6: ("6", "six", "chhe", "chhah", "chah", "che", "छह", "छः", "छे", "सहा"), 7: ("7", "seven", "saat", "सात"),
    8: ("8", "eight", "aath", "आठ"), 9: ("9", "nine", "nau", "नौ", "नऊ"), 10: ("10", "ten", "das", "दस", "दहा"),
    11: ("11", "eleven", "gyarah", "gyaarah", "gyara", "ग्यारह", "अकरा"), 12: ("12", "twelve", "barah", "baarah", "bara", "बारह", "बारा"),
}
_CUE = ("baje", "bje", "बजे", "वाजता", "वाजल्यानंतर", "pm", "am", "clock", "raat", "रात", "रात्री", "night", "subah", "सुबह",
        "सकाळी", "morning", "midnight", "shaam", "शाम", "संध्याकाळी")


_PM = ("raat", "rat", "pm", "night", "shaam", "sham", "evening", "dopahar", "dupahar", "afternoon", "दोपहर", "दुपार", "रात", "रात्री", "शाम", "संध्याकाळ", "sanj")
_AM = ("subah", "subeh", "am", "morning", "सुबह", "सकाळ", "sakal", "savere", "सवेरे")


def said_in(closed, source: str) -> bool:
    """The customer actually said these times: a time word ("baje", "raat", "pm"...) and
    each hour, as a digit or a number word (11 or 23 -> '11', 'gyarah', 'ग्यारह')."""
    c = valid(closed)
    if not c:
        return False
    ws = words(source)
    toks = set(ws) | {t for w in ws for t in re.findall(r"\d+", w)}
    if not any(w.startswith(_CUE) for w in ws):
        return False
    pm = any(w.startswith(_PM) for w in ws)
    am = any(w.startswith(_AM) for w in ws)
    start, used = parse(c["from"]), set()
    for end, t in (("from", c["from"]), ("to", c["to"])):
        m = parse(t)
        h24, h12 = m // 60, _h12(m)[0]
        forms = {str(h24), f"{h24:02d}"} | set(_NUM.get(h12, ()))
        if m == 0:
            forms |= {"midnight", "aadhi"}
        first = max(used) + 1 if used else 0          # the end hour is said after the start hour
        pos = [i for i, w in enumerate(ws) if (w in forms or set(re.findall(r"\d+", w)) & forms) and i >= first]
        if not pos:
            if end == "to" and t == "06:00" and (start >= 18 * 60 or start <= 3 * 60):
                continue        # "raat 11 / 12 baje ke baad band": the prompt's default end for a night closing
            return False
        if h24 >= 13 and str(h24) in toks:
            continue            # said as a 24-hour time ("23:00")
        # The am/pm word said with THIS hour ("raat 11", "subah 6", "11 pm") must match.
        i = pos[0]
        used.add(i)
        near = ws[max(first, i - 3):i] + ws[i + 1:i + 3]     # the start's "raat" isn't the end's
        if h12 == 12 and any(w.startswith(("raat", "रात", "night", "midnight")) for w in near) and m != 0:
            return False        # "raat 12" is midnight, not noon
        n_pm = any(w.startswith(_PM) for w in near)
        n_am = any(w.startswith(_AM) for w in near)
        if n_pm and not n_am and not (h24 >= 12 or m == 0):
            return False
        if n_am and not n_pm and h24 >= 12:
            return False
        if not (n_pm or n_am) and end == "from":
            if h24 >= 13 and not pm:
                return False
            if h24 < 12 and pm and not am:
                return False
        if not (n_pm or n_am) and end == "to" and (m - start) % 1440 > 12 * 60:
            return False        # "raat 11 se 6 tak": no am/pm said for 6, so not 6 pm (a 19-hour closing)
    return True

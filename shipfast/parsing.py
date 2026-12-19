"""T1-T3: parsing helpers. Rules: TASKS.md and DATASET.md.

Every function returns a value, returns None for an empty input, or raises ValueError.
It never returns a guess.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation

# --------------------------------------------------------------------------- T1: money

_EMPTY_WORDS = {"-", "n/a", "na", "null", "none"}
# whitespace (incl. U+00A0, U+202F, U+2009), the dollar sign and the currency tokens
_STRIP_RE = re.compile(r"\s+|\$|so'm|som|UZS|USD|KZT", re.IGNORECASE)
_TWO_PLACES = Decimal("0.01")


def _is_empty_text(text: str) -> bool:
    return text.strip() == "" or text.strip().lower() in _EMPTY_WORDS


def _valid_grouping(int_part: str, sep: str) -> bool:
    """First group 1-3 digits, every later group exactly 3 digits."""
    groups = int_part.split(sep)
    if not (1 <= len(groups[0]) <= 3) or not groups[0].isdigit():
        return False
    return all(len(g) == 3 and g.isdigit() for g in groups[1:])


def parse_amount(value) -> Decimal | None:
    """T1. A money string (or int/Decimal) -> Decimal with exactly 2 decimals, None if empty, ValueError if invalid."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"bad amount: {value!r}")
    if isinstance(value, (int, Decimal)):
        try:
            number = Decimal(value)
            if not number.is_finite():
                raise ValueError(f"bad amount: {value!r}")
            result = number.quantize(_TWO_PLACES)
        except InvalidOperation:
            raise ValueError(f"bad amount: {value!r}") from None
        if result != number:  # more than 2 decimals
            raise ValueError(f"bad amount: {value!r}")
        return result
    if not isinstance(value, str):
        raise ValueError(f"bad amount: {value!r}")

    if _is_empty_text(value):
        return None

    text = _STRIP_RE.sub("", value)
    negative = text.startswith("-")
    if negative:
        text = text[1:]
    if not text or not re.fullmatch(r"[0-9.,]+", text):
        raise ValueError(f"bad amount: {value!r}")

    has_dot, has_comma = "." in text, "," in text
    if has_dot and has_comma:
        # the separator that comes last is the decimal one
        dec = "." if text.rfind(".") > text.rfind(",") else ","
        thousands = "," if dec == "." else "."
        int_part, _, frac = text.rpartition(dec)
        if not (1 <= len(frac) <= 2) or not _valid_grouping(int_part, thousands):
            raise ValueError(f"bad amount: {value!r}")
        int_digits = int_part.replace(thousands, "")
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        if text.count(sep) == 1:
            int_part, frac = text.split(sep)
            if len(frac) in (1, 2):                     # decimal separator
                if not int_part.isdigit():
                    raise ValueError(f"bad amount: {value!r}")
                int_digits = int_part
            elif len(frac) == 3:                        # thousands separator
                if not _valid_grouping(text, sep):
                    raise ValueError(f"bad amount: {value!r}")
                int_digits, frac = int_part + frac, ""
            else:
                raise ValueError(f"bad amount: {value!r}")
        else:                                           # appears more than once: thousands separator
            if not _valid_grouping(text, sep):
                raise ValueError(f"bad amount: {value!r}")
            int_digits, frac = text.replace(sep, ""), ""
    else:
        int_digits, frac = text, ""

    if not int_digits.isdigit() or len(frac) > 2 or (frac and not frac.isdigit()):
        raise ValueError(f"bad amount: {value!r}")
    result = Decimal(f"{int_digits}.{frac.ljust(2, '0')}")
    return -result if negative else result


# --------------------------------------------------------------------------- T2: datetimes

_TASHKENT = dt.timedelta(hours=5)
_EPOCH = dt.datetime(1970, 1, 1)

_ISO_RE = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:\d{2})?", re.ASCII)
_DOT_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})(?::(\d{2}))?", re.ASCII)
_US_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4}) (\d{2}):(\d{2})(?::(\d{2}))?", re.ASCII)
_EPOCH_RE = re.compile(r"\d{9,11}", re.ASCII)

_ISO_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})", re.ASCII)
_DOT_DATE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})", re.ASCII)
_US_DATE_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})", re.ASCII)


def _build(year, month, day, hour, minute, second) -> dt.datetime:
    return dt.datetime(int(year), int(month), int(day), int(hour), int(minute), int(second or 0))


def parse_datetime(value) -> dt.datetime | None:
    """T2. Any supported timestamp -> NAIVE datetime in Tashkent local time (UTC+5). None if empty."""
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            return value
        return value.astimezone(dt.timezone.utc).replace(tzinfo=None) + _TASHKENT
    if isinstance(value, bool):
        raise ValueError(f"bad datetime: {value!r}")
    if isinstance(value, int):
        value = str(value)
    if not isinstance(value, str):
        raise ValueError(f"bad datetime: {value!r}")
    text = value.strip()
    if not text:
        return None

    try:
        if _EPOCH_RE.fullmatch(text):
            return _EPOCH + dt.timedelta(seconds=int(text)) + _TASHKENT

        m = _ISO_RE.fullmatch(text)
        if m:
            y, mo, d, h, mi, s, tz = m.groups()
            naive = _build(y, mo, d, h, mi, s)
            if tz is None:
                return naive                                  # already Tashkent time
            if tz == "Z":
                offset = dt.timedelta(0)
            else:
                sign = -1 if tz[0] == "-" else 1
                hours, minutes = int(tz[1:3]), int(tz[4:6])
                if minutes > 59 or hours > 23:
                    raise ValueError("bad offset")
                offset = sign * dt.timedelta(hours=hours, minutes=minutes)
            return naive - offset + _TASHKENT                 # to UTC, then to Tashkent

        m = _DOT_RE.fullmatch(text)
        if m:
            d, mo, y, h, mi, s = m.groups()
            return _build(y, mo, d, h, mi, s)

        m = _US_RE.fullmatch(text)
        if m:
            mo, d, y, h, mi, s = m.groups()
            return _build(y, mo, d, h, mi, s)
    except (ValueError, OverflowError):
        raise ValueError(f"bad datetime: {value!r}") from None
    raise ValueError(f"bad datetime: {value!r}")


def parse_date(value) -> dt.date | None:
    """T2. YYYY-MM-DD, DD.MM.YYYY or MM/DD/YYYY -> date. None if empty."""
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if not isinstance(value, str):
        raise ValueError(f"bad date: {value!r}")
    text = value.strip()
    if not text:
        return None
    try:
        m = _ISO_DATE_RE.fullmatch(text)
        if m:
            y, mo, d = m.groups()
            return dt.date(int(y), int(mo), int(d))
        m = _DOT_DATE_RE.fullmatch(text)
        if m:
            d, mo, y = m.groups()
            return dt.date(int(y), int(mo), int(d))
        m = _US_DATE_RE.fullmatch(text)
        if m:
            mo, d, y = m.groups()
            return dt.date(int(y), int(mo), int(d))
    except ValueError:
        raise ValueError(f"bad date: {value!r}") from None
    raise ValueError(f"bad date: {value!r}")


# --------------------------------------------------------------------------- T3: weight and phone

_WEIGHT_RE = re.compile(r"([0-9]+(?:[.,][0-9]+)?)\s*(kg|g)?", re.IGNORECASE | re.ASCII)


def parse_weight(value) -> float | None:
    """T3. '1.5', '1,5', '2.25 kg', '1500g' -> kilograms rounded to 3 decimals. None if empty."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"bad weight: {value!r}")
    if isinstance(value, (int, float)):
        value = str(value)
    if not isinstance(value, str):
        raise ValueError(f"bad weight: {value!r}")
    text = value.strip()
    if not text:
        return None
    m = _WEIGHT_RE.fullmatch(text)
    if not m:
        raise ValueError(f"bad weight: {value!r}")
    number = float(m.group(1).replace(",", "."))
    unit = (m.group(2) or "kg").lower()
    if unit == "g":
        number /= 1000
    return round(number, 3)


def normalize_phone(value) -> str | None:
    """T3. Any Uzbek phone spelling -> '+998XXXXXXXXX', or None if it isn't a valid Uzbek number."""
    if value is None:
        return None
    digits = re.sub(r"[^0-9]", "", str(value))
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 10 and digits.startswith("8"):
        return "+998" + digits[-9:]
    return None

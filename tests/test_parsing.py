import datetime as dt
from decimal import Decimal

import pytest

from shipfast.parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight


@pytest.mark.parametrize("text, expected", [
    ("125 000", "125000.00"),
    ("1,250.50", "1250.50"),
    ("1.250,50", "1250.50"),
    ("1 250,50", "1250.50"),
    ("$12.50", "12.50"),
    ("98 000 so'm", "98000.00"),
    ("12,5", "12.50"),
    ("12,50", "12.50"),
    ("125,000", "125000.00"),
    ("1.250.000", "1250000.00"),
    ("-12.50", "-12.50"),
    ("5 USD", "5.00"),
    ("1\u00a0250", "1250.00"),
    ("1\u202f250", "1250.00"),
])
def test_amount_values(text, expected):
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text", [None, "", "  ", "-", "n/a", "N/A", "na", "NULL", "None"])
def test_amount_empty(text):
    assert parse_amount(text) is None


@pytest.mark.parametrize("text", ["abc", "12.5000", "1.25.000", "1,2,3", "$", "1234,567", "1.2,50", "12,", "--5"])
def test_amount_invalid(text):
    with pytest.raises(ValueError):
        parse_amount(text)


def test_amount_numbers():
    assert parse_amount(5) == Decimal("5.00")
    assert parse_amount(Decimal("7.5")) == Decimal("7.50")
    assert str(parse_amount("1 250,5")) == "1250.50"      # exactly 2 decimals
    with pytest.raises(ValueError):
        parse_amount(Decimal("1.234"))


@pytest.mark.parametrize("text, expected", [
    ("2026-11-03 14:22", dt.datetime(2026, 11, 3, 14, 22)),
    ("2026-11-03T14:22:05", dt.datetime(2026, 11, 3, 14, 22, 5)),
    ("03.11.2026 14:22", dt.datetime(2026, 11, 3, 14, 22)),
    ("11/03/2026 14:22:05", dt.datetime(2026, 11, 3, 14, 22, 5)),
    ("2026-11-03T09:22:05Z", dt.datetime(2026, 11, 3, 14, 22, 5)),
    ("2026-11-03T09:22:05+03:00", dt.datetime(2026, 11, 3, 11, 22, 5)),
    ("2026-11-03T09:22:05+05:00", dt.datetime(2026, 11, 3, 9, 22, 5)),
    ("  2026-11-03 14:22  ", dt.datetime(2026, 11, 3, 14, 22)),
    ("1795879181", dt.datetime(2026, 11, 28, 20, 19, 41)),
])
def test_datetime_values(text, expected):
    result = parse_datetime(text)
    assert result == expected and result.tzinfo is None


@pytest.mark.parametrize("text", ["2026-11-03", "31.11.2026 10:00", "abc", "2026-13-01 10:00", "20261103"])
def test_datetime_invalid(text):
    with pytest.raises(ValueError):
        parse_datetime(text)


def test_datetime_empty():
    assert parse_datetime(None) is None and parse_datetime("  ") is None


def test_date():
    assert parse_date("2026-11-05") == dt.date(2026, 11, 5)
    assert parse_date("05.11.2026") == dt.date(2026, 11, 5)
    assert parse_date("11/05/2026") == dt.date(2026, 11, 5)
    assert parse_date("") is None
    for bad in ["2026-11-05 10:00", "31.11.2026", "x"]:
        with pytest.raises(ValueError):
            parse_date(bad)


@pytest.mark.parametrize("text, expected", [("1.5", 1.5), ("1,5", 1.5), ("2.25 kg", 2.25), ("1500g", 1.5),
                                            ("0.7KG", 0.7), ("1500 G", 1.5), ("1234.5678", 1234.568)])
def test_weight(text, expected):
    assert parse_weight(text) == expected


def test_weight_empty_and_invalid():
    assert parse_weight("") is None
    for bad in ["abc", "1.5 lb", "kg", "1.2.3"]:
        with pytest.raises(ValueError):
            parse_weight(bad)


@pytest.mark.parametrize("text, expected", [
    ("+998 90 123 45 67", "+998901234567"), ("90-123-45-67", "+998901234567"),
    ("8 90 123-45-67", "+998901234567"), ("(93) 883 1834", "+998938831834"),
    ("998904086339", "+998904086339"), ("n/a", None), ("", None), (None, None), ("12345", None),
])
def test_phone(text, expected):
    assert normalize_phone(text) == expected




import datetime as dt
from decimal import Decimal

import pandas as pd

from shipfast.cleaning import clean_shipments

CARRIERS = [{"code": "SWF", "name": "Swift", "active": True}, {"code": "ORZ", "name": "Orzu", "active": False}]
CITIES = {"Tashkent": ["toshkent", "ташкент"], "Bukhara": ["buxoro"]}
COLS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at",
        "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]


def row(**kw):
    base = dict(shipment_id="SF-1", customer_phone="90-123-45-67", carrier_code=" swf ", origin_city="TOSHKENT",
                dest_city=" Bukhara ", created_at="03.11.2026 10:00", promised_date="2026-11-05",
                weight_kg="1500g", cost="1 250,50", currency=" uzs ", status=" In-Transit ",
                updated_at="2026-11-03 12:00:00")
    base.update(kw)
    return base


def run(*rows):
    return clean_shipments(pd.DataFrame(list(rows), columns=COLS, dtype=str), CARRIERS, CITIES)


def test_normal_row():
    clean, rejects = run(row())
    assert list(clean.columns) == COLS and len(rejects) == 0
    r = clean.iloc[0]
    assert (r.shipment_id, r.customer_phone, r.carrier_code) == ("SF-1", "+998901234567", "SWF")
    assert (r.origin_city, r.dest_city, r.currency, r.status) == ("Tashkent", "Bukhara", "UZS", "in_transit")
    assert r.created_at == dt.datetime(2026, 11, 3, 10, 0) and r.promised_date == dt.date(2026, 11, 5)
    assert r.weight_kg == 1.5 and r.cost == Decimal("1250.50")


def test_invalid_phone_is_none_and_not_rejected():
    clean, rejects = run(row(customer_phone="n/a"))
    assert clean.iloc[0].customer_phone is None and len(rejects) == 0


def test_missing_id_and_row_numbers():
    clean, rejects = run(row(), row(shipment_id="  "), row(shipment_id="SF-2", cost="x"))
    assert rejects.to_dict("records") == [{"row": 2, "shipment_id": "", "reason": "MISSING_ID"},
                                          {"row": 3, "shipment_id": "SF-2", "reason": "BAD_COST"}]
    assert list(clean.shipment_id) == ["SF-1"]


def test_latest_version_wins_and_tie_goes_to_later_row():
    clean, rejects = run(row(status="created", updated_at="2026-11-03 12:00:00"),
                         row(status="delivered", updated_at="2026-11-04 12:00:00"),
                         row(status="lost", updated_at="2026-11-01 12:00:00"))
    assert list(clean.status) == ["delivered"] and len(rejects) == 0
    clean, _ = run(row(status="created"), row(status="lost"))          # same updated_at: later row wins
    assert list(clean.status) == ["lost"]


def test_invalid_latest_version_rejects_the_shipment():
    clean, rejects = run(row(), row(cost="0", updated_at="2026-11-04 12:00:00"))
    assert len(clean) == 0 and rejects.to_dict("records") == [{"row": 2, "shipment_id": "SF-1", "reason": "BAD_COST"}]


def test_reason_order():
    cases = [
        (dict(created_at="", weight_kg="x", cost="x", carrier_code="?", origin_city="?", status="?"), "BAD_DATE"),
        (dict(promised_date="31.11.2026", weight_kg="x"), "BAD_DATE"),
        (dict(weight_kg="0", cost="x", carrier_code="?"), "BAD_WEIGHT"),
        (dict(weight_kg="", cost="x"), "BAD_WEIGHT"),
        (dict(cost="-5", carrier_code="?"), "BAD_COST"),
        (dict(carrier_code="XXX", origin_city="?", status="?"), "UNKNOWN_CARRIER"),
        (dict(dest_city="nowhere", status="?"), "UNKNOWN_CITY"),
        (dict(status="teleported"), "BAD_STATUS"),
    ]
    for changes, reason in cases:
        _, rejects = run(row(**changes))
        assert list(rejects.reason) == [reason], (changes, reason)


def test_empty_promised_date_is_fine_and_status_spellings():
    clean, _ = run(row(promised_date=""), row(shipment_id="SF-2", status="Canceled"),
                   row(shipment_id="SF-3", status="IN TRANSIT"))
    assert clean.iloc[0].promised_date is None
    assert list(clean.status) == ["in_transit", "cancelled", "in_transit"]


def test_sorted_by_id_and_cyrillic_city():
    clean, _ = run(row(shipment_id="SF-2", origin_city="ТАШКЕНТ"), row(shipment_id="SF-1"))
    assert list(clean.shipment_id) == ["SF-1", "SF-2"] and clean.iloc[1].origin_city == "Tashkent"

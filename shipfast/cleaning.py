"""T4: shipment cleaning."""
from __future__ import annotations

import datetime as dt
import json
import pathlib

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight  # noqa: F401

CLEAN_COLUMNS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at",
                 "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = pathlib.Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


_VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}
REJECT_COLUMNS = ["row", "shipment_id", "reason"]


def normalize_status(value) -> str:
    """Trim, lower-case, '-' and ' ' -> '_', 'canceled' -> 'cancelled'."""
    s = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    return s.replace("canceled", "cancelled")


def _city_lookup(cities: dict) -> dict:
    """casefolded name or alias -> canonical name."""
    lookup: dict[str, str] = {}
    for canonical in cities:
        lookup.setdefault(canonical.strip().casefold(), canonical)
    for canonical, aliases in cities.items():
        for alias in aliases:
            lookup.setdefault(alias.strip().casefold(), canonical)
    return lookup


def _updated_key(text):
    """Sort key of an updated_at value (always valid, but never crash on a bad one)."""
    try:
        return parse_datetime(text) or dt.datetime.min
    except ValueError:
        return dt.datetime.min


def clean_shipments(raw: pd.DataFrame, carriers: list[dict], cities: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """T4. Returns (clean, rejects). See TASKS.md for the exact rules, columns and order."""
    carrier_codes = {str(c["code"]) for c in carriers}
    city_of = _city_lookup(cities)

    rejects: list[tuple[int, str, str]] = []
    latest: dict[str, tuple] = {}          # trimmed id -> (updated_at, row number, record)

    # Step 1 and 2: missing id, then keep the latest version of every id
    for n, rec in enumerate(raw.to_dict("records"), start=1):
        sid = str(rec.get("shipment_id", "")).strip()
        if not sid:
            rejects.append((n, "", "MISSING_ID"))
            continue
        key = _updated_key(rec.get("updated_at", ""))
        best = latest.get(sid)
        # greatest updated_at wins; on a tie the later row wins
        if best is None or key >= best[0]:
            latest[sid] = (key, n, rec)

    # Step 3: validate the kept rows
    clean_rows = []
    for sid, (updated, n, rec) in latest.items():
        reason = None

        created = promised = None
        try:
            created = parse_datetime(rec.get("created_at"))
            if created is None:
                reason = "BAD_DATE"
            else:
                promised = parse_date(rec.get("promised_date"))
        except ValueError:
            reason = "BAD_DATE"

        weight = cost = None
        if reason is None:
            try:
                weight = parse_weight(rec.get("weight_kg"))
                if weight is None or weight <= 0:
                    reason = "BAD_WEIGHT"
            except ValueError:
                reason = "BAD_WEIGHT"
        if reason is None:
            try:
                cost = parse_amount(rec.get("cost"))
                if cost is None or cost <= 0:
                    reason = "BAD_COST"
            except ValueError:
                reason = "BAD_COST"

        carrier = str(rec.get("carrier_code", "")).strip().upper()
        if reason is None and carrier not in carrier_codes:
            reason = "UNKNOWN_CARRIER"

        origin = city_of.get(str(rec.get("origin_city", "")).strip().casefold())
        dest = city_of.get(str(rec.get("dest_city", "")).strip().casefold())
        if reason is None and (origin is None or dest is None):
            reason = "UNKNOWN_CITY"

        status = normalize_status(rec.get("status", ""))
        if reason is None and status not in _VALID_STATUSES:
            reason = "BAD_STATUS"

        if reason is not None:
            rejects.append((n, sid, reason))
            continue

        clean_rows.append({
            "shipment_id": sid,
            "customer_phone": normalize_phone(rec.get("customer_phone")),
            "carrier_code": carrier,
            "origin_city": origin,
            "dest_city": dest,
            "created_at": created,
            "promised_date": promised,
            "weight_kg": weight,
            "cost": cost,
            "currency": str(rec.get("currency", "")).strip().upper(),
            "status": status,
            "updated_at": updated,
        })

    clean_rows.sort(key=lambda r: r["shipment_id"])
    clean = pd.DataFrame({
        "shipment_id": pd.Series([r["shipment_id"] for r in clean_rows], dtype=object),
        "customer_phone": pd.Series([r["customer_phone"] for r in clean_rows], dtype=object),
        "carrier_code": pd.Series([r["carrier_code"] for r in clean_rows], dtype=object),
        "origin_city": pd.Series([r["origin_city"] for r in clean_rows], dtype=object),
        "dest_city": pd.Series([r["dest_city"] for r in clean_rows], dtype=object),
        "created_at": pd.Series([r["created_at"] for r in clean_rows], dtype="datetime64[us]"),
        "promised_date": pd.Series([r["promised_date"] for r in clean_rows], dtype=object),
        "weight_kg": pd.Series([r["weight_kg"] for r in clean_rows], dtype="float64"),
        "cost": pd.Series([r["cost"] for r in clean_rows], dtype=object),
        "currency": pd.Series([r["currency"] for r in clean_rows], dtype=object),
        "status": pd.Series([r["status"] for r in clean_rows], dtype=object),
        "updated_at": pd.Series([r["updated_at"] for r in clean_rows], dtype="datetime64[us]"),
    })[CLEAN_COLUMNS]

    rejects.sort(key=lambda r: r[0])
    rejects_df = pd.DataFrame({
        "row": pd.Series([r[0] for r in rejects], dtype="int64"),
        "shipment_id": pd.Series([r[1] for r in rejects], dtype=object),
        "reason": pd.Series([r[2] for r in rejects], dtype=object),
    })[REJECT_COLUMNS]
    return clean, rejects_df

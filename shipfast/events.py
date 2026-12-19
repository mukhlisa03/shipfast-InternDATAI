"""T5-T6: tracking events and delivery metrics."""
from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import parse_datetime

EVENT_COLUMNS = ["event_id", "shipment_id", "type", "ts"]


def _nonempty(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    """T5. Read every *.jsonl file in folder -> (events DataFrame, stats dict)."""
    files = sorted(p for p in pathlib.Path(folder).glob("*.jsonl") if p.is_file())
    stats = {"files": len(files), "lines": 0, "bad_lines": 0, "duplicates": 0, "events": 0}
    seen: set[str] = set()
    rows: list[tuple] = []

    for path in files:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.strip():
                    continue                                # blank lines are skipped, not counted
                stats["lines"] += 1
                try:
                    obj = json.loads(line)
                    if not isinstance(obj, dict):
                        raise ValueError("not an object")
                    values = [obj.get(k) for k in EVENT_COLUMNS]
                    if not all(_nonempty(v) for v in values):
                        raise ValueError("missing or empty field")
                    ts = parse_datetime(obj["ts"])
                    if ts is None:
                        raise ValueError("empty ts")
                except (ValueError, RecursionError):        # json errors are ValueError too
                    stats["bad_lines"] += 1
                    continue
                event_id = obj["event_id"]
                if event_id in seen:
                    stats["duplicates"] += 1                # keep the first occurrence only
                    continue
                seen.add(event_id)
                rows.append((event_id, obj["shipment_id"], obj["type"], ts))

    events = pd.DataFrame({
        "event_id": pd.Series([r[0] for r in rows], dtype=object),
        "shipment_id": pd.Series([r[1] for r in rows], dtype=object),
        "type": pd.Series([r[2] for r in rows], dtype=object),
        "ts": pd.Series([r[3] for r in rows], dtype="datetime64[us]"),
    })[EVENT_COLUMNS]
    events = events.sort_values(["ts", "event_id"], kind="mergesort").reset_index(drop=True)
    stats["events"] = len(events)
    return events, stats


def _none_if_missing(value):
    return None if value is None or pd.isna(value) else value


def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """T6. One row per clean shipment: shipment_id, delivered_at, transit_hours, on_time."""
    shipments = clean[["shipment_id", "created_at"]].copy()
    shipments["created_at"] = pd.to_datetime(shipments["created_at"])

    # earliest `delivered` event that is not before created_at
    delivered = events[events["type"] == "delivered"][["shipment_id", "ts"]].copy()
    delivered["ts"] = pd.to_datetime(delivered["ts"])
    joined = delivered.merge(shipments, on="shipment_id", how="inner")
    joined = joined[joined["ts"] >= joined["created_at"]]
    first = joined.groupby("shipment_id")["ts"].min().to_dict()

    out = []
    for sid, created, status, promised in zip(clean["shipment_id"], shipments["created_at"],
                                              clean["status"], clean["promised_date"]):
        delivered_at = None
        if status != "cancelled" and sid in first:
            delivered_at = first[sid].to_pydatetime()
        transit = on_time = None
        if delivered_at is not None:
            transit = round((delivered_at - created.to_pydatetime()).total_seconds() / 3600, 2)
            promised = _none_if_missing(promised)
            if promised is not None:
                if hasattr(promised, "date") and callable(promised.date):
                    promised = promised.date()
                on_time = bool(delivered_at.date() <= promised)
        out.append((sid, delivered_at, transit, on_time))

    out.sort(key=lambda r: r[0])
    return pd.DataFrame({
        "shipment_id": pd.Series([r[0] for r in out], dtype=object),
        "delivered_at": pd.Series([r[1] for r in out], dtype=object),
        "transit_hours": pd.Series([r[2] for r in out], dtype=object),
        "on_time": pd.Series([r[3] for r in out], dtype=object),
    })

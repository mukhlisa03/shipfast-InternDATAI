"""T10: the pipeline.

    python -m shipfast.main --data data --out out --api-url http://localhost:8000 --api-key dev-key [--dsn ...]
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from .api import ApiClient, ApiError
from .cleaning import clean_shipments, load_reference, read_shipments
from .events import delivery_metrics, read_events
from .report import carrier_report


def _text(value, fmt=None) -> str:
    """CSV cell: empty for None/NaN, otherwise formatted."""
    if value is None or (not isinstance(value, (str, bool)) and pd.isna(value)):
        return ""
    return fmt(value) if fmt else str(value)


def _write_csv(path: pathlib.Path, header: list[str], rows) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _dt(v) -> str:
    return pd.Timestamp(v).strftime("%Y-%m-%d %H:%M:%S")


def _date(v) -> str:
    return pd.Timestamp(v).strftime("%Y-%m-%d")


def _prefetch(client: ApiClient, clean: pd.DataFrame) -> list:
    """Download the customers and the rates for every needed day at the same time (saves waiting)."""
    days = sorted({ts.date() for ts, st in zip(pd.to_datetime(clean["created_at"]), clean["status"])
                   if st != "cancelled"})
    with ThreadPoolExecutor(max_workers=8) as pool:
        customers = pool.submit(client.get_all_customers)
        for future in [pool.submit(client.get_rates, d) for d in days]:
            try:
                future.result()
            except ApiError:
                pass                      # the report asks again later and reports the error properly
        return customers.result()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--api-url", required=True)
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--dsn", help="optional: also load the clean shipments into PostgreSQL")
    a = ap.parse_args(argv)

    data, out = pathlib.Path(a.data), pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    # 1. reference data and shipments -> clean (T4)
    carriers, cities = load_reference(data)
    raw = read_shipments(data / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)

    # 2. events and delivery metrics (T5, T6)
    events, event_stats = read_events(data / "events")
    metrics = delivery_metrics(clean, events)

    # 3 + 4. rates and customers from the API (T7), then the carrier report (T8)
    client = ApiClient(a.api_url, a.api_key)
    customers = _prefetch(client, clean)
    report = carrier_report(clean, metrics, carriers, client.get_rate)

    # 5. optional load into PostgreSQL (T9)
    if a.dsn:
        from .load import load_shipments
        load_shipments(clean, a.dsn)

    # ---- output files
    _write_csv(out / "clean_shipments.csv", list(clean.columns), (
        [r.shipment_id, _text(r.customer_phone), r.carrier_code, r.origin_city, r.dest_city,
         _dt(r.created_at), _text(r.promised_date, _date), f"{r.weight_kg:.3f}", f"{r.cost:.2f}",
         r.currency, r.status, _dt(r.updated_at)]
        for r in clean.itertuples(index=False)))

    _write_csv(out / "rejects.csv", ["row", "shipment_id", "reason"],
               ([int(r.row), r.shipment_id, r.reason] for r in rejects.itertuples(index=False)))

    _write_csv(out / "delivery_metrics.csv", ["shipment_id", "delivered_at", "transit_hours", "on_time"], (
        [r.shipment_id, _text(r.delivered_at, _dt), _text(r.transit_hours, lambda v: f"{v:.2f}"),
         _text(r.on_time, lambda v: "true" if v else "false")]
        for r in metrics.itertuples(index=False)))

    _write_csv(out / "carrier_report.csv", list(report.columns), (
        [r.carrier_code, r.carrier_name, int(r.shipments), int(r.delivered),
         _text(r.on_time_rate, lambda v: f"{v:.4f}"), _text(r.avg_transit_hours, lambda v: f"{v:.2f}"),
         _text(r.revenue_usd, lambda v: f"{v:.2f}")]
        for r in report.itertuples(index=False)))

    by_reason = rejects["reason"].value_counts().to_dict()
    summary = {
        "rows_read": int(len(raw)),
        "clean": int(len(clean)),
        "rejected": int(len(rejects)),
        "rejects_by_reason": {k: int(by_reason[k]) for k in sorted(by_reason)},
        "events": event_stats,
        "customers": len(customers),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""T8: carrier report."""
from __future__ import annotations

import pandas as pd

REPORT_COLUMNS = ["carrier_code", "carrier_name", "shipments", "delivered", "on_time_rate",
                  "avg_transit_hours", "revenue_usd"]


def _to_date(value):
    return value.date() if hasattr(value, "date") and callable(value.date) else value


def carrier_report(clean: pd.DataFrame, metrics: pd.DataFrame, carriers: list[dict], get_rate) -> pd.DataFrame:
    """T8. One row per carrier in carriers.json, sorted by carrier_code. get_rate(date, currency) -> float."""
    # cancelled shipments are excluded from every column
    active = clean[clean["status"] != "cancelled"]
    merged = active.merge(metrics[["shipment_id", "delivered_at", "transit_hours", "on_time"]],
                          on="shipment_id", how="left")
    merged = merged.sort_values("shipment_id", kind="mergesort")

    by_carrier = {code: group for code, group in merged.groupby("carrier_code")}
    rows = []
    for carrier in sorted(carriers, key=lambda c: c["code"]):
        group = by_carrier.get(carrier["code"])
        shipments = delivered = 0
        on_time_rate = avg_hours = None
        revenue = 0.0
        if group is not None and len(group):
            shipments = len(group)
            delivered_mask = group["delivered_at"].notna()
            delivered = int(delivered_mask.sum())

            flags = [v for v in group["on_time"] if v is not None and not pd.isna(v)]
            if flags:
                on_time_rate = round(sum(1 for v in flags if bool(v)) / len(flags), 4)

            hours = [float(h) for h in group["transit_hours"][delivered_mask]
                     if h is not None and not pd.isna(h)]
            if hours:
                avg_hours = round(sum(hours) / len(hours), 2)

            total = 0.0
            for created, cost, currency in zip(group["created_at"], group["cost"], group["currency"]):
                total += float(cost) / get_rate(_to_date(created), currency)
            revenue = round(total, 2)
        rows.append((carrier["code"], carrier["name"], shipments, delivered, on_time_rate, avg_hours, revenue))

    return pd.DataFrame({
        "carrier_code": pd.Series([r[0] for r in rows], dtype=object),
        "carrier_name": pd.Series([r[1] for r in rows], dtype=object),
        "shipments": pd.Series([r[2] for r in rows], dtype="int64"),
        "delivered": pd.Series([r[3] for r in rows], dtype="int64"),
        "on_time_rate": pd.Series([r[4] for r in rows], dtype=object),
        "avg_transit_hours": pd.Series([r[5] for r in rows], dtype=object),
        "revenue_usd": pd.Series([r[6] for r in rows], dtype="float64"),
    })[REPORT_COLUMNS]

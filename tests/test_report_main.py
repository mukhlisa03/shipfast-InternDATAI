import datetime as dt
import json
import pathlib
from decimal import Decimal

import pandas as pd
import pytest

from shipfast.main import main
from shipfast.report import carrier_report

ROOT = pathlib.Path(__file__).resolve().parents[1]
CARRIERS = [{"code": "ORZ", "name": "Orzu"}, {"code": "SWF", "name": "Swift"}, {"code": "AAA", "name": "Empty"}]


def test_carrier_report():
    t = dt.datetime
    clean = pd.DataFrame([
        ("1", "SWF", t(2026, 11, 3, 10), Decimal("1000.00"), "UZS", "delivered"),
        ("2", "SWF", t(2026, 11, 4, 10), Decimal("50.00"), "USD", "delivered"),
        ("3", "SWF", t(2026, 11, 4, 10), Decimal("999.00"), "USD", "cancelled"),   # excluded everywhere
        ("4", "ORZ", t(2026, 11, 4, 10), Decimal("10.00"), "USD", "created"),
    ], columns=["shipment_id", "carrier_code", "created_at", "cost", "currency", "status"])
    metrics = pd.DataFrame({
        "shipment_id": ["1", "2", "3", "4"],
        "delivered_at": [t(2026, 11, 4), t(2026, 11, 6), t(2026, 11, 6), None],
        "transit_hours": [14.0, 38.0, 20.0, None],
        "on_time": [True, False, True, None]}, dtype=object)
    report = carrier_report(clean, metrics, CARRIERS, lambda day, cur: 1.0 if cur == "USD" else 10.0)
    assert list(report.carrier_code) == ["AAA", "ORZ", "SWF"]
    swf = report.set_index("carrier_code").loc["SWF"]
    assert (swf.shipments, swf.delivered, swf.on_time_rate, swf.avg_transit_hours, swf.revenue_usd) == (2, 2, 0.5, 26.0, 150.0)
    orz = report.set_index("carrier_code").loc["ORZ"]
    assert (orz.shipments, orz.delivered, orz.on_time_rate, orz.avg_transit_hours, orz.revenue_usd) == (1, 0, None, None, 10.0)
    aaa = report.set_index("carrier_code").loc["AAA"]
    assert (aaa.shipments, aaa.on_time_rate, aaa.revenue_usd) == (0, None, 0.0)


@pytest.mark.skipif(not (ROOT / "data" / "shipments.csv").exists(), reason="public data not present")
def test_pipeline_on_public_data(tmp_path):
    import threading
    import sys
    sys.path.insert(0, str(ROOT / "mock_api"))
    from server import make_server
    srv = make_server(port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        code = main(["--data", str(ROOT / "data"), "--out", str(tmp_path / "out"),
                     "--api-url", f"http://127.0.0.1:{srv.server_port}", "--api-key", "dev-key"])
    finally:
        srv.shutdown()
    assert code == 0
    summary = json.loads((tmp_path / "out" / "summary.json").read_text())
    assert (summary["rows_read"], summary["clean"], summary["rejected"], summary["customers"]) == (35680, 28068, 1970, 2500)
    assert summary["rejects_by_reason"]["BAD_COST"] == 257
    for name in ["clean_shipments.csv", "rejects.csv", "delivery_metrics.csv", "carrier_report.csv"]:
        assert (tmp_path / "out" / name).exists()

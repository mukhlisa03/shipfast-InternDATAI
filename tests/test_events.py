import datetime as dt
import json

import pandas as pd

from shipfast.events import delivery_metrics, read_events


def write(folder, name, lines):
    (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def ev(i, sid="SF-1", typ="delivered", ts="2026-11-03T10:00:00+05:00"):
    return json.dumps({"event_id": i, "shipment_id": sid, "type": typ, "ts": ts})


def test_read_events(tmp_path):
    write(tmp_path, "2026-11-02.jsonl", [
        ev("E2", ts="2026-11-03T05:00:00Z"), "", "   ", '{"event_id": "E3", "shipment_id": "SF-1"',
        "[1, 2]", json.dumps({"event_id": "E4", "shipment_id": "SF-1", "type": "x"}),
        json.dumps({"event_id": "E5", "shipment_id": "", "type": "x", "ts": "2026-11-03T05:00:00Z"}),
        ev("E6", ts="not a date"), "not json"])
    write(tmp_path, "2026-11-01.jsonl", [ev("E1", ts="2026-11-03T07:00:00+03:00"), ev("E2", typ="in_transit")])
    (tmp_path / "notes.txt").write_text("ignore me")
    events, stats = read_events(tmp_path)
    assert stats == {"files": 2, "lines": 9, "bad_lines": 6, "duplicates": 1, "events": 2}
    # files are read in file-name order: 2026-11-01.jsonl comes first, so its E2 (in_transit) is the one kept
    assert list(events.event_id) == ["E1", "E2"]
    assert events.set_index("event_id").loc["E2", "type"] == "in_transit"
    assert events.ts[0] == dt.datetime(2026, 11, 3, 9, 0) and events.ts[1] == dt.datetime(2026, 11, 3, 10, 0)


def make_clean(rows):
    return pd.DataFrame(rows, columns=["shipment_id", "created_at", "promised_date", "status"])


def make_events(rows):
    return pd.DataFrame(rows, columns=["event_id", "shipment_id", "type", "ts"])


def test_delivery_metrics():
    t = dt.datetime
    clean = make_clean([
        ("A", t(2026, 11, 3, 10), dt.date(2026, 11, 4), "in_transit"),   # delivered event decides
        ("B", t(2026, 11, 3, 10), dt.date(2026, 11, 3), "delivered"),    # late
        ("C", t(2026, 11, 3, 10), dt.date(2026, 11, 9), "cancelled"),    # cancelled -> not delivered
        ("D", t(2026, 11, 3, 10), None, "delivered"),                    # no promise -> on_time None
        ("E", t(2026, 11, 3, 10), dt.date(2026, 11, 9), "created"),      # no events
        ("F", t(2026, 11, 3, 10), dt.date(2026, 11, 9), "delivered"),    # only an event before creation
    ])
    events = make_events([
        ("1", "A", "delivered", t(2026, 11, 4, 9, 30)), ("2", "A", "delivered", t(2026, 11, 6, 9)),
        ("3", "B", "delivered", t(2026, 11, 4, 0, 30)), ("4", "C", "delivered", t(2026, 11, 4)),
        ("5", "D", "delivered", t(2026, 11, 3, 10)), ("6", "F", "delivered", t(2026, 11, 3, 9, 59)),
        ("7", "A", "in_transit", t(2026, 11, 3, 11)), ("8", "Z", "delivered", t(2026, 11, 4)),
    ])
    m = delivery_metrics(clean, events).set_index("shipment_id")
    assert list(m.index) == list("ABCDEF")
    assert m.loc["A", "delivered_at"] == t(2026, 11, 4, 9, 30) and m.loc["A", "transit_hours"] == 23.5
    assert m.loc["A", "on_time"] is True and m.loc["B", "on_time"] is False
    assert m.loc["C", "delivered_at"] is None and m.loc["C", "on_time"] is None
    assert m.loc["D", "transit_hours"] == 0.0 and m.loc["D", "on_time"] is None
    assert m.loc["E", "delivered_at"] is None and m.loc["F", "delivered_at"] is None

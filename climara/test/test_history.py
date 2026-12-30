"""History tests: Recorder parsing, heating derivation, schedule
segments (midnight wrap), stats, mock day shape."""
import asyncio
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import main

BERLIN = ZoneInfo("Europe/Berlin")


@pytest.fixture
def plans():
    return [
        {"weekdays": ["mon", "tue", "wed", "thu", "fri"],
         "slots": [{"start": "00:00", "stop": "09:00", "target": 20},
                   {"start": "09:00", "stop": "22:00", "target": 22},
                   {"start": "22:00", "stop": "00:00", "target": 20}]},
        {"weekdays": ["sat", "sun"],
         "slots": [{"start": "21:30", "stop": "06:30", "target": 19}]},
    ]


@pytest.mark.parametrize(
    ("weekday", "expected"),
    [
        # Weekday plan: three slots, last one wraps to midnight.
        ("mon", [(0, 540, 20), (540, 1320, 22), (1320, 1440, 20)]),
        # Weekend plan: one slot wrapping past midnight splits in two.
        ("sat", [(0, 390, 19), (1290, 1440, 19)]),
    ],
)
def test_schedule_segments_wrap_and_weekday(plans, weekday, expected):
    segments = main.schedule_segments(plans, weekday)
    assert [(s["from"], s["to"], s["target"]) for s in segments] == expected


def test_heating_segments_derived_deadband_and_hvac_action():
    pts = [{"t": 0, "current": 21.0, "target": 22.0, "hvac_action": None},
           {"t": 60, "current": 21.8, "target": 22.0, "hvac_action": None},
           {"t": 120, "current": 23.0, "target": 20.0, "hvac_action": "heating"},
           {"t": 180, "current": 23.0, "target": 20.0, "hvac_action": "idle"}]
    assert main.heating_segments(pts, 240) == [
        {"from": 0, "to": 60}, {"from": 120, "to": 180}]


def test_parse_history_carry_forward_and_humidity_sensor():
    start = datetime(2026, 12, 28, tzinfo=BERLIN)
    raw = [[
        {"entity_id": "climate.wohnzimmer",
         "last_changed": "2026-12-27T22:30:00+00:00", "state": "heat",
         "attributes": {"current_temperature": 21.5, "temperature": 20,
                        "hvac_action": "idle"}},
        {"entity_id": "climate.wohnzimmer",
         "last_changed": "2026-12-28T08:00:00+00:00", "state": "heat",
         "attributes": {"current_temperature": 20.9, "temperature": 22,
                        "hvac_action": "heating"}},
    ], [
        {"entity_id": "sensor.wohnzimmer_luftfeuchtigkeit",
         "last_changed": "2026-12-28T05:00:00+00:00", "state": "47",
         "attributes": {}},
    ]]
    pts = main.parse_ha_history(raw, "climate.wohnzimmer",
                                "sensor.wohnzimmer_luftfeuchtigkeit", None,
                                start, start + timedelta(days=1))
    # 23:30 Berlin previous day seeds midnight; 06:00 humidity; 09:00 temp
    assert [p["t"] for p in pts] == [0, 360, 540]
    assert pts[0]["current"] == 21.5
    assert pts[1]["humidity"] == 47.0
    assert pts[2]["target"] == 22.0
    assert pts[2]["hvac_action"] == "heating"


def test_parse_history_last_updated_not_last_changed_and_seed():
    # Live 0.5.0 bug: attribute-only rows keep an old last_changed;
    # the row time is last_updated. Midnight seed must be the state
    # before midnight, not the first later change copied backwards.
    start = datetime(2026, 12, 29, tzinfo=BERLIN)
    raw = [[
        {"entity_id": "climate.wohnzimmer", "state": "heat",
         "last_changed": "2026-12-20T10:00:00+00:00",
         "last_updated": "2026-12-28T22:40:00+00:00",
         "attributes": {"current_temperature": 23.5, "temperature": 20,
                        "current_humidity": 51, "hvac_action": "idle"}},
        {"entity_id": "climate.wohnzimmer", "state": "heat",
         "last_changed": "2026-12-20T10:00:00+00:00",
         "last_updated": "2026-12-29T02:00:00+00:00",
         "attributes": {"current_temperature": 22.8, "temperature": 20,
                        "current_humidity": 48}},
        {"entity_id": "climate.wohnzimmer", "state": "heat",
         "last_changed": "2026-12-20T10:00:00+00:00",
         "last_updated": "2026-12-29T08:00:00+00:00",
         "attributes": {"current_temperature": 22.4, "temperature": 22,
                        "current_humidity": 45, "hvac_action": "heating"}},
    ]]
    pts = main.parse_ha_history(raw, "climate.wohnzimmer", None, None,
                                start, start + timedelta(days=1))
    assert [p["t"] for p in pts] == [0, 180, 540]
    assert (pts[0]["current"], pts[0]["target"]) == (23.5, 20.0)
    assert pts[1]["current"] == 22.8
    # hvac_action not reported in that row -> not carried stale
    assert pts[1]["hvac_action"] is None
    assert pts[2]["target"] == 22.0


@pytest.fixture
def dense_heating_points():
    return [{"t": t, "current": 21.0, "target": 22.0,
             "hvac_action": "heating" if t % 10 < 6 else "idle"}
            for t in range(61)]


def test_thin_history_points_reduces_dense_series(dense_heating_points):
    assert len(main.thin_history_points(dense_heating_points)) < len(
        dense_heating_points)


def test_heating_segments_merge_gap_bridges_short_pauses(
        dense_heating_points):
    raw = main.heating_segments(dense_heating_points, 61)
    merged = main.heating_segments(dense_heating_points, 61, merge_gap=5)
    assert len(merged) < len(raw)
    assert (sum(x["to"] - x["from"] for x in merged)
            > sum(x["to"] - x["from"] for x in raw))


def test_mock_day_endpoint_shape_and_stats():
    resp = asyncio.run(main.room_history("living_room", "2026-12-28",
                                         "Europe/Berlin"))
    out = json.loads(resp.body)
    assert out["date"] == "2026-12-28"
    assert out["points"]
    assert out["schedule"]
    assert out["points"][0]["t"] == 0
    assert out["stats"]["avg_current"] is not None
    assert out["stats"]["heating_minutes"] >= 0


def test_mock_day_future_date_raises():
    with pytest.raises(main.HTTPException,
                       match="date is in the future") as excinfo:
        asyncio.run(main.room_history("living_room", "2999-01-01",
                                      "Europe/Berlin"))
    assert excinfo.value.status_code == 422

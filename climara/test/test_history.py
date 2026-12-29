"""Useful history tests: Recorder parsing, heating derivation,
schedule segments (midnight wrap), stats, mock day shape."""
import asyncio, os, sys, unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["MOCK_MODE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import main  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")

class ScheduleSegments(unittest.TestCase):
    def test_wrap_and_weekday(self):
        plans = [{"weekdays": ["mon", "tue", "wed", "thu", "fri"],
                  "slots": [{"start": "00:00", "stop": "09:00", "target": 20},
                            {"start": "09:00", "stop": "22:00", "target": 22},
                            {"start": "22:00", "stop": "00:00", "target": 20}]},
                 {"weekdays": ["sat", "sun"],
                  "slots": [{"start": "21:30", "stop": "06:30", "target": 19}]}]
        mon = main.schedule_segments(plans, "mon")
        self.assertEqual([(s["from"], s["to"]) for s in mon],
                         [(0, 540), (540, 1320), (1320, 1440)])
        sat = main.schedule_segments(plans, "sat")
        self.assertEqual([(s["from"], s["to"], s["target"]) for s in sat],
                         [(0, 390, 19), (1290, 1440, 19)])

class Heating(unittest.TestCase):
    def test_derived_deadband_and_hvac_action(self):
        pts = [{"t": 0, "current": 21.0, "target": 22.0, "hvac_action": None},
               {"t": 60, "current": 21.8, "target": 22.0, "hvac_action": None},
               {"t": 120, "current": 23.0, "target": 20.0, "hvac_action": "heating"},
               {"t": 180, "current": 23.0, "target": 20.0, "hvac_action": "idle"}]
        self.assertEqual(main.heating_segments(pts, 240),
                         [{"from": 0, "to": 60}, {"from": 120, "to": 180}])

class ParseHistory(unittest.TestCase):
    def test_carry_forward_and_humidity_sensor(self):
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
                                    "sensor.wohnzimmer_luftfeuchtigkeit",
                                    start, start + timedelta(days=1))
        # 23:30 Berlin previous day seeds midnight; 06:00 humidity; 09:00 temp
        self.assertEqual([p["t"] for p in pts], [0, 360, 540])
        self.assertEqual(pts[0]["current"], 21.5)
        self.assertEqual(pts[1]["humidity"], 47.0)
        self.assertEqual(pts[2]["target"], 22.0)
        self.assertEqual(pts[2]["hvac_action"], "heating")

    def test_last_updated_not_last_changed_and_seed(self):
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
        pts = main.parse_ha_history(raw, "climate.wohnzimmer", None,
                                    start, start + timedelta(days=1))
        self.assertEqual([p["t"] for p in pts], [0, 180, 540])
        self.assertEqual((pts[0]["current"], pts[0]["target"]), (23.5, 20.0))
        self.assertEqual(pts[1]["current"], 22.8)
        # hvac_action not reported in that row -> not carried stale
        self.assertIsNone(pts[1]["hvac_action"])
        self.assertEqual(pts[2]["target"], 22.0)

    def test_thin_and_heating_merge_gap(self):
        pts = [{"t": t, "current": 21.0, "target": 22.0,
                "hvac_action": "heating" if t % 10 < 6 else "idle"}
               for t in range(0, 61)]
        self.assertLess(len(main.thin_history_points(pts)), len(pts))
        raw = main.heating_segments(pts, 61)
        merged = main.heating_segments(pts, 61, merge_gap=5)
        self.assertLess(len(merged), len(raw))
        self.assertGreater(sum(x["to"] - x["from"] for x in merged),
                           sum(x["to"] - x["from"] for x in raw))

class MockDay(unittest.TestCase):
    def test_endpoint_shape_and_stats(self):
        out = asyncio.run(main.room_history("living_room", "2026-12-28",
                                            "Europe/Berlin"))
        self.assertEqual(out["date"], "2026-12-28")
        self.assertTrue(out["points"] and out["schedule"])
        self.assertEqual(out["points"][0]["t"], 0)
        self.assertIsNotNone(out["stats"]["avg_current"])
        self.assertGreaterEqual(out["stats"]["heating_minutes"], 0)
        with self.assertRaises(main.HTTPException):
            asyncio.run(main.room_history("living_room", "2999-01-01",
                                          "Europe/Berlin"))

if __name__ == "__main__":
    unittest.main()

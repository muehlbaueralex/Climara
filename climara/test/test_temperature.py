"""Ist temperature precision: exact sensor value wins over the
climate attribute (some thermostats round that to 0.5), target stays
a 0.5-step setting. Nothing is rounded or invented."""
from app import main


def _sensor(eid, name, state, device_class="temperature"):
    return {"entity_id": eid, "state": state,
            "attributes": {"friendly_name": name,
                           "device_class": device_class}}


STATES = [
    _sensor("sensor.bad_oben_bad_temperatur", "Bad Temperatur", "22.5"),
    _sensor("sensor.bad_bad_temperatur", "Bad Temperatur", "23.1"),
    _sensor("sensor.wohnzimmer_temperatur", "Wohnzimmer Temperatur", "22.1"),
    _sensor("sensor.wohnzimmer_luftfeuchtigkeit",
            "Wohnzimmer Luftfeuchtigkeit", "48", "humidity"),
]


def test_exact_sensor_wins_over_rounded_climate_attribute():
    room = {"name": "Wohnzimmer"}
    climate = {"attributes": {"current_temperature": 22.0}}
    assert main.current_temperature_for(room, climate, STATES) == 22.1


def test_bad_does_not_grab_bad_oben_sensor():
    room = {"name": "Bad"}
    climate = {"attributes": {"current_temperature": 23.0}}
    assert main.current_temperature_for(room, climate, STATES) == 23.1
    oben = {"name": "Bad Oben"}
    assert main.current_temperature_for(oben, climate, STATES) == 22.5


def test_fallback_to_climate_attribute_without_sensor():
    room = {"name": "Büro"}
    climate = {"attributes": {"current_temperature": 21.3}}
    assert main.current_temperature_for(room, climate, STATES) == 21.3


def test_unavailable_sensor_falls_back():
    states = [_sensor("sensor.wohnzimmer_temperatur",
                      "Wohnzimmer Temperatur", "unavailable")]
    room = {"name": "Wohnzimmer"}
    climate = {"attributes": {"current_temperature": 22.0}}
    assert main.current_temperature_for(room, climate, states) == 22.0

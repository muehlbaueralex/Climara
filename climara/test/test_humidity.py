"""Humidity warning: sustained 30 min at >=60 %, yellow, red >=70 %,
shower spike never alarms, clears below 60 %."""
from app import main


def setup_function():
    main.action_state["humidity_since"] = {}


def test_spike_does_not_alarm_then_warns_after_30_min():
    assert main.humidity_warning("bath", 63, now=1000) is None
    assert main.humidity_warning("bath", 65, now=1000 + 29 * 60) is None
    assert main.humidity_warning("bath", 63, now=1000 + 30 * 60) == "warn"


def test_red_at_70_after_sustained():
    main.humidity_warning("bath", 72, now=0)
    assert main.humidity_warning("bath", 72, now=1800) == "alert"
    assert main.humidity_warning("bath", 65, now=1900) == "warn"


def test_dropping_below_60_clears_clock():
    main.humidity_warning("bath", 63, now=0)
    assert main.humidity_warning("bath", 55, now=1700) is None
    assert main.humidity_warning("bath", 63, now=1800) is None
    assert main.humidity_warning("bath", None, now=9999) is None

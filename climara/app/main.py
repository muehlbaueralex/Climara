import asyncio
import copy
import gzip
import hashlib
import json
import math
import os
import random
import re
import time
import unicodedata
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from datetime import date as _date
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
HA_API = os.getenv("HA_API_URL", "http://supervisor/core/api")
HA_WS_URL = os.getenv("HA_WS_URL") or (
    HA_API.replace("http://", "ws://").replace("https://", "wss://")
    .removesuffix("/api") + "/websocket")
TOKEN = os.getenv("SUPERVISOR_TOKEN", "")
OPTIONS_FILE = os.getenv("OPTIONS_FILE", "/data/options.json")
STATE_FILE = Path(os.getenv("STATE_FILE", "/data/climara-state.json"))
BOOST_SECONDS = 3600

DEFAULT_ROOMS = [
    {"id": "living_room", "name": "Living Room", "entity_id": "", "area": "Living Room"},
    {"id": "bedroom", "name": "Bedroom", "entity_id": "", "area": "Bedroom"},
    {"id": "bathroom", "name": "Bathroom", "entity_id": "", "area": "Bathroom"},
    {"id": "bathroom_2", "name": "Bathroom 2", "entity_id": "", "area": "Bathroom 2"},
]

def load_options() -> dict[str, Any]:
    try:
        return json.loads(Path(OPTIONS_FILE).read_text())
    except (OSError, ValueError):
        return {}

OPTS = load_options()
MOCK = bool(OPTS.get("mock_mode", os.getenv("MOCK_MODE") == "1"))
ROOMS_CFG = OPTS.get("rooms") or DEFAULT_ROOMS

mock_state = {
    "living_room": {"current": 22.1, "target": 23.0, "humidity": 44, "state": "heat"},
    "bedroom": {"current": 22.8, "target": 20.0, "humidity": 46, "state": "heat"},
    "bathroom": {"current": 23.2, "target": 22.5, "humidity": 63, "humidity_warning": "warn", "state": "heat"},
    "bathroom_2": {"current": 22.4, "target": 22.5, "humidity": 72, "humidity_warning": "alert", "state": "heat"},
}
action_state = {"active_action": None, "previous_targets": {}, "boost_until": None,
              "away_temperature": 20.0, "humidity_since": {}}
_action_lock = asyncio.Lock()

def load_action_state() -> None:
    try:
        data = json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return
    # Migrate pre-0.4 state: "home" mode = no Away/Boost action active.
    active = data.get("active_action", data.get("mode"))
    if active in {"away", "boost"}:
        action_state["active_action"] = active
    targets = data.get("previous_targets")
    if isinstance(targets, dict):
        action_state["previous_targets"] = {
            str(k): float(v) for k, v in targets.items()
            if isinstance(v, (int, float)) and 16 <= float(v) <= 26
        }
    until = data.get("boost_until")
    action_state["boost_until"] = float(until) if isinstance(until, (int, float)) else None
    if action_state["active_action"] != "boost":
        action_state["boost_until"] = None
    since = data.get("humidity_since")
    if isinstance(since, dict):
        action_state["humidity_since"] = {
            str(k): float(v) for k, v in since.items()
            if isinstance(v, (int, float))}
    away = data.get("away_temperature")
    if isinstance(away, (int, float)) and 16 <= float(away) <= 26:
        action_state["away_temperature"] = float(away)

def save_action_state() -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(STATE_FILE.suffix + ".tmp")
        tmp.write_text(json.dumps(action_state))
        tmp.replace(STATE_FILE)
    except OSError as exc:
        print(f"Climara: could not persist action state: {exc}")

def action_payload() -> dict[str, Any]:
    until = action_state.get("boost_until") if action_state["active_action"] == "boost" else None
    return {
        "active_action": action_state["active_action"],
        "boost_until": until,
        "boost_until_iso": (
            datetime.fromtimestamp(until, UTC).isoformat() if until else None
        ),
        "boost_remaining_seconds": max(0, round(until - time.time())) if until else None,
        "away_temperature": action_state["away_temperature"],
    }

load_action_state()

# Mock Scheduler-Card plans (switch.schedule_* shape plus the structured
# schedule_id/slots the scheduler-component list API provides) so the
# Zeitplan section and slot editing can be verified without Home
# Assistant. bathroom_2 intentionally has none to exercise the honest
# empty state. Edits mutate these dicts, so a mock edit persists across
# GET /api/rooms for the life of the process.
def _mock_schedule(entity_id, schedule_id, name, slots, weekdays=None):
    sc = {"entity_id": entity_id, "schedule_id": schedule_id, "name": name,
          "enabled": True, "state": "on", "next_trigger": None,
          "current_slot": 0, "next_slot": 1 if len(slots) > 1 else 0,
          "slots": slots, "weekdays": weekdays or ["daily"]}
    _mock_refresh(sc)
    return sc

def _mock_refresh(sc: dict) -> None:
    sc["timeslots"] = [f"{s['start']} – {s['stop']}" if s.get("stop") else s["start"]
                       for s in sc["slots"]]
    ns = sc.get("next_slot")
    if isinstance(ns, int) and 0 <= ns < len(sc["slots"]):
        sc["next_time"] = sc["slots"][ns]["start"]
        sc["next_target"] = sc["slots"][ns]["target"]
    cs = sc.get("current_slot")
    if isinstance(cs, int) and 0 <= cs < len(sc["slots"]):
        sc["current_target"] = sc["slots"][cs]["target"]
        sc["current_until"] = sc["slots"][cs].get("stop") or sc.get("next_time")

mock_plans = {
    "living_room": [
        _mock_schedule(
            "switch.schedule_wohnzimmer", "mock01", "Heizplan Wohnzimmer",
            [{"index": 0, "start": "00:00", "stop": "09:00", "target": 18.0},
             {"index": 1, "start": "09:00", "stop": "17:00", "target": 20.0},
             {"index": 2, "start": "17:00", "stop": "22:00", "target": 23.0},
             {"index": 3, "start": "22:00", "stop": "00:00", "target": 18.0}],
            ["mon", "tue", "wed", "thu", "fri"]),
        _mock_schedule(
            "switch.schedule_wohnzimmer_we", "mock04", "Heizplan Wohnzimmer Wochenende",
            [{"index": 0, "start": "00:00", "stop": "10:00", "target": 18.0},
             {"index": 1, "start": "10:00", "stop": "23:00", "target": 23.0},
             {"index": 2, "start": "23:00", "stop": "00:00", "target": 18.0}],
            ["sat", "sun"]),
    ],
    "bedroom": [_mock_schedule(
        "switch.schedule_schlafzimmer", "mock02", "Heizplan Schlafzimmer",
        [{"index": 0, "start": "06:30", "stop": "21:30", "target": 21.5},
         {"index": 1, "start": "21:30", "stop": "06:30", "target": 19.0}])],
    "bathroom": [_mock_schedule(
        "switch.schedule_bad", "mock03", "Heizplan Bad",
        [{"index": 0, "start": "05:30", "stop": "22:00", "target": 24.0},
         {"index": 1, "start": "22:00", "stop": "05:30", "target": 20.0}])],
}
mock_schedules = {rid: plans[0] for rid, plans in mock_plans.items() if plans}

@asynccontextmanager
async def lifespan(_app: FastAPI):
    tasks = [asyncio.create_task(boost_watcher())]
    if not MOCK:
        tasks.append(asyncio.create_task(_ws_loop()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if _client is not None and not _client.is_closed:
            await _client.aclose()


app = FastAPI(title="Climara", docs_url=None, redoc_url=None,
              openapi_url=None, lifespan=lifespan)

class TempIn(BaseModel):
    temperature: float = Field(ge=16, le=26)

class ActionIn(BaseModel):
    action: str

class SlotIn(BaseModel):
    index: int = Field(ge=0)
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    stop: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    target: float = Field(ge=16, le=26)
    schedule_id: str | None = None

class BlockIn(BaseModel):
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    stop: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    target: float = Field(ge=16, le=26)
    schedule_id: str | None = None

class GroupSlotIn(BaseModel):
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    stop: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    target: float = Field(ge=16, le=26)

class GroupIn(BaseModel):
    """Assign `days` to one schedule group with these blocks. With
    schedule_ids it re-days that existing group; without, it creates an
    override group for the chosen days (copy of the given blocks)."""
    days: list[str]
    slots: list[GroupSlotIn]
    schedule_ids: list[str] | None = None

class AwayIn(BaseModel):
    temperature: float = Field(ge=16, le=26)

def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    ascii_only = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")

# One pooled HTTP client for every HA call (keep-alive, split timeouts):
# a fresh AsyncClient per call paid a TCP+TLS-less handshake and pool
# setup on every poll and every room of a global action.
_client: httpx.AsyncClient | None = None


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=3, read=8, write=5, pool=3),
            headers={"Authorization": f"Bearer {TOKEN}"},
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10,
                                keepalive_expiry=60),
        )
    return _client


def _require_token() -> None:
    if not TOKEN:
        raise HTTPException(503, "SUPERVISOR_TOKEN missing")


async def ha_get(path: str, timeout: httpx.Timeout | None = None):
    _require_token()
    kwargs = {"timeout": timeout} if timeout is not None else {}
    r = await _http().get(f"{HA_API}{path}", **kwargs)
    r.raise_for_status()
    return r.json()

async def ha_service(domain: str, service: str, data: dict):
    _require_token()
    r = await _http().post(f"{HA_API}/services/{domain}/{service}", json=data)
    r.raise_for_status()
    return r.json()

async def ha_post(path: str, data: dict) -> httpx.Response:
    """POST to the HA API without raising on HTTP errors, so callers can
    branch on the status code (e.g. scheduler/edit 404 -> service)."""
    _require_token()
    return await _http().post(f"{HA_API}{path}", json=data)

# The scheduler list is an optional add-on API: on the rooms path it gets
# a short timeout and degrades to read-only plans instead of stalling
# the whole payload behind a slow component.
SCHEDULER_TIMEOUT = httpx.Timeout(connect=2, read=2.5, write=2, pool=2)


async def fetch_scheduler_entries(
        timeout: httpx.Timeout | None = None) -> list[dict]:
    """nielsfaber scheduler-component: GET /api/scheduler/list returns the
    stored schedules (schedule_id, name, weekdays, timeslots, ...). Via
    the supervisor proxy HA_API already ends in /api, so /scheduler/list."""
    data = await ha_get("/scheduler/list", timeout=timeout)
    if isinstance(data, dict):
        data = data.get("schedules") or data.get("data") or []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


async def _scheduler_entries_or_empty() -> list[dict]:
    try:
        return await fetch_scheduler_entries(timeout=SCHEDULER_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - no scheduler-component: read-only plans
        print(f"Climara: scheduler list unavailable, slots read-only: {exc}")
        return []


async def fetch_states_and_entries() -> tuple[list[dict], list[dict]]:
    """GET /states (all entities) and the scheduler list concurrently on
    the pooled client instead of sequentially."""
    if MOCK:
        return [], []
    states, entries = await asyncio.gather(
        ha_get("/states"), _scheduler_entries_or_empty())
    return states, entries

ALIASES = {
    "living_room": {"living_room", "wohnzimmer"},
    "bedroom": {"bedroom", "schlafzimmer"},
    "bathroom": {"bathroom", "bad", "badezimmer"},
    "bathroom_2": {"bathroom_2", "bad_oben", "badezimmer_oben", "bad_2"},
}
TYPE_BY_KEY = {k: t for t, keys in ALIASES.items() for k in keys}
ORDER = {"wohnzimmer": 0, "schlafzimmer": 1, "bad": 2, "bad_oben": 3}

def room_type(*values: str) -> str:
    for v in values:
        n = norm(v or "")
        if n in TYPE_BY_KEY:
            return TYPE_BY_KEY[n]
        for key, t in TYPE_BY_KEY.items():
            if key in n:
                return t
    return "living_room"

def clean_name(state: dict) -> str:
    name = state.get("attributes", {}).get("friendly_name") or (
        state["entity_id"].split(".", 1)[1].replace("_", " ").title()
    )
    cleaned = re.sub(
        r"\s+(thermostat|climate|heizung|temperaturregler)$", "", name, flags=re.IGNORECASE
    ).strip()
    return cleaned or name

def matches(cfg: dict, state: dict) -> bool:
    keys = set()
    for v in (cfg.get("id", ""), cfg.get("name", ""), cfg.get("area", "")):
        n = norm(v)
        keys.add(n)
        keys |= ALIASES.get(n, set())
        keys |= ALIASES.get(TYPE_BY_KEY.get(n, ""), set())
    friendly = norm(state.get("attributes", {}).get("friendly_name", ""))
    suffix = norm(state["entity_id"].split(".", 1)[1])
    return any(k and (k == friendly or k == suffix or k in friendly or k in suffix) for k in keys)

# Room -> climate entity resolution is stable; resolving it used to
# cost a full GET /states before every single temperature call (the
# dial paid 2 HA calls, a global action up to 11). Cache it, invalidate
# on HA registry websocket events, TTL as a safety net.
RESOLVED_TTL = 300.0
_resolved_cache: dict[str, Any] = {"rooms": None, "at": 0.0}
# Entities whose websocket changes can alter the rooms payload
# (climate + schedule switches + the rooms' humidity sensors).
_relevant_entity_ids: set[str] = set()


def invalidate_resolved() -> None:
    _resolved_cache["rooms"] = None
    _resolved_cache["at"] = 0.0


async def resolve_rooms(states: list[dict] | None = None) -> list[dict]:
    """Configured rooms first (DE/EN aliases); fallback to all climate.* entities."""
    if MOCK:
        return [
            {
                **cfg,
                "type": room_type(cfg["id"], cfg["name"]),
                "entity_id": cfg.get("entity_id") or f"climate.{cfg['id']}",
            }
            for cfg in ROOMS_CFG
        ]
    if states is None:
        cached = _resolved_cache["rooms"]
        if cached is not None and time.monotonic() - _resolved_cache["at"] < RESOLVED_TTL:
            return [dict(r) for r in cached]
        states = await ha_get("/states")
    climates = [
        s
        for s in states
        if s["entity_id"].startswith("climate.") and s.get("state") != "unavailable"
    ]
    used, out = set(), []
    for cfg in ROOMS_CFG:
        eid = cfg.get("entity_id") or ""
        if eid and eid not in {s["entity_id"] for s in climates}:
            eid = ""
        if not eid:
            hit = next(
                (s for s in climates if s["entity_id"] not in used and matches(cfg, s)),
                None,
            )
            eid = hit["entity_id"] if hit else ""
        if eid:
            used.add(eid)
            state = next(s for s in climates if s["entity_id"] == eid)
            # Prefer real (German) friendly name over generic English config name.
            # Area distinguishes duplicates: both bathrooms report friendly
            # name "Bad", the upstairs entity/area is "Bad Oben".
            name = clean_name(state)
            suffix = norm(eid.split(".", 1)[1])
            if "oben" in suffix or norm(cfg.get("area", "")) in ("bad_oben", "badezimmer_oben"):
                name = "Bad Oben"
            out.append(
                {
                    **cfg,
                    "name": name,
                    "area": name,
                    "type": room_type(cfg["id"], name, eid),
                    "entity_id": eid,
                }
            )
    if not out:
        for state in climates:
            name = clean_name(state)
            if "oben" in norm(state["entity_id"]):
                name = "Bad Oben"
            out.append(
                {
                    "id": norm(name) or norm(state["entity_id"]),
                    "name": name,
                    "area": name,
                    "type": room_type(name, state["entity_id"]),
                    "entity_id": state["entity_id"],
                }
            )
    resolved = sorted(out, key=lambda r: (ORDER.get(norm(r["name"]), 99), r["name"]))
    _resolved_cache["rooms"] = [dict(r) for r in resolved]
    _resolved_cache["at"] = time.monotonic()
    return resolved

def humidity_for(room: dict, state: dict, states: list[dict]):
    a = state.get("attributes", {})
    for key in ("current_humidity", "humidity"):
        if a.get(key) is not None:
            return a[key]
    sensor = humidity_sensor_for(room, states)
    if sensor is not None:
        try:
            return float(sensor["state"])
        except (TypeError, ValueError):
            return None
    return None

HUMIDITY_WARN_AT = 60.0
HUMIDITY_ALERT_AT = 70.0
HUMIDITY_SUSTAINED_SECONDS = 30 * 60


def humidity_warning(room_id: str, humidity, now: float | None = None):
    """'warn' (>=60 %) / 'alert' (>=70 %) only after the humidity has
    stayed at or above 60 % for 30 minutes, so a shower spike never
    alarms. The since-timestamp is persisted, so a restart does not
    reset the clock; dropping below 60 % clears it."""
    now = time.time() if now is None else now
    since_map = action_state.setdefault("humidity_since", {})
    try:
        value = float(humidity)
    except (TypeError, ValueError):
        value = None
    if value is None or value < HUMIDITY_WARN_AT:
        if since_map.pop(room_id, None) is not None:
            save_action_state()
        return None
    since = since_map.get(room_id)
    if since is None:
        since_map[room_id] = now
        save_action_state()
        return None
    if now - since < HUMIDITY_SUSTAINED_SECONDS:
        return None
    return "alert" if value >= HUMIDITY_ALERT_AT else "warn"


def _room_sensor_for(room: dict, states: list[dict], device_class: str,
                     keywords: tuple[str, ...]) -> dict | None:
    """Separate sensor of device_class belonging to this room, if any.

    Matching is scored so "Bad" never grabs the "Bad Oben" sensor:
    an exact room-key prefix wins, a candidate carrying extra room
    words the room itself does not have is rejected."""
    room_key = norm(room["name"])
    if not room_key:
        return None
    best, best_score = None, -1
    for s in states:
        if not s["entity_id"].startswith("sensor."):
            continue
        sa = s.get("attributes", {})
        if sa.get("device_class") != device_class and not any(
            k in norm(s["entity_id"]) or k in norm(sa.get("friendly_name", ""))
            for k in keywords
        ):
            continue
        hay = norm(sa.get("friendly_name", "")) + "_" + norm(s["entity_id"])
        if room_key not in hay:
            continue
        if "oben" in hay and "oben" not in room_key:
            continue
        score = 2 if hay.startswith(room_key) else 1
        if score > best_score:
            best, best_score = s, score
    return best


def humidity_sensor_for(room: dict, states: list[dict]) -> dict | None:
    """Separate humidity sensor belonging to this room, if any (the
    climate entity's own current_humidity attribute wins in humidity_for;
    history needs the sensor entity to fetch its Recorder series)."""
    return _room_sensor_for(room, states, "humidity",
                            ("humidity", "luftfeuchtigkeit"))


def temperature_sensor_for(room: dict, states: list[dict]) -> dict | None:
    """Separate temperature sensor belonging to this room, if any.

    The measured (Ist) temperature must be shown exactly as reported
    (0.1 steps); only the target (Soll) is set in 0.5 steps. Some
    thermostats round the climate entity's current_temperature to
    0.5 while their temperature sensor reports finer values, so the
    sensor is the preferred Ist source and the climate attribute is
    only the fallback. Nothing is rounded or invented either way."""
    return _room_sensor_for(room, states, "temperature",
                            ("temperature", "temperatur"))


def current_temperature_for(room: dict, state: dict,
                            states: list[dict]):
    sensor = temperature_sensor_for(room, states)
    if sensor is not None:
        try:
            return float(sensor["state"])
        except (TypeError, ValueError):
            pass
    return state.get("attributes", {}).get("current_temperature")


def _action_target(action: Any) -> float | None:
    """Temperature from a scheduler action dict, whatever nesting it uses."""
    if not isinstance(action, dict):
        return None
    for container in (action, action.get("service_data"), action.get("data"),
                      action.get("target"), action.get("variables")):
        if isinstance(container, dict):
            for key in ("temperature", "target_temperature", "temp"):
                if container.get(key) is not None:
                    try:
                        return float(container[key])
                    except (TypeError, ValueError):
                        pass
    return None

def _action_entities(action: Any) -> list[str]:
    if not isinstance(action, dict):
        return []
    out = []
    for container in (action, action.get("service_data"), action.get("data"), action.get("target")):
        if isinstance(container, dict):
            eid = container.get("entity_id")
            if isinstance(eid, str):
                out.append(eid)
            elif isinstance(eid, list):
                out += [e for e in eid if isinstance(e, str)]
    return out

def schedule_info(state: dict) -> dict:
    """Normalize a Scheduler-Card switch.schedule_* (or HA schedule.* helper)
    entity into what the UI needs. Unknown fields stay None, never invented."""
    a = state.get("attributes", {}) or {}
    actions = a.get("actions") if isinstance(a.get("actions"), list) else []
    next_slot = a.get("next_slot")
    next_action = (
        actions[next_slot]
        if isinstance(next_slot, int) and 0 <= next_slot < len(actions)
        else None
    )
    current_slot = a.get("current_slot")
    current_action = (
        actions[current_slot]
        if isinstance(current_slot, int) and 0 <= current_slot < len(actions)
        else None
    )
    timeslots = a.get("timeslots") if isinstance(a.get("timeslots"), list) else []
    next_trigger = a.get("next_trigger") or a.get("next_event")
    next_time = None
    if isinstance(next_trigger, str) and "T" in next_trigger:
        next_time = next_trigger.split("T", 1)[1][:5]
    elif isinstance(next_slot, int) and 0 <= next_slot < len(timeslots):
        slot = str(timeslots[next_slot])
        m = re.search(r"(\d{1,2}:\d{2})", slot)
        next_time = m.group(1) if m else None
    entities = a.get("entities") if isinstance(a.get("entities"), list) else []
    entities = [e for e in entities if isinstance(e, str)]
    for act in actions:
        entities += _action_entities(act)
    return {
        "entity_id": state["entity_id"],
        "name": a.get("friendly_name")
        or state["entity_id"].split(".", 1)[1].replace("_", " ").title(),
        "enabled": state.get("state") not in ("off", "unavailable", "unknown"),
        "state": state.get("state"),
        "next_trigger": next_trigger if isinstance(next_trigger, str) else None,
        "next_time": next_time,
        "next_target": _action_target(next_action),
        "current_slot": current_slot,
        "current_target": _action_target(current_action),
        "current_until": None,
        "next_slot": next_slot,
        "timeslots": [str(t) for t in timeslots],
        "weekdays": a.get("weekdays") if isinstance(a.get("weekdays"), list) else [],
        "_entities": sorted(set(entities)),
    }

def _hhmm(value: Any) -> str | None:
    """'6:00:00' -> '06:00'; non-clock values (sunrise etc.) pass through."""
    if not value:
        return None
    m = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?$", str(value))
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else str(value)

def _entry_switch_entity(entry: dict) -> str | None:
    if entry.get("entity_id"):
        return entry["entity_id"]
    return f"switch.schedule_{entry['schedule_id']}" if entry.get("schedule_id") else None

def _entry_entities(entry: dict) -> list[str]:
    out = []
    for slot in entry.get("timeslots") or []:
        if isinstance(slot, dict):
            for act in slot.get("actions") or []:
                out += _action_entities(act)
    return out

def structured_slots(entry: dict, climate_eid: str) -> list[dict]:
    """[{index,start,stop,target}] from a scheduler list entry; target is
    the temperature of the action driving this room (else any temp action
    in the slot, else None). Index matches the entry's timeslots order."""
    slots = []
    for i, slot in enumerate(entry.get("timeslots") or []):
        if not isinstance(slot, dict):
            continue
        actions = [a for a in slot.get("actions") or [] if isinstance(a, dict)]
        actions.sort(key=lambda a: 0 if climate_eid in _action_entities(a) else 1)
        target = next((t for a in actions if (t := _action_target(a)) is not None), None)
        slots.append({"index": i, "start": _hhmm(slot.get("start")),
                      "stop": _hhmm(slot.get("stop")), "target": target})
    return slots

def match_scheduler_entry(room: dict, entries: list[dict],
                          switch_entity_id: str | None = None) -> dict | None:
    """Match a scheduler-component list entry to a room: by climate entity
    referenced in its actions first, then by its switch entity, then by
    room name in the plan name."""
    climate_eid = room.get("entity_id", "")
    hit = next((e for e in entries if climate_eid and climate_eid in _entry_entities(e)), None)
    if hit is None and switch_entity_id:
        hit = next((e for e in entries if _entry_switch_entity(e) == switch_entity_id), None)
    if hit is None:
        room_key = norm(room.get("name", ""))
        hit = next((e for e in entries if room_key and room_key in norm(e.get("name", ""))), None)
    return hit

def schedules_for(room: dict, states: list[dict],
                  entries: list[dict] | None = None) -> dict | None:
    """Find the schedule controlling this room's climate entity. The
    switch.schedule_* state gives enabled/next-trigger; the matching
    scheduler-component list entry adds schedule_id + structured slots
    (start/stop/target) so a slot can be edited. Either source alone is
    enough to show a plan; slots stay absent when the list API is
    unavailable, and the UI then shows read-only chips."""
    candidates = []
    for s in states:
        eid = s["entity_id"]
        a = s.get("attributes", {}) or {}
        is_scheduler = eid.startswith(("switch.schedule", "schedule.")) or "next_trigger" in a
        if is_scheduler and s.get("state") != "unavailable":
            candidates.append(schedule_info(s))
    climate_eid = room.get("entity_id", "")
    hit = next((c for c in candidates if climate_eid and climate_eid in c["_entities"]), None)
    if hit is None:
        room_key = norm(room.get("name", ""))
        hit = next((c for c in candidates if room_key and room_key in norm(c["name"])), None)
    entry = match_scheduler_entry(room, entries or [],
                                  hit["entity_id"] if hit else None)
    if hit is None and entry is None:
        return None
    if hit is not None:
        out = {k: v for k, v in hit.items() if not k.startswith("_")}
    else:
        enabled = entry.get("enabled", True)
        out = {"entity_id": _entry_switch_entity(entry),
               "name": entry.get("name") or "Zeitplan",
               "enabled": bool(enabled), "state": "on" if enabled else "off",
               "next_trigger": None, "next_time": None, "next_target": None,
               "current_slot": None, "current_target": None, "current_until": None,
               "next_slot": None,
               "timeslots": [], "weekdays": []}
    if entry is not None:
        slots = structured_slots(entry, climate_eid)
        out["schedule_id"] = entry.get("schedule_id")
        out["slots"] = slots
        if entry.get("weekdays"):
            out["weekdays"] = entry["weekdays"]
        if not out["timeslots"]:
            out["timeslots"] = [f"{s['start']} – {s['stop']}" if s.get("stop") else str(s["start"])
                                for s in slots]
        cs = out.get("current_slot")
        if isinstance(cs, int) and 0 <= cs < len(slots):
            if out.get("current_target") is None:
                out["current_target"] = slots[cs]["target"]
            if out.get("current_until") is None:
                out["current_until"] = slots[cs].get("stop") or out.get("next_time")
        ns = out.get("next_slot")
        if isinstance(ns, int) and 0 <= ns < len(slots):
            if out.get("next_target") is None:
                out["next_target"] = slots[ns]["target"]
            if out.get("next_time") is None:
                out["next_time"] = slots[ns]["start"]
    return out

def _strip_nones(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip_nones(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_strip_nones(v) for v in value]
    return value

def _clean_timeslots(slots: list) -> list[dict]:
    """Keep only schema fields (start/stop/conditions/actions/condition_type;
    service/entity_id/service_data) and drop nulls the stored entry carries
    (stop: null etc.), which the edit schema may reject."""
    cleaned = []
    for s in slots:
        if not isinstance(s, dict):
            continue
        item = {k: s[k] for k in ("start", "stop", "conditions", "actions", "condition_type")
                if k in s}
        if isinstance(item.get("actions"), list):
            item["actions"] = [
                {k: a[k] for k in ("service", "entity_id", "service_data") if k in a}
                if isinstance(a, dict) else a for a in item["actions"]]
        cleaned.append(_strip_nones(item))
    return cleaned

def _pick_temp_action(slot: dict, climate_eid: str) -> dict | None:
    actions = [a for a in slot.get("actions") or [] if isinstance(a, dict)]
    pick = next((a for a in actions if climate_eid in _action_entities(a)
                 and _action_target(a) is not None), None)
    if pick is None:
        pick = next((a for a in actions if _action_target(a) is not None), None)
    if pick is None:
        pick = next((a for a in actions if climate_eid in _action_entities(a)
                     and a.get("service") == "climate.set_temperature"), None)
    return pick

def apply_slot_edit(timeslots: Any, index: int, start: str, target: float,
                    climate_eid: str, stop: str | None = None) -> list[dict]:
    """Deep-copy the entry's timeslots and change only slot `index`'s
    start/stop and its temperature action, preserving every other slot,
    action, condition. The edit API replaces all timeslots, so the full
    modified list is what gets sent; weekdays/name/etc. are not sent and
    stay untouched server-side."""
    if not isinstance(timeslots, list) or not 0 <= index < len(timeslots):
        raise HTTPException(422, "slot index out of range")
    slots = copy.deepcopy(timeslots)
    slot = slots[index]
    if not isinstance(slot, dict):
        raise HTTPException(422, "slot is not editable")
    slot["start"] = start
    if stop is not None:
        slot["stop"] = stop
    pick = _pick_temp_action(slot, climate_eid)
    if pick is None:
        raise HTTPException(422, "this slot has no temperature action to edit")
    data = pick.get("service_data") if isinstance(pick.get("service_data"), dict) else {}
    data["temperature"] = target
    pick["service_data"] = data
    return _clean_timeslots(slots)

def apply_block_add(timeslots: Any, start: str, stop: str | None,
                    target: float, climate_eid: str) -> list[dict]:
    """Append a new temperature block to the plan, sorted by start time.
    Weekdays are not sent, so the plan keeps covering the same days."""
    if not isinstance(timeslots, list):
        raise HTTPException(422, "plan has no timeslots")
    slots = copy.deepcopy(timeslots)
    block: dict[str, Any] = {"start": start, "actions": [{
        "service": "climate.set_temperature", "entity_id": climate_eid,
        "service_data": {"temperature": target}}]}
    if stop:
        block["stop"] = stop
    slots.append(block)
    slots.sort(key=lambda s: str(s.get("start", "")) if isinstance(s, dict) else "")
    return _clean_timeslots(slots)

def apply_block_delete(timeslots: Any, index: int) -> list[dict]:
    if not isinstance(timeslots, list) or not 0 <= index < len(timeslots):
        raise HTTPException(422, "slot index out of range")
    if len(timeslots) <= 1:
        raise HTTPException(422, "the last block of a plan cannot be deleted")
    slots = copy.deepcopy(timeslots)
    del slots[index]
    return _clean_timeslots(slots)

def plans_for(room: dict, states: list[dict], entries: list[dict]) -> list[dict]:
    """All Scheduler-Card plans controlling this room (a room can have
    several, e.g. weekday + weekend plans), each with weekdays + slots."""
    climate_eid = room.get("entity_id", "")
    room_key = norm(room.get("name", ""))
    switch_states = {}
    for s in states:
        if s["entity_id"].startswith("switch.schedule"):
            switch_states[s["entity_id"]] = s
    out = []
    for entry in entries:
        matched = (climate_eid and climate_eid in _entry_entities(entry)) or (
            room_key and room_key in norm(entry.get("name", ""))
        )
        if not matched:
            continue
        sw = switch_states.get(_entry_switch_entity(entry) or "", {})
        enabled = entry.get("enabled", sw.get("state") not in ("off", "unavailable"))
        slots = structured_slots(entry, climate_eid)
        out.append({"schedule_id": entry.get("schedule_id"),
                    "entity_id": _entry_switch_entity(entry),
                    "name": entry.get("name") or "Zeitplan",
                    "enabled": bool(enabled),
                    "weekdays": entry.get("weekdays") or ["daily"],
                    "slots": slots,
                    "timeslots": [f"{s['start']} – {s['stop']}" if s.get("stop")
                                  else str(s["start"]) for s in slots]})
    return out

# ---------------------------------------------------------------- live push
# One backend websocket to HA is only a change trigger; browsers get
# the derived rooms payload over SSE (GET /api/events). External
# changes (wall thermostat, HA UI, schedule slot) then land in ~a
# debounce instead of up to a 15 s poll. If the websocket or SSE is
# unhealthy the frontend falls back to polling, so push is an
# accelerator, never a dependency. Recipe mirrored from Huely.
CACHE_TTL = 1.0  # coalesce poll/action bursts into one HA fetch pair
HEARTBEAT_S = 15.0
REGISTRY_EVENTS = {"entity_registry_updated", "area_registry_updated",
                   "device_registry_updated"}


def _sse_frame(event: str, data: bytes, frame_id: int | None = None) -> bytes:
    head = f"id: {frame_id}\n" if frame_id is not None else ""
    return f"{head}event: {event}\ndata: ".encode() + data + b"\n\n"


class Hub:
    """SSE subscribers. Broadcast never blocks: a slow client drops
    intermediate frames and keeps only the newest."""

    def __init__(self) -> None:
        self.clients: set[asyncio.Queue] = set()

    def broadcast(self, frame: bytes) -> None:
        for queue in list(self.clients):
            try:
                queue.put_nowait(frame)
            except asyncio.QueueFull:
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(frame)


hub = Hub()


class Debouncer:
    """Trailing debounce with a max wait: a burst of triggers runs fn
    once, delay after the last trigger, but never later than max_wait
    after the first."""

    def __init__(self, fn, delay: float = 0.2, max_wait: float = 1.0) -> None:
        self._fn = fn
        self._delay = delay
        self._max_wait = max_wait
        self._task: asyncio.Task | None = None
        self._first = 0.0
        self._at = 0.0

    def trigger(self) -> None:
        now = time.monotonic()
        if self._task is None or self._task.done():
            self._first = now
            self._at = now + self._delay
            self._task = asyncio.get_running_loop().create_task(self._run())
        else:
            self._at = min(now + self._delay, self._first + self._max_wait)

    async def _run(self) -> None:
        while True:
            wait = self._at - time.monotonic()
            if wait <= 0:
                break
            await asyncio.sleep(wait)
        self._task = None
        await self._fn()


def _serialize(payload: dict) -> tuple[bytes, bytes, str]:
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    return body, gzip.compress(body, 6), hashlib.sha256(body).hexdigest()[:32]


class StateStore:
    """Derived + serialized rooms payload cache. One HA fetch pair
    (states + scheduler, gathered) serves every reader (singleflight);
    the JSON body, its gzip form and its ETag are computed once per
    change, not per request. Unchanged payloads are never re-pushed."""

    def __init__(self) -> None:
        self.payload: dict[str, Any] = {}
        self.body = b""
        self.body_gz = b""
        self.etag = ""
        self.version = 0
        self.at = 0.0
        self.dirty = True
        self.live = MOCK  # websocket to HA connected (mock: always)
        self._gen = 0  # bumped on every dirty mark
        self._task: asyncio.Task | None = None

    def mark_dirty(self) -> None:
        self.dirty = True
        self._gen += 1

    def set_live(self, live: bool) -> None:
        if live == self.live:
            return
        self.live = live
        self.mark_dirty()
        hub.broadcast(_sse_frame("health", json.dumps({"live": live}).encode()))
        schedule_flush()

    async def refresh(self, force: bool = False) -> bool:
        """Refresh if dirty/stale (or forced). Concurrent callers share
        one fetch; a dirty mark landing mid-fetch triggers one more
        pass instead of being lost. Returns True when the serialized
        payload changed."""
        changed = False
        while True:
            if not force and not self.dirty and time.monotonic() - self.at < CACHE_TTL:
                return changed
            if self._task is None or self._task.done():
                self._task = asyncio.get_running_loop().create_task(
                    self._refresh_once())
            gen = self._gen
            changed = await asyncio.shield(self._task) or changed
            if not self.dirty or self._gen == gen:
                return changed
            force = True  # dirtied while fetching: fetch the newer truth

    async def _refresh_once(self) -> bool:
        gen = self._gen
        payload = await _build_rooms_payload()
        payload["live"] = self.live
        # boost_remaining_seconds would change the ETag every second;
        # the frontend counts down from boost_until itself.
        payload.pop("boost_remaining_seconds", None)
        body, body_gz, etag = _serialize(payload)
        changed = etag != self.etag
        self.payload = payload
        self.at = time.monotonic()  # completion time, not start
        if self._gen == gen:
            self.dirty = False
        if changed:
            self.body, self.body_gz, self.etag = body, body_gz, etag
            self.version += 1
        return changed

    def patch(self, mutator) -> bool:
        """Apply a local mutation (our own temperature/action change) to
        the cached payload and push it immediately, without an HA
        fetch. The store stays dirty, so the next reader/flush still
        reconciles with HA truth. Returns False with no payload yet."""
        if not self.payload:
            return False
        payload = copy.deepcopy(self.payload)
        mutator(payload)
        payload.pop("boost_remaining_seconds", None)
        body, body_gz, etag = _serialize(payload)
        if etag == self.etag:
            return True
        self.payload, self.body, self.body_gz, self.etag = payload, body, body_gz, etag
        self.version += 1
        self.mark_dirty()
        hub.broadcast(_sse_frame("state", self.body, self.version))
        return True


store = StateStore()

# History day cache (see room_history): past days are immutable until
# a plan edit, today revalidates after 60 s. LRU-capped.
_history_cache: OrderedDict = OrderedDict()


async def _flush() -> None:
    try:
        changed = await store.refresh(force=True)
    except Exception:  # noqa: BLE001 - clients keep last state; poll covers it
        return
    if changed:
        hub.broadcast(_sse_frame("state", store.body, store.version))


_debouncer = Debouncer(_flush)


def schedule_flush() -> None:
    """Mark state dirty; fetch+broadcast only when someone listens.
    With no SSE clients the next reader refreshes lazily."""
    store.mark_dirty()
    if hub.clients:
        _debouncer.trigger()


def _after_schedule_change() -> None:
    """A plan edit changes the rooms payload and history segments."""
    _history_cache.clear()
    schedule_flush()


def backoff_delay(attempt: int, rand: float) -> float:
    """Exponential reconnect backoff with jitter, capped at 30 s."""
    return min(30.0, (2 ** min(attempt, 5)) * (0.5 + rand))


def _entity_relevant(entity_id: str) -> bool:
    if entity_id.startswith(("climate.", "switch.schedule")):
        return True
    if entity_id in _relevant_entity_ids:
        return True
    # Humidity sensors before the first payload taught us their ids.
    return (entity_id.startswith("sensor.") and not _relevant_entity_ids
            and ("humidity" in entity_id or "luftfeuchtigkeit" in entity_id))


def ws_event_relevant(message: dict) -> bool:
    """True when a HA websocket message may change climate, schedule
    or humidity state (or the room structure). The message is a
    trigger only; state itself is always re-fetched from HA."""
    event = message.get("event")
    if not isinstance(event, dict):
        return False
    if event.get("event_type") in REGISTRY_EVENTS:
        return True
    data = event.get("data")
    if isinstance(data, dict) and _entity_relevant(str(data.get("entity_id", ""))):
        return True
    # subscribe_entities diff: {"a": {eid: ...}, "c": {eid: ...}, "r": [eid]}
    for key in ("a", "c"):
        section = event.get(key)
        if isinstance(section, dict) and any(_entity_relevant(str(eid))
                                             for eid in section):
            return True
    removed = event.get("r")
    return isinstance(removed, list) and any(
        _entity_relevant(str(eid)) for eid in removed)


async def _ws_once() -> None:
    import websockets

    async with websockets.connect(
            HA_WS_URL, max_size=2 ** 22, ping_interval=30, ping_timeout=10,
            close_timeout=5) as ws:
        await ws.recv()  # auth_required
        await ws.send(json.dumps({"type": "auth", "access_token": TOKEN}))
        auth = json.loads(await ws.recv())
        if auth.get("type") != "auth_ok":
            raise ConnectionError(f"HA websocket auth failed: {auth.get('type')}")
        store.set_live(True)
        schedule_flush()
        next_id = 1
        filtered_id = None

        async def send(command: dict) -> int:
            nonlocal next_id
            command_id = next_id
            next_id += 1
            await ws.send(json.dumps({"id": command_id, **command}))
            return command_id

        # Filtered subscription first; older HA rejects the include
        # filter, then fall back to unfiltered and filter locally.
        filtered_id = await send({"type": "subscribe_entities", "include": {
            "domains": ["climate", "switch", "sensor"]}})
        for event_type in sorted(REGISTRY_EVENTS):
            await send({"type": "subscribe_events", "event_type": event_type})
        async for raw in ws:
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            if (message.get("type") == "result" and message.get("id") == filtered_id
                    and not message.get("success")):
                filtered_id = None
                await send({"type": "subscribe_entities"})
            elif message.get("type") == "event" and ws_event_relevant(message):
                if message["event"].get("event_type") in REGISTRY_EVENTS:
                    invalidate_resolved()
                schedule_flush()


async def _ws_loop() -> None:
    if not TOKEN:
        store.set_live(False)
        return
    attempt = 0
    while True:
        try:
            await _ws_once()
            attempt = 0
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - reconnect is the handling
            print(f"Climara: HA websocket down ({exc}), reconnecting")
        store.set_live(False)
        await asyncio.sleep(backoff_delay(attempt, random.random()))
        attempt += 1


def _cached_response(request: Request | None, body: bytes, body_gz: bytes,
                     etag: str, media_type: str, cache_control: str) -> Response:
    headers = {"ETag": f'"{etag}"', "Cache-Control": cache_control,
               "Vary": "Accept-Encoding"}
    inm = request.headers.get("if-none-match", "").strip() if request else ""
    candidates = {part.strip().removeprefix("W/").strip('"')
                  for part in inm.split(",")}
    if etag in candidates or "*" in candidates:
        return Response(status_code=304, headers=headers)
    if request and "gzip" in request.headers.get("accept-encoding", ""):
        return Response(body_gz, media_type=media_type,
                        headers={**headers, "Content-Encoding": "gzip"})
    return Response(body, media_type=media_type, headers=headers)


def _json_response(request: Request, payload: dict) -> Response:
    """JSON with gzip when the client accepts it (action responses
    carry the full rooms payload)."""
    body, body_gz, _etag = _serialize(payload)
    if "gzip" in request.headers.get("accept-encoding", ""):
        return Response(body_gz, media_type="application/json",
                        headers={"Content-Encoding": "gzip",
                                 "Vary": "Accept-Encoding"})
    return Response(body, media_type="application/json")


async def _resolve_room(room_id: str) -> dict:
    resolved = await resolve_rooms()
    room = next((r for r in resolved if r["id"] == room_id), None)
    if not room:
        raise HTTPException(404, "room not found")
    return room

async def _scheduler_entries_or_502() -> list[dict]:
    try:
        return await fetch_scheduler_entries()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - surfaced as 502 below
        raise HTTPException(502, f"scheduler list failed: {exc}")

async def _scheduler_call(action: str, payload: dict,
                          service_payload: dict | None = None) -> str:
    """POST /scheduler/{add,edit,remove}; HTTP 404 (older component)
    falls back to the scheduler.{action} service, which keys edits and
    removals by entity_id instead of schedule_id."""
    try:
        resp = await ha_post(f"/scheduler/{action}", payload)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"scheduler {action} failed: {exc}")
    if resp.status_code == 404:
        try:
            await ha_service("scheduler", action, service_payload or payload)
        except httpx.HTTPError as exc:
            raise HTTPException(502, f"scheduler.{action} service failed: {exc}")
        return "service"
    if resp.status_code >= 400:
        raise HTTPException(502, f"scheduler {action} failed (HTTP {resp.status_code}): "
                                 f"{resp.text[:200]}")
    return "http"

async def _send_scheduler_edit(entry: dict, timeslots: list[dict]) -> str:
    return await _scheduler_call(
        "edit", {"schedule_id": entry["schedule_id"], "timeslots": timeslots},
        {"entity_id": _entry_switch_entity(entry), "timeslots": timeslots})

async def _send_scheduler_weekdays(entry: dict, weekdays: list[str]) -> str:
    """Partial edit: only the weekdays change, blocks stay untouched."""
    return await _scheduler_call(
        "edit", {"schedule_id": entry["schedule_id"], "weekdays": weekdays},
        {"entity_id": _entry_switch_entity(entry), "weekdays": weekdays})

async def _send_scheduler_remove(entry: dict) -> str:
    return await _scheduler_call(
        "remove", {"schedule_id": entry["schedule_id"]},
        {"entity_id": _entry_switch_entity(entry)})

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

def expand_weekdays(weekdays: Any) -> list[str]:
    out: list[str] = []
    for wd in weekdays or ["daily"]:
        if wd == "daily":
            out += WEEKDAYS
        elif wd == "workday":
            out += WEEKDAYS[:5]
        elif wd == "weekend":
            out += WEEKDAYS[5:]
        elif wd in WEEKDAYS:
            out.append(wd)
    return [d for d in WEEKDAYS if d in out]

def _slots_signature(slots: list[dict]) -> tuple:
    return tuple(sorted((s.get("start"), s.get("stop"),
                         None if s.get("target") is None else float(s["target"]))
                        for s in slots))

def _timeslots_from_slots(slots: list[dict], climate_eid: str) -> list[dict]:
    out = []
    for s in sorted(slots, key=lambda x: x["start"]):
        item: dict[str, Any] = {"start": s["start"], "actions": [{
            "service": "climate.set_temperature", "entity_id": climate_eid,
            "service_data": {"temperature": s["target"]}}]}
        if s.get("stop"):
            item["stop"] = s["stop"]
        out.append(item)
    return out

def validate_group(body: GroupIn) -> tuple[list[str], list[dict]]:
    days = [d for d in WEEKDAYS if d in (body.days or [])]
    if not days or len(days) != len(set(body.days)):
        raise HTTPException(422, "days must be a non-empty subset of mon..sun")
    if not body.slots:
        raise HTTPException(422, "a schedule group needs at least one block")
    slots = [{"start": s.start, "stop": s.stop, "target": s.target}
             for s in body.slots]
    return days, slots

async def _entry_for(room: dict, schedule_id: str | None) -> dict:
    states, entries = await asyncio.gather(
        ha_get("/states"), _scheduler_entries_or_502())
    if schedule_id:
        entry = next((e for e in entries if e.get("schedule_id") == schedule_id), None)
    else:
        switch = schedules_for(room, states, [])
        entry = match_scheduler_entry(room, entries,
                                      switch["entity_id"] if switch else None)
    if not entry or not entry.get("schedule_id"):
        raise HTTPException(404, "no editable Scheduler-Card plan found for this room")
    return entry

@app.get("/api/health")
async def health():
    await expire_boost_if_needed()
    return {"ok": True, "mock": MOCK, "live": store.live, **action_payload()}

async def _build_rooms_payload() -> dict[str, Any]:
    """Raw payload from HA (states + scheduler gathered). The store
    singleflights and caches this; never call it per request."""
    all_states, entries = await fetch_states_and_entries()
    resolved = await resolve_rooms(all_states)
    result = []
    states = {s["entity_id"]: s for s in all_states}
    relevant: set[str] = set()
    for cfg in resolved:
        relevant.add(cfg["entity_id"])
        if MOCK:
            m = mock_state[cfg["id"]]
            result.append({**cfg, **m, "schedule": mock_schedules.get(cfg["id"])})
        else:
            s = states.get(cfg["entity_id"], {})
            a = s.get("attributes", {})
            schedule = schedules_for(cfg, all_states, entries)
            if schedule and schedule.get("entity_id"):
                relevant.add(schedule["entity_id"])
            for sensor in (humidity_sensor_for(cfg, all_states),
                           temperature_sensor_for(cfg, all_states)):
                if sensor is not None:
                    relevant.add(sensor["entity_id"])
            result.append({**cfg, "state": s.get("state", "unavailable"),
                           "current": current_temperature_for(cfg, s, all_states),
                           "target": a.get("temperature"),
                           "humidity": humidity_for(cfg, s, all_states),
                           "humidity_warning": humidity_warning(
                               cfg["id"], humidity_for(cfg, s, all_states)),
                           "schedule": schedule})
    if relevant:
        _relevant_entity_ids.clear()
        _relevant_entity_ids.update(relevant)
    return {**action_payload(), "rooms": result}


async def rooms_payload() -> dict[str, Any]:
    await store.refresh()
    return store.payload

@app.get("/api/rooms")
async def rooms(request: Request):
    await expire_boost_if_needed()
    await store.refresh()
    return _cached_response(request, store.body, store.body_gz, store.etag,
                            "application/json", "no-cache")

@app.get("/api/events")
async def events():
    """SSE state push: snapshot on connect, then every derived-state
    change, heartbeat comment every 15 s so proxies/webviews and the
    frontend can tell a live stream from a dead one."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=4)
    hub.clients.add(queue)

    async def stream():
        try:
            try:
                await expire_boost_if_needed()
                await store.refresh()
            except Exception as exc:  # noqa: BLE001 - send last snapshot instead
                print(f"Climara: SSE snapshot refresh failed: {exc}")
            if store.body:
                yield _sse_frame("state", store.body, store.version)
            else:
                yield _sse_frame("health",
                                 json.dumps({"live": store.live}).encode())
            while True:
                try:
                    yield await asyncio.wait_for(queue.get(), HEARTBEAT_S)
                except TimeoutError:
                    yield b": heartbeat\n\n"
        finally:
            hub.clients.discard(queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


def _patch_targets(targets: dict[str, float]) -> None:
    def mutate(payload: dict) -> None:
        for room in payload.get("rooms", []):
            if room["id"] in targets:
                room["target"] = targets[room["id"]]
        payload.update(action_payload())
    store.patch(mutate)


async def set_temps(pairs: list[tuple[dict, float]]) -> dict[str, Any]:
    """Set several rooms' targets batched: rooms sharing a temperature
    go in ONE climate.set_temperature call with an entity_id list,
    distinct temperatures dispatch concurrently. Partial failures are
    reported per room (applied rooms stay applied, as before) instead
    of aborting the remaining rooms. Returns {applied, failed}."""
    for _room, temperature in pairs:
        if not 16 <= temperature <= 26:
            raise HTTPException(422, "temperature must be 16-26")
    if MOCK:
        for room, temperature in pairs:
            mock_state[room["id"]]["target"] = temperature
        _patch_targets({room["id"]: t for room, t in pairs})
        schedule_flush()
        return {"applied": [room["id"] for room, _t in pairs], "failed": []}
    groups: dict[float, list[dict]] = {}
    for room, temperature in pairs:
        groups.setdefault(float(temperature), []).append(room)

    async def call(temperature: float, rooms_: list[dict]):
        entity_ids = [r["entity_id"] for r in rooms_]
        await ha_service("climate", "set_temperature", {
            "entity_id": entity_ids[0] if len(entity_ids) == 1 else entity_ids,
            "temperature": temperature})

    results = await asyncio.gather(
        *(call(t, rs) for t, rs in groups.items()), return_exceptions=True)
    applied, failed = [], []
    for (temperature, rooms_), result in zip(groups.items(), results, strict=True):
        if isinstance(result, Exception):
            failed += [{"id": r["id"], "name": r["name"],
                        "temperature": temperature, "error": str(result)}
                       for r in rooms_]
        else:
            applied += [r["id"] for r in rooms_]
    if applied:
        _patch_targets({r["id"]: float(t) for r, t in pairs
                        if r["id"] in applied})
    schedule_flush()
    return {"applied": applied, "failed": failed}


async def set_temp(room_id: str, temperature: float):
    """One room, one HA service call (room resolution is cached)."""
    if not 16 <= temperature <= 26:
        raise HTTPException(422, "temperature must be 16-26")
    room = await _resolve_room(room_id)
    if not room["entity_id"]:
        raise HTTPException(404, "room/entity not found")
    result = await set_temps([(room, temperature)])
    if result["failed"]:
        raise HTTPException(502, f"set_temperature failed: "
                                 f"{result['failed'][0]['error']}")
    return {"ok": True, "room_id": room_id, "temperature": temperature}

@app.post("/api/rooms/{room_id}/temperature")
async def room_temperature(room_id: str, body: TempIn, request: Request):
    result = await set_temp(room_id, body.temperature)
    # Return the (patched) rooms payload so the frontend needs no
    # follow-up load; the debounced flush reconciles with HA truth.
    if store.payload:
        return _json_response(request, {**result, **store.payload})
    return result

@app.get("/api/rooms/{room_id}/schedule")
async def room_schedule(room_id: str):
    """All plans for the room with weekdays + structured slots, for the
    per-day Zeitplan page. Empty list is honest: no plan found."""
    room = await _resolve_room(room_id)
    if MOCK:
        return {"room_id": room_id, "plans": mock_plans.get(room_id, [])}
    states, entries = await fetch_states_and_entries()
    return {"room_id": room_id, "plans": plans_for(room, states, entries)}

def _mock_plan(room_id: str, schedule_id: str | None) -> dict:
    plans = mock_plans.get(room_id) or []
    if schedule_id:
        plan = next((p for p in plans if p["schedule_id"] == schedule_id), None)
    else:
        plan = plans[0] if plans else None
    if not plan:
        raise HTTPException(404, "no schedule for this room")
    return plan

def _mock_reindex(plan: dict) -> None:
    plan["slots"].sort(key=lambda s: s["start"])
    for i, s in enumerate(plan["slots"]):
        s["index"] = i
    plan["current_slot"] = 0
    plan["next_slot"] = 1 if len(plan["slots"]) > 1 else 0
    _mock_refresh(plan)

@app.post("/api/rooms/{room_id}/schedule/slot")
async def edit_schedule_slot(room_id: str, body: SlotIn):
    """Edit one block (start/stop/target) of a Scheduler-Card plan.
    Weekdays and all other blocks are preserved."""
    room = await _resolve_room(room_id)
    if MOCK:
        plan = _mock_plan(room_id, body.schedule_id)
        if not 0 <= body.index < len(plan["slots"]):
            raise HTTPException(422, "slot index out of range")
        slot = plan["slots"][body.index]
        slot.update(start=body.start, target=body.target)
        if body.stop is not None:
            slot["stop"] = body.stop
        _mock_reindex(plan)
        _after_schedule_change()
        return {"ok": True, "via": "mock", "schedule_id": plan["schedule_id"],
                "plans": mock_plans.get(room_id, [])}
    entry = await _entry_for(room, body.schedule_id)
    timeslots = apply_slot_edit(entry.get("timeslots"), body.index,
                                body.start, body.target, room["entity_id"],
                                stop=body.stop)
    via = await _send_scheduler_edit(entry, timeslots)
    _after_schedule_change()
    return {"ok": True, "via": via, "schedule_id": entry["schedule_id"],
            "index": body.index, "start": body.start, "target": body.target}

@app.post("/api/rooms/{room_id}/schedule/block")
async def add_schedule_block(room_id: str, body: BlockIn):
    """Add a temperature block to the plan covering the chosen day
    (schedule_id identifies that plan; its weekdays stay unchanged)."""
    room = await _resolve_room(room_id)
    if MOCK:
        plan = _mock_plan(room_id, body.schedule_id)
        plan["slots"].append({"index": len(plan["slots"]), "start": body.start,
                              "stop": body.stop, "target": body.target})
        _mock_reindex(plan)
        _after_schedule_change()
        return {"ok": True, "via": "mock", "schedule_id": plan["schedule_id"],
                "plans": mock_plans.get(room_id, [])}
    entry = await _entry_for(room, body.schedule_id)
    timeslots = apply_block_add(entry.get("timeslots"), body.start, body.stop,
                                body.target, room["entity_id"])
    via = await _send_scheduler_edit(entry, timeslots)
    _after_schedule_change()
    return {"ok": True, "via": via, "schedule_id": entry["schedule_id"]}

@app.delete("/api/rooms/{room_id}/schedule/block")
async def delete_schedule_block(room_id: str, index: int,
                                schedule_id: str | None = None):
    room = await _resolve_room(room_id)
    if MOCK:
        plan = _mock_plan(room_id, schedule_id)
        if not 0 <= index < len(plan["slots"]):
            raise HTTPException(422, "slot index out of range")
        if len(plan["slots"]) <= 1:
            raise HTTPException(422, "the last block of a plan cannot be deleted")
        del plan["slots"][index]
        _mock_reindex(plan)
        _after_schedule_change()
        return {"ok": True, "via": "mock", "schedule_id": plan["schedule_id"],
                "plans": mock_plans.get(room_id, [])}
    entry = await _entry_for(room, schedule_id)
    timeslots = apply_block_delete(entry.get("timeslots"), index)
    via = await _send_scheduler_edit(entry, timeslots)
    _after_schedule_change()
    return {"ok": True, "via": via, "schedule_id": entry["schedule_id"]}

def _mock_assign_group(room_id: str, days: list[str], slots: list[dict],
                       schedule_ids: list[str] | None) -> None:
    """Mock split/merge mirroring the real path: the chosen days end up
    covered by exactly one group with these blocks; other plans lose
    those days and disappear when none are left."""
    plans = mock_plans.setdefault(room_id, [])
    day_set = set(days)
    source = [pl for pl in plans if schedule_ids and pl["schedule_id"] in schedule_ids]
    if source:
        keep = source[0]
        keep["weekdays"] = days
        for extra in source[1:]:
            plans.remove(extra)
    else:
        keep = next((pl for pl in plans
                     if _slots_signature(pl["slots"]) == _slots_signature(slots)), None)
        if keep is not None:  # merge into the identical existing group
            keep["weekdays"] = [d for d in WEEKDAYS
                                if d in set(expand_weekdays(keep["weekdays"])) | day_set]
        else:
            keep = _mock_schedule(
                f"switch.schedule_{room_id}_override",
                f"mock{len(plans) + 10:02d}", "Heizplan Abweichung",
                [{"index": i, **slot} for i, slot in enumerate(slots)], days)
            _mock_reindex(keep)
            plans.append(keep)
    for pl in list(plans):
        if pl is keep:
            continue
        remaining = [d for d in expand_weekdays(pl["weekdays"]) if d not in day_set]
        if not remaining:
            plans.remove(pl)
        else:
            pl["weekdays"] = remaining
    mock_schedules[room_id] = plans[0] if plans else None
    if not plans:
        mock_schedules.pop(room_id, None)

@app.post("/api/rooms/{room_id}/schedule/group")
async def assign_schedule_group(room_id: str, body: GroupIn):
    """Simple group model on top of Scheduler-Card plans: one group =
    identical blocks + a set of weekdays (Mo-So freely selectable).
    Assigning days to a group splits/merges the underlying plans:
    the target group is created/extended first, then every other plan
    of the room loses those days (removed when none remain), so each
    day is covered by exactly one group. With schedule_ids the existing
    group is re-dayed (extra plans of the group are consolidated);
    without, an override group with the given blocks is created, or
    merged into an identical existing group."""
    room = await _resolve_room(room_id)
    days, slots = validate_group(body)
    if MOCK:
        _mock_assign_group(room_id, days, slots, body.schedule_ids)
        _after_schedule_change()
        return {"ok": True, "via": "mock", "days": days,
                "plans": mock_plans.get(room_id, [])}
    states, entries = await asyncio.gather(
        ha_get("/states"), _scheduler_entries_or_502())
    room_plans = plans_for(room, states, entries)
    by_id = {e.get("schedule_id"): e for e in entries}
    day_set = set(days)
    source = [pl for pl in room_plans
              if body.schedule_ids and pl["schedule_id"] in body.schedule_ids]
    if body.schedule_ids and not source:
        raise HTTPException(404, "schedule group not found for this room")
    keep_id = None
    if source:
        keep = by_id[source[0]["schedule_id"]]
        keep_id = keep["schedule_id"]
        await _send_scheduler_weekdays(keep, days)
        for extra in source[1:]:  # consolidate group into one plan
            await _send_scheduler_remove(by_id[extra["schedule_id"]])
    else:
        identical = next((pl for pl in room_plans
                          if _slots_signature(pl["slots"]) == _slots_signature(slots)),
                         None)
        if identical is not None:  # merge: extend the identical group
            keep = by_id[identical["schedule_id"]]
            keep_id = keep["schedule_id"]
            merged = [d for d in WEEKDAYS
                      if d in set(expand_weekdays(identical["weekdays"])) | day_set]
            if merged != expand_weekdays(identical["weekdays"]):
                await _send_scheduler_weekdays(keep, merged)
        else:
            await _scheduler_call("add", {
                "name": f"Heizplan {room['name']}", "weekdays": days,
                "timeslots": _timeslots_from_slots(slots, room["entity_id"])})
    source_ids = {pl["schedule_id"] for pl in source}
    for pl in room_plans:
        if pl["schedule_id"] == keep_id or pl["schedule_id"] in source_ids:
            continue
        remaining = [d for d in expand_weekdays(pl["weekdays"]) if d not in day_set]
        if remaining == expand_weekdays(pl["weekdays"]):
            continue
        if not remaining:
            await _send_scheduler_remove(by_id[pl["schedule_id"]])
        else:
            await _send_scheduler_weekdays(by_id[pl["schedule_id"]], remaining)
    _after_schedule_change()
    return {"ok": True, "days": days}

@app.post("/api/settings/away-temperature")
async def set_away_temperature(body: AwayIn, request: Request):
    """Adjustable Abwesend temperature, persisted in the state file.
    Applied immediately (one batched call) when Away is active.
    Returns the rooms payload so the frontend needs no follow-up load."""
    action_state["away_temperature"] = body.temperature
    save_action_state()
    failed = []
    if action_state["active_action"] == "away":
        rooms_ = await resolve_rooms()
        result = await set_temps([(r, body.temperature) for r in rooms_])
        failed = result["failed"]
    store.patch(lambda payload: payload.update(action_payload()))
    schedule_flush()
    if store.payload:
        return _json_response(request, {"ok": not failed, "failed": failed,
                                        **store.payload})
    return {"ok": not failed, "failed": failed, **action_payload()}

async def current_targets() -> dict[str, float]:
    data = await rooms_payload()
    return {r["id"]: r["target"] for r in data["rooms"] if r.get("target") is not None}

async def resume_schedule() -> dict[str, list[dict[str, Any]]]:
    """Global 'Zeitplan fortsetzen': every room goes back to the target
    of its currently active schedule slot, ending manual overrides as
    well as the Away/Boost actions. Rooms without a known current slot
    fall back to their pre-Away/Boost target; rooms with neither are
    left untouched and reported as skipped (nothing invented). Rooms
    sharing a target are set in one batched call; a failed room is
    reported in `failed` and the action state is kept so a retry can
    still resume it (applied rooms stay applied)."""
    data = await rooms_payload()
    pairs, skipped = [], []
    for room in data["rooms"]:
        schedule = room.get("schedule") or {}
        target = schedule.get("current_target") if schedule.get("enabled") else None
        if target is None:
            target = action_state["previous_targets"].get(room["id"])
        if target is None:
            skipped.append({"id": room["id"], "name": room["name"]})
            continue
        pairs.append((room, float(target)))
    result = await set_temps(pairs)
    resumed = [{"id": room["id"], "name": room["name"], "temperature": t}
               for room, t in pairs if room["id"] in result["applied"]]
    if not result["failed"]:
        action_state["active_action"] = None
        action_state["boost_until"] = None
        action_state["previous_targets"] = {}
        save_action_state()
        store.patch(lambda payload: payload.update(action_payload()))
    schedule_flush()
    return {"resumed": resumed, "skipped": skipped, "failed": result["failed"]}

async def expire_boost_if_needed() -> bool:
    """Boost ends after one hour by resuming the schedule globally."""
    until = action_state.get("boost_until")
    if action_state["active_action"] != "boost" or not until or until > time.time():
        return False
    async with _action_lock:
        until = action_state.get("boost_until")
        if action_state["active_action"] != "boost" or not until or until > time.time():
            return False
        try:
            result = await resume_schedule()
        except Exception as exc:  # noqa: BLE001 - logged, retried by the watcher
            print(f"Climara: Boost auto-return failed, will retry: {exc}")
            return False
        if result["failed"]:
            print(f"Climara: Boost auto-return incomplete: {result['failed']}")
            return False
        return True

async def boost_watcher() -> None:
    while True:
        try:
            await expire_boost_if_needed()
            until = action_state.get("boost_until")
            if action_state["active_action"] == "boost" and until:
                await asyncio.sleep(min(1.0, max(0.2, until - time.time())))
            else:
                await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - watcher must keep running
            print(f"Climara: Boost watcher error: {exc}")
            await asyncio.sleep(30.0)

@app.post("/api/action")
async def run_action(body: ActionIn, request: Request):
    """Actions, not modes: 'resume' returns every room to its current
    schedule slot (clearing manual overrides, Away and Boost), 'away'
    lowers all rooms to the away temperature, 'boost' raises all rooms
    to at least 23° for one hour and then resumes the schedule.
    Away is one batched HA call, Boost/Resume group by target and
    dispatch concurrently. The response carries the rooms payload, so
    the frontend needs no follow-up load."""
    if body.action not in {"resume", "away", "boost"}:
        raise HTTPException(422, "action must be resume, away or boost")
    await expire_boost_if_needed()
    if body.action == "resume":
        result = await resume_schedule()
        payload = {"ok": not result["failed"], **store.payload, **result}
        return _json_response(request, payload)
    rooms_ = await resolve_rooms()
    if action_state["active_action"] is None:
        action_state["previous_targets"] = await current_targets()
    if body.action == "away":
        pairs = [(r, action_state["away_temperature"]) for r in rooms_]
    else:
        pairs = [(r, min(26.0, max(
            action_state["previous_targets"].get(r["id"], 21.0), 23.0)))
            for r in rooms_]
    result = await set_temps(pairs)
    if result["failed"]:
        # Applied rooms stay applied; the action is not marked active
        # (previous_targets are kept for a retry), as before.
        payload = {"ok": False, **store.payload, "failed": result["failed"]}
        return JSONResponse(payload, status_code=502)
    action_state["active_action"] = body.action
    action_state["boost_until"] = time.time() + BOOST_SECONDS if body.action == "boost" else None
    save_action_state()
    store.patch(lambda payload: payload.update(action_payload()))
    schedule_flush()
    return _json_response(request, {"ok": True, **store.payload})


# --- History (Verlauf) -------------------------------------------------
# One day of Recorder data per room: current/target temperature and
# humidity series, heating periods (hvac_action when the thermostat
# reports it, otherwise derived: current clearly below target), and the
# schedule segments of that weekday. HA's Recorder keeps ~10 days by
# default, so older days honestly return an empty series.

def _to_min(hhmm: Any) -> int | None:
    m = re.match(r"^(\d{1,2}):(\d{2})", str(hhmm or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None

def schedule_segments(plans: list[dict], weekday: str) -> list[dict]:
    """[{from,to,target}] in minutes from midnight for one weekday.
    Slots wrap past midnight (split in two); a slot without stop runs
    until the next slot starts. Gaps stay empty, nothing invented."""
    segs = []
    for plan in plans:
        if weekday not in expand_weekdays(plan.get("weekdays")):
            continue
        slots = [sl for sl in plan.get("slots") or [] if _to_min(sl.get("start")) is not None]
        for slot in slots:
            start = _to_min(slot["start"])
            stop = _to_min(slot.get("stop"))
            if stop is None:
                later = sorted(x for x in (_to_min(sl.get("start")) for sl in slots)
                               if x is not None and x > start)
                stop = later[0] if later else 1440
            if stop == 0:
                stop = 1440
            if stop > start:
                segs.append({"from": start, "to": stop, "target": slot.get("target")})
            else:
                segs.append({"from": start, "to": 1440, "target": slot.get("target")})
                if stop > 0:
                    segs.append({"from": 0, "to": stop, "target": slot.get("target")})
    return sorted(segs, key=lambda x: x["from"])

def _is_heating(point: dict) -> bool:
    action = point.get("hvac_action")
    if action:
        return action == "heating"
    cur, tgt = point.get("current"), point.get("target")
    return cur is not None and tgt is not None and cur < tgt - 0.3

def heating_segments(points: list[dict], end_min: int,
                     merge_gap: int = 0) -> list[dict]:
    """Merge consecutive heating points into [{from,to}] minute ranges.
    merge_gap bridges short pauses for display (stats use merge_gap=0)."""
    segs, start = [], None
    for i, pt in enumerate(points):
        nxt = points[i + 1]["t"] if i + 1 < len(points) else end_min
        if _is_heating(pt) and start is None:
            start = pt["t"]
        if not _is_heating(pt) and start is not None:
            segs.append({"from": start, "to": pt["t"]})
            start = None
        elif _is_heating(pt) and i == len(points) - 1 and start is not None:
            segs.append({"from": start, "to": max(nxt, pt["t"])})
            start = None
    segs = [x for x in segs if x["to"] > x["from"]]
    if merge_gap:
        merged = []
        for seg in segs:
            if merged and seg["from"] - merged[-1]["to"] <= merge_gap:
                merged[-1]["to"] = seg["to"]
            else:
                merged.append(dict(seg))
        segs = merged
    return segs

def _float_or_none(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None

def _plausible(v: float | None, lo: float, hi: float) -> float | None:
    return v if v is not None and lo <= v <= hi else None

def parse_ha_history(raw: Any, climate_eid: str, humidity_eid: str | None,
                     temperature_eid: str | None,
                     day_start: datetime, day_end: datetime) -> list[dict]:
    """HA /history/period response -> [{t,current,target,humidity,
    hvac_action}] with t in minutes from local midnight.

    Two HA quirks matter here (both seen live in 0.5.0):
    - Attribute-only changes (current_temperature, humidity, target)
      keep the old `last_changed` (that is when the state value, e.g.
      "heat", last changed); the row time is `last_updated`. Sorting /
      timestamping by last_changed collapses hours of attribute rows
      onto one minute and draws flat lines plus vertical spikes.
    - Without significant_changes_only=0 HA only returns significant
      (state) changes, so attribute series stay stale for hours. The
      endpoint therefore always sends significant_changes_only=0.
    Entries before midnight only seed the carry-forward state; the
    midnight seed is the state as of day_start, never the first later
    change copied backwards."""
    by_entity = {}
    if isinstance(raw, list):
        for series in raw:
            if isinstance(series, list) and series and isinstance(series[0], dict):
                by_entity[series[0].get("entity_id")] = series
    events = []
    for eid, kind in ((climate_eid, "climate"), (humidity_eid, "humidity"),
                      (temperature_eid, "temperature")):
        for entry in by_entity.get(eid) or []:
            if not isinstance(entry, dict):
                continue
            stamp = entry.get("last_updated") or entry.get("last_changed")
            try:
                when = datetime.fromisoformat(str(stamp))
            except ValueError:
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=UTC)
            events.append((when, kind, entry))
    events.sort(key=lambda x: x[0])
    state = {"current": None, "target": None, "humidity": None, "hvac_action": None}
    points = []
    seeded = False
    for when, kind, entry in events:
        if when >= day_end:
            break
        if when >= day_start and not seeded:
            seeded = True
            if any(v is not None for v in state.values()):
                points.append({"t": 0, **state})
        attrs = entry.get("attributes") or {}
        if kind == "climate":
            if entry.get("state") in ("unavailable", "unknown"):
                state.update(current=None, target=None, hvac_action=None)
                if not humidity_eid:
                    state["humidity"] = None
            elif attrs:
                # Recorder rows carry the full attribute dict: a missing
                # key means "not reported", not "unchanged" -- carrying
                # a stale hvac_action/target forward would invent
                # heating periods and target plateaus.
                if not temperature_eid:
                    state["current"] = _plausible(
                        _float_or_none(attrs.get("current_temperature")), 0, 40)
                state["target"] = _plausible(
                    _float_or_none(attrs.get("temperature")), 5, 35)
                state["hvac_action"] = attrs.get("hvac_action")
                if attrs.get("current_humidity") is not None or not humidity_eid:
                    state["humidity"] = _plausible(
                        _float_or_none(attrs.get("current_humidity")), 0, 100)
        elif kind == "temperature":
            value = _plausible(_float_or_none(entry.get("state")), 0, 40)
            if value is not None or entry.get("state") in ("unavailable", "unknown"):
                state["current"] = value
        else:
            value = _plausible(_float_or_none(entry.get("state")), 0, 100)
            if value is not None or entry.get("state") in ("unavailable", "unknown"):
                state["humidity"] = value
        if when < day_start:
            continue
        t = int((when - day_start).total_seconds() // 60)
        point = {"t": min(1440, max(0, t)), **state}
        if points and points[-1]["t"] == point["t"]:
            points[-1] = point
        elif not points or any(points[-1][k] != point[k] for k in state):
            points.append(point)
    if not seeded and any(v is not None for v in state.values()):
        points.append({"t": 0, **state})
    return points

def thin_history_points(points: list[dict], min_gap: int = 3) -> list[dict]:
    """Cap the series sent to the chart (Recorder with every attribute
    change can return thousands of rows): keep first/last, every
    target/hvac_action change, and at most one point per min_gap
    minutes otherwise. Stats/heating are computed before thinning."""
    if len(points) <= 2:
        return points
    kept = [points[0]]
    for pt in points[1:-1]:
        prev = kept[-1]
        if (pt["t"] - prev["t"] >= min_gap
                or pt.get("target") != prev.get("target")
                or pt.get("hvac_action") != prev.get("hvac_action")):
            kept.append(pt)
    kept.append(points[-1])
    return kept

def history_stats(points: list[dict], heating: list[dict], end_min: int) -> dict:
    """Time-weighted averages over the covered part of the day."""
    def weighted(key):
        total = span = 0.0
        for i, pt in enumerate(points):
            nxt = points[i + 1]["t"] if i + 1 < len(points) else end_min
            dur = max(0, min(nxt, end_min) - pt["t"])
            if pt.get(key) is not None and dur:
                total += pt[key] * dur
                span += dur
        return round(total / span, 1) if span else None
    return {"avg_current": weighted("current"),
            "avg_humidity": (round(weighted("humidity"))
                             if weighted("humidity") is not None else None),
            "heating_minutes": sum(x["to"] - x["from"] for x in heating)}

def mock_history(room_id: str, day: _date, weekday: str, end_min: int) -> dict:
    """Deterministic mock day: temperature lags the schedule target,
    a ventilation dip late morning, humidity moves inversely."""
    plans = mock_plans.get(room_id, [])
    segs = schedule_segments(plans, weekday)
    base_target = mock_state[room_id]["target"]
    seed = (day.toordinal() % 7) * 0.13 + len(room_id) * 0.07
    def target_at(t):
        for seg in segs:
            if seg["from"] <= t < seg["to"] and seg["target"] is not None:
                return seg["target"]
        return base_target
    points, current = [], target_at(0) + 0.9
    for t in range(0, end_min + 1, 15):
        target = target_at(t)
        current += (target - current) * 0.16
        dip = 2.6 * math.exp(-((t - 585) / 26) ** 2) if room_id == "living_room" else \
            1.4 * math.exp(-((t - 795) / 22) ** 2)
        wiggle = 0.12 * math.sin(t / 95 + seed)
        cur = round(current - dip + wiggle, 1)
        hum = round(mock_state[room_id]["humidity"] + 5 * math.sin(t / 240 + seed)
                    - dip * 3.2)
        points.append({"t": t, "current": cur, "target": target,
                       "humidity": max(25, min(75, hum)), "hvac_action": None})
    heating = heating_segments(points, end_min)
    return {"points": points, "heating": heating, "schedule": segs,
            "stats": history_stats(points, heating, end_min)}

HISTORY_CACHE_MAX = 32
HISTORY_TODAY_TTL = 60.0


@app.get("/api/rooms/{room_id}/history")
async def room_history(room_id: str, date: str | None = None,
                       tz: str = "Europe/Berlin",
                       request: Request = None):  # type: ignore[assignment]
    """Verlauf for one local day. `date` is YYYY-MM-DD in `tz` (the
    browser's timezone); series come from the HA Recorder. Past days
    are cached (LRU, invalidated by plan edits), today for 60 s; the
    serialized body is served gzip + ETag/304."""
    room = await _resolve_room(room_id)
    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "unknown timezone")
    try:
        day = _date.fromisoformat(date) if date else datetime.now(zone).date()
    except ValueError:
        raise HTTPException(422, "date must be YYYY-MM-DD")
    today = datetime.now(zone).date()
    if day > today:
        raise HTTPException(422, "date is in the future")
    cache_key = (room_id, day.isoformat(), tz)
    cached = _history_cache.get(cache_key)
    if cached is not None:
        at, body, body_gz, etag = cached
        if day < today or time.monotonic() - at < HISTORY_TODAY_TTL:
            _history_cache.move_to_end(cache_key)
            return _cached_response(request, body, body_gz, etag,
                                    "application/json", "no-cache")
    day_start = datetime(day.year, day.month, day.day, tzinfo=zone)
    day_end = day_start + timedelta(days=1)
    end_min = 1440 if day < today else int(
        (datetime.now(zone) - day_start).total_seconds() // 60)
    weekday = WEEKDAYS[day.weekday()]
    payload = {"room_id": room_id, "date": day.isoformat(), "tz": tz,
               "retention_days": 10}
    if MOCK:
        result = {**payload, **mock_history(room_id, day, weekday, end_min)}
    else:
        states, entries = await fetch_states_and_entries()
        plans = plans_for(room, states, entries)
        climate_state = next((s for s in states
                              if s["entity_id"] == room["entity_id"]), {})
        humidity_eid = None
        if (climate_state.get("attributes") or {}).get("current_humidity") is None:
            sensor = humidity_sensor_for(room, states)
            humidity_eid = sensor["entity_id"] if sensor else None
        temp_sensor = temperature_sensor_for(room, states)
        temperature_eid = temp_sensor["entity_id"] if temp_sensor else None
        entity_ids = [room["entity_id"]] + [
            eid for eid in (humidity_eid, temperature_eid) if eid]
        # significant_changes_only=0 is essential: by default HA only
        # returns significant (state) changes and attribute series
        # (current_temperature/humidity/target) would stay stale for hours.
        query = urlencode({"filter_entity_id": ",".join(entity_ids),
                           "significant_changes_only": "0",
                           "end_time": day_end.astimezone(UTC).isoformat()})
        start_iso = day_start.astimezone(UTC).isoformat()
        try:
            raw = await ha_get(f"/history/period/{start_iso}?{query}")
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - surfaced as 502 below
            raise HTTPException(502, f"history failed: {exc}")
        points = parse_ha_history(raw, room["entity_id"], humidity_eid,
                                  temperature_eid, day_start, day_end)
        heating = heating_segments(points, end_min)
        result = {**payload, "points": thin_history_points(points),
                  "heating": heating_segments(points, end_min, merge_gap=5),
                  "schedule": schedule_segments(plans, weekday),
                  "stats": history_stats(points, heating, end_min)}
    body, body_gz, etag = _serialize(result)
    _history_cache[cache_key] = (time.monotonic(), body, body_gz, etag)
    _history_cache.move_to_end(cache_key)
    while len(_history_cache) > HISTORY_CACHE_MAX:
        _history_cache.popitem(last=False)
    return _cached_response(request, body, body_gz, etag,
                            "application/json", "no-cache")


# ---------------------------------------------------------------- static
# Assets are prebuilt and committed; compress them once in memory at
# startup (gzip level 6) instead of shipping .gz files, and serve the
# cached bytes with immutable caching + ETag. No duplicate /static
# mount: index.html references ./assets/... only.
STATIC = BASE / "static"
_MEDIA_TYPES = {".js": "text/javascript", ".css": "text/css",
                ".html": "text/html", ".svg": "image/svg+xml",
                ".png": "image/png", ".json": "application/json"}
_static_cache: dict[str, dict] = {}


def _build_static_cache() -> None:
    _static_cache.clear()
    if not STATIC.exists():
        return
    for path in sorted(STATIC.rglob("*")):
        if not path.is_file():
            continue
        body = path.read_bytes()
        _static_cache[path.relative_to(STATIC).as_posix()] = {
            "body": body,
            "body_gz": gzip.compress(body, 6),
            "etag": hashlib.sha256(body).hexdigest()[:32],
            "media_type": _MEDIA_TYPES.get(path.suffix, "application/octet-stream"),
        }


_build_static_cache()


@app.get("/assets/{name}")
async def asset(name: str, request: Request):
    entry = _static_cache.get(f"assets/{name}")
    if entry is None:
        return JSONResponse({"detail": "Not found"}, status_code=404)
    # Vite asset filenames are content-hashed: cache forever.
    return _cached_response(request, entry["body"], entry["body_gz"],
                            entry["etag"], entry["media_type"],
                            "public, max-age=31536000, immutable")


@app.get("/")
@app.get("/index.html")
async def index(request: Request):
    entry = _static_cache.get("index.html")
    if entry is None:
        return JSONResponse({"detail": "Frontend not built"}, status_code=503)
    return _cached_response(request, entry["body"], entry["body_gz"],
                            entry["etag"], entry["media_type"], "no-cache")

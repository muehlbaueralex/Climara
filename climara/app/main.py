import asyncio, copy, json, os, re, time, unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
HA_API = os.getenv("HA_API_URL", "http://supervisor/core/api")
HA_WS = os.getenv("HA_WS_URL", "ws://supervisor/core/websocket")  # reserved for live updates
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
    except Exception:
        return {}

OPTS = load_options()
MOCK = bool(OPTS.get("mock_mode", os.getenv("MOCK_MODE") == "1"))
ROOMS_CFG = OPTS.get("rooms") or DEFAULT_ROOMS

mock_state = {
    "living_room": {"current": 22.5, "target": 23.0, "humidity": 44, "state": "heat"},
    "bedroom": {"current": 22.5, "target": 23.5, "humidity": 46, "state": "heat"},
    "bathroom": {"current": 23.0, "target": 24.0, "humidity": 55, "state": "heat"},
    "bathroom_2": {"current": 22.5, "target": 22.7, "humidity": 48, "state": "heat"},
}
mode_state = {"mode": "home", "previous_targets": {}, "boost_until": None}
_mode_lock = asyncio.Lock()

def load_mode_state() -> None:
    try:
        data = json.loads(STATE_FILE.read_text())
    except Exception:
        return
    if data.get("mode") in {"home", "away", "boost"}:
        mode_state["mode"] = data["mode"]
    targets = data.get("previous_targets")
    if isinstance(targets, dict):
        mode_state["previous_targets"] = {
            str(k): float(v) for k, v in targets.items()
            if isinstance(v, (int, float)) and 16 <= float(v) <= 26
        }
    until = data.get("boost_until")
    mode_state["boost_until"] = float(until) if isinstance(until, (int, float)) else None
    if mode_state["mode"] != "boost":
        mode_state["boost_until"] = None

def save_mode_state() -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(STATE_FILE.suffix + ".tmp")
        tmp.write_text(json.dumps(mode_state))
        tmp.replace(STATE_FILE)
    except OSError as exc:
        print(f"Climara: could not persist mode state: {exc}")

def mode_payload() -> dict[str, Any]:
    until = mode_state.get("boost_until") if mode_state["mode"] == "boost" else None
    return {
        "mode": mode_state["mode"],
        "boost_until": until,
        "boost_until_iso": datetime.fromtimestamp(until, timezone.utc).isoformat() if until else None,
        "boost_remaining_seconds": max(0, round(until - time.time())) if until else None,
    }

load_mode_state()

# Mock Scheduler-Card plans (switch.schedule_* shape plus the structured
# schedule_id/slots the scheduler-component list API provides) so the
# Zeitplan section and slot editing can be verified without Home
# Assistant. bathroom_2 intentionally has none to exercise the honest
# empty state. Edits mutate these dicts, so a mock edit persists across
# GET /api/rooms for the life of the process.
def _mock_schedule(entity_id, schedule_id, name, slots):
    sc = {"entity_id": entity_id, "schedule_id": schedule_id, "name": name,
          "enabled": True, "state": "on", "next_trigger": None,
          "current_slot": 0, "next_slot": 1 if len(slots) > 1 else 0,
          "slots": slots, "weekdays": ["daily"]}
    _mock_refresh(sc)
    return sc

def _mock_refresh(sc: dict) -> None:
    sc["timeslots"] = [f"{s['start']} – {s['stop']}" if s.get("stop") else s["start"]
                       for s in sc["slots"]]
    ns = sc.get("next_slot")
    if isinstance(ns, int) and 0 <= ns < len(sc["slots"]):
        sc["next_time"] = sc["slots"][ns]["start"]
        sc["next_target"] = sc["slots"][ns]["target"]

mock_schedules = {
    "living_room": _mock_schedule(
        "switch.schedule_wohnzimmer", "mock01", "Heizplan Wohnzimmer",
        [{"index": 0, "start": "06:00", "stop": "22:00", "target": 23.0},
         {"index": 1, "start": "22:00", "stop": "06:00", "target": 20.0}]),
    "bedroom": _mock_schedule(
        "switch.schedule_schlafzimmer", "mock02", "Heizplan Schlafzimmer",
        [{"index": 0, "start": "06:30", "stop": "21:30", "target": 21.5},
         {"index": 1, "start": "21:30", "stop": "06:30", "target": 19.0}]),
    "bathroom": _mock_schedule(
        "switch.schedule_bad", "mock03", "Heizplan Bad",
        [{"index": 0, "start": "05:30", "stop": "22:00", "target": 24.0},
         {"index": 1, "start": "22:00", "stop": "05:30", "target": 20.0}]),
}

app = FastAPI(title="Climara")

class TempIn(BaseModel):
    temperature: float = Field(ge=16, le=26)

class ModeIn(BaseModel):
    mode: str
    room_id: str | None = None

class SlotIn(BaseModel):
    index: int = Field(ge=0)
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    target: float = Field(ge=16, le=26)

def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^a-z0-9]+", "_", "".join(c for c in s if not unicodedata.combining(c))).strip("_")

async def ha_get(path: str):
    if not TOKEN:
        raise HTTPException(503, "SUPERVISOR_TOKEN missing")
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(f"{HA_API}{path}", headers={"Authorization": f"Bearer {TOKEN}"})
        r.raise_for_status()
        return r.json()

async def ha_service(domain: str, service: str, data: dict):
    if not TOKEN:
        raise HTTPException(503, "SUPERVISOR_TOKEN missing")
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(f"{HA_API}/services/{domain}/{service}", json=data,
                         headers={"Authorization": f"Bearer {TOKEN}"})
        r.raise_for_status()
        return r.json()

async def ha_post(path: str, data: dict) -> httpx.Response:
    """POST to the HA API without raising on HTTP errors, so callers can
    branch on the status code (e.g. scheduler/edit 404 -> service)."""
    if not TOKEN:
        raise HTTPException(503, "SUPERVISOR_TOKEN missing")
    async with httpx.AsyncClient(timeout=10) as c:
        return await c.post(f"{HA_API}{path}", json=data,
                            headers={"Authorization": f"Bearer {TOKEN}"})

async def fetch_scheduler_entries() -> list[dict]:
    """nielsfaber scheduler-component: GET /api/scheduler/list returns the
    stored schedules (schedule_id, name, weekdays, timeslots, ...). Via
    the supervisor proxy HA_API already ends in /api, so /scheduler/list."""
    if not TOKEN:
        raise HTTPException(503, "SUPERVISOR_TOKEN missing")
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(f"{HA_API}/scheduler/list",
                        headers={"Authorization": f"Bearer {TOKEN}"})
        r.raise_for_status()
        data = r.json()
    if isinstance(data, dict):
        data = data.get("schedules") or data.get("data") or []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []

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
    name = state.get("attributes", {}).get("friendly_name") or state["entity_id"].split(".", 1)[1].replace("_", " ").title()
    return re.sub(r"\s+(thermostat|climate|heizung|temperaturregler)$", "", name, flags=re.I).strip() or name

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

async def resolve_rooms(states: list[dict] | None = None) -> list[dict]:
    """Configured rooms first (DE/EN aliases); fallback to all climate.* entities."""
    if MOCK:
        return [{**cfg, "type": room_type(cfg["id"], cfg["name"]), "entity_id": cfg.get("entity_id") or f"climate.{cfg['id']}"} for cfg in ROOMS_CFG]
    if states is None:
        states = await ha_get("/states")
    climates = [s for s in states if s["entity_id"].startswith("climate.") and s.get("state") != "unavailable"]
    used, out = set(), []
    for cfg in ROOMS_CFG:
        eid = cfg.get("entity_id") or ""
        if eid and eid not in {s["entity_id"] for s in climates}:
            eid = ""
        if not eid:
            hit = next((s for s in climates if s["entity_id"] not in used and matches(cfg, s)), None)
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
            out.append({**cfg, "name": name, "area": name, "type": room_type(cfg["id"], name, eid), "entity_id": eid})
    if not out:
        for state in climates:
            name = clean_name(state)
            if "oben" in norm(state["entity_id"]):
                name = "Bad Oben"
            out.append({"id": norm(name) or norm(state["entity_id"]), "name": name, "area": name,
                        "type": room_type(name, state["entity_id"]), "entity_id": state["entity_id"]})
    return sorted(out, key=lambda r: (ORDER.get(norm(r["name"]), 99), r["name"]))

def humidity_for(room: dict, state: dict, states: list[dict]):
    a = state.get("attributes", {})
    for key in ("current_humidity", "humidity"):
        if a.get(key) is not None:
            return a[key]
    room_key = norm(room["name"])
    for s in states:
        if not s["entity_id"].startswith("sensor."):
            continue
        sa = s.get("attributes", {})
        if sa.get("device_class") != "humidity" and "humidity" not in norm(s["entity_id"]) and "luftfeuchtigkeit" not in norm(sa.get("friendly_name", "")):
            continue
        hay = norm(sa.get("friendly_name", "")) + "_" + norm(s["entity_id"])
        if room_key and room_key in hay:
            try:
                return float(s["state"])
            except (TypeError, ValueError):
                return None
    return None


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
    next_action = actions[next_slot] if isinstance(next_slot, int) and 0 <= next_slot < len(actions) else None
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
        "name": a.get("friendly_name") or state["entity_id"].split(".", 1)[1].replace("_", " ").title(),
        "enabled": state.get("state") not in ("off", "unavailable", "unknown"),
        "state": state.get("state"),
        "next_trigger": next_trigger if isinstance(next_trigger, str) else None,
        "next_time": next_time,
        "next_target": _action_target(next_action),
        "current_slot": a.get("current_slot"),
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
        is_scheduler = eid.startswith("switch.schedule") or eid.startswith("schedule.") or "next_trigger" in a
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
               "current_slot": None, "next_slot": None,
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

def apply_slot_edit(timeslots: Any, index: int, start: str, target: float,
                    climate_eid: str) -> list[dict]:
    """Deep-copy the entry's timeslots and change only slot `index`'s start
    and its temperature action, preserving every other slot, action,
    condition and stop time. The edit API replaces all timeslots, so the
    full modified list is what gets sent; weekdays/name/etc. are not sent
    and stay untouched server-side."""
    if not isinstance(timeslots, list) or not 0 <= index < len(timeslots):
        raise HTTPException(422, "slot index out of range")
    slots = copy.deepcopy(timeslots)
    slot = slots[index]
    if not isinstance(slot, dict):
        raise HTTPException(422, "slot is not editable")
    slot["start"] = start
    actions = [a for a in slot.get("actions") or [] if isinstance(a, dict)]
    pick = next((a for a in actions if climate_eid in _action_entities(a)
                 and _action_target(a) is not None), None)
    if pick is None:
        pick = next((a for a in actions if _action_target(a) is not None), None)
    if pick is None:
        pick = next((a for a in actions if climate_eid in _action_entities(a)
                     and a.get("service") == "climate.set_temperature"), None)
    if pick is None:
        raise HTTPException(422, "this slot has no temperature action to edit")
    data = pick.get("service_data") if isinstance(pick.get("service_data"), dict) else {}
    data["temperature"] = target
    pick["service_data"] = data
    # Keep only schema fields (start/stop/conditions/actions/condition_type;
    # service/entity_id/service_data) and drop nulls the stored entry
    # carries (stop: null etc.), which the edit schema may reject.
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

@app.get("/api/health")
async def health():
    await expire_boost_if_needed()
    return {"ok": True, "mock": MOCK, **mode_payload()}

@app.get("/api/rooms")
async def rooms():
    await expire_boost_if_needed()
    all_states = [] if MOCK else await ha_get("/states")
    entries: list[dict] = []
    if not MOCK:
        try:
            entries = await fetch_scheduler_entries()
        except Exception as exc:  # no scheduler-component: read-only plans
            print(f"Climara: scheduler list unavailable, slots read-only: {exc}")
    resolved = await resolve_rooms(all_states)
    result = []
    states = {s["entity_id"]: s for s in all_states}
    for cfg in resolved:
        if MOCK:
            m = mock_state[cfg["id"]]
            result.append({**cfg, **m, "schedule": mock_schedules.get(cfg["id"])})
        else:
            s = states.get(cfg["entity_id"], {})
            a = s.get("attributes", {})
            result.append({**cfg, "state": s.get("state", "unavailable"),
                           "current": a.get("current_temperature"),
                           "target": a.get("temperature"),
                           "humidity": humidity_for(cfg, s, all_states),
                           "schedule": schedules_for(cfg, all_states, entries)})
    return {**mode_payload(), "rooms": result}

async def set_temp(room_id: str, temperature: float):
    if not 16 <= temperature <= 26:
        raise HTTPException(422, "temperature must be 16-26")
    resolved = await resolve_rooms()
    room = next((r for r in resolved if r["id"] == room_id), None)
    if not room or not room["entity_id"]:
        raise HTTPException(404, "room/entity not found")
    if MOCK:
        mock_state[room_id]["target"] = temperature
    else:
        await ha_service("climate", "set_temperature",
                         {"entity_id": room["entity_id"], "temperature": temperature})
    return {"ok": True, "room_id": room_id, "temperature": temperature}

@app.post("/api/rooms/{room_id}/temperature")
async def room_temperature(room_id: str, body: TempIn):
    return await set_temp(room_id, body.temperature)

@app.post("/api/rooms/{room_id}/schedule/slot")
async def edit_schedule_slot(room_id: str, body: SlotIn):
    """Edit one slot (start + target) of the room's Scheduler-Card plan.
    Real mode: POST {HA_API}/scheduler/edit with schedule_id + the full
    modified timeslots; on HTTP 404 (older component without the HTTP
    API) fall back to the scheduler.edit service with the same payload."""
    resolved = await resolve_rooms()
    room = next((r for r in resolved if r["id"] == room_id), None)
    if not room:
        raise HTTPException(404, "room not found")
    if MOCK:
        sc = mock_schedules.get(room_id)
        if not sc or not sc.get("slots"):
            raise HTTPException(404, "no schedule for this room")
        if not 0 <= body.index < len(sc["slots"]):
            raise HTTPException(422, "slot index out of range")
        sc["slots"][body.index].update(start=body.start, target=body.target)
        _mock_refresh(sc)
        return {"ok": True, "via": "mock", "schedule_id": sc["schedule_id"],
                "index": body.index, "start": body.start, "target": body.target,
                "schedule": sc}
    states = await ha_get("/states")
    try:
        entries = await fetch_scheduler_entries()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"scheduler list failed: {exc}")
    switch = schedules_for(room, states, [])
    entry = match_scheduler_entry(room, entries,
                                  switch["entity_id"] if switch else None)
    if not entry or not entry.get("schedule_id"):
        raise HTTPException(404, "no editable Scheduler-Card plan found for this room")
    timeslots = apply_slot_edit(entry.get("timeslots"), body.index,
                                body.start, body.target, room["entity_id"])
    payload = {"schedule_id": entry["schedule_id"], "timeslots": timeslots}
    via = "http"
    try:
        resp = await ha_post("/scheduler/edit", payload)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"scheduler edit failed: {exc}")
    if resp.status_code == 404:
        via = "service"
        try:
            await ha_service("scheduler", "edit", payload)
        except httpx.HTTPError as exc:
            raise HTTPException(502, f"scheduler.edit service failed: {exc}")
    elif resp.status_code >= 400:
        raise HTTPException(502, f"scheduler edit failed (HTTP {resp.status_code}): "
                                 f"{resp.text[:200]}")
    return {"ok": True, "via": via, "schedule_id": entry["schedule_id"],
            "index": body.index, "start": body.start, "target": body.target}

async def current_targets() -> dict[str, float]:
    data = await rooms()
    return {r["id"]: r["target"] for r in data["rooms"] if r.get("target") is not None}

async def restore_previous_targets(ids: list[str] | None = None) -> None:
    for rid, target in list(mode_state["previous_targets"].items()):
        if ids is None or rid in ids:
            await set_temp(rid, target)
    mode_state["previous_targets"] = {}

async def expire_boost_if_needed() -> bool:
    """Auto-return from Boost after one hour, restoring pre-Boost targets."""
    until = mode_state.get("boost_until")
    if mode_state["mode"] != "boost" or not until or until > time.time():
        return False
    async with _mode_lock:
        until = mode_state.get("boost_until")
        if mode_state["mode"] != "boost" or not until or until > time.time():
            return False
        try:
            await restore_previous_targets()
        except Exception as exc:  # keep expired Boost state; watcher retries
            print(f"Climara: Boost auto-return failed, will retry: {exc}")
            return False
        mode_state["mode"] = "home"
        mode_state["boost_until"] = None
        save_mode_state()
        return True

async def boost_watcher() -> None:
    while True:
        try:
            await expire_boost_if_needed()
            until = mode_state.get("boost_until")
            if mode_state["mode"] == "boost" and until:
                await asyncio.sleep(min(1.0, max(0.2, until - time.time())))
            else:
                # Poll briefly so a newly started Boost is noticed promptly.
                await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"Climara: Boost watcher error: {exc}")
            await asyncio.sleep(30.0)

@app.on_event("startup")
async def start_boost_watcher() -> None:
    asyncio.create_task(boost_watcher())

@app.post("/api/mode")
async def set_mode(body: ModeIn):
    if body.mode not in {"home", "away", "boost"}:
        raise HTTPException(422, "mode must be home, away or boost")
    await expire_boost_if_needed()
    ids = [body.room_id] if body.room_id else [r["id"] for r in await resolve_rooms()]
    if body.mode in {"away", "boost"}:
        # Remember pre-mode targets once so returning home actually restores
        # them instead of leaving rooms at the away/boost temperature.
        if mode_state["mode"] == "home":
            mode_state["previous_targets"] = await current_targets()
        for rid in ids:
            if body.mode == "away":
                await set_temp(rid, 20.0)
            else:  # boost never lowers a room that is already warmer
                prev = mode_state["previous_targets"].get(rid, 21.0)
                await set_temp(rid, min(26.0, max(prev, 23.0)))
    elif body.mode == "home" and mode_state["previous_targets"]:
        await restore_previous_targets(ids)
    mode_state["mode"] = body.mode
    mode_state["boost_until"] = time.time() + BOOST_SECONDS if body.mode == "boost" else None
    save_mode_state()
    return {"ok": True, **mode_payload()}

NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache", "Expires": "0"}

@app.middleware("http")
async def cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/index.html", "/static/index.html"):
        response.headers.update(NO_CACHE)
    elif "/assets/" in path:  # Vite content-hashed filenames
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response

@app.get("/")
async def index():
    return FileResponse(BASE / "static" / "index.html", headers=NO_CACHE)

if (BASE / "static" / "assets").exists():
    app.mount("/assets", StaticFiles(directory=BASE / "static" / "assets"), name="assets")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

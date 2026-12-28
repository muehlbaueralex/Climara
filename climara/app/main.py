import json, os, re, unicodedata
from pathlib import Path
from typing import Any
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
HA_API = os.getenv("HA_API_URL", "http://supervisor/core/api")
HA_WS = os.getenv("HA_WS_URL", "ws://supervisor/core/websocket")  # reserved for live updates
TOKEN = os.getenv("SUPERVISOR_TOKEN", "")
OPTIONS_FILE = os.getenv("OPTIONS_FILE", "/data/options.json")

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
mode_state = {"mode": "home"}

app = FastAPI(title="Climara")

class TempIn(BaseModel):
    temperature: float = Field(ge=16, le=26)

class ModeIn(BaseModel):
    mode: str
    room_id: str | None = None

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

async def resolve_rooms() -> list[dict]:
    """Return rooms with entity_id resolved via config or discovery by name/area."""
    if MOCK:
        return [{**cfg, "entity_id": cfg.get("entity_id") or f"climate.{cfg['id']}"} for cfg in ROOMS_CFG]
    states = await ha_get("/states")
    climates = [s for s in states if s["entity_id"].startswith("climate.")]
    out = []
    for cfg in ROOMS_CFG:
        eid = cfg.get("entity_id") or ""
        if not eid:
            keys = {norm(cfg["name"]), norm(cfg.get("area", "")), norm(cfg["id"])}
            for s in climates:
                friendly = norm(s.get("attributes", {}).get("friendly_name", ""))
                suffix = norm(s["entity_id"].split(".", 1)[1])
                if friendly in keys or suffix in keys:
                    eid = s["entity_id"]
                    break
        out.append({**cfg, "entity_id": eid})
    return out

@app.get("/api/health")
async def health():
    return {"ok": True, "mock": MOCK, "mode": mode_state["mode"]}

@app.get("/api/rooms")
async def rooms():
    resolved = await resolve_rooms()
    result = []
    states = {}
    if not MOCK:
        states = {s["entity_id"]: s for s in await ha_get("/states")}
    for cfg in resolved:
        if MOCK:
            m = mock_state[cfg["id"]]
            result.append({**cfg, **m})
        else:
            s = states.get(cfg["entity_id"], {})
            a = s.get("attributes", {})
            result.append({**cfg, "state": s.get("state", "unavailable"),
                           "current": a.get("current_temperature"),
                           "target": a.get("temperature"),
                           "humidity": a.get("current_humidity")})
    return {"mode": mode_state["mode"], "rooms": result}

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

@app.post("/api/mode")
async def set_mode(body: ModeIn):
    if body.mode not in {"home", "away", "boost"}:
        raise HTTPException(422, "mode must be home, away or boost")
    mode_state["mode"] = body.mode
    targets = {"away": 17.0, "boost": 23.0}
    if body.mode in targets:
        ids = [body.room_id] if body.room_id else [c["id"] for c in ROOMS_CFG]
        for rid in ids:
            await set_temp(rid, targets[body.mode])
    return {"ok": True, "mode": body.mode}

@app.get("/")
async def index():
    return FileResponse(BASE / "static" / "index.html")

if (BASE / "static" / "assets").exists():
    app.mount("/assets", StaticFiles(directory=BASE / "static" / "assets"), name="assets")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

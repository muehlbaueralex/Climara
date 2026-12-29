"""Performance wiring: batched service calls, singleflight state
store with gzip/ETag, SSE snapshot, websocket relevance filter,
history cache, resolved-room cache. HA is stubbed; mock mode is on
(conftest), so MOCK is flipped off per test where HA calls matter."""
import asyncio
import gzip
import json

import pytest
from starlette.requests import Request

from app import main

ROOMS = [
    {"id": "living_room", "name": "Living Room", "entity_id": "climate.living"},
    {"id": "bedroom", "name": "Bedroom", "entity_id": "climate.bed"},
    {"id": "bathroom", "name": "Bathroom", "entity_id": "climate.bath"},
    {"id": "bathroom_2", "name": "Bathroom 2", "entity_id": "climate.bath2"},
]


def _request(headers=None):
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "method": "GET", "path": "/",
                    "headers": raw})


@pytest.fixture
def ha_calls(monkeypatch):
    calls = []

    async def fake_service(domain, service, data):
        calls.append((domain, service, data))
        return []

    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "ha_service", fake_service)
    return calls


def test_away_batches_all_rooms_into_one_call(ha_calls):
    pairs = [(room, 20.0) for room in ROOMS]
    result = asyncio.run(main.set_temps(pairs))
    assert result == {"applied": [r["id"] for r in ROOMS], "failed": []}
    assert ha_calls == [("climate", "set_temperature", {
        "entity_id": [r["entity_id"] for r in ROOMS], "temperature": 20.0})]


def test_boost_groups_by_temperature_and_dispatches_each_group_once(ha_calls):
    pairs = [(ROOMS[0], 23.0), (ROOMS[1], 23.0),
             (ROOMS[2], 24.5), (ROOMS[3], 23.0)]
    result = asyncio.run(main.set_temps(pairs))
    assert sorted(result["applied"]) == sorted(r["id"] for r in ROOMS)
    assert len(ha_calls) == 2
    by_temp = {c[2]["temperature"]: c[2]["entity_id"] for c in ha_calls}
    assert by_temp[23.0] == ["climate.living", "climate.bed", "climate.bath2"]
    assert by_temp[24.5] == "climate.bath"  # single room stays scalar


def test_partial_failure_reports_failed_rooms_and_applies_the_rest(
        monkeypatch):
    async def flaky(domain, service, data):
        if data["temperature"] == 24.5:
            raise RuntimeError("thermostat unreachable")
        return []

    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "ha_service", flaky)
    pairs = [(ROOMS[0], 23.0), (ROOMS[2], 24.5)]
    result = asyncio.run(main.set_temps(pairs))
    assert result["applied"] == ["living_room"]
    assert [f["id"] for f in result["failed"]] == ["bathroom"]
    assert "unreachable" in result["failed"][0]["error"]


def test_dial_is_one_service_call_with_cached_resolution(monkeypatch, ha_calls):
    async def fake_resolve(states=None):
        return [dict(r) for r in ROOMS]

    monkeypatch.setattr(main, "resolve_rooms", fake_resolve)
    out = asyncio.run(main.set_temp("bedroom", 21.5))
    assert out["ok"] is True
    assert ha_calls == [("climate", "set_temperature",
                         {"entity_id": "climate.bed", "temperature": 21.5})]


def test_resolved_rooms_cached_until_invalidated(monkeypatch):
    fetches = []
    states = [{"entity_id": "climate.wohnzimmer", "state": "heat",
               "attributes": {"friendly_name": "Wohnzimmer"}}]

    async def fake_get(path, timeout=None):
        fetches.append(path)
        return states

    monkeypatch.setattr(main, "MOCK", False)
    monkeypatch.setattr(main, "ha_get", fake_get)
    main.invalidate_resolved()
    first = asyncio.run(main.resolve_rooms())
    second = asyncio.run(main.resolve_rooms())
    assert first == second
    assert len(fetches) == 1
    main.invalidate_resolved()
    asyncio.run(main.resolve_rooms())
    assert len(fetches) == 2
    main.invalidate_resolved()


def test_store_singleflight_and_etag_gzip(monkeypatch):
    builds = []

    async def fake_build():
        builds.append(1)
        await asyncio.sleep(0.01)
        return {"rooms": [{"id": "a", "target": 21.0}],
                "active_action": None, "boost_until": None,
                "away_temperature": 20.0, "boost_remaining_seconds": 42}

    monkeypatch.setattr(main, "_build_rooms_payload", fake_build)
    store = main.StateStore()

    async def run():
        await asyncio.gather(*(store.refresh() for _ in range(5)))
        await store.refresh()  # within TTL: no rebuild
        return store

    store = asyncio.run(run())
    assert len(builds) == 1
    assert "boost_remaining_seconds" not in store.payload
    assert json.loads(gzip.decompress(store.body_gz)) == store.payload

    resp = main._cached_response(
        _request({"accept-encoding": "gzip"}), store.body, store.body_gz,
        store.etag, "application/json", "no-cache")
    assert resp.headers["content-encoding"] == "gzip"
    assert resp.headers["etag"] == f'"{store.etag}"'

    resp304 = main._cached_response(
        _request({"if-none-match": f'"{store.etag}"'}), store.body,
        store.body_gz, store.etag, "application/json", "no-cache")
    assert resp304.status_code == 304
    assert resp304.body == b""


def test_store_patch_pushes_without_fetch(monkeypatch):
    async def fake_build():
        return {"rooms": [{"id": "a", "target": 20.0}],
                "active_action": None, "boost_until": None,
                "away_temperature": 20.0}

    monkeypatch.setattr(main, "_build_rooms_payload", fake_build)
    store = main.StateStore()
    asyncio.run(store.refresh())
    queue = asyncio.Queue(maxsize=4)
    main.hub.clients.add(queue)
    try:
        assert store.patch(lambda p: p["rooms"][0].update(target=22.0))
        frame = queue.get_nowait()
        assert frame.startswith(b"id: ")
        assert b'"target":22.0' in frame
        assert store.dirty  # next reader still reconciles with HA
    finally:
        main.hub.clients.discard(queue)


def test_sse_snapshot_frame():
    async def run():
        resp = await main.events()
        iterator = resp.body_iterator
        first = await asyncio.wait_for(iterator.__anext__(), timeout=5)
        await iterator.aclose()
        return first

    frame = asyncio.run(run())
    assert b"event: state" in frame or b"event: health" in frame
    assert b'"rooms"' in frame or b'"live"' in frame


def test_ws_event_relevance():
    assert main.ws_event_relevant(
        {"event": {"event_type": "entity_registry_updated"}})
    assert main.ws_event_relevant({"event": {"c": {"climate.bad": {}}}})
    assert main.ws_event_relevant(
        {"event": {"a": {"switch.schedule_bad": {}}}})
    assert not main.ws_event_relevant({"event": {"c": {"light.kitchen": {}}}})
    assert not main.ws_event_relevant({"event": {"c": {"switch.pump": {}}}})
    assert not main.ws_event_relevant({"type": "result", "success": True})
    main._relevant_entity_ids.clear()
    main._relevant_entity_ids.add("sensor.bad_luftfeuchtigkeit")
    try:
        assert main.ws_event_relevant(
            {"event": {"c": {"sensor.bad_luftfeuchtigkeit": {}}}})
        assert not main.ws_event_relevant(
            {"event": {"c": {"sensor.power": {}}}})
    finally:
        main._relevant_entity_ids.clear()


def test_history_past_day_cached_with_etag():
    main._history_cache.clear()
    resp = asyncio.run(main.room_history(
        "living_room", "2026-12-28", "Europe/Berlin",
        _request({"accept-encoding": "gzip"})))
    assert resp.headers["content-encoding"] == "gzip"
    etag = resp.headers["etag"]
    assert len(main._history_cache) == 1
    resp304 = asyncio.run(main.room_history(
        "living_room", "2026-12-28", "Europe/Berlin",
        _request({"if-none-match": etag})))
    assert resp304.status_code == 304
    main._after_schedule_change()  # plan edits invalidate history
    assert len(main._history_cache) == 0


def test_static_assets_precompressed_with_etag():
    entry = main._static_cache["index.html"]
    assert gzip.decompress(entry["body_gz"]) == entry["body"]
    resp = asyncio.run(main.asset("does-not-exist.js", _request()))
    assert resp.status_code == 404
    paths = {route.path for route in main.app.routes}
    assert "/static" not in paths
    assert "/api/events" in paths
    assert "/docs" not in paths  # docs disabled

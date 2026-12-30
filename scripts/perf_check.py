"""Deterministic performance budget check (CI-fast, no network).

Run before every push touching UI or API, and in CI:

    python3 scripts/perf_check.py

Checks, with generous thresholds so CI noise never flakes it:
  * initial-load bundle gzip total <= 100 kB, counting only what a
    first load actually fetches: climara/app/static/index.html plus
    the assets it references, plus any chunk files those referenced
    JS/CSS files in turn name. Unreferenced files under static/ are
    reported as a WARN (count and size), never a failure: snapshot
    pushes cannot delete files, so superseded hashed bundles pile up
    in the repository (82 files / ~24 MB by 0.6.2) even though no
    page loads them. The Dockerfile prunes them from the shipped
    image, so they cost repository size only, not wire or image
    size; counting them here would fail CI on history, not on the
    initial load this budget exists to protect.
  * static guards: one pooled httpx.AsyncClient, no design-system
    dependency creeping back, no shebangs in scripts/
  * mock rooms payload: size and build latency (median of 21 runs)
  * service-call batching, mirroring climara/test/test_perf.py:
    Abwesend = 1 call with an entity list, Boost groups by target
    temperature, the dial is exactly 1 call

Exit code is nonzero on any budget breach. No shebang on purpose:
snapshot pushes lose the executable bit (ruff EXE001), see AGENTS.md.
"""
import asyncio
import gzip
import json
import os
import pathlib
import re
import statistics
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATIC = ROOT / "climara" / "app" / "static"
BUNDLE_GZIP_BUDGET = 100 * 1024  # bytes, initial load total (AGENTS.md)
PAYLOAD_GZIP_BUDGET = 32 * 1024  # bytes, mock rooms payload
PAYLOAD_BUILD_BUDGET_MS = 250.0  # median mock build, generous for CI

results = []


def check(name, ok, detail):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")


# Asset references in index.html (src=/href=) and chunk filenames named
# inside referenced JS/CSS (dynamic imports, url(...) etc.).
ASSET_REF = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""")
CHUNK_REF = re.compile(r"""[A-Za-z0-9_./-]+\.(?:js|css|woff2?|png|jpe?g|svg|webp)""")


def _resolve_ref(ref, base_dir, by_name):
    """Resolve one reference to a file under STATIC, or None.

    Handles ./assets/x.js, assets/x.js, /assets/x.js and bare chunk
    filenames (x-abc123.js, as Vite names them inside JS). External
    and data: references are not files and resolve to None.
    """
    ref = ref.split("?")[0].split("#")[0]
    if not ref or "://" in ref or ref.startswith(("data:", "mailto:")):
        return None
    candidates = []
    if "/" in ref:
        candidates += [STATIC / ref.lstrip("/"), base_dir / ref]
    else:
        candidates.append(base_dir / ref)
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved.is_file() and STATIC.resolve() in resolved.parents:
            return resolved
    return by_name.get(pathlib.PurePosixPath(ref).name)


def referenced_bundle_files():
    """(referenced, missing, unreferenced) file lists under STATIC.

    Referenced = index.html + assets it names + chunk files named
    inside those assets, transitively. Missing = references from
    index.html with no file behind them (a broken first load).
    Unreferenced = everything else on disk (stale hashed bundles
    snapshot pushes could not delete).
    """
    index = STATIC / "index.html"
    all_files = sorted(p.resolve() for p in STATIC.rglob("*") if p.is_file())
    by_name = {}
    for path in all_files:
        by_name.setdefault(path.name, path)
    if not index.is_file():
        return [], ["index.html"], all_files
    referenced = {index.resolve()}
    missing = []
    queue = [index.resolve()]
    while queue:
        current = queue.pop()
        text = current.read_text(errors="ignore")
        if current == index.resolve():
            refs = ASSET_REF.findall(text)
        elif current.suffix in (".js", ".css"):
            refs = CHUNK_REF.findall(text)
        else:
            continue
        for ref in refs:
            target = _resolve_ref(ref, current.parent, by_name)
            if target is None:
                # Only index.html references must exist; a filename
                # mentioned inside JS may be a string, not a chunk.
                if current == index.resolve() and "://" not in ref \
                        and not ref.startswith("data:"):
                    missing.append(ref)
            elif target not in referenced:
                referenced.add(target)
                queue.append(target)
    unreferenced = [p for p in all_files if p not in referenced]
    return sorted(referenced), missing, unreferenced


def check_bundle():
    files, missing, stale = referenced_bundle_files()
    if not files:
        check("bundle", False, f"no index.html under {STATIC.relative_to(ROOT)}")
        return
    if missing:
        check("bundle references", False,
              f"index.html references missing file(s): {missing}")
    raw_total = gzip_total = 0
    for path in files:
        body = path.read_bytes()
        # Level 6 matches how app/main.py pre-compresses static assets.
        packed = len(gzip.compress(body, 6))
        raw_total += len(body)
        gzip_total += packed
        rel = path.relative_to(ROOT)
        print(f"      {rel}: {len(body) / 1024:.1f} kB raw, "
              f"{packed / 1024:.1f} kB gzip")
    check(
        "bundle gzip budget",
        gzip_total <= BUNDLE_GZIP_BUDGET,
        f"{gzip_total / 1024:.1f} kB gzip ({raw_total / 1024:.1f} kB raw) "
        f"<= {BUNDLE_GZIP_BUDGET // 1024} kB, referenced files only",
    )
    if stale:
        stale_raw = sum(p.stat().st_size for p in stale)
        print(f"WARN  unreferenced static files: {len(stale)} file(s), "
              f"{stale_raw / 1024 / 1024:.1f} MB raw not counted "
              f"(stale bundles snapshot pushes cannot delete; "
              f"the Dockerfile prunes them from the image)")


def check_static_guards():
    try:
        main_py = (ROOT / "climara" / "app" / "main.py").read_text()
        package = json.loads(
            (ROOT / "climara" / "frontend" / "package.json").read_text())
    except (OSError, ValueError) as exc:
        check("static guards", False, f"cannot read sources: {exc}")
        return
    clients = main_py.count("httpx.AsyncClient(")
    check("pooled HTTP client", clients == 1,
          f"{clients} AsyncClient instantiation site(s), want exactly 1")
    deps = {**package.get("dependencies", {}),
            **package.get("devDependencies", {})}
    heavy = [d for d in deps if "astryx" in d.lower()]
    check("no design-system dependency", not heavy,
          f"frontend deps {sorted(deps)}" if not heavy
          else f"removed-in-0.6.0 dependency back: {heavy}")
    shebanged = [p.name for p in sorted((ROOT / "scripts").glob("*.py"))
                 if p.read_text().startswith("#!")]
    check("no shebang scripts", not shebanged,
          "scripts/*.py shebang-free" if not shebanged
          else f"shebang in {shebanged} (snapshot push loses exec bit)")


def ensure_app_importable():
    """Re-exec under the climara venv when plain python3 lacks the app
    dependencies (CI runs this as `python3 scripts/perf_check.py` after
    `uv sync --project climara`, which creates climara/.venv)."""
    try:
        import fastapi  # noqa: F401
        return True
    except ImportError:
        pass
    if os.environ.get("PERF_CHECK_REEXEC"):
        return False
    venv_python = ROOT / "climara" / ".venv" / "bin" / "python"
    candidates = []
    if venv_python.exists():
        candidates.append([str(venv_python), __file__])
    candidates.append(["uv", "run", "--frozen", "--no-sync",
                       "--project", str(ROOT / "climara"),
                       "python", __file__])
    env = {**os.environ, "PERF_CHECK_REEXEC": "1"}
    for cmd in candidates:
        try:
            proc = subprocess.run(cmd, env=env, check=False)
        except OSError:
            continue
        raise SystemExit(proc.returncode)
    return False


def check_dynamic(importable):
    if not importable:
        check("app import", False,
              "fastapi not importable and no climara/.venv or uv found; "
              "run `uv sync --project climara` first")
        return
    os.environ.setdefault("MOCK_MODE", "1")
    os.environ.setdefault("OPTIONS_FILE", "/nonexistent/options.json")
    os.environ.setdefault("STATE_FILE", "/nonexistent/climara-state.json")
    sys.path.insert(0, str(ROOT / "climara"))
    from app import main

    # Mock payload size + build latency (pure Python, no network).
    async def build_times():
        times = []
        payload = None
        for _ in range(21):
            start = time.perf_counter()
            payload = await main._build_rooms_payload()
            times.append((time.perf_counter() - start) * 1000)
        return payload, statistics.median(times)

    payload, median_ms = asyncio.run(build_times())
    body = json.dumps(payload).encode()
    packed = len(gzip.compress(body, 6))
    check("mock payload size", packed <= PAYLOAD_GZIP_BUDGET,
          f"{packed / 1024:.1f} kB gzip ({len(body) / 1024:.1f} kB raw, "
          f"{len(payload.get('rooms', []))} rooms) "
          f"<= {PAYLOAD_GZIP_BUDGET // 1024} kB")
    check("mock payload build latency", median_ms <= PAYLOAD_BUILD_BUDGET_MS,
          f"median {median_ms:.2f} ms <= {PAYLOAD_BUILD_BUDGET_MS:.0f} ms")

    # Service-call batching, mirroring climara/test/test_perf.py.
    rooms = [
        {"id": "living_room", "name": "Living Room",
         "entity_id": "climate.living_room"},
        {"id": "bedroom", "name": "Bedroom",
         "entity_id": "climate.bedroom"},
        {"id": "bathroom", "name": "Bathroom",
         "entity_id": "climate.bathroom"},
        {"id": "bathroom_2", "name": "Bathroom 2",
         "entity_id": "climate.bathroom_2"},
    ]
    calls = []

    async def fake_service(domain, service, data):
        calls.append((domain, service, data))
        return []

    real_mock, real_service = main.MOCK, main.ha_service
    main.MOCK, main.ha_service = False, fake_service
    try:
        asyncio.run(main.set_temps([(r, 20.0) for r in rooms]))
        away_ok = calls == [("climate", "set_temperature", {
            "entity_id": [r["entity_id"] for r in rooms],
            "temperature": 20.0})]
        check("Abwesend batching", away_ok,
              f"{len(calls)} service call(s) for {len(rooms)} rooms, want 1 "
              "with an entity list")

        calls.clear()
        pairs = [(rooms[0], 23.0), (rooms[1], 23.0),
                 (rooms[2], 24.5), (rooms[3], 23.0)]
        asyncio.run(main.set_temps(pairs))
        by_temp = {c[2]["temperature"]: c[2]["entity_id"] for c in calls}
        boost_ok = (
            len(calls) == 2
            and by_temp.get(23.0) == ["climate.living_room",
                                      "climate.bedroom",
                                      "climate.bathroom_2"]
            and by_temp.get(24.5) == "climate.bathroom")
        check("Boost grouping", boost_ok,
              f"{len(calls)} service call(s) for 2 target temperatures, "
              "want 2 grouped calls")

        calls.clear()

        async def fake_resolve(states=None):
            return [dict(r) for r in rooms]

        real_resolve = main.resolve_rooms
        main.resolve_rooms = fake_resolve
        try:
            asyncio.run(main.set_temp("bedroom", 21.5))
        finally:
            main.resolve_rooms = real_resolve
        check("dial single call", len(calls) == 1,
              f"{len(calls)} service call(s) for one dial set, want 1")
    finally:
        main.MOCK, main.ha_service = real_mock, real_service


def main():
    started = time.perf_counter()
    # Before any output: this may re-exec under climara/.venv.
    importable = ensure_app_importable()
    check_bundle()
    check_static_guards()
    check_dynamic(importable)
    elapsed = time.perf_counter() - started
    passed = sum(results)
    print(f"\n{'PASS' if all(results) else 'FAIL'}  perf_check: "
          f"{passed}/{len(results)} checks passed in {elapsed:.1f} s")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())

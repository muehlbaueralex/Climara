# Stack

- Frontend: React 19 + Vite (own components/CSS, no design-system dependency since 0.6.0), prebuilt and committed under `climara/app/static` (no Node build on device).
- Backend: Python FastAPI, Supervisor proxy, HA websocket change trigger + SSE push, uv (`pyproject.toml` + `uv.lock`); pytest + ruff as uv dev dependencies (`cd climara && uv run pytest`), excluded from the Docker image via `uv sync --no-dev`.
- Deploy: Home Assistant app, GHCR image built by GitHub Actions, Ingress, s6-overlay service.

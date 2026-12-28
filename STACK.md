# Stack

- Frontend: React 19 + Vite + Astryx, prebuilt and committed under `climara/app/static` (no Node build on device).
- Backend: Python FastAPI, Supervisor proxy, uv (`pyproject.toml` + `uv.lock`).
- Deploy: Home Assistant app, GHCR image built by GitHub Actions, Ingress, s6-overlay service.

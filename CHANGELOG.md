# Changelog

## 0.1.3
- Migrate backend dependencies to uv: pyproject.toml + uv.lock, pinned uv in Dockerfile, uv sync --frozen.

## 0.1.2
- Fix install: Python venv (PEP 668), musl-wheel-compatible dependencies, version/label alignment.
## 0.1.0
- Initial public release preparation as Climara.
- Home Assistant app with Ingress, React frontend, FastAPI backend.
- Configurable rooms, Home/Away/Boost, isometric room visuals.

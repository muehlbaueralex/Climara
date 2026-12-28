FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

# Frontend is prebuilt and committed under app/static (index.html +
# assets), so the image build needs no Node stage on the device.
# Rebuild with: cd frontend && npm ci && npm run build, then copy
# dist/index.html and dist/assets into app/static.

# uv (pinned) for fast, reproducible installs from uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

# Isolated venv: Alpine system Python is externally managed (PEP 668).
# uv sync --frozen installs exactly the locked deps into /opt/venv.
# All deps ship cp314 musllinux wheels (pydantic-core) or are pure
# Python, so no compiler/Rust is needed. uvicorn without [standard]
# extras (uvloop/httptools would need native builds on musl/aarch64).
ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1
WORKDIR /app
COPY pyproject.toml uv.lock /app/
RUN uv sync --frozen --no-dev --no-install-project
COPY app /app/app
COPY rootfs /
RUN chmod a+x /etc/s6-overlay/s6-rc.d/climara/run
LABEL \
  io.hass.name="Climara" \
  io.hass.description="Elegant climate control for Home Assistant" \
  io.hass.type="app" \
  io.hass.version="0.3.10" \
  io.hass.arch="aarch64|amd64"
EXPOSE 8099

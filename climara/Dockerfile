FROM node:24-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

# Isolated venv: Alpine system Python is externally managed (PEP 668),
# so plain `pip install` fails. All deps ship cp314 musllinux wheels
# (pydantic-core) or are pure Python, so no compiler/Rust is needed.
# uvicorn is installed without [standard] extras (uvloop/httptools
# would need native builds on musl/aarch64).
ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt /app/
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install -r requirements.txt
COPY app /app/app
COPY --from=frontend /frontend/dist /app/app/static
COPY rootfs /
RUN chmod a+x /etc/s6-overlay/s6-rc.d/climara/run
LABEL \
  io.hass.name="Climara" \
  io.hass.description="Elegant climate control for Home Assistant" \
  io.hass.type="app" \
  io.hass.version="0.1.2" \
  io.hass.arch="aarch64|amd64"
EXPOSE 8099

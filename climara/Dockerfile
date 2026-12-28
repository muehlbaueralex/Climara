FROM node:24-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY app /app/app
COPY --from=frontend /frontend/dist /app/app/static
COPY rootfs /
RUN chmod a+x /etc/s6-overlay/s6-rc.d/climara/run
LABEL \
  io.hass.name="Climara" \
  io.hass.description="Elegant climate control for Home Assistant" \
  io.hass.type="app" \
  io.hass.version="0.1.1" \
  io.hass.arch="aarch64|amd64"
EXPOSE 8099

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
# Prune stale bundles from the image: snapshot pushes cannot delete
# files, so superseded hashed assets accumulate in the repository
# (82 files / ~24 MB by 0.6.2) even though index.html no longer
# references them. Keep only asset files named by index.html or,
# transitively, by a kept JS/CSS file (Vite chunk filenames), and
# delete the rest so the shipped image stays clean. The one-liner
# walks a growing list of texts: each text contributes the asset
# files it names that are not kept yet, whose own text is then
# scanned in turn, until nothing new is found.
RUN python3 -c 'import pathlib; s = pathlib.Path("/app/app/static"); a = s / "assets"; files = [p for p in a.rglob("*") if p.is_file()]; keep = set(); texts = [(s / "index.html").read_text(errors="ignore")]; [texts.extend(p.read_text(errors="ignore") for p in new) or keep.update(new) for t in texts if (new := {p for p in files if p.name in t} - keep) or True]; print(f"pruned {sum(p not in keep for p in files)} stale static file(s), keeping {len(keep)}"); [p.unlink() for p in files if p not in keep]'
COPY rootfs /
RUN chmod a+x /etc/s6-overlay/s6-rc.d/climara/run
LABEL \
  io.hass.name="Climara" \
  io.hass.description="Elegant climate control for Home Assistant" \
  io.hass.type="app" \
  io.hass.version="0.6.2" \
  io.hass.arch="aarch64|amd64"
EXPOSE 8099

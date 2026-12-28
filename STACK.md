# Stack

- Frontend: React 19 + Vite, custom components in elegant light/warm style, SVG isometric rooms, animated underfloor heating + humidity particles, prefers-reduced-motion.
- Astryx: intended design system, but its package README failed an automated security check in the build environment, so Astryx was not imported/executed in V1. Components are structured for later Astryx migration after explicit approval. Bundle without Astryx: JS 225.64 kB (gzip 71.09 kB), CSS 4.45 kB (gzip 1.68 kB).
- Backend: Python FastAPI, Supervisor proxy, allowlist, 16-26 C.
- Deploy: HA add-on multi-stage Dockerfile (node frontend build -> HA python base), Ingress, relative asset/API paths.

## Conventional commits (main)
- feat(frontend): add React climate UI with isometric rooms
- feat(addon): build frontend in multi-stage Dockerfile
- docs: document stack and UX principles

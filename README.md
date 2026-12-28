# Climara

Elegant, UX-first climate control for Home Assistant. Climara is a Home Assistant app (add-on) with a React frontend and FastAPI backend, served through Home Assistant Ingress and connected through the Supervisor proxy. No long-lived token and no open port are required.

![Climara overview](docs/assets/overview.png)
<!-- Screenshot placeholder: add docs/assets/overview.png before publishing screenshots. -->

## Features
- Four configurable rooms at a glance, no scrolling on phones
- One-tap temperature adjustment, Home / Away / Boost modes
- Isometric room visuals with animated underfloor-heating flow and humidity cues
- Reduced-motion support, large touch targets, clear override state
- Backend allowlist and 16–26 °C safety limits

## Install (English)
1. In Home Assistant go to **Settings → Apps → Install app → ⋮ → Repositories**.
2. Add this repository URL.
3. Install **Climara**, start it, and open it from the sidebar.
4. Configure your climate entities in the app options, or leave `entity_id` empty for discovery by area/name.

## Installation (Deutsch)
1. In Home Assistant **Einstellungen → Apps → App installieren → ⋮ → Repositories** öffnen.
2. URL dieses Repositorys hinzufügen.
3. **Climara** installieren, starten und über die Seitenleiste öffnen.
4. Klima-Entitäten in den App-Optionen konfigurieren oder `entity_id` leer lassen für Erkennung über Bereich/Name.

## Configuration
Rooms are fully configurable in the app options:
```yaml
rooms:
  - id: living_room
    name: Living Room
    entity_id: climate.living_room
    area: Living Room
```
`mock_mode: true` enables demo data without Home Assistant control.

## Safety
Climara only controls configured/discovered climate entities, clamps targets to 16–26 °C, runs behind Home Assistant Ingress authentication, and receives its Supervisor token from Home Assistant at runtime. No secrets are stored in this repository.

## Development
Frontend: React 19 + Vite. Backend: Python FastAPI. See [STACK.md](STACK.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## License
MIT © Alexander Mühlbauer. See [LICENSE](LICENSE).


## Updates / Aktualisierung

Climara is published as a prebuilt multi-arch image (`ghcr.io/muehlbaueralex/climara:<version>`).
Home Assistant Supervisor compares the `version` in `climara/config.yaml` with the installed
version and offers an update in Settings → Apps → Climara when a newer version is in the
repository. No re-adding the repository and no on-device build are needed; the image tag
must match the config version, which the GitHub Actions workflow guarantees.

Climara wird als vorgefertigtes Multi-Arch-Image veröffentlicht. Der Supervisor vergleicht
die `version` in `climara/config.yaml` mit der installierten Version und bietet unter
Einstellungen → Apps → Climara ein Update an. Repository muss nicht neu hinzugefügt werden.

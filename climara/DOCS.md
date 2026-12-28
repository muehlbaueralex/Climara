# Climara

Elegant climate control for Living Room, Bedroom, Bathroom and Bathroom 2.

## Configuration
- `mock_mode`: run with demo data, no Home Assistant calls.
- `rooms`: list with `id`, `name`, optional explicit `entity_id`, optional `area` for discovery by area/name.

If `entity_id` is empty, the backend discovers a climate entity whose friendly name or entity id matches the room name/area. Only discovered/configured entities can be controlled. Temperatures are limited to 16–26 °C.

Modes: Zuhause (home), Abwesend (away, 17 °C), Boost (23 °C for the selected/all rooms). Scheduler plans in Home Assistant remain the source of truth; manual changes act as overrides until the next plan change.

# Climara

Elegant climate control for Living Room, Bedroom, Bathroom and Bathroom 2.

## Configuration
- `mock_mode`: run with demo data, no Home Assistant calls.
- `rooms`: list with `id`, `name`, optional explicit `entity_id`, optional `area` for discovery by area/name.

If `entity_id` is empty, the backend discovers a climate entity whose friendly name or entity id matches the room name/area. Only discovered/configured entities can be controlled. Temperatures are limited to 16–26 °C.

Modes: Zuhause (home), Abwesend (away, 20 °C), Boost (at least 23 °C for all rooms for 1 hour, then automatically returns to the previous targets/home; expiry timestamp persisted in /data/climara-state.json). Scheduler plans in Home Assistant remain the source of truth; a plan slot's start time and target temperature can be edited from the room detail Zeitplan (tap a slot chip), which writes back through the scheduler-component API (POST /api/scheduler/edit, scheduler.edit service fallback) preserving all other slots, actions, conditions and weekdays. Manual temperature changes act as overrides until the next plan change.

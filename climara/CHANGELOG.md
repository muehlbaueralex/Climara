# Changelog

## 0.6.3

- Humidity warning pill: at 60 % or above sustained for 30 minutes
  the pill turns yellow and reads e.g. `63 % · Lüften`, red at
  70 % or above (same sustained rule, so a shower spike never
  alarms). The since-timestamp is persisted across restarts and
  clears as soon as humidity drops below 60 %. Overview and
  detail pills both carry it.

- Ist temperature precision: the measured temperature is shown
  exactly as reported (0.1 steps) and never rounded to 0.5; only
  the target is set in 0.5 steps (dial snap, unchanged). The
  separate temperature sensor of the room is now the preferred Ist
  source in overview, detail and history, with the climate
  entity's `current_temperature` as fallback -- some thermostats
  round that attribute to 0.5 while their sensor reports finer.
  Sensor matching is scored so a room never grabs another room's
  sensor ("Bad" vs "Bad Oben"). If a device itself only reports
  0.5 steps over Matter/Home Assistant, Climara honestly shows
  that value; nothing is invented. Mock data now uses exact
  0.1 Ist values and a 0.5-step target throughout.

## 0.6.2

- CI fix, no visual or behaviour change: the perf_check step failed
  on the repository, not on the bundle. Snapshot pushes cannot
  delete files, so every superseded hashed frontend bundle stayed
  in `climara/app/static/assets` remotely -- 82 files / ~24 MB of
  stale bundles by now -- and `scripts/perf_check.py` counted all
  of them against the 100 kB gzip initial-load budget. The budget
  now counts only what a first load fetches: `index.html` plus the
  assets it references and any chunk files those name
  (~86.6 kB gzip: 77.5 kB JS + 8.7 kB CSS + 0.4 kB HTML, within
  budget). Unreferenced files are reported as a WARN with count
  and size instead of failing; a reference from `index.html` to a
  missing file still fails.
- The shipped image no longer carries the stale bundles either:
  `climara/Dockerfile` prunes asset files not referenced by
  `index.html` (or, transitively, by a kept JS/CSS chunk) right
  after `COPY app`, so the image contains only the current bundle
  despite the repository bloat. Removing the stale files from the
  repository itself still needs a manual deletion by the owner;
  `AGENTS.md` records the limitation, the prune and the
  referenced-only budget so neither is undone by accident.

## 0.6.1

- Process/performance codification, no UI or behaviour change:
  `AGENTS.md` now binds any agent working on Climara (read
  `DESIGN.md` first, mock screenshot before pushing visual changes,
  groom UX fixes individually, Conventional Commits on `main`,
  version/changelog sync, full test/lint suite, public-repo privacy)
  and records the performance rules behind 0.6.0 as budgets:
  optimistic same-frame UI, batched service calls, parallel fetches,
  one pooled HTTP client, throttled/debounced dial input, websocket
  trigger + SSE push with polling as fallback only, gzip/ETag/
  immutable assets, session-storage instant start, initial bundle
  < 100 kB gzip (Astryx lesson), targets tap < 100 ms, external
  change < 1 s, idle 0 requests.
- `scripts/perf_check.py` enforces the budgets deterministically in
  about a second (bundle gzip <= 100 kB measured on
  `climara/app/static`, mock payload size/latency, service-call
  batching assertions, pooled-client/no-shebang guards) for local
  runs before every UI/API push and for CI.

## 0.6.0

- Performance release, no visual change (mock screenshots
  overview/detail/history verified before/after). Live push: one
  backend websocket to Home Assistant is a change trigger (climate,
  schedule switches, humidity sensors, registry; debounced), state is
  re-fetched and pushed to the browser over SSE (`GET /api/events`,
  snapshot + heartbeat). Polling becomes the fallback (5 s while push
  is unhealthy, 60 s safety revalidation when healthy) instead of a
  fixed 15 s poll, so external changes (wall thermostat, HA UI,
  schedule slot) appear in about a debounce instead of up to 15 s.
  Repeat opens paint the last known rooms from session storage
  instantly and revalidate behind it; an optimistic guard keeps
  pushed state from painting over a just-set target.
- Backend: one pooled HA HTTP client (keep-alive, split timeouts),
  `/states` + scheduler list fetched concurrently (scheduler with a
  short timeout, degrading to read-only plans), room-to-entity
  resolution cached (registry-invalidated, 5 min TTL). The dial is
  one service call; Abwesend sets all rooms in one batched
  `climate.set_temperature` call, Boost/Zeitplan fortsetzen group by
  target temperature and dispatch concurrently, with per-room
  partial-failure reporting. Action responses carry the rooms
  payload, so the frontend needs no follow-up load.
- Wire size: Astryx removed (it was ~403 kB of the 424 kB CSS bundle
  plus a ~65 kB tooltip chunk for Card/ToggleButton/Theme, whose look
  the own CSS already overrode; replaced by own components with
  identical rendering). Static assets and API payloads are served
  gzip-compressed with ETag/304, the derived rooms state is
  singleflight-cached and pre-serialized, history days are cached
  (past days LRU, today 60 s). First load drops from 975 kB raw
  (~242 kB gzip, previously sent uncompressed) to ~298 kB raw /
  ~89 kB gzip. Duplicate `/static` mount removed, API docs disabled,
  uvicorn runs without access log with keep-alive/concurrency/
  graceful-shutdown limits, lifespan-managed background tasks.
- Tests: backend perf tests (batching, partial failure, cache/ETag,
  SSE snapshot, websocket relevance, history cache) and frontend
  logic tests (session cache, poll fallback, optimistic guard).

## 0.5.3

- Toolchain alignment with Huely, no UI or behaviour change: a
  `scripts/check_version.py` version check (config, pyproject,
  Dockerfile, frontend package.json and both changelogs must agree;
  the frontend package version now matches the add-on version),
  ruff is aligned with Huely (line length 100, default rules plus
  pytest style), and the CI workflow definition is
  aligned with Huely (frontend test/build, pytest, ruff, version
  check, in that order).

## 0.5.2

- Test infrastructure only, no UI or behaviour change: the backend
  tests migrated from unittest to pytest (plain asserts, fixtures,
  parametrisation; `cd climara && uv run pytest`), with pytest and
  ruff as uv dev dependencies (the Docker image still installs
  `--no-dev`, so the runtime is unchanged) and ruff checking
  pyflakes + pytest style (F, PT).

## 0.5.1

- Consistent room header on detail, schedule and history: the room
  title is now the same size and weight everywhere (20 px / 650;
  history previously used a smaller 17 px title), in the same 36 px
  header row with the icons vertically centred.

- Detail view top spacing now matches every other screen (12 px);
  it previously added the safe-area inset on top, leaving a large
  empty band above the room header in the HA app.
- History chart fixes from the first live day: the Recorder request
  now sends significant_changes_only=0 (by default HA only returns
  significant state changes, so current/target/humidity stayed stale
  for hours), and rows are timestamped by last_updated instead of
  last_changed (attribute-only changes keep an old last_changed,
  which collapsed hours of rows onto one minute and drew flat lines
  plus vertical target spikes). The midnight seed is the state as of
  midnight, stale hvac_action/target values are no longer carried
  forward, implausible values are dropped, and the series sent to
  the chart is thinned (stats/heating still use the full series;
  short heating pauses are bridged for display only).
- Chart rendering: no filled area under the temperature line anymore
  (it read as one huge heating block) -- heating is vertical bands
  only. Temperature axis uses half-degree bounds with a minimum span
  and percentile outliers, humidity gets a minimum 20-point span so
  it no longer fills the plot, lines break across data gaps, and
  sub-10-minute target blips no longer draw a vertical spike.

## 0.5.0

- History (Verlauf) with complete wiring: the chart icon in the room
  detail header opens a history screen (close X top right) with the
  date centred between prev/next chevron buttons. Since the Home
  Assistant Recorder only keeps ~10 days there is no calendar picker;
  the chevrons step day by day and are disabled at the limits
  (today, and 10 days back).
- New backend endpoint GET /api/rooms/{id}/history?date=YYYY-MM-DD
  reads the day from the HA Recorder (climate entity plus separate
  humidity sensor when present) and returns current/target/humidity
  series, heating periods (hvac_action when reported, otherwise
  derived from current clearly below target), the weekday's schedule
  segments and time-weighted stats (average temperature/humidity,
  heating time). Days without Recorder data return an honest empty
  state; mock mode serves a deterministic mock day.
- The SVG chart shows temperature, target step line, dashed humidity
  and heating shading (humidity/heating toggleable via Astryx
  ToggleButtons), with the schedule segments as a coloured bar below.
- Holding/dragging on the history chart scrubs it, tado-style: the
  time sits above an orange tooltip card centred on a solid orange
  crosshair (white dots on the temperature/humidity lines), showing
  the current temperature large with a heating-waves icon (dimmed
  when not heating) and, below, humidity (droplet icon, when shown)
  and target (thermometer icon); releasing hides it again. The chart
  reserves extra headroom above the plot for the scrub time + tooltip
  so hovering never covers the curves, and the tooltip uses small
  bottom-row icons with proper inner padding.
- Added backend unit tests for Recorder parsing, heating derivation
  and schedule segments (climara/test/test_history.py).

## 0.4.4

- Unified navigation icons: the room detail view now has a back arrow
  in a glass circle at the top left ('Zurück zur Übersicht') instead of
  a close X — it is not a closable screen, it returns to the overview.
  Extra screens that are closed (schedule page, editor sheets) use the
  same glass-circle close X at the top right, always at the same
  position and size; the calendar button in the detail header matches
  that glass style. Accessible labels name the action ('Zeitplan
  schließen', 'Schließen').
- Added DESIGN.md with the binding UI/UX conventions established so
  far (Astryx components out of the box first, consistent 24px corner
  radii, navigation icon rules, short aligned action labels,
  contextual actions, error-banner style/placement, fixed-height room
  cards, no emojis, mock screenshots before every push) and referenced
  it from CONTRIBUTING.md so new design decisions are recorded there.

## 0.4.3

- Contextual actions: 'Zeitplan / Fortsetzen' is only enabled when
  there is something to resume from — Away/Boost running or a room
  target differing from its current schedule slot (manual override).
  When every room already follows the schedule, the card is dimmed
  and not tappable. 'Abwesend' and 'Boost' stay disabled while they
  run ('Aktiv').
- Error banner restyled as a smooth dark-red gradient card (radius 24,
  white text, translucent glass circular retry icon button with an
  'Erneut versuchen' accessible label) matching the room cards instead
  of the pale alert box.
- Consistent corner-radius system: all cards and buttons use 24px;
  pills/chips stay fully round and the retry icon button stays circular.
- Overview layout: the error banner now sits below the greeting
  and above the actions. Room cards have a fixed height
  (168px) instead of stretching to fill the viewport; with more
  rooms than fit, only the room grid scrolls.

## 0.4.2

- Resilient polling: transient connection failures retry silently with
  backoff and keep the last data on screen; the connection error only
  appears after repeated failures. Returning to the app (visibility,
  focus, back online) refreshes immediately.
- Sidebar panel icon is now `mdi:home-thermometer-outline` instead of
  `mdi:thermostat`, which read as a person at small size.

## 0.4.1

- Action cards now use short one-line labels so all three cards align without reserved empty lines: 'Zeitplan' / 'Fortsetzen', 'Abwesend' / away temperature (e.g. '20,0°') and 'Boost' / '1 Std.' (countdown while Boost runs). Icon, title and description rows share the same baselines on the overview and in the detail view; the full 'Zeitplan fortsetzen' wording remains the button's accessible label.

## 0.4.0

- Actions, not modes: the 'Zuhause' mode card is gone. The section is now headed 'Aktionen · Alle Räume' with three actions — 'Zeitplan fortsetzen' (always available; returns every room to the target of its currently active schedule slot, clearing manual overrides as well as Away/Boost, with a 'Zeitplan fortgesetzt' confirmation toast; rooms without a known current slot fall back to their pre-Away/Boost target or are reported unchanged), 'Abwesend' (lowers all rooms to the away temperature) and 'Boost' (at least 23° for one hour, then automatically resumes the schedule instead of returning to a home mode). Away/Boost still show 'Aktiv' while running; the API is now POST /api/action with resume/away/boost and rooms report active_action instead of a mode (pre-0.4 state files migrate: home = no action active).

## 0.3.10

- Manual override is now merged into the 'Als Nächstes' card instead of a separate banner above it: when the target differs from the current schedule slot, the same card shows 'Als Nächstes · Manuell', the next change, 'Manuell bis HH:MM · dann Zeitplan X°' in full (no truncation) and the 'Zeitplan fortsetzen' button inside the card. Tapping the upper part still opens the schedule; the dial shrinks slightly in manual state so the detail fits without scrolling.

## 0.3.9

- Moving a weekday between schedule groups now confirms with a short toast (e.g. 'Sa verschoben', 'Sa entfernt' when a day is removed from a group) that fades after three seconds. Deliberately no undo action; the toast is announced politely to assistive tech and respects reduced-motion preferences. The detail status line below the dial no longer repeats the current temperature ('Aktuell X°') already shown in the Ist pill at the top; it shows only the status text ('Wärmer als Ziel · Heizung pausiert', 'Ziel erreicht' or 'Heizung läuft').

## 0.3.8

- Detail view now shows a manual-override hint when the target temperature differs from the current schedule slot: 'Manuell bis HH:MM · dann Zeitplan X°' (until the next slot, then the schedule target), with a 'Zeitplan fortsetzen' button that resets the room to the current slot target. No hint when the target matches the slot or no enabled schedule exists; the dial shrinks slightly while the hint is visible so the detail still fits without scrolling. Section headings are now sentence case for consistency, and the mode heading reads 'Modus · Alle Räume' to make clear the mode applies to all rooms. 'Als Nächstes' always shows the weekday (e.g. 'Di. 00:00 Uhr'), derived from the next slot time when no trigger timestamp is available. The dial snaps in 0.5° steps with a short vibration tick on each snap change (where the device supports it), so no +/- stepper is needed.

## 0.3.7

- Overview room cards now use a short tado-style status label that always shows the target temperature: 'Heizt auf X°' while actively heating, otherwise 'Eingestellt auf X°' (including warmer-than-target and target-reached). The long 'Wärmer als Ziel · Heizung pausiert' text that got truncated on the cards is gone from the overview (detail view keeps the full status); the label scales with viewport width so it never truncates.

## 0.3.6

- Repository cleanup: removed obsolete requirements.txt, run.sh and build.yaml (superseded by uv, s6-overlay and Dockerfile); CI now uses uv.

## 0.3.5

- Add Climara app icon and logo (`climara/icon.png` and `climara/logo.png`): gradient dial arc from blue to orange with the white handle exactly on the ring and a house mark in the centre, shown in the Home Assistant app list and on the app detail page.

## 0.3.4

- Detail status ('Aktuell X° · Wärmer als Ziel · Heizung pausiert') now sits in one line directly below the dial instead of wrapping inside it, with clear padding above the 'Als Nächstes' card; the dial centre shows only 'HEIZEN AUF'/'EINGESTELLT AUF' and the target temperature. Detail spacing stays balanced and fits the viewport without scrolling.

## 0.3.3

- Correct heating semantics with a ±0.3 °C deadband: clearly below target shows 'Heizt auf', within ±0.3 °C of the target shows 'Ziel erreicht', and clearly above target (e.g. 23.0 °C current vs 20.0 °C target) now shows 'Wärmer als Ziel · Heizung pausiert' instead of 'Ziel erreicht' — on the overview cards, in the detail dial and in its accessibility label.
- Detail spacing is distributed across the viewport (space-between) instead of pushing the mode cards to the bottom edge.

## 0.3.2

- Overview uses the full HA iframe viewport (100dvh, black body background) so no HA-colored strip remains at the bottom edge; detail and schedule pages fill the viewport the same way.
- Consistent section headings on the overview: 'Modus' above the mode cards and 'Räume' above the room cards, same label style and spacing; room cards are slightly shorter so everything still fits without scrolling.

## 0.3.1

- Detail: 'Aktuell X°' now sits inside the dial under the target temperature instead of sticking to the card below. The Zeitplan card is reduced to a compact 'Als Nächstes' row (next change + target, Aktiv/Aus) that opens the Zeitplan page; slot chips/editor left the detail view, spacing rebalanced so everything fits without scrolling.
- Zeitplan management is grouped and simple: one card per group of identical blocks (e.g. Mo–Fr, Sa–So, Täglich) with fully adjustable Mo–So day chips. Tapping a day moves it into that group, tapping an active day removes it; editing/adding/deleting a block applies once to the whole group. 'Abweichende Tage hinzufügen' creates an override group for chosen days starting as a copy of the first group; a room without a plan can create one. The backend splits/merges the underlying Scheduler-Card plans (POST /api/rooms/{id}/schedule/group via /scheduler/add|edit|remove, scheduler.* service fallback keyed by entity_id), so each day ends up covered by exactly one group and identical groups merge instead of duplicating.

## 0.3.0

- tado-style Zeitplan page: a calendar icon at the top right of the room detail opens a per-room schedule page (scrollable) with Mo–So day cards, each showing the day's temperature blocks as a colored 0–24h timeline (teal cool, amber/orange warm) with the target temperature in the block.
- Blocks can be edited (start, stop, target), added per day ('Zeitblock hinzufügen') and deleted via the Scheduler-Card API; the full timeslots list is sent back so all other blocks, actions and conditions are preserved, and the plan's weekdays are never sent, so they stay unchanged. A room can have several plans (e.g. weekday + weekend); each day shows the blocks of the plans covering it. Days without a plan say so honestly instead of inventing one.
- New backend endpoints: GET /api/rooms/{id}/schedule (all plans with weekdays + slots), POST /api/rooms/{id}/schedule/block (add), DELETE /api/rooms/{id}/schedule/block (delete); slot editing now also accepts stop and schedule_id.
- Abwesend temperature is now adjustable on the Zeitplan page (default 20.0 °C), persisted in /data/climara-state.json, shown on the Abwesend mode card, and applied immediately when Away mode is active (POST /api/settings/away-temperature).
- Mock mode ships a weekday + weekend plan for the living room so day cards, block editing and away-temperature adjustment can be verified without Home Assistant.

## 0.2.10

- Detail spacing: the 'Aktuell X°' status line now sits centered in the gap below the dial instead of sticking to the Zeitplan card (dial SVG bottom whitespace compensated).
- Zeitplan slot chips are a horizontal scroll-snap row with the next chip peeking in at the edge; no chip is clipped anymore. Layout still fits the HA viewport without vertical scrolling.

## 0.2.9

- Zeitplan slots are now editable: backend fetches the scheduler-component plan list (GET /api/scheduler/list via the supervisor proxy), matches the plan to the room by referenced climate entity / switch entity, and exposes schedule_id plus structured slots (start, stop, target) in /api/rooms.
- New POST /api/rooms/{id}/schedule/slot {index, start, target} edits one slot's start time and temperature via POST /api/scheduler/edit (scheduler.edit service fallback on HTTP 404), sending the full timeslots list so all other slots, actions, conditions, stop times and weekdays are preserved.
- Detail Zeitplan: slot chips show start–stop and target temperature; tapping an editable chip opens a compact editor (time input, temperature stepper, save/cancel) with honest error reporting when saving fails. Plans without structured slots stay read-only.
- Mock mode ships editable mock schedules; a mock slot edit persists across /api/rooms for the life of the process.

## 0.2.8

- Detail dial larger, filling the empty space; status text ('Aktuell X° · Ziel erreicht') now sits below the dial instead of overlapping the arc.
- Mode cards compact again: three equal cards (1/3 each) without horizontal scrolling, on overview and detail. Layout still fits the HA viewport without scrolling.

## 0.2.7

- Mode cards are now a horizontal scroll-snap row of wider action cards with line icons (home/away/boost), like tado: the next card peeks in at the edge, swiping snaps to each card. Applies to overview and detail; vertical layout still fits without scrolling.

## 0.2.6

- Away mode (Abwesend) now lowers all rooms to 20.0 °C instead of 17.0 °C; mode card copy updated to 'Auf 20° absenken'.
- Boost now runs for 1 hour and then automatically returns to the previous targets/home mode; the expiry timestamp and previous targets are persisted in /data/climara-state.json (survives restarts, expired Boost is restored on startup), and the Boost mode card shows a compact mm:ss countdown (e.g. 'Boost 42:10').

## 0.2.5

- Overview like tado: removed the +/- target stepper from room cards; tapping a card opens the detail dial. More vertical space per card, clean one-line status ('Heizt auf X°' / 'Ziel X° erreicht' / 'Eingestellt auf X°'), overview still fits the HA viewport without scrolling.

## 0.2.4

- Fit HA viewport without scrolling: compact dial, mode cards and schedule chips, one-line HH:MM timeslots, removed duplicate dial legend, safe bottom padding with background fill. Overview fits too.

## 0.2.3
- Detail dial: smooth continuous gradient arc (blue low to orange high) instead of visible segments; arc fills exactly from start to handle with round caps aligned to track and handle.
- Scheduler display: backend discovers Scheduler-Card plans (switch.schedule_*) and HA schedule helpers, matches them to rooms by referenced climate entity, and exposes next change time/target, timeslots and enabled state; detail view shows a Zeitplan section with next switch and an honest empty state when no plan controls the room. Scheduler Card remains the source of truth, Climara only reads it.
- Compact mode cards in detail view and bottom layout fit (no clipped cards at viewport bottom).

## 0.2.2
- Mode selection redesigned as a labelled 'Modus' section with three equal cards and a clear selected/Aktiv state; duplicate 'Zuhause' eyebrow/chip removed; room cards use auto height so status text and target stepper are never clipped; background fills the viewport to the bottom.
- Walkthrough fixes: room-card target stepper was clipped by card aspect ratio and is visible again; returning to Zuhause restores the targets from before Abwesend/Boost instead of leaving rooms at 17 degrees; Boost never lowers a warmer room; mode actions always apply to all rooms (also from detail view).
- Accessibility/robustness: room cards keyboard-focusable with labels, greeting follows time of day, empty state instead of endless loading, error state with retry, temperature changes debounced during dial drag, humidity rounded, favicon added.

## 0.2.1
- Correct heating semantics: current-temperature dot labelled, 'Eingestellt auf' / 'Ziel erreicht / Pause' when current >= target, arc gradient blue (low) to orange (high), duplicate target above dial removed.
- Fix mode switching: reversible mode action cards instead of segmented toggle, staying on overview/detail without reload; current mode status with Abwesend/Boost actions and Zuhause to return.
- Slightly smaller room tiles and background fills the Home Assistant iframe to the bottom without stray edge.

## 0.2.0
- Dark elegant redesign inspired by modern thermostat apps: color-coded square room cards (amber heating, teal satisfied, blue cool), humidity pill, huge current temperature, status line, 1-tap target stepper.
- Detail view: full color background, current/humidity pills, huge target, vertical drag control with fill level, next-schedule info.

## 0.1.9
- Overview redesign: square text cards without graphics (room graphic only in detail hero), no emojis, clear Ist/Feuchte/Ziel hierarchy with prominent target stepper, no layout overflow/truncation, Bad vs Bad Oben naming from area/entity.
- Detail dial fixed: correct 240-degree radius math, handle exactly on arc at target, functional drag, ticks with 16/21/26 labels, current-temperature marker.

## 0.1.8
- Proper Home Assistant update contract: prebuilt multi-arch image ghcr.io/muehlbaueralex/climara via GitHub Actions, config.yaml image reference, Supervisor pulls version tag instead of building on device.

## 0.1.7
- Fix first-load offset/cut-off in Home Assistant ingress (no 100dvh/fixed viewport overflow, safe-area padding) and stale cached UI (no-cache index.html, content-hashed assets).

## 0.1.6
- Astryx design system (@astryxdesign/core + theme-stone tokens): Theme provider, Card, Button, SegmentedControl, design pass with elevation/typography/animation, room hero images, no duplicate header.

## 0.1.5
- Fix empty values: discovery fallback to all climate.* entities, German/English room aliases (Wohnzimmer/Schlafzimmer/Bad/Bad Oben), real friendly names, humidity from climate attributes or matching humidity sensors.

## 0.1.4
- Simplify Docker build: frontend prebuilt and committed under app/static, single-stage image (base-python + uv), no Node build on device.

## 0.1.3
- Migrate backend dependencies to uv: pyproject.toml + uv.lock, pinned uv in Dockerfile, uv sync --frozen.

## 0.1.2
- Fix install: Python venv (PEP 668), musl-wheel-compatible dependencies, version/label alignment.
## 0.1.0
- Initial public release preparation as Climara.
- Home Assistant app with Ingress, React frontend, FastAPI backend.
- Configurable rooms, Home/Away/Boost, isometric room visuals.

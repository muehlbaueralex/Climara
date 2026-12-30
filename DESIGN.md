# Climara Design Conventions

Binding UI/UX rules for Climara. Every change must follow these conventions;
when a new decision is made, add it here in the same change. UX comes first:
core functions must be easily reachable and simple to control, good looks are
the cherry on top and must never hinder use. Target quality: iOS App Store
level. No emojis anywhere in the UI — they look unprofessional; use icons.

## Components: own, measured (Astryx removed in 0.6.0)

- Climara used Astryx (`@astryxdesign/core` + theme-stone) for exactly
  three things: the `Theme` wrapper, room `Card`s and the history
  `ToggleButton`s (`Button` was imported but unused). Measured share
  of the 0.5.3 bundle: the Astryx CSS imports were ~403 kB of the
  424 kB CSS bundle, and ToggleButton pulled a ~65 kB tooltip chunk;
  total bundle 975 kB raw / ~242 kB gzip, while `styles.css` already
  overrode the components' look (24 px radius, glass toggles, card
  gradients) almost everywhere.
- 0.6.0 therefore replaces them with own `Card`/`ToggleButton`
  components and a small reset/base in `styles.css` replicating the
  computed styles Astryx produced. Verified with before/after mock
  screenshots (overview/detail/history, 390x844): visually identical
  (pixel diff 0.6-1.6 %, from 1 px line-height/glyph shifts and the
  history day progressing between shots). Bundle after: ~298 kB raw /
  ~89 kB gzip. Do not re-add a design-system dependency for a handful
  of components; if a future screen genuinely needs a complex widget
  (calendar, bottom sheet), weigh its measured bundle cost first and
  record the decision here.

## Corner radius: one radius everywhere

- **All cards and buttons use the same corner radius: 24 px.** Room cards,
  action cards, next-change card, error banner, schedule/day cards, editor
  inputs, timeline blocks — always 24 px, no exceptions per component.
- Exceptions are only fully round elements: pills, chips, badges and the
  toast are fully round (999 px), circular icon buttons are circles (50 %).
- Bottom sheets keep 24 px on top and sit flush (0 px) at the bottom edge.

## Navigation: back arrow vs. close X

- The room detail view is not a screen you close; it is one level below the
  overview. It gets a **back arrow at the top left** (glass circle) that
  returns to the overview. No X in the detail view.
- Extra screens opened on top of the detail — schedule and history — are
  closed, not navigated back from: **close X at the top right**, always the
  outermost element, same position and size on every such screen
  (36 × 36 px glass circle, 14 px from the right edge).
- Editor sheets also carry the same close X at the top right.
- The overview is the root screen and has neither back arrow nor X.
- Header icons (back, calendar, close) share one style: 36 × 36 px glass
  circle (`rgba(255,255,255,.14)`, fine white border, blur), 16 px icon.
- The room header is identical on detail, schedule and history: a 36 px
  header row, room title always 20 px / weight 650 / line-height 1.1
  (single line, ellipsis), icons vertically centred in the same row.
  No screen gets its own title size.
- Keep speaking aria-labels ("Zurück zur Übersicht", "Zurück zum Raum",
  "Schließen") even when only an icon is visible.

## Overview

- Room cards have a **fixed height (168 px; 148 px on very short viewports)
  and never stretch** to fill the viewport. Leftover space below stays empty
  background. If more rooms exist than fit, only the room grid scrolls
  internally; greeting and actions stay fixed.
- Overview and detail must fit the Home Assistant Ingress viewport without
  vertical scrolling for the configured rooms. The schedule page may scroll.
- Section headings are sentence case ("Aktionen · Alle Räume", "Räume"),
  never all caps.
- Room cards show the large current temperature and a short target label:
  "Heizt auf X°" while actively heating, otherwise "Eingestellt auf X°".
  No long status text and no +/- steppers on the cards; tapping a card
  opens the detail dial.

## Actions (not modes)

- There are no Home/Away modes. The three global actions are
  **Zeitplan fortsetzen**, **Abwesend** and **Boost**, and they always apply
  to all rooms — also when triggered from the detail view. The heading says
  so ("Aktionen · Alle Räume").
- **Short one-line labels, always aligned:** title and description are each
  exactly one line so icon, title and description sit on identical baselines
  in all three cards: "Zeitplan / Fortsetzen", "Abwesend / 20,0°" (away
  temperature, dynamic), "Boost / 1 Std." (countdown while running). The full
  wording ("Zeitplan fortsetzen") stays as the button's accessible label.
  Never reserve empty lines to fake alignment — shorten the text instead.
- **Contextual availability:** an action is only tappable when it makes
  sense. "Zeitplan / Fortsetzen" is dimmed and disabled while every room
  already follows the schedule; it becomes active as soon as a manual
  override exists or Abwesend/Boost is running. Abwesend and Boost are
  disabled while they are active (selected state with "Aktiv").
- Abwesend lowers all rooms to the adjustable away temperature
  (default 20.0 °C, edited on the schedule page). Boost raises all rooms to
  at least 23 °C for 1 hour, never lowers warmer rooms, shows a compact
  countdown, then returns to the schedule. Zeitplan fortsetzen ends manual
  overrides, Abwesend and Boost and restores the current schedule values.

## Detail view

- Top spacing is **12 px on every screen** (overview, detail,
  schedule, history) -- the detail view must not add a safe-area
  inset on top of the app padding.

- The dial is the control: large draggable gradient arc (blue low → teal →
  orange high, smooth continuous gradient, fill exactly from arc start to
  handle), handle exactly on the radius, **0.5 °C snapping with haptic
  feedback, no +/- steppers**.
- Small dot on the ring = current temperature, large handle = target
  temperature. Heating semantics: below target "Heizt auf", within ±0.3 °C
  "Ziel erreicht", above target + 0.3 °C "Wärmer als Ziel · Heizung
  pausiert" — never label a warmer room as target reached.
- Status text sits below the dial on one line, with padding above the
  next-change card; it never wraps inside the dial and never repeats the
  current temperature already shown in the "Ist" pill.
- The schedule card is reduced to "Als Nächstes" (always with weekday, e.g.
  "Di. 09:00 Uhr → 20,0°"); full schedule management lives behind the
  calendar icon at the top right. A manual override is shown inside this
  same card (amber tint, "Manuell bis … · dann Zeitplan …" plus resume
  button), never as a separate banner above it.

## Error banner

- Position: **below the greeting, above the actions** — not at the very top
  of the screen and not between actions and rooms.
- Style: smooth red gradient like the room cards
  (`linear-gradient(145deg,#5c0b0b,#3d0707 60%,#2a0505)`), 24 px radius,
  white text, subtle red border. It must blend into the card design, not
  look like a foreign alert box.
- Retry is a **circular glass icon button only** (refresh icon, no visible
  text, `aria-label="Erneut versuchen"`), same glass style as header icons.
- The banner appears only after repeated failures (3 consecutive failed
  loads); transient polling errors retry silently in the background and the
  last known data stays on screen. Recovery is automatic on
  visibility/focus/online.

## Schedule

- Grouped schedule cards by identical blocks/weekday sets; days Mo–So are
  freely adjustable per group, one grouped schedule is edited once and
  applies to all selected days. Moving/removing a day shows a short toast
  ("Sa verschoben" / "Sa entfernt") without an undo option.
- Timeline blocks are coloured by temperature and tappable to edit
  from/to/temperature or delete; blocks can be added per group.

## History (Verlauf)

- Opened via the chart icon in the detail header (glass circle, next to
  the calendar icon); it is an extra screen, so close X top right.
- Header: room name left, X outermost right. Below it the date sits
  exactly centred with prev/next chevron buttons (36 × 36 px glass
  circles, same style as header icons) left and right of it. The HA
  Recorder only keeps ~10 days, so there is no calendar picker — just
  step day by day; the chevrons are dimmed and disabled at the limits
  (today, and 10 days back).
- Stat cards (average temperature/humidity, heating time), then the
  chart card: temperature line, target as dotted step line, humidity
  dashed blue, heating periods shaded; humidity/heating toggles are
  circular toggle buttons (top right of the chart card).
  Schedule segments run as a coloured bar under the time axis.
  No weather row (HA has no weather history) and no presence bar.
- Holding/dragging on the chart scrubs it, tado-style: the time sits
  above an orange tooltip card centred on a solid orange crosshair
  (white dots on the temperature/humidity lines); the card shows the
  current temperature large with a heating-waves icon (full opacity
  while heating, dimmed otherwise) and, below, humidity with a droplet
  icon (when shown) and the target with a thermometer icon. The chart
  reserves extra headroom above the plot for the scrub time + tooltip,
  so hovering never covers the curves; the tooltip keeps proper inner
  padding with small bottom-row icons. It follows the finger and
  disappears on release. The chart does not scroll
  while scrubbing (`touch-action: none`).
- Days without Recorder data show an honest empty state, never
  invented curves. Recorder rows are timestamped by `last_updated`
  (attribute changes keep an old `last_changed`) and fetched with
  `significant_changes_only=0`, otherwise attribute series go stale.
- Chart scales stay readable: temperature axis in half-degree bounds
  with a minimum span (brief outliers do not stretch it), humidity
  with a minimum 20-point span. No filled area under the temperature
  line -- heating periods are vertical bands only, otherwise the
  whole day reads as one heating block. Lines break across data
  gaps; sub-10-minute target blips draw no vertical spike.

## Performance: snappy or it is broken

- A tap paints in the same frame (optimistic UI, dial 0.5 °C snapping
  with 350 ms debounce); network and the confirming state happen
  behind it. Action responses carry the rooms payload, so no
  follow-up load is needed; a pushed/fetched state must never paint
  over a just-set local target (optimistic guard, a few seconds).
- Live push first (0.6.0): one backend websocket to HA is only a
  change trigger (climate entities, `switch.schedule_*`, the rooms'
  humidity sensors, registry updates; debounced 200 ms / max 1 s);
  state itself is always re-fetched (states + scheduler list gathered
  on one pooled HTTP client) and pushed over SSE (`GET /api/events`,
  snapshot on connect, 15 s heartbeat). Never build a second state
  model from websocket diffs. Registry events invalidate the
  room-to-entity resolution cache (5 min TTL safety net).
- Polling is the fallback, never removed: 5 s while SSE or the HA
  websocket is unhealthy, 60 s safety revalidation when healthy,
  immediate reload on visibility/focus/online, polling pauses while
  hidden. The error banner still appears only after 3 consecutive
  failed loads.
- Global actions batch identical targets into one
  `climate.set_temperature` call with an entity list (Abwesend = 1
  call) and dispatch distinct targets concurrently (Boost/Zeitplan
  fortsetzen grouped by temperature); partial failures are reported
  per room, applied rooms stay applied. The dial is exactly one
  service call. Room resolution is cached, never a `/states` fetch
  per call.
- Derived state is singleflight-cached, pre-serialized with gzip +
  ETag/304; unchanged state is never re-pushed. Static assets are
  gzip-compressed once in memory at startup and served immutable;
  index/rooms/history are no-cache with ETag. History days are cached
  (past days LRU, today 60 s, invalidated by plan edits). Repeat
  opens hydrate from session storage (10 min age cap, immediate
  revalidation).
- Wire budget: first load <= ~100 kB gzipped total (0.6.0: ~89 kB;
  0.5.3 was ~242 kB gzip / 975 kB raw uncompressed on the wire).
  Idle cost when push is healthy: zero polls except the 60 s safety
  revalidation; the backend fetches HA state only when an SSE client
  listens or a reader arrives (dirty flag otherwise).

## Process

- **Groom every UX fix individually before implementing it.** Present the
  decision, get it confirmed, then build — no bundling unapproved UX changes
  into a release.
- **Show mock screenshot(s) of how it will look before every push** and wait
  for approval. Verify in mock mode first (layout, alignment, no scrolling,
  states) so the user never has to QA layout glitches.
- Conventional Commits directly on `main`; keep `CHANGELOG.md` and
  `climara/CHANGELOG.md` identical and in sync with every version bump.

## Temperatur-Präzision

- Ist-Temperatur exakt anzeigen (0,1-Schritte, wie gemeldet), nie auf
  0,5 runden. Quelle bevorzugt der separate Temperatursensor des
  Raums, Fallback `current_temperature` der Climate-Entity.
- Soll-Temperatur wird nur in 0,5-Schritten eingestellt (Dial-Snap).
- Meldet das Gerät selbst nur 0,5-Schritte über Matter/HA, zeigt
  Climara ehrlich diesen Wert; es wird nichts erfunden.
- **Bekannte Limitation (geprüft 2026-12-30):** Der Meross MTS215B
  (Hardware 9.0, Firmware 9.3.2) quantisiert die Ist-Temperatur auf
  dem Matter-Weg auf 0,5-°C-Schritte, obwohl sein Display 0,1 zeigt
  (z. B. Display 22,1 °C, Matter/HA 22,0 °C). Die Spec-Angabe
  ±0,5 °C ist die Messgenauigkeit, nicht die Auflösung; Matter
  selbst kann 0,01 °C. Weder HA noch Climara runden hier — die
  Quantisierung passiert in der Geräte-Firmware, und nur ein
  Firmware-Update oder ein externer Raumsensor mit 0,1-Auflösung
  ändert das. Climara zeigt exakt, was die Quelle meldet: 0,1,
  sobald die Quelle feiner meldet, sonst ehrlich den 0,5-Wert.
  Nicht erneut als Climara-Bug untersuchen.

## Luftfeuchtigkeit-Warnung

- Pill zeigt `63 % · Lüften` gelb ab 60 % und rot ab 70 %, aber erst
  wenn die Feuchte 30 Minuten durchgehend bei mindestens 60 % lag
  (kein Fehlalarm durch Duschspitzen). Darunter normale Pill.
  Gilt auf Übersicht und Detail.

# AGENTS.md — binding rules for any agent working on Climara

These rules bind every agent (and human) changing this repository. They
exist so quality decisions made once are not re-litigated or silently
undone by the next change. If a rule blocks what you were asked to do,
stop and surface the conflict instead of working around it.

## Before you touch anything

- **Read [DESIGN.md](DESIGN.md) first.** It is the binding UI/UX
  contract (layout, radius, navigation, actions, history, performance
  summary, process). New design decisions are recorded there in the
  same change that implements them.
- Inspect the existing setup and follow its conventions before
  changing or deleting anything. Say what will be removed or replaced
  before doing it.
- **Known device limitation, do not re-investigate:** the Meross
  MTS215B (firmware 9.3.2) quantizes the current temperature to
  0.5 °C steps over Matter although its display shows 0.1 °C; the
  ±0.5 °C spec is accuracy, not resolution. Climara never rounds —
  it shows the source value exactly (0.1 °C when the source reports
  finer). Details in DESIGN.md, "Temperatur-Präzision".
- This is a **public repository**. No secrets, tokens, personal data,
  real entity IDs, addresses, names or account details anywhere —
  code, tests, fixtures, screenshots, commit messages. Use generic
  room/entity examples (`climate.living_room`, "Living Room").

## UX process (non-negotiable)

- **Groom every UX fix individually before implementing it.** Present
  the decision, get it confirmed, then build. No bundling unapproved
  UX changes into a release.
- **Mock screenshot before every push that changes anything visual.**
  Show how it will look (mock mode, phone viewport, every affected
  screen/state) and wait for approval. Verify layout, alignment,
  no-scrolling and states yourself first — the user is never the QA
  for layout glitches. A release with no visual change still states
  that explicitly and verifies it (before/after screenshots).
- UX first: core functions one tap away, simple to control; good
  looks are the cherry on top and must never hinder use. Target
  quality: iOS App Store level. No emojis in the UI; use icons.

## Commits, versions, changelog

- **Conventional Commits directly on `main`** for this project phase
  (`feat:`, `fix:`, `perf:`, `docs:`, `chore:`, …). No placeholder
  code, no half-finished features behind flags.
- Every release bumps the version in **all** places, kept in sync:
  `climara/config.yaml`, `climara/pyproject.toml`,
  `climara/Dockerfile` (`io.hass.version`),
  `climara/frontend/package.json` (and its lockfile), plus
  `CHANGELOG.md` **and** `climara/CHANGELOG.md`, which must stay
  byte-identical. `climara/uv.lock` follows via `uv lock`/`uv sync`.
- `python3 scripts/check_version.py` must pass before every push; it
  verifies all version places agree and the changelogs are identical.

## Tests and lint (all green before push)

- Backend: `cd climara && uv run pytest` and
  `uv run ruff check app test ../scripts` (line length 100).
- Frontend: `cd climara/frontend && npm test && npm run build`, then
  copy `dist/index.html` + `dist/assets` into `climara/app/static`
  (the prebuilt bundle is committed; no Node build on device).
- Version: `python3 scripts/check_version.py`.
- Performance: `python3 scripts/perf_check.py` (see below).

## Tooling limits you must plan around

- **No shebangs in scripts.** Snapshot pushes do not preserve the
  executable bit, so a shebang script arrives non-executable and ruff
  fails it with EXE001. Scripts under `scripts/` start with a
  docstring and are always invoked as `python3 scripts/<name>.py`.
- **`.github/workflows/` cannot be pushed by the Muse GitHub App**
  (the app token has no `workflows` permission). The repository owner
  creates/edits workflow files manually. When a change needs a
  workflow edit, keep the local file in sync, and hand over the exact
  diff for the owner to apply — never claim the remote workflow
  already contains it.
- **Binary assets (icon/logo) are uploaded manually** by the owner;
  snapshot pushes carry UTF-8 text only. Never silently drop a binary
  file from a change — name it as a manual upload step.
- Snapshot pushes cannot delete files or carry file modes/symlinks.
  If a change needs a deletion, say so explicitly. Known consequence:
  superseded hashed bundles under `climara/app/static/assets`
  accumulate in the repository (82 files / ~24 MB by 0.6.2) because
  each frontend build adds new filenames and the old ones cannot be
  removed by a snapshot push. That bloat is repository-only:
  `scripts/perf_check.py` budgets only the referenced initial load
  (index.html + assets it names + chunks those name) and reports
  unreferenced files as a WARN, and the `climara/Dockerfile` prunes
  unreferenced assets after `COPY app` so the shipped image is
  clean. Do not "fix" either back to counting/shipping everything
  under `static/`; a real cleanup of the stale files needs a manual
  deletion by the owner (or a non-snapshot push).

## Performance rules: snappy or it is broken

Performance is a feature with budgets, not a cleanup task. The 0.6.0
release (Astryx removal, live push, batching, gzip/ETag) is the
baseline; do not regress it. Targets:

- **Tap → paint < 100 ms** (same frame), **external change visible
  < 1 s**, **idle = 0 requests** while push is healthy (except the
  60 s safety revalidation).

### Frontend

- **Optimistic UI in the same frame.** A tap updates local state
  immediately; network and confirming state happen behind it. Never
  `await` a POST and then reload to show the result — action
  responses carry the rooms payload, so no follow-up load exists.
- **Optimistic guard:** a pushed/fetched state must never paint over
  a just-set local target; defer or merge stale state for a few
  seconds after a local action.
- **Latest-wins:** when requests race, only the newest result may
  paint; older responses are discarded, never applied out of order.
- **Dial/slider input is throttled/debounced** (~5 sends/s max,
  trailing value always sent; the dial debounces 350 ms). Dragging
  paints locally at full frame rate and sends sparingly.
- **Instant repeat opens:** hydrate from `sessionStorage` (age-capped)
  and revalidate behind the painted snapshot.
- **No expensive paint:** no new `backdrop-filter`/blur layers, large
  shadows or animated filters on scrolling/moving surfaces; prefer
  gradients and opacity/transform transitions. Existing glass blur is
  small, static chrome — do not spread it.
- **Memoise / avoid re-renders:** keep component state local, derive
  with `useMemo`, and do not re-render the whole tree for a tick or a
  single room's change.
- **Bundle budget: initial load < 100 kB gzip total** (0.6.0:
  ~89 kB; 0.6.2: ~86.6 kB). Counted referenced-only — index.html
  plus the assets it references and any chunks those name — because
  unreferenced stale bundles accumulate in the repo (snapshot
  pushes cannot delete; see Tooling limits) and are pruned from the
  image by the Dockerfile, so they are not initial load. Every new dependency must justify its measured bundle
  cost before it lands. Lesson: Astryx cost ~680 kB raw (~403 kB of
  the 424 kB CSS bundle plus a ~65 kB tooltip chunk) for three
  components whose look own CSS already overrode; it was removed in
  0.6.0 and replaced by own components with identical rendering. Do
  not re-add a design-system dependency for a handful of components.

### Backend / API

- **Batch service calls with an entity list.** Rooms sharing a target
  go in one `climate.set_temperature` call (Abwesend = 1 call);
  distinct targets dispatch concurrently, grouped by temperature.
  The dial is exactly one service call. Partial failures are reported
  per room; applied rooms stay applied.
- **Parallel, never sequential**, for independent fetches
  (`asyncio.gather`): `/states` + scheduler list, grouped service
  calls, history segments. A slow optional dependency gets a short
  timeout and degrades instead of stalling the payload.
- **One pooled HTTP client** (keep-alive, split timeouts) for every
  Home Assistant call. Never create a new client per call — that pays
  connection/pool setup on every poll and every room.
- **Live push first:** one backend websocket to HA is only a change
  trigger (relevant entities/registry, debounced); state is
  re-fetched and pushed to the browser over SSE (snapshot on
  connect, heartbeat). Never build a second state model from
  websocket diffs. **Polling is fallback only:** 5 s while push is
  unhealthy, 60 s safety revalidation when healthy, immediate reload
  on visibility/focus/online, paused while hidden.
- **Singleflight + cache derived state:** concurrent readers share
  one build; the payload is pre-serialized once, served gzip with
  ETag/304, and unchanged state is never re-pushed. Room-to-entity
  resolution is cached (registry-invalidated, TTL safety net) —
  never a `/states` fetch per call. History days are cached (past
  days LRU, today short TTL).
- **Wire discipline:** static assets gzip-compressed once at startup,
  served `immutable` with ETag; index/API `no-cache` with ETag so
  revalidation is a 304, not a body. **Small payloads:** send only
  what the UI renders; no raw HA state dumps to the browser.

### Verify, every time

- Run `python3 scripts/perf_check.py` **before every push that
  touches UI or API** (it also runs in CI). It checks the bundle
  gzip budget, mock payload size/latency and service-call batching,
  deterministically and in seconds.
- **Record before/after measurements** for any performance-relevant
  change (bundle kB gzip, payload size, request counts, timings) in
  the changelog entry or the change summary. "Feels faster" is not a
  measurement; a budget breach is a failing check, not a discussion.

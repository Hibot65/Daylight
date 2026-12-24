# Daylight 0.1.0 — verification

Local Python 3.12:
- 18 automated HTTP, preference, parser and data-cache tests passed.
- Settings migration (existing custom city, timezone, theme preserved); full preference validation; searchable local team catalog; authenticated location lookup; CSRF, ingress guard, read-only display, preview parity, and persistence.
- Fixture tests for weather and five-day data, Fahrenheit request, geocoding, publisher feed text and unsafe XML rejection, ESPN event filtering, team aliases, date ranges, game recaps, duplicate headlines, and retaining last-good values on provider failure.
- Node simulated DOM/Fetch frontend test passed: live clock, weather and five-day display, source-attributed headline, 30-minute alert, team autocomplete and save, theme update, and disconnected display retains last data.
- JavaScript syntax and Home Assistant configuration manifest checks passed.

Not yet verified: actual external provider responses from the Pi, visual rendering and new-tab ingress preview in a real browser, Docker image build, both architectures, and actual Supervisor-managed update. No browser executable or Docker daemon is available in this test environment. Provider parsing is fixture-tested, not a guarantee of external APIs. The sports adapter uses an unofficial endpoint. News is direct publisher RSS metadata/excerpts, not independent reporting-wire access or generated editorial summaries.

Prior v0.0.2: nine HTTP/storage tests passed; ingress preview source and read-only parity verified; Pi runtime remained unverified by this environment.

## 0.1.1 reliability / window-fit update
- 23 Python tests passed, including authenticated refresh, rate limiting, real background scheduler re-fetch of configured fixtures, provider diagnostics, compressed response handling, incomplete optional weather data, and bounded sports queries.
- Node simulated DOM test passed, including measured viewport scaling, both section visibility, provider status and sync click. This is a geometry simulation, not a real-browser screenshot or validation on every device.
- The actual provider failures on the remote Pi remain undiagnosed until the new Data connection panel or Supervisor/app logs show the underlying reason. External APIs, Docker and Home Assistant runtime were not tested here.

## 0.1.2 ESPN single-date correction
- User's real HA diagnostics showed weather/news fresh and all selected ESPN feeds HTTP 400.
- Public third-party endpoint documentation and bug reports corroborate that the ESPN Site API rejects date ranges and accepts individual dates.
- 25 local backend tests and Node frontend simulation passed, including strictly single-date request parameters, deduplication, daily cache reuse and invalidation, partial-day errors, overnight date handling, and the manual refresh scheduler.
- Live ESPN connectivity/availability still requires verification on the actual Pi. Do not interpret an empty off-season scoreboard as a network failure.

## 0.2.0

- 31 Python unittest cases pass, including preference migration, stock calculation, Hebcal location/conventions, route lookup and flight expiry with mocked provider data.
- Node simulated frontend smoke test covers weather flip, news rotation, market/Shabbat/flight tiles, editable settings and existing features.
- Added optional Chromium fixture test across five viewport sizes; unable to launch Chromium in this execution environment (installed launcher has no browser binary). Actual rendered layout, live provider responses and Home Assistant/Pi installation remain unverified.

## 0.2.1

- 32 Python tests passed, including long RSS queues (75 default-region fixture stories), 15-minute refresh intervals, age filtering, migration and speed validation.
- Node simulated frontend test passed: duplicated looping carousel tracks, unchanged news track on polling, speed persistence, weather flip, existing settings and display.
- Optional Chromium smoke tests updated for collapsible settings and animation; browser binary remains unavailable in this environment. Actual iPad display and source connectivity not verified.

## 0.2.2

- 36 Python tests passed, including flight date matching, provider parsing, revised times, monthly quota, day-of display, shared queries and arrival clearing.
- Node frontend simulation passed with simultaneous weather, separate sports lanes, flight dialog and settings persistence.
- Real iPad rendering and real provider credentials/network responses remain unverified.

## 0.2.3

- 38 Python tests pass, including regular US session hours, holidays/early closes, closed-market cache, stock preference migration, flight-only refresh authentication and force refresh eligibility.
- Node frontend simulation passes: horizontal sports tracks with reading pauses, static single games, configurable stock polling, and independent flight sync.
- Real iPad/Chromium rendering, commercial source connectivity and Home Assistant deployment are unverified; Chromium executable is missing its underlying browser binary.

## 0.2.4

- 39 Python unit/integration tests pass, including flight status through both public display and authenticated preview APIs, key exclusion and removal on confirmed arrival.
- Node frontend simulation passes, including uninterrupted horizontal sports carousel activation, flight status labels for in-flight/delayed/unavailable states, scheduled/revised times, last-known status and source timestamp.
- Live AeroDataBox requests using the user's key and iPad rendering remain unverified; the browser binary is unavailable.

## 0.2.5

- 40 Python tests pass, including persistent four-hour arrival retention, expiry, cross-midnight cases, runway time parsing and public display status.
- Node frontend simulation passes: time-based plane position advances with the clock, respects revised ETA and runway departure, stays below 100% until provider-confirmed arrival, and starts at origin before departure.
- Live provider responses and actual browser/iPad visual rendering remain unverified.

## 0.2.6

- 40 Python tests pass.
- Node frontend simulation passes: empty flight tile remains visible with Shabbat disabled, displays the parked-plane empty state, returns to legacy/active flight details when available, and retains existing arrival/progress behavior.
- Actual iPad rendering remains unverified because the browser binary is unavailable.

## 0.2.7

- 41 Python tests pass, including league-wide selection, preference validation/migration, deduplication and league-only following.
- Node frontend simulation passes, including league settings persistence, same-day minute countdown changes without carousel restart and other-day scheduled time.
- Actual iPad/browser rendering unverified; local Chromium binary is unavailable.

## 0.2.8

- 47 Python unit/integration tests pass; six new reliability tests cover an in-place upgrade from rollback-journal SQLite (preferences, flight quota, and cache retained), concurrent feed writes/settings saves/display reads/quota operations, a reader during an uncommitted WAL write, rollback and cached data retention, HTTP 429 retry isolation, and independent live/sports schedule workers.
- Node frontend simulation passes. A real local Python service starts on both configured ports and the browser-independent HTTP health endpoint reports 0.2.8, matching the app manifest.
- The Dockerfile no longer performs redundant package installation; its dependency/version check also passes in the local Python environment. Docker itself is not installed here. The repository CI workflow is intended to clean-build and start the image on native AMD64 and ARM64 runners. The user's Home Assistant Supervisor build, network access to image registries, and live provider connectivity are not verified here.

## 0.2.9

- 50 Python unit/integration tests and the dependency-free Node frontend simulation pass. New tests verify validated logo routes (including ingress preview), local persistence, bounded image validation and failure backoff, icon assets, two-row selection, logo fallback and existing continuous carousel behavior.
- A new real Chromium regression tests six viewport sizes, logo loads with mocked PNGs, compact card dimensions, two-row layout on iPad-sized landscape viewports, flight placement and the News heading. The local Chromium launcher has no browser binary, so actual browser validation is performed by the GitHub Actions workflow.
- The live ESPN CDN response on the user's network and Safari Home Screen cache behavior are not verified by the mocked local tests.

## 0.3.0

- 52 Python tests passed, including authenticated partial watchlist saves, closed-market quote bootstrap and future route previews.
- Node frontend simulation passed: category navigation, instant stock and flight persistence, unrelated unsaved preferences, and existing display functionality.
- Actual live provider responses and visual settings layout on iPad remain unverified; real browser/image verification is configured in GitHub Actions.

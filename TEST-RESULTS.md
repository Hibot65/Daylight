# Daylight 0.0.2 — verification

- Nine HTTP/storage tests passed, including the new authenticated display preview, asset parity, and denial on the unauthenticated listener.
- Node frontend simulation passed again.
- Actual Home Assistant ingress, browser popup/rendering and Pi deployment remain to be verified.

# Daylight 0.0.1 — verification

## Passed locally

- Python 3.12: eight HTTP/storage tests passed (`python -m unittest discover -s tests -v`).
- Read-only display, health, settings denial on the display port, trusted ingress peer enforcement, denial with forged identity headers, CSRF denial, preference validation, persistent SQLite reads after reopening, static asset routing.
- Production server process started on 8085, passed HTTP health and display checks, stopped cleanly via SIGTERM, restarted and passed checks again.
- YAML parsed successfully; repo URL, version, architecture list, port mapping, ingress port, watchdog, and startup behavior checked.
- JavaScript syntax checks passed.
- Node DOM/Fetch simulation (`node tests/frontend_smoke.js`): clock formatting, settings load/save, refresh, theme, 24-hour mode and offline retention passed.
- Configuration and ingress trust/URL design reviewed against official Home Assistant documentation.

## Not yet verified

- Actual Chromium/Playwright rendering and end-to-end browser test: attempted, but the environment's Chromium wrapper points to a missing executable. The optional browser test is included for rerun on a machine with installed Chromium. The Node test is a simulation, not evidence of visual rendering.
- Docker image build and real ARM64/AMD64 container execution: Docker is unavailable in the test environment. The Docker base image is designed for both architectures, and the configuration lists both; actual builds need to be verified.
- Supervisor installation, real ingress authentication, Watchdog recovery, persistence across Supervisor-managed restart/update, and Tailscale routing on your Pi are the deployment acceptance tests.
- No real GitHub upload or visibility change was made.

This is a tested local software prototype, not a certified Home Assistant installation.

# 0.3.0
- Organize settings into five quick-access categories with a persistent Save button and responsive watchlists.
- Add/remove stocks and flights immediately, without touching unsaved unrelated preferences. Show fetched prices, quote timestamps, route and flight timing in settings.
- Bootstrap new stock quotes even outside regular market hours; preserve market-hours polling for existing prices.
- Automatically prefetch eligible flight schedules and offer route-only previews for future dates beyond date-confirmed coverage without increasing the paid flight-status request budget.

# 0.2.9
- Move On the Horizon to the top of the sports column, leaving more space for news and Shabbat times on the left.
- Restore the News heading; shrink sports game cards, add team logos and compact two-row rolling lanes for busy schedules where screen space permits.
- Fetch team PNG logos through Daylight and cache them with a bounded disk footprint; show initials when unavailable.
- Include a Daylight sunrise favicon, Apple touch icon, and Home Assistant app icon.
- Keep the market refresh behavior, saved settings, and all 0.2.8 reliability fixes unchanged.

# 0.2.8
- Simplify the local Docker build: use the multi-architecture Python base directly, with no additional package downloads. Verify dependencies and the release manifest during image build.
- Use the add-on manifest as the single application version source; include the version in the health endpoint and startup log.
- Enable SQLite WAL, use a 15-second busy timeout, serialize writes, close connections and make flight quota transactions atomic. Preserve all saved settings and cached data in place.
- Isolate slow sports schedule requests and keep per-feed retry deadlines; rate-limited feeds respect backoff even during manual sync.
- Timestamp logs, distinguish local storage failures from provider failures and show full cache update timestamps in settings.
- Keep all 0.2.7 layout, sports and flight features.

# 0.2.7
- Move compact stock ticker to the top, compact weather alongside the clock, and enlarge the sports column. Remove redundant display section titles while preserving sports lane labels and provider status.
- Follow entire NBA, NFL, MLB or NHL leagues as well as individual teams, without duplicate games or duplicate league requests.
- Show minutes until same-day games in the selected timezone; update without restarting carousels.

# 0.2.6
- Keep On the Horizon visible at all times, with a parked-aircraft empty state when no flights are active.

# 0.2.5
- Retain confirmed arrivals for four hours before hiding them, including across midnight and restarts.
- Estimated flight timeline with moving plane icon, airport endpoints and remaining flight time; do not reach 100% until confirmed arrival. No additional flight API calls.

# 0.2.4
- Restore uninterrupted horizontal sports carousel motion; keep single-game cards stationary.
- Make flight status more prominent and explicitly label unavailable/unknown status.
- Test flight status through both display APIs and the frontend, including delays and arrival removal.

# 0.2.3
- Editable stock polling interval, default 60 seconds, during regular US market hours only; market session status and closed-market cache.
- Full-height horizontal sports lanes with a reading pause between cards and static single games.
- Authenticated flight-only manual sync, respecting quota and flight eligibility.
- Fix scheduler error handling for rate-limited sources.

# 0.2.2
- Combine current weather and five-day forecast into one steady view with condition icons.
- Separate live, upcoming, and recent sports lanes with enlarged live scores.
- Add flight-number/date/passenger dialog, multiple saved flights, day-of tracking and optional AeroDataBox free-plan key. Poll every 30 minutes; stop on reported arrival; budget cap and no-key sightings fallback.

# 0.2.1
- Continuous looping horizontal market ticker and vertical news/sports carousels with independent speed settings.
- News and sports lanes stretch into available screen space; full-window fit preserved.
- Every enabled news feed refreshes every 15 minutes, up to 25 recent stories per region (48-hour age limit).
- Collapsible settings categories and adjustable weather flip duration.

# 0.2.0
- Add rotating market quotes with popular default symbols and editable watchlist.
- Add Hebcal Shabbat candle lighting, Havdalah and parasha for the selected city, with editable minhag options.
- Add scheduled flight tile with optional free route lookup and ADS-B sightings. No paid API or account; scheduled times are manual, arrivals inferred rather than confirmed.
- Combine current weather and forecast into an alternating tile; vertical headline transitions.
- Preserve existing preferences and sync diagnostics.

# 0.1.2
- Fix ESPN HTTP 400: request single calendar dates rather than unsupported date ranges.
- Cache individual scoreboards; poll today's scoreboard (and yesterday's overnight), deduplicate event IDs and retain partial schedule results with a diagnostic.
- Reset the in-memory scoreboard cache on manual sync.

# 0.1.1
- Full-window fit with news and sports both visible, including portrait. Rotate only entries.
- Sync everything now in settings, per-provider connection diagnostics, retry on failure.
- Smaller ESPN schedule batches and separate current score queries; gzip response support and tolerant weather parsing.

# 0.1.0
- Current weather, five-day forecast, wind, humidity, sunrise and sunset.
- Publisher RSS news for US, Israel, world, optional business and technology.
- Searchable 124-team NBA/NFL/MLB/NHL catalog; league scoreboard filtering, live scores, 30-minute alerts, upcoming games and seven-day score recaps.
- Responsive adaptive/landscape/portrait layout; automatic content rotation.
- SQLite provider cache, stale/error states, settings migration and configurable units.
- No flight tracking in this release.
# 0.0.2
- Added Open Display to settings, opening the real clock via authenticated ingress in a new tab.
- No need for direct access to port 8085 to preview the clock remotely.

# 0.0.1
- First deployment test: read-only clock, two themes, timezone and clock format.
- Home Assistant ingress-only settings, SQLite persistence, 15-second polling.
- HTTP watchdog health endpoint, ARM64 and AMD64 configuration.

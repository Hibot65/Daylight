# Daylight 0.2.8

A calm, glanceable, self-hosted Home Assistant app (add-on). Designed for a dedicated tablet or browser on your own network.

## Install / update

1. Open Home Assistant through your existing trusted LAN or Tailscale connection.
2. Go to Settings → Apps (Add-ons on older versions) → Install app / Add-on Store.
3. Add repository `https://github.com/Hibot65/Daylight` via the three-dot Repositories menu. The Supervisor must be able to clone it for installation or updates. A private GitHub repository without Supervisor credentials won't work as a remote app repository. If making code public temporarily, review the entire history first; public code may be copied immediately. A local app folder is a private alternative.
4. Install Daylight. The Supervisor builds the image on your device; the initial install and updates need internet access to pull the Python base image. Keep Protection mode enabled.
5. Enable Start on boot, Watchdog, and Show in sidebar; start the app. Healthy startup logs: `Daylight 0.2.8 ready: display 8085, HA ingress 8099`.
6. Open Web UI to configure the app through authenticated Home Assistant ingress.
7. On a screen connected to your trusted LAN, visit `http://YOUR-HA-LAN-IP:8085/`. Substitute your Pi's IP address, and the host port if remapped in the Network tab. Tailscale direct port access depends on your tailnet routing. Alternatively select Open Display in settings to preview it through HA ingress.
8. For an existing installation: refresh/check for updates in the app store and install version 0.2.8. Do not uninstall the old version; its `/data` preferences are migrated automatically. App updates may take a few minutes to appear in the HA update dialog. If HA still reports the previous version after the update, check Settings → System → Logs → Supervisor for the failed build or download; the Daylight app log only shows the running version. Do not uninstall or remove its repository to force a rebuild.

## Features and settings

- Clock, local date and two themes: After Hours and Morning Paper.
- Adaptive layout, with landscape and portrait preferences; both news and sports remain visible in portrait and landscape. The complete canvas is measured and scaled to fit the viewport without scrolling; longer lists rotate within their own sections. Very small screens may require smaller text.
- Open-Meteo city search, current temperature/conditions, today's high/low, wind, humidity, sunrise and sunset, and five-day high/low forecast with condition icons in a single steady view. Fahrenheit/mph default; Celsius/km/h optional. Choosing a search result fills the clock city/timezone; both remain editable. If an old installation has a custom clock city, select its actual weather city instead of guessing coordinates.
- US, Israel and world news enabled by default; Business and Technology optional. BBC News and Times of Israel publisher RSS feed headlines and brief excerpts, ordered across regions, exact-title deduplication, obvious editorial-label filtering, and attribution. Stories continuously scroll vertically, newest-first within each region, up to 25 dated stories per region from the past 48 hours (75 by default, subject to RSS availability). Enabled feeds refresh every 15 minutes. Feed selection is editorial, not a guarantee of objective reporting or comprehensive wire coverage; no AI-generated article summaries and no paywall bypass.
- Local autocomplete directory of 124 NBA, NFL, MLB and NHL teams. Search by city, team, abbreviation or league; choose suggestions and remove selections. Favorites are initially empty, never guessed. All selected teams are saved locally.
- ESPN unofficial league scoreboards supply live scores, 30-minute pregame banners, upcoming games for seven days, and completed results from the past seven days with a deterministic score-margin recap. ESPN stopped accepting multi-date scoreboard queries; the app requests each calendar date independently and caches successful individual days to avoid unnecessary requests. Partial schedule failures are labeled and do not discard successful or cached results. Provider availability, limits and delays may vary; no guarantee of complete or real-time data.
- Markets: continuous horizontal ticker; default SPY, QQQ, AAPL, MSFT, NVDA, AMZN, GOOGL, TSLA and META, editable or hideable by clearing the list. Yahoo Finance unofficial chart interface, 60-second polling by default (editable 60–900 seconds) during regular US equity trading hours only; no automatic requests overnight, weekends or scheduled market holidays, including standard early closes. Closed-market displays retain the last available timestamped quote; new symbols wait for the next session. Prices may be delayed, timestamp and currency are displayed. Changes are calculated from the prior available trading session.
- Shabbat: Hebcal candle lighting, Havdalah and weekly parasha for the selected weather coordinates/timezone; defaults are 18 minutes before sunset outside Israel, 20 in Israel, 40 Jerusalem, 30 Haifa/Zikhron Yaakov, and 8.5° nightfall. Change the conventions in settings. These are approximate times, not a substitute for local halachic guidance.
- Flights: enter a flight number, choose its departure date and passenger name in a two-step dialog, then Save settings. Up to 12 saved flights; the display shows flights on the departure day and continues keyed tracking for up to two additional days if unconfirmed. AeroDataBox via RapidAPI provides scheduled/revised times, delays, flight progress, cancellation and confirmed arrival when available. Get a free Basic-plan key from https://rapidapi.com/aedbx-aedbx/api/aerodatabox/pricing and paste it in authenticated settings; no paid plan required for light use. The Pi prefetches schedules within seven days and polls active flights every 30 minutes; a persistent 180-request rolling 31-day cap protects the advertised 400-unit free quota. Multiple passengers on one flight share requests. Use Sync flights now in flight settings to refresh eligible saved flights immediately, independently of other feeds, within the same request budget. On provider-confirmed arrival, the tile remains visible for four hours after the confirmation is cached, then disappears automatically. On the Horizon always remains visible; when no tracked flights are active it displays a parked-aircraft illustration and a quiet runway message. The plane timeline estimates progress from the available departure and arrival times; it is not an actual location or distance tracker, and only reaches 100% on confirmed arrival. Without a key, Daylight shows only route/aircraft sightings on the selected day, not date-confirmed status or ETA. Old manually entered flights remain in the legacy section.
- Markets, headlines and sports loop continuously with independent adjustable scrolling speeds. Follow favorite teams and/or entire NBA, NFL, MLB or NHL leagues; overlapping choices are deduplicated. Same-day upcoming games show live minutes-to-start in the display timezone. The full-width ticker sits at the top, clock and weather share the left overview, and sports occupies the larger right column. Sports has three simultaneous independent lanes; live games have larger scores and single games stay still and multiple games scroll sideways continuously without pauses. Settings categories are collapsible, including speed controls.
- On-screen preferences update every 15 seconds while connected. Weather refreshes every 600 seconds, news every 900 seconds, live sports every 60 seconds and seven-day schedules/recaps every 600 seconds for followed leagues; a new location or league triggers fetching on the next scheduler pass. All third-party data is fetched by the Pi, not the display browser.
- Last good provider data is persisted to SQLite for temporary outages, with stale/unavailable indicators. No fabricated scores, forecast or news. The clock continues ticking if the backend temporarily disconnects after loading.

Use **Sync everything now** in settings to queue an immediate refresh of every configured provider using your saved settings. The connection panel shows cache update date/time and sanitized failure reasons for each source, including local database errors separately from provider failures. Manual sync respects rate-limit backoff and the flight request budget.

## Privacy and access

Port 8085 is read-only and intentionally unauthenticated for dedicated trusted-network displays. It exposes displayed news, weather, teams, stocks, Shabbat times, flight itinerary and city label to anyone who can reach that port. Do not publish it to the internet, forward it through WAN ports, or enable Tailscale Funnel. For authenticated remote viewing use Open Display inside Home Assistant. Ingress settings are on separate unpublished port 8099, restricted to the Supervisor's actual TCP peer IP (172.30.32.2), with a CSRF token on changes. Home Assistant authenticates users. The display API doesn't return the preference record, coordinates, CSRF token or team selection IDs; displayed actual game data necessarily identifies teams.

Preferences and cached content are stored in `/data/preferences.sqlite3` (with SQLite WAL/SHM sidecars while running); keep a Home Assistant backup before uninstalling or removing app data. Old clock settings are automatically preserved; no migration can recover missing weather choices. No Daylight accounts or analytics. Full flight status requires a third-party free-plan API key. External data sources receive your server's IP and weather coordinates or city search queries. Sports requests are league-wide, not team-specific; only league-wide sports data is requested. Stock symbols and Shabbat coordinates are sent to Yahoo Finance/Hebcal. Saved flight numbers/dates are submitted to AeroDataBox when keyed, or public flight numbers/callsigns to ADSBdb/adsb.lol for limited sightings. Passenger names and booking details never go to providers; names are displayed on the trusted LAN screen. The API key is stored locally and sent only to the configured API host.

## Development

Python 3.12+, standard-library backend and browser frontend. Docker builds on aarch64 and amd64. No external Python dependencies.

```sh
python -m unittest discover -s tests -v
node tests/frontend_smoke.js
# Optional real-browser test when Chromium is installed:
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
# Optional container build:
docker build -t daylight:0.2.8 daylight
docker run --rm -p 127.0.0.1:8085:8085 -v daylight-data:/data daylight:0.2.8
```

Standalone Docker above exposes the screen only. For production settings use Home Assistant ingress. In development the tests simulate the trusted Supervisor explicitly.

See TEST-RESULTS.md for test limitations. For updates, bump `daylight/config.yaml` (the sole runtime version source) and commit through GitHub, then refresh HA's app store. Verify the installed version via the startup log or `/health`. Do not put secrets or user preferences in source control.

Data sources: [Open-Meteo](https://open-meteo.com/) (attribution, CC BY 4.0 data), [BBC News](https://www.bbc.com/news), [Times of Israel](https://www.timesofisrael.com/), ESPN league scoreboards, Yahoo Finance chart interface (both unofficial, subject to change), [Hebcal](https://www.hebcal.com/), [ADSBdb](https://www.adsbdb.com/), [adsb.lol](https://www.adsb.lol/). Use personally and respect provider terms. Home Assistant: [configuration](https://contributors.home-assistant.io/apps/reference/configuration/), [ingress](https://contributors.home-assistant.io/apps/guides/ingress/), [repository guide](https://contributors.home-assistant.io/apps/guides/repository/).

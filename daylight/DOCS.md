# Daylight setup

1. Enable Start on boot and Watchdog, then start Daylight; keep Protection mode enabled.
2. Open Web UI for authenticated settings.
3. Search for a city and choose the exact location; edit the display name/timezone if needed. Fahrenheit/mph default, Celsius/km/h optional.
4. Select a theme, layout and news coverage. Search your favorite NBA/NFL/MLB/NHL teams and tap suggestions to add them. Tap a selected team to remove it. Save.
5. Choose Open Display to preview via Home Assistant, or open http://YOUR-HA-LAN-IP:8085/ on a dedicated browser (substitute the Pi's real IP and mapped port).
6. Changes appear within 15 seconds while connected. Allow up to a few minutes for initial external data retrieval. Weather updates every 10 minutes, news every 15 minutes, live sports every minute; schedules and recaps every 10 minutes. All sections remain visible in portrait and landscape; individual lists rotate and the complete dashboard fits the window.
7. Use **Sync everything now** to re-fetch all saved sources. The Data connection panel shows specific failures. If weather is missing after upgrading a custom legacy clock location, choose a location. If a provider fails, cached information is labeled stale or the section shows unavailable. No fake data is shown. Sports uses single-date ESPN scoreboards with a local day cache; ESPN endpoints are unofficial, and news excerpts are publisher-generated rather than AI summaries.
8. If direct display access over Tailscale fails, use authenticated Open Display or your LAN while at home.
9. Settings and cache are stored in /data/preferences.sqlite3. Back up Daylight before uninstalling. Do not expose the unauthenticated display port via WAN forwarding. Settings ingress port 8099 is unpublished.
10. Updates require a reachable repository. Refresh the store, install the new version, and inspect Logs. Do not uninstall Daylight just to update.

Weather calls send coordinates to Open-Meteo, city searches send the typed query, and all external sources see the host IP. Sports fetch league scoreboards, with team filtering done locally. No cloud account or paid API keys required. See the repository README and TEST-RESULTS.md for data limitations and tests.

## New in 0.2.0

Choose popular or custom comma-separated stock symbols (empty hides the tile). Shabbat times follow the searched weather city; set local candle lighting and Havdalah conventions. Add one flight, optionally use free route lookup, and enter scheduled departure and arrival with airport-local timezones. Live sightings are opt-in and are not airline-confirmed status. The displayed itinerary is visible to trusted LAN viewers; route lookup and tracking send public flight identifiers to external providers. See README for expiry behavior and limitations. Current weather and forecast alternate in one tile; news advances vertically.

## New in 0.2.1

Markets scroll horizontally; headlines and sports continuously scroll vertically inside their available columns. Open Carousel speeds in settings to independently adjust the three scrolling speeds and weather flip interval. Up to 25 dated stories per enabled region, limited to 48 hours old and refreshed every 15 minutes. All settings groups are collapsible.

## New in 0.2.2

Weather is now one fixed current/forecast view. Live games, upcoming games and recaps have independent lanes. For flight status, open On the Horizon, add a flight number, select its departure day and name the passenger, then save. For full status configure an AeroDataBox RapidAPI free-plan key. Without it, sightings are unconfirmed and no ETA is available. See README for monthly cap and privacy details.

## New in 0.2.3

- Markets refresh every 60 seconds by default during regular US equity sessions only; choose 60–900 seconds under Markets. Scheduled US holidays and standard early closes are respected. Closed markets retain last-known timestamped quotes. Non-US tickers and unusual exchange closures are not independently scheduled.
- Sports lanes slide horizontally with reading pauses; single games remain static and card heights are not vertically cropped.
- Under On the Horizon · flight, save edits and select Sync flights now. This bypasses the normal refresh delay for eligible saved flights without refreshing other feeds or bypassing the request cap. Use Data connection to inspect provider results.

## New in 0.2.4

Sports cards roll horizontally continuously without reading pauses. A single game stays stationary. Flight status is emphasized on the travel-day card, with explicit unavailable/unknown states and last update time when available.

## New in 0.2.5

Confirmed arrivals remain visible for four hours after the confirmation is cached. The flight timeline estimates time-based progress from departure (runway time when available) to revised or scheduled arrival, not actual geographic position. It stays at the origin before departure, stops short of completion if ETA has passed without confirmation, and reaches 100% on confirmed arrival. Flights without sufficient time/status data retain the plain route view.

## New in 0.2.6

On the Horizon always remains visible, even after the last flight expires. The empty state uses a parked-plane illustration and a clear no-active-flights message. No additional API requests.

## New in 0.2.7

Stocks run across the top. Clock, weather, Shabbat, flights and headlines form the left overview; the larger right column contains sports. Portrait windows stack the panels. Under Sports · teams & leagues, select an entire league or individual favorites, or both. Same-day upcoming games show minutes until scheduled start in the dashboard timezone. Other games retain the weekday and local time.

## New in 0.2.8

This reliability release preserves your settings and cached data. Its Docker build no longer needs a separate package-server request. The database uses WAL and serialized writes; live feeds have separate workers from slower schedule fetches. Rate-limited feeds wait before retrying, even if you request a manual sync. Data connection shows the date and time of the last cache update and distinguishes local database errors from provider responses.

Update through the Home Assistant app store. Check the version on the app information page and the startup log (`Daylight 0.2.8 ready`). If the app still reports 0.2.6 or 0.2.7, inspect Settings → System → Logs → Supervisor immediately after attempting the update, and report the build/install error. Keep the old app installed and retain your backup; do not delete its data.

## New in 0.2.9

On the Horizon now appears above sports. News has a visible heading, while sports matchups use compact cards, recognizable team logos, and two rows in busy lanes where height allows. Team logos come from ESPN's CDN via a bounded on-device cache; team initials appear if an image is unavailable. The existing sports filtering, continuous motion, countdowns and settings remain. The website's favicon and Safari Add to Home Screen icon use Daylight's original sunrise design; existing Home Screen shortcuts may need to be re-added once for the new icon to appear.

## New in 0.3.0

Settings are organized into Display, News & sports, Markets, Flights and Data categories with a persistent Save button for general preferences. Add/remove stocks and flights independently; these changes are saved immediately without submitting other draft settings. A new stock with no cached quote fetches the latest available quote even during closed market hours. Existing quotes still pause outside US regular hours; a failed initial closed-market lookup retries at most every six hours. Flight details fill in automatically when the provider has the date-specific information; far-future or unkeyed upcoming flights can show a route-only preview that does not confirm the date. Flight lookups retain the existing quota and visibility rules.

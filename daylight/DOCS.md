# Daylight setup

- Enable Start on boot and Watchdog, then start Daylight.
- Open Web UI to access Home Assistant-authenticated settings.
- Enter a city label and its IANA timezone (e.g. America/New_York or Asia/Jerusalem). The label does not automatically determine the timezone.
- Pick a theme and clock format, then save.
- Select **Open Display** to preview the clock in a new browser tab through authenticated Home Assistant ingress.
- Open http://YOUR-HA-LAN-IP:8085/ on your display browser. Replace YOUR-HA-LAN-IP with the actual host IP. Changes are polled every 15 seconds.
- Port 8085 can be remapped in Network settings. Only expose it on trusted networks; it is read-only, not authenticated. Do not expose ingress port 8099.
- Preferences are saved in /data/preferences.sqlite3. Back up Daylight before uninstalling.
- If the display says offline, verify Daylight is started, check its logs, and confirm the display can reach the Pi. The clock keeps running with the last loaded preferences.
- If the settings form fails, reopen it using the Home Assistant Open Web UI button. Do not try to access port 8099 directly.
- If GitHub access is revoked, the installed app should keep running; updates and reinstalls can fail.
- v0.0.2 is a deployment test only. Refer to the repository README for complete upload instructions and test limits.

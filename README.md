# Daylight 0.0.2

A minimal, private ambient clock dashboard and Home Assistant app (formerly add-on).
This release verifies deployment first; weather, news, sports and flights are not implemented yet.

## Upload to Hibot65/Daylight

1. Extract the ZIP. Its root contains this README, `repository.yaml`, the `daylight/` app folder and `tests/`.
2. Keep the existing GitHub repository private while uploading. Go to https://github.com/Hibot65/Daylight.
3. On a computer, choose **Add file → Upload files** and drag the extracted root files and folders into the uploader. Confirm that the uploader shows `daylight/config.yaml`, not `Daylight/daylight/config.yaml`. Commit to the default branch. If the repository already has a README, replace it with this README or merge it.
4. On iPad/iPhone, Files can extract the ZIP; GitHub's mobile file picker may flatten subfolders. If so, use GitHub desktop mode and **Add file → Create new file**, entering each relative path (including slashes), then paste the corresponding text and commit. Alternatively use a Git client or a computer to upload the folders intact. Do not upload the ZIP itself as the app.

With Git installed, an alternative is to clone your repository, copy the extracted contents into the clone (do **not** delete its hidden .git folder), review the diff, then commit and push to the default branch using your normal GitHub credentials:

```sh
git clone https://github.com/Hibot65/Daylight.git
cd Daylight
# Copy the extracted ZIP contents into this working directory.
git add README.md repository.yaml .gitignore daylight tests TEST-RESULTS.md
git diff --cached --stat
git commit -m "Add Daylight v0.0.1 deployment test"
git push
```

No credentials, personal configuration or data belong in the repository.

## Install remotely over Tailscale

1. Connect Tailscale and open your existing Home Assistant UI. Verify the host is a 64-bit architecture (`aarch64` or `amd64`). 32-bit ARM is not supported.
2. The Supervisor must be able to clone the repo. If you choose temporary public visibility, review **all** repository contents and history for secrets before exposing it. Public code can be copied immediately; switching back is not guaranteed to erase copies. Keep the repo reachable through the complete install/start test. Use the private local-app alternative below if exposure is unacceptable.
3. In Home Assistant, go to **Settings → Apps (or Add-ons) → Install app / Add-on Store**. Open the three-dot menu, choose **Repositories**, paste `https://github.com/Hibot65/Daylight` and add it.
4. Find **Daylight** under the Daylight repository section. Select **Install**. Supervisor builds the Docker image on the Pi; allow several minutes and avoid stopping existing Home Assistant services. First installation requires internet access for the base image and timezone package.
5. Check the Network configuration: host TCP port 8085 should be mapped to container TCP port 8085. If already used, choose another host port and substitute it in the display URL.
6. Enable **Start on boot** and **Watchdog**, then choose **Start**. Keep Protection mode enabled. Check Logs for `Daylight 0.0.2 ready: display 8085, HA ingress 8099`.
7. Select **Open Web UI**. This opens settings inside Home Assistant via authenticated ingress; optionally turn on **Show in sidebar**.
8. Save a city, matching timezone, theme and time format. Select **Open Display** for an authenticated preview in a new tab, even if direct port 8085 is unreachable over Tailscale.
9. On a separate screen on your home network, open `http://<HA-LAN-IP>:8085/` (replace the placeholder with your Pi's LAN IP). Do not enter the angle brackets. If Tailscale permits access to this host port, you may also use the Pi's reachable Tailscale IP or its LAN IP via an approved subnet route. The Home Assistant Tailscale app may only route ingress/HA, so direct display access is not guaranteed remotely.
10. Verify the clock, save another theme in the settings page, and wait up to 15 seconds while connected (allow longer with a sleeping/backgrounded browser). Restart Daylight and verify the preferences remain.
11. If you choose to return the GitHub repository to private, the locally built app should continue running. Repository refreshes, updates, rebuilds and reinstalls may fail until access is restored. Do not remove the repository as a way to change its visibility.

## Private local-app alternative

Use an authenticated file-management or Samba app that provides access to the Home Assistant local add-ons share, and copy the inner `daylight/` folder into that share so the Supervisor sees `/addons/daylight/config.yaml` (newer terminology may use `/local_apps`). Refresh the app store; look under Local apps/add-ons. This requires a working share/file-manager connection, but not publishing source. No SSH or direct Pi access is needed if the share is reachable securely over Tailscale.

## Security / storage

- Port 8085 is intentionally read-only and exposes the clock preferences, including the chosen city label and timezone, to clients able to reach the port. Do not forward it to the internet or use it for sensitive personal information. Use a trusted LAN/tailnet.
- Ingress uses separate, **unpublished** container port 8099. Settings only accept connections from the Supervisor's documented internal IP, 172.30.32.2; Home Assistant handles login. The sidebar is configured for administrators, and writes additionally require a random per-process anti-CSRF token. No standalone settings login is provided, and no third-party network requests are made by the dashboard.
- Preferences are stored in the add-on's persistent `/data/preferences.sqlite3`, not GitHub. Include Daylight in Home Assistant backups. Uninstalling/deleting app data can erase preferences.
- Never enable WAN port forwarding, Tailscale Funnel, host networking, or additional privileges for this test.
- The clock uses the display device's current time, converted to the chosen timezone; keep its system clock synchronized.

## Local development / tests

Run from this repository root (Python 3.12+ with system timezone database):

```sh
python -m unittest discover -s tests -v
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

Optional Docker build on a computer with Docker:

```sh
docker build -t daylight:0.0.1 daylight
docker run --rm -p 127.0.0.1:8085:8085 -v daylight-data:/data daylight:0.0.1
```

Open http://localhost:8085/. This standalone command exposes only the read-only screen. Production settings deliberately require the Home Assistant Supervisor proxy; the browser test simulates it separately.

For future updates, bump the version in `daylight/config.yaml`, update the changelog, and commit code. Reopen repository access as needed, refresh the store, install the update, check logs and verify saved settings. No registry or CI publishing is required for this build-from-source design.

## References

- [Home Assistant app configuration](https://contributors.home-assistant.io/apps/reference/configuration/)
- [Ingress guide](https://contributors.home-assistant.io/apps/guides/ingress/)
- [Repository guide](https://contributors.home-assistant.io/apps/guides/repository/)

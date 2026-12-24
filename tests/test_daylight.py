import json
import sys
import tempfile
import threading
from datetime import datetime, timezone
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "daylight"))
from app import DEFAULTS, LEGACY_DEFAULTS, Server, Store, validate, VERSION
from unittest.mock import patch


class DaylightTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(self.temp.name)
        self.servers = []
        self.display = self.start("display")
        self.admin = self.start("ingress", trusted_ip="127.0.0.1")
        self.locked = self.start("ingress")  # actual production trust rule

    def start(self, mode, **options):
        server = Server(("127.0.0.1", 0), self.store, mode, **options)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.servers.append((server, thread))
        return f"http://127.0.0.1:{server.server_port}"

    def tearDown(self):
        for server, thread in self.servers:
            server.shutdown()
            server.server_close()
            thread.join()
        self.temp.cleanup()

    def req(self, origin, path, data=None, headers=None):
        request = Request(origin + path,
                          data=json.dumps(data).encode() if data is not None else None,
                          headers=headers or {})
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, response.read()
        except HTTPError as response:
            return response.code, response.read()

    def token(self):
        return json.loads(self.req(self.admin, "/api/settings")[1])["csrf"]

    def save(self, value, token=None):
        return self.req(self.admin, "/api/settings", value, {
            "Content-Type": "application/json",
            "X-Daylight-CSRF": token or self.token()
        })

    def test_display_and_health(self):
        self.assertIn(b'id="clock"', self.req(self.display, "/")[1])
        code,raw=self.req(self.display, "/health")
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw),{"status":"ok","version":VERSION})
        self.assertEqual(json.loads(self.req(self.admin,"/api/settings")[1])["version"],VERSION)
        data=json.loads(self.req(self.display, "/api/display")[1])
        self.assertEqual(data["city"],DEFAULTS["city"])
        self.assertEqual(data["weather"]["status"],"loading")
        self.assertNotIn("location",data)
        self.assertNotIn("teams",data)

    def test_flight_status_on_display(self):
        from extensions import status_key
        now=datetime.now(timezone.utc).timestamp()
        flight={"number":"LY001","date":datetime.now(timezone.utc).date().isoformat(),"passenger":"Mom"}
        self.store.save({**DEFAULTS,"timezone":"UTC","flights":[flight],"flight_api_key":"fixture-key"})
        cache=self.servers[0][0].feeds
        data={"source":"AeroDataBox","status":"EnRoute","departure":{"airport":"TLV"},"arrival":{"airport":"JFK","revised":flight["date"]+"T12:00:00+00:00"}}
        cache.put(status_key(flight,True),data)
        for origin,path in [(self.display,"/api/display"),(self.admin,"/preview/api/display")]:
            code,raw=self.req(origin,path)
            self.assertEqual(code,200)
            payload=json.loads(raw)
            self.assertEqual(payload["flights"][0]["entry"]["data"],data)
            self.assertNotIn("fixture-key",raw.decode())
        cache.put(status_key(flight,True),{**data,"status":"Arrived"})
        self.assertEqual(json.loads(self.req(self.display,"/api/display")[1])["flights"][0]["entry"]["data"]["status"],"Arrived")
        self.assertEqual(cache.snapshot(self.store.read(),now+4*3600+5)["flights"],[])

    def test_whole_league_preferences(self):
        self.assertEqual(self.store.read()["sports_leagues"],[])
        self.assertEqual(self.save({**DEFAULTS,"sports_leagues":["NBA","NFL"]})[0],200)
        self.assertEqual(self.store.read()["sports_leagues"],["NBA","NFL"])
        self.assertEqual(self.save({**DEFAULTS,"sports_leagues":["INVALID"]})[0],400)
        self.assertEqual(self.save({**DEFAULTS,"sports_leagues":["NBA","NBA"]})[0],400)
        from app import migrate
        self.assertEqual(migrate({k:v for k,v in DEFAULTS.items() if k!="sports_leagues"})["sports_leagues"],[])

    def test_watchlist_immediate_partial_save(self):
        auth={"Content-Type":"application/json","X-Daylight-CSRF":self.token()}
        self.assertEqual(self.req(self.display,"/api/watchlist",{"stocks":["VOO"]},auth)[0],404)
        self.assertEqual(self.req(self.admin,"/api/watchlist",{"stocks":["VOO"]},{"Content-Type":"application/json"})[0],403)
        self.assertEqual(self.req(self.admin,"/api/watchlist",{"stocks":["VOO"]},auth)[0],200)
        self.assertEqual(self.store.read()["stocks"],["VOO"])
        self.assertEqual(self.store.read()["city"],DEFAULTS["city"])
        self.assertEqual(self.req(self.admin,"/api/watchlist",{"city":"Jerusalem"},auth)[0],400)
        flight={"number":"LY001","date":"2026-12-24","passenger":"Mom"}
        self.assertEqual(self.req(self.admin,"/api/watchlist",{"flights":[flight]},auth)[0],200)
        self.assertEqual(self.store.read()["flights"],[flight])
        self.assertEqual(self.store.read()["stocks"],["VOO"])

    def test_display_is_read_only(self):
        for path in ("/settings", "/api/settings", "/settings.js", "/api/teams", "/api/locations?q=NY"):
            self.assertEqual(self.req(self.display, path)[0], 404)
        self.assertEqual(self.req(self.display, "/api/settings", DEFAULTS)[0], 404)

    def test_ingress_rejects_direct_and_forged_headers(self):
        for path in ("/", "/api/settings", "/style.css", "/api/teams", "/api/locations?q=NY"):
            self.assertEqual(self.req(self.locked, path, headers={
                "X-Forwarded-For":"172.30.32.2","X-Remote-User-Id":"fake"
            })[0], 403)
        self.assertEqual(self.req(self.locked, "/api/settings", DEFAULTS)[0], 403)

    def test_csrf_required(self):
        self.assertEqual(self.save(DEFAULTS, "wrong")[0], 403)
        self.assertEqual(self.req(self.admin, "/api/settings", DEFAULTS,
                                  {"Content-Type":"application/json"})[0], 403)

    def test_valid_save_reflected_and_persisted(self):
        changed = {**DEFAULTS, "city":"Jerusalem", "timezone":"Asia/Jerusalem",
                   "theme":"morning-paper", "hour_format":"24"}
        self.assertEqual(self.save(changed)[0], 200)
        data=json.loads(self.req(self.display, "/api/display")[1])
        for key in ("city","timezone","theme","hour_format","units","layout"):
            self.assertEqual(data[key],changed[key])
        self.assertEqual(Store(self.temp.name).read(), changed)

    def test_invalid_save_atomic(self):
        for invalid in ({**DEFAULTS,"timezone":"bogus"}, {**DEFAULTS,"city":""},
                        {**DEFAULTS,"theme":"bad"}, {**DEFAULTS,"hour_format":"25"},
                        {**DEFAULTS,"extra":"bad"}, {**DEFAULTS,"city":42}, {**DEFAULTS,"teams":["NFL:BAD"]}, {**DEFAULTS,"units":"K"}, {**DEFAULTS,"location":{"name":"bad"}}):
            self.assertEqual(self.save(invalid)[0], 400)
            self.assertEqual(self.store.read(), DEFAULTS)

    def test_assets_and_relative_paths(self):
        self.assertIn(b'href="style.css"', self.req(self.admin, "/")[1])
        self.assertEqual(self.req(self.admin, "/settings.js")[0], 200)
        self.assertEqual(self.req(self.display, "/display.js")[0], 200)
        self.assertEqual(self.req(self.display, "/../app.py")[0], 404)

    def test_ingress_preview_uses_real_display(self):
        self.assertIn(b'href="preview/"', self.req(self.admin, "/")[1])
        self.assertEqual(self.req(self.admin, "/preview/"), self.req(self.display, "/"))
        self.assertEqual(self.req(self.admin, "/preview/api/display"), self.req(self.display, "/api/display"))
        for name in ("style.css", "display.js"):
            self.assertEqual(self.req(self.admin, "/preview/" + name), self.req(self.display, "/" + name))
        for path in ("/preview/", "/preview/api/display", "/preview/display.js"):
            self.assertEqual(self.req(self.locked, path)[0], 403)
            self.assertEqual(self.req(self.display, path)[0], 404)
        self.assertEqual(self.req(self.admin, "/preview/api/settings")[0], 404)
        self.assertEqual(self.req(self.admin, "/preview/api/display", DEFAULTS)[0], 404)

    def test_team_catalog_and_location_auth(self):
        result=json.loads(self.req(self.admin,"/api/teams")[1])
        self.assertEqual(len(result),124)
        self.assertIn("NBA:NY",{t["key"] for t in result})
        with patch("app.geocode",return_value=[DEFAULTS["location"]]) as mock:
            self.assertEqual(self.req(self.admin,"/api/locations?q=New%20York")[0],200)
            mock.assert_called_once_with("New York")
        self.assertEqual(self.req(self.admin,"/api/locations?q=x")[0],400)

    def test_legacy_migration_preserves_existing_settings(self):
        legacy={**LEGACY_DEFAULTS,"city":"Jerusalem","timezone":"Asia/Jerusalem","theme":"morning-paper"}
        with self.store.connect() as db:
            db.execute("UPDATE preferences SET value=? WHERE id=1",(json.dumps(legacy),))
        got=self.store.read()
        for key,value in legacy.items(): self.assertEqual(got[key],value)
        self.assertEqual(got["units"],"F");self.assertEqual(got["layout"],"adaptive")
        self.assertIsNone(got["location"])
        self.assertEqual(self.save({**got,"teams":["NBA:NY","MLB:NYY"]})[0],200)
        self.assertEqual(Store(self.temp.name).read()["teams"],["NBA:NY","MLB:NYY"])

    def test_manual_sync_and_diagnostics(self):
        auth={"Content-Type":"application/json","X-Daylight-CSRF":self.token()}
        self.assertEqual(self.req(self.display,"/api/status")[0],404)
        self.assertEqual(self.req(self.display,"/api/refresh",{},auth)[0],404)
        self.assertEqual(self.req(self.locked,"/api/status")[0],403)
        self.assertEqual(self.req(self.admin,"/api/refresh",{},{"Content-Type":"application/json"})[0],403)
        self.assertEqual(self.req(self.admin,"/api/refresh",{},auth)[0],202)
        self.assertEqual(self.req(self.admin,"/api/refresh",{},auth)[0],429)
        self.assertEqual(self.req(self.display,"/api/flight-refresh",{},auth)[0],404)
        self.assertEqual(self.req(self.admin,"/api/flight-refresh",{},{"Content-Type":"application/json"})[0],403)
        self.assertEqual(self.req(self.admin,"/api/flight-refresh",{},auth)[0],202)
        self.assertEqual(self.req(self.admin,"/api/flight-refresh",{},auth)[0],429)
        data=json.loads(self.req(self.admin,"/api/status")[1])
        self.assertIn("Weather",{x["name"] for x in data})
    def test_timezone(self):
        self.assertEqual(validate({**DEFAULTS,"timezone":"Asia/Jerusalem"})["timezone"], "Asia/Jerusalem")
        with self.assertRaises(ValueError):
            validate({**DEFAULTS,"timezone":"../UTC"})


if __name__ == "__main__":
    unittest.main()

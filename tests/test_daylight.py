import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "daylight"))
from app import DEFAULTS, Server, Store, validate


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
        self.assertEqual(self.req(self.display, "/health")[0], 200)
        self.assertEqual(json.loads(self.req(self.display, "/api/display")[1]), DEFAULTS)

    def test_display_is_read_only(self):
        for path in ("/settings", "/api/settings", "/settings.js"):
            self.assertEqual(self.req(self.display, path)[0], 404)
        self.assertEqual(self.req(self.display, "/api/settings", DEFAULTS)[0], 404)

    def test_ingress_rejects_direct_and_forged_headers(self):
        for path in ("/", "/api/settings", "/style.css"):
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
        self.assertEqual(json.loads(self.req(self.display, "/api/display")[1]), changed)
        self.assertEqual(Store(self.temp.name).read(), changed)

    def test_invalid_save_atomic(self):
        for invalid in ({**DEFAULTS,"timezone":"bogus"}, {**DEFAULTS,"city":""},
                        {**DEFAULTS,"theme":"bad"}, {**DEFAULTS,"hour_format":"25"},
                        {**DEFAULTS,"extra":"bad"}, {**DEFAULTS,"city":42}):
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

    def test_timezone(self):
        self.assertEqual(validate({**DEFAULTS,"timezone":"Asia/Jerusalem"})["timezone"], "Asia/Jerusalem")
        with self.assertRaises(ValueError):
            validate({**DEFAULTS,"timezone":"../UTC"})


if __name__ == "__main__":
    unittest.main()

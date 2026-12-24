"""Logo cache, same-origin routes, and icon files."""
import sys
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "daylight"))
from app import WEB, Server, Store
from logos import TeamLogoCache, png_ok, MAX_BYTES

FIXTURE = (WEB / "apple-touch-icon.png").read_bytes()


class LogoTests(TestCase):
    def test_cache_and_invalid_key(self):
        with tempfile.TemporaryDirectory() as d:
            cache = TeamLogoCache(d)
            self.assertTrue(png_ok(FIXTURE))
            self.assertFalse(png_ok(b"not a png"))
            self.assertFalse(png_ok(FIXTURE + b"x" * MAX_BYTES))
            with patch("logos.download_logo", return_value=FIXTURE) as fetch:
                self.assertIsNone(cache.get("NBA:../../secret"))
                self.assertEqual(cache.get("NBA:NY"), FIXTURE)
                self.assertEqual(cache.get("NBA:NY"), FIXTURE)
                self.assertEqual(TeamLogoCache(d).get("NBA:NY"), FIXTURE)
                fetch.assert_called_once()
                self.assertEqual(fetch.call_args.args[0]["abbr"], "NY")

    def test_outage_backoff(self):
        with tempfile.TemporaryDirectory() as d:
            cache = TeamLogoCache(d)
            with patch("logos.download_logo", side_effect=TimeoutError) as fetch:
                self.assertIsNone(cache.get("NFL:NYJ"))
                self.assertIsNone(cache.get("NFL:NYJ"))
                fetch.assert_called_once()

    def test_routes_and_icons(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(d)
            servers=[Server(("127.0.0.1",0),store,"display"),
                     Server(("127.0.0.1",0),store,"ingress",trusted_ip="127.0.0.1"),
                     Server(("127.0.0.1",0),store,"ingress")]
            for s in servers: threading.Thread(target=s.serve_forever,daemon=True).start()
            def fetch(s,path):
                try:
                    with urlopen(f"http://127.0.0.1:{s.server_port}"+path,timeout=3) as r:
                        return r.status,r.headers.get_content_type(),r.read()
                except HTTPError as e: return e.code,None,None
            try:
                display,ingress,untrusted=servers
                with patch("logos.download_logo",return_value=FIXTURE) as remote:
                    self.assertEqual(fetch(display,"/api/team-logo/NBA/NY.png"),(200,"image/png",FIXTURE))
                    self.assertEqual(fetch(ingress,"/preview/api/team-logo/NBA/NY.png"),(200,"image/png",FIXTURE))
                    self.assertEqual(fetch(untrusted,"/preview/api/team-logo/NBA/NY.png")[0],403)
                    self.assertEqual(fetch(display,"/api/team-logo/NBA/BAD.png")[0],404)
                    self.assertEqual(fetch(display,"/api/team-logo/NBA/../NY.png")[0],404)
                    remote.assert_called_once()
                for server,prefix in [(display,""),(ingress,""),(ingress,"/preview")]:
                    for name in ["favicon.png","apple-touch-icon.png","favicon.ico"]:
                        self.assertEqual(fetch(server,prefix+"/"+name)[0],200)
                self.assertEqual(fetch(display,"/")[2].count(b'apple-touch-icon.png'),1)
            finally:
                for s in servers:s.shutdown();s.server_close()

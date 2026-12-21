"""Optional smoke test: python -m pip install playwright; playwright install chromium."""
import os
import sys
import tempfile
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "daylight"))
from app import Server, Store

PREFIX = "/api/hassio_ingress/test-token/"
with tempfile.TemporaryDirectory() as folder:
    store = Store(folder)
    display = Server(("127.0.0.1", 0), store, "display")
    admin = Server(("127.0.0.1", 0), store, "ingress", trusted_ip="127.0.0.1")
    class Proxy(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def forward(self):
            if not self.path.startswith(PREFIX):
                self.send_error(404)
                return
            conn = HTTPConnection("127.0.0.1", admin.server_port)
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            conn.request(self.command, "/" + self.path[len(PREFIX):], body=body, headers=dict(self.headers))
            result = conn.getresponse()
            self.send_response(result.status)
            for key, val in result.getheaders():
                if key.lower() not in {"server","date","connection"}:
                    self.send_header(key,val)
            self.end_headers()
            self.wfile.write(result.read())
            conn.close()
        do_GET = do_POST = forward
    proxy = ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    servers = [display, admin, proxy]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            args = {"executable_path":os.environ["CHROMIUM_PATH"]} if "CHROMIUM_PATH" in os.environ else {}
            browser = p.chromium.launch(**args)
            screen = browser.new_page(viewport={"width":1280,"height":720})
            phone = browser.new_page(viewport={"width":390,"height":844})
            errors = []
            for page in (screen, phone):
                page.on("pageerror", lambda exc: errors.append(str(exc)))
            screen.goto(f"http://127.0.0.1:{display.server_port}/")
            expect(screen.locator("#clock")).not_to_have_text("--:--")
            expect(screen.locator("#city")).to_have_text("New York")
            phone.goto(f"http://127.0.0.1:{proxy.server_port}{PREFIX}")
            expect(phone.locator("#save")).to_be_enabled()
            phone.get_by_text("Location & time",exact=True).click()
            phone.locator("#city").fill("Jerusalem")
            phone.locator("#timezone").fill("Asia/Jerusalem")
            phone.get_by_text("Appearance",exact=True).click()
            phone.locator("#theme").select_option("morning-paper")
            phone.locator("#hour_format").select_option("24")
            phone.locator("#save").click()
            expect(phone.locator("#status")).to_contain_text("Saved")
            expect(screen.locator("#city")).to_have_text("Jerusalem", timeout=22000)
            expect(screen.locator("html")).to_have_attribute("data-theme","morning-paper")
            expect(screen.locator("#period")).to_have_text("")
            phone.reload()
            expect(phone.locator("#city")).to_have_value("Jerusalem")
            assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert screen.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors, errors
            browser.close()
            print("PASS: browser clock, ingress-prefix assets/API, mobile settings, live refresh, theme, persistence and layout")
    finally:
        for s in servers:
            s.shutdown()
            s.server_close()

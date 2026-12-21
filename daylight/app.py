"""Daylight: independent read-only display and trusted HA ingress listeners."""
import hmac
import json
import logging
import os
import secrets
import signal
import sqlite3
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WEB = Path(__file__).resolve().parent / "web"
SUPERVISOR_IP = "172.30.32.2"
DEFAULTS = {"city": "New York", "timezone": "America/New_York",
            "theme": "after-hours", "hour_format": "12"}
ASSETS = {"style.css": "text/css; charset=utf-8",
          "display.js": "text/javascript; charset=utf-8",
          "settings.js": "text/javascript; charset=utf-8"}
MAX_BODY = 4096
LOG = logging.getLogger("daylight")


def validate(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULTS):
        raise ValueError("Provide exactly city, timezone, theme and hour_format.")
    if any(not isinstance(v, str) for v in value.values()):
        raise ValueError("Each setting must be text.")
    city = value["city"].strip()
    if not city or len(city) > 80 or not city.isprintable():
        raise ValueError("City must be 1–80 printable characters.")
    tz = value["timezone"].strip()
    if not tz or len(tz) > 80 or tz.startswith(("/", ".")) or ".." in tz.split("/"):
        raise ValueError("Enter a valid IANA timezone, e.g. America/New_York.")
    try:
        ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("Enter a valid IANA timezone, e.g. America/New_York.") from None
    if value["theme"] not in {"after-hours", "morning-paper"}:
        raise ValueError("Choose a supported theme.")
    if value["hour_format"] not in {"12", "24"}:
        raise ValueError("Choose 12-hour or 24-hour time.")
    return {**value, "city": city, "timezone": tz}


class Store:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "preferences.sqlite3"
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS preferences (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO preferences VALUES (1, ?)", (json.dumps(DEFAULTS),))

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def read(self):
        with closing(self.connect()) as db:
            return json.loads(db.execute("SELECT value FROM preferences WHERE id=1").fetchone()[0])

    def save(self, value):
        value = validate(value)
        with closing(self.connect()) as db, db:
            db.execute("UPDATE preferences SET value=? WHERE id=1", (json.dumps(value),))
        return value


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, store, mode, trusted_ip=SUPERVISOR_IP):
        self.store, self.mode, self.trusted_ip = store, mode, trusted_ip
        self.csrf = secrets.token_urlsafe(32)
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "Daylight/0.0.2"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        # Do not log paths, headers or user preferences.
        pass

    def send(self, status, body, content_type="text/plain; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, status, value):
        self.send(status, json.dumps(value), "application/json; charset=utf-8")

    def trusted(self):
        # Check the actual TCP peer, never X-Forwarded-For or other client headers.
        return self.client_address[0] == self.server.trusted_ip

    def authorized(self):
        if self.server.mode == "ingress" and not self.trusted():
            self.send(403, "Settings are available only through Home Assistant ingress.")
            return False
        return True

    def file(self, name, mime):
        self.send(200, (WEB / name).read_bytes(), mime)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.authorized():
            return
        path = urlsplit(self.path).path
        mode = self.server.mode
        try:
            if mode == "display":
                if path == "/":
                    return self.file("display.html", "text/html; charset=utf-8")
                if path == "/api/display":
                    return self.json(200, self.server.store.read())
                if path == "/health":
                    self.server.store.read()
                    return self.json(200, {"status": "ok"})
                allowed = {"style.css", "display.js"}
            else:
                # Authenticated display preview. Reuse the same HTML, assets and
                # preference snapshot as the read-only wall display; all relative
                # URLs resolve below the ingress prefix and /preview/.
                if path == "/preview/":
                    return self.file("display.html", "text/html; charset=utf-8")
                if path == "/preview/api/display":
                    return self.json(200, self.server.store.read())
                if path in {"/preview/style.css", "/preview/display.js"}:
                    name = path.removeprefix("/preview/")
                    return self.file(name, ASSETS[name])
                if path in {"/", "/settings"}:
                    return self.file("settings.html", "text/html; charset=utf-8")
                if path == "/api/settings":
                    return self.json(200, {"preferences": self.server.store.read(),
                                           "csrf": self.server.csrf})
                allowed = {"style.css", "settings.js"}
            if path.startswith("/") and path[1:] in allowed:
                return self.file(path[1:], ASSETS[path[1:]])
            return self.send(404, "Not found")
        except (sqlite3.Error, OSError, ValueError):
            LOG.exception("Failed to read dashboard data")
            return self.send(503, "Daylight data unavailable")

    def do_POST(self):
        if not self.authorized():
            return
        if self.server.mode != "ingress" or urlsplit(self.path).path != "/api/settings":
            return self.send(404, "Not found")
        supplied = self.headers.get("X-Daylight-CSRF", "")
        if not hmac.compare_digest(supplied.encode(), self.server.csrf.encode()):
            return self.json(403, {"error": "Session expired. Reload settings and try again."})
        if self.headers.get_content_type() != "application/json":
            return self.json(415, {"error": "Expected JSON."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self.json(413, {"error": "Request too large or empty."})
            raw = self.rfile.read(length)
            value = json.loads(raw)
            return self.json(200, self.server.store.save(value))
        except (ValueError, UnicodeError) as exc:
            return self.json(400, {"error": str(exc)})
        except sqlite3.Error:
            LOG.exception("Failed to save preferences")
            return self.json(503, {"error": "Could not save. Try again."})


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    store = Store(os.environ.get("DAYLIGHT_DATA_DIR", "/data"))
    display = Server(("0.0.0.0", 8085), store, "display")
    ingress = Server(("0.0.0.0", 8099), store, "ingress")
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (display, ingress)]
    for thread in threads:
        thread.start()
    LOG.info("Daylight 0.0.2 ready: display 8085, HA ingress 8099")
    try:
        while not stop.wait(1):
            if not all(t.is_alive() for t in threads):
                raise RuntimeError("A listener stopped")
    finally:
        for server in (display, ingress):
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()

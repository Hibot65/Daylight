"""Daylight: independent read-only display and trusted HA ingress listeners."""
import hmac
import json
import logging
import math
import os
import secrets
import signal
import sqlite3
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from catalog import TEAMS, BY_KEY
from feeds import FeedCache, NEWS, geocode, explain_error

WEB = Path(__file__).resolve().parent / "web"
SUPERVISOR_IP = "172.30.32.2"
LEGACY_DEFAULTS = {"city": "New York", "timezone": "America/New_York",
                   "theme": "after-hours", "hour_format": "12"}
DEFAULT_LOCATION = {"name":"New York, United States","latitude":40.7143,"longitude":-74.006,
                    "timezone":"America/New_York"}
DEFAULTS = {**LEGACY_DEFAULTS, "location":DEFAULT_LOCATION, "units":"F",
            "layout":"adaptive", "news_regions":["US","Israel","World"], "teams":[]}
ASSETS = {"style.css": "text/css; charset=utf-8",
          "display.js": "text/javascript; charset=utf-8",
          "settings.js": "text/javascript; charset=utf-8"}
MAX_BODY = 16384
LOG = logging.getLogger("daylight")


def valid_timezone(tz):
    if not isinstance(tz,str) or not tz or len(tz)>80 or tz.startswith(("/", ".")) or ".." in tz.split("/"):
        raise ValueError("Enter a valid IANA timezone, e.g. America/New_York.")
    try:
        ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("Enter a valid IANA timezone, e.g. America/New_York.") from None
    return tz


def migrate(value):
    if not isinstance(value,dict): raise ValueError("Invalid preferences")
    out={**DEFAULTS,**{k:v for k,v in value.items() if k in DEFAULTS}}
    # A legacy custom label is not assumed to be the weather location.
    if "location" not in value and (out["city"]!=LEGACY_DEFAULTS["city"] or out["timezone"]!=LEGACY_DEFAULTS["timezone"]):
        out["location"]=None
    return out


def validate(value):
    if not isinstance(value,dict) or set(value)!=set(DEFAULTS):
        raise ValueError("Invalid preferences. Reload settings.")
    if any(not isinstance(value[k],str) for k in ("city","timezone","theme","hour_format","units","layout")):
        raise ValueError("Display settings must be text.")
    city=value["city"].strip()
    if not city or len(city)>80 or not city.isprintable():
        raise ValueError("City must be 1–80 printable characters.")
    tz=valid_timezone(value["timezone"].strip())
    for key,allowed in {"theme":{"after-hours","morning-paper"},"hour_format":{"12","24"},
                        "units":{"F","C"},"layout":{"adaptive","landscape","portrait"}}.items():
        if value[key] not in allowed: raise ValueError("Choose a supported "+key+".")
    location=value["location"]
    if location is not None:
        if not isinstance(location,dict) or set(location)!={"name","latitude","longitude","timezone"}:
            raise ValueError("Choose a weather location from search results.")
        name=location["name"]
        if not isinstance(name,str) or not name.strip() or len(name)>160 or not name.isprintable(): raise ValueError("Invalid location name.")
        for key,limit in (("latitude",90),("longitude",180)):
            n=location[key]
            if type(n) not in (int,float) or not math.isfinite(n) or abs(n)>limit: raise ValueError("Invalid coordinates.")
        valid_timezone(location["timezone"])
    for key,allowed in (("teams",BY_KEY),("news_regions",NEWS)):
        items=value[key]
        if not isinstance(items,list) or len(items)>len(allowed) or any(not isinstance(item,str) or item not in allowed for item in items):
            raise ValueError("Invalid "+key+".")
        if len(set(items))!=len(items): raise ValueError("Duplicate "+key+".")
    return {**value,"city":city,"timezone":tz}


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
            return migrate(json.loads(db.execute("SELECT value FROM preferences WHERE id=1").fetchone()[0]))

    def save(self, value):
        value = validate(value)
        with closing(self.connect()) as db, db:
            db.execute("UPDATE preferences SET value=? WHERE id=1", (json.dumps(value),))
        return value


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, store, mode, trusted_ip=SUPERVISOR_IP, feeds=None):
        self.store, self.mode, self.trusted_ip = store, mode, trusted_ip
        self.csrf = secrets.token_urlsafe(32)
        self.feeds = feeds if feeds is not None else FeedCache(store)
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "Daylight/0.1.1"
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

    def snapshot(self):
        p=self.server.store.read()
        # Public display needs presentation preferences, not selected IDs or coordinates.
        visible={k:p[k] for k in ("city","timezone","theme","hour_format","units","layout")}
        return {**visible, **self.server.feeds.snapshot(p)}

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
                    return self.json(200, self.snapshot())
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
                    return self.json(200, self.snapshot())
                if path in {"/preview/style.css", "/preview/display.js"}:
                    name = path.removeprefix("/preview/")
                    return self.file(name, ASSETS[name])
                if path in {"/", "/settings"}:
                    return self.file("settings.html", "text/html; charset=utf-8")
                if path == "/api/settings":
                    return self.json(200, {"preferences": self.server.store.read(),
                                           "csrf": self.server.csrf})
                if path == "/api/teams":
                    return self.json(200, TEAMS)
                if path == "/api/status":
                    return self.json(200, self.server.feeds.diagnostics(self.server.store.read()))
                if path == "/api/locations":
                    query=parse_qs(urlsplit(self.path).query).get("q",[""])[0].strip()
                    if len(query)<2 or len(query)>80 or not query.isprintable():
                        return self.json(400,{"error":"Enter 2–80 city-name characters."})
                    try:
                        return self.json(200,geocode(query))
                    except Exception as exc:
                        return self.json(503,{"error":"Location search: "+explain_error(exc)})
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
        path=urlsplit(self.path).path
        if self.server.mode != "ingress" or path not in ("/api/settings","/api/refresh"):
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
            if path=="/api/refresh":
                if value!={}: return self.json(400,{"error":"Expected an empty object."})
                if not self.server.feeds.refresh():
                    return self.json(429,{"error":"A sync was requested recently. Wait 15 seconds."})
                return self.json(202,{"status":"queued"})
            return self.json(200, self.server.store.save(value))
        except (ValueError, UnicodeError) as exc:
            return self.json(400, {"error": str(exc)})
        except sqlite3.Error:
            LOG.exception("Failed to save preferences")
            return self.json(503, {"error": "Could not save. Try again."})


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    store = Store(os.environ.get("DAYLIGHT_DATA_DIR", "/data"))
    feeds=FeedCache(store)
    display = Server(("0.0.0.0", 8085), store, "display", feeds=feeds)
    ingress = Server(("0.0.0.0", 8099), store, "ingress", feeds=feeds)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (display, ingress)]
    for thread in threads:
        thread.start()
    worker=threading.Thread(target=feeds.run,args=(stop,),daemon=True)
    worker.start()
    LOG.info("Daylight 0.1.1 ready: display 8085, HA ingress 8099")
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

"""Daylight: independent read-only display and trusted HA ingress listeners."""
import hmac
from datetime import date
import re
import json
import logging
import math
import os
import secrets
import signal
import sqlite3
import threading
from contextlib import closing, contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from version import VERSION
from catalog import TEAMS, BY_KEY
from logos import TeamLogoCache
from feeds import FeedCache, NEWS, LEAGUES, geocode, explain_error
from extensions import POPULAR, SYMBOL, FLIGHT, AIRPORT, CALLSIGN, route_lookup, window

WEB = Path(__file__).resolve().parent / "web"
SUPERVISOR_IP = "172.30.32.2"
LEGACY_DEFAULTS = {"city": "New York", "timezone": "America/New_York",
                   "theme": "after-hours", "hour_format": "12"}
DEFAULT_LOCATION = {"name":"New York, United States","latitude":40.7143,"longitude":-74.006,
                    "timezone":"America/New_York"}
DEFAULTS = {**LEGACY_DEFAULTS, "location":DEFAULT_LOCATION, "units":"F",
            "layout":"adaptive", "news_regions":["US","Israel","World"], "teams":[], "sports_leagues":[], "stocks":POPULAR, "flight":None, "shabbat_enabled":True,
            "candle_minutes":"auto", "havdalah_rule":"nightfall", "stock_refresh_seconds":60, "market_speed":45, "news_speed":18, "sports_speed":22, "weather_seconds":12, "flights":[], "flight_api_key":""}
ASSETS = {"style.css": "text/css; charset=utf-8",
          "display.js": "text/javascript; charset=utf-8",
          "settings.js": "text/javascript; charset=utf-8",
          "favicon.png": "image/png",
          "apple-touch-icon.png": "image/png",
          "favicon.ico": "image/x-icon"}
ICONS = {"favicon.png", "apple-touch-icon.png", "favicon.ico"}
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
    for key,allowed in (("teams",BY_KEY),("sports_leagues",LEAGUES),("news_regions",NEWS)):
        items=value[key]
        if not isinstance(items,list) or len(items)>len(allowed) or any(not isinstance(item,str) or item not in allowed for item in items):
            raise ValueError("Invalid "+key+".")
        if len(set(items))!=len(items): raise ValueError("Duplicate "+key+".")
    for key,lo,hi in (("market_speed",10,100),("news_speed",8,60),("sports_speed",8,60),("weather_seconds",5,120)):
        if type(value[key]) is not int or not lo<=value[key]<=hi:
            raise ValueError("Invalid carousel speed.")
    if type(value["stock_refresh_seconds"]) is not int or not 60<=value["stock_refresh_seconds"]<=900:
        raise ValueError("Stock refresh interval must be 60–900 seconds.")
    key=value["flight_api_key"]
    if not isinstance(key,str) or len(key)>200 or (key and not re.fullmatch(r"[A-Za-z0-9_-]+",key)):
        raise ValueError("Invalid flight API key.")
    flights=value["flights"]
    if not isinstance(flights,list) or len(flights)>12: raise ValueError("Add up to 12 flights.")
    seen=set()
    for row in flights:
        if not isinstance(row,dict) or set(row)!={"number","date","passenger"}: raise ValueError("Invalid saved flight.")
        num,day,name=row["number"],row["date"],row["passenger"]
        if not isinstance(num,str) or not FLIGHT.fullmatch(num): raise ValueError("Invalid flight number.")
        if not isinstance(day,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",day): raise ValueError("Select a departure date.")
        date.fromisoformat(day)
        if not isinstance(name,str) or not name.strip() or len(name)>60 or not name.isprintable(): raise ValueError("Enter a passenger name (up to 60 characters).")
        ident=(num,day,name.casefold())
        if ident in seen: raise ValueError("Duplicate flight.")
        seen.add(ident)
    stocks=value["stocks"]
    if not isinstance(stocks,list) or len(stocks)>20 or any(not isinstance(x,str) or not SYMBOL.fullmatch(x) for x in stocks) or len(set(stocks))!=len(stocks):
        raise ValueError("Enter up to 20 unique stock symbols.")
    if type(value["shabbat_enabled"]) is not bool or value["candle_minutes"] not in ("auto","18","20","30","40") or value["havdalah_rule"] not in ("nightfall","42","50","72"):
        raise ValueError("Invalid Shabbat settings.")
    f=value["flight"]
    if f is not None:
        required={"number","origin","destination","departure","arrival","departure_zone","arrival_zone","tracking","callsign","destination_lat","destination_lon"}
        if not isinstance(f,dict) or set(f)!=required: raise ValueError("Invalid flight.")
        for key,pattern in (("number",FLIGHT),("origin",AIRPORT),("destination",AIRPORT)):
            if not isinstance(f[key],str) or not pattern.fullmatch(f[key]): raise ValueError("Check flight number and airport codes.")
        if type(f["tracking"]) is not bool or not isinstance(f["callsign"],str) or (f["callsign"] and not CALLSIGN.fullmatch(f["callsign"])) or (f["tracking"] and not f["callsign"]):
            raise ValueError("Live tracking requires an operating callsign.")
        for key in ("departure_zone","arrival_zone"): valid_timezone(f[key])
        for key,limit in (("destination_lat",90),("destination_lon",180)):
            n=f[key]
            if n is not None and (type(n) not in (int,float) or not math.isfinite(n) or abs(n)>limit): raise ValueError("Invalid airport coordinates.")
        if (f["destination_lat"] is None)!=(f["destination_lon"] is None): raise ValueError("Incomplete airport coordinates.")
        try: dep,arr=window(f)
        except (TypeError,ValueError,OverflowError) as exc: raise ValueError("Enter valid scheduled departure and arrival times.") from exc
        if not 0<arr-dep<=48*3600: raise ValueError("Arrival must be after departure (within 48 hours).")
    return {**value,"city":city,"timezone":tz}


class Store:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "preferences.sqlite3"
        self.logos = TeamLogoCache(directory)
        self.write_lock = threading.RLock()
        # Change journal mode once, before starting HTTP listeners or feed workers.
        with self.write_lock, closing(self.connect()) as db:
            self.wal = db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal"
        if not self.wal:
            LOG.warning("SQLite WAL unavailable; serializing reads and writes")
        with self.write() as db:
            db.execute("CREATE TABLE IF NOT EXISTS preferences (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO preferences VALUES (1, ?)", (json.dumps(DEFAULTS),))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            db.execute("PRAGMA busy_timeout=15000")
        except BaseException:
            db.close()
            raise
        return db

    @contextmanager
    def reader(self):
        # WAL permits concurrent readers; rollback mode needs the shared lock.
        with (nullcontext() if self.wal else self.write_lock), closing(self.connect()) as db:
            yield db

    @contextmanager
    def write(self):
        # A single in-process writer; never hold this lock during a network request.
        with self.write_lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def read(self):
        with self.reader() as db:
            raw = db.execute("SELECT value FROM preferences WHERE id=1").fetchone()[0]
        return migrate(json.loads(raw))

    def save_watchlist(self, changes):
        if not isinstance(changes,dict) or not changes or not set(changes)<= {"stocks","flights","flight_api_key"}:
            raise ValueError("Invalid watchlist update.")
        with self.write() as db:
            previous=migrate(json.loads(db.execute("SELECT value FROM preferences WHERE id=1").fetchone()[0]))
            value=validate({**previous,**changes})
            db.execute("UPDATE preferences SET value=? WHERE id=1",(json.dumps(value),))
        return {k:value[k] for k in changes}

    def save(self, value):
        value = validate(value)
        raw = json.dumps(value)
        with self.write() as db:
            db.execute("UPDATE preferences SET value=? WHERE id=1", (raw,))
        return value


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, store, mode, trusted_ip=SUPERVISOR_IP, feeds=None):
        self.store, self.mode, self.trusted_ip = store, mode, trusted_ip
        self.csrf = secrets.token_urlsafe(32)
        self.feeds = feeds if feeds is not None else FeedCache(store)
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = f"Daylight/{VERSION}"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        # Do not log paths, headers or user preferences.
        pass

    def send(self, status, body, content_type="text/plain; charset=utf-8", cache_control="no-store"):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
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

    def team_logo(self, path):
        match = re.fullmatch(r"/api/team-logo/(NBA|NFL|MLB|NHL)/([A-Z0-9]{1,5})\.png", path)
        if not match or ":".join(match.groups()) not in BY_KEY:
            return self.send(404, "Unknown team")
        data = self.server.store.logos.get(":".join(match.groups()))
        if data is None:
            return self.send(404, "Logo unavailable")
        return self.send(200, data, "image/png", "private, max-age=86400")

    def snapshot(self):
        p=self.server.store.read()
        # Public display needs presentation preferences, not selected IDs or coordinates.
        visible={k:p[k] for k in ("city","timezone","theme","hour_format","units","layout","market_speed","news_speed","sports_speed","weather_seconds")}
        return {**visible, **self.server.feeds.snapshot(p)}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.authorized():
            return
        path = urlsplit(self.path).path
        mode = self.server.mode
        try:
            # Only fixed catalog routes, and preview stays behind authenticated ingress.
            if mode == "display" and path.startswith("/api/team-logo/"):
                return self.team_logo(path)
            if mode == "ingress" and path.startswith("/preview/api/team-logo/"):
                return self.team_logo(path.removeprefix("/preview"))
            if mode == "ingress" and path.startswith("/preview/") and path.removeprefix("/preview/") in ICONS:
                name=path.removeprefix("/preview/")
                return self.file(name, ASSETS[name])
            if mode == "display":
                if path == "/":
                    return self.file("display.html", "text/html; charset=utf-8")
                if path == "/api/display":
                    return self.json(200, self.snapshot())
                if path == "/health":
                    self.server.store.read()
                    return self.json(200, {"status": "ok", "version": VERSION})
                allowed = {"style.css", "display.js"} | ICONS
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
                                           "csrf": self.server.csrf, "version": VERSION})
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
                allowed = {"style.css", "settings.js"} | ICONS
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
        if self.server.mode != "ingress" or path not in ("/api/settings","/api/watchlist","/api/refresh","/api/flight-refresh","/api/flight-route"):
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
            if path=="/api/flight-route":
                number=value.get("number") if isinstance(value,dict) else None
                if not isinstance(number,str) or not FLIGHT.fullmatch(number): return self.json(400,{"error":"Enter a flight number, e.g. LY001."})
                try: return self.json(200,route_lookup(number))
                except Exception as exc: return self.json(503,{"error":"Route lookup: "+explain_error(exc)})
            if path in ("/api/refresh","/api/flight-refresh"):
                if value!={}: return self.json(400,{"error":"Expected an empty object."})
                if not (self.server.feeds.refresh_flights() if path=="/api/flight-refresh" else self.server.feeds.refresh()):
                    return self.json(429,{"error":"A sync was requested recently. Wait 15 seconds."})
                return self.json(202,{"status":"queued"})
            if path=="/api/watchlist": return self.json(200,self.server.store.save_watchlist(value))
            return self.json(200, self.server.store.save(value))
        except (ValueError, UnicodeError) as exc:
            return self.json(400, {"error": str(exc)})
        except sqlite3.Error:
            LOG.exception("Failed to save preferences")
            return self.json(503, {"error": "Could not save. Try again."})


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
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
    LOG.info("Daylight %s ready: display 8085, HA ingress 8099", VERSION)
    try:
        while not stop.wait(1):
            if not all(t.is_alive() for t in [*threads, worker]):
                raise RuntimeError("A listener or feed worker stopped")
    finally:
        for server in (display, ingress):
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()

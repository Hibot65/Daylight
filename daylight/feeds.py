"""Provider requests and parsers. No browser third-party calls or fabricated data."""
import json
import gzip
import io
import socket
import ssl
import logging
import re
import time
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from xml.etree import ElementTree as ET
from version import VERSION
from catalog import team_key
from market import market_state
from extensions import shabbat_friday, shabbat, stock, flight_active, flight_key, track, window, status_key, flight_day, live_flight, free_flight, flight_preview, FLIGHT_INTERVAL, ARRIVAL_HOLD

LOG = logging.getLogger("daylight.feeds")
LEAGUES = {"NBA":"basketball/nba","NFL":"football/nfl","MLB":"baseball/mlb","NHL":"hockey/nhl"}
NEWS = {
 "US":("BBC News","https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml"),
 "Israel":("The Times of Israel","https://www.timesofisrael.com/israel-and-the-region/feed/"),
 "World":("BBC News","https://feeds.bbci.co.uk/news/world/rss.xml"),
 "Business":("BBC News","https://feeds.bbci.co.uk/news/business/rss.xml"),
 "Technology":("BBC News","https://feeds.bbci.co.uk/news/technology/rss.xml"),
}
INTERVALS = {"weather":600,"news":900,"sports":60}
NEWS_LIMIT = 25
NEWS_MAX_AGE = 48 * 3600
MAX_BYTES = 8 * 1024 * 1024

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def request(url, params=None, is_json=True, extra_headers=None):
    if params: url += "?" + urlencode(params)
    req = Request(url, headers={"User-Agent":f"Daylight/{VERSION} (personal home dashboard)",
                               "Accept":"application/json" if is_json else "application/rss+xml, application/xml, text/xml", "Accept-Encoding":"gzip", **(extra_headers or {})})
    # A credential must never follow an HTTP redirect to a different host.
    open_request=build_opener(NoRedirect()).open if extra_headers else urlopen
    with open_request(req, timeout=15) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("Insecure provider redirect")
        data = response.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES: raise ValueError("Provider response too large")
        if response.headers.get("Content-Encoding","").lower()=="gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as uncompressed:
                data=uncompressed.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES: raise ValueError("Provider response too large")
    return json.loads(data) if is_json else data

def geocode(query):
    data = request("https://geocoding-api.open-meteo.com/v1/search",{"name":query,"count":8,"language":"en","format":"json"})
    result = []
    for item in data.get("results",[]):
        if not all(k in item for k in ("latitude","longitude","timezone","name")): continue
        label = ", ".join(dict.fromkeys(str(item[k]) for k in ("name","admin1","country") if item.get(k)))
        result.append({"name":label[:160],"latitude":item["latitude"],"longitude":item["longitude"],"timezone":item["timezone"]})
    return result

def weather(location, units):
    data = request("https://api.open-meteo.com/v1/forecast", {
      "latitude":location["latitude"],"longitude":location["longitude"],
      "timezone":"auto","forecast_days":5,
      "temperature_unit":"fahrenheit" if units=="F" else "celsius",
      "wind_speed_unit":"mph" if units=="F" else "kmh",
      "current":"temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,is_day",
      "daily":"weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset"})
    current,daily = data["current"],data["daily"]
    keys = ["time","weather_code","temperature_2m_max","temperature_2m_min","sunrise","sunset"]
    dates=daily.get("time",[])
    if not isinstance(dates,list) or not dates or current.get("temperature_2m") is None:
        raise ValueError("Incomplete forecast")
    # Preserve the valid portion of a provider response when optional values are missing.
    days=[{key:daily[key][i] if isinstance(daily.get(key),list) and len(daily[key])>i else None
           for key in keys} for i in range(min(len(dates),5))]
    return {"location":location["name"],"units":units,"current":{k:current.get(k) for k in ("temperature_2m","relative_humidity_2m","weather_code","wind_speed_10m","is_day")},"days":days}

class Plain(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.parts=[]; self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"): self.skip+=1
        if tag in ("p","br","div"): self.parts.append(" ")
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.skip: self.skip-=1
        if tag in ("p","div"): self.parts.append(" ")
    def handle_data(self,data):
        if not self.skip: self.parts.append(data)

def plain(value):
    parser=Plain(); parser.feed(str(value or "")); return " ".join("".join(parser.parts).split())

def short(value, length=230):
    value=plain(value)
    parts=re.split(r"(?<=[.!?])\s+(?=[A-Z])",value)
    value=" ".join(parts[:2])
    if len(value)>length: value=value[:length-1].rsplit(" ",1)[0]+"…"
    return value

def stamp(value):
    try:
        dt=datetime.fromisoformat(value.replace("Z","+00:00"))
        return dt.replace(tzinfo=timezone.utc).timestamp() if dt.tzinfo is None else dt.timestamp()
    except (AttributeError,ValueError,TypeError):
        try: return parsedate_to_datetime(value).timestamp()
        except (ValueError,TypeError,OverflowError): return 0

def parse_news(xml, region, source, now=None):
    now=time.time() if now is None else now
    # Avoid entity expansion / externally sourced entities; RSS needs neither.
    if re.search(br"<!\s*(DOCTYPE|ENTITY)",xml,re.I): raise ValueError("Unsafe XML")
    root=ET.fromstring(xml); items=[]
    for item in root.findall(".//item")[:100]:
        title=plain(item.findtext("title"))
        description=short(item.findtext("description"))
        date=stamp(item.findtext("pubDate"))
        if not title or not description or (not date or now-date>NEWS_MAX_AGE or date>now+300): continue
        if re.search(r"^(opinion|editorial|analysis|podcast|watch|listen)\s*[:|–—]",title,re.I): continue
        if title.casefold()==description.casefold(): continue
        items.append({"title":title[:220],"summary":description,"source":source,"region":region,"published":date})
    return sorted(items,key=lambda item:item["published"],reverse=True)[:NEWS_LIMIT]

def news(region):
    source,url=NEWS[region]
    return parse_news(request(url,is_json=False),region,source)

class SportsDayCache:
    """Avoid repeatedly fetching the same historical and future scoreboards."""
    def __init__(self):
        self.lock=threading.Lock()
        self.entries={}
        self.generation=0

    def clear(self):
        with self.lock:
            self.entries.clear()
            self.generation+=1

    def get(self,league,date,today):
        key=(league,date)
        age=(date-today).days
        ttl=45 if age in (-1,0) else 1800 if age>0 else 21600
        with self.lock:
            cached=self.entries.get(key)
            generation=self.generation
            if cached and time.monotonic()-cached[0]<ttl:
                return cached[1]
        games=fetch_score_day(league,date)
        with self.lock:
            if generation==self.generation:
                self.entries[key]=(time.monotonic(),games)
                # Keep a bounded rolling cache and never persist team choices externally.
                for old in list(self.entries):
                    if abs((old[1]-today).days)>9:
                        self.entries.pop(old,None)
        return games


def fetch_score_day(league,date):
    # ESPN Site API no longer accepts YYYYMMDD-YYYYMMDD. A single date is
    # supported, including for NFL/MLB. Professional leagues have fewer
    # than 25 daily games, so no limit or other nonessential parameter.
    raw=request("https://site.api.espn.com/apis/site/v2/sports/"+LEAGUES[league]+"/scoreboard",
                {"dates":date.strftime("%Y%m%d")})
    return parse_scores(raw,league)


class SportsResult(list):
    def __init__(self,values,error=None):
        super().__init__(values)
        self.error=error


def sports(league, now=None, live_only=False, cache=None):
    now=datetime.now(timezone.utc) if now is None else now
    eastern=now.astimezone(ZoneInfo("America/New_York"))
    today=eastern.date()
    # Yesterday is checked during early morning for games that started
    # before midnight ET and haven't finished. Other upcoming dates are
    # covered by the schedule refresh, rather than polling them each minute.
    if live_only:
        dates=[today]
        if eastern.hour<6: dates.append(today-timedelta(days=1))
    else:
        # Query nearest dates first. A day's ESPN response may include a
        # whole football week; event ID deduplication below handles that.
        dates=sorted((today+timedelta(days=i) for i in range(-8,8)),
                     key=lambda day:(abs((day-today).days),day))
    results={}
    failures=[]
    successful=0
    for date in dates:
        try:
            games=cache.get(league,date,today) if cache is not None else fetch_score_day(league,date)
            successful+=1
            for game in games:
                results[game["id"] or (game["start"],tuple(t["key"] for t in game["teams"]))]=game
        except Exception as exc:
            failures.append(exc)
            # Avoid hammering an offline or rate-limited provider.
            if isinstance(exc,HTTPError) and exc.code==429: break
            if len(failures)>=3 and not successful: break
    if failures and not successful:
        raise failures[0]
    error=None
    if failures:
        error=f"Some dates unavailable ({successful}/{len(dates)} received): "+explain_error(failures[0])
    return SportsResult(results.values(),error)

def explain_error(exc):
    # No raw URLs, query strings, provider body, IPs, or coordinates in diagnostics.
    if isinstance(exc,sqlite3.OperationalError):
        return "Local database busy or unavailable"
    if isinstance(exc,sqlite3.Error):
        return "Local database error"
    if isinstance(exc,RuntimeError) and str(exc)=="Flight request budget exhausted": return "Monthly flight request cap reached"
    if isinstance(exc,HTTPError): return f"Provider returned HTTP {exc.code}"
    reason=exc.reason if isinstance(exc,URLError) else exc
    if isinstance(reason,socket.gaierror): return "DNS lookup failed"
    if isinstance(reason,ssl.SSLError): return "TLS certificate or connection error"
    if isinstance(reason,(TimeoutError,socket.timeout)): return "Connection timed out"
    if isinstance(reason,ConnectionError): return "Connection refused or interrupted"
    if isinstance(exc,(json.JSONDecodeError,ET.ParseError)): return "Provider returned an unreadable response"
    if isinstance(exc,(ValueError,KeyError,TypeError)): return "Provider response missing expected data"
    if isinstance(exc,URLError): return "Could not reach provider"
    return "Provider request failed ("+type(exc).__name__+")"

def parse_scores(raw, league):
    if not isinstance(raw.get("events"),list): raise ValueError("Missing events")
    result=[]
    for event in raw["events"]:
        competitions=event.get("competitions",[])
        if not competitions: continue
        c=competitions[0]; status=c.get("status",event.get("status",{})); kind=status.get("type",{})
        date=stamp(c.get("date",event.get("date","")))
        if not date: continue
        state=kind.get("state","")
        name=kind.get("name","")
        if "POSTPONED" in name or "CANCELED" in name or "CANCELLED" in name or "SUSPENDED" in name: continue
        if state not in ("pre","in","post"): continue
        sides=[]
        for competitor in c.get("competitors",[]):
            team=competitor.get("team",{})
            if not team.get("displayName"): continue
            score=competitor.get("score")
            try: score=int(score)
            except (ValueError,TypeError): score=None
            sides.append({"key":team_key(league,team),"name":team.get("shortDisplayName",team["displayName"]),"score":score,
                          "home":competitor.get("homeAway")=="home","winner":competitor.get("winner") is True})
        if len(sides)!=2: continue
        sides.sort(key=lambda t:t["home"])
        result.append({"id":str(event.get("id","")),"league":league,"start":date,"state":state,
                       "final":kind.get("completed") is True,
                       "detail":plain(kind.get("shortDetail") or kind.get("detail") or "")[:80],
                       "teams":sides})
    return result

def summarize_game(game):
    a,b=game["teams"]; sa,sb=a["score"],b["score"]
    if sa is None or sb is None: return "Final score unavailable."
    if sa==sb: return f"{a['name']} and {b['name']} tied {sa}–{sb}."
    win,lose=(a,b) if sa>sb else (b,a)
    margin=abs(sa-sb)
    unit={"NHL":"goal","MLB":"run","NBA":"point","NFL":"point"}[game["league"]]
    return f"{win['name']} beat {lose['name']} by {margin} {unit}{'s' if margin!=1 else ''}."

class FeedCache:
    """Persistent last-good data and isolated background fetches. No network in display requests."""
    def __init__(self,store):
        self.store=store; self.errors={}; self.next_due={}; self.pending={}; self.lock=threading.Lock(); self.refresh_event=threading.Event(); self.last_manual_refresh=None; self.flight_refresh_event=threading.Event(); self.last_flight_refresh=None; self.sports_days=SportsDayCache()
        self.pending_intervals={}; self.last_cleanup=None
        with store.write() as db:
            db.execute("CREATE TABLE IF NOT EXISTS feed_cache (key TEXT PRIMARY KEY, updated REAL NOT NULL, value TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS flight_quota (at REAL NOT NULL)")
    def get(self,key,interval):
        with self.store.reader() as db:
            row=db.execute("SELECT updated,value FROM feed_cache WHERE key=?",(key,)).fetchone()
        with self.lock: failed=self.errors.get(key)
        if not row: return {"status":"unavailable" if failed else "loading","updated":None,"data":None,"error":failed}
        age=time.time()-row[0]
        return {"status":"stale" if failed or age>interval*2 else "fresh","updated":row[0],"data":json.loads(row[1]),"error":failed}
    def put(self,key,value):
        raw=json.dumps(value)
        with self.store.write_lock:
            now=time.time()
            cleanup=self.last_cleanup is None or time.monotonic()-self.last_cleanup>=3600
            with self.store.write() as db:
                db.execute("INSERT INTO feed_cache VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET updated=excluded.updated,value=excluded.value",
                           (key,now,raw))
                if cleanup:
                    db.execute("DELETE FROM feed_cache WHERE updated < ?",(now-30*86400,))
                    db.execute("DELETE FROM feed_cache WHERE key LIKE 'flight-status:%' AND updated < ?",(now-7*86400,))
            if cleanup: self.last_cleanup=time.monotonic()
        with self.lock: self.errors.pop(key,None)
    @staticmethod
    def weather_key(p):
        l=p.get("location")
        return None if not l else "weather:"+json.dumps([l["latitude"],l["longitude"],l["timezone"],l["name"],p["units"]],separators=(",",":"))
    @staticmethod
    def shabbat_job(p, now):
        l=p.get("location")
        if not l or not p.get("shabbat_enabled"): return None
        friday=shabbat_friday(l,now)
        args=(l,p["candle_minutes"],p["havdalah_rule"],friday)
        key="shabbat:"+json.dumps([l,p["candle_minutes"],p["havdalah_rule"],str(friday)],sort_keys=True)
        return key,21600,shabbat,args
    def flight_request(self,number,day,key):
        # Count attempts, including errors, in a persistent rolling 31-day quota.
        # 180 Tier-2 requests = 360 units, below the 400-unit free cap.
        with self.store.write() as db:
            db.execute("DELETE FROM flight_quota WHERE at < ?",(time.time()-31*86400,))
            if db.execute("SELECT count(*) FROM flight_quota").fetchone()[0]>=180:
                raise RuntimeError("Flight request budget exhausted")
            db.execute("INSERT INTO flight_quota VALUES (?)",(time.time(),))
        return live_flight(number,day,key)
    def new_flight_jobs(self,p,now,force=False):
        key=p.get("flight_api_key",""); seen=set()
        for f in p.get("flights",[]):
            cache_key=status_key(f,bool(key))
            if cache_key in seen: continue
            seen.add(cache_key)
            entry=self.get(cache_key,FLIGHT_INTERVAL); d=entry["data"] or {}
            days=flight_day(f,p["timezone"],now,d)
            if days>2 or (not key and days>0) or d.get("status")=="Arrived": continue
            if (days>0 and d.get("status")=="Canceled") or (days<0 and not key): continue
            # Prefetch schedule up to seven days before departure, then poll on flight day.
            if days < -7: continue
            interval=86400 if days<0 else FLIGHT_INTERVAL
            if not force and entry["updated"] and now-entry["updated"]<interval: continue
            yield cache_key,interval,self.flight_request if key else free_flight, (f["number"],f["date"],key) if key else (f["number"],)
    def jobs(self,p,force_flights=False):
        key=self.weather_key(p)
        if key: yield key,600,weather,(p["location"],p["units"])
        for region in p["news_regions"]: yield "news:"+region,INTERVALS["news"],news,(region,)
        now=time.time()
        yield from self.new_flight_jobs(p,now,force_flights)
        # Upcoming dates outside confirmed provider coverage get a route-only
        # preview once, without spending the monthly flight-status quota.
        seen=set()
        for f in p.get("flights",[]):
            days=flight_day(f,p["timezone"],now)
            k="flight-preview:"+f["number"]
            if days<0 and (days < -7 or not p.get("flight_api_key")) and k not in seen:
                seen.add(k)
                if self.get(k,7*86400)["data"] is None: yield k,21600,flight_preview,(f["number"],)
        # League-wide scoreboards, never a request containing favorite team IDs.
        leagues=sorted(set(p.get("sports_leagues",[])) | {key.split(":")[0] for key in p["teams"]})
        for league in leagues:
            yield "sports-live:"+league,60,sports,(league,None,True,self.sports_days)
        for league in leagues:
            yield "sports:"+league,600,sports,(league,None,False,self.sports_days)
        job=self.shabbat_job(p,time.time())
        if job: yield job
        open_market=market_state(now)=="open"
        for symbol in p.get("stocks",[]):
            k="stock:"+symbol
            if open_market: yield k,p.get("stock_refresh_seconds",60),stock,(symbol,)
            # Never leave a newly added symbol blank until the market opens.
            # An existing quote is not polled outside normal market hours.
            elif self.get(k,float("inf"))["data"] is None: yield k,21600,stock,(symbol,)
        f=p.get("flight"); now=time.time()
        if flight_active(f,now) and f["tracking"] and window(f)[0]-3600<=now:
            key=flight_key(f)
            prior=self.get(key,300)["data"] or {}
            if prior.get("status")!="ground_near_destination": yield key,300,track,(f,)
    def work(self,key,fn,args):
        try:
            result=fn(*args)
            if isinstance(result,SportsResult) and result.error:
                # Keep older known games while updating successful days.
                previous=self.get(key,600)["data"] or []
                merged={}
                for game in [*previous,*result]:
                    merged[game["id"] or (game["start"],tuple(t["key"] for t in game["teams"]))]=game
                self.put(key,list(merged.values()))
                reason=str(result.error)
                with self.lock: self.errors[key]=reason
                LOG.warning("Provider %s partial: %s",key.split(":")[0],reason)
                return reason
            self.put(key,result)
            return None
        except Exception as exc:
            reason=explain_error(exc)
            with self.lock: self.errors[key]=reason
            source="Local storage" if isinstance(exc,sqlite3.Error) else "Provider"
            LOG.warning("%s %s unavailable: %s; keeping last good data",source,key.split(":")[0],reason)
            return reason

    @staticmethod
    def limited(error):
        return isinstance(error,str) and ("HTTP 429" in error or "request cap" in error)

    @classmethod
    def retry_delay(cls,key,interval,error):
        if not error: return interval
        if key.startswith(("flight-status:","flight-preview:")) or (key.startswith("stock:") and interval>=21600) or cls.limited(error):
            return max(interval,300) if cls.limited(error) else interval
        return min(interval,60)

    def schedule_once(self,pool,schedule_pool):
        # Only the scheduler mutates deadlines. Workers report errors/results;
        # rate limits start when the request finishes, not when queued.
        with self.lock:
            for key,future in list(self.pending.items()):
                if not future.done(): continue
                try:
                    error=future.result()
                except Exception as exc:
                    # An unexpected worker failure must never strand the scheduler.
                    error=explain_error(exc)
                    self.errors[key]=error
                    LOG.warning("Feed worker %s failed: %s",key.split(":")[0],error)
                interval=self.pending_intervals.pop(key)
                self.pending.pop(key)
                self.next_due[key]=time.monotonic()+self.retry_delay(key,interval,error)
            full=self.refresh_event.is_set()
            force_flights=full or self.flight_refresh_event.is_set()
            self.refresh_event.clear()
            self.flight_refresh_event.clear()
            if force_flights:
                for key in list(self.next_due):
                    if (full or key.startswith(("flight-status:","flight-preview:","flight:"))) and not self.limited(self.errors.get(key)):
                        self.next_due.pop(key,None)
        if full: self.sports_days.clear()
        active=set()
        for key,interval,fn,args in self.jobs(self.store.read(),force_flights):
            active.add(key)
            with self.lock:
                if key in self.pending: continue
                now=time.monotonic()
                due=self.next_due.get(key,0)
                if (not self.errors.get(key) or (key.startswith("stock:") and not self.limited(self.errors.get(key)))) and due>now+interval:
                    due=self.next_due[key]=now+interval
                if now<due: continue
                executor=schedule_pool if key.startswith("sports:") else pool
                self.pending_intervals[key]=interval
                self.pending[key]=executor.submit(self.work,key,fn,args)
        with self.lock:
            for key,due in list(self.next_due.items()):
                if key not in active and key not in self.pending and due<=time.monotonic():
                    self.next_due.pop(key,None)

    def run(self,stop):
        # Slow multi-day schedule calls cannot occupy all live-feed workers.
        with ThreadPoolExecutor(max_workers=5) as pool, ThreadPoolExecutor(max_workers=2) as schedules:
            while not stop.is_set():
                try:
                    self.schedule_once(pool,schedules)
                except Exception:
                    LOG.exception("Feed scheduler will retry")
                stop.wait(3)
    def stock_entry(self,symbol,p,now):
        interval=p.get("stock_refresh_seconds",60)
        entry=self.get("stock:"+symbol,interval if market_state(now)=="open" else float("inf"))
        if market_state(now)=="closed" and entry["data"] is not None and not entry["error"]: entry["status"]="closed"
        return entry

    def diagnostics(self,p):
        with self.lock:
            pending_jobs=dict(self.pending)
        results=[]
        if not self.weather_key(p): results.append({"name":"Weather","status":"configure","error":None,"updated":None})
        if not p["teams"] and not p.get("sports_leagues"): results.append({"name":"Sports","status":"configure","error":None,"updated":None})
        for f in p.get("flights",[]):
            k=status_key(f,bool(p.get("flight_api_key"))); entry=self.get(k,FLIGHT_INTERVAL)
            preview=self.get("flight-preview:"+f["number"],7*86400)
            preview_data=preview["data"] if not entry["data"] else None
            results.append({"name":"Flight "+f["number"]+" · "+f["date"],"kind":"flight","number":f["number"],"date":f["date"],"data":entry["data"] or preview_data,**{x:entry.get(x) for x in ("status","error","updated")},"syncing":self.flight_refresh_event.is_set() or bool(pending_jobs.get(k) and not pending_jobs[k].done()) or bool(pending_jobs.get("flight-preview:"+f["number"]) and not pending_jobs["flight-preview:"+f["number"]].done())})
        for key,interval,_,_ in self.jobs(p):
            if key.startswith(("flight-status:","flight-preview:","stock:")): continue
            prefix=key.split(":")[0]
            label={"weather":"Weather","shabbat":"Shabbat · Hebcal","stock":"Market · "+key.split(":")[-1],"flight":"Flight · ADS-B","news":"News · "+key.split(":")[-1],"sports":"Schedule · "+key.split(":")[-1],"sports-live":"Live scores · "+key.split(":")[-1]}[prefix]
            entry=self.get(key,interval)
            pending=pending_jobs.get(key)
            results.append({"name":label,**{k:entry.get(k) for k in ("status","error","updated")},
                            "syncing":self.refresh_event.is_set() or bool(pending and not pending.done())})
        for symbol in p.get("stocks",[]):
            entry=self.stock_entry(symbol,p,time.time())
            pending=pending_jobs.get("stock:"+symbol)
            results.append({"name":"Market · "+symbol,"kind":"stock","symbol":symbol,"data":entry["data"],**{k:entry.get(k) for k in ("status","error","updated")},
                            "syncing":bool(pending and not pending.done())})
        return results

    def refresh_flights(self):
        with self.lock:
            now=time.monotonic()
            if self.last_flight_refresh is not None and now-self.last_flight_refresh<15: return False
            self.last_flight_refresh=now
            self.flight_refresh_event.set()
            return True

    def refresh(self):
        with self.lock:
            now=time.monotonic()
            if self.last_manual_refresh is not None and now-self.last_manual_refresh<15:
                return False
            self.last_manual_refresh=now
            self.refresh_event.set()
            return True

    def snapshot(self,p,now=None):
        now=time.time() if now is None else now
        key=self.weather_key(p)
        w=self.get(key,600) if key else {"status":"configure","data":None,"updated":None}
        stories=[]; seen=set()
        sections=[]
        for region in p["news_regions"]:
            entry=self.get("news:"+region,INTERVALS["news"])
            sections.append({"region":region,"status":entry["status"],"updated":entry["updated"]})
            unique=[]
            for item in entry["data"] or []:
                if not item["published"] or now-item["published"]>NEWS_MAX_AGE or item["published"]>now+300: continue
                fingerprint=re.sub(r"[^a-z0-9]","",item["title"].casefold())
                if fingerprint in seen: continue
                seen.add(fingerprint); unique.append(item)
            stories.append(sorted(unique,key=lambda item:item["published"],reverse=True)[:NEWS_LIMIT])
        # Round robin across regions, keeping each publisher's order.
        headlines=[group[i] for i in range(NEWS_LIMIT) for group in stories if len(group)>i]
        games=[]; leagues=[]
        chosen=set(p["teams"]); whole_leagues=set(p.get("sports_leagues",[]))
        for league in sorted(whole_leagues | {key.split(":")[0] for key in chosen}):
            entry=self.get("sports:"+league,600)
            latest=self.get("sports-live:"+league,60)
            available=[x for x in (entry,latest) if x["data"] is not None]
            st="fresh" if latest["status"]=="fresh" else "stale" if available else "unavailable" if any(x["status"]=="unavailable" for x in (entry,latest)) else "loading"
            leagues.append({"league":league,"status":st,"updated":latest["updated"] or entry["updated"],
                            "schedule_status":entry["status"],"live_status":latest["status"],"error":latest.get("error") or entry.get("error")})
            merged={}
            ordered=sorted((entry,latest),key=lambda row:row["updated"] or 0)
            for batch in (row["data"] or [] for row in ordered):
                for g in batch:
                    merged[g["id"] or (g["start"],tuple(t["key"] for t in g["teams"]))]=g
            for game in merged.values():
                if league not in whole_leagues and not any(team["key"] in chosen for team in game["teams"]): continue
                games.append(game)
        live=sorted([g for g in games if g["state"]=="in" and now-86400<g["start"]<=now+300],key=lambda g:g["start"])
        upcoming=sorted([g for g in games if g["state"]=="pre" and now<=g["start"]<=now+7*86400],key=lambda g:g["start"])
        recent=sorted([{**g,"recap":summarize_game(g)} for g in games if g["final"] and g["state"]=="post" and now-7*86400<=g["start"]<=now],key=lambda g:g["start"],reverse=True)
        job=self.shabbat_job(p,now)
        zmanim=self.get(job[0],job[1]) if job else None
        stocks=[{"symbol":sym,**self.stock_entry(sym,p,now)} for sym in p.get("stocks",[])]
        f=p.get("flight"); flight=None
        if flight_active(f,now) and datetime.fromtimestamp(now,ZoneInfo(f["departure_zone"])).date().isoformat()>=f["departure"][:10]:
            dep,arr=window(f)
            entry=self.get(flight_key(f),300) if f["tracking"] else None
            if not entry or (entry["data"] or {}).get("status")!="ground_near_destination":
                flight={k:f[k] for k in ("number","origin","destination","departure","arrival","departure_zone","arrival_zone")}
                flight.update({"scheduled_departure":dep,"scheduled_arrival":arr,"tracking":entry})
        flights=[]
        for f in p.get("flights",[]):
            entry=self.get(status_key(f,bool(p.get("flight_api_key"))),FLIGHT_INTERVAL)
            d=entry["data"] or {}
            days=flight_day(f,p["timezone"],now,d)
            if d.get("status")=="Arrived":
                # The cached confirmation time persists across restarts. No further
                # provider requests are needed, and a cross-midnight arrival stays visible.
                if entry["updated"] is None or now-entry["updated"]>=ARRIVAL_HOLD: continue
                entry={**entry,"status":"fresh","error":None}
            elif days<0 or days>2 or (not p.get("flight_api_key") and days>0) or (days>0 and d.get("status")=="Canceled"): continue
            flights.append({**f,"entry":entry})
        return {"flights":flights,"shabbat":zmanim,"stocks":stocks,"market_state":market_state(now),"flight":flight,"weather":w,"news":{"items":headlines,"sections":sections},
                "sports":{"live":live,"upcoming":upcoming,"recent":recent,"leagues":leagues}}

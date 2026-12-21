"""Provider requests and parsers. No browser third-party calls or fabricated data."""
import json
import logging
import re
import time
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from catalog import team_key

LOG = logging.getLogger("daylight.feeds")
LEAGUES = {"NBA":"basketball/nba","NFL":"football/nfl","MLB":"baseball/mlb","NHL":"hockey/nhl"}
NEWS = {
 "US":("BBC News","https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml"),
 "Israel":("The Times of Israel","https://www.timesofisrael.com/israel-and-the-region/feed/"),
 "World":("BBC News","https://feeds.bbci.co.uk/news/world/rss.xml"),
 "Business":("BBC News","https://feeds.bbci.co.uk/news/business/rss.xml"),
 "Technology":("BBC News","https://feeds.bbci.co.uk/news/technology/rss.xml"),
}
INTERVALS = {"weather":600,"news":600,"sports":60}
MAX_BYTES = 8 * 1024 * 1024

def request(url, params=None, is_json=True):
    if params: url += "?" + urlencode(params)
    req = Request(url, headers={"User-Agent":"Daylight/0.1.0 (personal home dashboard)",
                               "Accept":"application/json" if is_json else "application/rss+xml, application/xml, text/xml"})
    with urlopen(req, timeout=10) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("Insecure provider redirect")
        data = response.read(MAX_BYTES+1)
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
      "timezone":location["timezone"],"forecast_days":5,
      "temperature_unit":"fahrenheit" if units=="F" else "celsius",
      "wind_speed_unit":"mph" if units=="F" else "kmh",
      "current":"temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,is_day",
      "daily":"weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset"})
    current,daily = data["current"],data["daily"]
    keys = ["time","weather_code","temperature_2m_max","temperature_2m_min","sunrise","sunset"]
    days = [dict(zip(keys,values)) for values in zip(*(daily[k] for k in keys))]
    if len(days)<5 or current.get("temperature_2m") is None:
        raise ValueError("Incomplete forecast")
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
    for item in root.findall(".//item")[:30]:
        title=plain(item.findtext("title"))
        description=short(item.findtext("description"))
        date=stamp(item.findtext("pubDate"))
        if not title or not description or (date and now-date>3*86400): continue
        if re.search(r"^(opinion|editorial|analysis|podcast|watch|listen)\s*[:|–—]",title,re.I): continue
        if title.casefold()==description.casefold(): continue
        items.append({"title":title[:220],"summary":description,"source":source,"region":region,"published":date})
    return items[:8]

def news(region):
    source,url=NEWS[region]
    return parse_news(request(url,is_json=False),region,source)

def sports(league, now=None):
    now=datetime.now(timezone.utc) if now is None else now
    start=(now-timedelta(days=8)).strftime("%Y%m%d")
    end=(now+timedelta(days=7)).strftime("%Y%m%d")
    raw=request("https://site.api.espn.com/apis/site/v2/sports/"+LEAGUES[league]+"/scoreboard",
                {"dates":start+"-"+end,"limit":500})
    return parse_scores(raw,league)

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
        self.store=store; self.errors=set(); self.next_due={}; self.pending={}; self.lock=threading.Lock()
        with closing(store.connect()) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS feed_cache (key TEXT PRIMARY KEY, updated REAL NOT NULL, value TEXT NOT NULL)")
    def get(self,key,interval):
        with closing(self.store.connect()) as db:
            row=db.execute("SELECT updated,value FROM feed_cache WHERE key=?",(key,)).fetchone()
        with self.lock: failed=key in self.errors
        if not row: return {"status":"unavailable" if failed else "loading","updated":None,"data":None}
        age=time.time()-row[0]
        return {"status":"stale" if failed or age>interval*2 else "fresh","updated":row[0],"data":json.loads(row[1])}
    def put(self,key,value):
        with closing(self.store.connect()) as db,db:
            db.execute("INSERT INTO feed_cache VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET updated=excluded.updated,value=excluded.value",
                       (key,time.time(),json.dumps(value)))
            db.execute("DELETE FROM feed_cache WHERE updated < ?",(time.time()-30*86400,))
        with self.lock: self.errors.discard(key)
    @staticmethod
    def weather_key(p):
        l=p.get("location")
        return None if not l else "weather:"+json.dumps([l["latitude"],l["longitude"],l["timezone"],l["name"],p["units"]],separators=(",",":"))
    def jobs(self,p):
        key=self.weather_key(p)
        if key: yield key,600,weather,(p["location"],p["units"])
        for region in p["news_regions"]: yield "news:"+region,600,news,(region,)
        # League-wide scoreboards, never a request containing favorite team IDs.
        for league in sorted({key.split(":")[0] for key in p["teams"]}):
            yield "sports:"+league,60,sports,(league,)
    def work(self,key,fn,args):
        try: self.put(key,fn(*args))
        except Exception as exc:
            with self.lock: self.errors.add(key)
            LOG.warning("Provider %s unavailable (%s); keeping last good data",key.split(":")[0],type(exc).__name__)
    def run(self,stop):
        with ThreadPoolExecutor(max_workers=5) as pool:
            while not stop.is_set():
                try:
                    active=set()
                    for key,interval,fn,args in self.jobs(self.store.read()):
                        active.add(key)
                        if key in self.pending and not self.pending[key].done(): continue
                        if time.monotonic()<self.next_due.get(key,0): continue
                        self.next_due[key]=time.monotonic()+interval
                        self.pending[key]=pool.submit(self.work,key,fn,args)
                    for key in list(self.pending):
                        if key not in active and self.pending[key].done():
                            self.pending.pop(key,None); self.next_due.pop(key,None)
                except Exception: LOG.exception("Feed scheduler will retry")
                stop.wait(3)
    def snapshot(self,p,now=None):
        now=time.time() if now is None else now
        key=self.weather_key(p)
        w=self.get(key,600) if key else {"status":"configure","data":None,"updated":None}
        stories=[]; seen=set()
        sections=[]
        for region in p["news_regions"]:
            entry=self.get("news:"+region,600)
            sections.append({"region":region,"status":entry["status"],"updated":entry["updated"]})
            unique=[]
            for item in entry["data"] or []:
                if item["published"] and now-item["published"]>3*86400: continue
                fingerprint=re.sub(r"[^a-z0-9]","",item["title"].casefold())
                if fingerprint in seen: continue
                seen.add(fingerprint); unique.append(item)
            stories.append(unique[:3])
        # Round robin across regions, keeping each publisher's order.
        headlines=[group[i] for i in range(3) for group in stories if len(group)>i]
        games=[]; leagues=[]
        chosen=set(p["teams"])
        for league in sorted({key.split(":")[0] for key in chosen}):
            entry=self.get("sports:"+league,60)
            leagues.append({"league":league,"status":entry["status"],"updated":entry["updated"]})
            for game in entry["data"] or []:
                if not any(team["key"] in chosen for team in game["teams"]): continue
                games.append(game)
        live=sorted([g for g in games if g["state"]=="in" and now-86400<g["start"]<=now+300],key=lambda g:g["start"])
        upcoming=sorted([g for g in games if g["state"]=="pre" and now<=g["start"]<=now+7*86400],key=lambda g:g["start"])
        recent=sorted([{**g,"recap":summarize_game(g)} for g in games if g["final"] and g["state"]=="post" and now-7*86400<=g["start"]<=now],key=lambda g:g["start"],reverse=True)
        return {"weather":w,"news":{"items":headlines,"sections":sections},
                "sports":{"live":live,"upcoming":upcoming,"recent":recent,"leagues":leagues}}

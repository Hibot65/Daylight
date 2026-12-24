import sys
import tempfile
import time
import threading
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daylight"))
from app import DEFAULTS, Store
from catalog import BY_KEY, team_key
from feeds import FeedCache, parse_news, parse_scores, summarize_game, weather, geocode, sports, explain_error, request, SportsDayCache
from urllib.error import URLError, HTTPError
import socket, gzip, io, json

NOW=datetime(2026,12,21,12,tzinfo=timezone.utc).timestamp()
def event(id, delta, state, final=False, abbr="NYK", score=(112,104), name="STATUS_FINAL"):
    return {"id":id,"date":datetime.fromtimestamp(NOW+delta,timezone.utc).isoformat(),
      "competitions":[{"status":{"type":{"state":state,"completed":final,"name":name,"shortDetail":"Final" if final else "Q3"}},
      "competitors":[{"homeAway":"home","team":{"abbreviation":"BOS","displayName":"Boston Celtics","shortDisplayName":"Celtics"},"score":str(score[1])},
                     {"homeAway":"away","team":{"abbreviation":abbr,"displayName":"New York Knicks","shortDisplayName":"Knicks"},"score":str(score[0])}]}]}

class FeedTests(unittest.TestCase):
    def test_weather_fields(self):
        raw={"current":{"temperature_2m":42.1,"relative_humidity_2m":70,"wind_speed_10m":9,"weather_code":2,"is_day":1},
             "daily":{"time":[f"2026-12-{21+i}" for i in range(5)],"weather_code":[2]*5,"temperature_2m_max":[45]*5,"temperature_2m_min":[31]*5,
             "sunrise":["2026-12-21T07:15"]*5,"sunset":["2026-12-21T16:31"]*5}}
        with patch("feeds.request",return_value=raw) as m:
            w=weather(DEFAULTS["location"],"F")
            self.assertEqual(w["current"]["temperature_2m"],42.1)
            self.assertEqual(len(w["days"]),5)
            self.assertEqual(m.call_args.args[1]["temperature_unit"],"fahrenheit")
    def test_geocode_sanitizes(self):
        with patch("feeds.request",return_value={"results":[{"name":"Jerusalem","admin1":"Jerusalem","country":"Israel","latitude":31.78,"longitude":35.2,"timezone":"Asia/Jerusalem"},{"name":"bad"}]}):
            self.assertEqual(geocode("Jerusalem"),[{"name":"Jerusalem, Israel","latitude":31.78,"longitude":35.2,"timezone":"Asia/Jerusalem"}])
    def test_news_source_text_and_security(self):
        xml=b'''<rss><channel><item><title>Headlines here</title><description><![CDATA[<p>Facts here. Another fact. A third sentence.</p><script>bad()</script>]]></description><pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item><item><title>Opinion: Editorial</title><description>Skip this.</description></item></channel></rss>'''
        items=parse_news(xml,"US","BBC News",NOW)
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["summary"],"Facts here. Another fact.")
        self.assertEqual(items[0]["source"],"BBC News")
        with self.assertRaises(ValueError):parse_news(b"<!DOCTYPE foo><rss/>","US","BBC",NOW)
    def test_long_fresh_news_and_interval(self):
        from feeds import NEWS_LIMIT, NEWS_MAX_AGE
        from email.utils import formatdate
        date=formatdate(NOW-3600,usegmt=True)
        old=formatdate(NOW-NEWS_MAX_AGE-1,usegmt=True)
        items="".join(f"<item><title>Headline {i}</title><description>Story summary {i}.</description><pubDate>{date}</pubDate></item>" for i in range(40))
        xml=("<rss><channel>"+items+f"<item><title>Expired</title><description>Old news.</description><pubDate>{old}</pubDate></item></channel></rss>").encode()
        stories=parse_news(xml,"US","BBC",NOW)
        self.assertEqual(len(stories),NEWS_LIMIT)
        with tempfile.TemporaryDirectory() as d:
            c=FeedCache(Store(d))
            p={**DEFAULTS,"news_regions":["US","Israel","World"]}
            for region in p["news_regions"]:
                c.put("news:"+region,[{**item,"title":region+" "+item["title"],"region":region} for item in stories])
            self.assertEqual(len(c.snapshot(p,NOW)["news"]["items"]),75)
            self.assertEqual([interval for key,interval,*_ in c.jobs(p) if key.startswith("news:")],[900,900,900])
    def test_sports_aliases_and_margin(self):
        self.assertEqual(team_key("NBA",{"abbreviation":"NYK"}),"NBA:NY")
        a=parse_scores({"events":[event("x",-100,"post",True),event("bad",100,"pre",name="STATUS_POSTPONED")]},"NBA")
        self.assertEqual(len(a),1); self.assertEqual(a[0]["teams"][0]["key"],"NBA:NY")
        self.assertEqual(summarize_game(a[0]),"Knicks beat Celtics by 8 points.")
    def test_sports_single_days_and_cache(self):
        def provider(url,params):
            self.assertRegex(params["dates"],r"^\d{8}$")
            self.assertEqual(set(params),{"dates"})
            return {"events":[event("same",-100,"post",True)]}
        now=datetime.fromtimestamp(NOW,timezone.utc)
        cache=SportsDayCache()
        with patch("feeds.request",side_effect=provider) as m:
            self.assertEqual(len(sports("NFL",now,False,cache)),1)
            self.assertEqual(m.call_count,16)
            self.assertEqual({c.args[1]["dates"] for c in m.call_args_list},{f"202612{i:02d}" for i in range(13,29)})
            sports("NFL",now,False,cache)
            self.assertEqual(m.call_count,16)
            cache.clear()
            sports("NFL",now,True,cache)
            self.assertEqual(m.call_args.args[1],{"dates":"20261221"})
            self.assertEqual(m.call_count,17)
    def test_sports_partial_failure(self):
        def provider(url,params):
            if params["dates"]=="20261228":
                raise HTTPError(url,400,"Bad request",None,None)
            return {"events":[event("same",-100,"post",True)]}
        with patch("feeds.request",side_effect=provider):
            result=sports("NBA",datetime.fromtimestamp(NOW,timezone.utc))
            self.assertEqual(len(result),1)
            self.assertIn("15/16",result.error)
    def test_live_previous_date_overnight(self):
        with patch("feeds.request",return_value={"events":[]}) as m:
            sports("NHL",datetime(2026,12,21,7,tzinfo=timezone.utc),True)
            self.assertEqual([c.args[1]["dates"] for c in m.call_args_list],["20261221","20261220"])
    def test_cache_filtering_and_failure_retention(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(d);cache=FeedCache(store)
            p={**DEFAULTS,"teams":["NBA:NY"],"news_regions":["US","World"]}
            raw={"events":[event("live",-3600,"in",name="STATUS_IN_PROGRESS"),event("soon",900,"pre",name="STATUS_SCHEDULED"),event("final",-86400,"post",True),event("too-old",-8*86400,"post",True),event("unfollowed",300,"pre",abbr="LAL")]}
            cache.put("sports:NBA",parse_scores(raw,"NBA"))
            story={"title":"Same story","summary":"Fact.","source":"BBC News","region":"US","published":NOW}
            cache.put("news:US",[story]);cache.put("news:World",[{**story,"region":"World"}])
            snap=cache.snapshot(p,NOW)
            self.assertEqual([g["id"] for g in snap["sports"]["live"]],["live"])
            self.assertEqual([g["id"] for g in snap["sports"]["upcoming"]],["soon"])
            self.assertEqual([g["id"] for g in snap["sports"]["recent"]],["final"])
            self.assertEqual(len(snap["news"]["items"]),1)
            whole={**p,"sports_leagues":["NBA","NFL"]}
            full=cache.snapshot(whole,NOW)
            self.assertEqual([g["id"] for g in full["sports"]["upcoming"]],["unfollowed","soon"])
            self.assertEqual([l["league"] for l in full["sports"]["leagues"]],["NBA","NFL"])
            self.assertEqual([key for key,*_ in cache.jobs(whole) if key.startswith("sports-live:")],["sports-live:NBA","sports-live:NFL"])
            self.assertEqual([g["id"] for g in cache.snapshot({**whole,"teams":[]},NOW)["sports"]["upcoming"]],["unfollowed","soon"])
            def fail(): raise OSError("offline")
            cache.work("sports:NBA",fail,())
            self.assertEqual(cache.get("sports:NBA",60)["status"],"stale")
            self.assertEqual(FeedCache(Store(d)).get("sports:NBA",60)["data"],cache.get("sports:NBA",60)["data"])
    def test_provider_diagnostics(self):
        self.assertEqual(explain_error(URLError(socket.gaierror(-2,"hostname"))),"DNS lookup failed")
        self.assertEqual(explain_error(HTTPError("https://example.com/private",429,"rate",None,None)),"Provider returned HTTP 429")
        self.assertNotIn("private",explain_error(HTTPError("https://example.com/private",429,"rate",None,None)))
        with tempfile.TemporaryDirectory() as d:
            cache=FeedCache(Store(d))
            cache.work(cache.weather_key(DEFAULTS),lambda:(_ for _ in ()).throw(TimeoutError()),())
            rows=cache.diagnostics(DEFAULTS)
            self.assertEqual(rows[1]["error"],"Connection timed out")
    def test_compressed_response(self):
        class Response(io.BytesIO):
            headers={"Content-Encoding":"gzip"}
            def geturl(self): return "https://example.com"
        with patch("feeds.urlopen",return_value=Response(gzip.compress(json.dumps({"events":[]}).encode()))):
            self.assertEqual(request("https://example.com"),{"events":[]})
    def test_optional_weather_fields(self):
        raw={"current":{"temperature_2m":42},"daily":{"time":["2026-12-21"],"temperature_2m_max":[45]}}
        with patch("feeds.request",return_value=raw):
            data=weather(DEFAULTS["location"],"F")
            self.assertIsNone(data["days"][0]["sunset"])
    def test_refresh_scheduler(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(d);store.save({**DEFAULTS,"teams":["NBA:NY"],"news_regions":["US"],"stocks":[],"shabbat_enabled":False})
            cache=FeedCache(store);stop=threading.Event()
            with patch("feeds.weather",return_value={}) as w,patch("feeds.news",return_value=[]) as n,patch("feeds.sports",return_value=[]) as s:
                thread=threading.Thread(target=cache.run,args=(stop,),daemon=True)
                thread.start()
                try:
                    deadline=time.monotonic()+5
                    while time.monotonic()<deadline and (w.call_count<1 or n.call_count<1 or s.call_count<2): time.sleep(.03)
                    self.assertEqual((w.call_count,n.call_count,s.call_count),(1,1,2))
                    self.assertTrue(cache.refresh())
                    deadline=time.monotonic()+5
                    while time.monotonic()<deadline and (w.call_count<2 or n.call_count<2 or s.call_count<4): time.sleep(.03)
                    self.assertEqual((w.call_count,n.call_count,s.call_count),(2,2,4))
                finally:
                    stop.set();thread.join(5)
    def test_news_and_teams_defaults(self):
        self.assertEqual(DEFAULTS["news_regions"],["US","Israel","World"])
        self.assertEqual(len(BY_KEY),124)
        self.assertEqual(DEFAULTS["teams"],[])

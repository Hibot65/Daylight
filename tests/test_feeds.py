import sys
import tempfile
import time
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daylight"))
from app import DEFAULTS, Store
from catalog import BY_KEY, team_key
from feeds import FeedCache, parse_news, parse_scores, summarize_game, weather, geocode, sports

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
    def test_sports_aliases_and_margin(self):
        self.assertEqual(team_key("NBA",{"abbreviation":"NYK"}),"NBA:NY")
        a=parse_scores({"events":[event("x",-100,"post",True),event("bad",100,"pre",name="STATUS_POSTPONED")]},"NBA")
        self.assertEqual(len(a),1); self.assertEqual(a[0]["teams"][0]["key"],"NBA:NY")
        self.assertEqual(summarize_game(a[0]),"Knicks beat Celtics by 8 points.")
    def test_sports_date_range(self):
        with patch("feeds.request",return_value={"events":[]}) as m:
            self.assertEqual(sports("NFL",datetime.fromtimestamp(NOW,timezone.utc)),[])
            self.assertEqual(m.call_args.args[1]["dates"],"20261213-20261228")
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
            def fail(): raise OSError("offline")
            cache.work("sports:NBA",fail,())
            self.assertEqual(cache.get("sports:NBA",60)["status"],"stale")
            self.assertEqual(FeedCache(Store(d)).get("sports:NBA",60)["data"],cache.get("sports:NBA",60)["data"])
    def test_news_and_teams_defaults(self):
        self.assertEqual(DEFAULTS["news_regions"],["US","Israel","World"])
        self.assertEqual(len(BY_KEY),124)
        self.assertEqual(DEFAULTS["teams"],[])

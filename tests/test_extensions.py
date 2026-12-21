import sys
import tempfile
import unittest
from datetime import datetime, date, timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daylight"))
from app import DEFAULTS, Store, validate, migrate
from feeds import FeedCache
from extensions import stock, shabbat, shabbat_friday, candle_minutes, route_lookup, window, flight_key, track

NY=DEFAULTS["location"]
JER={"name":"Jerusalem, Israel","latitude":31.78,"longitude":35.22,"timezone":"Asia/Jerusalem"}
F={"number":"LY001","origin":"TLV","destination":"JFK","departure":"2026-12-21T01:00","departure_zone":"Asia/Jerusalem","arrival":"2026-12-21T06:00","arrival_zone":"America/New_York","tracking":False,"callsign":"ELY001","destination_lat":40.64,"destination_lon":-73.78}
class Tests(unittest.TestCase):
    def test_migrate_and_validate(self):
        p=migrate({"city":"New York","timezone":"America/New_York"})
        self.assertIn("NVDA",p["stocks"]);self.assertEqual(p["news_speed"],18);self.assertTrue(p["shabbat_enabled"])
        self.assertEqual(validate({**DEFAULTS,"flight":F})["flight"],F)
        for override in ({"stocks":["../x"]},{"stocks":["AAPL","AAPL"]},{"flight":{**F,"arrival":"2026-12-20T06:00"}},{"flight":{**F,"tracking":True,"callsign":""}},{"candle_minutes":"90"},{"news_speed":0},{"market_speed":"45"},{"weather_seconds":121}):
            with self.assertRaises(ValueError): validate({**DEFAULTS,**override})
    def test_shabbat(self):
        friday=date(2026,12,25)
        self.assertEqual(shabbat_friday(JER,datetime(2026,12,26,18,tzinfo=timezone.utc).timestamp()),friday)
        self.assertEqual(shabbat_friday(JER,datetime(2026,12,27,12,tzinfo=timezone.utc).timestamp()),date(2027,1,1))
        self.assertEqual(candle_minutes(JER,"auto"),40)
        self.assertEqual(candle_minutes(NY,"auto"),18)
        raw={"items":[{"category":"candles","date":"2026-12-25T16:00:00+02:00"},{"category":"havdalah","date":"2026-12-26T17:15:00+02:00"},{"category":"parashat","date":"2026-12-26","title":"Parashat Vayechi"}]}
        with patch("extensions.request",return_value=raw) as req:
            out=shabbat(JER,"auto","72",friday)
            self.assertEqual(out["havdalah"],raw["items"][1]["date"])
            self.assertEqual(req.call_args.args[1]["b"],40);self.assertEqual(req.call_args.args[1]["m"],72)
            self.assertEqual(req.call_args.args[1]["i"],"on")
    def test_stock_previous_session(self):
        t=lambda d:datetime(2026,12,d,21,tzinfo=timezone.utc).timestamp()
        raw={"chart":{"result":[{"meta":{"regularMarketPrice":110,"regularMarketTime":t(21),"currency":"USD","exchangeTimezoneName":"America/New_York"},"timestamp":[t(18),t(21)],"indicators":{"quote":[{"close":[100,110]}]}}]}}
        with patch("extensions.request",return_value=raw):
            self.assertEqual(stock("NVDA")["change"],10)
    def test_flight_route_and_private_schedule(self):
        route={"response":{"flightroute":{"origin":{"iata_code":"TLV"},"destination":{"iata_code":"JFK","latitude":40.64,"longitude":-73.78},"callsign_icao":"ELY001"}}}
        with patch("extensions.request",return_value=route):
            self.assertEqual(route_lookup("LY001")["callsign"],"ELY001")
        dep,arr=window(F);self.assertEqual((arr-dep)/3600,12)
        with tempfile.TemporaryDirectory() as d:
            c=FeedCache(Store(d));p={**DEFAULTS,"flight":F}
            self.assertFalse(any(k.startswith("flight:") for k,*_ in c.jobs(p)))
            snap=c.snapshot(p,dep)
            self.assertEqual(snap["flight"]["number"],"LY001")
            self.assertIsNone(snap["flight"]["tracking"])
            self.assertIsNone(c.snapshot(p,arr+43201)["flight"])
            tracked={**F,"tracking":True};p["flight"]=tracked
            c.put(flight_key(tracked),{"status":"ground_near_destination"})
            self.assertIsNone(c.snapshot(p,arr)["flight"])
    def test_adsb_sighting(self):
        f={**F,"tracking":True}
        with patch("extensions.request",return_value={"ac":[{"flight":"ELY001 ","alt_baro":35000,"seen":2}]}):
            self.assertEqual(track(f)["status"],"airborne")
        with patch("extensions.request",return_value={"ac":[]}):
            self.assertEqual(track(f)["status"],"not_seen")
    def test_extra_diagnostics(self):
        with tempfile.TemporaryDirectory() as d:
            c=FeedCache(Store(d));p={**DEFAULTS,"stocks":["AAPL"]}
            c.put("stock:AAPL",{"price":100})
            self.assertEqual(c.snapshot(p)["stocks"][0]["data"]["price"],100)
            rows=c.diagnostics(p)
            self.assertTrue(any(r["name"]=="Shabbat · Hebcal" for r in rows))
            self.assertTrue(any(r["name"]=="Market · AAPL" for r in rows))
if __name__=="__main__": unittest.main()

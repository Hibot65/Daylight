import sys,tempfile,unittest
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daylight"))
from app import DEFAULTS, Store, migrate, validate
from feeds import FeedCache
from market import market_state

def ts(s): return datetime.fromisoformat(s).replace(tzinfo=ZoneInfo("America/New_York")).timestamp()

class MarketTests(unittest.TestCase):
    def test_sessions(self):
        for s,state in [("2026-12-21T09:29","closed"),("2026-12-21T09:30","open"),
                        ("2026-12-21T15:59","open"),("2026-12-21T16:00","closed"),
                        ("2026-12-25T10:00","closed"),("2026-12-24T12:59","open"),
                        ("2026-12-24T13:00","closed"),("2026-12-26T10:00","closed"),
                        ("2026-11-27T13:00","closed"),("2026-04-03T10:00","closed"),
                        ("2026-07-03T10:00","closed"),("2027-07-02T15:00","open"),
                        ("2028-07-03T13:00","closed"),("2026-06-19T10:00","closed")]:
            with self.subTest(s=s): self.assertEqual(market_state(ts(s)),state)
    def test_jobs_and_preferences(self):
        p={**DEFAULTS,"stocks":["AAPL"],"stock_refresh_seconds":120}
        self.assertEqual(migrate({})["stock_refresh_seconds"],60)
        self.assertEqual(validate(p)["stock_refresh_seconds"],120)
        with self.assertRaises(ValueError):validate({**p,"stock_refresh_seconds":59})
        with tempfile.TemporaryDirectory() as d:
            c=FeedCache(Store(d))
            with patch("feeds.time.time",return_value=ts("2026-12-21T10:00")):
                self.assertEqual([(k,i) for k,i,*_ in c.jobs(p) if k.startswith("stock:")],[("stock:AAPL",120)])
                c.put("stock:AAPL",{"price":100})
            with patch("feeds.time.time",return_value=ts("2026-12-22T08:00")):
                self.assertFalse(any(k.startswith("stock:") for k,*_ in c.jobs(p,True)))
                snap=c.snapshot(p)
                self.assertEqual(snap["market_state"],"closed")
                self.assertEqual(snap["stocks"][0]["data"]["price"],100)
                self.assertEqual(snap["stocks"][0]["status"],"closed")
                self.assertEqual(c.stock_entry("MSFT",p,ts("2026-12-22T08:00"))["status"],"loading")
                new={**p,"stocks":["AAPL","MSFT"]}
                self.assertEqual([(k,i) for k,i,*_ in c.jobs(new) if k.startswith("stock:")],[("stock:MSFT",21600)])
                c.put("stock:MSFT",{"price":200})
                self.assertFalse(any(k.startswith("stock:") for k,*_ in c.jobs(new)))
                quotes=[r for r in c.diagnostics(new) if r.get("kind")=="stock"]
                self.assertEqual(quotes[-1]["data"]["price"],200)

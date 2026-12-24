import sys,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daylight"))
from app import DEFAULTS,Store,validate
from extensions import live_flight,parse_flight_status,status_key
from feeds import FeedCache
F={"number":"LY001","date":"2026-12-21","passenger":"Mom"}
NOW=datetime(2026,12,21,12,tzinfo=timezone.utc).timestamp()
ROW={"status":"EnRoute","airline":{"name":"EL AL"},"departure":{"airport":{"iata":"TLV"},"scheduledTime":{"local":"2026-12-21 01:00+02:00"}},"arrival":{"airport":{"iata":"JFK"},"scheduledTime":{"local":"2026-12-21 06:00-05:00"},"revisedTime":{"local":"2026-12-21 07:00-05:00"}}}
class Tests(unittest.TestCase):
    def test_date_and_status(self):
        with patch("extensions.request",return_value=[ROW]) as req:
            data=live_flight("LY001",F["date"],"test-key")
            self.assertEqual(data["status"],"EnRoute")
            self.assertEqual(data["arrival"]["revised"],"2026-12-21 07:00-05:00")
            self.assertEqual(parse_flight_status([{**ROW,"departure":{**ROW["departure"],"runwayTime":{"local":"2026-12-21 01:15+02:00"}}}],F["date"])["departure"]["runway"],"2026-12-21 01:15+02:00")
            self.assertEqual(req.call_args.args[1]["dateLocalRole"],"Departure")
            self.assertNotIn("Mom",str(req.call_args))
        self.assertEqual(parse_flight_status([ROW,ROW],F["date"])["status"],"Ambiguous")
    def test_day_and_arrival(self):
        with tempfile.TemporaryDirectory() as d:
            c=FeedCache(Store(d));p={**DEFAULTS,"flights":[F],"flight_api_key":"test-key"}
            self.assertEqual(c.snapshot(p,NOW-86400)["flights"],[])
            self.assertEqual(c.snapshot(p,NOW)["flights"][0]["passenger"],"Mom")
            with patch("feeds.time.time",return_value=NOW):
                self.assertEqual(list(c.new_flight_jobs(p,NOW))[0][1],1800)
                c.put(status_key(F,True),parse_flight_status([ROW],F["date"]))
                self.assertEqual(list(c.new_flight_jobs(p,NOW)),[])
                self.assertEqual(len(list(c.new_flight_jobs(p,NOW,True))),1)
                self.assertEqual(len(list(c.new_flight_jobs(p,NOW+1801))),1)
                c.put(status_key(F,True),{"status":"Arrived"})
                self.assertEqual(c.snapshot(p,NOW)["flights"][0]["entry"]["data"]["status"],"Arrived")
                self.assertEqual(len(c.snapshot(p,NOW+4*3600-1)["flights"]),1)
                self.assertEqual(c.snapshot(p,NOW+4*3600)["flights"],[])
                self.assertEqual(list(c.new_flight_jobs(p,NOW,True)),[])
                # Reopen the persistent database: do not restart the arrival timer.
                self.assertEqual(FeedCache(Store(d)).snapshot(p,NOW+4*3600)["flights"],[])
    def test_arrival_hold_crosses_midnight(self):
        late=datetime(2026,12,24,4,30,tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as d,patch("feeds.time.time",return_value=late):
            c=FeedCache(Store(d));p={**DEFAULTS,"flights":[F],"flight_api_key":"test-key"}
            c.put(status_key(F,True),{"status":"Arrived"})
            self.assertEqual(len(c.snapshot(p,late+3*3600)["flights"]),1)
            self.assertEqual(c.snapshot(p,late+4*3600)["flights"],[])
    def test_future_route_preview(self):
        f={**F,"date":"2027-01-05"}
        with tempfile.TemporaryDirectory() as d,patch("feeds.time.time",return_value=NOW):
            cache=FeedCache(Store(d));p={**DEFAULTS,"flights":[f],"flight_api_key":"fixture"}
            self.assertEqual([k for k,*_ in cache.jobs(p) if k.startswith("flight-")],["flight-preview:LY001"])
            cache.put("flight-preview:LY001",{"source":"ADSBdb","status":"RouteOnly","departure":{"airport":"TLV"},"arrival":{"airport":"JFK"}})
            self.assertEqual(cache.diagnostics(p)[0 if p.get("teams") else 1]["kind"],"flight")
            self.assertFalse(any(k.startswith("flight-preview:") for k,*_ in cache.jobs(p)))
            self.assertEqual(cache.snapshot(p,NOW)["flights"],[])

    def test_shared_and_validation(self):
        p={**DEFAULTS,"flights":[F,{**F,"passenger":"Dad"}],"flight_api_key":"test-key"}
        self.assertEqual(validate(p)["flights"],p["flights"])
        with self.assertRaises(ValueError):validate({**p,"flights":[{**F,"date":"2026-02-31"}]})
        with tempfile.TemporaryDirectory() as d:
            c=FeedCache(Store(d))
            jobs=list(c.new_flight_jobs(p,NOW));self.assertEqual(len(jobs),1)
            self.assertNotIn("Mom",str(jobs[0][3]))
            self.assertNotIn("test-key",jobs[0][0])
            self.assertNotIn("test-key",str(c.snapshot(p,NOW)))
    def test_budget(self):
        with tempfile.TemporaryDirectory() as d:
            c=FeedCache(Store(d))
            with patch("feeds.live_flight",return_value={}) as call:
                for _ in range(180):c.flight_request("LY001",F["date"],"test-key")
                with self.assertRaises(RuntimeError):c.flight_request("LY001",F["date"],"test-key")
                self.assertEqual(call.call_count,180)
if __name__=="__main__":unittest.main()

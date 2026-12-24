"""Regression coverage for the HA upgrade and shared SQLite feed scheduler."""
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daylight"))
from app import DEFAULTS,Store,Handler
from feeds import FeedCache,explain_error
from version import VERSION


class ReliabilityTests(unittest.TestCase):
    def test_in_place_upgrade_preserves_all_tables_and_quota(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"preferences.sqlite3"
            # Recreate existing rollback-journal storage from earlier versions.
            saved={**DEFAULTS,"city":"Jerusalem","timezone":"Asia/Jerusalem","stocks":["QQQ"],
                   "flight_api_key":"fixture-key"}
            saved.pop("sports_leagues",None)
            now=time.time()
            with closing(sqlite3.connect(path)) as db,db:
                db.execute("CREATE TABLE preferences (id INTEGER PRIMARY KEY CHECK (id=1),value TEXT NOT NULL)")
                db.execute("INSERT INTO preferences VALUES (1,?)",(json.dumps(saved),))
                db.execute("CREATE TABLE feed_cache (key TEXT PRIMARY KEY, updated REAL NOT NULL, value TEXT NOT NULL)")
                db.execute("INSERT INTO feed_cache VALUES (?,?,?)",("stock:QQQ",now,'{"price":123}'))
                db.execute("CREATE TABLE flight_quota (at REAL NOT NULL)")
                db.execute("INSERT INTO flight_quota VALUES (?)",(now,))
            store=Store(directory); cache=FeedCache(store)
            self.assertTrue(store.wal)
            self.assertEqual(store.read(),{**DEFAULTS,**saved})
            self.assertEqual(cache.get("stock:QQQ",60)["data"],{"price":123})
            with store.reader() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM flight_quota").fetchone()[0],1)
                self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0],"wal")
                self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0],15000)
            self.assertEqual(Handler.server_version,f"Daylight/{VERSION}")

    def test_concurrent_feeds_settings_and_quota(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory); cache=FeedCache(store)
            def feed(i):
                for n in range(40):
                    cache.put(f"stock:TEST{i}",{"n":n})
                    self.assertEqual(cache.get(f"stock:TEST{i}",60)["data"]["n"],n)
            def settings():
                for n in range(40):
                    store.save({**DEFAULTS,"city":f"City {n}"})
                    self.assertEqual(store.read()["city"],f"City {n}")
            def display():
                for _ in range(100):
                    self.assertIn("stocks",cache.snapshot(store.read()))
            def quota():
                for _ in range(20): cache.flight_request("LY001","2026-12-24","fixture-key")
            with patch("feeds.live_flight",return_value={}),ThreadPoolExecutor(max_workers=10) as pool:
                tasks=[pool.submit(feed,i) for i in range(5)]
                tasks += [pool.submit(settings),pool.submit(display),pool.submit(display),pool.submit(quota),pool.submit(quota)]
                for task in tasks: task.result(timeout=40)
            with store.reader() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM flight_quota").fetchone()[0],40)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")

    def test_wal_reader_can_read_during_write(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            with store.write() as db,ThreadPoolExecutor(max_workers=1) as pool:
                db.execute("UPDATE preferences SET value=? WHERE id=1",(json.dumps({**DEFAULTS,"city":"Pending"}),))
                # Readers see the last committed state without blocking.
                self.assertEqual(pool.submit(store.read).result(timeout=2)["city"],DEFAULTS["city"])
            self.assertEqual(store.read()["city"],"Pending")

    def test_failed_commit_rolls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory); cache=FeedCache(store)
            cache.put("news:US",["last good"])
            def fail(): raise sqlite3.OperationalError("database is locked")
            self.assertEqual(cache.work("news:US",fail,()),"Local database busy or unavailable")
            entry=cache.get("news:US",60)
            self.assertEqual(entry["status"],"stale")
            self.assertEqual(entry["data"],["last good"])
            self.assertEqual(explain_error(sqlite3.OperationalError("sensitive path")),"Local database busy or unavailable")
            with self.assertRaises(RuntimeError),store.write() as db:
                db.execute("DELETE FROM preferences")
                raise RuntimeError("rollback")
            self.assertEqual(store.read(),DEFAULTS)

    def test_retry_backoff_and_independent_jobs(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory);cache=FeedCache(store)
            calls=[]
            def rate_limit():
                calls.append("stock")
                raise HTTPError("https://example.invalid",429,"rate limit",None,None)
            def succeed():
                calls.append("weather")
                return {"ok":True}
            jobs=[("stock:QQQ",60,rate_limit,()),("weather:test",600,succeed,())]
            self.assertEqual(cache.retry_delay("stock:QQQ",60,True),60)
            self.assertEqual(cache.retry_delay("flight-status:test",1800,"HTTP 429"),1800)
            with patch.object(cache,"jobs",return_value=jobs),ThreadPoolExecutor(max_workers=3) as pool:
                cache.schedule_once(pool,pool)
                for future in list(cache.pending.values()): future.result(timeout=5)
                cache.schedule_once(pool,pool)
                self.assertGreaterEqual(cache.next_due["stock:QQQ"]-time.monotonic(),299)
                self.assertEqual(cache.get("weather:test",600)["status"],"fresh")
                self.assertTrue(cache.refresh())
                cache.schedule_once(pool,pool)
                for future in list(cache.pending.values()): future.result(timeout=5)
                self.assertEqual(calls.count("stock"),1)
                self.assertEqual(calls.count("weather"),2)

    def test_slow_schedules_do_not_block_live_feed(self):
        with tempfile.TemporaryDirectory() as directory:
            cache=FeedCache(Store(directory)); release=threading.Event()
            def slow():
                release.wait(5)
                return []
            jobs=[("sports:NBA",600,slow,()),("sports:NHL",600,slow,()),
                  ("sports-live:NBA",60,lambda:[],())]
            with patch.object(cache,"jobs",return_value=jobs),ThreadPoolExecutor(max_workers=1) as live,ThreadPoolExecutor(max_workers=2) as schedule:
                try:
                    cache.schedule_once(live,schedule)
                    cache.pending["sports-live:NBA"].result(timeout=2)
                    self.assertFalse(cache.pending["sports:NBA"].done())
                finally:
                    release.set()


if __name__=="__main__":
    unittest.main()

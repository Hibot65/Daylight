"""Real Chromium fixture smoke test, no live provider network."""
import sys,tempfile,threading,time,os
from pathlib import Path
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daylight"))
from app import DEFAULTS,Server,Store
from feeds import FeedCache
with tempfile.TemporaryDirectory() as d:
    store=Store(d);cache=FeedCache(store)
    now=time.time()
    flight={"number":"LY001","origin":"TLV","destination":"JFK","departure":(datetime.now(timezone.utc)+timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),"arrival":(datetime.now(timezone.utc)+timedelta(hours=13)).strftime("%Y-%m-%dT%H:%M"),"departure_zone":"UTC","arrival_zone":"UTC","tracking":False,"callsign":"","destination_lat":None,"destination_lon":None}
    p=store.save({**DEFAULTS,"flight":flight})
    cache.put(cache.weather_key(p),{"location":"New York","units":"F","current":{"temperature_2m":42,"weather_code":2,"wind_speed_10m":10,"relative_humidity_2m":60,"is_day":1},"days":[{"time":"2026-12-"+str(21+i),"weather_code":0,"temperature_2m_max":45,"temperature_2m_min":32,"sunrise":"2026-12-21T07:30","sunset":"2026-12-21T16:30"} for i in range(5)]})
    for region in p["news_regions"]:
        cache.put("news:"+region,[{"title":region+" headline","summary":"This is an example fixture summary with enough text to fill a line or two.","source":"Fixture","region":region,"published":now}])
    job=cache.shabbat_job(p,now)
    cache.put(job[0],{"location":"New York","candle":"2026-12-25T16:12:00-05:00","havdalah":"2026-12-26T17:24:00-05:00","parasha":"Parashat Vayechi","candle_minutes":18,"havdalah_rule":"nightfall"})
    for sym in p["stocks"]:cache.put("stock:"+sym,{"symbol":sym,"price":123,"currency":"USD","timestamp":now,"change":1.2})
    servers=[Server(("127.0.0.1",0),store,"display",feeds=cache),Server(("127.0.0.1",0),store,"ingress",trusted_ip="127.0.0.1",feeds=cache)]
    for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(**({"executable_path":os.environ["CHROMIUM_PATH"]} if "CHROMIUM_PATH" in os.environ else {}))
            page=b.new_page(viewport={"width":1280,"height":720});errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{servers[0].server_port}/")
            expect(page.locator("#market-quotes")).to_contain_text("SPY")
            expect(page.locator("#flight-content")).to_contain_text("LY001")
            expect(page.locator("#shabbat-content")).to_contain_text("Candle lighting")
            expect(page.locator("#weather-current")).to_be_visible()
            for w,h in [(1280,720),(390,844),(800,400),(1920,1080),(320,240)]:
                page.set_viewport_size({"width":w,"height":h});page.wait_for_timeout(200)
                assert page.evaluate("() => {const r=document.querySelector('#dashboard').getBoundingClientRect();return r.right<=innerWidth+2&&r.bottom<=innerHeight+2}"),(w,h)
            page.set_viewport_size({"width":1280,"height":720})
            initial=page.locator("#headlines .carousel-track").evaluate("e=>getComputedStyle(e).transform")
            page.wait_for_timeout(12500)
            expect(page.locator("#forecast")).to_be_visible()
            expect(page.locator("#weather-current")).to_be_visible()
            assert page.locator("#headlines .carousel-track").evaluate("e=>getComputedStyle(e).transform")!=initial
            assert page.locator("#headlines .carousel-group").first.locator("article").count()>=3
            settings=b.new_page(viewport={"width":390,"height":844});settings.on("pageerror",lambda e:errors.append(str(e)))
            settings.goto(f"http://127.0.0.1:{servers[1].server_port}/")
            expect(settings.locator("#save")).to_be_enabled()
            settings.get_by_text("Markets",exact=True).click()
            settings.locator("#stocks").fill("VOO, IREN")
            settings.get_by_text("Shabbat zmanim",exact=True).click()
            settings.locator("#havdalah_rule").select_option("72")
            settings.get_by_text("On the Horizon · flight",exact=True).click()
            settings.get_by_text("Legacy manual flight (optional)",exact=True).click()
            settings.locator("#clear-flight").click()
            settings.get_by_text("Carousel speeds",exact=True).click()
            settings.locator("#news_speed").fill("30")
            settings.locator("#save").click()
            expect(settings.locator("#status")).to_contain_text("Saved")
            assert store.read()["stocks"]==["VOO","IREN"]
            assert store.read()["havdalah_rule"]=="72"
            assert store.read()["flight"] is None
            assert store.read()["news_speed"]==30
            assert not errors,errors
            b.close()
            print("PASS: Chromium five viewport sizes, weather flip, news rotation, market/Shabbat/flight tiles, settings persistence")
    finally:
        for s in servers:s.shutdown();s.server_close()

"""Real Chromium layout/asset regression with deterministic offline game fixtures."""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daylight"))
from app import DEFAULTS, WEB, Store, Server, VERSION
from feeds import FeedCache, summarize_game

NOW=time.time()
teams=[("NBA:NY","Knicks"),("NBA:BKN","Nets"),("NBA:BOS","Celtics"),("NBA:MIA","Heat"),
       ("NBA:LAL","Lakers"),("NBA:GS","Warriors"),("NBA:OKC","Thunder"),("NBA:DAL","Mavericks")]
def game(i, state):
    a,b=teams[i%len(teams)],teams[(i+1)%len(teams)]
    score=state!="pre"
    return {"id":f"{state}{i}","league":"NBA","start":NOW+(i+1)*7200*(1 if state=="pre" else -1),
            "state":state,"final":state=="post","detail":"Final" if state=="post" else "Scheduled",
            "teams":[{"key":a[0],"name":a[1],"score":110 if score else None,"home":False,"winner":score},
                     {"key":b[0],"name":b[1],"score":103 if score else None,"home":True,"winner":False}]}

with tempfile.TemporaryDirectory() as d:
    store=Store(d)
    p=store.save({**DEFAULTS,"sports_leagues":["NBA"]})
    cache=FeedCache(store)
    games=[game(i,state) for state in ("pre","post") for i in range(8)]
    cache.put("sports:NBA",games);cache.put("sports-live:NBA",[])
    cache.put(cache.weather_key(p),{"location":"New York, United States","units":"F",
              "current":{"temperature_2m":58,"weather_code":61,"wind_speed_10m":26,"relative_humidity_2m":93,"is_day":1},
              "days":[{"time":f"2026-12-{24+i}","weather_code":61,"temperature_2m_max":62,"temperature_2m_min":50,
                       "sunrise":"2026-12-24T07:16","sunset":"2026-12-24T16:32"} for i in range(5)]})
    for region in p["news_regions"]:
        cache.put("news:"+region,[{"source":"Fixture","region":region,"title":f"{region} news headline",
                  "summary":"The latest story with enough text to wrap across several lines.","published":NOW}])
    cache.put(cache.shabbat_job(p,NOW)[0],{"parasha":"Parashat Vayechi","location":"New York, United States",
              "candle_minutes":18,"havdalah_rule":"nightfall","candle":"2026-12-25T16:15","havdalah":"2026-12-26T17:19"})
    for sym in p["stocks"]: cache.put("stock:"+sym,{"symbol":sym,"price":123.45,"currency":"USD","timestamp":NOW,"change":1.1})
    server=Server(("127.0.0.1",0),store,"display",feeds=cache)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with patch("logos.download_logo",return_value=(WEB/"favicon.png").read_bytes()),sync_playwright() as pw:
            browser=pw.chromium.launch(**({"executable_path":os.environ["CHROMIUM_PATH"]} if "CHROMIUM_PATH" in os.environ else {}))
            page=browser.new_page(viewport={"width":1024,"height":720})
            errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator("#news-heading")).to_have_text("News")
            expect(page.locator("#flight-content")).to_contain_text("All quiet")
            expect(page.locator("#sports-upcoming .game").first).to_be_visible()
            expect(page.locator("#sports-upcoming .team-logo").first).to_be_visible()
            assert page.locator("link[rel='apple-touch-icon']").get_attribute("href")=="apple-touch-icon.png"
            assert page.request.get(f"http://127.0.0.1:{server.server_port}/health").json()["version"]==VERSION
            for w,h in ((1024,720),(1180,820),(1366,768),(820,1180),(390,844),(800,400)):
                page.set_viewport_size({"width":w,"height":h});page.wait_for_timeout(300)
                m=page.evaluate("""() => {
                  const rect=s=>document.querySelector(s).getBoundingClientRect();
                  const lane=document.querySelector('#sports-upcoming .carousel-group');
                  return {canvas:{right:rect('#dashboard').right,bottom:rect('#dashboard').bottom},
                    flightBottom:rect('#flight-panel').bottom,sportsTop:rect('#sports-panel').top,
                    cardWidth:rect('#sports-upcoming .game').width,cardHeight:rect('#sports-upcoming .game').height,
                    rows:getComputedStyle(lane).gridTemplateRows.split(' ').length,
                    sportWidth:rect('#sports-upcoming').width,newsHeight:rect('#headlines').height};
                }""")
                print(f"{w}x{h}: {json.dumps(m)}",flush=True)
                assert m["canvas"]["right"]<=w+2 and m["canvas"]["bottom"]<=h+2,(w,h,m)
                assert m["flightBottom"]<=m["sportsTop"]+1,(w,h,m)
                assert m["cardHeight"]<150 and m["cardWidth"]<215,(w,h,m)
                assert m["newsHeight"]>0,(w,h,m)
                if w>=1024:
                    assert m["rows"]==2,(w,h,m)
                    assert m["sportWidth"]/m["cardWidth"]>=2.4,(w,h,m)
            page.set_viewport_size({"width":1024,"height":720});page.wait_for_timeout(300)
            track=page.locator("#sports-upcoming .carousel-track")
            start=track.evaluate("e=>getComputedStyle(e).transform")
            page.wait_for_timeout(500)
            assert track.evaluate("e=>getComputedStyle(e).transform")!=start
            if "DAYLIGHT_SCREENSHOT" in os.environ:
                page.screenshot(path=os.environ["DAYLIGHT_SCREENSHOT"])
            assert not errors,errors
            browser.close()
            print("PASS: Chromium responsive layout, compact two-row sports, logo loads, flight position, News, website icon and continuous movement")
    finally:
        server.shutdown();server.server_close()

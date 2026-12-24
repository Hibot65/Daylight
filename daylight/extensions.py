"""Optional public data integrations; preferences stay in local SQLite."""
import math
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import quote

POPULAR = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "TSLA", "META"]
SYMBOL = re.compile(r"[A-Z0-9^][A-Z0-9.^=-]{0,14}\Z")
FLIGHT = re.compile(r"[A-Z0-9]{2,3}[0-9]{1,5}[A-Z]?\Z")
AIRPORT = re.compile(r"[A-Z]{3,4}\Z")
CALLSIGN = re.compile(r"[A-Z0-9]{2,10}\Z")
def request(*args, **kwargs):
    from feeds import request as provider_request
    return provider_request(*args, **kwargs)

def shabbat_friday(location, now):
    today = datetime.fromtimestamp(now, ZoneInfo(location["timezone"])).date()
    return today + timedelta(days=(4-today.weekday()) % 7 if today.weekday()!=5 else -1)

def candle_minutes(location, setting):
    if setting != "auto": return int(setting)
    name = location["name"].lower()
    if name.startswith("jerusalem"): return 40
    if name.startswith(("haifa", "zikhron yaakov", "zichron yaakov")): return 30
    return 20 if location["timezone"] == "Asia/Jerusalem" else 18

def shabbat(location, candle, havdalah, friday):
    params={"cfg":"json","geo":"pos","latitude":location["latitude"],
            "longitude":location["longitude"],"tzid":location["timezone"],
            "b":candle_minutes(location,candle),"leyning":"off",
            "gy":friday.year,"gm":friday.month,"gd":friday.day}
    if location["timezone"]=="Asia/Jerusalem": params["i"]="on"
    if havdalah=="nightfall": params["M"]="on"
    else: params["m"]=int(havdalah)
    raw=request("https://www.hebcal.com/shabbat",params)
    sat=friday+timedelta(days=1)
    result={"location":location["name"],"timezone":location["timezone"],"friday":str(friday),"candle":None,"havdalah":None,"parasha":None,
            "candle_minutes":params["b"],"havdalah_rule":havdalah}
    for item in raw["items"]:
        d=item.get("date",""); cat=item.get("category")
        if cat=="candles" and d.startswith(str(friday)) and "T" in d: result["candle"]=d
        if cat=="havdalah" and d.startswith(str(sat)) and "T" in d: result["havdalah"]=d
        if cat=="parashat" and d==str(sat): result["parasha"]=item.get("title")
    if not result["candle"] or not result["havdalah"]: raise ValueError("Missing Shabbat times")
    return result

def number(n): return type(n) in (int,float) and math.isfinite(n)

def stock(symbol):
    raw=request("https://query1.finance.yahoo.com/v8/finance/chart/"+quote(symbol,safe=""),{"range":"5d","interval":"1d"})
    result=raw["chart"]["result"][0]
    meta=result["meta"]; price=meta.get("regularMarketPrice"); ts=meta.get("regularMarketTime")
    if not number(price) or not number(ts) or price<=0: raise ValueError("Missing quote")
    try: tz=ZoneInfo(meta.get("exchangeTimezoneName","America/New_York"))
    except Exception: tz=ZoneInfo("America/New_York")
    day=datetime.fromtimestamp(ts,tz).date()
    closes=result.get("indicators",{}).get("quote",[{}])[0].get("close",[])
    earlier=[(t,c) for t,c in zip(result.get("timestamp",[]),closes) if number(t) and number(c) and c>0 and datetime.fromtimestamp(t,tz).date()<day]
    prev=max(earlier)[1] if earlier else None
    return {"symbol":symbol,"name":str(meta.get("shortName") or meta.get("longName") or "")[:100],"price":price,"currency":meta.get("currency",""),"timestamp":ts,
            "change":(price-prev)/prev*100 if prev else None}

def route_lookup(flight):
    raw=request("https://api.adsbdb.com/v0/callsign/"+flight)
    route=raw["response"]["flightroute"]
    dest=route["destination"]; origin=route["origin"]
    return {"origin":origin.get("iata_code") or origin["icao_code"],
            "destination":dest.get("iata_code") or dest["icao_code"],
            "callsign":route.get("callsign_icao") or "",
            "destination_lat":dest.get("latitude"),"destination_lon":dest.get("longitude")}

def flight_time(value, zone):
    dt=datetime.strptime(value,"%Y-%m-%dT%H:%M")
    aware=dt.replace(tzinfo=ZoneInfo(zone))
    if datetime.fromtimestamp(aware.timestamp(),aware.tzinfo).replace(tzinfo=None)!=dt:
        raise ValueError("Choose a valid local flight time.")
    if dt.replace(tzinfo=aware.tzinfo,fold=1).utcoffset()!=aware.utcoffset():
        raise ValueError("Ambiguous local flight time; enter UTC instead.")
    return aware.timestamp()

def window(f):
    return flight_time(f["departure"],f["departure_zone"]),flight_time(f["arrival"],f["arrival_zone"])

def flight_key(f):
    # Isolate sightings of different dates, even with the same flight number.
    import json
    return "flight:"+json.dumps(f,sort_keys=True,separators=(",",":"))

def flight_active(f, now):
    return bool(f and now<window(f)[1]+12*3600)

def track(f):
    raw=request("https://api.adsb.lol/v2/callsign/"+f["callsign"])
    aircraft=raw.get("ac")
    if not isinstance(aircraft,list): raise ValueError("Missing aircraft list")
    now=datetime.now(timezone.utc).timestamp()
    departure,arrival=window(f)
    for a in aircraft:
        if str(a.get("flight","")).strip().upper()!=f["callsign"] or not number(a.get("seen")) or not 0<=a["seen"]<=120: continue
        alt=a.get("alt_baro")
        ground=alt=="ground"
        if not ground and not number(alt): continue
        if ground and number(a.get("lat")) and number(a.get("lon")) and number(a.get("seen_pos")) and a["seen_pos"]<=120 and f.get("destination_lat") is not None and departure+1800<now and arrival-7200<now:
            # A ground sighting near the destination is evidence, not airline confirmation.
            lat,lon=map(math.radians,(a["lat"],a["lon"]))
            dlat,dlon=math.radians(f["destination_lat"])-lat,math.radians(f["destination_lon"])-lon
            h=math.sin(dlat/2)**2+math.cos(lat)*math.cos(lat+dlat)*math.sin(dlon/2)**2
            if 6371*2*math.asin(min(1,math.sqrt(h)))<5:
                return {"status":"ground_near_destination","timestamp":now}
        if ground: return {"status":"ground","timestamp":now}
        return {"status":"airborne","altitude":alt,"timestamp":now}
    return {"status":"not_seen","timestamp":now}

# Public flight identifiers only. Passenger names never enter provider calls.
FLIGHT_INTERVAL=1800
ARRIVAL_HOLD=4*3600
def status_key(f, keyed):
    return "flight-status:"+("aero:" if keyed else "adsb:")+f["number"]+":"+f["date"]

def flight_day(f, zone, now, data=None):
    from datetime import date
    # When available use the departure airport's offset from scheduledTime.local.
    local=(data or {}).get("departure",{}).get("scheduled","")
    try:
        tz=datetime.fromisoformat(local.replace("Z","+00:00")).tzinfo or ZoneInfo(zone)
    except (ValueError,TypeError,AttributeError): tz=ZoneInfo(zone)
    days=(datetime.fromtimestamp(now,tz).date()-date.fromisoformat(f["date"])).days
    return days

def movement(m):
    airport=m.get("airport") or {}
    def ts(field):
        value=(m.get(field) or {}).get("local")
        if not isinstance(value,str): return ""
        try: datetime.fromisoformat(value.replace("Z","+00:00"))
        except ValueError: return ""
        return value
    return {"airport":str(airport.get("iata") or airport.get("icao") or "—")[:4],
            "city":str(airport.get("municipalityName") or airport.get("shortName") or airport.get("name") or "")[:80],
            "scheduled":ts("scheduledTime"),"revised":ts("revisedTime"),"runway":ts("runwayTime")}

def parse_flight_status(raw, flight_date):
    if not isinstance(raw,list): raise ValueError("Unexpected flight response")
    matches=[]
    for row in raw:
        dep=movement(row.get("departure") or {}); arr=movement(row.get("arrival") or {})
        if dep["scheduled"] and not dep["scheduled"].startswith(flight_date): continue
        matches.append({"source":"AeroDataBox","status":str(row.get("status") or "Unknown")[:40],
                        "airline":str((row.get("airline") or {}).get("name",""))[:80],
                        "departure":dep,"arrival":arr})
    if len(matches)!=1:
        return {"source":"AeroDataBox","status":"Ambiguous" if matches else "NotFound"}
    return matches[0]

def live_flight(number, day, key):
    raw=request("https://aerodatabox.p.rapidapi.com/flights/number/"+quote(number,safe="")+"/"+day,
                {"dateLocalRole":"Departure","withLocation":"false","withFlightPlan":"false"},
                extra_headers={"X-RapidAPI-Key":key,"X-RapidAPI-Host":"aerodatabox.p.rapidapi.com"})
    return parse_flight_status(raw,day)

def flight_preview(flight_number):
    route=route_lookup(flight_number)
    return {"source":"ADSBdb","status":"RouteOnly",
      "departure":{"airport":route["origin"]},"arrival":{"airport":route["destination"]}}

def free_flight(flight_number):
    route=route_lookup(flight_number)
    result={"source":"ADSBdb / adsb.lol","status":"RouteOnly",
      "departure":{"airport":route["origin"]},"arrival":{"airport":route["destination"]}}
    callsign=route.get("callsign","")
    if not CALLSIGN.fullmatch(callsign): return result
    raw=request("https://api.adsb.lol/v2/callsign/"+callsign)
    for a in raw.get("ac",[]):
        if str(a.get("flight","")).strip().upper()!=callsign or not number(a.get("seen")) or not 0<=a["seen"]<=120: continue
        if a.get("alt_baro")=="ground": result["status"]="GroundSighting"
        elif number(a.get("alt_baro")): result["status"]="AirborneSighting"
        break
    return result

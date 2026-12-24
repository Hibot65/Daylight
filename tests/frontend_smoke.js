"use strict";
// Dependency-free DOM/Fetch simulation; not a rendered browser test.
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const defaults={city:"New York",timezone:"America/New_York",theme:"after-hours",hour_format:"12",units:"F",layout:"adaptive",location:{name:"New York",latitude:40.7,longitude:-74,timezone:"America/New_York"},teams:[],sports_leagues:[],news_regions:["US","Israel","World"],stocks:["SPY","NVDA"],shabbat_enabled:true,candle_minutes:"auto",havdalah_rule:"nightfall",flight:null,flights:[],flight_api_key:"",stock_refresh_seconds:60,market_speed:45,news_speed:18,sports_speed:22,weather_seconds:12};
let stored={...defaults};
const now=Date.parse("2026-12-24T17:00:00Z")/1000;
const game={id:"1",league:"NBA",start:now+900,state:"pre",detail:"Scheduled",teams:[{key:"NBA:NY",name:"Knicks",score:112},{key:"NBA:BOS",name:"Celtics",score:104}]};
const feed={weather:{status:"fresh",data:{location:"New York",units:"F",current:{temperature_2m:42,weather_code:2,wind_speed_10m:10,relative_humidity_2m:60,is_day:1},days:Array.from({length:5},(_,i)=>({time:"2026-12-"+(21+i),weather_code:0,temperature_2m_max:45,temperature_2m_min:32,sunrise:"2026-12-21T07:30",sunset:"2026-12-21T16:30"}))}},news:{sections:[{status:"fresh"}],items:[{region:"US",source:"BBC News",title:"Test headline",summary:"Test factual summary."}]},sports:{leagues:[{league:"NBA",status:"fresh"}],live:[],upcoming:[game,{...game,id:"2",start:now+86400}],recent:[{...game,start:now-86400,state:"post",recap:"Knicks beat Celtics by 8 points."}]}};
feed.stocks=[{symbol:"SPY",status:"fresh",data:{price:500,currency:"USD",timestamp:now,change:0.8}}];
feed.shabbat={status:"fresh",data:{location:"New York",candle:"2026-12-25T16:12:00-05:00",havdalah:"2026-12-26T17:24:00-05:00",parasha:"Parashat Vayechi",candle_minutes:18,havdalah_rule:"nightfall"}};
feed.flight={number:"LY001",origin:"TLV",destination:"JFK",scheduled_departure:now+3600,scheduled_arrival:now+43200,departure_zone:"Asia/Jerusalem",arrival_zone:"America/New_York",tracking:null};
feed.flights=[{number:"LY001",date:"2026-12-21",passenger:"Mom",entry:{status:"fresh",updated:now,data:{source:"AeroDataBox",status:"EnRoute",airline:"EL AL",departure:{airport:"TLV",scheduled:new Date((now-3600)*1000).toISOString(),runway:new Date((now-1800)*1000).toISOString()},arrival:{airport:"JFK",scheduled:new Date((now+1800)*1000).toISOString(),revised:new Date((now+3600)*1000).toISOString()}}}}];
feed.news.items.push({region:"Israel",source:"Fixture",title:"Second headline",summary:"Second factual summary."});
const catalog=[{key:"NBA:NY",name:"New York Knicks",abbr:"NY",league:"NBA"},{key:"NBA:BOS",name:"Boston Celtics",abbr:"BOS",league:"NBA"}];
class Fake {
  constructor(){this.textContent="";this.value="";this.disabled=true;this.children=[];this.dataset={};this.style={};this.scrollHeight=1000;this.clientWidth=500;this.clientHeight=300;}
  get offsetHeight(){return this.className==="carousel-group"?this.children.length*120:240;}
  get offsetWidth(){return this.className==="carousel-group"?this.children.length*140:140;}
  addEventListener(n,fn){this[n]=fn;}replaceChildren(...items){this.children=items;}append(...items){this.children.push(...items);}
  animate(frames,options){this.animation={frames,options,currentTime:0,cancel:()=>{this.animation=null;}};return this.animation;}getAnimations(){return this.animation?[this.animation]:[];}
  focus(){}setAttribute(){}showModal(){this.open=true;}close(){this.open=false;}getBoundingClientRect(){return{height:this.scrollHeight};}
}
function context(mode){
  const elements=new Map(),intervals=[],regions=["US","Israel","World","Business","Technology"].map(value=>Object.assign(new Fake(),{value}));
  const get=id=>{if(!elements.has(id))elements.set(id,Object.assign(new Fake(),{id}));return elements.get(id);};
  const document={documentElement:new Fake(),querySelectorAll:selector=>{if(selector==='input[name="region"]')return regions;const items=[];const walk=e=>{if(e.className?.split(" ").includes(selector.slice(1)))items.push(e);for(const child of e.children)walk(child);};for(const e of elements.values())walk(e);return items;},querySelector:s=>get(s.slice(1)),getElementById:get,createElement:()=>new Fake(),addEventListener(){}};
  let offline=false;
  const fetch=async(url,options={})=>{
    if(offline)throw Error("offline");
    if(mode==="display"){assert.equal(url,"api/display");return{ok:true,json:async()=>({...stored,...feed})};}
    if(url==="api/status")return{ok:true,json:async()=>[{name:"Weather",status:"unavailable",error:"DNS lookup failed"}]};
    if(url==="api/refresh"||url==="api/flight-refresh"){assert.equal(options.headers["X-Daylight-CSRF"],"test-token");assert.equal(options.body,"{}");return{ok:true,json:async()=>({status:"queued"})};}
    if(url==="api/teams")return{ok:true,json:async()=>catalog};
    if(url.startsWith("api/locations"))return{ok:true,json:async()=>[defaults.location]};
    if(url==="api/watchlist"){assert.equal(options.headers["X-Daylight-CSRF"],"test-token");const patch=JSON.parse(options.body);stored={...stored,...patch};return{ok:true,json:async()=>patch};}
    assert.equal(url,"api/settings");
    if(options.method==="POST"){assert.equal(options.headers["X-Daylight-CSRF"],"test-token");stored=JSON.parse(options.body);return{ok:true,json:async()=>stored};}
    return{ok:true,json:async()=>({preferences:stored,csrf:"test-token"})};
  };
  let clock=now*1000;
  class TestDate extends Date {constructor(...args){super(...(args.length?args:[clock]));}static now(){return clock;}}
  const sandbox={document,window:{innerWidth:1280,innerHeight:720,addEventListener(){}},fetch,Intl,Date:TestDate,AbortController,setTimeout:(fn,ms)=>{if(ms===15000){fn();return 0;}return setTimeout(fn,ms);},clearTimeout,setInterval:(fn,ms)=>intervals.push({fn,ms})};
  vm.createContext(sandbox);vm.runInContext(fs.readFileSync(path.join(__dirname,"../daylight/web",mode+".js"),"utf8"),sandbox);
  return{get,document,intervals,advance:ms=>{clock+=ms;},offline:()=>{offline=true}};
}
const drain=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  const display=context("display");await drain();
  assert.equal(display.document.documentElement.dataset.panel,"both");
  const canvas=display.get("dashboard"),scale=Number(canvas.style.transform.match(/scale\(([^)]+)\)/)[1]);
  assert.ok(scale<1 && scale*canvas.scrollHeight<=720);
  assert.match(display.get("clock").textContent,/^\d{1,2}:\d{2}$/);
  assert.equal(display.get("weather-temp").textContent,"42°F");
  assert.equal(display.get("forecast").children.length,5);
  const track=display.get("headlines").children[0];
  assert.equal(track.children.length,2);
  assert.equal(track.children[0].children[0].children[1].textContent,"Test headline");
  assert.equal(track.children[0].children[1].children[1].textContent,"Second headline");
  assert.equal(track.dataset.running,"yes");
  assert.equal(display.get("sports-upcoming").children[0].children.length,2);
  assert.equal(display.get("sports-upcoming").children[0].className,"carousel-track horizontal");
  const sportsTrack=display.get("sports-upcoming").children[0];assert.equal(sportsTrack.dataset.running,"yes");assert.ok(parseFloat(sportsTrack.style.animationDuration)>0);assert.equal(sportsTrack.animation,undefined);
  const countdown=sportsTrack.children[0].children[0].children[0].children[1];
  assert.equal(countdown.textContent,"Starts in 15 min");
  assert.match(sportsTrack.children[0].children[1].children[0].children[1].textContent,/Fri/);
  display.advance(60000);display.intervals.find(i=>i.ms===1000).fn();
  assert.equal(countdown.textContent,"Starts in 14 min");
  assert.equal(display.get("sports-upcoming").children[0],sportsTrack);
  display.advance(-60000);display.intervals.find(i=>i.ms===1000).fn();
  const firstGame=sportsTrack.children[0].children[0];
  const logo=firstGame.children[1].children[0].children[0].children[1];
  assert.equal(logo.src,"api/team-logo/NBA/NY.png");
  assert.equal(logo.hidden,true);
  logo.load();assert.equal(logo.hidden,false);
  logo.error();assert.equal(logo.hidden,true);
  assert.equal(firstGame.children[1].children[0].children[0].children[0].textContent,"NY");
  feed.sports.upcoming.push({...game,id:"3"},{...game,id:"4"},{...game,id:"5"});
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(display.get("sports-upcoming").dataset.rows,"2");
  assert.equal(display.get("sports-upcoming").children[0].dataset.running,"yes");
  assert.equal(display.get("sports-recent").children[0].className,"game");
  assert.equal(display.get("sports-live").children[0].textContent,"No live games");
  assert.equal(display.get("market-quotes").children[0].children.length,2);
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(display.get("headlines").children[0],track);
  assert.equal(display.get("market-panel").hidden,false);
  assert.equal(display.get("flight-panel").hidden,false);
  assert.equal(display.get("shabbat-panel").hidden,false);
  assert.match(display.get("flight-content").children[0].children[0].textContent,/Mom · LY001/);
  const flightCard=()=>display.get("flight-content").children[0];
  const statusLabel=()=>flightCard().children.at(-1).children[0].textContent;
  assert.equal(statusLabel(),"In flight");
  const flightProgress=()=>flightCard().children[1];
  const flightPlane=()=>flightProgress().children[1].children[1];
  assert.equal(flightProgress().className,"flight-progress");
  assert.deepEqual(flightProgress().children[0].children.map(x=>x.textContent),["TLV","JFK"]);
  assert.ok(parseFloat(flightPlane().style.left)>32&&parseFloat(flightPlane().style.left)<35);
  assert.match(flightProgress().children[2].children[0].textContent,/Est. .* remaining/);
  display.advance(60000);await display.intervals.find(i=>i.ms===15000).fn();
  assert.ok(parseFloat(flightPlane().style.left)>34);
  display.advance(3600000);await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(flightPlane().style.left,"99%");
  assert.match(flightProgress().children[2].children[0].textContent,/ETA passed/);
  feed.flights[0].entry.data.status="Arrived";
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(statusLabel(),"Arrived");assert.equal(flightPlane().style.left,"100%");
  assert.match(flightProgress().children[2].children[0].textContent,/arrival confirmed/);
  assert.match(flightCard().children[3].textContent,/Revised/);
  assert.match(flightCard().children.at(-1).children[1].textContent,/AeroDataBox.*Updated/);
  display.advance(-3660000);
  feed.flights[0].entry.data.status="Delayed";
  feed.flights[0].entry.status="stale";
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(statusLabel(),"Delayed");
  assert.equal(flightPlane().style.left,"0%");
  assert.match(flightCard().children.at(-1).children[1].textContent,/Last known/);
  feed.flights[0].entry={status:"unavailable",data:null};
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(statusLabel(),"Flight status unavailable");
  const savedFlights=feed.flights,legacyFlight=feed.flight,savedShabbat=feed.shabbat;
  feed.flights=[];feed.flight=null;feed.shabbat=null;
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(display.get("flight-panel").hidden,false);
  assert.equal(display.get("shabbat-panel").hidden,true);
  assert.equal(flightCard().className,"flight-idle");
  assert.equal(flightCard().children[0].children[0].textContent,"All quiet on the runway.");
  assert.match(flightCard().children[0].children[1].textContent,/No active tracked flights/);
  assert.equal(flightCard().children[1].children[0].className,"flight-idle-plane");
  feed.flight=legacyFlight;
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(display.get("flight-panel").hidden,false);
  assert.notEqual(flightCard().className,"flight-idle");
  feed.flights=savedFlights;feed.shabbat=savedShabbat;
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(statusLabel(),"Flight status unavailable");
  display.advance(12000);display.intervals.find(i=>i.ms===1000).fn();
  assert.equal(display.get("forecast").hidden,false);
  assert.equal(display.get("weather-current").hidden,false);

  assert.equal(display.get("alerts").hidden,false);
  assert.match(display.get("alerts").children[0].textContent,/starts in 15 min/);
  const settings=context("settings");await drain();assert.equal(settings.get("save").disabled,false);
  assert.equal(settings.get("sync-all").disabled,false);
  assert.match(settings.get("provider-status").children[0].children[1].textContent,/DNS lookup failed/);
  await settings.get("sync-all").click();assert.match(settings.get("sync-message").textContent,/queued/);
  await settings.get("sync-flights").click();assert.match(settings.get("flight-sync-message").textContent,/queued/);
  settings.get("team-search").value="ny knicks";settings.get("team-search").input();
  assert.equal(settings.get("team-results").children.length,1);
  settings.get("team-results").children[0].click();
  assert.match(settings.get("followed-teams").children[0].textContent,/Knicks/);
  settings.get("city").value="Jerusalem";settings.get("timezone").value="Asia/Jerusalem";
  settings.get("theme").value="morning-paper";settings.get("hour_format").value="24";
  settings.get("league-NFL").checked=true;settings.get("league-NHL").checked=true;
  settings.get("tab-markets").click();assert.equal(settings.get("section-markets").hidden,false);assert.equal(settings.get("section-flights").hidden,true);
  settings.get("new-stock").value="VOO, IREN";await settings.get("add-stock").click();
  assert.deepEqual(stored.stocks,["SPY","NVDA","VOO","IREN"]);
  assert.equal(stored.city,"New York"); // unrelated unsaved changes are not committed
  settings.get("havdalah_rule").value="72";
  settings.get("news_speed").value="25";settings.get("market_speed").value="60";settings.get("stock_refresh_seconds").value="120";
  settings.get("new-flight-number").value="LY001";settings.get("add-flight").click();
  assert.equal(settings.get("flight-dialog").open,true);
  settings.get("new-flight-date").value="2026-12-23";settings.get("flight-next").click();
  settings.get("new-flight-passenger").value="Mom";await settings.get("flight-next").click();
  assert.deepEqual(stored.flights,[{number:"LY001",date:"2026-12-23",passenger:"Mom"}]);
  assert.equal(settings.get("flight-dialog").open,false);
  await settings.get("preferences").submit({preventDefault(){}});
  assert.match(settings.get("status").textContent,/Saved/);assert.deepEqual(stored.teams,["NBA:NY"]);assert.deepEqual(stored.sports_leagues,["NFL","NHL"]);assert.deepEqual(stored.stocks,["SPY","NVDA","VOO","IREN"]);assert.equal(stored.havdalah_rule,"72");assert.equal(stored.news_speed,25);assert.equal(stored.market_speed,60);assert.equal(stored.stock_refresh_seconds,120);assert.deepEqual(stored.flights,[{number:"LY001",date:"2026-12-23",passenger:"Mom"}]);
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(display.get("city").textContent,"Jerusalem");assert.equal(display.get("period").textContent,"");
  assert.equal(display.document.documentElement.dataset.theme,"morning-paper");
  display.offline();await display.intervals.find(i=>i.ms===15000).fn();
  assert.match(display.get("connection").textContent,/Offline/);assert.equal(display.get("weather-temp").textContent,"42°F");
  console.log("PASS: JS clock, forecast, headlines, alert, live update, team search/save, theme, offline retention");
})().catch(e=>{console.error(e);process.exitCode=1});

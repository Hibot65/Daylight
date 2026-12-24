"use strict";
const get=id=>document.getElementById(id);
let preferences=null,clockFormat,dateFormat,zoneFormat;
let lastAlertTime=0,lastCountdownMinute=-1,compact=false;
let gameDayFormat;
const carousels=new Map();
function layoutState(){
  const layout=preferences?.layout||"adaptive";
  compact=window.innerWidth<650||(layout==="portrait")||(layout==="adaptive"&&window.innerWidth<900&&window.innerHeight>window.innerWidth);
  document.documentElement.dataset.compact=compact?"yes":"no";
  document.documentElement.dataset.panel="both";
}
// Fit the complete dashboard, without scrolling or hiding sections. Larger
// intrinsic width at smaller scales allows text to reflow before scaling.
function fitViewport(){
  const canvas=get("dashboard");
  if(!canvas?.style||!canvas.getBoundingClientRect)return;
  const w=Math.max(1,Math.floor(Math.min(window.innerWidth,window.visualViewport?.width||window.innerWidth)));
  const h=Math.max(1,Math.floor(Math.min(window.innerHeight,window.visualViewport?.height||window.innerHeight)));
  canvas.style.transform="none";
  canvas.style.minHeight="0";
  const measure=scale=>{
    canvas.style.width=(w/scale)+"px";
    // scrollHeight includes overflow that would otherwise be clipped.
    const height=Math.max(canvas.scrollHeight,canvas.getBoundingClientRect().height);
    return height*scale;
  };
  let scale=1;
  if(measure(1)>h){
    let lo=.05,hi=1;
    for(let i=0;i<12;i++){
      const mid=(lo+hi)/2;
      if(measure(mid)<=h-1)lo=mid;else hi=mid;
    }
    scale=lo;
    const measured=measure(scale);
    if(measured>h)scale*=h/measured;
  }
  // Keep the final measured width; do not reflow again after the last fit test.
  canvas.style.minHeight=(h/scale)+"px";
  canvas.style.transform="scale("+scale+")";
  layoutCarousels();
}
function element(tag,text,cls){
  const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;
}
function tick(){
  if(!preferences)return;
  const now=new Date(),parts=clockFormat.formatToParts(now);
  updateCountdowns(now.getTime()/1000);
  const part=t=>parts.find(p=>p.type===t)?.value||"";
  get("clock").textContent=part("hour")+":"+part("minute");
  get("period").textContent=part("dayPeriod");
  get("date").textContent=dateFormat.format(now);
  get("zone").textContent=zoneFormat.formatToParts(now).find(p=>p.type==="timeZoneName")?.value||preferences.timezone;
  if(Date.now()-lastAlertTime>10000){renderAlerts();fitViewport();lastAlertTime=Date.now();}
}
function weatherInfo(code,night=false){
  if(code===null||code===undefined)return ["—","Conditions unavailable"];
  if(code===0)return [night?"☾":"☀","Clear"];
  if(code<=2)return [night?"☾":"⛅","Partly cloudy"];
  if(code===3)return ["☁","Cloudy"];
  if(code<=48)return ["≋","Fog"];
  if(code<=57)return ["☂","Drizzle"];
  if(code<=67)return ["☂","Rain"];
  if(code<=77)return ["❄","Snow"];
  if(code<=82)return ["☔","Rain showers"];
  if(code<=86)return ["❄","Snow showers"];
  return ["ϟ","Thunderstorms"];
}
const round=n=>Number.isFinite(n)?Math.round(n):"—";
const temperature=n=>Number.isFinite(n)?Math.round(n)+"°":"—";
function localWallTime(value){
  const m=String(value||"").match(/[T ](\d\d):(\d\d)/);if(!m)return "—";
  const h=Number(m[1]);return preferences.hour_format==="24"?m[1]+":"+m[2]:(h%12||12)+":"+m[2]+" "+(h>=12?"PM":"AM");
}
function weatherDate(day){const d=new Date(day+"T12:00:00Z");return Number.isFinite(d.getTime())?new Intl.DateTimeFormat("en-US",{weekday:"short",timeZone:"UTC"}).format(d):"—";}
function metric(label,value){const item=element("div",undefined,"metric");item.append(element("span",label,"muted"),element("strong",value));return item;}
function sectionsStatus(entries){
  if(!entries.length)return "";
  if(entries.every(e=>e.status==="fresh"))return "";
  return entries.some(e=>e.status==="stale")?"Some data may be outdated":entries.some(e=>e.status==="unavailable")?"Some sources unavailable":"Updating…";
}
function renderWeather(){
  const w=preferences.weather||{},data=w.data,forecast=get("forecast"),details=get("weather-details");
  forecast.replaceChildren();details.replaceChildren();
  forecast.hidden=!data;get("weather-current").hidden=false;
  get("weather-page").textContent="Weather · five-day outlook · High / low";
  if(!data){
    get("weather-temp").textContent="—";get("weather-icon").textContent="";get("weather-location").textContent="";
    get("weather-condition").textContent=w.status==="configure"?"Set a weather city in settings":w.status==="unavailable"?"Weather unavailable · see settings":"Fetching weather…";
    get("weather-status").textContent=w.error||"";return;
  }
  const current=data.current, today=data.days[0], [icon,condition]=weatherInfo(current.weather_code,current.is_day===0);
  get("weather-temp").textContent=temperature(current.temperature_2m)+(Number.isFinite(current.temperature_2m)?data.units:"");
  get("weather-icon").textContent=icon;get("weather-condition").textContent=condition;get("weather-location").textContent=data.location;
  get("weather-status").textContent=w.status==="stale"?"Last known forecast · may be outdated":"";
  details.append(metric("Wind",round(current.wind_speed_10m)+" "+(data.units==="F"?"mph":"km/h")),
    metric("Humidity",round(current.relative_humidity_2m)+"%"),
    metric("Sunrise",localWallTime(today.sunrise)),metric("Sunset",localWallTime(today.sunset)));
  for(const [i,d] of data.days.entries()){
    const [symbol,label]=weatherInfo(d.weather_code);
    const card=element("div",undefined,"forecast-day");card.append(element("span",i===0?"Today":weatherDate(d.time),"muted"),element("span",symbol,"forecast-icon"),element("span",label,"forecast-label"),element("strong",temperature(d.temperature_2m_max)+" / "+temperature(d.temperature_2m_min)));forecast.append(card);
  }
}
// Duplicate equal-size tracks for seamless wrap. Reuse them on unchanged polling
// responses; when data changes, keep the approximate travelled distance.
function scrollCarousel(id,items,speed,direction,make,empty){
  const target=get(id);
  const signature=JSON.stringify([items,speed,empty,preferences.timezone,preferences.hour_format]);
  const prior=carousels.get(id);
  if(prior?.signature===signature)return;
  const state={target,items,speed,direction,make,empty,signature,repeat:1,offset:0};
  if(prior){
    const anim=prior.track?.getAnimations?.()[0];
    if(anim&&Number.isFinite(anim.currentTime)&&prior.length)
      state.offset=((anim.currentTime/1000*prior.speed+(prior.offset||0))%prior.length+prior.length)%prior.length;
  }
  carousels.set(id,state);buildCarousel(state,1);
}
function buildCarousel(state,repeat){
  const {target,items,make,direction,empty}=state;
  target.replaceChildren();
  state.repeat=repeat;state.track=null;
  if(!items.length){target.append(element("p",empty,"muted empty"));return;}
  const track=element("div",undefined,"carousel-track "+direction);
  const group=()=>{const g=element("div",undefined,"carousel-group");
    for(let i=0;i<repeat;i++)for(const item of items)g.append(make(item));
    return g;};
  const first=group(),second=group();second.setAttribute("aria-hidden","true");
  track.append(first,second);target.append(track);
  state.track=track;state.first=first;
}
function layoutCarousels(){
  for(const state of carousels.values()){
    if(!state.track)continue;
    const horizontal=state.direction==="horizontal", measure=e=>horizontal?e.offsetWidth:e.offsetHeight;
    let length=measure(state.first), visible=horizontal?state.target.clientWidth:state.target.clientHeight;
    if(!length||!visible)continue;
    const needed=Math.min(30,Math.max(1,Math.ceil(visible/(length/state.repeat))));
    if(needed>state.repeat){
      const anim=state.track.getAnimations?.()[0];
      if(anim&&Number.isFinite(anim.currentTime)&&state.length)state.offset=(anim.currentTime/1000*state.speed+state.offset)%state.length;
      buildCarousel(state,needed);length=measure(state.first);
    }
    const duration=Math.max(1,length/state.speed);
    // Do not touch the animation on a routine refresh unless its geometry changed.
    if(state.length!==length||state.track.style.animationDuration!==duration+"s"){
      state.length=length;state.offset=(state.offset||0)%length;
      state.track.style.animationDuration=duration+"s";
      state.track.style.animationDelay=(-state.offset/state.speed)+"s";
      state.track.dataset.running="yes";
    }
  }
}
function renderNews(){
  const n=preferences.news||{items:[],sections:[]};
  get("news-status").textContent=sectionsStatus(n.sections);
  scrollCarousel("headlines",n.items,preferences.news_speed||18,"vertical",item=>{
    const entry=element("article",undefined,"headline");
    entry.append(element("div",item.region+" · "+item.source,"source"),element("h3",item.title),element("p",item.summary,"summary"));return entry;
  },n.sections.length?"No recent headlines available.":"Choose news regions in settings.");
}
function gameTime(g){
  return new Intl.DateTimeFormat("en-US",{timeZone:preferences.timezone,weekday:"short",hour:"numeric",minute:"2-digit",hourCycle:preferences.hour_format==="24"?"h23":"h12"}).format(new Date(g.start*1000));
}
function upcomingLabel(start,now=Date.now()/1000){
  const startDate=new Date(start*1000),today=new Date(now*1000);
  if(gameDayFormat.format(startDate)===gameDayFormat.format(today)){
    const minutes=Math.ceil((start-now)/60);
    return minutes>0?"Starts in "+minutes+" min":now-start<60?"Starting now":"Awaiting start update";
  }
  return gameTime({start});
}
function updateCountdowns(now=Date.now()/1000){
  const minute=Math.floor(now/60);
  if(!gameDayFormat||minute===lastCountdownMinute)return;
  lastCountdownMinute=minute;
  for(const item of document.querySelectorAll(".game-countdown")){
    const start=Number(item.dataset.start);
    if(Number.isFinite(start))item.textContent=upcomingLabel(start,now);
  }
}
// Only validated local catalog keys are ever used in logo URLs. The team
// name and abbreviation are always available, including offline.
function teamMark(team){
  const mark=element("span",undefined,"team-mark");
  mark.setAttribute("aria-hidden","true");
  const key=String(team.key||"").match(/^(NBA|NFL|MLB|NHL):([A-Z0-9]{1,5})$/);
  const initials=key?key[2]:String(team.name||"?").slice(0,3).toUpperCase();
  const fallback=element("span",initials,"team-abbr");mark.append(fallback);
  if(key){
    const img=element("img",undefined,"team-logo");
    img.alt="";img.decoding="async";img.hidden=true;
    img.addEventListener("load",()=>{img.hidden=false;fallback.hidden=true;});
    img.addEventListener("error",()=>{img.hidden=true;fallback.hidden=false;});
    img.src="api/team-logo/"+key[1]+"/"+key[2]+".png";
    mark.append(img);
  }
  return mark;
}
function gameCard(g,type){
  const box=element("article",undefined,"game");const meta=element("div",undefined,"game-meta");
  const detail=element("span",type==="live"?((preferences.sports.leagues.find(l=>l.league===g.league)?.status==="fresh"?"LIVE":"LAST KNOWN")+" · "+g.detail):type==="upcoming"?upcomingLabel(g.start):"Final · "+gameTime(g),type==="live"?"live-label":type==="upcoming"?"muted game-countdown":"muted");
  if(type==="upcoming")detail.dataset.start=String(g.start);
  meta.append(element("span",g.league,"source"),detail);box.append(meta);
  for(const [index,team] of g.teams.entries()){
    const line=element("div",undefined,"score-line");
    const name=element("span",undefined,"team-name");
    name.append(teamMark(team),element("span",team.name,"team-label"));line.append(name);
    if(type!=="upcoming")line.append(element("strong",team.score===null?"—":String(team.score)));
    else if(index===1)line.append(element("span","Home","home-label"));
    box.append(line);
  }
  if(type==="recent")box.append(element("p",g.recap,"recap"));
  return box;
}
function renderSports(){
  const s=preferences.sports||{live:[],upcoming:[],recent:[],leagues:[]};
  get("sports-status").textContent=sectionsStatus(s.leagues);
  if(s.leagues.some(l=>l.schedule_status==="unavailable"||l.schedule_status==="stale"))
    get("sports-status").textContent="Schedule may be incomplete · see settings";
  get("sports-panel").dataset.live=s.live.length?"yes":"no";
  for(const [id,type,games,empty] of [
    ["sports-live","live",s.live,s.leagues.length?(s.leagues.every(l=>l.status==="fresh")?"No live games":"Waiting for live scores"):"Choose teams or leagues in settings"],
    ["sports-upcoming","upcoming",s.upcoming,s.leagues.every(l=>l.schedule_status==="fresh")?"No upcoming games":"Waiting for schedule data"],
    ["sports-recent","recent",s.recent,s.leagues.every(l=>l.schedule_status==="fresh")?"No recent results":"Waiting for results"]]){
    const rows=games.map(game=>({game,status:s.leagues.find(l=>l.league===game.league)?.status}));
    // Rows flow down then across; CSS limits them on short/tall layouts.
    // A single game is never duplicated or stretched into an empty billboard.
    get(id).dataset.rows=rows.length>=4?"2":"1";
    if(rows.length===1){
      const sig=JSON.stringify([rows,preferences.timezone,preferences.hour_format]);
      if(carousels.get(id)?.signature!==sig){
        get(id).replaceChildren(gameCard(rows[0].game,type));carousels.set(id,{signature:sig});
      }
    }else scrollCarousel(id,rows,preferences.sports_speed||22,"horizontal",row=>gameCard(row.game,type),empty);
  }
}
function renderAlerts(){
  const alert=get("alerts"),s=preferences?.sports;alert.replaceChildren();
  if(!s){alert.hidden=true;return;}
  const now=Date.now()/1000;
  const fresh=new Set(s.leagues.filter(l=>l.status==="fresh").map(l=>l.league));
  const soon=s.upcoming.filter(g=>fresh.has(g.league)&&g.start>=now&&g.start-now<=1800);
  alert.hidden=!soon.length;
  for(const g of soon.slice(0,compact?1:2)){
    const m=Math.max(1,Math.ceil((g.start-now)/60));
    alert.append(element("div",g.teams[0].name+" at "+g.teams[1].name+" · starts in "+m+" min","alert-item"));
  }
}
function formatFlightTime(value,zone){
  return new Intl.DateTimeFormat("en-US",{timeZone:zone,month:"short",day:"numeric",hour:"numeric",minute:"2-digit",hourCycle:preferences.hour_format==="24"?"h23":"h12",timeZoneName:"short"}).format(new Date(value*1000));
}
// Time-based estimate, not geographic aircraft position; only provider-confirmed
// in-flight statuses advance the plane, and only confirmed arrival reaches 100%.
function flightEpoch(value){
  if(typeof value!=="string"||!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value))return NaN;
  return Date.parse(value.replace(" ","T"))/1000;
}
function timeRemaining(seconds){
  const minutes=Math.max(1,Math.ceil(seconds/60));
  const hours=Math.floor(minutes/60),mins=minutes%60;
  return (hours?hours+"h ":"")+(mins||!hours?mins+"m":"");
}
function flightProgress(d,now=Date.now()/1000){
  const dep=d.departure||{},arr=d.arrival||{};
  const firstValid=(...values)=>values.map(flightEpoch).find(Number.isFinite);
  const start=firstValid(dep.runway,dep.revised,dep.scheduled),end=firstValid(arr.revised,arr.scheduled);
  const landed=d.status==="Arrived",active=["Departed","EnRoute","Approaching"].includes(d.status);
  const waiting=["Expected","Delayed","CheckIn","Boarding","GateClosed"].includes(d.status);
  if(!landed&&(!Number.isFinite(start)||!Number.isFinite(end)||end<=start||(!active&&!waiting)))return null;
  const fraction=landed?1:active?Math.max(0,Math.min(.99,(now-start)/(end-start))):0;
  const percent=Math.round(fraction*100);
  const label=landed?"Landed · arrival confirmed":waiting?"Awaiting departure":now>=end?"ETA passed · awaiting confirmation":"Est. "+timeRemaining(end-now).trim()+" remaining";
  const panel=element("div",undefined,"flight-progress");
  const codes=element("div",undefined,"flight-progress-codes");
  codes.append(element("strong",dep.airport||"—"),element("strong",arr.airport||"—"));
  const track=element("div",undefined,"flight-progress-track");
  const fill=element("span",undefined,"flight-progress-fill");fill.style.width=(fraction*100)+"%";
  const plane=element("span","✈︎","flight-progress-plane");plane.style.left=(fraction*100)+"%";plane.setAttribute("aria-hidden","true");
  track.append(fill,plane);track.setAttribute("aria-hidden","true");
  const info=element("div",undefined,"flight-progress-info");
  info.append(element("span",label),element("span",landed?"100%":active?"~"+percent+"%":""));
  panel.append(codes,track,info);
  return panel;
}
function renderExtras(){
  const z=preferences.shabbat, panel=get("shabbat-panel"), target=get("shabbat-content");
  panel.hidden=!z;target.replaceChildren();
  if(z){
    const d=z.data;
    if(d){
      if(d.parasha)target.append(element("strong",d.parasha,"ambient-title"));
      target.append(element("div","Fri · Candle lighting "+localWallTime(d.candle)+"   |   Sat · Havdalah "+localWallTime(d.havdalah),"ambient-times"));
      target.append(element("small",d.location+" · "+d.candle_minutes+" min before sunset · "+(d.havdalah_rule==="nightfall"?"8.5° nightfall":d.havdalah_rule+" min after sunset")+(z.status==="stale"?" · Last known":""),"muted"));
    }else target.append(element("p",z.status==="unavailable"?"Shabbat times unavailable":"Loading Shabbat times…","muted empty"));
  }
  const f=preferences.flight,fp=get("flight-panel"),ft=get("flight-content");
  const active=preferences.flights||[];
  fp.hidden=false;ft.replaceChildren();
  for(const flight of active){
    const row=element("div",undefined,"flight-card");
    const e=flight.entry||{},d=e.data||{};
    const labels={Arrived:"Arrived",Expected:"Scheduled",EnRoute:"In flight",Departed:"Departed",CheckIn:"Check-in",Boarding:"Boarding",GateClosed:"Gate closed",Delayed:"Delayed",Approaching:"Approaching",Canceled:"Cancelled",Diverted:"Diverted",CanceledUncertain:"Possible cancellation",Unknown:"Status unknown",NotFound:"No matching flight",Ambiguous:"Multiple matching flights",RouteOnly:"Route only · no confirmed status",GroundSighting:"Aircraft sighted on ground · unconfirmed",AirborneSighting:"Aircraft sighted airborne · unconfirmed"};
    row.append(element("strong",flight.passenger+" · "+flight.number+(d.airline?" · "+d.airline:""),"ambient-title"));
    const route=(d.departure?.airport||"—")+" → "+(d.arrival?.airport||"—");
    row.append(flightProgress(d)||element("div",route,"flight-route"));
    const wall=t=>t?String(t).slice(0,10)+" · "+localWallTime(t):"—";
    for(const [label,m] of [["Departure",d.departure],["Arrival",d.arrival]]){
      if(m?.scheduled||m?.revised){
        row.append(element("div",label+" "+wall(m.scheduled)+(m.revised&&m.revised!==m.scheduled?" · Revised "+wall(m.revised):""),"ambient-times"));
      }
    }
    const statusText=Object.hasOwn(labels,d.status)?labels[d.status]:d.status?"Status unknown ("+String(d.status)+")":e.status==="unavailable"?"Flight status unavailable":"Waiting for flight status";
    const statusLine=element("small",undefined,"muted");
    statusLine.append(element("strong",statusText,"flight-status-label"),element("span",(e.status==="stale"?" · Last known":e.status==="unavailable"&&d.status?" · Provider unavailable":"")+" · "+(d.source||"Not yet synced")+(e.updated?" · Updated "+new Date(e.updated*1000).toLocaleTimeString():"")));
    row.append(statusLine);
    ft.append(row);
  }
  if(f&&!active.length){
    ft.append(element("strong",f.number+" · "+f.origin+" → "+f.destination,"ambient-title"));
    ft.append(element("div","Dep. "+formatFlightTime(f.scheduled_departure,f.departure_zone)+" · Arr. "+formatFlightTime(f.scheduled_arrival,f.arrival_zone),"ambient-times"));
    const t=f.tracking;
    let label="Scheduled times · not live";
    if(t?.status==="fresh"){
      const d=t.data;
      if(d?.status==="airborne")label="Aircraft sighting · "+Math.round(d.altitude).toLocaleString()+" ft";
      else if(d?.status==="ground")label="Aircraft sighted on ground";
      else label="No recent aircraft sighting · schedule only";
    }else if(t)label="Live sighting unavailable · schedule only";
    ft.append(element("small",label,"muted"));
  }
  if(!f&&!active.length){
    const empty=element("div",undefined,"flight-idle");
    const copy=element("div",undefined,"flight-idle-copy");
    copy.append(element("strong","All quiet on the runway.","ambient-title"),element("span","No active tracked flights. The next adventure awaits.","muted"));
    const runway=element("div",undefined,"flight-idle-runway");
    runway.setAttribute("aria-hidden","true");
    runway.append(element("span","✈︎","flight-idle-plane"));
    empty.append(copy,runway);ft.append(empty);
  }
  const stocks=preferences.stocks||[],mp=get("market-panel"),mt=get("market-quotes");
  mp.hidden=!stocks.length;
  get("market-status").textContent=(preferences.market_state==="open"?"US market open":"US market closed")+" · Yahoo Finance · quotes may be delayed";
  scrollCarousel("market-quotes",stocks,preferences.market_speed||45,"horizontal",entry=>{
    const card=element("div",undefined,"quote"),d=entry.data;
    card.append(element("strong",entry.symbol));
    if(d){
      const price=new Intl.NumberFormat("en-US",{maximumFractionDigits:2,minimumFractionDigits:2}).format(d.price);
      card.append(element("span",price+" "+d.currency,"quote-price"));
      const ch=d.change;
      card.append(element("span",Number.isFinite(ch)?(ch>=0?"+":"")+ch.toFixed(2)+"%":"—",Number.isFinite(ch)?(ch>=0?"gain":"loss"):"muted"));
      card.append(element("small",new Intl.DateTimeFormat("en-US",{timeZone:preferences.timezone,month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}).format(new Date(d.timestamp*1000))+(entry.status==="stale"?" · Last known":""),"muted"));
    }else card.append(element("span",entry.status==="unavailable"?"Unavailable":entry.status==="closed"?"Waiting for market to open":"Loading…","muted"));
    return card;
  },"");
}
function renderData(){if(!preferences)return;renderWeather();renderNews();renderSports();renderExtras();renderAlerts();fitViewport();}
function apply(p){
  const zone={timeZone:p.timezone};
  gameDayFormat=new Intl.DateTimeFormat("en-US",{...zone,year:"numeric",month:"numeric",day:"numeric"});
  lastCountdownMinute=-1;
  clockFormat=new Intl.DateTimeFormat("en-US",{...zone,hour:"numeric",minute:"2-digit",hourCycle:p.hour_format==="24"?"h23":"h12"});
  dateFormat=new Intl.DateTimeFormat("en-US",{...zone,weekday:"long",month:"long",day:"numeric",year:"numeric"});
  zoneFormat=new Intl.DateTimeFormat("en-US",{...zone,timeZoneName:"long"});
  preferences=p;document.documentElement.dataset.theme=p.theme;document.documentElement.dataset.layout=p.layout||"adaptive";
  get("city").textContent=p.city;layoutState();tick();renderData();
}
let fetching=false;
async function refresh(){
  if(fetching)return;fetching=true;
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),7000);
  try{
    const response=await fetch("api/display",{cache:"no-store",signal:controller.signal});
    if(!response.ok)throw Error("Connection failed");
    apply(await response.json()); get("connection").textContent="Daylight is connected";fitViewport();
  }catch{get("connection").textContent=preferences?"Offline · showing last known information":"Waiting for server";fitViewport();}
  finally{clearTimeout(timer);fetching=false;}
}
refresh();
setInterval(tick,1000);
setInterval(refresh,15000);
window.addEventListener("resize",()=>{layoutState();if(preferences){renderNews();renderSports();renderAlerts();fitViewport();}});
window.visualViewport?.addEventListener("resize",fitViewport);
document.addEventListener("visibilitychange",()=>{if(!document.hidden){tick();refresh();}});

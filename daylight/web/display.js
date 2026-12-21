"use strict";
const get=id=>document.getElementById(id);
let preferences=null,clockFormat,dateFormat,zoneFormat;
let weatherPage=0,newsPage=0,newsSignature="",page=0,lastAlertTime=0,compact=false,shortScreen=false;
function layoutState(){
  const layout=preferences?.layout||"adaptive";
  compact=window.innerWidth<650||(layout==="portrait")||(layout==="adaptive"&&window.innerWidth<900&&window.innerHeight>window.innerWidth);
  shortScreen=window.innerHeight<780;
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
  canvas.style.transform="scale("+scale+")";
}
function element(tag,text,cls){
  const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;
}
function tick(){
  if(!preferences)return;
  const now=new Date(),parts=clockFormat.formatToParts(now);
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
  const m=String(value||"").match(/T(\d\d):(\d\d)/);if(!m)return "—";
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
  const showingForecast=Boolean(data&&weatherPage%2);
  forecast.hidden=!showingForecast;get("weather-current").hidden=showingForecast;
  get("weather-page").textContent=showingForecast?"Five-day forecast · "+data.location:"Current weather";
  if(!data){
    get("weather-temp").textContent="—";get("weather-icon").textContent="";get("weather-location").textContent="";
    get("weather-condition").textContent=w.status==="configure"?"Set a weather city in settings":w.status==="unavailable"?"Weather unavailable · see settings":"Fetching weather…";
    get("weather-status").textContent=w.error||"";return;
  }
  const current=data.current, today=data.days[0], [icon,condition]=weatherInfo(current.weather_code,current.is_day===0);
  get("weather-temp").textContent=temperature(current.temperature_2m)+(Number.isFinite(current.temperature_2m)?data.units:"");
  get("weather-icon").textContent=icon;get("weather-condition").textContent=condition;get("weather-location").textContent=data.location;
  get("weather-status").textContent=w.status==="stale"?"Last known forecast · may be outdated":"";
  details.append(metric("High / low",temperature(today.temperature_2m_max)+" / "+temperature(today.temperature_2m_min)),
    metric("Wind",round(current.wind_speed_10m)+" "+(data.units==="F"?"mph":"km/h")),
    metric("Humidity",round(current.relative_humidity_2m)+"%"),
    metric("Sunrise",localWallTime(today.sunrise)),metric("Sunset",localWallTime(today.sunset)));
  for(const [i,d] of data.days.entries()){
    const [symbol,label]=weatherInfo(d.weather_code);
    const card=element("div",undefined,"forecast-day");card.append(element("span",i===0?"Today":weatherDate(d.time),"muted"),element("span",symbol,"forecast-icon"),element("span",label,"forecast-label"),element("strong",temperature(d.temperature_2m_max)+" / "+temperature(d.temperature_2m_min)));forecast.append(card);
  }
}
function slicePage(items,size){
  if(items.length<=size)return items;
  const count=Math.ceil(items.length/size),start=(page%count)*size;
  return items.slice(start,start+size);
}
function renderNews(){
  const n=preferences.news||{items:[],sections:[]},target=get("headlines");
  get("news-status").textContent=sectionsStatus(n.sections);
  const signature=JSON.stringify([n.items,newsPage,compact,shortScreen]);
  if(signature===newsSignature)return;
  newsSignature=signature;target.replaceChildren();
  if(!n.items.length){target.append(element("p",n.sections.length?"No current headlines available.":"Choose news regions in settings.","muted empty"));return;}
  const count=1;
  for(let i=0;i<count;i++){
    const item=n.items[(newsPage+i)%n.items.length];
    const entry=element("article",undefined,"headline news-slide");
    entry.append(element("div",item.region+" · "+item.source,"source"),element("h3",item.title),element("p",item.summary,"summary"));target.append(entry);
  }
}
function gameTime(g){
  return new Intl.DateTimeFormat("en-US",{timeZone:preferences.timezone,weekday:"short",hour:"numeric",minute:"2-digit",hourCycle:preferences.hour_format==="24"?"h23":"h12"}).format(new Date(g.start*1000));
}
function gameCard(g,type){
  const box=element("article",undefined,"game");const meta=element("div",undefined,"game-meta");
  meta.append(element("span",g.league,"source"),element("span",type==="live"?((preferences.sports.leagues.find(l=>l.league===g.league)?.status==="fresh"?"LIVE":"LAST KNOWN")+" · "+g.detail):type==="upcoming"?gameTime(g):"Final · "+gameTime(g),type==="live"?"live-label":"muted"));box.append(meta);
  if(type==="upcoming"){box.append(element("div",g.teams[0].name+" at "+g.teams[1].name,"matchup"));}
  else{
    for(const team of g.teams){
      const line=element("div",undefined,"score-line");line.append(element("span",team.name),element("strong",team.score===null?"—":String(team.score)));box.append(line);
    }
    if(type==="recent")box.append(element("p",g.recap,"recap"));
  }
  return box;
}
function renderGroup(id,title,games,type,size,empty){
  const target=get(id);target.replaceChildren(element("h3",title,"subheading"));
  if(!games.length){target.append(element("p",empty,"muted empty"));return;}
  for(const game of slicePage(games,size))target.append(gameCard(game,type));
}
function renderSports(){
  const s=preferences.sports||{live:[],upcoming:[],recent:[],leagues:[]};
  get("sports-status").textContent=sectionsStatus(s.leagues);
  if(s.leagues.some(l=>l.schedule_status==="unavailable"||l.schedule_status==="stale"))
    get("sports-status").textContent="Schedule may be incomplete · see settings";
  if(!s.leagues.length){
    get("sports-live").replaceChildren(element("p","Follow your teams in settings to see live games and results.","muted empty"));
    get("sports-upcoming").replaceChildren();get("sports-recent").replaceChildren();return;
  }
  renderGroup("sports-live","Live",s.live,"live",compact||shortScreen?1:2,s.leagues.every(l=>l.status==="fresh")?"No live games":"Waiting for live scores");
  renderGroup("sports-upcoming","On the schedule",s.upcoming,"upcoming",compact||shortScreen?1:2,s.leagues.every(l=>!l.schedule_status||l.schedule_status==="fresh")?"No upcoming games in the next 7 days":"Waiting for schedule data");
  renderGroup("sports-recent","Last 7 days",s.recent,"recent",compact||shortScreen?1:2,s.leagues.every(l=>!l.schedule_status||l.schedule_status==="fresh")?"No final scores in the last 7 days":"Waiting for results");
}
function renderAlerts(){
  const alert=get("alerts"),s=preferences?.sports;alert.replaceChildren();
  if(!s){alert.hidden=true;return;}
  const now=Date.now()/1000;
  const fresh=new Set(s.leagues.filter(l=>l.status==="fresh").map(l=>l.league));
  const soon=s.upcoming.filter(g=>fresh.has(g.league)&&g.start>=now&&g.start-now<=1800);
  alert.hidden=!soon.length;
  for(const g of slicePage(soon,compact?1:2)){
    const m=Math.max(1,Math.ceil((g.start-now)/60));
    alert.append(element("div",g.teams[0].name+" at "+g.teams[1].name+" · starts in "+m+" min","alert-item"));
  }
}
function formatFlightTime(value,zone){
  return new Intl.DateTimeFormat("en-US",{timeZone:zone,month:"short",day:"numeric",hour:"numeric",minute:"2-digit",hourCycle:preferences.hour_format==="24"?"h23":"h12",timeZoneName:"short"}).format(new Date(value*1000));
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
  fp.hidden=!f;ft.replaceChildren();
  if(f){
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
  const stocks=preferences.stocks||[],mp=get("market-panel"),mt=get("market-quotes");
  mp.hidden=!stocks.length;mt.replaceChildren();
  for(const entry of slicePage(stocks,compact?3:shortScreen?5:7)){
    const card=element("div",undefined,"quote"),d=entry.data;
    card.append(element("strong",entry.symbol));
    if(d){
      const price=new Intl.NumberFormat("en-US",{maximumFractionDigits:2,minimumFractionDigits:2}).format(d.price);
      card.append(element("span",price+" "+d.currency,"quote-price"));
      const ch=d.change;
      card.append(element("span",Number.isFinite(ch)?(ch>=0?"+":"")+ch.toFixed(2)+"%":"—",Number.isFinite(ch)?(ch>=0?"gain":"loss"):"muted"));
      card.append(element("small",new Intl.DateTimeFormat("en-US",{timeZone:preferences.timezone,month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}).format(new Date(d.timestamp*1000))+(entry.status==="stale"?" · Last known":""),"muted"));
    }else card.append(element("span",entry.status==="unavailable"?"Unavailable":"Loading…","muted"));
    mt.append(card);
  }
}
function renderData(){if(!preferences)return;renderWeather();renderNews();renderSports();renderExtras();renderAlerts();fitViewport();}
function apply(p){
  const zone={timeZone:p.timezone};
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
setInterval(()=>{weatherPage++;if(preferences){renderWeather();fitViewport();}},12000);
setInterval(()=>{newsPage++;if(preferences){renderNews();fitViewport();}},9000);
setInterval(refresh,15000);
setInterval(()=>{page++;if(preferences){layoutState();renderNews();renderSports();renderExtras();renderAlerts();fitViewport();}},25000);
window.addEventListener("resize",()=>{layoutState();if(preferences){renderNews();renderSports();renderAlerts();fitViewport();}});
window.visualViewport?.addEventListener("resize",fitViewport);
document.addEventListener("visibilitychange",()=>{if(!document.hidden){tick();refresh();}});

"use strict";
const speeds=["market_speed","news_speed","sports_speed","weather_seconds","stock_refresh_seconds"];
const fields=["city","timezone","theme","hour_format","units","layout","candle_minutes","havdalah_rule"];
const get=id=>document.getElementById(id);
const form=get("preferences"), status=get("status"), save=get("save");
let csrf="", weatherLocation=null, selected=[], catalog=[], locationTimer, searchSequence=0;
let watchBusy=false,statusRows=[],savedStocks=[],stockRenderSignature="",flightRenderSignature="";
const leagueNames=["NBA","NFL","MLB","NHL"];
const regionInputs=()=>Array.from(document.querySelectorAll('input[name="region"]'));
const normalize=value=>value.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"").replace(/[^a-z0-9]+/g," ").trim();
const teamByKey=key=>catalog.find(t=>t.key===key);
function node(tag,text,className){
  const e=document.createElement(tag); if(text!==undefined)e.textContent=text; if(className)e.className=className;return e;
}
const sectionGroups={display:["location","appearance","speeds"],content:["news","sports","shabbat"],markets:["markets"],flights:["flights"],data:["data"]};
function showSection(group){
  for(const [name,sections] of Object.entries(sectionGroups)){
    get("tab-"+name).setAttribute("aria-pressed",name===group?"true":"false");
    for(const section of sections)get("section-"+section).hidden=name!==group;
  }
}
for(const group of Object.keys(sectionGroups))get("tab-"+group).addEventListener("click",()=>showSection(group));
showSection("display");
async function saveWatchlist(changes){
  if(!csrf||watchBusy||save.disabled)throw Error("Please wait for the previous change to finish.");
  watchBusy=true;save.disabled=true;
  try{
    const response=await fetch("api/watchlist",{method:"POST",headers:{"Content-Type":"application/json","X-Daylight-CSRF":csrf},body:JSON.stringify(changes)});
    const data=await response.json();if(!response.ok)throw Error(data.error||"Could not save.");
    return data;
  }finally{watchBusy=false;save.disabled=false;}
}
function readSymbols(value){return [...new Set(value.toUpperCase().split(/[ ,;]+/).filter(Boolean))];}
function money(d){return Number.isFinite(d?.price)?new Intl.NumberFormat("en-US",{maximumFractionDigits:2,minimumFractionDigits:2}).format(d.price)+" "+(d.currency||""):"";}
function renderStocks(){
  const signature=JSON.stringify([savedStocks,statusRows.filter(r=>r.kind==="stock")]);
  if(signature===stockRenderSignature)return;stockRenderSignature=signature;
  const list=get("saved-stocks");list.replaceChildren();
  for(const symbol of savedStocks){
    const entry=statusRows.find(r=>r.kind==="stock"&&r.symbol===symbol),d=entry?.data;
    const row=node("div",undefined,"watch-row"),copy=node("div",undefined,"watch-copy");
    copy.append(node("strong",symbol+(d?.name?" · "+d.name:"")),node("small",d?money(d)+(d.timestamp?" · "+new Date(d.timestamp*1000).toLocaleString():""):entry?.error?"Unavailable · "+entry.error:"Fetching latest quote…","muted"));
    const remove=node("button","Remove","secondary");remove.type="button";remove.setAttribute("aria-label","Remove "+symbol);
    remove.addEventListener("click",()=>updateStocks(savedStocks.filter(s=>s!==symbol)));
    row.append(copy,remove);list.append(row);
  }
  if(!savedStocks.length)list.append(node("p","No stocks followed.","muted"));
}
async function updateStocks(symbols){
  const message=get("stock-message");
  if(watchBusy)return;
  if(symbols.length>20){message.textContent="Maximum 20 symbols.";return;}
  if(symbols.some(s=>!/^[A-Z0-9^][A-Z0-9.^=-]{0,14}$/.test(s))){message.textContent="Enter valid ticker symbols, e.g. AAPL or VOO.";return;}
  message.textContent="Saving…";
  try{
    const data=await saveWatchlist({stocks:symbols});
    savedStocks=data.stocks;get("stocks").value=savedStocks.join(", ");get("new-stock").value="";renderStocks();
    message.textContent="Saved. Looking up latest available quotes.";readStatus();
  }catch(e){message.textContent=e.message;}
}
function addStocks(){const symbols=readSymbols(get("new-stock").value);if(symbols.length)return updateStocks([...new Set([...savedStocks,...symbols])]);}
get("add-stock").addEventListener("click",addStocks);
get("new-stock").addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();addStocks();}});

function teamSearch(){
  const query=normalize(get("team-search").value);
  const results=get("team-results"); results.replaceChildren();
  if(!query)return;
  const aliases={ny:"new york",la:"los angeles",philly:"philadelphia",sf:"san francisco",nyc:"new york"};
  const tokens=query.split(" ").flatMap(t=>(aliases[t]||t).split(" "));
  const matches=catalog.filter(t=>!selected.includes(t.key)&&tokens.every(token=>normalize(t.name+" "+t.abbr+" "+t.league).includes(token)))
    .sort((a,b)=>Number(!normalize(a.name).startsWith(query))-Number(!normalize(b.name).startsWith(query))||a.name.localeCompare(b.name)).slice(0,8);
  for(const t of matches){
    const button=node("button",t.name+" · "+t.league,"suggestion");button.type="button";
    button.addEventListener("click",()=>{selected.push(t.key);get("team-search").value="";teamSearch();renderTeams();get("team-search").focus();});
    results.append(button);
  }
  if(!matches.length)results.append(node("p","No matching teams.","muted"));
}
function renderTeams(){
  const list=get("followed-teams");list.replaceChildren();
  for(const key of selected){
    const t=teamByKey(key);const button=node("button",(t?t.name+" · "+t.league:key)+"  ×","chip");
    button.type="button";button.setAttribute("aria-label","Remove "+(t?.name||key));
    button.addEventListener("click",()=>{selected=selected.filter(k=>k!==key);renderTeams();teamSearch();});
    list.append(button);
  }
  if(!selected.length)list.append(node("p","No teams followed yet.","muted"));
}
function showLocation(){
  get("location-selected").textContent=weatherLocation?"Weather location: "+weatherLocation.name:"No weather location selected";
}
async function searchCity(){
  const seq=++searchSequence; const q=get("location-search").value.trim();const results=get("location-results");results.replaceChildren();
  if(q.length<2)return;
  results.append(node("p","Searching…","muted"));
  try{
    const r=await fetch("api/locations?q="+encodeURIComponent(q),{cache:"no-store"});
    const data=await r.json();if(seq!==searchSequence)return;
    if(!r.ok)throw Error(data.error||"Search failed.");
    results.replaceChildren();
    for(const place of data){
      const button=node("button",place.name,"suggestion");button.type="button";
      button.addEventListener("click",()=>{weatherLocation=place;get("city").value=place.name.split(",")[0].slice(0,80);get("timezone").value=place.timezone;get("location-search").value="";results.replaceChildren();showLocation();});
      results.append(button);
    }
    if(!data.length)results.append(node("p","No cities found.","muted"));
  }catch(error){if(seq===searchSequence)results.replaceChildren(node("p",error.message,"muted"));}
}
get("location-search").addEventListener("input",()=>{++searchSequence;clearTimeout(locationTimer);get("location-results").replaceChildren();locationTimer=setTimeout(searchCity,400);});
get("clear-location").addEventListener("click",()=>{weatherLocation=null;showLocation();});
get("team-search").addEventListener("input",teamSearch);
for(const id of ["team-search","location-search"])get(id).addEventListener("keydown",e=>{if(e.key==="Enter")e.preventDefault();});
get("theme").addEventListener("change",()=>{document.documentElement.dataset.theme=get("theme").value;});
const popular=["SPY","QQQ","AAPL","MSFT","NVDA","AMZN","GOOGL","TSLA","META"];
const flightFields=["number","origin","destination","departure","arrival","departure_zone","arrival_zone","callsign"];
const flightInput=k=>get("flight-"+k.replaceAll("_","-"));
let destinationLat=null,destinationLon=null,flights=[],editingFlight=-1,flightStep=0;
function renderFlights(){
  const signature=JSON.stringify([flights,statusRows.filter(r=>r.kind==="flight")]);
  if(signature===flightRenderSignature)return;flightRenderSignature=signature;
  const list=get("saved-flights");list.replaceChildren();
  for(const [i,f] of flights.entries()){
    const row=node("div",undefined,"watch-row"),copy=node("div",undefined,"watch-copy");
    const entry=statusRows.find(r=>r.kind==="flight"&&r.number===f.number&&r.date===f.date),d=entry?.data;
    copy.append(node("strong",f.passenger+" · "+f.number),node("small",f.date,"muted"));
    if(d?.departure?.airport&&d?.arrival?.airport){
      copy.append(node("strong",d.departure.airport+" → "+d.arrival.airport));
      if(d.departure.scheduled||d.arrival.scheduled)copy.append(node("small","Dep. "+(d.departure.revised||d.departure.scheduled||"—")+" · Arr. "+(d.arrival.revised||d.arrival.scheduled||"—"),"muted"));
      copy.append(node("small",d.status==="RouteOnly"?"Route preview · date not confirmed":d.status==="EnRoute"?"In flight":d.status||"Schedule available","muted"));
    }else copy.append(node("small",entry?.error?"Lookup unavailable · "+entry.error:entry?.syncing?"Looking up flight…":d?.status==="NotFound"?"No date-confirmed flight found yet":d?.status==="Ambiguous"?"Multiple matches — check flight number and date":"Waiting for available flight details","muted"));
    row.append(copy);
    const edit=node("button","Edit","secondary"),remove=node("button","Remove","secondary");
    edit.type=remove.type="button";
    edit.addEventListener("click",()=>{get("new-flight-number").value=f.number;openFlight(i);});
    remove.addEventListener("click",()=>persistFlights(flights.filter((_,idx)=>idx!==i)));
    row.append(edit,remove);list.append(row);
  }
}
async function persistFlights(next){
  const message=get("flight-add-message");
  if(watchBusy)return false;
  message.textContent="Saving flight…";
  try{
    const data=await saveWatchlist({flights:next,flight_api_key:get("flight_api_key").value.trim()});
    flights=data.flights;renderFlights();message.textContent="Saved. Looking up available flight details.";readStatus();return true;
  }catch(e){message.textContent=e.message;return false;}
}
get("save-flight-key").addEventListener("click",async()=>{
  try{await saveWatchlist({flight_api_key:get("flight_api_key").value.trim()});get("flight-add-message").textContent="Flight connection saved.";readStatus();}
  catch(e){get("flight-add-message").textContent=e.message;}
});
function openFlight(i=-1){
  const number=get("new-flight-number").value.toUpperCase().replace(/\s/g,"");
  if(!/^[A-Z0-9]{2,3}[0-9]{1,5}[A-Z]?$/.test(number)){get("flight-add-message").textContent="Enter a valid flight number.";return;}
  editingFlight=i;flightStep=0;
  get("new-flight-number").value=number;
  const f=flights[i];
  const localDate=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",day:"2-digit",timeZone:get("timezone").value||"UTC"}).formatToParts(new Date());
  const part=t=>localDate.find(p=>p.type===t).value;
  get("new-flight-date").value=f?.date||part("year")+"-"+part("month")+"-"+part("day");
  get("new-flight-passenger").value=f?.passenger||"";
  get("flight-dialog-title").textContent=number;
  get("flight-date-step").hidden=false;get("flight-name-step").hidden=true;
  get("flight-next").textContent="Next";get("flight-dialog-message").textContent="";
  get("flight-dialog").showModal();
}
get("add-flight").addEventListener("click",()=>openFlight());
get("new-flight-number").addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();openFlight();}});
get("flight-cancel").addEventListener("click",()=>get("flight-dialog").close());
get("flight-next").addEventListener("click",async()=>{
  if(flightStep===0){
    if(!get("new-flight-date").value){get("flight-dialog-message").textContent="Choose the departure date.";return;}
    flightStep=1;get("flight-date-step").hidden=true;get("flight-name-step").hidden=false;get("flight-next").textContent="Add flight";get("new-flight-passenger").focus();return;
  }
  const passenger=get("new-flight-passenger").value.trim(),number=get("new-flight-number").value,date=get("new-flight-date").value;
  if(!passenger){get("flight-dialog-message").textContent="Enter the passenger's name.";return;}
  if(flights.some((f,i)=>i!==editingFlight&&f.number===number&&f.date===date&&f.passenger.toLowerCase()===passenger.toLowerCase())){get("flight-dialog-message").textContent="This flight is already listed.";return;}
  if(editingFlight<0&&flights.length>=12){get("flight-dialog-message").textContent="Maximum 12 flights.";return;}
  const row={number,date,passenger};
  const next=[...flights];if(editingFlight>=0)next[editingFlight]=row;else next.push(row);
  if(await persistFlights(next)){get("flight-dialog").close();get("new-flight-number").value="";}
  else get("flight-dialog-message").textContent=get("flight-add-message").textContent;
});
function showFlight(f,timezone){
  for(const k of flightFields)flightInput(k).value=f?.[k]||((k==="departure_zone"||k==="arrival_zone")?timezone:"");
  get("flight-tracking").checked=Boolean(f?.tracking);
  destinationLat=f?.destination_lat??null;destinationLon=f?.destination_lon??null;
}
get("reset-stocks").addEventListener("click",()=>updateStocks([...popular]));
get("clear-flight").addEventListener("click",()=>{showFlight(null,get("timezone").value);get("flight-message").textContent="Flight will be removed when saved.";});
for(const k of ["number","destination","callsign"])flightInput(k).addEventListener("input",()=>{destinationLat=null;destinationLon=null;});
get("flight-lookup").addEventListener("click",async()=>{
  const btn=get("flight-lookup"),message=get("flight-message");
  const number=flightInput("number").value.toUpperCase().replace(/\s/g,"");
  if(!csrf||!number)return;
  btn.disabled=true;message.textContent="Looking up route…";
  try{
    const r=await fetch("api/flight-route",{method:"POST",headers:{"Content-Type":"application/json","X-Daylight-CSRF":csrf},body:JSON.stringify({number})});
    const data=await r.json();if(!r.ok)throw Error(data.error||"Flight not found.");
    if(flightInput("number").value.toUpperCase().replace(/\s/g,"")!==number)return;
    for(const k of ["origin","destination","callsign"])flightInput(k).value=data[k];
    destinationLat=data.destination_lat;destinationLon=data.destination_lon;
    message.textContent="Route found. Verify airports and enter scheduled times and timezones from your itinerary.";
  }catch(e){message.textContent=e.message+" You can enter the route manually.";}
  finally{btn.disabled=false;}
});
function flightValue(){
  const f=Object.fromEntries(flightFields.map(k=>[k,flightInput(k).value.trim()]));
  if(!f.number)return null;
  for(const k of ["number","origin","destination","callsign"])f[k]=f[k].toUpperCase().replace(/\s/g,"");
  return {...f,tracking:get("flight-tracking").checked,destination_lat:destinationLat,destination_lon:destinationLon};
}
function show(p){
  for(const key of fields)get(key).value=p[key];
  for(const key of speeds)get(key).value=p[key];
  weatherLocation=p.location;selected=[...p.teams];
  for(const league of leagueNames)get("league-"+league).checked=(p.sports_leagues||[]).includes(league);
  savedStocks=[...(p.stocks||popular)];get("stocks").value=savedStocks.join(", ");renderStocks();
  get("shabbat_enabled").checked=p.shabbat_enabled!==false;
  showFlight(p.flight,p.timezone);flights=[...(p.flights||[])];get("flight_api_key").value=p.flight_api_key||"";renderFlights();
  for(const input of regionInputs())input.checked=p.news_regions.includes(input.value);
  document.documentElement.dataset.theme=p.theme;showLocation();renderTeams();
}
async function load(){
  try{
    const [r,t]=await Promise.all([fetch("api/settings",{cache:"no-store"}),fetch("api/teams",{cache:"no-store"})]);
    if(!r.ok||!t.ok)throw Error("Open settings through Home Assistant.");
    const data=await r.json();catalog=await t.json();csrf=data.csrf;show(data.preferences);
    save.disabled=false;get("sync-all").disabled=false;get("sync-flights").disabled=false;status.textContent=data.version?"Ready · Daylight "+data.version:"Ready";readStatus();
  }catch(error){status.textContent=error.message;}
}
form.addEventListener("invalid",e=>{const section=e.target.closest("[data-settings-group]");if(section){showSection(section.dataset.settingsGroup);section.open=true;}},true);
form.addEventListener("submit",async e=>{
  e.preventDefault();if(!csrf||watchBusy)return;
  save.disabled=true;status.textContent="Saving…";
  try{
    const values=Object.fromEntries(fields.map(key=>[key,get(key).value]));
    for(const key of speeds)values[key]=Number(get(key).value);
    new Intl.DateTimeFormat("en-US",{timeZone:values.timezone.trim()});
    Object.assign(values,{flights,flight_api_key:get("flight_api_key").value.trim(),stocks:[...new Set(get("stocks").value.toUpperCase().split(/[ ,;]+/).filter(Boolean))],flight:flightValue(),shabbat_enabled:get("shabbat_enabled").checked,location:weatherLocation,teams:selected,sports_leagues:leagueNames.filter(league=>get("league-"+league).checked),news_regions:regionInputs().filter(e=>e.checked).map(e=>e.value)});
    const r=await fetch("api/settings",{method:"POST",headers:{"Content-Type":"application/json","X-Daylight-CSRF":csrf},body:JSON.stringify(values)});
    const data=await r.json();if(!r.ok)throw Error(data.error||"Save failed.");
    show(data);status.textContent="Saved. Connected displays refresh within 15 seconds.";readStatus();
  }catch(error){status.textContent=error.message;}finally{save.disabled=false;}
});
async function readStatus(){
  try {
    const r=await fetch("api/status",{cache:"no-store"});if(!r.ok)return;
    const rows=await r.json();statusRows=rows;renderStocks();renderFlights();const target=get("provider-status");target.replaceChildren();
    for(const row of rows){
      const line=node("div",undefined,"provider-row");
      const statusLabel={fresh:"Up to date",stale:"Last known data",unavailable:"Unavailable",loading:"Waiting for data",configure:"Set up in settings",closed:"Market closed"}[row.status]||row.status;
      line.append(node("strong",row.name),node("span",(row.syncing?"Syncing · ":"")+statusLabel+(row.error?" · "+row.error:""),"muted"));
      if(row.updated)line.append(node("small","Last data update: "+new Date(row.updated*1000).toLocaleString()));
      target.append(line);
    }
  }catch{/* Keep last visible diagnostics if connection drops. */}
}
function syncButton(id,messageId,path,queued){get(id).addEventListener("click",async()=>{
  if(!csrf)return;
  const button=get(id),message=get(messageId);
  button.disabled=true;message.textContent="Requesting refresh…";
  try{
    const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-Daylight-CSRF":csrf},body:"{}"});
    const data=await r.json();if(!r.ok)throw Error(data.error||"Request failed");
    message.textContent=queued;
    readStatus();
  }catch(error){message.textContent=error.message;}
  finally{setTimeout(()=>{button.disabled=false;},15000);}
});}
syncButton("sync-all","sync-message","api/refresh","Sync queued. Source status updates below as requests finish.");
syncButton("sync-flights","flight-sync-message","api/flight-refresh","Flight sync queued. Check Data connection for status; only eligible saved flights are refreshed.");
load();
setInterval(readStatus,5000);

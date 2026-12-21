"use strict";
const fields=["city","timezone","theme","hour_format","units","layout"];
const get=id=>document.getElementById(id);
const form=get("preferences"), status=get("status"), save=get("save");
let csrf="", weatherLocation=null, selected=[], catalog=[], locationTimer, searchSequence=0;
const regionInputs=()=>Array.from(document.querySelectorAll('input[name="region"]'));
const normalize=value=>value.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"").replace(/[^a-z0-9]+/g," ").trim();
const teamByKey=key=>catalog.find(t=>t.key===key);
function node(tag,text,className){
  const e=document.createElement(tag); if(text!==undefined)e.textContent=text; if(className)e.className=className;return e;
}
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
function show(p){
  for(const key of fields)get(key).value=p[key];
  weatherLocation=p.location;selected=[...p.teams];
  for(const input of regionInputs())input.checked=p.news_regions.includes(input.value);
  document.documentElement.dataset.theme=p.theme;showLocation();renderTeams();
}
async function load(){
  try{
    const [r,t]=await Promise.all([fetch("api/settings",{cache:"no-store"}),fetch("api/teams",{cache:"no-store"})]);
    if(!r.ok||!t.ok)throw Error("Open settings through Home Assistant.");
    const data=await r.json();catalog=await t.json();csrf=data.csrf;show(data.preferences);
    save.disabled=false;get("sync-all").disabled=false;status.textContent="Ready";readStatus();
  }catch(error){status.textContent=error.message;}
}
form.addEventListener("submit",async e=>{
  e.preventDefault();if(!csrf)return;
  save.disabled=true;status.textContent="Saving…";
  try{
    const values=Object.fromEntries(fields.map(key=>[key,get(key).value]));
    new Intl.DateTimeFormat("en-US",{timeZone:values.timezone.trim()});
    Object.assign(values,{location:weatherLocation,teams:selected,news_regions:regionInputs().filter(e=>e.checked).map(e=>e.value)});
    const r=await fetch("api/settings",{method:"POST",headers:{"Content-Type":"application/json","X-Daylight-CSRF":csrf},body:JSON.stringify(values)});
    const data=await r.json();if(!r.ok)throw Error(data.error||"Save failed.");
    show(data);status.textContent="Saved. Connected displays refresh within 15 seconds.";readStatus();
  }catch(error){status.textContent=error.message;}finally{save.disabled=false;}
});
async function readStatus(){
  try {
    const r=await fetch("api/status",{cache:"no-store"});if(!r.ok)return;
    const rows=await r.json();const target=get("provider-status");target.replaceChildren();
    for(const row of rows){
      const line=node("div",undefined,"provider-row");
      const statusLabel={fresh:"Up to date",stale:"Last known data",unavailable:"Unavailable",loading:"Waiting for data",configure:"Set up in settings"}[row.status]||row.status;
      line.append(node("strong",row.name),node("span",(row.syncing?"Syncing · ":"")+statusLabel+(row.error?" · "+row.error:""),"muted"));
      if(row.updated)line.append(node("small","Last successful sync: "+new Date(row.updated*1000).toLocaleTimeString()));
      target.append(line);
    }
  }catch{/* Keep last visible diagnostics if connection drops. */}
}
get("sync-all").addEventListener("click",async()=>{
  if(!csrf)return;
  const button=get("sync-all"),message=get("sync-message");
  button.disabled=true;message.textContent="Requesting refresh…";
  try{
    const r=await fetch("api/refresh",{method:"POST",headers:{"Content-Type":"application/json","X-Daylight-CSRF":csrf},body:"{}"});
    const data=await r.json();if(!r.ok)throw Error(data.error||"Request failed");
    message.textContent="Sync queued. Source status updates below as requests finish.";
    readStatus();
  }catch(error){message.textContent=error.message;}
  finally{setTimeout(()=>{button.disabled=false;},15000);}
});
load();
setInterval(readStatus,5000);

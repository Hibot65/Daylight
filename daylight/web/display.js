"use strict";
let preferences = null;
let dateFormat, clockFormat, zoneFormat;
function tick() {
  if (!preferences) return;
  const now = new Date();
  const parts = clockFormat.formatToParts(now);
  const get = type => parts.find(p => p.type === type)?.value || "";
  document.querySelector("#clock").textContent = get("hour") + ":" + get("minute");
  document.querySelector("#period").textContent = get("dayPeriod");
  document.querySelector("#date").textContent = dateFormat.format(now);
  document.querySelector("#zone").textContent = zoneFormat.formatToParts(now).find(p => p.type === "timeZoneName")?.value || preferences.timezone;
}
function apply(p) {
  const zone = {timeZone:p.timezone};
  const nextClock = new Intl.DateTimeFormat("en-US", {...zone,hour:"numeric",minute:"2-digit",hourCycle:p.hour_format === "24" ? "h23" : "h12"});
  const nextDate = new Intl.DateTimeFormat("en-US", {...zone,weekday:"long",month:"long",day:"numeric",year:"numeric"});
  const nextZone = new Intl.DateTimeFormat("en-US", {...zone,timeZoneName:"long"});
  clockFormat = nextClock; dateFormat = nextDate; zoneFormat = nextZone;
  preferences = p;
  document.documentElement.dataset.theme = p.theme;
  document.querySelector("#city").textContent = p.city;
  tick();
}
async function refresh() {
  try {
    const response = await fetch("api/display", {cache:"no-store",signal:AbortSignal.timeout(7000)});
    if (!response.ok) throw Error("Connection failed");
    apply(await response.json());
    document.querySelector("#connection").textContent = "Daylight is connected";
  } catch {
    document.querySelector("#connection").textContent = preferences ? "Offline · using last settings" : "Waiting for server";
  }
}
refresh();
setInterval(tick, 1000);
setInterval(refresh, 15000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) {tick();refresh();} });
